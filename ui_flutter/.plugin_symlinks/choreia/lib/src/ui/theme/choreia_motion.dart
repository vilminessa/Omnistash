// SPDX-License-Identifier: MIT

import 'package:flutter/material.dart';

import 'choreia_theme.dart';

/// Motion tokens for the player UI, gated by the host's reduced-motion
/// setting (A11Y-4).
///
/// When the host asks for reduced motion ([MediaQueryData.disableAnimations],
/// which platforms map from `prefers-reduced-motion` and the OS "reduce
/// motion" switch), every duration collapses to [Duration.zero] and curves
/// become [Curves.linear]: transitions still complete instantly instead of
/// being dropped, so state changes stay observable.
@immutable
final class ChoreiaMotion {
  /// Creates a motion set from explicit values.
  const ChoreiaMotion({
    required this.fast,
    required this.medium,
    required this.slow,
    required this.standardCurve,
    required this.emphasizedCurve,
    required this.decelerateCurve,
    required this.reducedMotion,
  });

  /// Motion for the host's current [context].
  ///
  /// Reads durations from [ChoreiaThemeTokens.from] and the reduced-motion
  /// flag from [MediaQuery] and the platform accessibility features.
  factory ChoreiaMotion.of(BuildContext context) {
    return ChoreiaMotion.fromTokens(
      ChoreiaThemeTokens.from(Theme.of(context)),
      reducedMotion: reduceMotionOf(context),
    );
  }

  /// Whether the host asked for reduced motion in [context].
  ///
  /// True when [MediaQueryData.disableAnimations] is set or when the platform
  /// reports [AccessibilityFeatures.reduceMotion] - on some platforms the
  /// latter does not set the former, so both are checked (A11Y-4).
  static bool reduceMotionOf(BuildContext context) {
    final bool disableAnimations =
        MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    final bool reduceMotion =
        View.maybeOf(context)
            ?.platformDispatcher
            .accessibilityFeatures
            .reduceMotion ??
        false;
    return disableAnimations || reduceMotion;
  }

  /// Motion for the given [tokens], zeroed when [reducedMotion] is set.
  factory ChoreiaMotion.fromTokens(
    ChoreiaThemeTokens tokens, {
    required bool reducedMotion,
  }) {
    if (reducedMotion) {
      return const ChoreiaMotion(
        fast: Duration.zero,
        medium: Duration.zero,
        slow: Duration.zero,
        standardCurve: Curves.linear,
        emphasizedCurve: Curves.linear,
        decelerateCurve: Curves.linear,
        reducedMotion: true,
      );
    }
    return ChoreiaMotion(
      fast: tokens.animationFast,
      medium: tokens.animationMedium,
      slow: tokens.animationSlow,
      standardCurve: Easing.standard,
      emphasizedCurve: Easing.emphasizedDecelerate,
      decelerateCurve: Easing.standardDecelerate,
      reducedMotion: false,
    );
  }

  /// Duration of short transitions (hover, focus, icon swaps).
  final Duration fast;

  /// Duration of standard transitions (control bar, overlays).
  final Duration medium;

  /// Duration of larger transitions (fullscreen, panel reveal).
  final Duration slow;

  /// Curve for standard transitions.
  final Curve standardCurve;

  /// Curve for entering elements that need emphasis.
  final Curve emphasizedCurve;

  /// Curve for elements that leave the screen.
  final Curve decelerateCurve;

  /// Whether reduced motion is active; all durations are [Duration.zero].
  final bool reducedMotion;

  /// Returns [duration] unchanged, or [Duration.zero] under reduced motion.
  ///
  /// Use for one-off durations that are not part of this token set.
  Duration apply(Duration duration) => reducedMotion ? Duration.zero : duration;
}
