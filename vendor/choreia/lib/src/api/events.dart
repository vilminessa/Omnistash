// SPDX-License-Identifier: MIT

import 'errors.dart';
import 'media_track.dart';
import 'playback_state.dart';

/// Lifecycle event emitted by the controller's broadcast event stream
/// (FR-14, IF-2).
///
/// Every event carries a monotonically increasing [seq] assigned by the
/// controller, so hosts can order events even across asynchronous delivery.
sealed class ChoreiaEvent {
  const ChoreiaEvent(this.seq);

  /// Monotonic sequence number, unique per controller instance.
  final int seq;
}

/// The playback state changed from [previous] to [state].
final class StateChanged extends ChoreiaEvent {
  const StateChanged(super.seq, {required this.state, this.previous});

  /// The new state.
  final PlaybackState state;

  /// The state before the change, or `null` for the first event.
  final PlaybackState? previous;
}

/// The playback position advanced or jumped.
final class PositionChanged extends ChoreiaEvent {
  const PositionChanged(super.seq, this.position);

  /// Current position.
  final Duration position;
}

/// The total duration became known or changed (live streams may update it).
final class DurationChanged extends ChoreiaEvent {
  const DurationChanged(super.seq, this.duration);

  /// Current total duration.
  final Duration duration;
}

/// The buffered-ahead position changed (FR-8).
final class BufferedChanged extends ChoreiaEvent {
  const BufferedChanged(super.seq, this.buffered);

  /// End of the buffered range, measured from the start.
  final Duration buffered;
}

/// The set of available tracks changed (FR-9).
final class TracksChanged extends ChoreiaEvent {
  const TracksChanged(super.seq, this.tracks);

  /// Available tracks; treat as immutable.
  final List<MediaTrack> tracks;
}

/// A track was selected (FR-9).
final class TrackSelected extends ChoreiaEvent {
  const TrackSelected(super.seq, this.track);

  /// The now-selected track (with `selected == true`).
  final MediaTrack track;
}

/// Playback failed with a named [error] (FR-15).
final class ErrorOccurred extends ChoreiaEvent {
  const ErrorOccurred(super.seq, this.error);

  /// The named failure.
  final ChoreiaError error;
}

/// The stream played to its end (FR-5).
final class Completed extends ChoreiaEvent {
  const Completed(super.seq);
}

/// The player is retrying after a transient failure (FR-4).
///
/// Reserved event: the controller does not produce it yet; the retry/backoff
/// loop that emits it arrives with the engine wave.
final class Reconnecting extends ChoreiaEvent {
  const Reconnecting(super.seq, {required this.attempt, required this.delay});

  /// 1-based retry attempt number.
  final int attempt;

  /// Backoff delay before this attempt.
  final Duration delay;
}
