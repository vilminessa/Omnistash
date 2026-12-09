// SPDX-License-Identifier: MIT

import '../api/errors.dart';
import '../api/media_source.dart';
import '../api/media_track.dart';
import '../api/playback_state.dart';

/// Events reported by a [PlaybackEngine] implementation.
///
/// Engine events describe playback facts only; sequence numbers, retries and
/// the public state machine belong to the controller.
sealed class EngineEvent {
  const EngineEvent();
}

/// The engine entered [state].
final class EngineStateChanged extends EngineEvent {
  const EngineStateChanged(this.state);

  /// New playback state; `idle`/`loading` are ignored by the controller.
  final PlaybackState state;
}

/// The engine position changed.
final class EnginePositionChanged extends EngineEvent {
  const EnginePositionChanged(this.position);

  /// Current position.
  final Duration position;
}

/// The engine duration became known or changed.
final class EngineDurationChanged extends EngineEvent {
  const EngineDurationChanged(this.duration);

  /// Current total duration.
  final Duration duration;
}

/// The engine buffered-ahead position changed.
final class EngineBufferedChanged extends EngineEvent {
  const EngineBufferedChanged(this.buffered);

  /// End of the buffered range, measured from the start.
  final Duration buffered;
}

/// The engine reported the available tracks.
final class EngineTracksChanged extends EngineEvent {
  const EngineTracksChanged(this.tracks);

  /// Available tracks.
  final List<MediaTrack> tracks;
}

/// The engine selected a track.
final class EngineTrackSelected extends EngineEvent {
  const EngineTrackSelected(this.track);

  /// The selected track.
  final MediaTrack track;
}

/// The engine failed with a named [error].
final class EngineError extends EngineEvent {
  const EngineError(this.error);

  /// The named failure.
  final ChoreiaError error;
}

/// Native playback backend seam (PLT-2).
///
/// The Dart layer never talks to a codec directly, only through this
/// interface. A controller owns one engine: it listens to [events] and
/// forwards host commands. [events] must be a broadcast stream.
///
/// Implementations must resolve every method exactly once and must not emit
/// events after [dispose] completes (IF-5).
abstract interface class PlaybackEngine {
  /// Playback and lifecycle events of this engine.
  Stream<EngineEvent> get events;

  /// Opens [source], replacing any previously opened media.
  Future<void> open(MediaSource source);

  /// Starts or resumes playback.
  Future<void> play();

  /// Pauses playback.
  Future<void> pause();

  /// Seeks to [position].
  Future<void> seek(Duration position);

  /// Sets output volume in `[0, 1]`.
  Future<void> setVolume(double volume);

  /// Sets playback rate; the player accepts `0.25..4.0`.
  Future<void> setRate(double rate);

  /// Selects [track] among the available tracks.
  Future<void> selectTrack(MediaTrack track);

  /// Releases native resources; idempotent.
  Future<void> dispose();
}
