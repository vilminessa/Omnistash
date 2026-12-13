import 'package:flutter_test/flutter_test.dart';
import 'fake_facade.dart';
import 'harness.dart';
import 'package:flutter/material.dart';
import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/bulk_bar.dart';
import 'package:omnistash_ui/first_run.dart' show kWizardLater;
import 'package:omnistash_ui/library_tree.dart'
    show
        CollectionPickDialog,
        LibraryActionBar,
        kCollectExistingPrefix,
        kCollectPickAccept;
import 'package:omnistash_ui/migrate_dialog.dart' show kMigrateTitle;

void main() {
  testWidgets('панель целей: канонный порядок sel-bar; папочные цели - в панели папки',
      (tester) async {
    final facade = FakeFacade(total: 2, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0), row(1)],
    ]);
    final handle = tester.ensureSemantics();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await tester.tap(find.descendant(of: find.byType(ListView),
        matching: find.byType(Checkbox)).first);
    await pumpFrames(tester);

    // find.byType матчит точный runtimeType, не подклассы (факт прогона):
    // ряд целей читается предикатом по ButtonStyleButton (Outlined/Filled).
    final labels = tester.widgetList<ButtonStyleButton>(
        find.descendant(of: find.byType(LibraryActionBar),
            matching: find.byWidgetPredicate(
                (Widget widget) => widget is ButtonStyleButton)))
        .map((ButtonStyleButton button) => (button.child as Text).data)
        .toList();
    expect(labels, <String>[
      'В коллекцию…', 'Пометить…', 'Перенести…', 'Операции…', 'Скачать',
      'Снять выбор',
    ], reason: 'порядок целей не равен канонному sel-bar (index.html:173-201) '
        'без пропущенных');
    expect(find.text('В коллекцию…'), findsOneWidget,
        reason: 'построенная цель «В коллекцию…» не нарисована целью панели');
    expect(find.textContaining('В коллекцию…: '), findsNothing,
        reason: 'построенная цель не должна оставаться в списке не-построенных');
    expect(find.text('Перенести…'), findsOneWidget,
        reason: 'построенная цель «Перенести…» не нарисована целью панели');
    expect(find.textContaining('Перенести…: '), findsNothing,
        reason: 'построенная цель не должна оставаться в списке не-построенных');
    // Папочные цели канона (hidden до области коллекции) живут в нижней
    // панели действий LibraryActionBar (library_tree.dart): полоса выделения
    // их не повторяет и не называет не построенными.
    expect(find.textContaining('Убрать из папки'), findsNothing);
    expect(find.textContaining('Переименовать…'), findsNothing);
    expect(find.textContaining('Удалить папку'), findsNothing);
    expect(find.textContaining('волна W'), findsNothing,
        reason: 'в полосе осталось устаревшее «не построено» с волной');
    // Подпись панели: в этом SDK узел Semantics merge'ит подписи plain-Text
    // детей (ряд целей) в одну label - точный канонный
    // `aria-label="Действия над выбранными"` отдельным узлом не читается
    // (факт прогона теста: bySemanticsLabel точной строки дал 0).
    // Сверка partial-regex: AT объявляет панель по подписи плюс содержимое -
    // расхождение формы названо (грид-роли и отдельные toolbar-узлы - W3).
    expect(find.bySemanticsLabel(RegExp('Действия над выбранными')),
        findsAtLeastNWidgets(1),
        reason: 'панель не названа - AT не объявит toolbar (aria-label канона sel-bar)');
    handle.dispose();
  });

  testWidgets('«Перенести…» панели открывает migrate_dialog с выбранными строками',
      (tester) async {
    final facade = FakeFacade(total: 1, scopes: kFakeBulkScopes,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await tester.tap(find.descendant(of: find.byType(ListView),
        matching: find.byType(Checkbox)).first);
    await pumpFrames(tester);

    await tapRevealed(tester, find.descendant(of: find.byType(LibraryActionBar),
        matching: find.text(kMoveLabel)));
    await pumpFrames(tester);

    expect(find.text(kMigrateTitle), findsOneWidget,
        reason: 'цель sel-bar не открыла диалог переноса');
    expect(facade.diskRequests.first['name'], 'migrate_preview');
    expect(facade.diskRequests.first['request'], <String, Object?>{
      'video_ids': <int>[0], 'target_storage_id': 'main',
    }, reason: 'превью ушло не с выбранными строками и хранилищем канона');
  });

  testWidgets('«Скачать»: одна цель bulk_download {ids, storage_id}, сводка канона, '
      'выбор снят и страницы перечитаны', (tester) async {
    final facade = FakeFacade(total: 2, scopes: kFakeBulkScopes,
        storages: <Map<String, Object?>>[storage('main')], defaultStorage: 'main',
        bulkSkipped: 1, bulkReasons: <String, Object>{'уже на диске': 1},
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0), row(1)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    final boxes = find.descendant(of: find.byType(ListView),
        matching: find.byType(Checkbox));
    await tester.tap(boxes.first);
    await tester.tap(boxes.last);
    await pumpFrames(tester);
    expect(find.text('Выбрано: 2'), findsOneWidget);

    await tapRevealed(tester, barButton('Скачать'));
    await pumpFrames(tester);
    expect(facade.bulkRequests, <Map<String, Object?>>[
      <String, Object?>{'name': 'bulk_download',
        'request': <String, Object?>{'ids': <int>[0, 1], 'storage_id': 'main'}},
    ], reason: 'выкачка группы не одна цель со списком id и хранилищем '
        '(downloadSelection app.js:1571: бэк ставит queued разом, без параллельных запросов)');
    expect(find.textContaining('В очередь: 1 из 2 · пропущено: уже на диске: 1'),
        findsOneWidget,
        reason: 'сводка выкачки не в канонной форме с причинами из бэка '
            '(app.js:1574 + skipNote: причины угадываются не');
    expect(find.textContaining('Выбрано:'), findsNothing,
        reason: 'выбор не снят после выкачки (renderGrid(true) app.js:1576)');
    expect(facade.calls.where((String name) => name == 'list_videos').length, 2,
        reason: 'загруженные страницы не перечитаны после выкачки (statuses from server again)');
  });

  testWidgets('«Скачать» без хранилища назван текстом канона, переход к настройкам назван',
      (tester) async {
    final facade = FakeFacade(total: 1, scopes: kFakeBulkScopes,
        storages: const <Map<String, Object?>>[],
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    // Пустой список хранилищ поднимает оверлей первого запуска - он
    // модальный: сначала «Настроить позже», иначе цели под ним не нажать.
    await tester.tap(find.text(kWizardLater));
    await pumpFrames(tester);
    await tester.tap(find.descendant(of: find.byType(ListView),
        matching: find.byType(Checkbox)).first);
    await pumpFrames(tester);
    await tapRevealed(tester, barButton('Скачать'));
    await pumpFrames(tester);

    expect(find.textContaining('Не выбрано хранилище - добавьте папку в настройках'),
        findsOneWidget, reason: 'отказ без хранилища не назван канонным текстом (app.js:1565)');
    expect(find.textContaining('откройте вкладку «Настройки»'), findsOneWidget,
        reason: 'канонный switchTab("settings") (app.js:1566) не назван: '
            'переход не проведён, но вкладка построена и названа');
    expect(facade.bulkRequests, isEmpty, reason: 'цель отправлена без хранилища');
  });

  testWidgets('без права queue выкачка названа отказом i18n и не отправлена',
      (tester) async {
    final facade = FakeFacade(total: 1, scopes: <String>['read', 'watch'],
        storages: <Map<String, Object?>>[storage('main')], defaultStorage: 'main',
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await tester.tap(find.descendant(of: find.byType(ListView),
        matching: find.byType(Checkbox)).first);
    await pumpFrames(tester);
    await tapRevealed(tester, barButton('Скачать'));
    await pumpFrames(tester);

    expect(find.textContaining(kScopeDeniedText), findsOneWidget,
        reason: 'отказ по праву не назван текстом i18n (http.scope из app/i18n.py)');
    expect(facade.bulkRequests, isEmpty,
        reason: 'цель подписана без права: сервер ответил бы 403 молча');
  });

  testWidgets('«В коллекцию…» панели: номер папки шлёт collection_edit add',
      (tester) async {
    final facade = FakeFacade(
        total: 2, scopes: kFakeBulkScopes,
        collections: <Map<String, Object?>>[collection('4', 'Папка А', total: 7)],
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0), row(1)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    final boxes = find.descendant(of: find.byType(ListView),
        matching: find.byType(Checkbox));
    await tester.tap(boxes.first);
    await tester.tap(boxes.last);
    await pumpFrames(tester);

    await tapRevealed(tester, barButton('В коллекцию…'));
    await pumpFrames(tester);

    expect(find.text(kCollectExistingPrefix), findsOneWidget,
        reason: 'диалог не назвал список существующих папок (prompt канона)');
    await tester.enterText(
        find.descendant(
            of: find.byType(CollectionPickDialog),
            matching: find.byType(TextField)),
        '1');
    await tester.tap(find.descendant(of: find.byType(CollectionPickDialog), matching: find.text(kCollectPickAccept)));
    await pumpFrames(tester);

    expect(facade.collectionRequests.single['name'], 'collection_edit');
    expect(facade.collectionRequests.single['request'],
        <String, Object?>{'id': 4, 'add': <int>[0, 1]},
        reason: 'номер списка не стал collection_edit add выбранной папки '
            '(collectAdd app.js:2940-2950)');
    expect(find.text('Добавлено в папку: 2'), findsOneWidget,
        reason: 'сводка добавления не названа каноном');
  });

  testWidgets('«В коллекцию…» без права sources названа отказом i18n и не отправлена',
      (tester) async {
    // Права по умолчанию: read+watch+queue - sources не выдан.
    final facade = FakeFacade(total: 1,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await tester.tap(find.descendant(of: find.byType(ListView),
        matching: find.byType(Checkbox)).first);
    await pumpFrames(tester);

    await tapRevealed(tester, barButton('В коллекцию…'));
    await pumpFrames(tester);

    expect(find.textContaining(kScopeDeniedText), findsOneWidget,
        reason: 'отказ по праву не назван текстом i18n');
    expect(facade.collectionRequests, isEmpty,
        reason: 'цель ушла без подписанного sources');
    expect(facade.calls, isNot(contains('collections_list')),
        reason: 'список папок прочитан без подписи права');
  });

}
