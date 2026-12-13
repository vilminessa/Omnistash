// SPDX-License-Identifier: MIT

import 'package:flutter/material.dart';

import 'l10n/choreia_strings.dart';
import 'theme/choreia_motion.dart';
import 'theme/choreia_theme.dart';

/// Placeholder player surface wired to the host theme modules.
///
/// Resolves [ChoreiaThemeTokens] from the host [ThemeData] (IF-7),
/// [ChoreiaStrings] from the host language with the Russian fallback
/// (A11Y-5) and [ChoreiaMotion] from the host's reduced-motion setting
/// (A11Y-4). Control labels reach screen readers through [Semantics]
/// (A11Y-2).
///
/// It stands in for the real player UI until the engine and the full control
/// set land; the real controls consume the same three modules.
class ChoreiaPlayerView extends StatelessWidget {
  /// Creates the placeholder player surface.
  const ChoreiaPlayerView({super.key, this.locale, this.playing = false});

  /// Host language; when null, the ambient [Localizations] locale is used.
  ///
  /// Unknown languages resolve to Russian through [ChoreiaStrings.of].
  final Locale? locale;

  /// Whether the placeholder shows the playing state.
  final bool playing;

  @override
  Widget build(BuildContext context) {
    final ChoreiaThemeTokens tokens = ChoreiaThemeTokens.from(
      Theme.of(context),
    );
    final ChoreiaStrings strings = ChoreiaStrings.of(
      locale ?? Localizations.maybeLocaleOf(context),
    );
    final ChoreiaMotion motion = ChoreiaMotion.of(context);
    final String playPauseLabel = playing ? strings.pause : strings.play;

    return ColoredBox(
      color: tokens.surface,
      child: Column(
        children: <Widget>[
          Expanded(
            child: Center(
              child: AnimatedOpacity(
                opacity: playing ? 1 : 0.55,
                duration: motion.medium,
                curve: motion.standardCurve,
                child: Icon(
                  playing
                      ? Icons.pause_circle_outline
                      : Icons.play_circle_outline,
                  size: 64,
                  color: tokens.accent,
                ),
              ),
            ),
          ),
          Container(
            color: tokens.scrim,
            padding: EdgeInsets.all(tokens.radiusSmall * 2),
            child: Row(
              children: <Widget>[
                _ControlButton(
                  icon: playing ? Icons.pause : Icons.play_arrow,
                  label: playPauseLabel,
                  tokens: tokens,
                ),
                SizedBox(width: tokens.radiusSmall * 2),
                _ControlButton(
                  icon: Icons.volume_up,
                  label: strings.mute,
                  tokens: tokens,
                ),
                const Spacer(),
                Text(
                  strings.time,
                  style: tokens.captionStyle.copyWith(color: tokens.onScrim),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Placeholder control: an accent-filled icon with a screen-reader label.
class _ControlButton extends StatelessWidget {
  const _ControlButton({
    required this.icon,
    required this.label,
    required this.tokens,
  });

  final IconData icon;
  final String label;
  final ChoreiaThemeTokens tokens;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: label,
      excludeSemantics: true,
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: tokens.accent,
          borderRadius: BorderRadius.circular(tokens.radiusMedium),
        ),
        child: Padding(
          padding: EdgeInsets.all(tokens.radiusSmall),
          child: Icon(icon, color: tokens.onAccent, size: 20),
        ),
      ),
    );
  }
}
