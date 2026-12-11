// SPDX-License-Identifier: MIT

import 'package:flutter/foundation.dart';

import '../api/errors.dart';
import '../api/media_track.dart';
import '../api/playback_state.dart';

/// Immutable snapshot of the controller state the player UI renders.
///
/// The widget layer folds the controller's events into this value so every
/// control reads one consistent picture per frame: state, position, duration,
/// buffered-ahead position, volume, rate, tracks, the last error and the
/// reconnect attempt.
@immutable
class ChoreiaPlayerUiState {
  /// Creates a snapshot; defaults describe the idle player.
  const ChoreiaPlayerUiState({
    this.state = PlaybackState.idle,
    this.position = Duration.zero,
    this.duration = Duration.zero,
    this.buffered = Duration.zero,
    this.volume = 1,
    this.rate = 1,
    this.tracks = const <MediaTrack>[],
    this.error,
    this.reconnectingAttempt,
  });

  /// Sentinel for [copyWith]: distinguishes "keep" from an explicit null.
  static const Object _notProvided = Object();

  /// Last playback state.
  final PlaybackState state;

  /// Last reported position.
  final Duration position;

  /// Last known duration; zero while unknown (live streams).
  final Duration duration;

  /// Last known buffered-ahead position (FR-8).
  final Duration buffered;

  /// Current output volume, `0..1`.
  final double volume;

  /// Current playback rate, `0.25..4`.
  final double rate;

  /// Tracks reported by the engine (FR-9).
  final List<MediaTrack> tracks;

  /// Last named failure, kept until the next open.
  final ChoreiaError? error;

  /// 1-based reconnect attempt while the player retries (FR-4).
  final int? reconnectingAttempt;

  /// Whether playback is advancing.
  bool get isPlaying => state == PlaybackState.playing;

  /// Whether a session is open (loading, buffering, playing or paused).
  bool get hasSession =>
      state == PlaybackState.loading ||
      state == PlaybackState.buffering ||
      state == PlaybackState.playing ||
      state == PlaybackState.paused;

  /// Whether the player waits for data (or is preparing the first frame).
  bool get isBuffering =>
      state == PlaybackState.loading || state == PlaybackState.buffering;

  /// Whether the stream ended.
  bool get isCompleted => state == PlaybackState.completed;

  /// Whether a named failure is shown.
  bool get hasError => state == PlaybackState.error && error != null;

  /// Whether the duration is unknown, the usual live-stream shape.
  bool get isLive => duration <= Duration.zero;

  /// Copy with the given fields replaced.
  ///
  /// [error] and [reconnectingAttempt] accept an explicit `null` to clear.
  ChoreiaPlayerUiState copyWith({
    PlaybackState? state,
    Duration? position,
    Duration? duration,
    Duration? buffered,
    double? volume,
    double? rate,
    List<MediaTrack>? tracks,
    Object? error = _notProvided,
    Object? reconnectingAttempt = _notProvided,
  }) {
    return ChoreiaPlayerUiState(
      state: state ?? this.state,
      position: position ?? this.position,
      duration: duration ?? this.duration,
      buffered: buffered ?? this.buffered,
      volume: volume ?? this.volume,
      rate: rate ?? this.rate,
      tracks: tracks ?? this.tracks,
      error: identical(error, _notProvided)
          ? this.error
          : error as ChoreiaError?,
      reconnectingAttempt: identical(reconnectingAttempt, _notProvided)
          ? this.reconnectingAttempt
          : reconnectingAttempt as int?,
    );
  }
}
