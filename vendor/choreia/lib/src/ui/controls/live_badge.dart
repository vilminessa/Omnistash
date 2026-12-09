// SPDX-License-Identifier: MIT

import 'package:flutter/material.dart';

import '../l10n/choreia_strings.dart';
import '../theme/choreia_theme.dart';

/// "Live" badge for streams without a known duration (FR-3).
///
/// A text label - not only a coloured dot - so the state is readable without
/// colour perception (A11Y-2). Colours come from the guaranteed-contrast
/// error pair of the host theme.
class LiveBadge extends StatelessWidget {
  /// Creates a live badge.
  const LiveBadge({super.key, required this.tokens, required this.strings});

  /// Host theme tokens.
  final ChoreiaThemeTokens tokens;

  /// Localized captions.
  final ChoreiaStrings strings;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      container: true,
      label: strings.live,
      child: ExcludeSemantics(
        child: DecoratedBox(
          decoration: BoxDecoration(
            color: tokens.error,
            borderRadius: BorderRadius.circular(tokens.radiusSmall),
          ),
          child: Padding(
            padding: EdgeInsets.symmetric(
              horizontal: tokens.radiusSmall,
              vertical: 2,
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                Container(
                  width: 8,
                  height: 8,
                  decoration: BoxDecoration(
                    color: tokens.onError,
                    shape: BoxShape.circle,
                  ),
                ),
                SizedBox(width: tokens.radiusSmall / 2),
                Text(
                  strings.live,
                  style: tokens.captionStyle.copyWith(color: tokens.onError),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
