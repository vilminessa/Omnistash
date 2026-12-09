// SPDX-License-Identifier: MIT

import 'dart:io';

import '../api/media_source.dart';

/// Header policy of the loopback gateway (SEC-2).
///
/// Only named headers cross the gateway in either direction:
///
/// * host -> upstream: `Authorization`, `User-Agent`, `Referer`, and `Cookie`
///   only when the host opted in ([MediaSource.allowCookies]);
/// * engine -> upstream: conditional/range request headers; `Accept-Encoding`
///   is always replaced by `identity` so the proxy stays transparent;
/// * upstream -> engine: representation metadata, never `Set-Cookie`,
///   `Location` or hop-by-hop headers.
///
/// Header *values* never reach a log: [describeHeader] and [redactUrl] are the
/// only rendering helpers and they print names and redacted placeholders.
abstract final class HeaderPolicy {
  /// Header carrying the per-session gateway token.
  static const String tokenHeader = 'X-Choreia-Token';

  /// Placeholder written instead of a header value or a token.
  static const String redacted = '<redacted>';

  /// Host headers forwarded to the upstream server (SEC-2).
  static const Set<String> hostHeaderNames = <String>{
    'authorization',
    'user-agent',
    'referer',
  };

  /// `Cookie` is forwarded only when the host allowed it.
  static const String cookieHeaderName = 'cookie';

  /// Engine request headers forwarded upstream.
  ///
  /// `Accept-Encoding` is listed but always overwritten with `identity` by
  /// [engineRequestHeaders] (transparent proxying).
  static const Set<String> engineRequestHeaderNames = <String>{
    'range',
    'if-range',
    'if-none-match',
    'if-modified-since',
    'accept',
    'accept-encoding',
  };

  /// Upstream response headers forwarded to the engine.
  static const Set<String> responseHeaderNames = <String>{
    'content-type',
    'content-length',
    'content-range',
    'accept-ranges',
    'etag',
    'last-modified',
    'cache-control',
    'expires',
  };

  /// Headers taken from [source] and sent on every upstream request.
  ///
  /// Names are lower-cased; `Cookie` is included only when the source allows
  /// cookies. Anything else the host passed is dropped, not forwarded.
  static Map<String, String> hostHeaders(MediaSource source) {
    final Map<String, String> out = <String, String>{};
    source.headers.forEach((String name, String value) {
      final String normalized = name.toLowerCase();
      if (hostHeaderNames.contains(normalized) ||
          (normalized == cookieHeaderName && source.allowCookies)) {
        out[normalized] = value;
      }
    });
    return out;
  }

  /// Headers taken from an engine request and sent upstream.
  ///
  /// `Accept-Encoding` is always `identity`: automatic decompression is off,
  /// so `Content-Length` and ranges stay transparent. `Referer` and the token
  /// header are never forwarded (the engine's referer would leak the token).
  static Map<String, String> engineRequestHeaders(HttpHeaders headers) {
    final Map<String, String> out = <String, String>{};
    for (final String name in engineRequestHeaderNames) {
      if (name == 'accept-encoding') {
        continue;
      }
      final String? value = headers.value(name);
      if (value != null && value.length <= _maxHeaderValueLength) {
        out[name] = value;
      }
    }
    out['accept-encoding'] = 'identity';
    return out;
  }

  /// Copies the allowed upstream response headers from [from] into [to].
  ///
  /// `Set-Cookie`, `Location` and hop-by-hop headers never reach the engine.
  static void copyResponseHeaders(HttpHeaders from, HttpHeaders to) {
    for (final String name in responseHeaderNames) {
      final List<String>? values = from[name];
      if (values == null) {
        continue;
      }
      for (final String value in values) {
        to.add(name, value);
      }
    }
  }

  /// Safe rendering of one header for a log: the name and a placeholder.
  ///
  /// [value] is accepted so call sites can pass what they have, but it is
  /// never included in the result (SEC-2).
  static String describeHeader(String name, String value) {
    return '${name.toLowerCase()}: $redacted';
  }

  /// Safe rendering of [url] for a log: no query values, no user info and
  /// every occurrence of [token] (or of a path segment that looks like the
  /// session token) replaced by `<token>` (SEC-3).
  static String redactUrl(Uri url, {String? token}) {
    String path = url.path;
    if (token != null && token.isNotEmpty) {
      path = path.replaceAll(token, '<token>');
    }
    final String port = url.hasPort ? ':${url.port}' : '';
    return '${url.scheme.toLowerCase()}://${url.host.toLowerCase()}$port$path';
  }

  static const int _maxHeaderValueLength = MediaSource.maxHeaderValueLength;
}
