// SPDX-License-Identifier: MIT

import 'package:flutter/material.dart';

import '../../api/errors.dart';
import '../l10n/choreia_strings.dart';
import '../theme/choreia_theme.dart';

/// Localized caption for an error [kind] (FR-15, A11Y-5).
///
/// The machine view stays English (`kind.name` plus the stable code) on
/// purpose: it is what logs and issue reports quote. This caption is the
/// human-facing text and always comes from the dictionary, with the Russian
/// fallback documented in [ChoreiaStrings].
String choreiaErrorCaption(ChoreiaStrings strings, ChoreiaErrorKind kind) {
  return switch (kind) {
    ChoreiaErrorKind.network => strings.errorNetwork,
    ChoreiaErrorKind.notFound => strings.errorNotFound,
    ChoreiaErrorKind.forbidden => strings.errorForbidden,
    ChoreiaErrorKind.unsupported => strings.errorUnsupported,
    ChoreiaErrorKind.corrupt => strings.errorCorrupt,
    ChoreiaErrorKind.internal => strings.errorInternal,
  };
}

/// Failure panel: machine view, text and a retry button (FR-15, FR-17).
///
/// Shows the localized caption for the error kind, the server [ChoreiaError
/// .message] when the server supplied one, the stable machine identity
/// (`kind` and `code`) and a "retry" button that restarts from the last
/// position through [onRetry]. The panel sits on the host surface colour so
/// every text/background pair is the AA-checked token pair.
class ErrorView extends StatelessWidget {
  /// Creates an error panel.
  const ErrorView({
    super.key,
    required this.tokens,
    required this.strings,
    required this.error,
    this.onRetry,
  });

  /// Host theme tokens.
  final ChoreiaThemeTokens tokens;

  /// Localized captions.
  final ChoreiaStrings strings;

  /// The named failure to show.
  final ChoreiaError error;

  /// Called by the retry button; when null the button is disabled.
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final String caption = choreiaErrorCaption(strings, error.kind);
    final String? message = error.message;

    return Center(
      child: Material(
        color: tokens.surface,
        borderRadius: BorderRadius.circular(tokens.radiusLarge),
        child: Padding(
          padding: EdgeInsets.all(tokens.radiusSmall * 2),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 360),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                Icon(Icons.error_outline, color: tokens.error, size: 36),
                SizedBox(height: tokens.radiusSmall),
                Text(
                  caption,
                  textAlign: TextAlign.center,
                  style: tokens.titleStyle,
                ),
                if (message != null) ...<Widget>[
                  SizedBox(height: tokens.radiusSmall),
                  Text(
                    message,
                    textAlign: TextAlign.center,
                    style: tokens.bodyStyle,
                  ),
                ],
                SizedBox(height: tokens.radiusSmall),
                Text(
                  '${error.kind.name} - ${error.code}',
                  textAlign: TextAlign.center,
                  style: tokens.captionStyle.copyWith(
                    color: tokens.text.withValues(alpha: 0.7),
                  ),
                ),
                SizedBox(height: tokens.radiusMedium),
                FilledButton.icon(
                  onPressed: onRetry,
                  style: FilledButton.styleFrom(
                    backgroundColor: tokens.accent,
                    foregroundColor: tokens.onAccent,
                  ),
                  icon: const Icon(Icons.refresh),
                  label: Text(strings.retry),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
