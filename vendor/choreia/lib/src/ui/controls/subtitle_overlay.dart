// SPDX-License-Identifier: MIT

import 'package:flutter/material.dart';

import '../../subtitles/subtitle_cue.dart';
import '../../subtitles/subtitle_track.dart';
import '../l10n/choreia_strings.dart';
import '../theme/choreia_motion.dart';
import '../theme/choreia_theme.dart';

/// Active subtitle cue rendered over the video (FR-12, A11Y-2).
///
/// The cue comes from [SubtitleTrack.activeCuesAt] for the current
/// [position], so overlapping cues are all shown and the display follows
/// `PositionChanged` without any timer. Styling uses host tokens (a scrim panel
/// with the AA-checked foreground), never cue colours alone: the text is the
/// caption, and the whole block is a live region for screen readers. Cue
/// changes animate with [ChoreiaMotion], which collapses to zero under reduced
/// motion (A11Y-4).
class SubtitleOverlay extends StatelessWidget {
  /// Creates a subtitle overlay.
  const SubtitleOverlay({
    super.key,
    required this.tokens,
    required this.strings,
    required this.motion,
    required this.position,
    this.track,
    this.visible = true,
  });

  /// Host theme tokens.
  final ChoreiaThemeTokens tokens;

  /// Localized captions.
  final ChoreiaStrings strings;

  /// Motion tokens; reduced motion disables the cue transition.
  final ChoreiaMotion motion;

  /// Current playback position that selects the active cues.
  final Duration position;

  /// Subtitle track to read cues from; null hides the overlay.
  final SubtitleTrack? track;

  /// Whether the user turned subtitles on.
  final bool visible;

  @override
  Widget build(BuildContext context) {
    final SubtitleTrack? currentTrack = track;
    final List<SubtitleCue> cues = visible && currentTrack != null
        ? currentTrack.activeCuesAt(position)
        : const <SubtitleCue>[];
    final String text = cues
        .map((SubtitleCue cue) => cue.plainText)
        .where((String line) => line.isNotEmpty)
        .join('\n');

    return AnimatedSwitcher(
      duration: motion.medium,
      switchInCurve: motion.standardCurve,
      switchOutCurve: motion.decelerateCurve,
      child: text.isEmpty
          ? const SizedBox.shrink(key: ValueKey<String>('empty'))
          : Semantics(
              key: ValueKey<String>(text),
              container: true,
              liveRegion: true,
              label: '${strings.subtitles}: $text',
              child: ExcludeSemantics(
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    color: tokens.scrim,
                    borderRadius: BorderRadius.circular(tokens.radiusSmall),
                  ),
                  child: Padding(
                    padding: EdgeInsets.symmetric(
                      horizontal: tokens.radiusSmall * 1.5,
                      vertical: tokens.radiusSmall,
                    ),
                    child: Text(
                      text,
                      textAlign: TextAlign.center,
                      style: tokens.bodyStyle.copyWith(color: tokens.onScrim),
                    ),
                  ),
                ),
              ),
            ),
    );
  }
}
