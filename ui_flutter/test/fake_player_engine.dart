/// Подмена движка Choreia для widget-тестов: пишет вызовы и открытые
/// источники, умеет отдавать события и названный отказ.
///
/// Нативная часть (libmpv, method channel) в `flutter test` не поднимается,
/// поэтому экран плеера проверяется этой подменой - честно, как в тестах
/// самого Choreia (`test/unit/controller/fake_playback_engine.dart`).
library;

import 'dart:async';

import 'package:choreia/choreia.dart';

/// Движок без нативной части: тот же интерфейс [PlaybackEngine].
class FakePlaybackEngine implements PlaybackEngine {
  final StreamController<EngineEvent> _events =
      StreamController<EngineEvent>.broadcast();

  /// Имена вызовов в порядке вызовов (`open`, `play`, `dispose`, ...).
  final List<String> calls = <String>[];

  /// Источники, переданные в [open], по порядку.
  final List<MediaSource> opened = <MediaSource>[];

  /// Позиции, переданные в [seek].
  final List<Duration> seeks = <Duration>[];

  /// Сколько раз закрыт: двойное закрытие контроллера видно числом.
  int disposeCalls = 0;

  /// Отказ, который бросает [open] (названный движком или исключением).
  Object? openError;

  /// Закрывать ли поток событий при [dispose] (ломающий движок - false).
  bool closeEventsOnDispose = true;

  @override
  Stream<EngineEvent> get events => _events.stream;

  @override
  Future<void> open(MediaSource source) async {
    calls.add('open');
    opened.add(source);
    final Object? error = openError;
    if (error != null) throw error;
  }

  @override
  Future<void> play() async => calls.add('play');

  @override
  Future<void> pause() async => calls.add('pause');

  @override
  Future<void> seek(Duration position) async {
    calls.add('seek');
    seeks.add(position);
  }

  @override
  Future<void> setVolume(double volume) async => calls.add('setVolume');

  @override
  Future<void> setRate(double rate) async => calls.add('setRate');

  @override
  Future<void> selectTrack(MediaTrack track) async => calls.add('selectTrack');

  @override
  Future<void> dispose() async {
    calls.add('dispose');
    disposeCalls += 1;
    if (closeEventsOnDispose) {
      await _events.close();
    }
  }

  /// Отдаёт событие слушателям (позиция, отказ, смена состояния).
  void emit(EngineEvent event) {
    if (!_events.isClosed) _events.add(event);
  }
}
