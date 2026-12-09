// SPDX-License-Identifier: MIT

import 'package:flutter/material.dart';

import '../l10n/choreia_strings.dart';
import '../theme/choreia_motion.dart';
import '../theme/choreia_theme.dart';

/// Buffering / reconnecting indicator shown while the player waits (FR-4,
/// FR-8, FR-14).
///
/// A spinner with the localized caption: [ChoreiaStrings.buffering] normally,
/// [ChoreiaStrings.reconnecting] while the controller retries after a
/// transient failure ([reconnectingAttempt] is non-null, FR-4). Under reduced
/// motion the spinner is replaced by a static icon, so nothing rotates on its
/// own (A11Y-4). The caption is a live region so screen readers announce the
/// wait and the reconnect (A11Y-2).
class BufferingIndicator extends StatelessWidget {
  /// Creates a buffering indicator.
  const BufferingIndicator({
    super.key,
    required this.tokens,
    required this.strings,
    required this.motion,
    this.reconnectingAttempt,
  });

  /// Host theme tokens.
  final ChoreiaThemeTokens tokens;

  /// Localized captions.
  final ChoreiaStrings strings;

  /// Motion tokens; reduced motion swaps the spinner for a static icon.
  final ChoreiaMotion motion;

  /// 1-based reconnect attempt, or null during plain buffering.
  final int? reconnectingAttempt;

  @override
  Widget build(BuildContext context) {
    final bool reconnecting = reconnectingAttempt != null;
    final String label = reconnecting
        ? strings.reconnecting
        : strings.buffering;

    final Widget spinner = motion.reducedMotion
        ? Icon(Icons.hourglass_empty, color: tokens.onScrim, size: 28)
        : SizedBox(
            width: 36,
            height: 36,
            child: CircularProgressIndicator(
              strokeWidth: 3,
              valueColor: AlwaysStoppedAnimation<Color>(tokens.onScrim),
            ),
          );

    return Semantics(
      container: true,
      liveRegion: true,
      label: label,
      child: ExcludeSemantics(
        child: DecoratedBox(
          decoration: BoxDecoration(
            color: tokens.scrim.withValues(alpha: 0.72),
            borderRadius: BorderRadius.circular(tokens.radiusMedium),
          ),
          child: Padding(
            padding: EdgeInsets.all(tokens.radiusSmall * 2),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                spinner,
                SizedBox(height: tokens.radiusSmall),
                Text(
                  label,
                  style: tokens.captionStyle.copyWith(color: tokens.onScrim),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
