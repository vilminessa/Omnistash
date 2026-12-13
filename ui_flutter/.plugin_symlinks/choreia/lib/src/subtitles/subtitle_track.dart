// SPDX-License-Identifier: MIT

/// Subtitle track model: where the cues came from and which cue is active.
library;

import 'subtitle_cue.dart';

/// Where a subtitle track was loaded from (FR-12: server, inline text or an
/// embedded container track).
enum SubtitleTrackKind {
  /// Loaded from a URL such as the server `/subs` endpoint.
  url,

  /// Supplied as inline text by the host.
  text,

  /// Embedded in the media container.
  embedded,
}

/// Source of a subtitle track's data.
sealed class SubtitleTrackSource {
  const SubtitleTrackSource();

  /// Kind of source.
  SubtitleTrackKind get kind;
}

/// Subtitle track fetched from [url] (e.g. `https://host/subs/movie.vtt`).
final class SubtitleTrackUrlOrigin extends SubtitleTrackSource {
  /// Creates a URL source.
  const SubtitleTrackUrlOrigin(this.url);

  /// Address the subtitles are loaded from.
  final Uri url;

  @override
  SubtitleTrackKind get kind => SubtitleTrackKind.url;
}

/// Subtitle track supplied as inline [text] (WebVTT or SRT).
final class SubtitleTrackTextOrigin extends SubtitleTrackSource {
  /// Creates a text source.
  const SubtitleTrackTextOrigin(this.text);

  /// Raw subtitle document.
  final String text;

  @override
  SubtitleTrackKind get kind => SubtitleTrackKind.text;
}

/// Subtitle track embedded in the media container as track [trackIndex].
final class SubtitleTrackEmbeddedOrigin extends SubtitleTrackSource {
  /// Creates an embedded source.
  const SubtitleTrackEmbeddedOrigin(this.trackIndex);

  /// Index of the track inside the container.
  final int trackIndex;

  @override
  SubtitleTrackKind get kind => SubtitleTrackKind.embedded;
}

/// A subtitle track: its origin, language metadata and parsed cues.
///
/// Cues are sorted by start time and are immutable; overlapping cues are
/// allowed and all of them are returned for a position.
class SubtitleTrack {
  /// Creates a track, sorting [cues] by start (then end) time.
  SubtitleTrack({
    this.id,
    required this.source,
    this.language = 'und',
    this.label = '',
    Iterable<SubtitleCue> cues = const <SubtitleCue>[],
  }) : cues = List<SubtitleCue>.unmodifiable(
         cues.toList()..sort((SubtitleCue a, SubtitleCue b) {
           final int byStart = a.start.compareTo(b.start);
           return byStart != 0 ? byStart : a.end.compareTo(b.end);
         }),
       ) {
    Duration maxSpan = Duration.zero;
    for (final SubtitleCue cue in this.cues) {
      final Duration span = cue.end - cue.start;
      if (span > maxSpan) {
        maxSpan = span;
      }
    }
    _maxCueSpan = maxSpan;
  }

  /// Optional identifier of the track.
  final String? id;

  /// Where the track's data came from.
  final SubtitleTrackSource source;

  /// BCP-47 language tag; `und` when unknown.
  final String language;

  /// Human-readable label shown in track menus.
  final String label;

  /// Parsed cues sorted by start time.
  final List<SubtitleCue> cues;

  late final Duration _maxCueSpan;

  /// Whether the track has no cues.
  bool get isEmpty => cues.isEmpty;

  /// All cues active at [position], in document order.
  ///
  /// Overlapping cues can all be active at once; the list is empty outside
  /// any cue.
  List<SubtitleCue> activeCuesAt(Duration position) {
    // Binary search for the first cue starting after position.
    int low = 0;
    int high = cues.length;
    while (low < high) {
      final int mid = (low + high) >> 1;
      if (cues[mid].start <= position) {
        low = mid + 1;
      } else {
        high = mid;
      }
    }
    final List<SubtitleCue> active = <SubtitleCue>[];
    for (int i = low - 1; i >= 0; i--) {
      final SubtitleCue cue = cues[i];
      if (position - cue.start > _maxCueSpan) {
        // No earlier cue can reach position: all spans are <= _maxCueSpan.
        break;
      }
      if (position < cue.end) {
        active.add(cue);
      }
    }
    return List<SubtitleCue>.unmodifiable(active.reversed);
  }

  /// The top-most cue active at [position], or `null`.
  ///
  /// With overlapping cues the one that starts last wins.
  SubtitleCue? activeCueAt(Duration position) {
    final List<SubtitleCue> active = activeCuesAt(position);
    return active.isEmpty ? null : active.last;
  }
}
