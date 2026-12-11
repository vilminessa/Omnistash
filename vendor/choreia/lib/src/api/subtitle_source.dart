// SPDX-License-Identifier: MIT

/// Subtitle input supplied by the host: an external URL or inline text.
///
/// The player accepts WebVTT and SRT payloads; inline text may carry an
/// explicit [SubtitleFormat] hint, otherwise the format is sniffed.
sealed class SubtitleSource {
  const SubtitleSource({this.label, this.language});

  /// Subtitles fetched from [url] (WebVTT or SRT served by the host).
  const factory SubtitleSource.url(Uri url, {String? label, String? language}) =
      SubtitleUrlSource;

  /// Subtitles embedded in [text] (WebVTT or SRT).
  const factory SubtitleSource.text(
    String text, {
    SubtitleFormat? format,
    String? label,
    String? language,
  }) = SubtitleTextSource;

  /// Optional human readable label, e.g. `English`.
  final String? label;

  /// Optional BCP-47 language tag.
  final String? language;
}

/// Subtitle payload format.
enum SubtitleFormat { vtt, srt }

/// [SubtitleSource] backed by an external URL.
final class SubtitleUrlSource extends SubtitleSource {
  const SubtitleUrlSource(this.url, {super.label, super.language});

  /// Absolute subtitle address.
  final Uri url;
}

/// [SubtitleSource] carrying inline subtitle text.
final class SubtitleTextSource extends SubtitleSource {
  const SubtitleTextSource(
    this.text, {
    this.format,
    super.label,
    super.language,
  });

  /// WebVTT or SRT payload.
  final String text;

  /// Explicit format, or `null` to sniff it.
  final SubtitleFormat? format;
}
