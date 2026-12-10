/// Дерево библиотеки и панель папки (W6): виджет-тесты на снимок poll.tree,
/// выбор области и четыре операции папки (collection_create/rename/delete/
/// edit). Формы запросов сверяются с каноном app.js и app/api/library.py, а не
/// «по ощущению»: FakeFacade пишет проводку.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/bulk_bar.dart' show kAcceptLabel;
import 'package:omnistash_ui/library_tree.dart';

import 'fake_facade.dart';
import 'harness.dart';

/// Снимок repo.tree той же формы, что отдаёт сервер (app/repo.py: tree):
/// пул со счётчиком, канал, плейлист, папка и медиатека.
Map<String, Object?> treeFixture() => <String, Object?>{
  'pool': <String, Object?>{'total': 12},
  'channels': <Map<String, Object?>>[
    <String, Object?>{
      'id': 2, 'title': 'Канал А', 'total': 5, 'downloaded': 3,
    },
  ],
  'playlists': <Map<String, Object?>>[
    <String, Object?>{
      'id': 3, 'title': 'Плейлист Б', 'total': 4, 'downloaded': 4,
    },
  ],
  'collections': <Map<String, Object?>>[
    collection('4', 'Папка А', total: 7),
  ],
  'libraries': <Map<String, Object?>>[
    <String, Object?>{
      'id': 5, 'name': 'Медиатека В', 'preset': 'mixed', 'count': 9,
    },
  ],
};

Future<void> pumpLibrary(WidgetTester tester, FakeFacade facade) async {
  await tester.pumpWidget(OmnistashApp(facade: facade));
  await pumpFrames(tester);
}

/// Тап по цели в прокручиваемой шапке: дерево и панель папки живут в верхней
/// полосе (она прокручивается, когда окно ниже), поэтому цель сначала
/// показывается, как её показал бы человек.
Future<void> tapVisible(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pump();
  await tester.tap(finder);
  await pumpFrames(tester);
}

Future<void> openCollection(WidgetTester tester) async {
  await tapVisible(tester, find.text('Папка А'));
}

void main() {
  testWidgets('дерево рисует области poll.tree со счётчиками канона',
      (tester) async {
    final handle = tester.ensureSemantics();
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);

    for (final String group in <String>[
      kTreePoolLabel, kTreeChannelsLabel, kTreePlaylistsLabel,
      kTreeCollectionsLabel, kTreeLibrariesLabel,
    ]) {
      expect(find.text(group), findsOneWidget,
          reason: 'группа дерева «$group» не нарисована');
    }
    expect(find.bySemanticsLabel('Пул, 12'), findsOneWidget,
        reason: 'счётчик пула не прочитан из tree.pool.total');
    expect(find.bySemanticsLabel('Канал А, 3/5'), findsOneWidget,
        reason: 'канал назван без скачано/всего (канон item: done/total)');
    expect(find.bySemanticsLabel('Плейлист Б, 4'), findsOneWidget,
        reason: 'у плейлиста done == total - одна подпись, как канон');
    expect(find.bySemanticsLabel('Папка А, 7'), findsOneWidget,
        reason: 'счётчик папки не из collection_list total');
    expect(find.bySemanticsLabel('Медиатека В, 9'), findsOneWidget,
        reason: 'счётчик медиатеки не из libraries_list total');
    handle.dispose();
  });

  testWidgets('непрочитанное дерево названо, а не пустыми группами',
      (tester) async {
    final facade = FakeFacade(total: 0);
    await pumpLibrary(tester, facade);

    expect(find.text(kTreeUnread), findsOneWidget,
        reason: 'молчание poll не названо - пустое дерево выглядело бы пустой библиотекой');
    expect(find.text(kTreeNoChannels), findsNothing,
        reason: 'непрочитанное выдано за «нет каналов» (§8)');
  });

  testWidgets('пустые группы названы подписями канона', (tester) async {
    final facade = FakeFacade(total: 0, tree: <String, Object?>{
      'pool': <String, Object?>{'total': 0},
      'channels': <Object?>[],
      'playlists': <Object?>[],
      'collections': <Object?>[],
      'libraries': <Object?>[],
    });
    await pumpLibrary(tester, facade);

    expect(find.text(kTreeNoChannels), findsOneWidget);
    expect(find.text(kTreeNoPlaylists), findsOneWidget);
    expect(find.text(kTreeNoCollections), findsOneWidget);
    expect(find.text(kTreeNoLibraries), findsOneWidget);
  });

  testWidgets('поле группы, которого нет в снимке, названо непрочитанным',
      (tester) async {
    final facade = FakeFacade(total: 0, tree: <String, Object?>{
      'pool': <String, Object?>{'total': 1},
      // остальные поля не пришли - ответ неполный.
    });
    await pumpLibrary(tester, facade);

    expect(find.text('${kTreeFieldUnreadPrefix}channels'), findsOneWidget);
    expect(find.text(kTreeNoChannels), findsNothing,
        reason: 'отсутствующее поле выдано за пустой список (§8)');
  });

  testWidgets('выбор узла отдаёт область в list_videos', (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);

    expect(facade.scopeRequests.first, <String, Object?>{'type': 'pool'},
        reason: 'первый запрос списка не подписан областью пула');

    await tapVisible(tester, find.text('Канал А'));
    expect(facade.scopeRequests.last,
        <String, Object?>{'type': 'channel', 'id': 2},
        reason: 'выбор канала не изменил scope list_videos');

    await tapVisible(tester, find.text('Медиатека В'));
    expect(facade.scopeRequests.last,
        <String, Object?>{'type': 'library', 'id': 5},
        reason: 'выбор медиатеки не изменил scope list_videos');
  });

  testWidgets('выбор папки показывает панель с именем и N связей',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);

    expect(find.text(kCollectionAddSelected), findsNothing,
        reason: 'панель папки видна вне области коллекции (канон hidden)');

    await openCollection(tester);

    expect(find.text('Папка «Папка А» · 7 строк'), findsOneWidget,
        reason: 'заголовок панели не повторяет updateCollectionBar канона');
    expect(facade.scopeRequests.last,
        <String, Object?>{'type': 'collection', 'id': 4},
        reason: 'выбор папки не изменил scope list_videos');
  });

  testWidgets('создание папки шлёт collection_create и открывает её',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 0);
    await pumpLibrary(tester, facade);

    await tapVisible(tester, find.byTooltip(kCollectionCreateTip));
    await tester.enterText(find.byType(TextField), 'Новая папка');
    await tester.tap(find.text(kCollectionCreateAccept));
    await pumpFrames(tester);

    expect(facade.collectionRequests.single['name'], 'collection_create');
    expect(facade.collectionRequests.single['request'],
        <String, Object?>{'name': 'Новая папка'},
        reason: 'тело collection_create не {name} (app/api/library.py)');
    expect(find.text('Новая папка'), findsOneWidget,
        reason: 'дерево не перечитано после создания папки');
    expect(facade.scopeRequests.last,
        <String, Object?>{'type': 'collection', 'id': 5},
        reason: 'новая папка не открыта (канон ставит scope на созданную)');
  });

  testWidgets('переименование шлёт collection_rename с id и именем',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 0);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionRenameLabel));
    await tester.enterText(find.byType(TextField), 'Папка Б');
    await tester.tap(find.text(kCollectionRenameAccept));
    await pumpFrames(tester);

    expect(facade.collectionRequests.single['name'], 'collection_rename');
    expect(facade.collectionRequests.single['request'],
        <String, Object?>{'id': 4, 'name': 'Папка Б'},
        reason: 'тело collection_rename не {id, name} (app/api/library.py)');
    expect(find.text('Папка Б'), findsOneWidget,
        reason: 'имя папки не обновилось в дереве после переименования');
  });

  testWidgets('удаление папки спрашивает N и шлёт collection_delete после галки',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 0);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionDeleteLabel));
    expect(find.text('Удалить папку «Папка А»?'), findsOneWidget,
        reason: 'диалог не называет папку');
    expect(find.textContaining('Убираются только связи папки (7 строк)'),
        findsOneWidget,
        reason: 'диалог не называет N связей (§3.7)');
    final FilledButton accept = tester.widget<FilledButton>(
        find.widgetWithText(FilledButton, kAcceptLabel));
    expect(accept.onPressed, isNull,
        reason: '«Принять» активна до галки - удаление прошло бы по Enter');

    await tester.tap(find.descendant(
        of: find.byType(CollectionDeleteDialog),
        matching: find.byType(Checkbox)));
    await pumpFrames(tester);
    await tester.tap(find.text(kAcceptLabel));
    await pumpFrames(tester);

    expect(facade.collectionRequests.single['name'], 'collection_delete');
    expect(facade.collectionRequests.single['request'],
        <String, Object?>{'id': 4},
        reason: 'тело collection_delete не {id} (app/api/library.py)');
    expect(facade.scopeRequests.last, <String, Object?>{'type': 'pool'},
        reason: 'после удаления папки область не вернулась в пул (канон)');
  });

  testWidgets('добавление выбранных шлёт collection_edit add', (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 2,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0), row(1)],
        ]);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await pumpFrames(tester);
    await tapVisible(tester, find.text(kCollectionAddSelected));

    expect(facade.collectionRequests.single['name'], 'collection_edit');
    expect(facade.collectionRequests.single['request'],
        <String, Object?>{'id': 4, 'add': <int>[0]},
        reason: 'тело collection_edit add не {id, add:[id строки]}');
  });

  testWidgets('убрать из папки шлёт collection_edit remove', (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 1,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await pumpFrames(tester);
    await tapVisible(tester, find.text(kCollectionRemoveLabel));

    expect(facade.collectionRequests.single['request'],
        <String, Object?>{'id': 4, 'remove': <int>[0]},
        reason: 'тело collection_edit remove не {id, remove:[id строки]}');
  });

  testWidgets('без выбранных строк папка называет причину, а не молчит',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 0);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionAddSelected));

    expect(facade.collectionRequests, isEmpty,
        reason: 'пустой выбор ушёл на сервер');
    expect(find.text(kCollectionNoSelection), findsOneWidget,
        reason: 'канон молчал на пустом выборе - здесь причина названа (§8)');
  });

  testWidgets('отказ сервера показан его текстом', (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 0,
        collectionRefusal: 'коллекция «Папка А» уже есть');
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionRenameLabel));
    await tester.enterText(find.byType(TextField), 'Папка А');
    await tester.tap(find.text(kCollectionRenameAccept));
    await pumpFrames(tester);

    expect(find.text('коллекция «Папка А» уже есть'), findsOneWidget,
        reason: 'отказ сервера не назван его текстом (клиент не угадывает)');
  });

  testWidgets('без права sources цель не уходит и отказ назван', (tester) async {
    // Права по умолчанию: read+watch+queue - sources не выдан.
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);

    await tester.tap(find.byTooltip(kCollectionCreateTip));
    await pumpFrames(tester);

    expect(facade.collectionRequests, isEmpty,
        reason: 'без права sources цель ушла на сервер');
    expect(find.textContaining(kScopeDeniedText), findsOneWidget,
        reason: 'отказ по праву не назван текстом i18n http.scope');
  });
}
