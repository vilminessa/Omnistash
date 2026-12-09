// SPDX-License-Identifier: MIT

import 'dart:async';
import 'dart:collection';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';

import '../api/errors.dart';
import '../api/media_source.dart';
import 'gateway_limits.dart';
import 'header_policy.dart';
import 'pinned_http_client.dart';

/// Loopback HTTP gateway for one [MediaSource] (IF-6, SEC-1..SEC-5).
///
/// The playback engine never talks to the host's server directly. It is given
/// [baseUrl] and [token], and every URL it opens is a mirrored upstream URL:
///
/// ```text
/// http://127.0.0.1:<port>/up/<scheme>/<host>/<port>/<path>?<query>
/// ```
///
/// The token is presented either in the [HeaderPolicy.tokenHeader] header or
/// as a `/t/<token>` path prefix (for engines that cannot set headers on
/// every request). The gateway connects upstream only to the origin of
/// [MediaSource.url], applies the certificate pin, forwards an allowlisted
/// set of headers, streams bodies with backpressure, rewrites URIs in HLS
/// playlists and names every refusal as a [ChoreiaError] (kind + stable code
/// from the design table, with a retry hint).
///
/// Named failures are published on [errors] for the controller; the engine
/// additionally sees an HTTP status and the stable code as the response body.
final class GatewaySession {
  GatewaySession._(this._source, this._server, this._client, this._token)
    : _port = _server.port,
      _originScheme = _source.url.scheme.toLowerCase(),
      _originHost = _source.url.host.toLowerCase(),
      _originPort = _source.url.port;

  /// Starts a gateway for [source]: binds an ephemeral loopback port and
  /// prepares the pinned upstream client.
  ///
  /// Throws a [ChoreiaError] with code `scheme_refused` when the source URL
  /// violates the scheme policy (only `https`, or `http` for loopback with
  /// `allowLoopbackHttp`) or pairs a certificate pin with plain `http`, and
  /// `pin_format` when the pin is not 64 hex characters. Never includes the
  /// pin, the token or header values in an error (SEC-3).
  static Future<GatewaySession> start(MediaSource source) async {
    // The public contract first: URL shape, scheme policy, pin format, header
    // allowlist (IF-3, SEC-1, SEC-2).
    source.validate();
    final Uri url = source.url;
    if (source.certSha256 != null && url.scheme.toLowerCase() != 'https') {
      throw _refusal(
        ChoreiaErrorKind.unsupported,
        'scheme_refused',
        'certSha256: a certificate pin requires https',
      );
    }

    final HttpClient client = createPinnedHttpClient(
      certSha256: source.certSha256,
    );
    client.findProxy = (Uri _) => 'DIRECT';
    client.autoUncompress = false;
    client.connectionTimeout = GatewayLimits.connectTimeout;
    client.maxConnectionsPerHost = GatewayLimits.maxUpstreamConnections;

    final HttpServer server;
    try {
      server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    } catch (_) {
      client.close(force: true);
      throw _refusal(
        ChoreiaErrorKind.internal,
        'gateway',
        'the loopback gateway could not bind a port',
      );
    }
    server.idleTimeout = GatewayLimits.serverIdleTimeout;

    final Random random = Random.secure();
    final Uint8List bytes = Uint8List(GatewayLimits.tokenBytes);
    for (int i = 0; i < bytes.length; i++) {
      bytes[i] = random.nextInt(256);
    }
    final String token = base64UrlEncode(bytes).replaceAll('=', '');

    final GatewaySession session = GatewaySession._(
      source,
      server,
      client,
      token,
    );
    session._listen();
    return session;
  }

  final MediaSource _source;
  final HttpServer _server;
  final HttpClient _client;
  final String _token;
  final int _port;
  final String _originScheme;
  final String _originHost;
  final int _originPort;

  final StreamController<ChoreiaError> _errors =
      StreamController<ChoreiaError>.broadcast();
  final ListQueue<Completer<void>> _waiters = ListQueue<Completer<void>>();

  StreamSubscription<HttpRequest>? _requests;
  ChoreiaError? _lastError;
  int _active = 0;
  int _handling = 0;
  bool _disposed = false;
  Future<void>? _disposeFuture;

  /// The source this gateway serves.
  MediaSource get source => _source;

  /// Ephemeral loopback port the gateway listens on (stable after dispose).
  int get port => _port;

  /// Per-session bearer token, valid until [dispose].
  ///
  /// Never log or display it (SEC-3). Revolved on [dispose].
  String get token => _token;

  /// Name of the header carrying [token].
  String get tokenHeaderName => HeaderPolicy.tokenHeader;

  /// Loopback base URL handed to the engine: `http://127.0.0.1:<port>`.
  ///
  /// Plain HTTP is allowed here because the address is loopback (SEC-1).
  String get baseUrl => 'http://127.0.0.1:$_port';

  /// Mirrored entry URL of [MediaSource.url] (no token prefix).
  Uri get entryUri => Uri.parse('$baseUrl${_mirrorPath(_source.url)}');

  /// Named failures observed by the gateway, in order (FR-15, NFR-5).
  ///
  /// Broadcast: late listeners miss earlier events; [lastError] keeps the
  /// most recent one.
  Stream<ChoreiaError> get errors => _errors.stream;

  /// The most recent named failure, or `null`.
  ChoreiaError? get lastError => _lastError;

  /// Whether [dispose] has been called.
  bool get isDisposed => _disposed;

  /// Requests currently holding a concurrency slot (diagnostics).
  int get activeRequests => _active;

  /// Requests waiting for a concurrency slot (diagnostics).
  int get queuedRequests => _waiters.length;

  /// Stops serving and releases every socket.
  ///
  /// Queued requests complete with the `disposed` refusal, in-flight requests
  /// are aborted, the upstream client is closed forcibly, the loopback server
  /// is closed and the token stops being accepted (IF-5). Idempotent: repeated
  /// calls return the same future and never throw.
  Future<void> dispose() => _disposeFuture ??= _dispose();

  Future<void> _dispose() async {
    _disposed = true;
    for (final Completer<void> waiter in _waiters) {
      if (!waiter.isCompleted) {
        waiter.completeError(ChoreiaError.disposed());
      }
    }
    _waiters.clear();
    _client.close(force: true);
    await _server.close(force: true);
    final StreamSubscription<HttpRequest>? requests = _requests;
    _requests = null;
    try {
      await requests?.cancel();
    } catch (_) {
      // The server stream is already closed; nothing to cancel.
    }
    await _errors.close();
  }

  void _listen() {
    _requests = _server.listen(
      _handleRequest,
      onError: (Object _) {
        _report(
          _refusal(
            ChoreiaErrorKind.internal,
            'gateway',
            'the loopback server failed',
          ),
        );
      },
    );
  }

  // ---------------------------------------------------------------------------
  // Request handling
  // ---------------------------------------------------------------------------

  Future<void> _handleRequest(HttpRequest request) async {
    // Bound the number of loopback connections the gateway keeps alive: the
    // admitted ones (active + queued) plus a small slack, everything else is
    // answered and closed immediately (SEC-5).
    if (_handling >=
        GatewayLimits.maxConcurrentRequests + GatewayLimits.maxQueuedRequests) {
      await _respondError(
        request,
        _refusal(
          ChoreiaErrorKind.network,
          'limit_connections',
          'too many concurrent requests',
          retryable: true,
        ),
      );
      return;
    }
    _handling++;
    try {
      if (_disposed) {
        await _respondError(
          request,
          _refusal(
            ChoreiaErrorKind.forbidden,
            'gateway_token',
            'the gateway session is closed',
          ),
        );
        return;
      }
      final InternetAddress? remote = request.connectionInfo?.remoteAddress;
      if (remote == null || !remote.isLoopback) {
        await _respondError(
          request,
          _refusal(
            ChoreiaErrorKind.forbidden,
            'origin_forbidden',
            'the gateway accepts loopback connections only',
          ),
        );
        return;
      }

      final _Target target = _authorize(request);
      if (target.refused) {
        await _respondError(
          request,
          _refusal(
            ChoreiaErrorKind.forbidden,
            'origin_forbidden',
            'the playlist references a foreign origin',
          ),
        );
        return;
      }

      await _acquire();
      try {
        await _forward(request, target.upstream!, target.tokenPrefix);
      } finally {
        _release();
      }
    } on ChoreiaError catch (error) {
      await _respondError(request, error);
    } catch (error) {
      await _respondError(request, _mapException(error));
    } finally {
      _handling--;
    }
  }

  /// Checks the token and parses the mirrored path.
  ///
  /// `request.uri` is used, never `requestedUri`: the latter is reconstructed
  /// from client-controlled forwarding headers and must not drive security
  /// decisions.
  _Target _authorize(HttpRequest request) {
    final Uri requestUri = request.uri;
    String rawPath = requestUri.path;
    String? pathToken;
    if (rawPath.startsWith('/t/')) {
      final int end = rawPath.indexOf('/', 3);
      if (end < 0) {
        throw _originRefusal();
      }
      try {
        pathToken = Uri.decodeComponent(rawPath.substring(3, end));
      } on FormatException {
        throw _originRefusal();
      }
      rawPath = rawPath.substring(end);
    }

    final String? headerToken = request.headers.value(HeaderPolicy.tokenHeader);
    final String? presented = headerToken ?? pathToken;
    if (presented == null || !_constantTimeEquals(presented, _token)) {
      throw _refusal(
        ChoreiaErrorKind.forbidden,
        'gateway_token',
        'the gateway token is missing or invalid',
      );
    }

    final String tokenPrefix = pathToken == null ? '' : '/t/$pathToken';
    if (rawPath.startsWith('/refused/')) {
      return _Target.refused();
    }
    if (!rawPath.startsWith('/up/')) {
      throw _originRefusal();
    }
    return _Target.upstream(
      _parseMirror(rawPath.substring(4), requestUri.query),
      tokenPrefix: tokenPrefix,
    );
  }

  /// Rebuilds the upstream URI from `/up/<scheme>/<host>/<port>/<path>`.
  ///
  /// The path and query are validated as raw text: the query is forwarded
  /// exactly (signed HLS URLs depend on it) and the host is never re-resolved.
  Uri _parseMirror(String rest, String rawQuery) {
    final int schemeEnd = rest.indexOf('/');
    if (schemeEnd <= 0) {
      throw _originRefusal();
    }
    final String scheme = rest.substring(0, schemeEnd).toLowerCase();
    final String afterScheme = rest.substring(schemeEnd + 1);

    final int hostEnd = afterScheme.indexOf('/');
    if (hostEnd <= 0) {
      throw _originRefusal();
    }
    final String hostSegment = afterScheme.substring(0, hostEnd);
    final String afterHost = afterScheme.substring(hostEnd + 1);

    final int portEnd = afterHost.indexOf('/');
    final String portSegment = portEnd < 0
        ? afterHost
        : afterHost.substring(0, portEnd);
    final String rawPath = portEnd < 0 ? '/' : afterHost.substring(portEnd);

    if (scheme != 'https' && scheme != 'http') {
      throw _refusal(
        ChoreiaErrorKind.unsupported,
        'scheme_refused',
        'the target scheme is not supported',
      );
    }

    String host;
    try {
      host = Uri.decodeComponent(hostSegment);
    } on FormatException {
      throw _originRefusal();
    }
    if (host.isEmpty) {
      throw _originRefusal();
    }
    final int? port = int.tryParse(portSegment);
    if (port == null || port < 1 || port > 65535) {
      throw _originRefusal();
    }
    if (rawPath.length + rawQuery.length > GatewayLimits.maxUrlBytes) {
      throw _originRefusal();
    }
    if (rawPath.contains('#') ||
        rawQuery.contains('#') ||
        rawPath.contains('\\') ||
        rawQuery.contains('\\')) {
      throw _originRefusal();
    }

    final String authority = host.contains(':')
        ? '[$host]:$port'
        : '$host:$port';
    final String querySuffix = rawQuery.isEmpty ? '' : '?$rawQuery';
    final Uri uri;
    try {
      uri = Uri.parse('$scheme://$authority$rawPath$querySuffix');
    } on FormatException {
      throw _originRefusal();
    }
    if (uri.host.isEmpty ||
        uri.userInfo.isNotEmpty ||
        uri.fragment.isNotEmpty) {
      throw _originRefusal();
    }
    // SEC-1: plain http is allowed only for loopback, judged on the parsed
    // and normalized host (IPv6 brackets are already stripped by [Uri]).
    if (uri.scheme.toLowerCase() == 'http' &&
        (!_source.allowLoopbackHttp || !_isLoopbackHost(uri.host))) {
      throw _refusal(
        ChoreiaErrorKind.unsupported,
        'scheme_refused',
        'http is allowed only for loopback hosts with allowLoopbackHttp',
      );
    }
    if (uri.scheme.toLowerCase() != _originScheme ||
        uri.host.toLowerCase() != _originHost ||
        uri.port != _originPort) {
      throw _originRefusal();
    }
    return uri;
  }

  /// Streams one request to the allowed origin.
  Future<void> _forward(
    HttpRequest incoming,
    Uri target,
    String tokenPrefix,
  ) async {
    final String method = incoming.method.toUpperCase();
    final bool isHead = method == 'HEAD';
    if (method != 'GET' && !isHead) {
      final HttpResponse refused = incoming.response
        ..statusCode = HttpStatus.methodNotAllowed
        ..headers.set(HttpHeaders.allowHeader, 'GET, HEAD');
      await refused.close();
      return;
    }

    final Stopwatch elapsed = Stopwatch()..start();
    final Map<String, String> hostHeaders = HeaderPolicy.hostHeaders(_source);
    final Map<String, String> engineHeaders = HeaderPolicy.engineRequestHeaders(
      incoming.headers,
    );

    Uri current = target;
    final Set<String> visited = <String>{};
    late final HttpClientResponse upstream;
    while (true) {
      if (elapsed.elapsed > GatewayLimits.maxRequestDuration) {
        throw _refusal(
          ChoreiaErrorKind.network,
          'body_timeout',
          'the request exceeded the time limit',
          retryable: true,
        );
      }
      visited.add(current.toString());
      HttpClientRequest upstreamRequest;
      try {
        upstreamRequest = await _client
            .openUrl(method, current)
            .timeout(GatewayLimits.headersTimeout);
      } on TimeoutException {
        throw _refusal(
          ChoreiaErrorKind.network,
          'headers_timeout',
          'the upstream did not answer in time',
          retryable: true,
        );
      }
      try {
        upstreamRequest.followRedirects = false;
        hostHeaders.forEach(upstreamRequest.headers.set);
        engineHeaders.forEach(upstreamRequest.headers.set);
      } catch (_) {
        // A refused header value must not leave the pending request open.
        upstreamRequest.abort();
        rethrow;
      }

      final HttpClientResponse response;
      try {
        response = await upstreamRequest.close().timeout(
          GatewayLimits.headersTimeout,
        );
      } on TimeoutException {
        throw _refusal(
          ChoreiaErrorKind.network,
          'headers_timeout',
          'the upstream did not answer in time',
          retryable: true,
        );
      }

      final String? location = _isRedirect(response.statusCode)
          ? response.headers.value(HttpHeaders.locationHeader)
          : null;
      if (location == null) {
        upstream = response;
        break;
      }
      if (visited.length > GatewayLimits.maxRedirects) {
        await _discard(response, elapsed);
        throw _refusal(
          ChoreiaErrorKind.internal,
          'gateway',
          'too many upstream redirects',
        );
      }
      final Uri next;
      try {
        next = current.resolve(location);
      } on FormatException {
        await _discard(response, elapsed);
        throw _refusal(
          ChoreiaErrorKind.forbidden,
          'redirect_foreign',
          'the upstream redirected to an unusable location',
        );
      }
      final String nextScheme = next.scheme.toLowerCase();
      if ((nextScheme != 'http' && nextScheme != 'https') ||
          nextScheme != _originScheme ||
          next.host.toLowerCase() != _originHost ||
          next.port != _originPort ||
          next.userInfo.isNotEmpty) {
        await _discard(response, elapsed);
        throw _refusal(
          ChoreiaErrorKind.forbidden,
          'redirect_foreign',
          'the upstream redirected to another origin',
        );
      }
      if (visited.contains(next.toString())) {
        await _discard(response, elapsed);
        throw _refusal(
          ChoreiaErrorKind.internal,
          'gateway',
          'upstream redirect loop',
        );
      }
      await _discard(response, elapsed);
      current = next;
    }

    final ChoreiaError? classified = _classifyStatus(upstream.statusCode);
    if (classified != null) {
      _report(classified);
    }
    await _relay(
      incoming,
      upstream,
      current,
      tokenPrefix: tokenPrefix,
      isHead: isHead,
      elapsed: elapsed,
    );
  }

  /// Sends the upstream response to the engine.
  ///
  /// Manifests and subtitles are buffered (with limits) so URIs can be
  /// rewritten; everything else is streamed chunk by chunk, awaiting the
  /// outgoing flush for backpressure.
  Future<void> _relay(
    HttpRequest incoming,
    HttpClientResponse upstream,
    Uri finalUrl, {
    required String tokenPrefix,
    required bool isHead,
    required Stopwatch elapsed,
  }) async {
    final HttpResponse out = incoming.response;
    final int status = upstream.statusCode;
    out.statusCode = status;
    HeaderPolicy.copyResponseHeaders(upstream.headers, out.headers);

    if (isHead) {
      await _closeQuietly(out);
      return;
    }
    if (status == HttpStatus.noContent || status == HttpStatus.notModified) {
      out.headers.removeAll(HttpHeaders.contentLengthHeader);
      await _closeQuietly(out);
      return;
    }

    final bool successful = status >= 200 && status < 300;
    if (successful && _isManifest(upstream, finalUrl)) {
      final Uint8List body = await _readBuffered(
        upstream,
        GatewayLimits.maxManifestBytes,
        code: 'limit_manifest',
        elapsed: elapsed,
      );
      final String text = utf8.decode(body, allowMalformed: true);
      final String rewritten = _rewriteManifest(text, finalUrl, tokenPrefix);
      await _writeBuffered(out, utf8.encode(rewritten));
      return;
    }
    if (_isSubtitle(upstream, finalUrl)) {
      final Uint8List body = await _readBuffered(
        upstream,
        GatewayLimits.maxSubtitleBytes,
        code: 'limit_subtitle',
        elapsed: elapsed,
      );
      await _writeBuffered(out, body);
      return;
    }

    final int declared = upstream.contentLength;
    if (declared > GatewayLimits.maxSegmentBytes) {
      throw _refusal(
        ChoreiaErrorKind.corrupt,
        'limit_body',
        'the upstream body is larger than the segment limit',
      );
    }
    if (declared >= 0) {
      out.contentLength = declared;
    }
    int received = 0;
    try {
      await for (final List<int> chunk in upstream.timeout(
        GatewayLimits.bodyIdleTimeout,
      )) {
        received += chunk.length;
        if (received > GatewayLimits.maxSegmentBytes) {
          throw _refusal(
            ChoreiaErrorKind.corrupt,
            'limit_body',
            'the upstream body exceeded the segment limit',
          );
        }
        if (elapsed.elapsed > GatewayLimits.maxRequestDuration) {
          throw _refusal(
            ChoreiaErrorKind.network,
            'body_timeout',
            'the request exceeded the time limit',
            retryable: true,
          );
        }
        try {
          out.add(chunk);
          await out.flush();
        } catch (_) {
          throw const _ClientWriteFailure();
        }
      }
      if (declared >= 0 && received != declared) {
        throw _refusal(
          ChoreiaErrorKind.corrupt,
          'truncated',
          'the upstream body ended early',
          retryable: true,
        );
      }
      try {
        await out.close();
      } catch (_) {
        throw const _ClientWriteFailure();
      }
    } on _ClientWriteFailure {
      // After dispose the teardown itself aborts the sockets; that is not a
      // failure worth reporting over the awaited `disposed` refusal.
      if (!_disposed) {
        _report(
          _refusal(
            ChoreiaErrorKind.internal,
            'client_write',
            'the engine closed the loopback connection',
          ),
        );
      }
      await _abortResponse(out);
    } catch (error) {
      if (!_disposed) {
        _report(
          error is TimeoutException
              ? _refusal(
                  ChoreiaErrorKind.network,
                  'body_timeout',
                  'the upstream stalled',
                  retryable: true,
                )
              : _mapException(error),
        );
      }
      await _abortResponse(out);
    }
  }

  /// Writes a complete buffered body; a failure here is the engine's socket,
  /// not an upstream error.
  Future<void> _writeBuffered(HttpResponse out, Uint8List bytes) async {
    try {
      out.contentLength = bytes.length;
      out.add(bytes);
      await out.close();
    } catch (_) {
      _report(
        _refusal(
          ChoreiaErrorKind.internal,
          'client_write',
          'the engine closed the loopback connection',
        ),
      );
      await _abortResponse(out);
    }
  }

  Future<void> _closeQuietly(HttpResponse out) async {
    try {
      await out.close();
    } catch (_) {
      // The engine went away; there is nobody left to answer.
    }
  }

  /// Buffers [upstream] up to [limit] bytes, naming overflows with [code].
  ///
  /// The request deadline applies here too: a slowly dripping manifest cannot
  /// hold a concurrency slot forever.
  Future<Uint8List> _readBuffered(
    HttpClientResponse upstream,
    int limit, {
    required String code,
    required Stopwatch elapsed,
  }) async {
    if (upstream.contentLength > limit) {
      throw _refusal(
        ChoreiaErrorKind.corrupt,
        code,
        'the response is larger than the $limit byte limit',
      );
    }
    final BytesBuilder builder = BytesBuilder(copy: false);
    await for (final List<int> chunk in upstream.timeout(
      GatewayLimits.bodyIdleTimeout,
    )) {
      if (elapsed.elapsed > GatewayLimits.maxRequestDuration) {
        throw _refusal(
          ChoreiaErrorKind.network,
          'body_timeout',
          'the request exceeded the time limit',
          retryable: true,
        );
      }
      builder.add(chunk);
      if (builder.length > limit) {
        throw _refusal(
          ChoreiaErrorKind.corrupt,
          code,
          'the response exceeds the $limit byte limit',
        );
      }
    }
    return builder.takeBytes();
  }

  /// Closes a partially written response, tearing the connection down.
  ///
  /// When the body is shorter than the declared `Content-Length`, `close()`
  /// completes with an error; the HTTP server's done-handler destroys the
  /// socket on that error, which is exactly what the engine must observe.
  /// `detachSocket()` cannot be used here: it refuses after the headers have
  /// been sent and would leave the connection open.
  Future<void> _abortResponse(HttpResponse out) async {
    try {
      await out.close();
    } catch (_) {
      // Expected for an aborted body; the connection is already gone.
    }
  }

  /// Drains the body of a redirect response without ever holding the slot
  /// past the request deadline.
  ///
  /// The body is optional, so failures are swallowed - but a peer that drips
  /// bytes forever is cut off by [GatewayLimits.maxRequestDuration] and the
  /// subscription is cancelled.
  Future<void> _discard(HttpClientResponse response, Stopwatch elapsed) async {
    try {
      await for (final List<int> _ in response.timeout(
        GatewayLimits.bodyIdleTimeout,
      )) {
        if (elapsed.elapsed > GatewayLimits.maxRequestDuration) {
          break;
        }
      }
    } catch (_) {
      // The redirect body is optional; failures are not the caller's.
    }
  }

  // ---------------------------------------------------------------------------
  // Concurrency
  // ---------------------------------------------------------------------------

  Future<void> _acquire() {
    if (_disposed) {
      throw ChoreiaError.disposed();
    }
    if (_active < GatewayLimits.maxConcurrentRequests) {
      _active++;
      return Future<void>.value();
    }
    if (_waiters.length >= GatewayLimits.maxQueuedRequests) {
      throw _refusal(
        ChoreiaErrorKind.network,
        'limit_connections',
        'too many concurrent requests',
        retryable: true,
      );
    }
    final Completer<void> waiter = Completer<void>();
    _waiters.add(waiter);
    return waiter.future;
  }

  void _release() {
    if (_waiters.isNotEmpty) {
      final Completer<void> waiter = _waiters.removeFirst();
      if (!waiter.isCompleted) {
        waiter.complete();
      }
    } else if (_active > 0) {
      _active--;
    }
  }

  // ---------------------------------------------------------------------------
  // HLS manifest rewriting
  // ---------------------------------------------------------------------------

  /// Rewrites URI references of an HLS playlist so the engine stays on the
  /// gateway (IF-6):
  ///
  /// * same-origin absolute, protocol-relative and root-relative URIs are
  ///   replaced by their mirrored path;
  /// * foreign URIs are replaced by a `/refused/...` path that always answers
  ///   403, so the engine never receives a working foreign URL;
  /// * plain relative URIs are left alone: the mirror preserves the directory
  ///   structure, so they resolve inside the gateway.
  ///
  /// Only URI strings are rewritten - tags are never interpreted or executed
  /// (SEC-6). Deterministic and idempotent: a mirrored path is left as is.
  String _rewriteManifest(String text, Uri base, String tokenPrefix) {
    String body = text;
    if (body.startsWith('\uFEFF')) {
      body = body.substring(1);
    }
    final List<String> lines = body.split('\n');
    if (lines.length > GatewayLimits.maxManifestLines) {
      throw _refusal(
        ChoreiaErrorKind.corrupt,
        'limit_manifest',
        'the manifest has too many lines',
      );
    }
    final String first = lines.isEmpty ? '' : lines.first.trim();
    if (!first.startsWith('#EXTM3U')) {
      throw _refusal(
        ChoreiaErrorKind.corrupt,
        'not_playlist',
        'the response is not an HLS playlist',
      );
    }
    for (int i = 0; i < lines.length; i++) {
      final String original = lines[i];
      final bool hasCr = original.endsWith('\r');
      final String line = hasCr
          ? original.substring(0, original.length - 1)
          : original;
      final String rewritten = _rewriteManifestLine(line, base, tokenPrefix);
      lines[i] = hasCr ? '$rewritten\r' : rewritten;
    }
    return lines.join('\n');
  }

  String _rewriteManifestLine(String line, Uri base, String tokenPrefix) {
    final String trimmed = line.trim();
    if (trimmed.isEmpty) {
      return line;
    }
    if (trimmed.startsWith('#')) {
      if (!line.contains('URI="')) {
        return line;
      }
      return line.replaceAllMapped(_uriAttribute, (Match match) {
        final String value = match.group(1) ?? '';
        return 'URI="${_rewriteManifestUri(value, base, tokenPrefix)}"';
      });
    }
    return _rewriteManifestUri(trimmed, base, tokenPrefix);
  }

  String _rewriteManifestUri(String value, Uri base, String tokenPrefix) {
    if (value.isEmpty || value.startsWith('#')) {
      return value;
    }
    final String withoutToken =
        tokenPrefix.isNotEmpty && value.startsWith('$tokenPrefix/')
        ? value.substring(tokenPrefix.length)
        : value;
    if (withoutToken.startsWith('/up/') ||
        withoutToken.startsWith('/refused/')) {
      return value;
    }
    if (value.contains('\\')) {
      // Many engines normalize '\' to '/', which would turn an apparently
      // relative URI into a foreign absolute one: never hand it over.
      return '$tokenPrefix${_refusedPathFor('backslash')}';
    }

    final bool hasScheme = _schemePattern.hasMatch(value);
    final bool protocolRelative = value.startsWith('//');
    final bool rootRelative = value.startsWith('/') && !protocolRelative;
    if (!hasScheme && !protocolRelative && !rootRelative) {
      return value;
    }

    final Uri resolved;
    try {
      resolved = base.resolve(value);
    } on FormatException {
      return value;
    }

    final String scheme = resolved.scheme.toLowerCase();
    final bool sameOrigin =
        (scheme == 'http' || scheme == 'https') &&
        scheme == _originScheme &&
        resolved.host.toLowerCase() == _originHost &&
        resolved.port == _originPort;
    if (sameOrigin) {
      return '$tokenPrefix${_mirrorPath(resolved)}';
    }
    return '$tokenPrefix${_refusedPath(resolved)}';
  }

  /// Path of the always-refusing route for a foreign URI.
  String _refusedPath(Uri foreign) {
    final String label = foreign.hasAuthority
        ? '${foreign.scheme.toLowerCase()}://'
              '${foreign.host.toLowerCase()}:${foreign.port}'
        : '${foreign.scheme.toLowerCase()}:opaque';
    return _refusedPathFor(label);
  }

  String _refusedPathFor(String label) {
    return '/refused/${base64UrlEncode(utf8.encode(label)).replaceAll('=', '')}';
  }

  /// Mirrored path of [upstream] (host percent-encoded, effective port).
  String _mirrorPath(Uri upstream) {
    final String scheme = upstream.scheme.toLowerCase();
    final String host = Uri.encodeComponent(upstream.host);
    final String path = upstream.path.isEmpty ? '/' : upstream.path;
    final String query = upstream.hasQuery ? '?${upstream.query}' : '';
    return '/up/$scheme/$host/${upstream.port}$path$query';
  }

  // ---------------------------------------------------------------------------
  // Responses and mapping
  // ---------------------------------------------------------------------------

  Future<void> _respondError(HttpRequest request, ChoreiaError error) async {
    _report(error);
    final HttpResponse response = request.response;
    try {
      response
        ..statusCode = _statusFor(error.code)
        ..headers.clear();
      response.headers.contentType = ContentType.text;
      if (error.retryable) {
        response.headers.set(HttpHeaders.retryAfterHeader, '1');
      }
      final Uint8List body = utf8.encode('${error.code}\n');
      response.contentLength = body.length;
      if (request.method != 'HEAD') {
        response.add(body);
      }
      await response.close();
    } catch (_) {
      // The response is committed or the peer is gone: nothing left to send.
    }
  }

  static int _statusFor(String code) {
    switch (code) {
      case 'gateway_token':
      case 'origin_forbidden':
      case 'redirect_foreign':
        return HttpStatus.forbidden;
      case 'scheme_refused':
        return HttpStatus.badRequest;
      case 'limit_connections':
        return HttpStatus.serviceUnavailable;
      case 'connect_timeout':
      case 'headers_timeout':
      case 'body_timeout':
        return HttpStatus.gatewayTimeout;
      case 'disposed':
      case 'gateway':
        return HttpStatus.internalServerError;
      default:
        return HttpStatus.badGateway;
    }
  }

  /// Maps an upstream status to the named failure the controller records,
  /// or `null` when the status is not an error.
  static ChoreiaError? _classifyStatus(int status) {
    if (status >= 200 && status < 400) {
      return null;
    }
    switch (status) {
      case 401:
        return _refusal(
          ChoreiaErrorKind.forbidden,
          'upstream_unauthorized',
          'the upstream requires authorization',
        );
      case 403:
        return _refusal(
          ChoreiaErrorKind.forbidden,
          'upstream_forbidden',
          'the upstream refused the request',
        );
      case 404:
      case 410:
        return _refusal(
          ChoreiaErrorKind.notFound,
          'upstream_not_found',
          'the upstream has no such resource',
        );
      case 405:
        return _refusal(
          ChoreiaErrorKind.unsupported,
          'upstream_method',
          'the upstream does not support the method',
        );
      case 415:
        return _refusal(
          ChoreiaErrorKind.unsupported,
          'upstream_media_type',
          'the upstream does not support the media type',
        );
      case 429:
      case 503:
        return _refusal(
          ChoreiaErrorKind.network,
          'upstream_busy',
          'the upstream is busy',
          retryable: true,
        );
      default:
        if (status >= 500) {
          return _refusal(
            ChoreiaErrorKind.network,
            'upstream_5xx',
            'the upstream failed',
            retryable: status != 501,
          );
        }
        return null;
    }
  }

  /// Maps an arbitrary error to a named failure without leaking secrets.
  static ChoreiaError _mapException(Object error) {
    if (error is ChoreiaError) {
      return error;
    }
    if (error is PinMismatchException) {
      return _refusal(
        ChoreiaErrorKind.network,
        'pin_mismatch',
        'the server certificate does not match the pinned certificate',
      );
    }
    if (error is TimeoutException) {
      return _refusal(
        ChoreiaErrorKind.network,
        'headers_timeout',
        'the upstream did not answer in time',
        retryable: true,
      );
    }
    if (error is TlsException) {
      return _refusal(
        ChoreiaErrorKind.network,
        'tls_handshake',
        'the TLS handshake with the upstream failed',
      );
    }
    if (error is SocketException) {
      // HttpClient.connectionTimeout surfaces as a SocketException with a
      // "timed out" message, not as a TimeoutException (dart:_http).
      final bool timedOut = error.message.toLowerCase().contains('timed out');
      return _refusal(
        ChoreiaErrorKind.network,
        timedOut ? 'connect_timeout' : 'connect',
        timedOut
            ? 'the upstream connection timed out'
            : 'the upstream is unreachable',
        retryable: true,
      );
    }
    if (error is HttpException) {
      return _refusal(
        ChoreiaErrorKind.corrupt,
        'truncated',
        'the upstream connection broke',
        retryable: true,
      );
    }
    return _refusal(
      ChoreiaErrorKind.internal,
      'gateway',
      'the media gateway failed',
    );
  }

  static ChoreiaError _refusal(
    ChoreiaErrorKind kind,
    String code,
    String message, {
    bool retryable = false,
  }) {
    return ChoreiaError(
      kind: kind,
      code: code,
      message: message,
      retryable: retryable,
    );
  }

  static ChoreiaError _originRefusal() {
    return _refusal(
      ChoreiaErrorKind.forbidden,
      'origin_forbidden',
      'the target origin is not the one the host allowed',
    );
  }

  void _report(ChoreiaError error) {
    _lastError = error;
    if (!_errors.isClosed) {
      _errors.add(error);
    }
  }

  // ---------------------------------------------------------------------------
  // Small helpers
  // ---------------------------------------------------------------------------

  static bool _isRedirect(int status) {
    return status == HttpStatus.movedPermanently ||
        status == HttpStatus.found ||
        status == HttpStatus.seeOther ||
        status == HttpStatus.temporaryRedirect ||
        status == HttpStatus.permanentRedirect;
  }

  static bool _isManifest(HttpClientResponse response, Uri url) {
    final String? mime = response.headers.contentType?.mimeType.toLowerCase();
    if (mime != null && _manifestMimeTypes.contains(mime)) {
      return true;
    }
    return url.path.toLowerCase().endsWith('.m3u8');
  }

  static bool _isSubtitle(HttpClientResponse response, Uri url) {
    final String? mime = response.headers.contentType?.mimeType.toLowerCase();
    if (mime == 'text/vtt' ||
        mime == 'application/x-subrip' ||
        mime == 'text/srt') {
      return true;
    }
    final String path = url.path.toLowerCase();
    return path.endsWith('.vtt') || path.endsWith('.srt');
  }

  static bool _isLoopbackHost(String host) {
    final String normalized = host.toLowerCase();
    return normalized == 'localhost' ||
        normalized == '127.0.0.1' ||
        normalized == '::1';
  }

  static bool _constantTimeEquals(String a, String b) {
    if (a.length != b.length) {
      return false;
    }
    int mismatch = 0;
    for (int i = 0; i < a.length; i++) {
      mismatch |= a.codeUnitAt(i) ^ b.codeUnitAt(i);
    }
    return mismatch == 0;
  }

  static const Set<String> _manifestMimeTypes = <String>{
    'application/vnd.apple.mpegurl',
    'audio/mpegurl',
    'application/x-mpegurl',
  };

  static final RegExp _uriAttribute = RegExp(r'URI="([^"]*)"');
  static final RegExp _schemePattern = RegExp(r'^[a-zA-Z][a-zA-Z0-9+.\-]*:');
}

/// The engine's side of the loopback connection failed mid-response.
///
/// Kept apart from upstream failures so a client hang-up is never reported as
/// a network error of the host's server.
final class _ClientWriteFailure implements Exception {
  const _ClientWriteFailure();
}

/// Parsed form of one incoming gateway request.
final class _Target {
  _Target.upstream(this.upstream, {required this.tokenPrefix})
    : refused = false;

  _Target.refused() : upstream = null, refused = true, tokenPrefix = '';

  final Uri? upstream;
  final bool refused;
  final String tokenPrefix;
}
