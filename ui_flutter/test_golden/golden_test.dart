/// Golden-тесты окна - ТОЛЬКО локально, на машине человека: рендер зависит
/// от GPU, драйвера и шрифтов машины, поэтому они не гоняются ни в CI
/// (.github/workflows), ни в debug.bat (пункт H). Каталог лежит вне test/,
/// поэтому обычный `flutter test` его не подхватывает; страж -
/// test/golden_guard_test.dart.
///
/// Эталоны не снимаются самовольно: без PNG тест пропускается с причиной
/// (kNoGoldenReason), а не краснеет. Снять их один раз после просмотра дифа:
///   flutter test test_golden --update-goldens
/// Правило и состав зафиксированы в README.md рядом.
library;

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/dialog_trap.dart';
import 'package:omnistash_ui/grid_cells.dart';
import 'package:omnistash_ui/library_view.dart' show kPollIntervalMs;
import 'package:omnistash_ui/tabs.dart';
import 'package:omnistash_ui/theme.dart';
import 'package:omnistash_ui/tiles.dart';

import '../test/fake_facade.dart';

/// Причина пропуска: эталона ещё нет, а самовольно его не снимаем.
const String kNoGoldenReason =
    'нет эталона: снять --update-goldens на машине человека после ревью';

/// Шрифт тестов Flutter: сверяются раскладка и цвета, а не буквы текста.
const String kGoldenFontFamily = 'Ahem';

/// Каталог эталонов рядом с тестами: LocalFileComparator разрешает ключ
/// относительно каталога тестового файла (test_golden/).
Uri _goldenUri(String name) => Uri.parse('goldens/$name.png');

/// Есть ли уже эталон на диске. Компаратор не локальный (flutter run/веб) -
/// не гадаем и отдаём сравнение ему.
bool _goldenExists(String name) {
  final GoldenFileComparator comparator = goldenFileComparator;
  if (comparator is! LocalFileComparator) return true;
  return File.fromUri(comparator.basedir.resolveUri(_goldenUri(name)))
      .existsSync();
}

/// Сравнение с эталоном: без PNG (и без --update-goldens) тест пропускается
/// с причиной, а не падает.
Future<void> _expectGolden(String name) async {
  if (!autoUpdateGoldenFiles && !_goldenExists(name)) {
    markTestSkipped(kNoGoldenReason);
    return;
  }
  await expectLater(
    find.byType(MaterialApp),
    matchesGoldenFile(_goldenUri(name)),
  );
}

/// Окно теста: тема окна и фиксированный масштаб текста 1.0.
Widget _goldenApp(Widget home, {String themeId = kDefaultThemeId}) {
  final ThemeData theme = buildTheme(themeId);
  return MaterialApp(
    debugShowCheckedModeBanner: false,
    theme: theme.copyWith(
      textTheme: theme.textTheme.apply(fontFamily: kGoldenFontFamily),
    ),
    home: MediaQuery.withNoTextScaling(child: home),
  );
}

/// Фиксированная поверхность и dpr 1: эталон не зависит от размера окна
/// машины. [frames] - для виджетов с периодическим таймером (poll), где
/// pumpAndSettle не завершится.
Future<void> _pumpGolden(
  WidgetTester tester,
  Widget app, {
  required Size size,
  Future<void> Function(WidgetTester tester)? frames,
}) async {
  tester.view.devicePixelRatio = 1.0;
  tester.view.physicalSize = size;
  addTearDown(tester.view.resetDevicePixelRatio);
  addTearDown(tester.view.resetPhysicalSize);
  await tester.pumpWidget(app);
  if (frames != null) {
    await frames(tester);
    return;
  }
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('фон темы: подложка окна и роли поверхности', (
    WidgetTester tester,
  ) async {
    await _pumpGolden(
      tester,
      _goldenApp(
        Scaffold(
          body: Padding(
            padding: EdgeInsets.all(kMetrics.s4),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                for (final String role in const <String>[
                  'bg',
                  'surface',
                  'surface-2',
                  'widget',
                  'accent',
                  'text',
                ])
                  Expanded(
                    child: ColoredBox(color: roleColor(kDefaultThemeId, role)),
                  ),
              ],
            ),
          ),
        ),
      ),
      size: const Size(480, 320),
    );
    await _expectGolden('theme_background');
  });

  testWidgets('одна строка списка', (WidgetTester tester) async {
    final Map<String, Object?> row = <String, Object?>{
      'id': 7,
      'title': 'Клип 7',
      'status': 'downloaded',
      'status_label': 'скачано',
      'media_kind': 'video',
      'media_label': 'видео',
      'channel': 'Канал 1',
      'duration_s': 132,
      'uploaded_at': '2026-10-25T10:00:00+00:00',
      'synced_at': '2026-10-26T08:12:00',
      'size': 1048576,
      'view_count': 1234,
      'like_count': 5,
      'comment_count': 2,
      'platform_tags': <String>['lofi', 'live'],
      'user_rating': 4,
      'watched_at': '2026-10-27T09:00:00',
    };
    await _pumpGolden(
      tester,
      _goldenApp(
        Scaffold(
          body: Align(
            alignment: Alignment.topCenter,
            child: Container(
              width: 1024,
              padding: EdgeInsets.symmetric(horizontal: kMetrics.s4),
              decoration: BoxDecoration(
                color: roleColor(kDefaultThemeId, 'surface'),
                border: Border(
                  bottom: BorderSide(color: roleColor(kDefaultThemeId, 'line')),
                ),
              ),
              child: Builder(
                builder: (BuildContext context) => rowCells(
                  context,
                  themeIdOf(context),
                  row,
                  const <String, Object?>{},
                  0,
                  false,
                  () {},
                  1200,
                ),
              ),
            ),
          ),
        ),
      ),
      size: const Size(1024, 72),
    );
    await _expectGolden('list_row');
  });

  testWidgets('одна плитка', (WidgetTester tester) async {
    final FocusNode play = FocusNode();
    addTearDown(play.dispose);
    final ({double w, double row, double gap}) cfg = kTileSizes['medium']!;
    await _pumpGolden(
      tester,
      _goldenApp(
        Scaffold(
          body: Center(
            child: SizedBox(
              width: cfg.w,
              height: cfg.row,
              child: Builder(
                builder: (BuildContext context) => tileCard(
                  context,
                  themeIdOf(context),
                  <String, Object?>{
                    'id': 3,
                    'title': 'Клип 3',
                    'channel': 'Канал 0',
                    'duration_s': 128,
                    'media_kind': 'video',
                    'status': 'known',
                    'status_label': 'в индексе',
                    'user_rating': 0,
                  },
                  picked: false,
                  bytes: null,
                  awaiting: false,
                  onToggle: () {},
                  onOpen: () {},
                  onPlay: () {},
                  playNode: play,
                ),
              ),
            ),
          ),
        ),
      ),
      size: const Size(320, 300),
    );
    await _expectGolden('tile');
  });

  testWidgets('карточка диалога DialogScaffold', (WidgetTester tester) async {
    await _pumpGolden(
      tester,
      _goldenApp(
        Scaffold(
          body: DialogScaffold(
            title: 'Возрастной контент',
            exitName: 'exit',
            body: (BuildContext context, DialogTrap trap) => <Widget>[
              dialogHint(
                context,
                'Диалог подтверждения: текст читается целиком.',
              ),
              dialogField(context, 'Поле', const TextField()),
            ],
            actions: (BuildContext context, DialogTrap trap) => <Widget>[
              TextButton(onPressed: () {}, child: const Text('Отклонить')),
              FilledButton(onPressed: () {}, child: const Text('Принять')),
            ],
          ),
        ),
      ),
      size: const Size(640, 480),
    );
    await _expectGolden('dialog_scaffold');
  });

  testWidgets('полоса гейта 18+', (WidgetTester tester) async {
    await _pumpGolden(
      tester,
      _goldenApp(
        OmnistashTabs(
          facade: FakeFacade(
            total: 1,
            pages: <List<Map<String, Object?>>>[
              <Map<String, Object?>>[row(0)],
            ],
          ),
          adultShown: true,
          adultConfirmedAt: '',
          onAdultConfirm: () async {},
        ),
      ),
      size: const Size(1000, 600),
      frames: (WidgetTester tester) async {
        // Полоса статуса ходит к poll каждые kPollIntervalMs: pumpAndSettle с
        // периодическим таймером не завершится - снимаем кадры фиксированной
        // длительностью (тот же приём, что test/harness.dart).
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 300));
        await tester.pump(Duration(milliseconds: kPollIntervalMs));
      },
    );
    await _expectGolden('adult_gate_bar');
  });
}
