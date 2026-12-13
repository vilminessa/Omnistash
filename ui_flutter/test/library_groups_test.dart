import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/group_headers.dart';
import 'package:omnistash_ui/tiles.dart';

import 'fake_facade.dart';
import 'harness.dart';

/// Включить группировку «Артист → Альбом» переключателем строки фильтров.
Future<void> openGroups(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('group-toggle')));
  await tester.pump();
}

/// Высокое окно: сгруппированный список длиннее обычного (заголовки групп
/// между строками), и виртуализированный ListView строит только видимое.
void useTallWindow(WidgetTester tester) {
  tester.view.physicalSize = const Size(1400, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

void main() {
  testWidgets('группы «Артист → Альбом» строятся по меткам строк',
      (tester) async {
    useTallWindow(tester);
    final facade = FakeFacade(total: 3, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[
        row(0, artist: 'Меломан', album: 'Ромашка', track: '2'),
        row(1, artist: 'Меломан', album: 'Ромашка', track: '1'),
        row(2, artist: 'Меломан', album: 'Одуванчик', track: '1'),
      ],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openGroups(tester);

    expect(find.text('Меломан'), findsOneWidget,
        reason: 'заголовок артиста не назван');
    expect(find.text('→ Ромашка'), findsOneWidget,
        reason: 'альбом не подписан стрелкой под артистом');
    expect(find.text('→ Одуванчик'), findsOneWidget);
    expect(find.text('3 трека'), findsOneWidget,
        reason: 'артист не считает треки всех своих альбомов');
    expect(find.text('2 трека'), findsOneWidget,
        reason: 'альбом не считает свои треки');
    expect(find.text('1 трек'), findsOneWidget,
        reason: 'единственный трек не склоняется как «1 трек»');
    // Порядок внутри альбома - номер трека, а не порядок строк сервера.
    expect(tester.getTopLeft(find.text('Клип 1')).dy,
        lessThan(tester.getTopLeft(find.text('Клип 0')).dy),
        reason: 'треки не упорядочены номером');
  });

  testWidgets('заголовок группы сворачивает и возвращает треки',
      (tester) async {
    final facade = FakeFacade(total: 2, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[
        row(0, artist: 'Меломан', album: 'Ромашка'),
        row(1, artist: 'Меломан', album: 'Ромашка'),
      ],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openGroups(tester);

    await tester.tap(find.text('Меломан'));
    await tester.pump();
    expect(find.text('Клип 0'), findsNothing,
        reason: 'свёрнутый артист оставил треки видимыми');
    expect(find.text('→ Ромашка'), findsNothing);
    expect(find.text('2 трека'), findsOneWidget,
        reason: 'счётчик заголовка не пережил сворачивание');

    await tester.tap(find.text('Меломан'));
    await tester.pump();
    expect(find.text('Клип 0'), findsOneWidget,
        reason: 'разворот не вернул треки');
  });

  testWidgets('строка без меток названа «без тегов», а не выдуманным артистом',
      (tester) async {
    final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0, mediaKind: 'audio')],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openGroups(tester);

    expect(find.text(kGroupNoTags), findsOneWidget);
    expect(find.text('$kGroupAlbumArrow$kGroupNoAlbum'), findsOneWidget);
    expect(find.text('1 трек'), findsNWidgets(2),
        reason: 'артист и альбом одной строки считают по одному треку');
  });

  testWidgets('подпись объёма честна: показано X из Y', (tester) async {
    final facade = FakeFacade(total: 10, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[
        row(0, artist: 'Меломан', album: 'Ромашка'),
        row(1, artist: 'Меломан', album: 'Ромашка'),
      ],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openGroups(tester);

    expect(
        find.text('${kGroupLoadedPrefix}2$kGroupLoadedMiddle'
            '10$kGroupLoadedSuffix'),
        findsOneWidget,
        reason: 'подпись выдала загруженный объём за полный состав групп');
  });

  testWidgets('группировка - презентация: список не перезапрашивается',
      (tester) async {
    final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0, artist: 'Меломан', album: 'Ромашка')],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openGroups(tester);

    expect(facade.listRequests.length, 1,
        reason: 'группировка сходила на сервер - это презентация строк');
    expect(facade.listRequests.single.keys, isNot(contains('group_by')),
        reason: 'клиент шлёт аргумент, которого сервер не читает');
    // В плитке заголовков групп нет - переключатель скрыт.
    await tester.tap(find.text(kViewGridLabel));
    await tester.pump();
    expect(find.byKey(const Key('group-toggle')), findsNothing);
  });
}
