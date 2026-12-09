// SPDX-License-Identifier: MIT

/// WebVTT subtitle parser with named, deterministic refusals.
library;

import 'dart:convert';

import 'subtitle_cue.dart';
import 'subtitle_parse.dart';

/// Parses WebVTT documents into [SubtitleCue]s.
///
/// Handles a UTF-8 BOM, CRLF/LF/CR line endings, the `WEBVTT` header with
/// metadata, `NOTE`/`STYLE`/`REGION` blocks (ignored entirely), cue
/// identifiers, `hh:mm:ss.mmm` and `mm:ss.mmm` timestamps, cue settings and
/// multi-line payloads. Overlapping cues are allowed; broken or out-of-range
/// timestamps, negative durations, over-long cues and oversized documents are
/// refused with a named [SubtitleParseFailure] instead of throwing.
class WebVttParser {
  /// Creates a parser.
  const WebVttParser();

  static final RegExp _timestampPattern = RegExp(
    r'^(?:(\d{2,}):)?(\d{2}):(\d{2})\.(\d{3})$',
  );

  /// Parses a WebVTT document.
  SubtitleParseResult parse(String input) {
    if (exceedsSubtitleSizeLimit(input)) {
      return const SubtitleParseFailure(
        SubtitleParseErrorKind.inputTooLarge,
        'subtitle document exceeds 4 MiB',
      );
    }

    final List<String> lines = normalizeSubtitleInput(input).split('\n');
    if (lines.first.trim().isEmpty) {
      return const SubtitleParseFailure(
        SubtitleParseErrorKind.emptyInput,
        'subtitle document is empty',
      );
    }
    final String signature = lines.first;
    if (signature != 'WEBVTT' &&
        !signature.startsWith('WEBVTT ') &&
        !signature.startsWith('WEBVTT\t')) {
      return const SubtitleParseFailure(
        SubtitleParseErrorKind.invalidHeader,
        'missing WEBVTT header',
        line: 1,
      );
    }

    final List<SubtitleCue> cues = <SubtitleCue>[];
    int index = 1;
    // Header metadata ("Kind: captions", "Language: en", ...) runs until the
    // first blank line.
    while (index < lines.length && lines[index].trim().isNotEmpty) {
      index++;
    }
    while (index < lines.length) {
      while (index < lines.length && lines[index].trim().isEmpty) {
        index++;
      }
      if (index >= lines.length) {
        break;
      }
      final int blockFirstLine = index + 1;
      final List<String> block = <String>[];
      while (index < lines.length && lines[index].trim().isNotEmpty) {
        block.add(lines[index]);
        index++;
      }
      final SubtitleParseResult? failure = _handleBlock(
        block,
        blockFirstLine,
        cues,
      );
      if (failure != null) {
        return failure;
      }
    }
    return SubtitleParseSuccess(cues);
  }

  /// Parses a WebVTT document from raw bytes.
  ///
  /// Invalid UTF-8 is a named refusal, never an exception.
  SubtitleParseResult parseBytes(List<int> bytes) {
    if (bytes.length > SubtitleLimits.maxInputBytes) {
      return const SubtitleParseFailure(
        SubtitleParseErrorKind.inputTooLarge,
        'subtitle document exceeds 4 MiB',
      );
    }
    final String text;
    try {
      text = utf8.decode(bytes);
    } on FormatException {
      return const SubtitleParseFailure(
        SubtitleParseErrorKind.invalidEncoding,
        'subtitle document is not valid UTF-8',
      );
    }
    return parse(text);
  }

  /// Handles one non-empty block; returns a failure or `null`.
  SubtitleParseResult? _handleBlock(
    List<String> block,
    int firstLine,
    List<SubtitleCue> cues,
  ) {
    final String first = block.first.trim();
    if (_hasKeyword(first, 'NOTE') ||
        _hasKeyword(first, 'STYLE') ||
        _hasKeyword(first, 'REGION')) {
      // Comments and styling carry no cue data; they are never interpreted.
      return null;
    }

    int timingIndex = -1;
    for (int i = 0; i < block.length; i++) {
      if (block[i].contains('-->')) {
        timingIndex = i;
        break;
      }
    }
    if (timingIndex < 0) {
      // A block without a timing line is not a cue; ignore it like a comment.
      return null;
    }
    if (timingIndex > 1) {
      return SubtitleParseFailure(
        SubtitleParseErrorKind.malformedCue,
        'cue identifier must be a single line',
        line: firstLine,
      );
    }

    final int timingLine = firstLine + timingIndex;
    String? id;
    if (timingIndex == 1) {
      id = normalizeCueIdentifier(block[0]);
    }

    final List<String> parts = block[timingIndex].split('-->');
    if (parts.length != 2) {
      return SubtitleParseFailure(
        SubtitleParseErrorKind.invalidTimestamp,
        'cue timing line must contain exactly one -->',
        line: timingLine,
      );
    }
    final List<String> endAndSettings = parts[1].trim().split(RegExp(r'\s+'));
    final Duration? start = _parseTimestamp(parts[0].trim());
    final Duration? end = _parseTimestamp(endAndSettings.first);
    if (start == null || end == null) {
      return SubtitleParseFailure(
        SubtitleParseErrorKind.invalidTimestamp,
        'malformed or out-of-range cue timestamp',
        line: timingLine,
      );
    }
    if (end < start) {
      return SubtitleParseFailure(
        SubtitleParseErrorKind.invalidDuration,
        'cue ends before it starts',
        line: timingLine,
      );
    }
    // Defensive: timestamps are capped at 24 h, so this cannot trigger today,
    // but it guards the limit if the timestamp range ever grows.
    if (end - start > SubtitleLimits.maxCueDuration) {
      return SubtitleParseFailure(
        SubtitleParseErrorKind.cueTooLong,
        'cue is longer than 24 hours',
        line: timingLine,
      );
    }
    if (cues.length >= SubtitleLimits.maxCues) {
      return SubtitleParseFailure(
        SubtitleParseErrorKind.tooManyCues,
        'subtitle document has more than 10000 cues',
        line: timingLine,
      );
    }

    final String payload = block.sublist(timingIndex + 1).join('\n');
    final SanitizedSubtitleText sanitized = sanitizeSubtitleText(payload);
    cues.add(
      SubtitleCue(
        start: start,
        end: end,
        id: id,
        plainText: sanitized.plain,
        markupText: sanitized.markup,
        settings: _parseSettings(endAndSettings.skip(1)),
      ),
    );
    return null;
  }

  /// Parses a timestamp, refusing malformed values and anything past 24 h.
  ///
  /// Hours are bounded before integer parsing so a hostile 100-digit hour
  /// field is a refusal, not a [FormatException].
  static Duration? _parseTimestamp(String value) {
    final RegExpMatch? match = _timestampPattern.firstMatch(value);
    if (match == null) {
      return null;
    }
    int hours = 0;
    final String? hoursText = match.group(1);
    if (hoursText != null) {
      final int? parsed = int.tryParse(hoursText);
      if (parsed == null || parsed > 24) {
        return null;
      }
      hours = parsed;
    }
    final int minutes = int.parse(match.group(2)!);
    final int seconds = int.parse(match.group(3)!);
    final int millis = int.parse(match.group(4)!);
    if (minutes > 59 || seconds > 59) {
      return null;
    }
    final Duration timestamp = Duration(
      hours: hours,
      minutes: minutes,
      seconds: seconds,
      milliseconds: millis,
    );
    if (timestamp > SubtitleLimits.maxCueDuration) {
      return null;
    }
    return timestamp;
  }

  static SubtitleCueSettings _parseSettings(Iterable<String> tokens) {
    final Map<String, String> raw = <String, String>{};
    for (final String token in tokens) {
      final int colon = token.indexOf(':');
      if (colon <= 0 || colon == token.length - 1) {
        continue;
      }
      raw[token.substring(0, colon).toLowerCase()] = token.substring(colon + 1);
    }
    return SubtitleCueSettings(
      raw: raw,
      align: raw['align'],
      positionPercent: _percent(raw['position']),
      line: raw['line'],
      sizePercent: _percent(raw['size']),
      vertical: raw['vertical'],
      region: raw['region'],
    );
  }

  static double? _percent(String? value) {
    if (value == null) {
      return null;
    }
    final String first = value.split(',').first;
    if (!first.endsWith('%')) {
      return null;
    }
    return double.tryParse(first.substring(0, first.length - 1));
  }
}

bool _hasKeyword(String line, String keyword) {
  if (line == keyword) {
    return true;
  }
  if (!line.startsWith(keyword) || line.length == keyword.length) {
    return false;
  }
  final String next = line[keyword.length];
  return next == ' ' || next == '\t';
}
