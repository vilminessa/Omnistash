// SPDX-License-Identifier: MIT

/// Explicit playback state exposed by the controller (FR-14).
///
/// The controller owns [idle] and [loading]; engine adapters report the
/// remaining states through their event stream.
enum PlaybackState {
  /// Nothing is open; the initial state.
  idle,

  /// A source is being opened and prepared.
  loading,

  /// Playback is waiting for more data.
  buffering,

  /// Playback is advancing.
  playing,

  /// Playback is paused by the host.
  paused,

  /// The stream reached its end (FR-5).
  completed,

  /// Playback stopped with a named error (FR-15).
  error,
}
