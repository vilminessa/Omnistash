// SPDX-License-Identifier: MIT

import 'package:flutter/material.dart';

import '../../api/media_track.dart';
import '../l10n/choreia_strings.dart';
import '../theme/choreia_theme.dart';

/// One entry of the track menu.
sealed class _TrackMenuEntry {
  const _TrackMenuEntry();
}

final class _SubtitlesOffEntry extends _TrackMenuEntry {
  const _SubtitlesOffEntry();
}

final class _MediaTrackEntry extends _TrackMenuEntry {
  const _MediaTrackEntry(this.track);

  final MediaTrack track;
}

/// Menu of the available video variants, audio and subtitle tracks (FR-9).
///
/// Entries come from the controller's [MediaTrack] list (`TracksChanged`):
/// video tracks form the quality section, then audio, then subtitles with an
/// explicit "off" entry. Selecting a track calls [onSelectTrack].
///
/// Automatic quality selection is deliberately not offered yet: the engine
/// seam ([PlaybackEngine]) has no "auto" operation, so an "Auto" entry could
/// only call an unknown track id. It returns together with the engine API.
class TracksMenu extends StatelessWidget {
  /// Creates a track menu.
  const TracksMenu({
    super.key,
    required this.tokens,
    required this.strings,
    required this.tracks,
    this.onSelectTrack,
    this.onSubtitlesOff,
    this.subtitlesEnabled = true,
  });

  /// Host theme tokens.
  final ChoreiaThemeTokens tokens;

  /// Localized captions.
  final ChoreiaStrings strings;

  /// Tracks reported by the engine.
  final List<MediaTrack> tracks;

  /// Called with the track the user picked.
  final ValueChanged<MediaTrack>? onSelectTrack;

  /// Called when the user turns subtitles off.
  final VoidCallback? onSubtitlesOff;

  /// Whether subtitles are currently on (drives the "off" entry's check).
  final bool subtitlesEnabled;

  bool get _hasEntries {
    return tracks.isNotEmpty || !subtitlesEnabled;
  }

  String _labelOf(MediaTrack track) {
    final String? label = track.label;
    if (label != null && label.isNotEmpty) {
      final String? language = track.language;
      if (language != null &&
          language.isNotEmpty &&
          language != label &&
          language != 'und') {
        return '$label ($language)';
      }
      return label;
    }
    final String? language = track.language;
    if (language != null && language.isNotEmpty && language != 'und') {
      return language;
    }
    return track.id;
  }

  IconData _iconOf(MediaTrackKind kind) {
    return switch (kind) {
      MediaTrackKind.video => Icons.high_quality,
      MediaTrackKind.audio => Icons.audiotrack,
      MediaTrackKind.subtitle => Icons.subtitles,
    };
  }

  List<PopupMenuEntry<_TrackMenuEntry>> _items() {
    final List<PopupMenuEntry<_TrackMenuEntry>> entries =
        <PopupMenuEntry<_TrackMenuEntry>>[];

    void header(String title) {
      entries.add(
        PopupMenuItem<_TrackMenuEntry>(
          enabled: false,
          height: 32,
          child: Text(
            title,
            style: tokens.captionStyle.copyWith(
              color: tokens.text.withValues(alpha: 0.7),
            ),
          ),
        ),
      );
    }

    void item(_TrackMenuEntry entry, Widget child) {
      entries.add(PopupMenuItem<_TrackMenuEntry>(value: entry, child: child));
    }

    Widget row({required bool checked, required String label, IconData? icon}) {
      return Row(
        children: <Widget>[
          SizedBox(
            width: 24,
            child: checked
                ? Icon(Icons.check, size: 18, color: tokens.accent)
                : icon == null
                ? null
                : Icon(icon, size: 18, color: tokens.text),
          ),
          Flexible(
            child: Text(
              label,
              overflow: TextOverflow.ellipsis,
              style: tokens.bodyStyle,
            ),
          ),
        ],
      );
    }

    final List<MediaTrack> video = tracks
        .where((MediaTrack track) => track.kind == MediaTrackKind.video)
        .toList();
    final List<MediaTrack> audio = tracks
        .where((MediaTrack track) => track.kind == MediaTrackKind.audio)
        .toList();
    final List<MediaTrack> subtitles = tracks
        .where((MediaTrack track) => track.kind == MediaTrackKind.subtitle)
        .toList();

    if (video.isNotEmpty) {
      header(strings.quality);
      for (final MediaTrack track in video) {
        item(
          _MediaTrackEntry(track),
          row(
            checked: track.selected,
            label: _labelOf(track),
            icon: _iconOf(track.kind),
          ),
        );
      }
    }

    if (audio.isNotEmpty) {
      header(strings.audio);
      for (final MediaTrack track in audio) {
        item(
          _MediaTrackEntry(track),
          row(
            checked: track.selected,
            label: _labelOf(track),
            icon: _iconOf(track.kind),
          ),
        );
      }
    }

    if (subtitles.isNotEmpty || !subtitlesEnabled) {
      header(strings.subtitles);
      item(
        const _SubtitlesOffEntry(),
        row(checked: !subtitlesEnabled, label: strings.subtitlesOff),
      );
      for (final MediaTrack track in subtitles) {
        item(
          _MediaTrackEntry(track),
          row(
            checked: subtitlesEnabled && track.selected,
            label: _labelOf(track),
            icon: _iconOf(track.kind),
          ),
        );
      }
    }

    return entries;
  }

  void _handleSelected(_TrackMenuEntry entry) {
    switch (entry) {
      case _SubtitlesOffEntry():
        onSubtitlesOff?.call();
      case _MediaTrackEntry(track: final MediaTrack track):
        onSelectTrack?.call(track);
    }
  }

  @override
  Widget build(BuildContext context) {
    return PopupMenuButton<_TrackMenuEntry>(
      tooltip: strings.tracks,
      enabled: _hasEntries,
      onSelected: _handleSelected,
      itemBuilder: (BuildContext context) => _items(),
      icon: Icon(Icons.tune, color: tokens.onScrim),
    );
  }
}
