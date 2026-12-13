// SPDX-License-Identifier: MIT

/// Subtitle cue model and the markup sanitizer shared by all subtitle parsers.
///
/// Subtitle text is untrusted media input: it is never interpreted as code
/// (SEC-6). Only a small allowlist of inline markup survives sanitization;
/// everything else is removed and HTML entities are decoded.
library;

/// A single subtitle cue: a time range plus sanitized text.
class SubtitleCue {
  /// Creates a cue.
  const SubtitleCue({
    required this.start,
    required this.end,
    required this.plainText,
    required this.markupText,
    this.id,
    this.settings = SubtitleCueSettings.empty,
  });

  /// Inclusive start of the cue.
  final Duration start;

  /// Exclusive end of the cue.
  final Duration end;

  /// Text with all markup removed and HTML entities decoded.
  final String plainText;

  /// Text where only `<b>`, `<i>` and `<u>` remain as markup; every other tag
  /// is removed and literal `<`, `>` and `&` in text are escaped, so the
  /// result is well-formed and safe to render.
  final String markupText;

  /// Optional cue identifier (WebVTT cue id or SRT index).
  ///
  /// This is metadata: parsers strip control characters from it and it must
  /// never be rendered as subtitle text.
  final String? id;

  /// Cue display settings (WebVTT cue settings).
  final SubtitleCueSettings settings;

  /// Length of the cue.
  Duration get duration => end - start;

  /// Whether [position] falls inside the cue. The end is exclusive, so a
  /// zero-length cue is never active.
  bool isActiveAt(Duration position) => position >= start && position < end;
}

/// WebVTT cue settings preserved from the timing line.
///
/// Every recognized setting is kept in [raw]; the typed fields are parsed on
/// a best-effort basis and stay `null` when the value is absent or malformed.
class SubtitleCueSettings {
  /// Creates cue settings.
  ///
  /// [raw] is defensively copied into an unmodifiable map.
  SubtitleCueSettings({
    Map<String, String> raw = const <String, String>{},
    this.align,
    this.positionPercent,
    this.line,
    this.sizePercent,
    this.vertical,
    this.region,
  }) : raw = Map<String, String>.unmodifiable(raw);

  const SubtitleCueSettings._const(this.raw)
    : align = null,
      positionPercent = null,
      line = null,
      sizePercent = null,
      vertical = null,
      region = null;

  /// Empty settings; usable as a constant default value.
  static const SubtitleCueSettings empty = SubtitleCueSettings._const(
    <String, String>{},
  );

  /// All settings exactly as written, keyed by lower-case name.
  final Map<String, String> raw;

  /// Text alignment (`start`, `center`, `end`, `left`, `right`, `middle`).
  final String? align;

  /// Horizontal position in percent of the video width.
  final double? positionPercent;

  /// Line setting as written (number, percentage or `auto`).
  final String? line;

  /// Cue box width in percent of the video width.
  final double? sizePercent;

  /// Writing direction (`rl` or `lr`).
  final String? vertical;

  /// Identifier of the region this cue belongs to.
  final String? region;

  /// Whether no settings were present.
  bool get isEmpty => raw.isEmpty;
}

/// Subtitle text with tags stripped ([plain]) and with the allowlisted markup
/// kept ([markup]).
class SanitizedSubtitleText {
  /// Creates a sanitized text pair.
  const SanitizedSubtitleText({required this.plain, required this.markup});

  /// Text with every tag removed and entities decoded.
  final String plain;

  /// Text with only `<b>`, `<i>`, `<u>` markup; literal `<`, `>` and `&` in
  /// text are entity-escaped and the markup is balanced.
  final String markup;
}

const Set<String> _allowedTags = <String>{'b', 'i', 'u'};

const int _charLt = 0x3C; // <
const int _charGt = 0x3E; // >
const int _charSlash = 0x2F; // /
const int _charLbrace = 0x7B; // {

final RegExp _tagNamePattern = RegExp(r'^</?\s*([a-zA-Z][a-zA-Z0-9]*)');
final RegExp _timestampTagPattern = RegExp(r'^(?:\d+:)?\d{2}:\d{2}\.\d{3}$');
final RegExp _entityPattern = RegExp(
  r'&(#[0-9]+|#[xX][0-9a-fA-F]+|[a-zA-Z][a-zA-Z0-9]*);',
);

const Map<String, String> _namedEntities = <String, String>{
  'amp': '&',
  'lt': '<',
  'gt': '>',
  'quot': '"',
  'apos': "'",
  'nbsp': '\u00A0',
};

/// Sanitizes untrusted subtitle text (SEC-6).
///
/// - HTML comments and ASS/SSA override blocks (`{\an8}`, `{\pos(..)}`) are
///   removed together with their content. An unterminated `<!--` or `{` is
///   kept as literal text.
/// - Only `<b>`, `<i>` and `<u>` tags are kept, without attributes; all other
///   tags (`<font>`, `<script>`, `<v ..>`, `<c ..>`, inline timestamps, ...)
///   are removed while their text content is preserved.
/// - HTML entities are decoded in text runs; literal `<`, `>` and `&` are
///   re-escaped in [SanitizedSubtitleText.markup] so the markup stays
///   unambiguous.
/// - Kept tags are balanced: stray closing tags are dropped and open tags are
///   closed at the end.
///
/// The scan is a single linear pass: every delimiter search moves forward
/// only, so hostile input with unclosed delimiters cannot trigger quadratic
/// rescanning or regex backtracking.
SanitizedSubtitleText sanitizeSubtitleText(String raw) {
  final String text = raw.replaceAll('\r\n', '\n').replaceAll('\r', '\n');
  final StringBuffer plain = StringBuffer();
  final StringBuffer markup = StringBuffer();
  final List<String> openTags = <String>[];

  final int length = text.length;
  int textStart = 0;
  int index = 0;
  // Once a closing delimiter is known to be absent from the rest of the
  // input it can never appear later, so later starts skip the search.
  bool hasCommentEnd = true;
  bool hasBlockEnd = true;

  while (index < length) {
    final int unit = text.codeUnitAt(index);
    if (unit == _charLt) {
      if (text.startsWith('<!--', index)) {
        final int end = hasCommentEnd ? text.indexOf('-->', index + 4) : -1;
        if (end >= 0) {
          _writeText(text.substring(textStart, index), plain, markup);
          index = end + 3;
          textStart = index;
          continue;
        }
        hasCommentEnd = false;
        index++;
        continue;
      }
      final int tagEnd = _tagEnd(text, index);
      if (tagEnd > 0) {
        _writeText(text.substring(textStart, index), plain, markup);
        _handleTag(text.substring(index, tagEnd), markup, openTags);
        index = tagEnd;
        textStart = index;
        continue;
      }
      index++;
      continue;
    }
    if (unit == _charLbrace) {
      final int end = hasBlockEnd ? text.indexOf('}', index + 1) : -1;
      if (end >= 0) {
        _writeText(text.substring(textStart, index), plain, markup);
        index = end + 1;
        textStart = index;
        continue;
      }
      hasBlockEnd = false;
      index++;
      continue;
    }
    index++;
  }
  _writeText(text.substring(textStart), plain, markup);

  for (final String tag in openTags.reversed) {
    markup.write('</$tag>');
  }
  return SanitizedSubtitleText(
    plain: plain.toString(),
    markup: markup.toString(),
  );
}

/// Returns the index just past a tag starting at [start], or `-1`.
///
/// Recognizes `</?letter ...>` and WebVTT inline timestamps. The scan stops at
/// the next `<` so repeated tag openers stay linear.
int _tagEnd(String text, int start) {
  final int length = text.length;
  int index = start + 1;
  if (index >= length) {
    return -1;
  }
  int unit = text.codeUnitAt(index);
  bool closing = false;
  if (unit == _charSlash) {
    closing = true;
    index++;
    if (index >= length) {
      return -1;
    }
    unit = text.codeUnitAt(index);
  }
  if (_isAsciiLetter(unit)) {
    while (index < length) {
      final int current = text.codeUnitAt(index);
      if (current == _charGt) {
        return index + 1;
      }
      if (current == _charLt) {
        return -1;
      }
      index++;
    }
    return -1;
  }
  if (!closing && _isDigit(unit)) {
    while (index < length) {
      final int current = text.codeUnitAt(index);
      if (current == _charGt) {
        return _timestampTagPattern.hasMatch(text.substring(start + 1, index))
            ? index + 1
            : -1;
      }
      if (current == _charLt) {
        return -1;
      }
      index++;
    }
  }
  return -1;
}

bool _isAsciiLetter(int unit) =>
    (unit >= 0x41 && unit <= 0x5A) || (unit >= 0x61 && unit <= 0x7A);

bool _isDigit(int unit) => unit >= 0x30 && unit <= 0x39;

void _writeText(String text, StringBuffer plain, StringBuffer markup) {
  if (text.isEmpty) {
    return;
  }
  final String decoded = _decodeEntities(text);
  plain.write(decoded);
  markup.write(
    decoded
        .replaceAll('&', '&amp;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;'),
  );
}

String _decodeEntities(String text) {
  return text.replaceAllMapped(_entityPattern, (Match match) {
    final String entity = match.group(1)!;
    if (entity.startsWith('#')) {
      final bool hex =
          entity.length > 1 && (entity[1] == 'x' || entity[1] == 'X');
      final int? codePoint = int.tryParse(
        entity.substring(hex ? 2 : 1),
        radix: hex ? 16 : 10,
      );
      if (codePoint == null ||
          codePoint <= 0 ||
          codePoint > 0x10FFFF ||
          (codePoint >= 0xD800 && codePoint <= 0xDFFF)) {
        return match.group(0)!;
      }
      return String.fromCharCode(codePoint);
    }
    return _namedEntities[entity] ?? match.group(0)!;
  });
}

void _handleTag(String tag, StringBuffer markup, List<String> openTags) {
  final RegExpMatch? match = _tagNamePattern.firstMatch(tag);
  if (match == null) {
    return;
  }
  final String name = match.group(1)!.toLowerCase();
  if (!_allowedTags.contains(name)) {
    return;
  }
  if (tag.startsWith('</')) {
    final int openIndex = openTags.lastIndexOf(name);
    if (openIndex < 0) {
      return;
    }
    while (openTags.length > openIndex) {
      markup.write('</${openTags.removeLast()}>');
    }
    return;
  }
  openTags.add(name);
  markup.write('<$name>');
}
