// SPDX-License-Identifier: MIT

import 'dart:math';

import '../api/errors.dart';

/// Backoff policy for automatic reconnects after retryable failures (FR-4).
///
/// Delays grow exponentially from [baseDelay] (`baseDelay * 2^(attempt-1)`),
/// are capped at [maxDelay] and are spread by a ±[jitter] fraction, so a
/// fleet of players does not reconnect in lockstep. A server hint overrides
/// the computed delay: [retryAfterOf] extracts it from a named error and
/// [delayFor] honours it up to [maxRetryAfter]. A longer hint makes
/// [delayFor] return `null`: the address is treated as dead and the
/// controller stops reconnecting instead of hammering it (FR-4).
///
/// The policy is immutable after construction except for its private random
/// source; pass [seed] to make the jitter reproducible in tests and
/// `jitter: 0` to remove it entirely.
final class RetryPolicy {
  RetryPolicy({
    this.maxAttempts = 5,
    this.baseDelay = const Duration(milliseconds: 200),
    this.maxDelay = const Duration(seconds: 5),
    this.maxRetryAfter = const Duration(seconds: 30),
    this.jitter = 0.2,
    int? seed,
  }) : _random = Random(seed),
       assert(maxAttempts >= 0, 'maxAttempts must not be negative'),
       assert(!baseDelay.isNegative, 'baseDelay must not be negative'),
       assert(!maxDelay.isNegative, 'maxDelay must not be negative'),
       assert(!maxRetryAfter.isNegative, 'maxRetryAfter must not be negative'),
       assert(jitter >= 0 && jitter <= 1, 'jitter must be within [0, 1]');

  /// Reconnect attempts after one failure before the error becomes terminal.
  ///
  /// `0` disables automatic reconnects: the first failure is final and the
  /// host retries through [ChoreiaController.open] (FR-17).
  final int maxAttempts;

  /// Delay of the first reconnect; doubles with every further attempt.
  final Duration baseDelay;

  /// Upper bound of the exponential backoff (5 s by default).
  final Duration maxDelay;

  /// Longest server hint honoured; a longer hint stops the reconnects.
  final Duration maxRetryAfter;

  /// Relative jitter applied to the exponential delay, `0..1`.
  final double jitter;

  final Random _random;

  /// Matches `retry-after: 12`, `Retry-After=12s`, `retry after 12`.
  ///
  /// Only the delta-seconds form of the HTTP header is understood; an
  /// HTTP-date hint is not retryable text and is ignored.
  static final RegExp _retryAfterPattern = RegExp(
    r'retry[-_ ]?after\s*[:=]?\s*(\d+)',
    caseSensitive: false,
  );

  /// Extracts a server `Retry-After` hint (in seconds) from [error].
  ///
  /// Named errors carry server text only in [ChoreiaError.message]; a hint is
  /// recognised there as `retry-after: <seconds>`. Returns `null` when the
  /// error carries no hint.
  static Duration? retryAfterOf(ChoreiaError error) {
    final String? message = error.message;
    if (message == null) {
      return null;
    }
    final Match? match = _retryAfterPattern.firstMatch(message);
    if (match == null) {
      return null;
    }
    final int? seconds = int.tryParse(match.group(1) ?? '');
    if (seconds == null || seconds < 0) {
      return null;
    }
    return Duration(seconds: seconds);
  }

  /// Delay before reconnect attempt [attempt] (1-based).
  ///
  /// With a [retryAfter] hint the hint wins (the server knows better than the
  /// exponential curve), clamped to `[0, maxRetryAfter]`; a hint longer than
  /// [maxRetryAfter] returns `null`, meaning "do not reconnect". Without a
  /// hint the delay is `min(baseDelay * 2^(attempt-1), maxDelay)` spread by
  /// the configured jitter. A negative [retryAfter] is treated as zero.
  Duration? delayFor(int attempt, {Duration? retryAfter}) {
    if (attempt < 1) {
      throw ArgumentError.value(attempt, 'attempt', 'must be 1 or greater');
    }
    if (retryAfter != null) {
      if (retryAfter > maxRetryAfter) {
        return null;
      }
      return retryAfter.isNegative ? Duration.zero : retryAfter;
    }
    final int capMicros = maxDelay.inMicroseconds;
    int micros = baseDelay.inMicroseconds;
    for (int i = 1; i < attempt && micros < capMicros; i++) {
      micros *= 2;
    }
    if (micros > capMicros) {
      micros = capMicros;
    }
    if (jitter > 0) {
      final double factor = 1 + jitter * (2 * _random.nextDouble() - 1);
      micros = (micros * factor).round();
      if (micros > capMicros) {
        micros = capMicros;
      }
      if (micros < 0) {
        micros = 0;
      }
    }
    return Duration(microseconds: micros);
  }
}
