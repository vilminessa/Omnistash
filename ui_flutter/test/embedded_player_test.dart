/// Встраиваемый плеер (W4): адреса, MediaSource, opener и страница.
///
/// Сети и libmpv здесь нет: движок подменяется швом `boot`, транспорт -
/// ApiClient без вызовов. Проверяется контракт: адрес НАШЕГО сервера
/// ведёт во встроенный плеер, внешний - в браузер; источник несёт только
/// Authorization и пин; отказ движка назван и предлагает браузер.
library;

import 'dart:async';

import 'package:choreia/choreia.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/api_client.dart';
import 'package:omnistash_ui/embedded_player.dart';
import 'package:omnistash_ui/native.dart' show LogOpen;
import 'package:omnistash_ui/player.dart';

const String _host = '127.0.0.1';
const int _port = 1001;
const String _watch = 'https://$_host:$_port/watch/42';
const String _media = 'https://$_host:$_port/media/42';
const String _pin =
    'ab12cd34ef567890ab12cd34ef567890ab12cd34ef567890ab12cd34ef567890';

ApiClient _api({String token = 'secret-token'}) => ApiClient(
      host: _host,
      port: _port,
      token: token,
      certSha256: _pin,
    );

class _FakeOpener implements UrlOpener {
  String? failure;
  final List<String> opened = <String>[];

  @override
  Future<String?> open(String url) async {
    opened.add(url);
    return failure;
  }

  // Нативные цели в тестах плеера не используются: отдаём null, как
  // успешную передачу, и ничего не делаем.
  @override
  Future<String?> openFolder(String path) async => null;

  @override
  Future<String?> openFile(String path) async => null;

  @override
  Future<LogOpen> openLog() => throw UnimplementedError(
      'журнал в тестах встроенного плеера не открывается');
}

/// Движок-заглушка: записывает открытие и освобождение, событий не шлёт.
class _FakeEngine implements PlaybackEngine {
  final StreamController<EngineEvent> _events =
      StreamController<EngineEvent>.broadcast();
  final List<MediaSource> opened = <MediaSource>[];
  bool disposed = false;

  @override
  Stream<EngineEvent> get events => _events.stream;

  @override
  Future<void> open(MediaSource source) async {
    opened.add(source);
  }

  @override
  Future<void> play() async {}

  @override
  Future<void> pause() async {}

  @override
  Future<void> seek(Duration position) async {}

  @override
  Future<void> setVolume(double volume) async {}

  @override
  Future<void> setRate(double rate) async {}

  @override
  Future<void> selectTrack(MediaTrack track) async {}

  @override
  Future<void> dispose() async {
    disposed = true;
    await _events.close();
  }
}

Widget _page({
  required UrlOpener browserOpener,
  Future<EmbeddedEngineHandle?> Function()? boot,
}) {
  return MaterialApp(
    home: EmbeddedPlayerPage(
      mediaUrl: Uri.parse(_media),
      token: 'secret-token',
      certSha256: _pin,
      watchUrl: _watch,
      browserOpener: browserOpener,
      boot: boot,
    ),
  );
}

void main() {
  group('videoIdOfWatchUrl', () {
    test('наш watch-адрес даёт id', () {
      expect(videoIdOfWatchUrl(_watch, _host, _port), 42);
    });

    test('чужой хост, порт, схема и мусор - null', () {
      expect(videoIdOfWatchUrl(_watch, 'example.com', _port), isNull);
      expect(videoIdOfWatchUrl(_watch, _host, 8443), isNull);
      expect(
          videoIdOfWatchUrl('http://$_host:$_port/watch/42', _host, _port),
          isNull);
      expect(
          videoIdOfWatchUrl('https://$_host:$_port/watch/abc', _host, _port),
          isNull);
      expect(
          videoIdOfWatchUrl('https://$_host:$_port/media/42', _host, _port),
          isNull);
      expect(
          videoIdOfWatchUrl('https://youtube.com/watch?v=xyz', _host, _port),
          isNull);
      expect(videoIdOfWatchUrl('', _host, _port), isNull);
    });
  });

  test('mediaUriOf строит адрес байтов того же origin', () {
    expect(mediaUriOf(42, _host, _port).toString(), _media);
  });

  test('buildEmbeddedSource несёт только Authorization и пин', () {
    final MediaSource source = buildEmbeddedSource(
      url: Uri.parse(_media),
      token: 'secret-token',
      certSha256: _pin,
    );
    expect(
        source.headers, <String, String>{'Authorization': 'Bearer secret-token'});
    expect(source.normalizedCertSha256, _pin);
    source.validate(); // контракт Choreia: заголовок белый, пин валиден
  });

  group('EmbeddedPlayerOpener', () {
    test('без фасада - браузер', () async {
      final _FakeOpener fallback = _FakeOpener();
      final EmbeddedPlayerOpener opener = EmbeddedPlayerOpener(
        navigator: GlobalKey<NavigatorState>(),
        client: null,
        fallback: fallback,
      );
      expect(await opener.open(_watch), isNull);
      expect(fallback.opened, <String>[_watch]);
    });

    testWidgets('внешний адрес - браузер, наш watch - страница плеера',
        (WidgetTester tester) async {
      final GlobalKey<NavigatorState> nav = GlobalKey<NavigatorState>();
      final _FakeOpener browser = _FakeOpener();
      final EmbeddedPlayerOpener opener = EmbeddedPlayerOpener(
        navigator: nav,
        client: _api(),
        fallback: browser,
        boot: () async => null,
      );
      await tester.pumpWidget(
          MaterialApp(navigatorKey: nav, home: const Scaffold()));
      expect(
          await opener.open('https://youtube.com/watch?v=xyz'), isNull);
      expect(browser.opened, <String>['https://youtube.com/watch?v=xyz']);

      expect(await opener.open(_watch), isNull);
      await tester.pumpAndSettle();
      expect(browser.opened, <String>['https://youtube.com/watch?v=xyz'],
          reason: 'наш адрес не должен уходить в браузер');
      expect(find.byType(EmbeddedPlayerPage), findsOneWidget);
    });

    test('окно не готово - названный отказ', () async {
      final EmbeddedPlayerOpener opener = EmbeddedPlayerOpener(
        navigator: GlobalKey<NavigatorState>(),
        client: _api(),
        fallback: _FakeOpener(),
      );
      expect(await opener.open(_watch), contains('окно ещё не готово'));
    });
  });

  group('EmbeddedPlayerPage', () {
    testWidgets('движок недоступен: причина и фоллбэк в браузер',
        (WidgetTester tester) async {
      final _FakeOpener browser = _FakeOpener();
      await tester.pumpWidget(_page(
        browserOpener: browser,
        boot: () async => null,
      ));
      await tester.pump();
      expect(find.textContaining('libmpv недоступен'), findsOneWidget);

      await tester.tap(
          find.byKey(const ValueKey<String>('embedded-open-browser')));
      await tester.pump();
      expect(browser.opened, <String>[_watch]);

      // Отказ браузера тоже назван, а не съеден.
      browser.failure = 'браузер не открыт: отказ';
      await tester.tap(
          find.byKey(const ValueKey<String>('embedded-open-browser')));
      await tester.pump();
      expect(find.textContaining('браузер не открыт'), findsOneWidget);
    });

    testWidgets('движок запущен: страница рисует плеер и открывает источник',
        (WidgetTester tester) async {
      final _FakeEngine engine = _FakeEngine();
      await tester.pumpWidget(_page(
        browserOpener: _FakeOpener(),
        boot: () async => EmbeddedEngineHandle(engine: engine, textureId: 7),
      ));
      await tester.pump();
      await tester.pump();
      expect(find.byType(ChoreiaPlayer), findsOneWidget);
      expect(engine.opened, hasLength(1));
      final MediaSource opened = engine.opened.single;
      expect(opened.url.toString(), _media);
      expect(opened.headers['Authorization'], 'Bearer secret-token');
      expect(opened.normalizedCertSha256, _pin);
      expect(engine.disposed, isFalse);
    });

    testWidgets('закрытие страницы освобождает движок (IF-5)',
        (WidgetTester tester) async {
      final _FakeEngine engine = _FakeEngine();
      await tester.pumpWidget(_page(
        browserOpener: _FakeOpener(),
        boot: () async => EmbeddedEngineHandle(engine: engine, textureId: 7),
      ));
      await tester.pump();
      expect(find.byType(ChoreiaPlayer), findsOneWidget,
          reason: 'плеер не построился до закрытия - dispose нечего отдавать');
      await tester.pumpWidget(const MaterialApp(home: SizedBox()));
      await tester.pump();
      await tester.pump();
      expect(engine.disposed, isTrue,
          reason: 'движок не освобождён при dispose');
    });
  });
}
