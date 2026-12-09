// SPDX-License-Identifier: MIT

import 'errors.dart';
import 'subtitle_source.dart';

/// One media item the host wants to play (IF-3).
///
/// Everything network-related the player may touch comes from here: the
/// address, the HTTP headers, the certificate pin and the subtitles. The
/// player never opens addresses the host did not provide (IF-6).
final class MediaSource {
  MediaSource({
    required this.url,
    Map<String, String> headers = const <String, String>{},
    this.certSha256,
    this.contentTypeHint,
    this.subtitles,
    this.startPosition = Duration.zero,
    this.allowCookies = false,
    this.allowLoopbackHttp = false,
  }) : headers = Map<String, String>.unmodifiable(headers);

  /// Maximum accepted [url] length in characters (SEC-5).
  static const int maxUrlLength = 8 * 1024;

  /// Maximum accepted HTTP header name length (SEC-5).
  static const int maxHeaderNameLength = 256;

  /// Maximum accepted HTTP header value length (SEC-5).
  static const int maxHeaderValueLength = 8 * 1024;

  /// Maximum number of host-supplied HTTP headers (SEC-5).
  static const int maxHeaderCount = 64;

  /// Header names the host may forward to its server (SEC-2).
  ///
  /// `Cookie` is forwarded only when [allowCookies] is set.
  static const Set<String> allowedHeaderNames = <String>{
    'authorization',
    'user-agent',
    'referer',
  };

  /// Media address; absolute, `https` (or `http` for loopback only).
  final Uri url;

  /// Extra HTTP headers sent to the host's server (e.g. `Authorization`).
  ///
  /// Unmodifiable copy of what the host passed: later mutation of the
  /// original map does not affect this source. Only [allowedHeaderNames]
  /// (plus `Cookie` with [allowCookies]) reach the network layer, which never
  /// logs values.
  final Map<String, String> headers;

  /// SHA-256 of the server certificate's DER form, hex (IF-3, IF-4).
  ///
  /// `null` means system trust (CA). Never logged or shown (SEC-3).
  final String? certSha256;

  /// Optional MIME type hint for the media payload.
  final String? contentTypeHint;

  /// Optional subtitles: an external URL or inline VTT/SRT text.
  final SubtitleSource? subtitles;

  /// Where playback starts (resume position).
  final Duration startPosition;

  /// Whether host cookies may be forwarded to the server (SEC-2).
  final bool allowCookies;

  /// Whether `http` (not `https`) is allowed for loopback addresses.
  ///
  /// Omnistash serves media from `http://127.0.0.1:<port>` during local
  /// development; anything non-loopback must stay `https` (SEC-1).
  final bool allowLoopbackHttp;

  /// The pin in trimmed lowercase hex, or `null` when system trust is used.
  String? get normalizedCertSha256 => certSha256?.trim().toLowerCase();

  /// Copy with the given fields replaced.
  ///
  /// A `null` argument keeps the current value (including for the nullable
  /// fields), so a retry can change just the start position without losing the
  /// pin or the headers.
  MediaSource copyWith({
    Uri? url,
    Map<String, String>? headers,
    String? certSha256,
    String? contentTypeHint,
    SubtitleSource? subtitles,
    Duration? startPosition,
    bool? allowCookies,
    bool? allowLoopbackHttp,
  }) {
    return MediaSource(
      url: url ?? this.url,
      headers: headers ?? this.headers,
      certSha256: certSha256 ?? this.certSha256,
      contentTypeHint: contentTypeHint ?? this.contentTypeHint,
      subtitles: subtitles ?? this.subtitles,
      startPosition: startPosition ?? this.startPosition,
      allowCookies: allowCookies ?? this.allowCookies,
      allowLoopbackHttp: allowLoopbackHttp ?? this.allowLoopbackHttp,
    );
  }

  /// Validates this source against the public contract.
  ///
  /// Throws [ChoreiaError] with a stable code on refusal. Messages never
  /// contain the URL, header values, the pin or the token (SEC-3).
  void validate() {
    _validateUrl(url, field: 'url');

    if (startPosition < Duration.zero) {
      throw ChoreiaError(
        kind: ChoreiaErrorKind.unsupported,
        code: 'invalid_position',
        message: 'startPosition: must not be negative',
      );
    }

    final String? pin = certSha256;
    if (pin != null && !_pinPattern.hasMatch(pin.trim())) {
      throw ChoreiaError(
        kind: ChoreiaErrorKind.unsupported,
        code: 'pin_format',
        message:
            'certSha256: expected 64 hex characters of a sha256 DER digest',
      );
    }

    if (headers.length > maxHeaderCount) {
      throw ChoreiaError(
        kind: ChoreiaErrorKind.unsupported,
        code: 'limit_headers',
        message: 'headers: at most $maxHeaderCount entries are accepted',
      );
    }
    headers.forEach((String name, String value) {
      if (name.isEmpty ||
          name.length > maxHeaderNameLength ||
          !_headerNamePattern.hasMatch(name)) {
        throw ChoreiaError(
          kind: ChoreiaErrorKind.unsupported,
          code: 'invalid_header',
          message: 'headers: invalid header name',
        );
      }
      if (value.length > maxHeaderValueLength) {
        throw ChoreiaError(
          kind: ChoreiaErrorKind.unsupported,
          code: 'limit_headers',
          message:
              'headers: value longer than $maxHeaderValueLength characters',
        );
      }
      if (value.contains('\r') ||
          value.contains('\n') ||
          value.contains('\u0000')) {
        throw ChoreiaError(
          kind: ChoreiaErrorKind.unsupported,
          code: 'invalid_header',
          message: 'headers: header value must not contain control characters',
        );
      }
    });
    for (final String name in headers.keys) {
      final String normalized = name.toLowerCase();
      final bool allowed =
          allowedHeaderNames.contains(normalized) ||
          (normalized == 'cookie' && allowCookies);
      if (!allowed) {
        throw ChoreiaError(
          kind: ChoreiaErrorKind.unsupported,
          code: 'header_refused',
          message: normalized == 'cookie'
              ? 'headers: Cookie requires allowCookies'
              : 'headers: only Authorization, User-Agent and Referer are '
                    'forwarded',
        );
      }
    }

    switch (subtitles) {
      case null:
        break;
      case SubtitleUrlSource(url: final Uri subtitleUrl):
        _validateUrl(subtitleUrl, field: 'subtitles.url');
      case SubtitleTextSource(text: final String text):
        if (text.trim().isEmpty) {
          throw ChoreiaError(
            kind: ChoreiaErrorKind.unsupported,
            code: 'invalid_subtitle',
            message: 'subtitles.text: must not be empty',
          );
        }
    }
  }

  static final RegExp _pinPattern = RegExp(r'^[0-9a-fA-F]{64}$');

  static final RegExp _headerNamePattern = RegExp(
    r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$",
  );

  void _validateUrl(Uri value, {required String field}) {
    final String text = value.toString();
    if (text.isEmpty || !value.hasScheme) {
      throw ChoreiaError(
        kind: ChoreiaErrorKind.unsupported,
        code: 'invalid_url',
        message: '$field: an absolute URL is required',
      );
    }
    if (text.length > maxUrlLength) {
      throw ChoreiaError(
        kind: ChoreiaErrorKind.unsupported,
        code: 'limit_url',
        message: '$field: longer than $maxUrlLength characters',
      );
    }
    final String scheme = value.scheme.toLowerCase();
    if (scheme != 'https' && scheme != 'http') {
      throw ChoreiaError(
        kind: ChoreiaErrorKind.unsupported,
        code: 'scheme_refused',
        message: '$field: only https is supported',
      );
    }
    if (value.host.isEmpty) {
      throw ChoreiaError(
        kind: ChoreiaErrorKind.unsupported,
        code: 'invalid_url',
        message: '$field: an absolute URL with a host is required',
      );
    }
    if (value.userInfo.isNotEmpty) {
      throw ChoreiaError(
        kind: ChoreiaErrorKind.unsupported,
        code: 'invalid_url',
        message: '$field: credentials in the URL are not allowed',
      );
    }
    if (scheme == 'http') {
      if (!allowLoopbackHttp) {
        throw ChoreiaError(
          kind: ChoreiaErrorKind.unsupported,
          code: 'scheme_refused',
          message:
              '$field: http is allowed only for loopback addresses; '
              'set allowLoopbackHttp',
        );
      }
      if (!_isLoopbackHost(value.host)) {
        throw ChoreiaError(
          kind: ChoreiaErrorKind.unsupported,
          code: 'scheme_refused',
          message:
              '$field: http is allowed only for loopback hosts '
              '(localhost, 127.0.0.1, ::1)',
        );
      }
    }
  }

  static bool _isLoopbackHost(String host) {
    final String normalized = host.toLowerCase();
    return normalized == 'localhost' ||
        normalized == '127.0.0.1' ||
        normalized == '::1';
  }
}
