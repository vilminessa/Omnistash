// SPDX-License-Identifier: MIT

import 'package:flutter/material.dart';

import '../l10n/choreia_strings.dart';
import '../theme/choreia_theme.dart';

/// Mute button and volume slider (FR-7).
///
/// The button toggles mute through [onToggleMute]; the slider reports
/// `0..1` values through [onChanged]. The slider node is labelled with
/// [ChoreiaStrings.volume] and its value is announced as a percentage
/// (A11Y-2). [showSlider] is false in compact layouts - the mute button stays.
class VolumeControl extends StatelessWidget {
  /// Creates a volume control.
  const VolumeControl({
    super.key,
    required this.tokens,
    required this.strings,
    required this.volume,
    this.onChanged,
    this.onToggleMute,
    this.showSlider = true,
  });

  /// Host theme tokens.
  final ChoreiaThemeTokens tokens;

  /// Localized captions.
  final ChoreiaStrings strings;

  /// Current volume, `0..1`.
  final double volume;

  /// Called with the new volume while the slider moves.
  final ValueChanged<double>? onChanged;

  /// Called when the mute button is pressed.
  final VoidCallback? onToggleMute;

  /// Whether the slider is rendered next to the mute button.
  final bool showSlider;

  @override
  Widget build(BuildContext context) {
    final double value = volume.clamp(0.0, 1.0);
    final bool muted = value <= 0;
    final IconData icon = muted
        ? Icons.volume_off
        : value < 0.5
        ? Icons.volume_down
        : Icons.volume_up;

    return Row(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        IconButton(
          tooltip: muted ? strings.unmute : strings.mute,
          onPressed: onToggleMute,
          icon: Icon(icon),
          color: tokens.onScrim,
          disabledColor: tokens.onScrim.withValues(alpha: 0.38),
        ),
        if (showSlider)
          SizedBox(
            width: 96,
            child: MergeSemantics(
              child: Semantics(
                label: strings.volume,
                child: SliderTheme(
                  data: SliderThemeData(
                    activeTrackColor: tokens.onScrim,
                    inactiveTrackColor: tokens.onScrim.withValues(alpha: 0.3),
                    thumbColor: tokens.onScrim,
                    overlayColor: tokens.onScrim.withValues(alpha: 0.12),
                    trackHeight: 2,
                  ),
                  child: Slider(
                    value: value,
                    onChanged: onChanged,
                    semanticFormatterCallback: (double sliderValue) =>
                        '${(sliderValue * 100).round()}%',
                  ),
                ),
              ),
            ),
          ),
      ],
    );
  }
}
