// SPDX-License-Identifier: MIT

import 'dart:async';

import 'package:flutter/services.dart';

import '../api/errors.dart';
import '../api/media_source.dart';
import '../api/media_track.dart';
import '../api/playback_state.dart';
import '../net/media_gateway.dart';
import 'gateway_errors.dart';
import 'playback_engine.dart';

/// Minimal libmpv-backed [PlaybackEngine] used by the mpv render spike.
///
/// The native side (Windows plugin) owns the mpv instance and the Flutter
/// external texture; this class forwards host commands over the `choreia`
/// method channel and turns observed mpv properties into [EngineEvent]s.
///
/// Network access goes through the loopback [GatewaySession] (IF-6): mpv is
/// given the mirrored loopback URL of the source plus the per-session token
/// header, never the host's original URL, so pinning, the origin allowlist and
/// the header policy stay in one place (SEC-1..SEC-5).
class MpvEngine implements PlaybackEngine {
  MpvEngine();

  /// The channel served by the native plugin.
  ///
  /// One engine per process: the native plugin owns a single mpv instance, so
  /// per-player channel names are not needed yet (IF-1 tracks this).
  final MethodChannel _channel = const MethodChannel('choreia');

  final StreamController<EngineEvent> _events =
      StreamController<EngineEvent>.broadcast();
  bool _disposed = false;

  /// Identifier of the Flutter external texture, set by [create].
  int? _textureId;

  /// Loopback gateway serving the opened [MediaSource], or `null`.
  ///
  /// mpv opens [GatewaySession.entryUri] and presents
  /// [GatewaySession.token] in the [GatewaySession.tokenHeaderName] header on
  /// every request; the gateway is disposed after the engine that reads it.
  GatewaySession? _gateway;
  StreamSubscription<ChoreiaError>? _gatewayErrors;

  /// Whether mpv reported `file-loaded` for the most recent [open].
  ///
  /// An `end-file` of a replaced file can arrive after a new [open] already
  /// started another gateway, so only a file that actually loaded may release
  /// its session; a replaced gateway is disposed by [open] itself.
  bool _fileLoaded = false;

  /// Last `hwdec-current` value reported by mpv ('' when none).
  String hwdecCurrent = '';

  /// Polls native properties while the WM_APP event push is not delivered.
  ///
  /// The native event thread posts events to the plugin message window; if a
  /// future environment cannot deliver them, set [_usePolling] to keep
  /// position/duration flowing.
  static const bool _usePolling = false;
  Timer? _pollTimer;
  bool _polling = false;
  Duration _lastPosition = Duration.zero;
  Duration _lastDuration = Duration.zero;

  /// Last known playback position: from mpv events, polls and seeks.
  Duration _position = Duration.zero;

  /// Last known media duration reported by mpv.
  Duration _duration = Duration.zero;

  /// Last known paused state; `true` until mpv reports playback.
  bool _paused = true;

  /// Last track list reported by mpv (FR-9).
  List<MediaTrack> _tracks = const <MediaTrack>[];

  /// Basename of the last opened source, shown in the OS media session.
  String _title = '';

  /// Monotonic clock for the [smtcUpdate] position throttle.
  final Stopwatch _smtcClock = Stopwatch()..start();

  /// When the last [smtcUpdate] was pushed, measured on [_smtcClock].
  Duration? _lastSmtcSentAt;

  /// Minimum interval between position-driven [smtcUpdate] pushes.
  ///
  /// mpv reports the position many times per second; the OS media session
  /// only needs about one refresh per second.
  static const Duration _smtcPositionInterval = Duration(seconds: 1);

  /// Whether the native mpv instance is created and the texture registered.
  bool get isCreated => _textureId != null;

  /// Flutter texture id of the video output, or `null` before [create].
  int? get textureId => _textureId;

  @override
  Stream<EngineEvent> get events => _events.stream;

  /// Creates the native mpv instance and registers the video texture.
  ///
  /// Returns the Flutter texture id, or `null` when the plugin is unavailable
  /// or libmpv could not be initialized.
  Future<int?> create() async {
    if (_disposed) {
      throw ChoreiaError.disposed();
    }
    _channel.setMethodCallHandler(_handleNativeCall);
    final int? textureId = await _channel.invokeMethod<int>('createMpvTexture');
    _textureId = textureId;
    // Push delivery through the plugin message window is verified; polling
    // stays only as a switchable fallback.
    if (textureId != null && _usePolling) {
      _pollTimer = Timer.periodic(
        const Duration(milliseconds: 250),
        (_) => _pollStats(),
      );
    }
    return textureId;
  }

  /// A media file passed on the native command line, if any.
  ///
  /// The Windows runner forwards its first file argument so a double-clicked
  /// file starts playing; platforms without the plugin (or launches without
  /// an argument) answer `null`.
  Future<String?> initialMediaPath() async {
    if (_disposed) {
      return null;
    }
    try {
      final String? path = await _channel.invokeMethod<String>(
        'initialMediaPath',
      );
      return path == null || path.isEmpty ? null : path;
    } on MissingPluginException {
      // No native side: nothing was passed on the command line.
      return null;
    }
  }

  @override
  Future<void> open(MediaSource source) async {
    if (_disposed) {
      throw ChoreiaError.disposed();
    }
    // One active session per engine: the previous gateway (if any) is
    // released before the next source replaces it.
    await _closeGateway();
    // The gateway validates the scheme policy, the pin format and the header
    // allowlist of [source] (IF-3, SEC-1, SEC-2); its refusal propagates as a
    // named [ChoreiaError].
    final GatewaySession gateway = await GatewaySession.start(source);
    if (_disposed) {
      await gateway.dispose();
      throw ChoreiaError.disposed();
    }
    _gateway = gateway;
    _gatewayErrors = gateway.errors.listen(_handleGatewayError);
    _fileLoaded = false;
    // Media-session metadata of the source being opened (SMTC on Windows).
    _title = _basename(source.url);
    _position = source.startPosition;
    _duration = Duration.zero;
    try {
      await _channel.invokeMethod<bool>('mpvOpen', <String, Object?>{
        // The engine never sees the host's URL: only the mirrored loopback
        // entry and the session token (IF-6, SEC-3).
        'path': gateway.entryUri.toString(),
        'start': source.startPosition.inMicroseconds / 1000000.0,
        'headers': <String, String>{
          gateway.tokenHeaderName: gateway.token,
        },
      });
      await _channel.invokeMethod<bool>('mpvPlay');
      _paused = false;
    } catch (_) {
      // The native engine never accepted the source: do not keep the gateway.
      await _closeGateway();
      rethrow;
    }
  }

  @override
  Future<void> play() => _invokeBool('mpvPlay');

  @override
  Future<void> pause() => _invokeBool('mpvPause');

  @override
  Future<void> seek(Duration position) async {
    await _channel.invokeMethod<bool>('mpvSeek', <String, Object?>{
      'position': position.inMicroseconds / 1000000.0,
    });
  }

  @override
  Future<void> setVolume(double volume) async {
    await _channel.invokeMethod<bool>('mpvSetVolume', <String, Object?>{
      'volume': volume.clamp(0.0, 1.0),
    });
  }

  @override
  Future<void> setRate(double rate) async {
    await _channel.invokeMethod<bool>('mpvSetRate', <String, Object?>{
      'rate': rate,
    });
  }

  /// Sets an arbitrary mpv property by name.
  ///
  /// Used by the measurement harness (`untimed`, `loop-file`); the player
  /// itself only uses the typed methods.
  Future<bool> setProperty(String name, String value) async {
    final bool? applied = await _channel.invokeMethod<bool>(
      'mpvSetProperty',
      <String, Object?>{'name': name, 'value': value},
    );
    return applied ?? false;
  }

  @override
  Future<void> selectTrack(MediaTrack track) async {
    if (_disposed) {
      throw ChoreiaError.disposed();
    }
    final String property = switch (track.kind) {
      MediaTrackKind.video => 'vid',
      MediaTrackKind.audio => 'aid',
      MediaTrackKind.subtitle => 'sid',
    };
    // mpv also accepts `no` (disable this kind) and `auto` (let mpv pick):
    // the UI's "subtitles off" entry is simply a [MediaTrack] with id `no`.
    final bool applied = await _channel.invokeMethod<bool>(
          'mpvSetProperty',
          <String, Object?>{'name': property, 'value': track.id},
        ) ??
        false;
    if (_disposed || !applied) {
      return;
    }
    _applyTrackSelection(track);
    _emit(EngineTrackSelected(track));
  }

  /// Native snapshot: render API, hwdec, duration, position and counters.
  Future<Map<String, Object?>?> stats() async {
    if (_disposed) {
      return null;
    }
    return _channel.invokeMethod<Map<Object?, Object?>>('getMpvStats').then(
          (Map<Object?, Object?>? raw) => raw?.map(
            (Object? key, Object? value) => MapEntry(key.toString(), value),
          ),
        );
  }

  /// Polls the native snapshot and emits changed position/duration values.
  ///
  /// Skips a tick while the previous one is still in flight so a slow channel
  /// cannot pile up requests.
  Future<void> _pollStats() async {
    if (_polling || _disposed) {
      return;
    }
    _polling = true;
    try {
      final Map<String, Object?>? snapshot = await stats();
      if (snapshot == null || _disposed) {
        return;
      }
      hwdecCurrent = snapshot['hwdecCurrent']?.toString() ?? '';
      final Object? rawPosition = snapshot['position'];
      if (rawPosition is num) {
        final Duration position = Duration(
          microseconds: (rawPosition.toDouble() * 1000000).round(),
        );
        if (position != _lastPosition) {
          _lastPosition = position;
          _position = position;
          _emit(EnginePositionChanged(position));
          _sendSmtcUpdate(throttle: true);
        }
      }
      final Object? rawDuration = snapshot['duration'];
      if (rawDuration is num) {
        final Duration duration = Duration(
          microseconds: (rawDuration.toDouble() * 1000000).round(),
        );
        if (duration != _lastDuration) {
          _lastDuration = duration;
          _duration = duration;
          _emit(EngineDurationChanged(duration));
          _sendSmtcUpdate();
        }
      }
    } on MissingPluginException {
      // The plugin went away with the engine; nothing to poll.
    } finally {
      _polling = false;
    }
  }

  @override
  Future<void> dispose() async {
    if (_disposed) {
      return;
    }
    _disposed = true;
    _pollTimer?.cancel();
    _pollTimer = null;
    _channel.setMethodCallHandler(null);
    try {
      await _channel.invokeMethod<void>('disposeMpvTexture');
    } catch (_) {
      // IF-5: dispose never fails, whatever state the plugin or channel is in.
    }
    _textureId = null;
    // The engine is torn down before the gateway it was reading from (IF-5).
    await _closeGateway();
    await _events.close();
  }

  /// Stops the active gateway, if any: subscription first, then the server.
  ///
  /// Idempotent; [GatewaySession.dispose] never throws. The fields are cleared
  /// before the first await, so a concurrent [open] can never close the
  /// session it just started.
  Future<void> _closeGateway() async {
    final GatewaySession? gateway = _gateway;
    final StreamSubscription<ChoreiaError>? errors = _gatewayErrors;
    _gateway = null;
    _gatewayErrors = null;
    await errors?.cancel();
    await gateway?.dispose();
  }

  /// Surfaces a gateway refusal as a named engine failure (FR-15).
  void _handleGatewayError(ChoreiaError error) {
    _emit(EngineError(mapGatewayError(error)));
  }

  Future<void> _invokeBool(String method) async {
    if (_disposed) {
      throw ChoreiaError.disposed();
    }
    await _channel.invokeMethod<bool>(method);
  }

  Future<void> _handleNativeCall(MethodCall call) async {
    if (_disposed) {
      return;
    }
    switch (call.method) {
      case 'smtcCommand':
        await _handleSmtcCommand(call.arguments);
      case 'mpvEvent':
        _handleMpvEvent(call.arguments);
    }
  }

  void _handleMpvEvent(Object? arguments) {
    if (arguments is! Map<Object?, Object?>) {
      return;
    }
    final Object? type = arguments['type'];
    switch (type) {
      case 'property':
        _handleProperty(
          arguments['name']?.toString() ?? '',
          arguments['value'],
        );
      case 'file-loaded':
        _fileLoaded = true;
        _emit(EngineStateChanged(PlaybackState.playing));
      case 'end-file':
        _handleEndFile(arguments['reason'], arguments['error']);
    }
  }

  /// Handles a media-session button pushed by the native SMTC integration.
  ///
  /// Commands are best effort: a media key must never crash the Dart side,
  /// whether the native plugin is missing or no media is open yet. Relative
  /// seeks step ten seconds and never go below zero.
  Future<void> _handleSmtcCommand(Object? arguments) async {
    final String command = arguments is Map<Object?, Object?>
        ? arguments['command']?.toString() ?? ''
        : '';
    try {
      switch (command) {
        case 'play':
          await play();
          _paused = false;
        case 'pause':
          await pause();
          _paused = true;
        case 'toggle':
          if (_paused) {
            await play();
            _paused = false;
          } else {
            await pause();
            _paused = true;
          }
        case 'stop':
          await pause();
          _paused = true;
          await _seekTo(Duration.zero);
        case 'next':
        case 'seekForward':
          await _seekTo(_position + const Duration(seconds: 10));
        case 'previous':
        case 'seekBackward':
          final Duration target = _position - const Duration(seconds: 10);
          await _seekTo(target < Duration.zero ? Duration.zero : target);
      }
    } on MissingPluginException {
      // No native plugin on this platform: media keys are a no-op.
    } on PlatformException {
      // A native refusal must not surface as an unhandled media-key error.
    } on ChoreiaError catch (error) {
      // Disposed while the command was in flight; nothing left to control.
      if (error.code != 'disposed') {
        rethrow;
      }
    }
  }

  /// Seeks and remembers the requested position as the last known one.
  Future<void> _seekTo(Duration position) async {
    await seek(position);
    _position = position;
  }

  /// Pushes the current media metadata to the native media session.
  ///
  /// The session itself is owned by the native side; this only refreshes what
  /// it displays. With [throttle] the push is skipped if the previous one is
  /// younger than [_smtcPositionInterval] - position is the high-frequency
  /// property. Duration and pause changes are pushed immediately.
  void _sendSmtcUpdate({bool throttle = false}) {
    if (_disposed) {
      return;
    }
    final Duration now = _smtcClock.elapsed;
    final Duration? last = _lastSmtcSentAt;
    if (throttle && last != null && now - last < _smtcPositionInterval) {
      return;
    }
    _lastSmtcSentAt = now;
    unawaited(_invokeSmtcUpdate());
  }

  Future<void> _invokeSmtcUpdate() async {
    try {
      await _channel.invokeMethod<bool>('smtcUpdate', <String, Object?>{
        'title': _title,
        // No artist metadata is available from the engine yet.
        'artist': '',
        'durationMs': _duration.inMilliseconds,
        'positionMs': _position.inMilliseconds,
        'playing': !_paused,
      });
    } on MissingPluginException {
      // No native media session on this platform.
    } on PlatformException {
      // The media session is a native nicety; playback never depends on it.
    }
  }

  void _handleProperty(String name, Object? value) {
    switch (name) {
      case 'playback-time':
        if (value is num) {
          final Duration position = Duration(
            microseconds: (value.toDouble() * 1000000).round(),
          );
          _position = position;
          _emit(EnginePositionChanged(position));
          _sendSmtcUpdate(throttle: true);
        }
      case 'duration':
        if (value is num) {
          final Duration duration = Duration(
            microseconds: (value.toDouble() * 1000000).round(),
          );
          _duration = duration;
          _emit(EngineDurationChanged(duration));
          _sendSmtcUpdate();
        }
      case 'paused':
        if (value is bool) {
          _paused = value;
          _emit(EngineStateChanged(
            value ? PlaybackState.paused : PlaybackState.playing,
          ));
          _sendSmtcUpdate();
        }
      case 'eof-reached':
        if (value == true) {
          _emit(EngineStateChanged(PlaybackState.completed));
        }
      case 'hwdec-current':
        hwdecCurrent = value?.toString() ?? '';
      case 'track-list':
        _handleTrackList(value);
    }
  }

  /// Maps mpv's `track-list` to [MediaTrack]s and reports changes (FR-9).
  ///
  /// mpv re-sends the whole list on every change, including selection
  /// changes, so identical lists are dropped to keep one event per change.
  void _handleTrackList(Object? value) {
    if (value is! List<Object?>) {
      return;
    }
    final List<MediaTrack> tracks = _tracksFromMpv(value);
    if (_listEquals(tracks, _tracks)) {
      return;
    }
    _tracks = tracks;
    _emit(EngineTracksChanged(tracks));
  }

  /// Maps mpv track-list entries to the public track model.
  ///
  /// The native side already reduced each entry to
  /// `{id, type, title, lang, codec, selected, external}`; [MediaTrack] keeps
  /// the id as a string, the kind from `type`, the selection state, and uses
  /// `title`, then `lang`, then a per-kind ordinal as the label.
  static List<MediaTrack> _tracksFromMpv(List<Object?> entries) {
    final List<MediaTrack> tracks = <MediaTrack>[];
    int videos = 0;
    int audios = 0;
    int subtitles = 0;
    for (final Object? entry in entries) {
      if (entry is! Map<Object?, Object?>) {
        continue;
      }
      final Object? rawId = entry['id'];
      if (rawId is! int) {
        continue;
      }
      final MediaTrackKind? kind = switch (entry['type']?.toString()) {
        'video' => MediaTrackKind.video,
        'audio' => MediaTrackKind.audio,
        'sub' => MediaTrackKind.subtitle,
        _ => null,
      };
      if (kind == null) {
        continue;
      }
      final String title = _stringField(entry, 'title');
      final String lang = _stringField(entry, 'lang');
      final String fallback = switch (kind) {
        MediaTrackKind.video => 'Video ${++videos}',
        MediaTrackKind.audio => 'Audio ${++audios}',
        MediaTrackKind.subtitle => 'Sub ${++subtitles}',
      };
      tracks.add(MediaTrack(
        id: rawId.toString(),
        kind: kind,
        label: title.isNotEmpty ? title : (lang.isNotEmpty ? lang : fallback),
        language: lang.isEmpty ? null : lang,
        selected: entry['selected'] == true,
      ));
    }
    return tracks;
  }

  static String _stringField(Map<Object?, Object?> entry, String key) {
    final Object? value = entry[key];
    return value == null ? '' : value.toString();
  }

  static bool _listEquals(List<MediaTrack> a, List<MediaTrack> b) {
    if (a.length != b.length) {
      return false;
    }
    for (int index = 0; index < a.length; index++) {
      if (a[index] != b[index]) {
        return false;
      }
    }
    return true;
  }

  /// Marks [selected] as the chosen track of its kind in the cached list.
  ///
  /// An id no track carries (`no`, `auto`) clears the selection of the kind,
  /// matching what mpv does with the property.
  void _applyTrackSelection(MediaTrack selected) {
    _tracks = <MediaTrack>[
      for (final MediaTrack track in _tracks)
        if (track.kind == selected.kind)
          track.copyWith(selected: track.id == selected.id)
        else
          track,
    ];
  }

  void _handleEndFile(Object? reason, Object? error) {
    final int reasonCode = reason is int ? reason : -1;
    final int errorCode = error is int ? error : 0;
    // mpv_end_file_reason: 0 = EOF, 2 = STOP, 3 = QUIT, 4 = ERROR.
    if (reasonCode == 0) {
      _emit(EngineStateChanged(PlaybackState.completed));
      _releaseGatewayAfterPlayback();
    } else if (reasonCode == 4 || errorCode < 0) {
      _emit(EngineError(ChoreiaError(
        kind: ChoreiaErrorKind.internal,
        code: 'mpv_error',
        message: 'mpv stopped with error $errorCode',
        retryable: true,
      )));
      _releaseGatewayAfterPlayback();
    }
  }

  /// Releases the gateway once mpv stopped reading from it.
  ///
  /// Only a file that actually loaded owns the current session: an `end-file`
  /// of the previous file may arrive after [open] replaced the gateway, and
  /// that replaced session was already disposed by [open].
  void _releaseGatewayAfterPlayback() {
    if (!_fileLoaded) {
      return;
    }
    _fileLoaded = false;
    unawaited(_closeGateway());
  }

  /// Last path segment of [uri], used as the media-session title.
  static String _basename(Uri uri) {
    for (final String segment in uri.pathSegments.reversed) {
      if (segment.isNotEmpty) {
        return segment;
      }
    }
    return uri.host.isNotEmpty ? uri.host : uri.toString();
  }

  void _emit(EngineEvent event) {
    if (!_disposed && !_events.isClosed) {
      _events.add(event);
    }
  }
}
