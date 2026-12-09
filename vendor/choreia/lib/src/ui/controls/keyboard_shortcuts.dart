// SPDX-License-Identifier: MIT

import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

/// Documented keyboard shortcut set of the player (FR-11).
///
/// Default bindings:
///
/// | Key | Action |
/// |---|---|
/// | Space | play / pause |
/// | Left / Right | seek [seekStep] back / forward |
/// | Up / Down | volume +[volumeStep] / -[volumeStep] |
/// | M | mute toggle |
/// | F | fullscreen toggle |
/// | S | subtitles toggle |
/// | Esc | exit fullscreen |
///
/// The host can switch the whole set off with [enabled] (or
/// [ChoreiaShortcutsConfig.disabled]) so the player never steals keys the
/// embedding application needs; [seekStep] and [volumeStep] tune the steps.
/// The set is documented here and exposed as [bindings], so a host can render
/// a help sheet without hardcoding keys.
@immutable
class ChoreiaShortcutsConfig {
  /// Creates a shortcut configuration.
  const ChoreiaShortcutsConfig({
    this.enabled = true,
    this.seekStep = const Duration(seconds: 5),
    this.volumeStep = 0.1,
  });

  /// The whole set switched off: the host keeps its own key handling.
  static const ChoreiaShortcutsConfig disabled = ChoreiaShortcutsConfig(
    enabled: false,
  );

  /// Whether the player listens to its shortcuts at all.
  final bool enabled;

  /// Step of the Left/Right seek.
  final Duration seekStep;

  /// Step of the Up/Down volume change, in the `0..1` volume range.
  final double volumeStep;

  /// Active bindings for this configuration; empty when [enabled] is false.
  Map<ShortcutActivator, Intent> get bindings {
    if (!enabled) {
      return const <ShortcutActivator, Intent>{};
    }
    return <ShortcutActivator, Intent>{
      const SingleActivator(LogicalKeyboardKey.space):
          const TogglePlaybackIntent(),
      SingleActivator(LogicalKeyboardKey.arrowLeft): SeekRelativeIntent(
        Duration(microseconds: -seekStep.inMicroseconds),
      ),
      SingleActivator(LogicalKeyboardKey.arrowRight): SeekRelativeIntent(
        seekStep,
      ),
      SingleActivator(LogicalKeyboardKey.arrowUp): VolumeRelativeIntent(
        volumeStep,
      ),
      SingleActivator(LogicalKeyboardKey.arrowDown): VolumeRelativeIntent(
        -volumeStep,
      ),
      const SingleActivator(LogicalKeyboardKey.keyM): const ToggleMuteIntent(),
      const SingleActivator(LogicalKeyboardKey.keyF):
          const ToggleFullscreenIntent(),
      const SingleActivator(LogicalKeyboardKey.keyS):
          const ToggleSubtitlesIntent(),
      const SingleActivator(LogicalKeyboardKey.escape):
          const ExitFullscreenIntent(),
    };
  }
}

/// Base of the intents the player's shortcut layer understands.
sealed class ChoreiaShortcutIntent extends Intent {
  const ChoreiaShortcutIntent();
}

/// Start or stop playback (Space).
final class TogglePlaybackIntent extends ChoreiaShortcutIntent {
  /// Creates the intent.
  const TogglePlaybackIntent();
}

/// Seek by [delta] (Left/Right).
final class SeekRelativeIntent extends ChoreiaShortcutIntent {
  /// Creates the intent.
  const SeekRelativeIntent(this.delta);

  /// Signed seek step; negative seeks backwards.
  final Duration delta;
}

/// Change the volume by [delta] (Up/Down).
final class VolumeRelativeIntent extends ChoreiaShortcutIntent {
  /// Creates the intent.
  const VolumeRelativeIntent(this.delta);

  /// Signed volume step in the `0..1` range.
  final double delta;
}

/// Toggle mute (M).
final class ToggleMuteIntent extends ChoreiaShortcutIntent {
  /// Creates the intent.
  const ToggleMuteIntent();
}

/// Toggle fullscreen (F).
final class ToggleFullscreenIntent extends ChoreiaShortcutIntent {
  /// Creates the intent.
  const ToggleFullscreenIntent();
}

/// Toggle subtitles (S).
final class ToggleSubtitlesIntent extends ChoreiaShortcutIntent {
  /// Creates the intent.
  const ToggleSubtitlesIntent();
}

/// Leave fullscreen (Esc).
final class ExitFullscreenIntent extends ChoreiaShortcutIntent {
  /// Creates the intent.
  const ExitFullscreenIntent();
}

/// Handlers the shortcut layer dispatches its intents to.
///
/// Every field is optional: an intent without a handler is consumed silently,
/// so a partial control set never throws.
@immutable
class ChoreiaShortcutCallbacks {
  /// Creates a callback set.
  const ChoreiaShortcutCallbacks({
    this.onTogglePlayback,
    this.onSeekRelative,
    this.onVolumeRelative,
    this.onToggleMute,
    this.onToggleFullscreen,
    this.onToggleSubtitles,
    this.onExitFullscreen,
  });

  /// Space handler.
  final VoidCallback? onTogglePlayback;

  /// Left/Right handler; receives the signed step.
  final ValueChanged<Duration>? onSeekRelative;

  /// Up/Down handler; receives the signed step.
  final ValueChanged<double>? onVolumeRelative;

  /// M handler.
  final VoidCallback? onToggleMute;

  /// F handler.
  final VoidCallback? onToggleFullscreen;

  /// S handler.
  final VoidCallback? onToggleSubtitles;

  /// Esc handler.
  final VoidCallback? onExitFullscreen;
}

/// Keyboard shortcut layer of the player (FR-11, A11Y-1).
///
/// Maps the documented keys to intents and intents to [callbacks]. With
/// [ChoreiaShortcutsConfig.enabled] false it renders [child] untouched - no
/// focus node, no key handler - so the host keeps every key. When enabled it
/// adds one focus node ([focusNode], or an internal one with [autofocus]),
/// which must hold focus for the shortcuts to fire.
class ChoreiaShortcuts extends StatelessWidget {
  /// Creates the shortcut layer.
  const ChoreiaShortcuts({
    super.key,
    required this.config,
    required this.callbacks,
    required this.child,
    this.focusNode,
    this.autofocus = false,
  });

  /// Which keys are bound and how big the steps are.
  final ChoreiaShortcutsConfig config;

  /// What the intents do.
  final ChoreiaShortcutCallbacks callbacks;

  /// Content below the shortcut layer.
  final Widget child;

  /// Focus node that owns the key handling, when the caller provides one.
  final FocusNode? focusNode;

  /// Whether the shortcut focus requests focus when first built.
  final bool autofocus;

  @override
  Widget build(BuildContext context) {
    if (!config.enabled) {
      return child;
    }
    return Shortcuts(
      shortcuts: config.bindings,
      child: Actions(
        actions: <Type, Action<Intent>>{
          TogglePlaybackIntent: CallbackAction<TogglePlaybackIntent>(
            onInvoke: (TogglePlaybackIntent intent) {
              callbacks.onTogglePlayback?.call();
              return null;
            },
          ),
          SeekRelativeIntent: CallbackAction<SeekRelativeIntent>(
            onInvoke: (SeekRelativeIntent intent) {
              callbacks.onSeekRelative?.call(intent.delta);
              return null;
            },
          ),
          VolumeRelativeIntent: CallbackAction<VolumeRelativeIntent>(
            onInvoke: (VolumeRelativeIntent intent) {
              callbacks.onVolumeRelative?.call(intent.delta);
              return null;
            },
          ),
          ToggleMuteIntent: CallbackAction<ToggleMuteIntent>(
            onInvoke: (ToggleMuteIntent intent) {
              callbacks.onToggleMute?.call();
              return null;
            },
          ),
          ToggleFullscreenIntent: CallbackAction<ToggleFullscreenIntent>(
            onInvoke: (ToggleFullscreenIntent intent) {
              callbacks.onToggleFullscreen?.call();
              return null;
            },
          ),
          ToggleSubtitlesIntent: CallbackAction<ToggleSubtitlesIntent>(
            onInvoke: (ToggleSubtitlesIntent intent) {
              callbacks.onToggleSubtitles?.call();
              return null;
            },
          ),
          ExitFullscreenIntent: CallbackAction<ExitFullscreenIntent>(
            onInvoke: (ExitFullscreenIntent intent) {
              callbacks.onExitFullscreen?.call();
              return null;
            },
          ),
        },
        child: Focus(focusNode: focusNode, autofocus: autofocus, child: child),
      ),
    );
  }
}
