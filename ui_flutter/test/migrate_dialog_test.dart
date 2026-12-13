import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/library_view.dart' show kDiskNoSelection;
import 'package:omnistash_ui/migrate_dialog.dart';

import 'fake_facade.dart';
import 'harness.dart';

Future<void> selectFirstRow(WidgetTester tester) async {
  await tester.tap(find.descendant(
      of: find.byType(ListView), matching: find.byType(Checkbox)).first);
  await pumpFrames(tester);
}

Future<void> openMigrate(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('library-menu')));
  await tester.pump();
  // Пункт меню по ключу: «Перенести…» есть и в нижней панели выбора, и
  // поиск по тексту нашёл бы два узла.
  await tester.tap(find.byKey(const Key('menu-migrate')));
  await pumpFrames(tester);
}

FakeFacade facadeWith({Map<String, Object?>? state, String? startRefusal,
    List<String>? scopes, List<Map<String, Object?>>? storages}) {
  return FakeFacade(
    total: 1,
    scopes: scopes ?? kFakeBulkScopes,
    pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0)],
    ],
    storages: storages ?? kFakeStorages,
    migrateState: state,
    migrateRefusal: startRefusal,
  );
}

void main() {
  testWidgets('без выделения «Перенести…» называет отказ канона и не открывает '
      'диалог', (tester) async {
    final facade = facadeWith();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openMigrate(tester);

    expect(find.text(kDiskNoSelection), findsOneWidget);
    expect(find.text(kMigrateTitle), findsNothing);
    expect(facade.diskRequests, isEmpty,
        reason: 'диалог без выделения всё равно спросил сервер');
  });

  testWidgets('превью: тело {video_ids, target_storage_id}; смена цели считает '
      'заново', (tester) async {
    final facade = facadeWith(storages: <Map<String, Object?>>[
      storage('main', label: 'Основное'),
      storage('second', label: 'Второе'),
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await selectFirstRow(tester);
    await openMigrate(tester);

    expect(find.text(kMigrateTitle), findsOneWidget);
    expect(facade.diskRequests.first['name'], 'migrate_preview');
    expect(facade.diskRequests.first['request'], <String, Object?>{
      'video_ids': <int>[0], 'target_storage_id': 'main',
    }, reason: 'тело превью не канонное refreshMigratePreview (app.js:2375)');
    expect(find.text(kMigrateFactFiles), findsOneWidget);

    await tester.tap(find.descendant(
        of: find.byType(MigrateDialog),
        matching: find.byType(DropdownButton<String>)));
    await pumpFrames(tester);
    await tester.tap(find.text('Второе').last);
    await pumpFrames(tester);

    final Map<String, Object?> second = facade.diskRequests
        .lastWhere((Map<String, Object?> e) => e['name'] == 'migrate_preview');
    expect(second['request'], <String, Object?>{
      'video_ids': <int>[0], 'target_storage_id': 'second',
    }, reason: 'смена цели не пересчитала превью под новую цель');
  });

  testWidgets('подтверждение §3.8: имя+N, вход на «Отклонить», «Принять» до '
      'галки неактивна, Escape - отказ, галка -> migrate_start', (tester) async {
    final facade = facadeWith();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await selectFirstRow(tester);
    await openMigrate(tester);

    await tester.tap(find.text('${kMigrateStartPrefix}2)'));
    await pumpFrames(tester);
    expect(find.byType(DiskConfirmDialog), findsOneWidget,
        reason: 'разрушительный перенос начался без подтверждения (§3.8)');
    expect(find.textContaining(kMigrateConfirmHead), findsOneWidget);

    final FocusNode decline = tester.widget<OutlinedButton>(
        find.descendant(of: find.byType(DiskConfirmDialog),
            matching: find.byType(OutlinedButton))).focusNode!;
    expect(FocusManager.instance.primaryFocus, decline,
        reason: 'вход подтверждения не на отказ (dialogEnter §3.8)');
    expect(tester.widget<FilledButton>(
        find.descendant(of: find.byType(DiskConfirmDialog),
            matching: find.byType(FilledButton))).onPressed, isNull,
        reason: '«Принять» активна до галки');

    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await pumpFrames(tester);
    expect(find.byType(DiskConfirmDialog), findsNothing);
    expect(facade.diskRequests.any((Map<String, Object?> e) =>
        e['name'] == 'migrate_start'), isFalse,
        reason: 'Escape не отклонил перенос');

    await tester.tap(find.text('${kMigrateStartPrefix}2)'));
    await pumpFrames(tester);
    await tester.tap(find.descendant(of: find.byType(DiskConfirmDialog),
        matching: find.byType(Checkbox)));
    await pumpFrames(tester);
    await tester.tap(find.text(kDiskAcceptLabel));
    await pumpFrames(tester);

    final Map<String, Object?> start = facade.diskRequests
        .lastWhere((Map<String, Object?> e) => e['name'] == 'migrate_start');
    expect(start['request'], <String, Object?>{
      'video_ids': <int>[0], 'target_storage_id': 'main',
    }, reason: 'старт ушёл другой формой, чем превью');
  });

  testWidgets('отказ старта назван, превью и диалог остаются', (tester) async {
    final facade = facadeWith(startRefusal: 'Нечего переносить: мок');
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await selectFirstRow(tester);
    await openMigrate(tester);

    await tester.tap(find.text('${kMigrateStartPrefix}2)'));
    await pumpFrames(tester);
    await tester.tap(find.descendant(of: find.byType(DiskConfirmDialog),
        matching: find.byType(Checkbox)));
    await pumpFrames(tester);
    await tester.tap(find.text(kDiskAcceptLabel));
    await pumpFrames(tester);

    expect(find.text('Нечего переносить: мок'), findsOneWidget);
    expect(find.text(kMigrateFactFiles), findsOneWidget,
        reason: 'отказ старта сбросил превью');
  });

  testWidgets('ход из poll: полоса, объём, остановка', (tester) async {
    final facade = facadeWith(state: <String, Object?>{
      'running': 1, 'done': 1, 'total': 3, 'bytes_done': 1048576,
      'bytes_total': 2097152, 'current': r'D:\Видео\a.mp4', 'summary': null,
      'errors': <Object?>[],
    });
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await selectFirstRow(tester);
    await openMigrate(tester);

    expect(find.textContaining('1 / 3'), findsOneWidget);
    expect(find.text('1 / 3 файл(ов) · 1.0 МиБ из 2.0 МиБ'), findsOneWidget);
    expect(find.text(kMigrateStop), findsOneWidget);

    await tester.tap(find.text(kMigrateStop));
    await pumpFrames(tester);
    expect(facade.diskRequests.any((Map<String, Object?> e) =>
        e['name'] == 'migrate_stop'), isTrue);
    expect(find.textContaining('Остановлено: перенос'), findsOneWidget);
  });

  testWidgets('без права sources старт назван текстом и не отправлен',
      (tester) async {
    final facade = facadeWith(scopes: kFakeScopes);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await selectFirstRow(tester);
    await openMigrate(tester);

    await tester.tap(find.text('${kMigrateStartPrefix}2)'));
    await pumpFrames(tester);

    expect(find.text('право не выдано сервером'), findsOneWidget);
    expect(find.byType(DiskConfirmDialog), findsNothing);
    expect(facade.diskRequests.any((Map<String, Object?> e) =>
        e['name'] == 'migrate_start'), isFalse);
  });
}
