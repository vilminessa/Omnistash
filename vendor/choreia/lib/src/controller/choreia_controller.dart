// SPDX-License-Identifier: MIT

import 'dart:async';

import '../api/errors.dart';
import '../api/events.dart';
import '../api/media_source.dart';
import '../api/media_track.dart';
import '../api/playback_state.dart';
import '../engine/playback_engine.dart';
import 'retry_policy.dart';

export 'retry_policy.dart' show RetryPolicy;

/// Explicit player controller (IF-2): one engine, one state machine, one
/// broadcast event stream.
///
/// All methods must be called from the UI isolate (NFR-6). After [dispose]
/// every method throws a [ChoreiaError] with code `disposed` and no events,
/// timers or requests remain (IF-5). Repeated [dispose] calls never throw.
///
/// The engine comes either as a ready instance ([ChoreiaController]'s
/// `engine` argument, owned by the controller until [dispose]) or as a
/// factory called for every [open] (`engineFactory`): a factory engine from a
/// previous open is disposed when the next one replaces it, so one session
/// never observes another session's native state. Without either, the
/// controller stays headless: [open] ends in a named `no_engine` refusal.
///
/// Failure contract:
/// - Programmatic misuse (`disposed`, `wrong_state`, out-of-range arguments)
///   is thrown from the returned [Future].
/// - Engine and environment failures are reported only through [events]
///   ([ErrorOccurred], preceded by [StateChanged] to [PlaybackState.error]);
///   the returned [Future] completes normally.
/// - Retryable failures first produce [Reconnecting] events and re-open the
///   source from the last position (FR-4); the error becomes terminal after
///   [RetryPolicy.maxAttempts] reconnects or when the server asks to wait
///   longer than [RetryPolicy.maxRetryAfter].
final class ChoreiaController {
  /// Creates a controller over [engine] or [engineFactory] and starts
  /// listening to engine events.
  ///
  /// Pass at most one of [engine] and [engineFactory]. [retryPolicy]
  /// configures the reconnect loop; the default retries five times with
  /// exponential backoff.
  ChoreiaController({
    PlaybackEngine? engine,
    PlaybackEngine Function()? engineFactory,
    RetryPolicy? retryPolicy,
  }) : assert(
         engine == null || engineFactory == null,
         'pass either engine or engineFactory, not both',
       ),
       _hostEngine = engine,
       _engineFactory = engineFactory,
       _retryPolicy = retryPolicy ?? RetryPolicy() {
    if (engine != null) {
      _engine = engine;
      _listen(engine, _generation);
    }
  }

  /// Lowest accepted playback rate (FR-7).
  static const double minRate = 0.25;

  /// Highest accepted playback rate (FR-7).
  static const double maxRate = 4.0;

  /// Transitions an engine is allowed to drive.
  ///
  /// `idle` and `loading` are owned by the controller: [open] enters them,
  /// engines only report playback progress. `completed` and `error` are
  /// terminal until the host calls [open] again (retry, FR-17); the same
  /// table guards both engine state events and [ErrorOccurred] emission.
  static const Map<PlaybackState, Set<PlaybackState>> _engineTransitions =
      <PlaybackState, Set<PlaybackState>>{
        PlaybackState.loading: <PlaybackState>{
          PlaybackState.buffering,
          PlaybackState.completed,
          PlaybackState.error,
        },
        PlaybackState.buffering: <PlaybackState>{
          PlaybackState.playing,
          PlaybackState.paused,
          PlaybackState.completed,
          PlaybackState.error,
        },
        PlaybackState.playing: <PlaybackState>{
          PlaybackState.buffering,
          PlaybackState.paused,
          PlaybackState.completed,
          PlaybackState.error,
        },
        PlaybackState.paused: <PlaybackState>{
          PlaybackState.buffering,
          PlaybackState.playing,
          PlaybackState.completed,
          PlaybackState.error,
        },
      };

  /// Engine supplied by the host; reused for every open and disposed once.
  final PlaybackEngine? _hostEngine;

  /// Factory for per-open engines; `null` keeps the controller headless.
  final PlaybackEngine Function()? _engineFactory;

  /// Reconnect/backoff policy (FR-4).
  final RetryPolicy _retryPolicy;

  final StreamController<ChoreiaEvent> _events =
      StreamController<ChoreiaEvent>.broadcast();

  PlaybackEngine? _engine;
  StreamSubscription<EngineEvent>? _engineEvents;
  Timer? _retryTimer;

  /// 1-based reconnect attempt within the current open generation; reset by
  /// a `playing` engine state, which proves the session is healthy again.
  int _retryAttempt = 0;

  MediaSource? _source;
  PlaybackState _state = PlaybackState.idle;
  Duration _position = Duration.zero;
  Duration _duration = Duration.zero;
  Duration _buffered = Duration.zero;
  double _volume = 1.0;
  double _rate = 1.0;
  List<MediaTrack> _tracks = const <MediaTrack>[];
  int _seq = 0;
  int _generation = 0;
  bool _disposed = false;
  Future<void>? _disposeFuture;

  /// Broadcast event stream; late listeners miss earlier events.
  Stream<ChoreiaEvent> get events => _events.stream;

  /// Current playback state (FR-14).
  PlaybackState get state => _state;

  /// Last reported position.
  Duration get position => _position;

  /// Last known duration.
  Duration get duration => _duration;

  /// Last known buffered-ahead position.
  Duration get buffered => _buffered;

  /// Current output volume, `0.0..1.0`.
  double get volume => _volume;

  /// Current playback rate, `0.25..4.0`.
  double get rate => _rate;

  /// Last reported tracks; unmodifiable.
  List<MediaTrack> get tracks => _tracks;

  /// The source passed to the last successful [open], if any.
  ///
  /// A source refused by validation never replaces the previous one.
  MediaSource? get source => _source;

  /// Whether [dispose] has been called.
  bool get isDisposed => _disposed;

  /// Opens [source], replacing whatever was open before.
  ///
  /// Emits [StateChanged] to [PlaybackState.loading] immediately, then to
  /// [PlaybackState.buffering] once the engine accepted the source. A refused
  /// source ends in [PlaybackState.error] with [ErrorOccurred] instead of
  /// throwing (FR-14, FR-15). Calling [open] while in [PlaybackState.error] is
  /// the retry path (FR-17); [open] is the only way out of the terminal
  /// states [PlaybackState.error] and [PlaybackState.completed].
  ///
  /// A retryable engine failure does not end the session: a [Reconnecting]
  /// event is emitted, the source is re-opened from the last position after
  /// the backoff delay and the state stays [PlaybackState.loading] until the
  /// retries succeed or exhaust (FR-4). This future completes after the first
  /// attempt has resolved, not after the whole reconnect chain.
  Future<void> open(MediaSource source) async {
    _throwIfDisposed();
    _cancelPendingRetry();
    _retryAttempt = 0;
    final int generation = ++_generation;
    _enterState(PlaybackState.loading);

    try {
      source.validate();
    } on ChoreiaError catch (error) {
      _fail(error, generation: generation);
      return;
    }

    if (!await _attachEngine(generation)) {
      return;
    }
    if (_disposed || generation != _generation) {
      return;
    }

    _source = source;
    _position = source.startPosition;
    _duration = Duration.zero;
    _buffered = Duration.zero;
    _tracks = const <MediaTrack>[];

    if (_engine == null) {
      _fail(_noEngineError(), generation: generation);
      return;
    }

    if (!await _runEngine(
      (PlaybackEngine engine) => engine.open(source),
      generation: generation,
      reconnect: true,
    )) {
      return;
    }
    if (_disposed || generation != _generation) {
      return;
    }
    if (_state == PlaybackState.loading) {
      _enterState(PlaybackState.buffering);
    }

    await _applyPreferences(generation);
  }

  /// Starts or resumes playback.
  Future<void> play() {
    return _command('play', (PlaybackEngine engine) => engine.play());
  }

  /// Pauses playback.
  Future<void> pause() {
    return _command('pause', (PlaybackEngine engine) => engine.pause());
  }

  /// Seeks to [position].
  ///
  /// While a reconnect is pending the target is recorded and applied by the
  /// upcoming re-open instead of hitting a dead engine.
  Future<void> seek(Duration position) async {
    _throwIfDisposed();
    if (position < Duration.zero) {
      throw ChoreiaError(
        kind: ChoreiaErrorKind.unsupported,
        code: 'invalid_position',
        message: 'seek: position must not be negative',
      );
    }
    if (_retryTimer != null) {
      _position = position;
      return;
    }
    await _command('seek', (PlaybackEngine engine) => engine.seek(position));
    if (_disposed) {
      return;
    }
    _position = position;
  }

  /// Sets output volume in `[0, 1]`; applied to the session when open.
  Future<void> setVolume(double volume) async {
    _throwIfDisposed();
    if (!volume.isFinite || volume < 0.0 || volume > 1.0) {
      throw ChoreiaError(
        kind: ChoreiaErrorKind.unsupported,
        code: 'invalid_volume',
        message: 'volume: expected a value between 0.0 and 1.0',
      );
    }
    _volume = volume;
    if (_hasSession) {
      await _runEngine((PlaybackEngine engine) => engine.setVolume(volume));
    }
  }

  /// Sets playback rate in `[0.25, 4.0]`; applied to the session when open.
  Future<void> setRate(double rate) async {
    _throwIfDisposed();
    if (!rate.isFinite || rate < minRate || rate > maxRate) {
      throw ChoreiaError(
        kind: ChoreiaErrorKind.unsupported,
        code: 'invalid_rate',
        message: 'rate: expected a value between $minRate and $maxRate',
      );
    }
    _rate = rate;
    if (_hasSession) {
      await _runEngine((PlaybackEngine engine) => engine.setRate(rate));
    }
  }

  /// Selects [track] among the tracks reported by the engine.
  Future<void> selectTrack(MediaTrack track) {
    return _command(
      'selectTrack',
      (PlaybackEngine engine) => engine.selectTrack(track),
    );
  }

  /// Releases the engine and closes [events] (IF-5).
  ///
  /// Idempotent: repeated calls return the same future and never throw.
  Future<void> dispose() => _disposeFuture ??= _dispose();

  Future<void> _dispose() async {
    _disposed = true;
    _generation++;
    _cancelPendingRetry();
    // Отмена подписки broadcast НЕ ожидается: её future завершается в
    // root-зоне и паркуется в fake async flutter_test (тот же приём, что
    // в _detachEngineEvents) - await здесь вечно не пускал engine.dispose.
    final StreamSubscription<EngineEvent>? subscription = _engineEvents;
    _engineEvents = null;
    unawaited(subscription?.cancel());
    final PlaybackEngine? engine = _engine;
    _engine = null;
    if (engine != null) {
      try {
        await engine.dispose();
      } catch (_) {
        // IF-5: dispose never fails; engine teardown errors are suppressed.
      }
    }
    await _events.close();
  }

  /// Runs a host command that requires an active session.
  ///
  /// Misuse is thrown ([ChoreiaError] `disposed`/`wrong_state`); engine
  /// failures go through [_runEngine] and never escape.
  Future<void> _command(
    String name,
    Future<void> Function(PlaybackEngine engine) action,
  ) async {
    _throwIfDisposed();
    _requireActiveSession(name);
    await _runEngine(action);
  }

  /// Runs [action] against the current engine.
  ///
  /// Engine failures never escape: they are reported through [_fail], or
  /// through [_handleFailure] (which may schedule a reconnect) when
  /// [reconnect] is set. Returns whether the action succeeded.
  Future<bool> _runEngine(
    Future<void> Function(PlaybackEngine engine) action, {
    int? generation,
    bool reconnect = false,
  }) async {
    if (_disposed) {
      return false;
    }
    if (generation != null && generation != _generation) {
      return false;
    }
    final PlaybackEngine? engine = _engine;
    if (engine == null) {
      _fail(_noEngineError(), generation: generation);
      return false;
    }
    try {
      await action(engine);
      return true;
    } on ChoreiaError catch (error) {
      _reportFailure(error, generation: generation, reconnect: reconnect);
      return false;
    } catch (_) {
      _reportFailure(
        ChoreiaError(kind: ChoreiaErrorKind.internal, code: 'engine'),
        generation: generation,
        reconnect: reconnect,
      );
      return false;
    }
  }

  /// Routes a failure to the retry loop or to the terminal error path.
  void _reportFailure(
    ChoreiaError error, {
    int? generation,
    required bool reconnect,
  }) {
    if (reconnect) {
      _handleFailure(error, generation: generation);
    } else {
      _fail(error, generation: generation);
    }
  }

  /// Applies the volume and rate chosen before the session existed.
  Future<void> _applyPreferences(int generation) async {
    await _runEngine((PlaybackEngine engine) async {
      if (_volume != 1.0) {
        await engine.setVolume(_volume);
      }
      if (_rate != 1.0) {
        await engine.setRate(_rate);
      }
    }, generation: generation);
  }

  // ---------------------------------------------------------------------------
  // Engine attachment
  // ---------------------------------------------------------------------------

  /// Prepares the engine for the new open [generation].
  ///
  /// A factory engine from the previous generation is detached and disposed;
  /// whatever engine remains is rebound to [generation], so events queued for
  /// the previous session can no longer change the new one (stale-event
  /// protection). Returns whether the open may continue.
  Future<bool> _attachEngine(int generation) async {
    if (_hostEngine == null && _engine != null) {
      final PlaybackEngine previous = _engine!;
      _engine = null;
      try {
        _detachEngineEvents();
        await previous.dispose();
      } catch (_) {
        // Teardown failures are suppressed; the generation guard already
        // keeps the replaced engine's events out of the new session.
      }
      if (_disposed || generation != _generation) {
        return false;
      }
    }

    PlaybackEngine? engine = _engine;
    if (engine == null) {
      final PlaybackEngine Function()? factory = _engineFactory;
      if (factory == null) {
        return true;
      }
      try {
        engine = factory();
      } catch (_) {
        _fail(
          ChoreiaError(kind: ChoreiaErrorKind.internal, code: 'engine'),
          generation: generation,
        );
        return false;
      }
      _engine = engine;
    }

    _detachEngineEvents();
    if (_disposed || generation != _generation) {
      return false;
    }
    _listen(engine, generation);
    return true;
  }

  /// Stops listening to the current engine's events.
  ///
  /// The cancel future is deliberately not awaited: the listener callbacks are
  /// generation-guarded, so a late event cannot mutate the new session, while
  /// awaiting the broadcast-cancel future can park forever under
  /// `flutter_test`'s fake async zone (it completes in the root zone).
  void _detachEngineEvents() {
    final StreamSubscription<EngineEvent>? subscription = _engineEvents;
    _engineEvents = null;
    unawaited(subscription?.cancel());
  }

  /// Listens to [engine]'s events on behalf of [generation].
  ///
  /// The generation is captured in the callbacks: an event delivered after a
  /// newer [open] started is dropped instead of mutating the new session.
  void _listen(PlaybackEngine engine, int generation) {
    _engineEvents = engine.events.listen(
      (EngineEvent event) => _onEngineEvent(event, generation),
      onError: (Object error, StackTrace stackTrace) {
        _handleFailure(
          ChoreiaError(kind: ChoreiaErrorKind.internal, code: 'engine'),
          generation: generation,
        );
      },
      onDone: () {
        if (_disposed ||
            generation != _generation ||
            !identical(_engine, engine)) {
          return;
        }
        _handleFailure(
          ChoreiaError(
            kind: ChoreiaErrorKind.internal,
            code: 'engine_closed',
            message: 'the playback engine stopped reporting',
          ),
          generation: generation,
        );
      },
    );
  }

  // ---------------------------------------------------------------------------
  // Engine events
  // ---------------------------------------------------------------------------

  void _onEngineEvent(EngineEvent event, int generation) {
    if (_disposed || generation != _generation) {
      return;
    }
    switch (event) {
      case EngineStateChanged(state: final PlaybackState state):
        if (state == PlaybackState.playing) {
          // Playback is healthy again: the next failure starts a fresh
          // reconnect budget, and a pending reconnect is no longer needed.
          _retryAttempt = 0;
          _cancelPendingRetry();
        }
        _applyEngineState(state);
      case EnginePositionChanged(position: final Duration position):
        _position = position;
        _emit((int seq) => PositionChanged(seq, position));
      case EngineDurationChanged(duration: final Duration duration):
        _duration = duration;
        _emit((int seq) => DurationChanged(seq, duration));
      case EngineBufferedChanged(buffered: final Duration buffered):
        _buffered = buffered;
        _emit((int seq) => BufferedChanged(seq, buffered));
      case EngineTracksChanged(tracks: final List<MediaTrack> tracks):
        _tracks = List<MediaTrack>.unmodifiable(tracks);
        _emit((int seq) => TracksChanged(seq, _tracks));
      case EngineTrackSelected(track: final MediaTrack track):
        _selectTrackLocally(track);
        _emit((int seq) => TrackSelected(seq, track.copyWith(selected: true)));
      case EngineError(error: final ChoreiaError error):
        _handleFailure(error, generation: generation);
    }
  }

  /// Applies an engine-reported state through the transition table.
  ///
  /// Uses the same guarded path as [_fail]: illegal transitions are dropped
  /// without an event.
  void _applyEngineState(PlaybackState next) {
    // The controller owns idle/loading; engines only report playback.
    if (next == PlaybackState.idle || next == PlaybackState.loading) {
      return;
    }
    _tryTransition(next);
  }

  // ---------------------------------------------------------------------------
  // Failures and reconnects
  // ---------------------------------------------------------------------------

  /// Handles an engine failure: reconnects while it is worth it, then fails.
  ///
  /// A retryable failure with an open source starts the backoff loop (FR-4);
  /// everything else becomes the terminal [PlaybackState.error] (FR-15).
  void _handleFailure(ChoreiaError error, {int? generation}) {
    if (_disposed) {
      return;
    }
    if (generation != null && generation != _generation) {
      return;
    }
    if (!_canFail) {
      return;
    }
    final ChoreiaError safe = _redactSecrets(error);
    if (_isTransient(safe) && _source != null) {
      if (_state == PlaybackState.playing) {
        _tryTransition(PlaybackState.buffering);
      }
      _scheduleRetry(safe);
      return;
    }
    _fail(safe);
  }

  /// Whether [error] describes a brief interruption worth reconnecting.
  ///
  /// Only the transient categories retry: a retryable flag on a `notFound`,
  /// `forbidden` or `unsupported` error is a hint for the host's retry button
  /// (FR-17), not a reason to hammer a dead address (FR-4).
  static bool _isTransient(ChoreiaError error) {
    if (!error.retryable) {
      return false;
    }
    return switch (error.kind) {
      ChoreiaErrorKind.network ||
      ChoreiaErrorKind.corrupt ||
      ChoreiaErrorKind.internal => true,
      ChoreiaErrorKind.notFound ||
      ChoreiaErrorKind.forbidden ||
      ChoreiaErrorKind.unsupported => false,
    };
  }

  /// Schedules the next reconnect attempt after a backoff delay.
  ///
  /// Emits [Reconnecting] before waiting. When the attempt budget is spent or
  /// the server asked to wait longer than [RetryPolicy.maxRetryAfter], the
  /// error becomes terminal instead.
  void _scheduleRetry(ChoreiaError error) {
    if (_retryTimer != null) {
      // A reconnect is already planned; a duplicate failure adds nothing.
      return;
    }
    final int attempt = _retryAttempt + 1;
    final Duration? delay = _retryPolicy.delayFor(
      attempt,
      retryAfter: RetryPolicy.retryAfterOf(error),
    );
    if (attempt > _retryPolicy.maxAttempts || delay == null) {
      _retryAttempt = 0;
      _fail(error);
      return;
    }
    _retryAttempt = attempt;
    _emit((int seq) => Reconnecting(seq, attempt: attempt, delay: delay));
    _retryTimer = Timer(delay, () {
      _retryTimer = null;
      unawaited(_retryOpen());
    });
  }

  /// Re-opens the source from the last position after a backoff.
  ///
  /// A failure re-enters [_handleFailure], which either schedules the next
  /// attempt or makes the error terminal.
  Future<void> _retryOpen() async {
    if (_disposed ||
        _state == PlaybackState.error ||
        _state == PlaybackState.completed) {
      return;
    }
    final int generation = _generation;
    final MediaSource? source = _source;
    if (_engine == null || source == null) {
      return;
    }

    _enterState(PlaybackState.loading);
    final Duration resume = _position;
    final bool reopened = await _runEngine(
      (PlaybackEngine engine) => engine.open(
        source.copyWith(startPosition: resume),
      ),
      generation: generation,
      reconnect: true,
    );
    if (_disposed || generation != _generation || !reopened) {
      return;
    }
    if (_state == PlaybackState.loading) {
      _enterState(PlaybackState.buffering);
    }
    await _applyPreferences(generation);
  }

  void _cancelPendingRetry() {
    _retryTimer?.cancel();
    _retryTimer = null;
  }

  /// Reports [error] and enters [PlaybackState.error] as one atomic step.
  ///
  /// [ErrorOccurred] is emitted only together with the transition to
  /// [PlaybackState.error]. When the transition is not allowed (state
  /// [PlaybackState.idle], [PlaybackState.completed] or already
  /// [PlaybackState.error]) the error is dropped: terminal states stay
  /// terminal until the host calls [open] again.
  void _fail(ChoreiaError error, {int? generation}) {
    if (_disposed) {
      return;
    }
    if (generation != null && generation != _generation) {
      return;
    }
    final ChoreiaError safe = _redactSecrets(error);
    if (!_tryTransition(PlaybackState.error)) {
      return;
    }
    _emit((int seq) => ErrorOccurred(seq, safe));
  }

  /// Whether an engine error may move the current state to
  /// [PlaybackState.error].
  bool get _canFail {
    final Set<PlaybackState>? allowed = _engineTransitions[_state];
    return allowed != null && allowed.contains(PlaybackState.error);
  }

  /// Applies [next] through the engine transition table.
  ///
  /// Returns whether the state changed.
  bool _tryTransition(PlaybackState next) {
    if (_disposed || next == _state) {
      return false;
    }
    final Set<PlaybackState>? allowed = _engineTransitions[_state];
    if (allowed == null || !allowed.contains(next)) {
      return false;
    }
    _enterState(next);
    return true;
  }

  /// Emits [next] unconditionally (except after dispose).
  ///
  /// Used by [open], which may restart from any state, and by
  /// [_tryTransition] after it checked the table. Entering a terminal state
  /// cancels a pending reconnect.
  void _enterState(PlaybackState next) {
    if (_disposed || next == _state) {
      return;
    }
    if (next == PlaybackState.error || next == PlaybackState.completed) {
      _cancelPendingRetry();
    }
    final PlaybackState previous = _state;
    _state = next;
    _emit((int seq) => StateChanged(seq, state: next, previous: previous));
    if (next == PlaybackState.completed) {
      _emit((int seq) => Completed(seq));
    }
  }

  // ---------------------------------------------------------------------------
  // Helpers
  // ---------------------------------------------------------------------------

  static ChoreiaError _noEngineError() {
    return ChoreiaError(
      kind: ChoreiaErrorKind.internal,
      code: 'no_engine',
      message: 'no playback engine is configured',
    );
  }

  /// Removes the pin and every header value of [source] from the message
  /// (SEC-3): engine and server text may quote credentials.
  ChoreiaError _redactSecrets(ChoreiaError error) {
    final MediaSource? source = _source;
    if (source == null) {
      return error;
    }
    final List<String> secrets = <String>[];
    final String? pin = source.certSha256;
    if (pin != null && pin.isNotEmpty) {
      secrets.add(pin);
    }
    for (final String value in source.headers.values) {
      if (value.isNotEmpty) {
        secrets.add(value);
      }
    }
    if (secrets.isEmpty) {
      return error;
    }
    return error.redact(secrets);
  }

  void _selectTrackLocally(MediaTrack selected) {
    _tracks = List<MediaTrack>.unmodifiable(<MediaTrack>[
      for (final MediaTrack track in _tracks)
        if (track.kind == selected.kind)
          track.copyWith(selected: track.id == selected.id)
        else
          track,
    ]);
  }

  void _emit(ChoreiaEvent Function(int seq) build) {
    if (_disposed) {
      return;
    }
    _events.add(build(_seq++));
  }

  bool get _hasSession {
    return _state == PlaybackState.loading ||
        _state == PlaybackState.buffering ||
        _state == PlaybackState.playing ||
        _state == PlaybackState.paused;
  }

  void _requireActiveSession(String method) {
    if (!_hasSession) {
      throw ChoreiaError(
        kind: ChoreiaErrorKind.internal,
        code: 'wrong_state',
        message: '$method: no active session in state ${_state.name}',
      );
    }
  }

  void _throwIfDisposed() {
    if (_disposed) {
      throw ChoreiaError.disposed();
    }
  }
}
