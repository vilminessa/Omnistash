/// Адаптивность диалогов, вкладок и вторичных экранов: малое окно
/// (600x500, 800x600), масштаб текста 1.5/2.0 и длинное содержимое.
///
/// Окно задаётся через tester.view (физический размер при devicePixelRatio
/// 1), масштаб текста - через TestPlatformDispatcher: тот же путь, каким
/// Flutter читает системную настройку в MediaQuery. Переполнение раскладки
/// в widget-тесте падает само (RenderFlex overflow - исключение), поэтому
/// проверка «влезает» - это отсутствие исключения плюс геометрия целей:
/// шапка, действия и крестик остаются в окне и доступны тапу.
library;

import 'package:choreia/choreia.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/about_screen.dart';
import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/catalog_view.dart';
import 'package:omnistash_ui/dialog_trap.dart';
import 'package:omnistash_ui/embedded_player.dart';
import 'package:omnistash_ui/faces_card.dart';
import 'package:omnistash_ui/peers_card.dart';
import 'package:omnistash_ui/player_screen.dart';
import 'package:omnistash_ui/platform_tabs.dart';
import 'package:omnistash_ui/queue_view.dart';
import 'package:omnistash_ui/tabs.dart';
import 'package:omnistash_ui/theme.dart';

import 'fake_facade.dart';
import 'fake_player_engine.dart';

/// Малое окно и масштаб текста: физический размер при DPR 1 - логические
/// пиксели совпадают с размером окна.
void setWindow(WidgetTester tester,
    {Size size = const Size(600, 500), double textScale = 1.0}) {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1.0;
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(() {
    tester.view.resetPhysicalSize();
    tester.view.resetDevicePixelRatio();
    tester.platformDispatcher.clearTextScaleFactorTestValue();
  });
}

Widget app(Widget home) =>
    MaterialApp(theme: buildTheme(kDefaultThemeId), home: home);

/// Окно с кнопкой, открывающей диалог маршрутом (тот же путь, что у
/// caller'ов: showDialog).
Widget dialogHost(Widget dialog) => app(Scaffold(
      body: Builder(
        builder: (BuildContext context) => Center(
          child: TextButton(
            onPressed: () => showDialog<void>(
              context: context,
              builder: (BuildContext dialogContext) => dialog,
            ),
            child: const Text('открыть'),
          ),
        ),
      ),
    ));

Future<void> openDialog(WidgetTester tester, Widget dialog) async {
  await tester.pumpWidget(dialogHost(dialog));
  await tester.tap(find.text('открыть'));
  await tester.pumpAndSettle();
}

const List<String> kLongBody = <String>[
  'Строка тела диалога с достаточно длинным текстом, чтобы перенестись',
  'и занять несколько строк на узком окне - проверка прокрутки, а не',
  'наблюдение одной короткой подписи.',
];

DialogScaffold longDialog() => DialogScaffold(
      title: 'Длинный диалог с заголовком, который не влезает в одну строку',
      exitName: 'close',
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        for (int index = 0; index < 24; index++)
          Text('${kLongBody[index % kLongBody.length]} (#$index)'),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        FilledButton(
            focusNode: trap.node('apply'),
            onPressed: () {},
            child: const Text('Применить ко всем выбранным')),
        OutlinedButton(
            focusNode: trap.node('later'),
            onPressed: () {},
            child: const Text('Отложить до следующего раза')),
        TextButton(
            focusNode: trap.node('decline'),
            onPressed: () {},
            child: const Text('Отклонить')),
      ],
    );

/// Прямоугольник цели внутри окна и (для активной цели) доступен тапу.
void expectInWindow(WidgetTester tester, Finder target, {bool tappable = true}) {
  expect(target, findsOneWidget);
  final Rect rect = tester.getRect(target);
  final Rect window = Offset.zero & tester.view.physicalSize / tester.view.devicePixelRatio;
  expect(rect.left, greaterThanOrEqualTo(window.left));
  expect(rect.top, greaterThanOrEqualTo(window.top));
  expect(rect.right, lessThanOrEqualTo(window.right));
  expect(rect.bottom, lessThanOrEqualTo(window.bottom));
  if (tappable) expect(target.hitTestable(), findsOneWidget);
}

void main() {
  group('диалог §3.8', () {
    for (final ({Size size, double scale}) probe in <({Size size, double scale})>[
      (size: const Size(600, 500), scale: 1.0),
      (size: const Size(600, 500), scale: 1.5),
      (size: const Size(600, 500), scale: 2.0),
      (size: const Size(800, 600), scale: 1.0),
      (size: const Size(800, 600), scale: 2.0),
    ]) {
      testWidgets(
          'длинное тело ${probe.size.width.toInt()}x${probe.size.height.toInt()} '
          'масштаб ${probe.scale}: шапка и действия в окне, тело прокручивается',
          (tester) async {
        setWindow(tester, size: probe.size, textScale: probe.scale);
        await openDialog(tester, longDialog());

        expectInWindow(tester, find.byType(IconButton));
        expectInWindow(tester, find.text('Применить ко всем выбранным'));
        expectInWindow(tester, find.text('Отложить до следующего раза'));
        expectInWindow(tester, find.text('Отклонить'));

        // Тело прокручивается до последней строки: до прокрутки она есть в
        // дереве (SingleChildScrollView строит всё), но не видна и не
        // принимает тап.
        final Finder last = find.textContaining('(#23)');
        expect(last.hitTestable(), findsNothing,
            reason: 'последняя строка тела видна без прокрутки - тест не проверяет скролл');
        final Finder body = find
            .descendant(of: find.byType(Dialog), matching: find.byType(Scrollable))
            .first;
        final ScrollPosition position =
            tester.state<ScrollableState>(body).position;
        expect(position.maxScrollExtent, greaterThan(0),
            reason: 'тело не прокручивается - длинное содержимое обрезано');
        await tester.drag(body, const Offset(0, -100000));
        await tester.pump();
        expect(position.pixels, position.maxScrollExtent);
        expect(last.hitTestable(), findsOneWidget);

        await tester.sendKeyEvent(LogicalKeyboardKey.escape);
        await tester.pumpAndSettle();
        expect(find.byType(DialogScaffold), findsNothing,
            reason: 'Escape не закрыл диалог');
      });
    }

    testWidgets('высокий контраст и reduced motion: та же раскладка',
        (tester) async {
      setWindow(tester, textScale: 2.0);
      tester.platformDispatcher.accessibilityFeaturesTestValue =
          const FakeAccessibilityFeatures(
              highContrast: true, disableAnimations: true);
      addTearDown(
          tester.platformDispatcher.clearAccessibilityFeaturesTestValue);

      await openDialog(tester, longDialog());
      expectInWindow(tester, find.byType(IconButton));
      expectInWindow(tester, find.text('Применить ко всем выбранным'));
      expectInWindow(tester, find.text('Отложить до следующего раза'));
      expectInWindow(tester, find.text('Отклонить'));
    });

    testWidgets('Tab замыкает круг в малом окне с масштабом 2.0',
        (tester) async {
      setWindow(tester, textScale: 2.0);
      late FocusNode apply;
      await openDialog(
          tester,
          DialogScaffold(
            title: 'Круг',
            exitName: 'close',
            body: (BuildContext context, DialogTrap trap) => <Widget>[
              TextButton(
                  focusNode: trap.node('body'),
                  onPressed: () {},
                  child: const Text('Тело')),
            ],
            actions: (BuildContext context, DialogTrap trap) {
              apply = trap.node('apply');
              return <Widget>[
                TextButton(
                    focusNode: apply,
                    onPressed: () {},
                    child: const Text('Применить')),
              ];
            },
          ));
      final FocusNode exit =
          tester.widget<IconButton>(find.byType(IconButton)).focusNode!;
      expect(FocusManager.instance.primaryFocus, exit);
      for (int step = 0; step < 3; step++) {
        await tester.sendKeyEvent(LogicalKeyboardKey.tab);
        await tester.pump();
      }
      expect(FocusManager.instance.primaryFocus, exit,
          reason: 'Tab не замкнулся внутри диалога в малом окне');
    });
  });

  group('О программе', () {
    String longLicense() =>
        List<String>.filled(200, 'Текст лицензии третьей стороны.').join('\n');

    for (final ({Size size, double scale}) probe in <({Size size, double scale})>[
      (size: const Size(600, 500), scale: 1.0),
      (size: const Size(600, 500), scale: 2.0),
    ]) {
      testWidgets(
          'список и текст лицензии ${probe.size.width.toInt()}x'
          '${probe.size.height.toInt()} масштаб ${probe.scale}', (tester) async {
        setWindow(tester, size: probe.size, textScale: probe.scale);
        await tester.pumpWidget(app(AboutScreen(
          version: '0.1.11',
          licenseLoader: (String asset) async => longLicense(),
        )));

        final Finder tile =
            find.byKey(const ValueKey<String>('about-license-assets/licenses/LICENSE'));
        await tester.scrollUntilVisible(tile, 200,
            scrollable: find.byType(Scrollable).first);
        await tester.pumpAndSettle();
        await tester.tap(tile);
        await tester.pumpAndSettle();

        expect(find.byType(DialogScaffold), findsOneWidget);
        expectInWindow(tester, find.byType(IconButton));
        expect(find.byType(SelectableText), findsOneWidget);
        // Длинный текст прокручивается до конца, а крестик остаётся в окне.
        final Finder body = find
            .descendant(of: find.byType(Dialog), matching: find.byType(Scrollable))
            .first;
        final ScrollPosition position =
            tester.state<ScrollableState>(body).position;
        expect(position.maxScrollExtent, greaterThan(0),
            reason: 'текст лицензии не прокручивается - длинный документ обрезан');
        await tester.drag(body, const Offset(0, -1000000));
        await tester.pump();
        expect(position.pixels, position.maxScrollExtent);
        expectInWindow(tester, find.byType(IconButton));
        await tester.sendKeyEvent(LogicalKeyboardKey.escape);
        await tester.pumpAndSettle();
        expect(find.byType(DialogScaffold), findsNothing);
      });
    }
  });

  group('Очередь', () {
    for (final ({Size size, double scale}) probe in <({Size size, double scale})>[
      (size: const Size(600, 500), scale: 1.0),
      (size: const Size(600, 500), scale: 2.0),
      (size: const Size(800, 600), scale: 1.5),
    ]) {
      testWidgets(
          'очередь с ходом ${probe.size.width.toInt()}x'
          '${probe.size.height.toInt()} масштаб ${probe.scale}', (tester) async {
        setWindow(tester, size: probe.size, textScale: probe.scale);
        final FakeFacade facade = FakeFacade(
          scopes: <String>['read', 'watch', 'queue'],
          queueRows: <Map<String, Object?>>[
            <String, Object?>{
              'id': 51,
              'key': 'youtube:aaa111bbb22',
              'title': 'Проблемное видео',
              'status': 'failed',
              'status_label': 'ошибка',
              'last_error': 'нет хранилища: Внешний 4ТБ не подключён',
            },
            <String, Object?>{
              'id': 52,
              'key': 'youtube:ccc333ddd44',
              'title': 'Ждёт очереди',
              'status': 'queued',
              'status_label': 'в очереди',
            },
          ],
          dlState: <String, Object?>{
            'running': true,
            'done': 2,
            'failed': 1,
            'attempted': 3,
            'current': <String, Object?>{
              'id': 51,
              'title': 'Ночной дождик',
              'percent': 42,
              'stage': 'файл',
              'speed': 1048576,
              'eta': 7,
            },
            'bot_hint': false,
          },
        );
        await tester.pumpWidget(app(Scaffold(body: QueueHome(facade: facade))));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 120));

        expect(find.text(kQueueTitle), findsOneWidget);
        expect(find.text('Проблемное видео'), findsOneWidget);
        // Панель прокручивается: обе строки таблицы достижимы.
        final Finder second = find.text('Ждёт очереди');
        final ScrollPosition position =
            tester.state<ScrollableState>(find.byType(Scrollable).first).position;
        if (position.maxScrollExtent > 0) {
          await tester.drag(find.byType(Scrollable).first,
              Offset(0, -position.maxScrollExtent - 100));
          await tester.pump();
        }
        expect(second.hitTestable(), findsOneWidget);
      });
    }
  });

  group('Каталог', () {
    for (final ({Size size, double scale}) probe in <({Size size, double scale})>[
      (size: const Size(600, 500), scale: 1.0),
      (size: const Size(600, 500), scale: 2.0),
    ]) {
      testWidgets(
          'каталог площадки ${probe.size.width.toInt()}x'
          '${probe.size.height.toInt()} масштаб ${probe.scale}', (tester) async {
        setWindow(tester, size: probe.size, textScale: probe.scale);
        final FakeFacade facade = FakeFacade(
          catalogItems: <Map<String, Object?>>[
            for (int id = 1; id <= 6; id++)
              <String, Object?>{
                'url': 'https://www.youtube.com/watch?v=v$id',
                'video_id': 'v$id',
                'platform': 'youtube',
                'title': 'Клип $id',
                'thumb': null,
                'duration_s': 125,
                'views': 10,
                'uploaded_at': '2026-12-01T10:00:00',
                'author': 'Канал',
                'tags': <String>[],
                'people': <String>[],
                'added': false,
              },
          ],
        );
        await tester.pumpWidget(app(Scaffold(
          body: CatalogView(
            facade: facade,
            platform: 'youtube',
            platformLabel: 'YouTube',
            hasChannels: true,
          ),
        )));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: kCatalogPollMs));

        // Шапка с фильтрами и карточки живут в одной прокручиваемой
        // поверхности: карточка достижима и в маленьком окне.
        final Finder catalogScrollable = find
            .descendant(of: find.byType(ListView), matching: find.byType(Scrollable))
            .first;
        await tester.scrollUntilVisible(find.text('Клип 1'), 200,
            scrollable: catalogScrollable);
        expect(find.text('Клип 1'), findsOneWidget);
      });
    }
  });

  group('Участники', () {
    Future<void> openPeers(WidgetTester tester, FakeFacade facade) async {
      await tester.pumpWidget(app(Scaffold(
        body: SingleChildScrollView(
          child: PeersCard(
              facade: facade, actionLabel: 'Профиль и поиск участников…'),
        ),
      )));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 120));
      await tester.tap(find.text('Профиль и поиск участников…'));
      await tester.pumpAndSettle();
    }

    for (final ({Size size, double scale}) probe in <({Size size, double scale})>[
      (size: const Size(600, 500), scale: 1.0),
      (size: const Size(600, 500), scale: 2.0),
    ]) {
      testWidgets(
          'диалог участников ${probe.size.width.toInt()}x'
          '${probe.size.height.toInt()} масштаб ${probe.scale}', (tester) async {
        setWindow(tester, size: probe.size, textScale: probe.scale);
        final FakeFacade facade = FakeFacade(
          scopes: <String>[
            'read', 'watch', 'queue', 'sources', 'mesh', 'server_config',
          ],
          peerProfile: peerFixture(
            devices: <Map<String, Object?>>[
              for (int i = 0; i < 6; i++)
                peerDevice('ab12cd34e567890$i',
                    label: 'ноут друга $i',
                    lastAddr: '192.168.1.5:38574',
                    path: 'LAN',
                    health: 'alive'),
            ],
          ),
          catalogOrigins: <Map<String, Object?>>[
            <String, Object?>{
              'origin': 'ab12cd34e567890a',
              'label': 'ноут друга',
              'entries': 3,
            },
          ],
          catalogRows: <Map<String, Object?>>[
            for (int i = 0; i < 30; i++)
              <String, Object?>{
                'origin': 'ab12cd34e567890a',
                'remote_id': 'vid-$i',
                'title': 'Клип $i',
                'synced_at': '2026-12-01T10:00:00',
                'addr': '192.168.1.5:38574',
                'label': 'ноут друга',
                'own_id': i,
                'own_status': 'known',
              },
          ],
        );
        await openPeers(tester, facade);

        // Много каталогов: поиск в диалоге строит все строки зеркала
        // (канон - первые 60), тело становится длинным по-настоящему.
        final Finder catalogSearch = find.text(kPeerCatalogSearchButton);
        await Scrollable.ensureVisible(tester.element(catalogSearch),
            alignment: 0.5);
        await tester.pump();
        await tester.tap(catalogSearch);
        await tester.pumpAndSettle();
        expect(find.textContaining('Клип 29'), findsOneWidget);

        expect(find.byType(DialogScaffold), findsOneWidget);
        expectInWindow(tester, find.byType(IconButton));
        expectInWindow(tester, find.text(kPeerClose));
        final Finder body = find
            .descendant(of: find.byType(Dialog), matching: find.byType(Scrollable))
            .first;
        final ScrollPosition position =
            tester.state<ScrollableState>(body).position;
        expect(position.maxScrollExtent, greaterThan(0),
            reason: 'длинное тело участников не прокручивается');
        await tester.drag(body, const Offset(0, -100000));
        await tester.pump();
        expect(position.pixels, position.maxScrollExtent);
        expectInWindow(tester, find.text(kPeerClose));
      });
    }
    testWidgets('длинные SAS-слова 600x500 масштаб 2.0: чипы переносятся',
        (tester) async {
      setWindow(tester, textScale: 2.0);
      final FakeFacade facade = FakeFacade(
        scopes: <String>[
          'read', 'watch', 'queue', 'sources', 'mesh', 'server_config',
        ],
        peerProfile: peerFixture(devices: <Map<String, Object?>>[
          peerDevice('ab12cd34e567890a',
              lastAddr: '192.168.1.5:38574', path: 'LAN'),
        ]),
        sasBegin: <String, Object?>{
          'ok': true,
          'method': 'words',
          // Слова без пробелов - худший случай для Chip в Wrap.
          'shown': <String>[
            'оченьдлинноесловобезпробеловкотороеневлязаетвстрокудиалога',
            'второедлинноесловодляпереноса',
          ],
          'fingerprint': 'ab12 cd34 e567 890a',
        },
      );
      await openPeers(tester, facade);
      final Finder begin =
          find.byKey(const ValueKey<String>('sas-begin-ab12cd34e567890a'));
      await Scrollable.ensureVisible(tester.element(begin), alignment: 0.5);
      await tester.pump();
      await tester.tap(begin);
      await tester.pumpAndSettle();

      expect(find.byKey(const ValueKey<String>('sas-words')), findsOneWidget);
      // Решения человека остаются достижимыми после длинных слов.
      final Finder confirm = find.byKey(const ValueKey<String>('sas-confirm'));
      await Scrollable.ensureVisible(tester.element(confirm), alignment: 0.5);
      await tester.pump();
      expect(confirm.hitTestable(), findsOneWidget);
    });
  });

  group('Лица', () {
    testWidgets('диалог согласия 600x500 масштаб 2.0: тело прокручивается, '
        'решения в окне', (tester) async {
      setWindow(tester, textScale: 2.0);
      final FakeFacade facade = FakeFacade(
        scopes: <String>['read', 'watch', 'queue', 'sources', 'server_config'],
        facesModelPresent: false,
        facesFfmpeg: false,
      );
      await tester.pumpWidget(
          app(Scaffold(body: SingleChildScrollView(
            child: FacesCard(facade: facade),
          ))));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 120));

      await tester.tap(find.byKey(const ValueKey<String>('faces-enable')));
      await tester.pumpAndSettle();

      expect(find.byType(DialogScaffold), findsOneWidget);
      // Ряд решений вне прокрутки: кнопка согласия в окне (до галки она
      // disabled, поэтому проверяется геометрия, а не тап).
      expectInWindow(
          tester, find.byKey(const ValueKey<String>('faces-consent-accept')),
          tappable: false);
      final Finder check =
          find.byKey(const ValueKey<String>('faces-consent-check'));
      // Крестика нет по канону (решение), но тело прокручивается и Escape
      // работает: длинный текст согласия не обрезан.
      final Finder body = find
          .descendant(of: find.byType(Dialog), matching: find.byType(Scrollable))
          .first;
      final ScrollPosition position =
          tester.state<ScrollableState>(body).position;
      expect(position.maxScrollExtent, greaterThan(0),
          reason: 'текст согласия на биометрию не прокручивается');
      await tester.drag(body, const Offset(0, -100000));
      await tester.pump();
      expect(position.pixels, position.maxScrollExtent);
      // Галка достижима после прокрутки телом.
      await tester.ensureVisible(check);
      await tester.pump();
      expect(check.hitTestable(), findsOneWidget);
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.byType(DialogScaffold), findsNothing);
    });
  });

  group('Плеер', () {
    const String longRefusal =
        'сервер не отдал строку: нет связи с хранилищем «Внешний 4ТБ» - '
        'проверьте, что диск подключён и путь доступен, или выберите другое '
        'хранилище в настройках; повтор запроса не поможет, пока диск не появится';

    Future<void> pumpPlayer(WidgetTester tester, FakeFacade facade,
        {PlayerEngineFactory? engineFactory}) async {
      await tester.pumpWidget(app(PlayerScreen(
        videoId: 7,
        facade: facade,
        media: facade,
        access: Access(scopes: const <String>['read', 'watch']),
        opener: FakeOpener(),
        engineFactory: engineFactory ??
            () async => (engine: FakePlaybackEngine(), textureId: null),
      )));
      await tester.pump();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
    }

    testWidgets('800x600: Choreia в нормальном окне строится', (tester) async {
      setWindow(tester, size: const Size(800, 600));
      final FakeFacade facade = FakeFacade(
        video: videoFixture(7,
            files: <Map<String, Object?>>[
              videoFile('D:\\media\\clip.mp4', id: 5)
            ]),
      );
      await pumpPlayer(tester, facade);
      expect(find.text(kOpenInBrowser), findsWidgets);
      expect(find.byType(ChoreiaPlayer), findsOneWidget);
    });

    for (final ({Size size, double scale}) probe in <({Size size, double scale})>[
      (size: const Size(600, 500), scale: 1.0),
      (size: const Size(600, 500), scale: 2.0),
    ]) {
      testWidgets(
          'отказ и цели ${probe.size.width.toInt()}x'
          '${probe.size.height.toInt()} масштаб ${probe.scale}', (tester) async {
        setWindow(tester, size: probe.size, textScale: probe.scale);
        await pumpPlayer(tester, FakeFacade(videoRefusal: longRefusal));

        expect(find.textContaining('плеер не открыт'), findsOneWidget);
        expect(find.text(kPlayerRetry), findsOneWidget);
        expect(find.text(kOpenInBrowser), findsWidgets);
      });
    }
  });

  group('встроенный плеер', () {
    Widget page({Future<EmbeddedEngineHandle?> Function()? boot}) =>
        app(EmbeddedPlayerPage(
          mediaUrl: Uri.parse('https://127.0.0.1:1001/media/42'),
          token: 'secret-token',
          certSha256:
              'ab12cd34ef567890ab12cd34ef567890ab12cd34ef567890ab12cd34ef567890',
          watchUrl: 'https://127.0.0.1:1001/watch/42',
          browserOpener: FakeOpener(),
          boot: boot,
        ));

    testWidgets('800x600: Choreia в нормальном окне строится', (tester) async {
      setWindow(tester, size: const Size(800, 600));
      final FakePlaybackEngine engine = FakePlaybackEngine();
      await tester.pumpWidget(page(
          boot: () async => EmbeddedEngineHandle(engine: engine, textureId: 7)));
      await tester.pump();
      await tester.pump();
      expect(find.byType(ChoreiaPlayer), findsOneWidget);
    });

    for (final ({Size size, double scale}) probe in <({Size size, double scale})>[
      (size: const Size(600, 500), scale: 1.0),
      (size: const Size(600, 500), scale: 2.0),
    ]) {
      testWidgets(
          'отказ движка ${probe.size.width.toInt()}x'
          '${probe.size.height.toInt()} масштаб ${probe.scale}', (tester) async {
        setWindow(tester, size: probe.size, textScale: probe.scale);
        await tester.pumpWidget(page(
            boot: () async => throw StateError(
                'libmpv-2.dll не загрузился: зависимости окна не собраны, '
                'пересоберите окно с MPV_ROOT; искали в vendor/mpv, '
                'рядом с exe и в PATH - ни один путь не дал библиотеку, '
                'а без неё встроенный плеер не поднимется')));
        await tester.pump();
        await tester.pump();

        expect(find.textContaining('Движок не запустился'), findsOneWidget);
        expect(find.text('Открыть в браузере'), findsOneWidget);
      });
    }
  });

  group('вкладки', () {
    Future<void> pumpApp(WidgetTester tester, FakeFacade facade) async {
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
    }

    for (final double scale in <double>[1.5, 2.0]) {
      testWidgets('600x500 масштаб $scale: подписи вкладок и панель'
          ' не переполняются', (tester) async {
        setWindow(tester, textScale: scale);
        final FakeFacade facade = FakeFacade(
            total: 1,
            pages: <List<Map<String, Object?>>>[
              <Map<String, Object?>>[row(0)],
            ]);
        await pumpApp(tester, facade);

        expect(find.byType(TabBar), findsOneWidget);
        for (final String label in <String>[
          'Библиотека',
          'Синхронизация',
          'Очередь',
          'Настройки',
        ]) {
          expect(find.text(label), findsWidgets, reason: 'подпись вкладки $label потеряна');
          // Подпись не обрезана по высоте: таб рисует её одной строкой, и
          // при крупном тексте фиксированная высота могла бы срезать буквы.
          final RenderParagraph paragraph = tester.renderObject<RenderParagraph>(
              find.descendant(
                  of: find.byType(TabBar), matching: find.text(label)));
          expect(paragraph.size.height,
              greaterThanOrEqualTo(paragraph.getMinIntrinsicHeight(double.infinity) - 0.5),
              reason: 'подпись вкладки $label обрезана высотой TabBar');
        }

        // Переключение: TabBarView показывает панель выбранной вкладки.
        final Finder queueTab = find.descendant(
            of: find.byType(TabBar), matching: find.text('Очередь'));
        await tester.ensureVisible(queueTab);
        await tester.tap(queueTab);
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 300));
        expect(find.byType(QueueHome), findsOneWidget);

        final TabController controller =
            tester.widget<TabBar>(find.byType(TabBar)).controller!;
        expect(controller.index, 2, reason: 'TabBarView ушёл не на выбранную вкладку');
      });
    }

    testWidgets('600x500 масштаб 2.0: ряд площадок в окне и достижим',
        (tester) async {
      setWindow(tester, textScale: 2.0);
      final FakeFacade facade = FakeFacade(
          total: 1,
          pages: <List<Map<String, Object?>>>[
            <Map<String, Object?>>[row(0)],
          ]);
      await pumpApp(tester, facade);

      expect(find.byType(PlatformTabsBar), findsOneWidget,
          reason: 'ряд площадок потерян на малом окне с крупным текстом');
      // Ряд прокручивается, а не переполняет окно: чип достижим тапом.
      final Finder chip = find.text('YouTube');
      await tester.ensureVisible(chip);
      expect(chip.hitTestable(), findsOneWidget,
          reason: 'чип площадки недостижим на малом окне с крупным текстом');
    });

    testWidgets('600x500 масштаб 2.0: полоса гейта 18+ не переполняется',
        (tester) async {
      setWindow(tester, textScale: 2.0);
      final FakeFacade facade = FakeFacade(
          total: 1,
          pages: <List<Map<String, Object?>>>[
            <Map<String, Object?>>[row(0)],
          ]);
      await tester.pumpWidget(app(Scaffold(
        body: OmnistashTabs(
          facade: facade,
          adultShown: true,
          adultVisible: false,
          adultConfirmedAt: '',
          adultProblem: 'Подтверждение 18+ не получено: ',
        ),
      )));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));

      expect(find.text(kAdultConfirmLabel), findsOneWidget);
      expect(tester.getRect(find.text(kAdultConfirmLabel)).right,
          lessThanOrEqualTo(600));
    });
  });
}
