/// Тесты экрана встроенного плеера (Choreia): движок подменён
/// [FakePlaybackEngine], нативная часть (libmpv, method channel) в
/// `flutter test` не поднимается.
///
/// Сверяется проводка, а не «по ощущению»: какой источник открыт (адрес
/// `/media`, заголовок `Authorization`, пин, URL субтитров, стартовая
/// позиция), какие отказы названы текстом и что контроллер закрыт один раз.
library;

import 'package:choreia/choreia.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/player.dart';
import 'package:omnistash_ui/player_screen.dart';
import 'package:omnistash_ui/theme.dart';

import 'fake_facade.dart';
import 'fake_player_engine.dart';

/// Экран в тестовом окне с производной темой (Choreia читает токены хоста
/// из ThemeData, как в окне программы).
Future<void> _pumpPlayer(
  WidgetTester tester, {
  required FakeFacade facade,
  required FakePlaybackEngine engine,
  Access? access,
  UrlOpener? opener,
  PlayerEngineFactory? engineFactory,
}) async {
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(kDefaultThemeId),
    home: PlayerScreen(
      videoId: 7,
      facade: facade,
      media: facade,
      access: access ?? Access(scopes: const <String>['read', 'watch']),
      opener: opener ?? FakeOpener(),
      engineFactory:
          engineFactory ?? () async => (engine: engine, textureId: null),
    ),
  ));
  // Кадры фиксированные: у Choreia анимация буферизации, pumpAndSettle с ней
  // не завершится (тот же приём, что pumpFrames в тестах библиотеки).
  await tester.pump();
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 50));
}

/// Строка с одной целой видеодорожкой.
FakeFacade _playable({String? pin, List<Map<String, Object?>>? files}) {
  return FakeFacade(
    video: videoFixture(7,
        files: files ??
            <Map<String, Object?>>[videoFile('D:\\media\\clip.mp4', id: 5)]),
    certSha256: pin,
  );
}

void main() {
  testWidgets('первую целую дорожку и первый .vtt-субтитр открывает с ключом и пином',
      (tester) async {
    final String pin = List<String>.filled(32, 'cd').join();
    final FakeFacade facade = _playable(pin: pin, files: <Map<String, Object?>>[
      // Не видео, пропавший файл и чужой формат субтитров пропускаются:
      // берётся первая ЦЕЛАЯ видеодорожка и первый .vtt/.srt.
      videoFile('D:\\media\\cover.jpg', kind: 'thumbnail', id: 3),
      videoFile('D:\\media\\gone.mp4', id: 4, missing: true),
      videoFile('D:\\media\\clip.mp4', id: 5),
      videoFile('D:\\media\\subs.ass', kind: 'subtitle', id: 6),
      videoFile('D:\\media\\subs.vtt', kind: 'subtitle', id: 7),
    ]);
    final FakePlaybackEngine engine = FakePlaybackEngine();
    await _pumpPlayer(tester, facade: facade, engine: engine);

    expect(facade.videoRequests, <Object?>[7],
        reason: 'строка не прочитана get_video с id маршрута');
    final MediaSource source = engine.opened.single;
    expect(source.url, facade.mediaUrl(5),
        reason: 'открыт не адрес целой дорожки (/media/<file_id>)');
    expect(source.headers['Authorization'], 'Bearer ${facade.token}',
        reason: 'ключ не предъявлен заголовком Authorization');
    expect(source.certSha256, pin,
        reason: 'пин сертификата не передан источнику');
    expect(source.subtitles, isA<SubtitleUrlSource>(),
        reason: 'первый .vtt-субтитр не передан источнику');
    expect((source.subtitles! as SubtitleUrlSource).url, facade.subsUrl(7),
        reason: 'субтитры открыты не через /subs/<file_id>');
    expect(source.startPosition, Duration.zero,
        reason: 'первое открытие началось не с нуля');
  });

  testWidgets('без права read строка не читается', (tester) async {
    final FakeFacade facade = _playable();
    final FakePlaybackEngine engine = FakePlaybackEngine();
    await _pumpPlayer(tester,
        facade: facade,
        engine: engine,
        access: Access(scopes: const <String>['watch']));

    expect(facade.videoRequests, isEmpty,
        reason: 'get_video вызван без права read - сервер ответил бы 403 молча');
    expect(find.textContaining(kScopeDeniedText), findsOneWidget,
        reason: 'отказ по праву не назван текстом i18n (http.scope)');
    expect(engine.opened, isEmpty);
  });

  testWidgets('без права watch байты не открываются', (tester) async {
    final FakeFacade facade = _playable();
    final FakePlaybackEngine engine = FakePlaybackEngine();
    await _pumpPlayer(tester,
        facade: facade,
        engine: engine,
        access: Access(scopes: const <String>['read']));

    expect(facade.videoRequests, <Object?>[7],
        reason: 'строка читается под правом read');
    expect(engine.opened, isEmpty,
        reason: 'источник открыт без права watch: /media ответил бы 403');
    expect(find.textContaining(kScopeDeniedText), findsOneWidget,
        reason: 'отсутствие watch не названо до байтов');
  });

  testWidgets('нет целой видеодорожки - названный отказ', (tester) async {
    final FakeFacade facade = _playable(files: <Map<String, Object?>>[
      videoFile('D:\\media\\gone.mp4', id: 4, missing: true),
    ]);
    final FakePlaybackEngine engine = FakePlaybackEngine();
    await _pumpPlayer(tester, facade: facade, engine: engine);

    expect(engine.opened, isEmpty, reason: 'движок открыт без дорожки');
    expect(find.textContaining('целой видеодорожки нет'), findsOneWidget,
        reason: 'отсутствие дорожки не названо - экран выглядел бы пустым');
  });

  testWidgets('отказ фасада назван текстом', (tester) async {
    final FakeFacade facade = FakeFacade(videoAbsent: true);
    final FakePlaybackEngine engine = FakePlaybackEngine();
    await _pumpPlayer(tester, facade: facade, engine: engine);

    expect(find.textContaining('ответ null - данных нет'), findsOneWidget,
        reason: 'ApiFailure get_video не назван причиной');
    expect(engine.opened, isEmpty);
  });

  testWidgets('create() вернул null - честный отказ без движка', (tester) async {
    final FakeFacade facade = _playable();
    final FakePlaybackEngine engine = FakePlaybackEngine();
    await _pumpPlayer(tester,
        facade: facade,
        engine: engine,
        engineFactory: () async => null);

    expect(find.text(kNoEngineText), findsOneWidget,
        reason: 'null движка не назван - экран молчал бы');
    expect(engine.calls, isEmpty);
  });

  testWidgets('MissingPluginException - честный отказ нативной части',
      (tester) async {
    final FakeFacade facade = _playable();
    final FakePlaybackEngine engine = FakePlaybackEngine();
    await _pumpPlayer(tester,
        facade: facade,
        engine: engine,
        engineFactory: () async => throw MissingPluginException('нет плагина'));

    expect(find.text(kNoPluginText), findsOneWidget,
        reason: 'отсутствие нативной части не названо');
  });

  testWidgets('отказ движка назван, «Повторить» - с последней позиции',
      (tester) async {
    final FakeFacade facade = _playable();
    final FakePlaybackEngine engine = FakePlaybackEngine();
    await _pumpPlayer(tester, facade: facade, engine: engine);
    expect(engine.opened, hasLength(1));

    engine.emit(const EnginePositionChanged(Duration(seconds: 42)));
    await tester.pump();
    engine.emit(EngineError(ChoreiaError(
        kind: ChoreiaErrorKind.notFound, code: 'gone',
        message: 'файл не найден на сервере')));
    await tester.pump();
    await tester.pump();

    expect(find.text('Повторить'), findsOneWidget,
        reason: 'отказ движка не назван панелью Choreia (ErrorView)');
    await tester.tap(find.text('Повторить'));
    await tester.pump();
    await tester.pump();

    expect(engine.opened, hasLength(2),
        reason: '«Повторить» не переоткрыл источник');
    expect(engine.opened.last.startPosition, const Duration(seconds: 42),
        reason: 'повтор начал с нуля, а не с последней позиции');
  });

  testWidgets('новое событие Choreia игнорируется и не сбрасывает позицию',
      (tester) async {
    final FakeFacade facade = _playable();
    final FakePlaybackEngine engine = FakePlaybackEngine();
    await _pumpPlayer(tester, facade: facade, engine: engine);

    engine.emit(const EnginePositionChanged(Duration(seconds: 42)));
    await tester.pump();
    // SubtitleTextChanged - новое событие WIP Choreia: экран не должен
    // падать на нём и терять последнюю позицию для повтора.
    engine.emit(const EngineSubtitleTextChanged('Привет'));
    await tester.pump();
    engine.emit(EngineError(ChoreiaError(
        kind: ChoreiaErrorKind.notFound, code: 'gone',
        message: 'файл не найден на сервере')));
    await tester.pump();
    await tester.pump();

    await tester.tap(find.text('Повторить'));
    await tester.pump();
    await tester.pump();

    expect(engine.opened, hasLength(2),
        reason: 'после нового события «Повторить» не переоткрыл источник');
    expect(engine.opened.last.startPosition, const Duration(seconds: 42),
        reason: 'неизвестное событие сбросило последнюю позицию');
  });

  testWidgets('контроллер закрывается ровно один раз', (tester) async {
    final FakeFacade facade = _playable();
    final FakePlaybackEngine engine = FakePlaybackEngine();
    await _pumpPlayer(tester, facade: facade, engine: engine);
    expect(engine.disposeCalls, 0);

    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump();
    await tester.pump();
    expect(engine.disposeCalls, 1,
        reason: 'движок не закрыт или закрыт дважды при снятии маршрута');
  });

  testWidgets('«Открыть в браузере» ведёт watchUrl и называет отказ',
      (tester) async {
    final FakeFacade facade = _playable();
    final FakePlaybackEngine engine = FakePlaybackEngine();
    final FakeOpener opener =
        FakeOpener(failure: 'браузер не открыт: отказ подмены');
    await _pumpPlayer(tester,
        facade: facade, engine: engine, opener: opener);

    await tester.tap(find.text(kOpenInBrowser));
    await tester.pump();

    expect(opener.opened, <String>[facade.watchUrl(7)],
        reason: 'браузерный выход не ведёт на страницу /watch/<id>');
    expect(find.textContaining('браузер не открыт: отказ подмены'),
        findsOneWidget,
        reason: 'отказ открытия браузера проглочен');
  });
}
