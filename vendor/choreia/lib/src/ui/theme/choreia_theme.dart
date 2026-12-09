// SPDX-License-Identifier: MIT

import 'dart:math' as math;

import 'package:flutter/material.dart';

/// Design tokens the player reads from the host [ThemeData] (IF-7).
///
/// Every colour, radius, text style and animation duration used by the player
/// UI comes from this class: nothing is hardcoded, so the player follows the
/// embedding application's theme instead of shipping its own palette.
///
/// ## Contrast (A11Y-3)
///
/// [ChoreiaThemeTokens.from] checks every foreground/background pair against
/// WCAG AA - 4.5:1 for text, 3:1 for UI components - using [contrastRatio].
/// When a host pair fails, the token is replaced with a readable pair from
/// the host palette and, only as a last resort, with black or white;
/// [fallbackUsed] becomes `true` either way, so the fallback is never silent.
/// [contrastRatio] is public so hosts can audit their own themes.
@immutable
final class ChoreiaThemeTokens {
  /// Creates a token set from explicit values.
  ///
  /// Application code should normally use [ChoreiaThemeTokens.from].
  const ChoreiaThemeTokens({
    required this.surface,
    required this.text,
    required this.accent,
    required this.onAccent,
    required this.error,
    required this.onError,
    required this.scrim,
    required this.onScrim,
    required this.radiusSmall,
    required this.radiusMedium,
    required this.radiusLarge,
    required this.titleStyle,
    required this.bodyStyle,
    required this.labelStyle,
    required this.captionStyle,
    required this.animationFast,
    required this.animationMedium,
    required this.animationSlow,
    this.fallbackUsed = false,
  });

  /// Resolves the player tokens from the host [theme].
  ///
  /// Colours come from the host [ColorScheme], text styles from its
  /// [TextTheme] and radii from its component shapes. Pairs that fail WCAG AA
  /// are replaced - first with other colours from the host palette, then,
  /// only if those fail too, with pure black or white - and [fallbackUsed]
  /// is set to `true`.
  ///
  /// Results are cached per [ThemeData] instance, so repeated builds (and
  /// [ChoreiaMotion.of], which resolves tokens too) do not re-run the
  /// contrast checks.
  factory ChoreiaThemeTokens.from(ThemeData theme) {
    final ChoreiaThemeTokens? cached = _cache[theme];
    if (cached != null) {
      return cached;
    }
    final ChoreiaThemeTokens tokens = _resolve(theme);
    _cache[theme] = tokens;
    return tokens;
  }

  /// Resolved tokens per host theme; weak keys keep the cache leak-free.
  static final Expando<ChoreiaThemeTokens> _cache = Expando<ChoreiaThemeTokens>(
    'ChoreiaThemeTokens',
  );

  static ChoreiaThemeTokens _resolve(ThemeData theme) {
    final ColorScheme scheme = theme.colorScheme;

    final Color surface = scheme.surface;
    Color text = scheme.onSurface;
    Color accent = scheme.primary;
    Color onAccent = scheme.onPrimary;
    final Color error = scheme.error;
    Color onError = scheme.onError;
    final Color scrim = scheme.scrim;
    Color onScrim = scheme.onInverseSurface;

    bool fallbackUsed = false;

    if (contrastRatio(text, surface) < _aaText) {
      text = _fallbackOn(surface, scheme);
      fallbackUsed = true;
    }
    if (contrastRatio(onAccent, accent) < _aaText) {
      onAccent = _fallbackOn(accent, scheme);
      fallbackUsed = true;
    }
    if (contrastRatio(accent, surface) < _aaComponent) {
      // The accent is not distinguishable from the surface: reuse the
      // verified text pair so controls stay visible.
      accent = text;
      onAccent = surface;
      fallbackUsed = true;
    }
    if (contrastRatio(onError, error) < _aaText) {
      onError = _fallbackOn(error, scheme);
      fallbackUsed = true;
    }
    if (contrastRatio(onScrim, scrim) < _aaText) {
      onScrim = _fallbackOn(scrim, scheme);
      fallbackUsed = true;
    }

    final TextTheme textTheme = theme.textTheme;
    final double radius = _hostRadius(theme);

    return ChoreiaThemeTokens(
      surface: surface,
      text: text,
      accent: accent,
      onAccent: onAccent,
      error: error,
      onError: onError,
      scrim: scrim,
      onScrim: onScrim,
      radiusSmall: radius * 0.5,
      radiusMedium: radius,
      radiusLarge: radius * 1.5,
      titleStyle: _resolvedStyle(textTheme.titleMedium, text),
      bodyStyle: _resolvedStyle(textTheme.bodyMedium, text),
      labelStyle: _resolvedStyle(textTheme.labelLarge, text),
      captionStyle: _resolvedStyle(textTheme.bodySmall, text),
      animationFast: Durations.short3,
      animationMedium: Durations.short4,
      animationSlow: Durations.medium2,
      fallbackUsed: fallbackUsed,
    );
  }

  /// WCAG AA minimum contrast for normal text.
  static const double _aaText = 4.5;

  /// WCAG AA minimum contrast for UI components and graphical objects.
  static const double _aaComponent = 3.0;

  /// Radius used when the host theme defines no rounded component shape.
  static const double _defaultRadius = 8;

  /// Main player surface background.
  final Color surface;

  /// Primary text and icon colour on [surface].
  final Color text;

  /// Accent colour for active controls (progress fill, primary buttons).
  final Color accent;

  /// Content colour drawn on top of [accent].
  final Color onAccent;

  /// Error colour for failure states.
  final Color error;

  /// Content colour drawn on top of [error].
  final Color onError;

  /// Overlay colour behind controls in fullscreen and over video.
  final Color scrim;

  /// Content colour drawn on top of [scrim].
  final Color onScrim;

  /// Small radius: chips, badges, compact controls.
  final double radiusSmall;

  /// Medium radius: buttons, panels, the control bar.
  final double radiusMedium;

  /// Large radius: dialogs, sheets, menus.
  final double radiusLarge;

  /// Title style: track name, dialog headings.
  final TextStyle titleStyle;

  /// Body style: regular text and menu entries.
  final TextStyle bodyStyle;

  /// Label style: control labels and buttons.
  final TextStyle labelStyle;

  /// Caption style: time codes, hints, secondary information.
  final TextStyle captionStyle;

  /// Duration of short transitions (hover, focus, icon swaps).
  final Duration animationFast;

  /// Duration of standard transitions (control bar, overlays).
  final Duration animationMedium;

  /// Duration of larger transitions (fullscreen, panel reveal).
  final Duration animationSlow;

  /// Whether any host colour pair failed WCAG AA and a fallback was applied.
  ///
  /// When `true`, at least one token no longer comes from the host theme but
  /// from a guaranteed-contrast pair - the substitution is explicit so hosts
  /// can fix their palette instead of wondering why the player ignores it.
  final bool fallbackUsed;

  /// WCAG 2.x contrast ratio between [foreground] and [background].
  ///
  /// Both colours are measured by their relative luminance; translucent
  /// colours are compared by their RGB components, so callers should pass the
  /// opaque colours they actually render.
  static double contrastRatio(Color foreground, Color background) {
    final double a = foreground.computeLuminance();
    final double b = background.computeLuminance();
    return (math.max(a, b) + 0.05) / (math.min(a, b) + 0.05);
  }

  /// Best available foreground over [background] when the host pair fails.
  ///
  /// The host's own palette is tried first, so a broken pair is repaired with
  /// colours the host chose: its text colour ([ColorScheme.onSurface]) and
  /// the inverse surface pair ([ColorScheme.inverseSurface],
  /// [ColorScheme.onInverseSurface]). Pure black or white is the documented
  /// last resort for palettes where nothing from the host reaches WCAG AA -
  /// see [_guaranteedOn].
  static Color _fallbackOn(Color background, ColorScheme scheme) {
    final List<Color> hostCandidates = <Color>[
      scheme.onSurface,
      scheme.inverseSurface,
      scheme.onInverseSurface,
    ];
    for (final Color candidate in hostCandidates) {
      if (contrastRatio(candidate, background) >= _aaText) {
        return candidate;
      }
    }
    return _guaranteedOn(background);
  }

  /// Black or white, whichever contrasts more with [background].
  ///
  /// This is the last resort only: one of the two always reaches at least
  /// 4.58:1, so the pair is readable even when the host palette is not.
  static Color _guaranteedOn(Color background) {
    final double luminance = background.computeLuminance();
    // (L + 0.05) / 0.05 vs 1.05 / (L + 0.05) cross at L = 0.1791.
    return luminance > 0.1791 ? Colors.black : Colors.white;
  }

  /// Host radius read from rounded component shapes, or [_defaultRadius].
  static double _hostRadius(ThemeData theme) {
    final List<ShapeBorder?> shapes = <ShapeBorder?>[
      theme.cardTheme.shape,
      theme.dialogTheme.shape,
      theme.bottomSheetTheme.shape,
    ];
    for (final ShapeBorder? shape in shapes) {
      if (shape is RoundedRectangleBorder) {
        final BorderRadius radius = shape.borderRadius.resolve(
          TextDirection.ltr,
        );
        if (radius.topLeft.x > 0) {
          return radius.topLeft.x;
        }
      }
    }
    return _defaultRadius;
  }

  /// Host text style with its colour replaced by the verified [color].
  static TextStyle _resolvedStyle(TextStyle? hostStyle, Color color) {
    return (hostStyle ?? const TextStyle()).copyWith(color: color);
  }
}
