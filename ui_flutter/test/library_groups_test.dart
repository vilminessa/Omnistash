import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/bulk_bar.dart';
import 'package:omnistash_ui/group_headers.dart';
import 'package:omnistash_ui/library_tree.dart';
import 'package:omnistash_ui/library_view.dart';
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
  tester.view.physicalSize = const Size(1920, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

/// Меню действий заголовка группы открыто: [index] - номер заголовка сверху
/// (артист раньше его альбомов). Анимация маршрута меню доводится кадрами -
/// до неё пункты под IgnorePointer и тап мимо.
Future<void> openGroupMenu(WidgetTester tester, {int index = 0}) async {
  await tester.tap(find.byTooltip(kGroupActionsLabel).at(index));
  await tester.pump();
  await tester.pump(const Duration(seconds: 1));
}

/// Пункт меню действий заголовка группы нажат (меню открывается им же).
Future<void> tapGroupMenu(WidgetTester tester, String item,
    {int index = 0}) async {
  await openGroupMenu(tester, index: index);
  await tester.tap(find.text(item));
  await tester.pump();
  await tester.pump(const Duration(seconds: 1));
}

/// Ввод ответа в диалог выбора папки и принятие - тот же путь канона
/// `collectAdd`.
Future<void> acceptCollectionPick(WidgetTester tester, String answer) async {
  await tester.enterText(
      find.descendant(
          of: find.byType(CollectionPickDialog),
          matching: find.byType(TextField)),
      answer);
  await tester.tap(find.descendant(
      of: find.byType(CollectionPickDialog),
      matching: find.text(kCollectPickAccept)));
  await pumpFrames(tester);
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

  testWidgets('недогруженная группа подписана «≥ N», а не полным составом',
      (tester) async {
    // Загружено 2 строки из 10: список не догружен, и группа может быть
    // шире загруженного - число треков честно подписано «≥».
    final facade = FakeFacade(total: 10, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[
        row(0, artist: 'Меломан', album: 'Ромашка'),
        row(1, artist: 'Меломан', album: 'Ромашка'),
      ],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openGroups(tester);

    expect(find.text('${kGroupPartialPrefix}2 трека'), findsNWidgets(2),
        reason: 'артист и альбом выдали загруженное за полный состав');
  });

  testWidgets('заголовок группы держит «выбрать группу» и «В коллекцию…»',
      (tester) async {
    useTallWindow(tester);
    final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0, artist: 'Меломан', album: 'Ромашка')],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openGroups(tester);
    await openGroupMenu(tester);

    expect(find.text(kGroupSelectLabel), findsOneWidget,
        reason: 'на заголовке нет «выбрать группу»');
    expect(find.text(kGroupCollectLabel), findsOneWidget,
        reason: 'на заголовке нет «В коллекцию…»');
  });

  testWidgets('«выбрать группу» читает все страницы, а не загруженную',
      (tester) async {
    useTallWindow(tester);
    // Загружена первая страница, но группа продолжается: выбор идёт по
    // серверным страницам до total, id не угадываются по видимому.
    final facade = FakeFacade(
        total: kPageLimit + 5,
        pages: <List<Map<String, Object?>>>[
          List<Map<String, Object?>>.generate(kPageLimit,
              (int i) => row(i, artist: 'Меломан', album: 'Ромашка')),
          <Map<String, Object?>>[
            for (int i = 0; i < 5; i++)
              row(kPageLimit + i, artist: 'Меломан', album: 'Одуванчик'),
          ],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openGroups(tester);
    await tapGroupMenu(tester, kGroupSelectLabel);
    await pumpFrames(tester);

    expect(find.text('$kSelCountPrefix${kPageLimit + 5}'), findsOneWidget,
        reason: 'выбрана загруженная страница, а не вся группа до total');
  });

  testWidgets('частичная группа: «В коллекцию…» шлёт add_group, id решает сервер',
      (tester) async {
    useTallWindow(tester);
    final facade = FakeFacade(
        total: 5,
        scopes: kFakeBulkScopes,
        collections: <Map<String, Object?>>[
          collection('4', 'Папка А', total: 7),
        ],
        // Сервер нашёл 5 строк группы, хотя окно загрузило 2.
        groupIds: <int>[0, 1, 2, 3, 4],
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[
            row(0, artist: 'Меломан', album: 'Ромашка'),
            row(1, artist: 'Меломан', album: 'Ромашка'),
          ],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openGroups(tester);
    await tapGroupMenu(tester, kGroupCollectLabel);
    await pumpFrames(tester);
    await acceptCollectionPick(tester, '1');

    final Map<String, Object?> request =
        facade.collectionRequests.last['request'] as Map<String, Object?>;
    expect(facade.collectionRequests.last['name'], 'collection_edit');
    expect(request['id'], 4);
    expect(request.containsKey('add'), isFalse,
        reason: 'окно отправило загруженные id вместо серверного резолва');
    expect(request['add_group'],
        <String, Object?>{'level': 'artist', 'artist': 'Меломан', 'album': null},
        reason: 'группа не передана серверу сырыми метками (без подписи '
            '«без тегов»)');
    final Map<String, Object?> list = request['list'] as Map<String, Object?>;
    expect(list['scope'], <String, Object?>{'type': 'pool'},
        reason: 'резолв группы потерял область списка');
    expect(list['exclude_adult'], true,
        reason: 'группа собрана без гейта 18+ общего списка');
    expect(find.text('Добавлено в папку: 5${kFromPrefix}5$kGroupRowsSuffix'),
        findsOneWidget,
        reason: 'сводка не назвала, сколько строк было в группе');
  });

  testWidgets('«В коллекцию…» группы без права sources назван отказом',
      (tester) async {
    useTallWindow(tester);
    // Права по умолчанию: read+watch+queue - sources не выдан.
    final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0, artist: 'Меломан')],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openGroups(tester);
    await tapGroupMenu(tester, kGroupCollectLabel);
    await pumpFrames(tester);

    expect(facade.collectionRequests, isEmpty,
        reason: 'цель ушла без подписанного sources');
    expect(find.textContaining(kScopeDeniedText), findsOneWidget,
        reason: 'отказ по праву не назван текстом i18n');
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
