// SPDX-License-Identifier: MIT

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../format.dart';
import '../l10n/choreia_strings.dart';
import '../theme/choreia_theme.dart';

/// Intent used by the timeline's own arrow-key handling.
final class _TimelineSeekIntent extends Intent {
  const _TimelineSeekIntent(this.value, {this.absolute = false});

  final Duration value;

  /// When true [value] is the target itself, otherwise it is a relative step.
  final bool absolute;
}

/// Seek bar with a separate buffered-ahead bar (FR-8, FR-7).
///
/// Renders the played range and the buffered range as two distinct bars, a
/// draggable thumb and a time preview while dragging. Dragging only previews;
/// the seek is committed on release (a tap seeks immediately). The bar is
/// keyboard reachable: Left/Right seek by [seekStep], Home/End jump to the
/// edges, and the accessibility node exposes the same actions plus the
/// current time as its value (A11Y-1, A11Y-2).
class Timeline extends StatefulWidget {
  /// Creates a seek bar.
  const Timeline({
    super.key,
    required this.tokens,
    required this.strings,
    required this.position,
    required this.duration,
    required this.buffered,
    this.onSeek,
    this.enabled = true,
    this.seekStep = const Duration(seconds: 5),
  });

  /// Host theme tokens.
  final ChoreiaThemeTokens tokens;

  /// Localized captions.
  final ChoreiaStrings strings;

  /// Current playback position.
  final Duration position;

  /// Total duration; zero disables seeking (live or not opened yet).
  final Duration duration;

  /// End of the buffered range, measured from the start.
  final Duration buffered;

  /// Called with the target position when the user seeks.
  final ValueChanged<Duration>? onSeek;

  /// Whether the bar reacts to input at all.
  final bool enabled;

  /// Keyboard and semantics seek step.
  final Duration seekStep;

  /// Effective interaction flag: a duration and a seek handler are required.
  bool get _canSeek => enabled && duration > Duration.zero && onSeek != null;

  @override
  State<Timeline> createState() => _TimelineState();
}

class _TimelineState extends State<Timeline> {
  final FocusNode _focusNode = FocusNode(debugLabel: 'Choreia timeline');
  double? _dragFraction;
  bool _focused = false;

  /// Target of the last seek that the parent has not confirmed yet.
  ///
  /// Repeated key presses seek from this optimistic value instead of the
  /// stale [Timeline.position], until the parent reports a new position.
  Duration? _pendingSeek;

  @override
  void didUpdateWidget(Timeline oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.position != widget.position) {
      _pendingSeek = null;
    }
  }

  @override
  void dispose() {
    _focusNode.dispose();
    super.dispose();
  }

  double _fractionOf(Duration value) {
    final int total = widget.duration.inMicroseconds;
    if (total <= 0) {
      return 0;
    }
    return (value.inMicroseconds / total).clamp(0.0, 1.0);
  }

  Duration _clampToDuration(Duration value) {
    if (value < Duration.zero) {
      return Duration.zero;
    }
    if (widget.duration > Duration.zero && value > widget.duration) {
      return widget.duration;
    }
    return value;
  }

  void _seekTo(Duration value) {
    final ValueChanged<Duration>? onSeek = widget.onSeek;
    if (!_canCommit || onSeek == null) {
      return;
    }
    final Duration target = _clampToDuration(value);
    setState(() {
      _pendingSeek = target;
    });
    onSeek(target);
  }

  bool get _canCommit => widget.enabled && widget.onSeek != null;

  void _previewAt(double dx, double width) {
    if (width <= 0) {
      return;
    }
    setState(() {
      _dragFraction = (dx / width).clamp(0.0, 1.0);
    });
  }

  void _commitPreview() {
    final double? fraction = _dragFraction;
    if (fraction == null) {
      return;
    }
    setState(() {
      _dragFraction = null;
    });
    _seekTo(widget.duration * fraction);
  }

  void _cancelPreview() {
    if (_dragFraction == null) {
      return;
    }
    setState(() {
      _dragFraction = null;
    });
  }

  @override
  Widget build(BuildContext context) {
    final ChoreiaThemeTokens tokens = widget.tokens;
    final bool canSeek = widget._canSeek;
    final Duration position = _pendingSeek ?? widget.position;
    final Duration duration = widget.duration;
    final double positionFraction = _fractionOf(position);
    final double bufferFraction = _fractionOf(widget.buffered);
    final double shownFraction = _dragFraction ?? positionFraction;
    final Duration preview = _dragFraction == null
        ? position
        : duration * _dragFraction!;
    final String valueText = duration > Duration.zero
        ? '${formatMediaTime(position)} / ${formatMediaTime(duration)}'
        : formatMediaTime(position);

    return LayoutBuilder(
      builder: (BuildContext context, BoxConstraints constraints) {
        final double width = constraints.maxWidth;
        return Semantics(
          slider: true,
          enabled: canSeek,
          label: widget.strings.seek,
          value: valueText,
          increasedValue: formatMediaTime(
            _clampToDuration(position + widget.seekStep),
          ),
          decreasedValue: formatMediaTime(
            _clampToDuration(position - widget.seekStep),
          ),
          onIncrease: canSeek
              ? () => _seekTo(position + widget.seekStep)
              : null,
          onDecrease: canSeek
              ? () => _seekTo(position - widget.seekStep)
              : null,
          child: MouseRegion(
            cursor: canSeek
                ? SystemMouseCursors.click
                : SystemMouseCursors.basic,
            child: FocusableActionDetector(
              enabled: canSeek,
              focusNode: _focusNode,
              onFocusChange: (bool focused) {
                setState(() {
                  _focused = focused;
                });
              },
              shortcuts: <ShortcutActivator, Intent>{
                const SingleActivator(
                  LogicalKeyboardKey.arrowLeft,
                ): _TimelineSeekIntent(
                  Duration(microseconds: -widget.seekStep.inMicroseconds),
                ),
                const SingleActivator(LogicalKeyboardKey.arrowRight):
                    _TimelineSeekIntent(widget.seekStep),
                const SingleActivator(LogicalKeyboardKey.home):
                    const _TimelineSeekIntent(Duration.zero, absolute: true),
                SingleActivator(LogicalKeyboardKey.end): _TimelineSeekIntent(
                  widget.duration,
                  absolute: true,
                ),
              },
              actions: <Type, Action<Intent>>{
                _TimelineSeekIntent: CallbackAction<_TimelineSeekIntent>(
                  onInvoke: (_TimelineSeekIntent intent) {
                    _seekTo(
                      intent.absolute ? intent.value : position + intent.value,
                    );
                    return null;
                  },
                ),
              },
              child: GestureDetector(
                behavior: HitTestBehavior.opaque,
                onTapUp: canSeek
                    ? (TapUpDetails details) {
                        final double dx = details.localPosition.dx;
                        if (width > 0) {
                          _seekTo(duration * (dx / width).clamp(0.0, 1.0));
                        }
                      }
                    : null,
                onHorizontalDragStart: canSeek
                    ? (DragStartDetails details) =>
                          _previewAt(details.localPosition.dx, width)
                    : null,
                onHorizontalDragUpdate: canSeek
                    ? (DragUpdateDetails details) =>
                          _previewAt(details.localPosition.dx, width)
                    : null,
                onHorizontalDragEnd: canSeek
                    ? (DragEndDetails details) => _commitPreview()
                    : null,
                onHorizontalDragCancel: canSeek ? _cancelPreview : null,
                child: SizedBox(
                  height: 40,
                  width: double.infinity,
                  child: Stack(
                    clipBehavior: Clip.none,
                    children: <Widget>[
                      Positioned.fill(
                        child: CustomPaint(
                          painter: TimelinePainter(
                            positionFraction: shownFraction,
                            bufferFraction: bufferFraction,
                            playedColor: tokens.onScrim,
                            bufferColor: tokens.onScrim.withValues(alpha: 0.55),
                            trackColor: tokens.onScrim.withValues(alpha: 0.24),
                            thumbColor: tokens.onScrim,
                            focusColor: tokens.onScrim,
                            focused: _focused,
                          ),
                        ),
                      ),
                      if (_dragFraction != null)
                        Positioned(
                          left: (shownFraction * (width - 56)).clamp(
                            0.0,
                            width > 56 ? width - 56 : 0.0,
                          ),
                          top: 0,
                          child: DecoratedBox(
                            decoration: BoxDecoration(
                              color: tokens.scrim,
                              borderRadius: BorderRadius.circular(
                                tokens.radiusSmall,
                              ),
                              border: Border.all(
                                color: tokens.onScrim.withValues(alpha: 0.4),
                              ),
                            ),
                            child: Padding(
                              padding: EdgeInsets.symmetric(
                                horizontal: tokens.radiusSmall,
                                vertical: 2,
                              ),
                              child: Text(
                                formatMediaTime(preview),
                                style: tokens.captionStyle.copyWith(
                                  color: tokens.onScrim,
                                ),
                              ),
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}

/// Paints the timeline: a buffered lane above the played/remaining track.
///
/// The two lanes are separate bars on purpose (FR-8): the buffered-ahead
/// range never hides the playback position, and the fields are public so
/// tests and hosts can audit what is drawn.
class TimelinePainter extends CustomPainter {
  /// Creates a painter.
  const TimelinePainter({
    required this.positionFraction,
    required this.bufferFraction,
    required this.playedColor,
    required this.bufferColor,
    required this.trackColor,
    required this.thumbColor,
    required this.focusColor,
    this.focused = false,
  });

  /// Played range as a fraction of the duration, `0..1`.
  final double positionFraction;

  /// Buffered-ahead range as a fraction of the duration, `0..1`.
  final double bufferFraction;

  /// Colour of the played range.
  final Color playedColor;

  /// Colour of the buffered-ahead bar.
  final Color bufferColor;

  /// Colour of the remaining track.
  final Color trackColor;

  /// Colour of the drag thumb.
  final Color thumbColor;

  /// Colour of the focus ring.
  final Color focusColor;

  /// Whether the keyboard focus ring is drawn.
  final bool focused;

  /// Height of the playback bar.
  static const double trackHeight = 4;

  /// Height of the separate buffered lane.
  static const double bufferHeight = 2;

  @override
  void paint(Canvas canvas, Size size) {
    final double mainTop = size.height - 12;
    final double bufferTop = mainTop - 8;
    final double width = size.width;

    final Paint paint = Paint();

    // Remaining track.
    final RRect track = RRect.fromRectAndRadius(
      Rect.fromLTWH(0, mainTop, width, trackHeight),
      const Radius.circular(trackHeight / 2),
    );
    canvas.drawRRect(track, paint..color = trackColor);

    // Separate buffered-ahead lane (FR-8).
    final double bufferedWidth = width * bufferFraction.clamp(0.0, 1.0);
    if (bufferedWidth > 0) {
      final RRect buffer = RRect.fromRectAndRadius(
        Rect.fromLTWH(0, bufferTop, bufferedWidth, bufferHeight),
        const Radius.circular(bufferHeight / 2),
      );
      canvas.drawRRect(buffer, paint..color = bufferColor);
    }

    // Played range over the remaining track.
    final double playedWidth = width * positionFraction.clamp(0.0, 1.0);
    if (playedWidth > 0) {
      final RRect played = RRect.fromRectAndRadius(
        Rect.fromLTWH(0, mainTop, playedWidth, trackHeight),
        const Radius.circular(trackHeight / 2),
      );
      canvas.drawRRect(played, paint..color = playedColor);
    }

    // Thumb.
    final Offset thumbCenter = Offset(playedWidth, mainTop + trackHeight / 2);
    canvas.drawCircle(thumbCenter, 5, paint..color = thumbColor);

    // Visible keyboard focus ring (A11Y-1).
    if (focused) {
      final RRect ring = RRect.fromRectAndRadius(
        Rect.fromLTWH(-4, mainTop - 4, width + 8, trackHeight + 8),
        const Radius.circular(8),
      );
      canvas.drawRRect(
        ring,
        paint
          ..color = focusColor
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2,
      );
    }
  }

  @override
  bool shouldRepaint(TimelinePainter oldDelegate) {
    return oldDelegate.positionFraction != positionFraction ||
        oldDelegate.bufferFraction != bufferFraction ||
        oldDelegate.playedColor != playedColor ||
        oldDelegate.bufferColor != bufferColor ||
        oldDelegate.trackColor != trackColor ||
        oldDelegate.thumbColor != thumbColor ||
        oldDelegate.focusColor != focusColor ||
        oldDelegate.focused != focused;
  }
}
