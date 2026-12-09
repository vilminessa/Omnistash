// SPDX-License-Identifier: MIT

/// SubRip (SRT) subtitle parser and in-memory SRT to WebVTT conversion.
library;

import 'dart:convert';

import 'subtitle_cue.dart';
import 'subtitle_parse.dart';

/// Parses SubRip (SRT) documents into [SubtitleCue]s.
///
/// The same limits as WebVTT apply (SEC-5). The numeric index line is
/// optional and kept as the cue [SubtitleCue.id]; `hh:mm:ss,mmm`,
/// `mm:ss,mmm` and `.` millisecond separators are accepted. Broken input is
/// refused with a named [SubtitleParseFailure] instead of throwing.
class SrtParser {
  /// Creates a parser.
  const SrtParser();

  static final RegExp _timestampPattern = RegExp(
    r'^(?:(\d+):)?(\d{2}):(\d{2})[,.](\d{1,3})$',
  );

  /// Parses an SRT document.
  SubtitleParseResult parse(String input) {
    if (exceedsSubtitleSizeLimit(input)) {
      return const SubtitleParseFailure(
        SubtitleParseErrorKind.inputTooLarge,
        'subtitle document exceeds 4 MiB',
      );
    }
    final List<String> lines = normalizeSubtitleInput(input).split('\n');
    if (lines.every((String line) => line.trim().isEmpty)) {
      return const SubtitleParseFailure(
        SubtitleParseErrorKind.emptyInput,
        'subtitle document is empty',
      );
    }

    final List<SubtitleCue> cues = <SubtitleCue>[];
    int index = 0;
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

      int timingIndex = -1;
      for (int i = 0; i < block.length; i++) {
        if (block[i].contains('-->')) {
          timingIndex = i;
          break;
        }
      }
      if (timingIndex < 0) {
        // Not a cue block; ignore it deterministically.
        continue;
      }

      final int timingLine = blockFirstLine + timingIndex;
      final List<String> parts = block[timingIndex].split('-->');
      if (parts.length != 2) {
        return SubtitleParseFailure(
          SubtitleParseErrorKind.invalidTimestamp,
          'cue timing line must contain exactly one -->',
          line: timingLine,
        );
      }
      final Duration? start = _parseTimestamp(parts[0].trim());
      final Duration? end = _parseTimestamp(
        parts[1].trim().split(RegExp(r'\s+')).first,
      );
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
      // Defensive: timestamps are capped at 24 h, so this cannot trigger
      // today, but it guards the limit if the timestamp range ever grows.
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

      String? id;
      if (timingIndex > 0) {
        id = normalizeCueIdentifier(block[timingIndex - 1]);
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
        ),
      );
    }
    return SubtitleParseSuccess(cues);
  }

  /// Parses an SRT document from raw bytes.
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

  /// Converts an SRT document to a WebVTT document in memory, or returns
  /// `null` when the SRT is invalid (see [parse] for the named refusal).
  String? toWebVtt(String input) {
    final SubtitleParseResult result = parse(input);
    return switch (result) {
      SubtitleParseSuccess(:final List<SubtitleCue> cues) => _writeWebVtt(cues),
      SubtitleParseFailure() => null,
    };
  }

  static String _writeWebVtt(List<SubtitleCue> cues) {
    final StringBuffer buffer = StringBuffer('WEBVTT\n');
    for (final SubtitleCue cue in cues) {
      buffer
        ..write('\n')
        ..write(_formatTimestamp(cue.start))
        ..write(' --> ')
        ..write(_formatTimestamp(cue.end))
        ..write('\n');
      if (cue.markupText.isNotEmpty) {
        buffer
          ..write(cue.markupText)
          ..write('\n');
      }
    }
    return buffer.toString();
  }

  static String _formatTimestamp(Duration value) {
    String two(int number) => number.toString().padLeft(2, '0');
    final String hours = value.inHours.toString().padLeft(2, '0');
    final String minutes = two(value.inMinutes % 60);
    final String seconds = two(value.inSeconds % 60);
    final String millis = (value.inMilliseconds % 1000).toString().padLeft(
      3,
      '0',
    );
    return '$hours:$minutes:$seconds.$millis';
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
    final int millis = int.parse(match.group(4)!.padRight(3, '0'));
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
}
