// SPDX-License-Identifier: MIT

/// Widget layer of Choreia: embeddable player widgets.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'choreia_core.dart';
import 'src/ui/choreia_player_ui_state.dart';
import 'src/ui/choreia_player_view.dart';
import 'src/ui/controls/buffering_indicator.dart';
import 'src/ui/controls/control_bar.dart';
import 'src/ui/controls/error_view.dart';
import 'src/ui/controls/fullscreen_layer.dart';
import 'src/ui/controls/keyboard_shortcuts.dart';
import 'src/ui/controls/subtitle_overlay.dart';
import 'src/ui/l10n/choreia_strings.dart';
import 'src/ui/theme/choreia_motion.dart';
import 'src/ui/theme/choreia_theme.dart';
import 'src/ui/video_surface.dart';

export 'choreia_core.dart';
// Internal spike API for the D3D11 external texture proof; not a stable API.
export 'src/engine/d3d_texture_spike.dart';
// Spike libmpv engine; not a stable API.
export 'src/engine/mpv_engine.dart';
export 'src/ui/choreia_player_view.dart';
export 'src/ui/controls/keyboard_shortcuts.dart';
export 'src/ui/l10n/choreia_strings.dart';
export 'src/ui/theme/choreia_motion.dart';
export 'src/ui/theme/choreia_theme.dart';

/// Embeddable player surface (IF-1, IF-8).
///
/// [controller] drives playback and [controls] toggles the built-in control
/// layer. The widget renders the video surface ([textureId]) plus the control
/// bar, subtitle overlay, buffering indicator and error panel, all fed by the
/// controller's event stream; it never owns the controller - the host creates
/// and disposes it.
///
/// Without a [controller] the widget stays a themed placeholder and cannot
/// play anything (the legacy [ChoreiaPlayerView] surface).
class ChoreiaPlayer extends StatefulWidget {
  /// Creates the player widget.
  const ChoreiaPlayer({
    super.key,
    this.controller,
    this.controls = true,
    this.shortcuts = const ChoreiaShortcutsConfig(),
    this.locale,
    this.textureId,
    this.aspectRatio,
    this.autofocus = false,
    this.artwork,
    this.subtitleTrack,
  });

  /// Controller that owns playback.
  ///
  /// Optional so the placeholder mode (and the example) keeps working; when
  /// omitted only the placeholder is rendered.
  final ChoreiaController? controller;

  /// Whether the built-in control layer is shown (IF-8).
  final bool controls;

  /// Keyboard shortcut configuration; pass
  /// [ChoreiaShortcutsConfig.disabled] to keep every key for the host
  /// (FR-11).
  final ChoreiaShortcutsConfig shortcuts;

  /// Host language for the player captions; when null the ambient
  /// [Localizations] locale is used and unknown languages fall back to
  /// Russian (A11Y-5).
  final Locale? locale;

  /// Identifier of the engine's external video texture.
  ///
  /// When null a themed placeholder is drawn instead - the engine wave wires
  /// the real texture here; the widget never creates one itself.
  final int? textureId;

  /// Aspect ratio (width / height) of the video, used to letterbox
  /// [textureId] instead of stretching it to the player's frame.
  ///
  /// The engine reports the video size after the file loaded; the host passes
  /// it here. When null the texture fills the whole surface.
  final double? aspectRatio;

  /// Whether the shortcut layer takes keyboard focus when it first appears.
  ///
  /// Defaults to false so an embedded player never steals focus from its
  /// host application; a standalone player sets it to true so Space, the
  /// arrows and the other shortcuts (FR-11) work without a click first.
  final bool autofocus;

  /// Cover image shown in audio-only mode (FR-13), when the engine reports no
  /// video track. Ignored while a video texture is present.
  final Widget? artwork;

  /// Pre-parsed subtitle track supplied by the host.
  ///
  /// When null and the opened [MediaSource] carries inline subtitle text, the
  /// player parses it with the shared WebVTT/SRT parsers (FR-12). Subtitle
  /// tracks delivered by the engine arrive as [MediaTrack]s.
  final SubtitleTrack? subtitleTrack;

  @override
  State<ChoreiaPlayer> createState() => _ChoreiaPlayerState();
}

class _ChoreiaPlayerState extends State<ChoreiaPlayer> {
  StreamSubscription<ChoreiaEvent>? _events;
  ChoreiaPlayerUiState _ui = const ChoreiaPlayerUiState();
  SubtitleTrack? _sourceSubtitleTrack;
  bool _subtitlesEnabled = true;
  bool _fullscreen = false;
  Duration? _pendingResume;
  double _lastAudibleVolume = 1;
  final FocusNode _shortcutFocus = FocusNode(debugLabel: 'Choreia shortcuts');

  @override
  void initState() {
    super.initState();
    _attach(widget.controller);
  }

  @override
  void didUpdateWidget(ChoreiaPlayer oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.controller != widget.controller) {
      _detach();
      _attach(widget.controller);
    }
  }

  @override
  void dispose() {
    _detach();
    _shortcutFocus.dispose();
    super.dispose();
  }

  /// Seeds the snapshot from the controller and starts listening (IF-2).
  void _attach(ChoreiaController? controller) {
    if (controller == null) {
      return;
    }
    _ui = ChoreiaPlayerUiState(
      state: controller.state,
      position: controller.position,
      duration: controller.duration,
      buffered: controller.buffered,
      volume: controller.volume,
      rate: controller.rate,
      tracks: controller.tracks,
    );
    if (controller.volume > 0) {
      _lastAudibleVolume = controller.volume;
    }
    _events = controller.events.listen(_onEvent);
    _syncSubtitlesFromSource();
  }

  /// Cancels the event subscription; the controller stays owned by the host.
  void _detach() {
    _events?.cancel();
    _events = null;
  }

  void _onEvent(ChoreiaEvent event) {
    if (!mounted) {
      return;
    }
    setState(() {
      switch (event) {
        case StateChanged(:final PlaybackState state):
          if (state == PlaybackState.loading) {
            // A new media is opening: drop the previous session's data but
            // keep the resume position of a retry visible (FR-17).
            _ui = _ui.copyWith(
              state: state,
              position: _pendingResume ?? Duration.zero,
              duration: Duration.zero,
              buffered: Duration.zero,
              tracks: const <MediaTrack>[],
              error: null,
              reconnectingAttempt: null,
            );
            _pendingResume = null;
          } else {
            _ui = _ui.copyWith(state: state);
          }
          if (state == PlaybackState.buffering ||
              state == PlaybackState.playing) {
            _syncSubtitlesFromSource();
          }
        case PositionChanged(:final Duration position):
          _ui = _ui.copyWith(position: position);
        case DurationChanged(:final Duration duration):
          _ui = _ui.copyWith(duration: duration);
        case BufferedChanged(:final Duration buffered):
          _ui = _ui.copyWith(buffered: buffered);
        case TracksChanged(:final List<MediaTrack> tracks):
          _ui = _ui.copyWith(tracks: tracks);
        case TrackSelected(:final MediaTrack track):
          _ui = _ui.copyWith(tracks: _tracksWithSelection(track));
        case ErrorOccurred(:final ChoreiaError error):
          _ui = _ui.copyWith(error: error);
        case Completed():
          _ui = _ui.copyWith(state: PlaybackState.completed);
        case Reconnecting(:final int attempt):
          _ui = _ui.copyWith(reconnectingAttempt: attempt);
      }
    });
  }

  /// Copies [selected]'s selection flag onto tracks of the same kind.
  List<MediaTrack> _tracksWithSelection(MediaTrack selected) {
    return List<MediaTrack>.unmodifiable(<MediaTrack>[
      for (final MediaTrack track in _ui.tracks)
        if (track.kind == selected.kind)
          track.copyWith(selected: track.id == selected.id)
        else
          track,
    ]);
  }

  /// Runs a controller command; misuse errors are ignored because the UI
  /// state already reflects them and engine failures arrive as events.
  Future<void> _guard(Future<void> Function() action) async {
    try {
      await action();
    } on ChoreiaError {
      // See the method comment: nothing to add in the widget layer.
    }
  }

  void _run(Future<void> Function() action) {
    unawaited(_guard(action));
  }

  void _togglePlayback() {
    final ChoreiaController? controller = widget.controller;
    if (controller == null) {
      return;
    }
    switch (_ui.state) {
      case PlaybackState.playing:
        _run(controller.pause);
      case PlaybackState.paused:
      case PlaybackState.buffering:
        _run(controller.play);
      case PlaybackState.completed:
        // The replay icon restarts the stream instead of retrying the end.
        _run(() => _reopen(Duration.zero));
      case PlaybackState.error:
        _run(_retry);
      case PlaybackState.idle:
      case PlaybackState.loading:
        break;
    }
  }

  /// Reopens the current source from the last known position (FR-17).
  Future<void> _retry() => _reopen(_ui.position);

  /// Reopens the current source at [position], keeping every other field.
  Future<void> _reopen(Duration position) async {
    final ChoreiaController? controller = widget.controller;
    final MediaSource? source = controller?.source;
    if (controller == null || source == null) {
      return;
    }
    _pendingResume = position;
    await _guard(
      () => controller.open(source.copyWith(startPosition: position)),
    );
  }

  Duration _clampPosition(Duration value) {
    if (value < Duration.zero) {
      return Duration.zero;
    }
    if (_ui.duration > Duration.zero && value > _ui.duration) {
      return _ui.duration;
    }
    return value;
  }

  void _seek(Duration position) {
    final ChoreiaController? controller = widget.controller;
    if (controller == null || !_ui.hasSession) {
      return;
    }
    final Duration clamped = _clampPosition(position);
    setState(() {
      _ui = _ui.copyWith(position: clamped);
    });
    _run(() => controller.seek(clamped));
  }

  void _setVolume(double volume) {
    final double value = volume.isFinite
        ? volume.clamp(0.0, 1.0).toDouble()
        : 1;
    if (value > 0) {
      _lastAudibleVolume = value;
    }
    setState(() {
      _ui = _ui.copyWith(volume: value);
    });
    final ChoreiaController? controller = widget.controller;
    if (controller != null) {
      _run(() => controller.setVolume(value));
    }
  }

  void _toggleMute() {
    if (_ui.volume > 0) {
      _lastAudibleVolume = _ui.volume;
      _setVolume(0);
    } else {
      _setVolume(_lastAudibleVolume > 0 ? _lastAudibleVolume : 1);
    }
  }

  void _setRate(double rate) {
    final double value = rate
        .clamp(ChoreiaController.minRate, ChoreiaController.maxRate)
        .toDouble();
    setState(() {
      _ui = _ui.copyWith(rate: value);
    });
    final ChoreiaController? controller = widget.controller;
    if (controller != null) {
      _run(() => controller.setRate(value));
    }
  }

  void _selectTrack(MediaTrack track) {
    final ChoreiaController? controller = widget.controller;
    if (controller == null) {
      return;
    }
    setState(() {
      _ui = _ui.copyWith(tracks: _tracksWithSelection(track));
      if (track.kind == MediaTrackKind.subtitle) {
        _subtitlesEnabled = true;
      }
    });
    _run(() => controller.selectTrack(track));
  }

  void _toggleSubtitles() {
    setState(() {
      _subtitlesEnabled = !_subtitlesEnabled;
    });
  }

  void _toggleFullscreen() {
    setState(() {
      _fullscreen = !_fullscreen;
    });
  }

  void _exitFullscreen() {
    if (!_fullscreen) {
      return;
    }
    setState(() {
      _fullscreen = false;
    });
  }

  /// Parses inline subtitle text of the opened source (FR-12).
  ///
  /// URL and embedded subtitle tracks are engine work; inline text can be
  /// parsed right here with the shared parsers. Parse failures leave the
  /// overlay empty instead of escalating - subtitles are optional.
  void _syncSubtitlesFromSource() {
    if (widget.subtitleTrack != null) {
      return;
    }
    final SubtitleSource? source = widget.controller?.source?.subtitles;
    SubtitleTrack? track;
    if (source is SubtitleTextSource) {
      final SubtitleParseResult result = switch (source.format) {
        SubtitleFormat.srt => const SrtParser().parse(source.text),
        SubtitleFormat.vtt => const WebVttParser().parse(source.text),
        null =>
          _looksLikeWebVtt(source.text)
              ? const WebVttParser().parse(source.text)
              : const SrtParser().parse(source.text),
      };
      if (result is SubtitleParseSuccess) {
        track = SubtitleTrack(
          source: SubtitleTrackTextOrigin(source.text),
          language: source.language ?? 'und',
          label: source.label ?? '',
          cues: result.cues,
        );
      }
    }
    _sourceSubtitleTrack = track;
  }

  static bool _looksLikeWebVtt(String text) {
    return text.trimLeft().startsWith('WEBVTT');
  }

  ChoreiaShortcutCallbacks get _shortcutCallbacks {
    return ChoreiaShortcutCallbacks(
      onTogglePlayback: _togglePlayback,
      onSeekRelative: (Duration delta) => _seek(_ui.position + delta),
      onVolumeRelative: (double delta) => _setVolume(_ui.volume + delta),
      onToggleMute: _toggleMute,
      onToggleFullscreen: _toggleFullscreen,
      onToggleSubtitles: _toggleSubtitles,
      onExitFullscreen: _exitFullscreen,
    );
  }

  Widget _buildChrome({
    required ChoreiaThemeTokens tokens,
    required ChoreiaStrings strings,
    required ChoreiaMotion motion,
    required bool fullscreen,
    required bool foreground,
  }) {
    final ChoreiaPlayerUiState ui = _ui;
    final ChoreiaController? controller = widget.controller;
    final bool live =
        ui.isLive &&
        (ui.state == PlaybackState.playing ||
            ui.state == PlaybackState.buffering ||
            ui.state == PlaybackState.paused);
    final bool canTogglePlayback =
        ui.hasSession ||
        ui.isCompleted ||
        (ui.state == PlaybackState.error && controller?.source != null);
    final bool audioOnly =
        ui.tracks.isNotEmpty &&
        !ui.tracks.any(
          (MediaTrack track) => track.kind == MediaTrackKind.video,
        );
    final SubtitleTrack? subtitleTrack =
        widget.subtitleTrack ?? _sourceSubtitleTrack;

    return ChoreiaShortcuts(
      config: widget.shortcuts,
      callbacks: _shortcutCallbacks,
      focusNode: fullscreen ? null : _shortcutFocus,
      autofocus: fullscreen || widget.autofocus,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: fullscreen ? null : () => _shortcutFocus.requestFocus(),
        child: Stack(
          fit: StackFit.expand,
          children: <Widget>[
            ChoreiaVideoSurface(
              tokens: tokens,
              strings: strings,
              textureId: widget.textureId,
              aspectRatio: widget.aspectRatio,
              artwork: widget.artwork,
              audioOnly: audioOnly,
            ),
            if (foreground)
              Column(
                children: <Widget>[
                  Expanded(
                    child: Stack(
                      fit: StackFit.expand,
                      children: <Widget>[
                        if ((ui.isBuffering ||
                                ui.reconnectingAttempt != null) &&
                            !ui.hasError)
                          Center(
                            child: BufferingIndicator(
                              tokens: tokens,
                              strings: strings,
                              motion: motion,
                              reconnectingAttempt: ui.reconnectingAttempt,
                            ),
                          ),
                        if (ui.hasError)
                          Center(
                            child: ErrorView(
                              tokens: tokens,
                              strings: strings,
                              error: ui.error!,
                              onRetry: controller?.source == null
                                  ? null
                                  : () => _run(_retry),
                            ),
                          ),
                        Align(
                          alignment: Alignment.bottomCenter,
                          child: Padding(
                            padding: EdgeInsets.all(tokens.radiusSmall),
                            child: SubtitleOverlay(
                              tokens: tokens,
                              strings: strings,
                              motion: motion,
                              position: ui.position,
                              track: subtitleTrack,
                              visible: _subtitlesEnabled,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                  if (widget.controls)
                    ControlBar(
                      tokens: tokens,
                      strings: strings,
                      motion: motion,
                      ui: ui,
                      live: live,
                      subtitlesEnabled: _subtitlesEnabled,
                      fullscreen: fullscreen,
                      onPlayPause: canTogglePlayback ? _togglePlayback : null,
                      onSeek: ui.hasSession && !live ? _seek : null,
                      onVolumeChanged: _setVolume,
                      onToggleMute: _toggleMute,
                      onRateChanged: _setRate,
                      onSelectTrack: ui.hasSession ? _selectTrack : null,
                      onSubtitlesOff: () {
                        setState(() {
                          _subtitlesEnabled = false;
                        });
                        // Turn the engine's subtitle track off too, not just
                        // the Flutter overlay (sid=no).
                        final ChoreiaController? controller =
                            widget.controller;
                        if (controller != null) {
                          _run(
                            () => controller.selectTrack(
                              const MediaTrack(
                                id: 'no',
                                kind: MediaTrackKind.subtitle,
                              ),
                            ),
                          );
                        }
                      },
                      onToggleSubtitles: _toggleSubtitles,
                      onToggleFullscreen: _toggleFullscreen,
                    ),
                ],
              ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final ChoreiaController? controller = widget.controller;
    final Locale? locale =
        widget.locale ?? Localizations.maybeLocaleOf(context);

    if (controller == null) {
      return ChoreiaPlayerView(locale: locale);
    }

    final ChoreiaThemeTokens tokens = ChoreiaThemeTokens.from(
      Theme.of(context),
    );
    final ChoreiaStrings strings = ChoreiaStrings.of(locale);
    final ChoreiaMotion motion = ChoreiaMotion.of(context);

    return ColoredBox(
      color: tokens.surface,
      child: FullscreenLayer(
        open: _fullscreen,
        onClose: _exitFullscreen,
        tokens: tokens,
        strings: strings,
        motion: motion,
        fullscreenChild: _buildChrome(
          tokens: tokens,
          strings: strings,
          motion: motion,
          fullscreen: true,
          foreground: true,
        ),
        child: _buildChrome(
          tokens: tokens,
          strings: strings,
          motion: motion,
          fullscreen: false,
          foreground: !_fullscreen,
        ),
      ),
    );
  }
}
