// SPDX-License-Identifier: MIT

/// Machine-readable error category (FR-15).
///
/// The text of a failure may come from the server, but the category and the
/// stable code do not depend on it (NFR-5).
enum ChoreiaErrorKind {
  /// Address unreachable, TLS handshake or pin failure, timeouts.
  network,

  /// The server answered 404/410.
  notFound,

  /// The server answered 401/403.
  forbidden,

  /// The format, codec or URL scheme is not supported.
  unsupported,

  /// The stream is broken: truncated body, bad manifest, decoder garbage.
  corrupt,

  /// Anything that is neither the caller's nor the server's fault; never
  /// exposes paths, tokens or stack traces.
  internal,
}

/// A named Choreia failure: stable [code], optional server [message] and a
/// [retryable] hint for the "retry" button (FR-15, FR-17).
///
/// [message] is sanitized: control characters are stripped and the text is
/// capped at [maxMessageLength] characters. Callers that handle secrets (a
/// certificate pin, an authorization token) must pass them through [redact]
/// before surfacing the error (SEC-3).
final class ChoreiaError implements Exception {
  ChoreiaError({
    required this.kind,
    required this.code,
    String? message,
    this.retryable = false,
  }) : assert(code != '', 'code must be a stable non-empty identifier'),
       message = _sanitize(message);

  /// Named refusal for calls made after the player was disposed (IF-5).
  factory ChoreiaError.disposed() {
    return ChoreiaError(
      kind: ChoreiaErrorKind.internal,
      code: 'disposed',
      message: 'the player is disposed',
    );
  }

  /// Upper bound for [message] length; longer texts are truncated.
  static const int maxMessageLength = 300;

  /// Failure category (FR-15).
  final ChoreiaErrorKind kind;

  /// Stable machine-readable code; independent of [message] (NFR-5).
  final String code;

  /// Sanitized diagnostic text, usually from the server, or `null`.
  final String? message;

  /// Whether retrying from the current position may succeed (FR-17).
  final bool retryable;

  /// Copy with every occurrence of [secrets] replaced by `<redacted>`.
  ///
  /// Matching is case-insensitive, so a lowercase hex pin is removed even
  /// when it was formatted in upper case inside the message (SEC-3).
  ChoreiaError redact(Iterable<String> secrets) {
    String? redacted = message;
    for (final String secret in secrets) {
      final String? current = redacted;
      if (current == null || secret.isEmpty) {
        continue;
      }
      redacted = current.replaceAll(
        RegExp(RegExp.escape(secret), caseSensitive: false),
        '<redacted>',
      );
    }
    return ChoreiaError(
      kind: kind,
      code: code,
      message: redacted,
      retryable: retryable,
    );
  }

  /// Control characters, bidi overrides and zero-width characters; they can
  /// spoof log or UI output, so they never survive into [message].
  static final RegExp _forbiddenCharacters = RegExp(
    r'[\u0000-\u001F\u007F-\u009F\u00AD\u061C\u200B-\u200F'
    r'\u202A-\u202E\u2060\u2066-\u2069\uFEFF]',
  );

  static String? _sanitize(String? message) {
    if (message == null) {
      return null;
    }
    final String cleaned = message.replaceAll(_forbiddenCharacters, ' ').trim();
    if (cleaned.isEmpty) {
      return null;
    }
    if (cleaned.length <= maxMessageLength) {
      return cleaned;
    }
    return '${cleaned.substring(0, maxMessageLength)}…';
  }

  @override
  String toString() {
    final String suffix = message == null ? '' : ': $message';
    return 'ChoreiaError(${kind.name}, $code$suffix)';
  }
}
