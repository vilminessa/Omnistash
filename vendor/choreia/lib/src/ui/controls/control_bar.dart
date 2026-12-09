// SPDX-License-Identifier: MIT

import 'package:flutter/material.dart';

import '../../api/media_track.dart';
import '../../api/playback_state.dart';
import '../choreia_player_ui_state.dart';
import '../format.dart';
import '../l10n/choreia_strings.dart';
import '../theme/choreia_motion.dart';
import '../theme/choreia_theme.dart';
import 'live_badge.dart';
import 'rate_menu.dart';
import 'timeline.dart';
import 'tracks_menu.dart';
import 'volume_control.dart';

/// Bottom control bar of the player (FR-7).
///
/// One row of controls over the theme scrim: the [Timeline] with the separate
/// buffer bar, play/pause, current/total time, mute/volume, speed, subtitles,
/// tracks and fullscreen. Every control is an ordinary focusable Material
/// control, so Tab order follows the reading order and focus is visible
/// (A11Y-1); every icon button carries a tooltip that doubles as its screen
/// reader label (A11Y-2). On narrow layouts the volume slider and the speed
/// menu collapse, the buttons stay.
class ControlBar extends StatelessWidget {
  /// Creates a control bar.
  const ControlBar({
    super.key,
    required this.tokens,
    required this.strings,
    required this.motion,
    required this.ui,
    this.live = false,
    this.subtitlesEnabled = true,
    this.fullscreen = false,
    this.onPlayPause,
    this.onSeek,
    this.onVolumeChanged,
    this.onToggleMute,
    this.onRateChanged,
    this.onSelectTrack,
    this.onSubtitlesOff,
    this.onToggleSubtitles,
    this.onToggleFullscreen,
  });

  /// Host theme tokens.
  final ChoreiaThemeTokens tokens;

  /// Localized captions.
  final ChoreiaStrings strings;

  /// Motion tokens for icon transitions.
  final ChoreiaMotion motion;

  /// Current player snapshot.
  final ChoreiaPlayerUiState ui;

  /// Whether the stream is live (unknown duration).
  final bool live;

  /// Whether subtitles are on.
  final bool subtitlesEnabled;

  /// Whether the player currently fills the host window.
  final bool fullscreen;

  /// Play/pause (or retry) handler; null disables the button.
  final VoidCallback? onPlayPause;

  /// Seek handler; null disables the timeline.
  final ValueChanged<Duration>? onSeek;

  /// Volume handler; null disables the slider.
  final ValueChanged<double>? onVolumeChanged;

  /// Mute toggle handler.
  final VoidCallback? onToggleMute;

  /// Rate selection handler.
  final ValueChanged<double>? onRateChanged;

  /// Track selection handler.
  final ValueChanged<MediaTrack>? onSelectTrack;

  /// Subtitles-off handler.
  final VoidCallback? onSubtitlesOff;

  /// Subtitles toggle handler.
  final VoidCallback? onToggleSubtitles;

  /// Fullscreen toggle handler.
  final VoidCallback? onToggleFullscreen;

  IconData get _playPauseIcon {
    if (ui.isPlaying) {
      return Icons.pause;
    }
    if (ui.isCompleted) {
      return Icons.replay;
    }
    if (ui.state == PlaybackState.error) {
      return Icons.refresh;
    }
    return Icons.play_arrow;
  }

  String get _playPauseLabel {
    if (ui.isPlaying) {
      return strings.pause;
    }
    if (ui.isCompleted || ui.state == PlaybackState.error) {
      return strings.retry;
    }
    return strings.play;
  }

  Widget _iconButton({
    Key? key,
    required IconData icon,
    required String tooltip,
    required VoidCallback? onPressed,
  }) {
    return IconButton(
      key: key,
      tooltip: tooltip,
      onPressed: onPressed,
      icon: Icon(icon),
      color: tokens.onScrim,
      disabledColor: tokens.onScrim.withValues(alpha: 0.38),
    );
  }

  @override
  Widget build(BuildContext context) {
    final bool canSeek = ui.hasSession && !live && ui.duration > Duration.zero;
    final String positionText = formatMediaTime(ui.position);
    final String durationText = formatMediaTime(ui.duration);
    final String timeValue = live
        ? positionText
        : '$positionText / $durationText';

    return Material(
      color: tokens.scrim,
      child: SafeArea(
        top: false,
        child: Padding(
          padding: EdgeInsets.symmetric(
            horizontal: tokens.radiusSmall,
            vertical: tokens.radiusSmall / 2,
          ),
          child: LayoutBuilder(
            builder: (BuildContext context, BoxConstraints constraints) {
              final bool compact = constraints.maxWidth < 480;
              // Below this width the icon row plus the time no longer fits.
              final bool veryCompact = constraints.maxWidth < 420;
              return Column(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Timeline(
                    tokens: tokens,
                    strings: strings,
                    position: ui.position,
                    duration: ui.duration,
                    buffered: ui.buffered,
                    enabled: canSeek,
                    onSeek: onSeek,
                  ),
                  Row(
                    children: <Widget>[
                      AnimatedSwitcher(
                        duration: motion.fast,
                        switchInCurve: motion.standardCurve,
                        switchOutCurve: motion.decelerateCurve,
                        child: _iconButton(
                          key: ValueKey<IconData>(_playPauseIcon),
                          icon: _playPauseIcon,
                          tooltip: _playPauseLabel,
                          onPressed: onPlayPause,
                        ),
                      ),
                      SizedBox(width: tokens.radiusSmall / 2),
                      Semantics(
                        label: strings.time,
                        value: timeValue,
                        child: ExcludeSemantics(
                          child: Text(
                            // The duration is dropped only where the row
                            // would overflow; the semantics value keeps it.
                            veryCompact ? positionText : timeValue,
                            style: tokens.captionStyle.copyWith(
                              color: tokens.onScrim,
                            ),
                          ),
                        ),
                      ),
                      if (live) ...<Widget>[
                        SizedBox(width: tokens.radiusSmall),
                        LiveBadge(tokens: tokens, strings: strings),
                      ],
                      const Spacer(),
                      VolumeControl(
                        tokens: tokens,
                        strings: strings,
                        volume: ui.volume,
                        showSlider: !compact,
                        onChanged: onVolumeChanged,
                        onToggleMute: onToggleMute,
                      ),
                      if (!veryCompact)
                        RateMenu(
                          tokens: tokens,
                          strings: strings,
                          rate: ui.rate,
                          showLabel: !compact,
                          onChanged: onRateChanged,
                        ),
                      _iconButton(
                        icon: subtitlesEnabled
                            ? Icons.subtitles
                            : Icons.subtitles_off,
                        tooltip: strings.subtitles,
                        onPressed: onToggleSubtitles,
                      ),
                      TracksMenu(
                        tokens: tokens,
                        strings: strings,
                        tracks: ui.tracks,
                        subtitlesEnabled: subtitlesEnabled,
                        onSelectTrack: onSelectTrack,
                        onSubtitlesOff: onSubtitlesOff,
                      ),
                      _iconButton(
                        icon: fullscreen
                            ? Icons.fullscreen_exit
                            : Icons.fullscreen,
                        tooltip: fullscreen
                            ? strings.exitFullscreen
                            : strings.fullscreen,
                        onPressed: onToggleFullscreen,
                      ),
                    ],
                  ),
                ],
              );
            },
          ),
        ),
      ),
    );
  }
}
