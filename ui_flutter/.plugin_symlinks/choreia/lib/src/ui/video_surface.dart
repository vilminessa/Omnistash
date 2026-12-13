// SPDX-License-Identifier: MIT

import 'package:flutter/material.dart';

import 'l10n/choreia_strings.dart';
import 'theme/choreia_theme.dart';

/// Placeholder for the engine's video surface.
///
/// Renders the external [Texture] when the engine provided a [textureId], the
/// host's [artwork] in audio-only mode (FR-13), and a themed placeholder
/// otherwise. The surface is labelled for screen readers (A11Y-2).
class ChoreiaVideoSurface extends StatelessWidget {
  /// Creates a video surface.
  const ChoreiaVideoSurface({
    super.key,
    required this.tokens,
    required this.strings,
    required this.audioOnly,
    this.textureId,
    this.artwork,
    this.aspectRatio,
  });

  /// Host theme tokens.
  final ChoreiaThemeTokens tokens;

  /// Localized captions for the surface label.
  final ChoreiaStrings strings;

  /// Whether the stream carries audio only (no video track).
  final bool audioOnly;

  /// Engine external texture id; when null a placeholder is drawn.
  final int? textureId;

  /// Host-provided cover shown in audio-only mode.
  final Widget? artwork;

  /// Aspect ratio (width / height) of the video, used to letterbox [textureId].
  ///
  /// A [Texture] fills whatever box it is given, so a non-matching frame would
  /// stretch the video. The engine reports the video size once the file
  /// loaded; the host passes it here. When null (or non-positive) the texture
  /// fills the whole surface, as before the size is known.
  final double? aspectRatio;

  @override
  Widget build(BuildContext context) {
    final int? id = textureId;
    final Widget content;
    if (id != null) {
      final Widget texture = Texture(textureId: id);
      final double? ratio = aspectRatio;
      // Center loosens the tight constraints of the player's Stack, so
      // AspectRatio can fit the largest box of the video's own ratio inside
      // it (letterbox) instead of stretching the texture to every edge.
      content = ratio == null || ratio <= 0
          ? texture
          : Center(child: AspectRatio(aspectRatio: ratio, child: texture));
    } else if (audioOnly && artwork != null) {
      content = artwork!;
    } else {
      content = ColoredBox(
        color: tokens.surface,
        child: Center(
          child: Icon(
            audioOnly ? Icons.music_note : Icons.movie_outlined,
            size: 56,
            color: tokens.text.withValues(alpha: 0.4),
          ),
        ),
      );
    }
    return Semantics(
      image: true,
      label: audioOnly ? strings.audio : strings.video,
      child: ExcludeSemantics(child: content),
    );
  }
}
