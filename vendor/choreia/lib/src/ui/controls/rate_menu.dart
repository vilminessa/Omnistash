// SPDX-License-Identifier: MIT

import 'package:flutter/material.dart';

import '../l10n/choreia_strings.dart';
import '../theme/choreia_theme.dart';

/// Playback speed menu (FR-7: 0.25x - 4x).
///
/// Lists [rates]; the current [rate] is checked. Selecting an entry calls
/// [onChanged]. The trigger is labelled with the speed caption and the current
/// value (A11Y-2).
class RateMenu extends StatelessWidget {
  /// Creates a rate menu.
  const RateMenu({
    super.key,
    required this.tokens,
    required this.strings,
    required this.rate,
    this.onChanged,
    this.showLabel = true,
  });

  /// Selectable rates, within [ChoreiaController.minRate]..[maxRate].
  static const List<double> rates = <double>[
    0.25,
    0.5,
    0.75,
    1,
    1.25,
    1.5,
    1.75,
    2,
    3,
    4,
  ];

  /// Host theme tokens.
  final ChoreiaThemeTokens tokens;

  /// Localized captions.
  final ChoreiaStrings strings;

  /// Current playback rate.
  final double rate;

  /// Called with the selected rate.
  final ValueChanged<double>? onChanged;

  /// Whether the current rate is rendered next to the icon.
  final bool showLabel;

  /// Formats [value] as `1x`, `1.5x`, `0.25x`.
  static String formatRate(double value) {
    final String text = value
        .toStringAsFixed(2)
        .replaceFirst(RegExp(r'0+$'), '')
        .replaceFirst(RegExp(r'\.$'), '');
    return '${text}x';
  }

  @override
  Widget build(BuildContext context) {
    return PopupMenuButton<double>(
      tooltip: '${strings.speed}: ${formatRate(rate)}',
      enabled: onChanged != null,
      onSelected: onChanged,
      itemBuilder: (BuildContext context) {
        return <PopupMenuEntry<double>>[
          for (final double value in rates)
            PopupMenuItem<double>(
              value: value,
              child: Row(
                children: <Widget>[
                  SizedBox(
                    width: 24,
                    child: value == rate
                        ? Icon(Icons.check, size: 18, color: tokens.accent)
                        : null,
                  ),
                  Text(formatRate(value)),
                ],
              ),
            ),
        ];
      },
      child: Padding(
        padding: EdgeInsets.symmetric(horizontal: tokens.radiusSmall),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            Icon(Icons.speed, size: 20, color: tokens.onScrim),
            if (showLabel) ...<Widget>[
              SizedBox(width: tokens.radiusSmall / 2),
              Text(
                formatRate(rate),
                style: tokens.captionStyle.copyWith(color: tokens.onScrim),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
