// SPDX-License-Identifier: MIT

/// Shared vocabulary for subtitle parsing: limits, results and input helpers.
///
/// Both the WebVTT and the SRT parser build on these types so a refusal looks
/// the same regardless of the format (NFR-5).
library;

import 'dart:convert';

import 'subtitle_cue.dart';

/// Hard limits applied to subtitle inputs (SEC-5).
abstract final class SubtitleLimits {
  /// Maximum accepted document size in UTF-8 bytes (4 MiB).
  static const int maxInputBytes = 4 * 1024 * 1024;

  /// Maximum number of cues in one document.
  static const int maxCues = 10000;

  /// Maximum duration of a single cue.
  static const Duration maxCueDuration = Duration(hours: 24);
}

/// Why a subtitle document was refused.
enum SubtitleParseErrorKind {
  /// The document is empty or whitespace only.
  emptyInput,

  /// The document exceeds [SubtitleLimits.maxInputBytes].
  inputTooLarge,

  /// The bytes are not valid UTF-8.
  invalidEncoding,

  /// The WebVTT signature is missing or the block structure is unusable.
  invalidHeader,

  /// A cue timestamp is malformed or outside the supported 24 h range.
  invalidTimestamp,

  /// A cue ends before it starts.
  invalidDuration,

  /// A cue is longer than [SubtitleLimits.maxCueDuration].
  cueTooLong,

  /// The document has more than [SubtitleLimits.maxCues] cues.
  tooManyCues,

  /// A cue block is structurally malformed.
  malformedCue,
}

/// Outcome of parsing a subtitle document: cues or a named refusal.
sealed class SubtitleParseResult {
  const SubtitleParseResult();

  /// Whether parsing succeeded.
  bool get isSuccess => this is SubtitleParseSuccess;
}

/// Successful parse with the cues in document order.
final class SubtitleParseSuccess extends SubtitleParseResult {
  /// Creates a successful result.
  const SubtitleParseSuccess(this.cues);

  /// Parsed cues in document order.
  final List<SubtitleCue> cues;
}

/// Deterministic refusal: the same input always yields the same [kind].
final class SubtitleParseFailure extends SubtitleParseResult {
  /// Creates a refusal.
  const SubtitleParseFailure(this.kind, this.message, {this.line});

  /// Machine-readable reason.
  final SubtitleParseErrorKind kind;

  /// Human-readable detail (never contains the input itself).
  final String message;

  /// 1-based line of the offending construct, when known.
  final int? line;
}

/// Normalizes a subtitle document before parsing.
///
/// Strips a leading UTF-8 BOM and unifies CRLF/CR line endings to LF.
String normalizeSubtitleInput(String input) {
  String text = input;
  if (text.startsWith('\uFEFF')) {
    text = text.substring(1);
  }
  return text.replaceAll('\r\n', '\n').replaceAll('\r', '\n');
}

/// Whether [input] exceeds [SubtitleLimits.maxInputBytes] as UTF-8.
bool exceedsSubtitleSizeLimit(String input) {
  // UTF-8 is never shorter than the UTF-16 code unit count, so the cheap
  // length check rejects obvious monsters before measuring exactly.
  if (input.length > SubtitleLimits.maxInputBytes) {
    return true;
  }
  return utf8.encode(input).length > SubtitleLimits.maxInputBytes;
}

/// Normalizes a cue identifier taken from the source document.
///
/// Identifiers are metadata, never rendered as subtitle text: control
/// characters are removed, the result is trimmed, and an empty result
/// becomes `null`.
String? normalizeCueIdentifier(String line) {
  final String cleaned = line.replaceAll(RegExp(r'[\x00-\x1F\x7F]'), '').trim();
  return cleaned.isEmpty ? null : cleaned;
}
