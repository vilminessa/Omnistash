import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/dedupe_dialog.dart';
import 'package:omnistash_ui/migrate_dialog.dart';

import 'fake_facade.dart';
import 'harness.dart';

Map<String, Object?> duplicatesFixture() => <String, Object?>{
      'groups': <Map<String, Object?>>[
        <String, Object?>{
          'video_id': 7, 'key': 'k7', 'title': 'Клип 7', 'copies': 2,
          'bytes': 2097152,
          'files': <Map<String, Object?>>[
            <String, Object?>{
              'id': 70, 'path': r'D:\Видео\a.mp4', 'size': 1048576,
              'storage': 'Основное',
            },
            <String, Object?>{
              'id': 71, 'path': r'D:\Копии\a.mp4', 'size': 1048576,
              'storage': 'Второе',
            },
          ],
        },
      ],
      'count': 1,
      'files': 2,
    };

Map<String, Object?> idleVerify() => <String, Object?>{
      'running': 0, 'done': 0, 'total': 0, 'current': '', 'checked': 0,
      'filled': 0, 'broken': <Object?>[], 'broken_total': 0,
      'missing': <Object?>[], 'missing_total': 0, 'summary': null,
      'error': null,
    };

Future<void> openDedupe(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('library-menu')));
  await tester.pump();
  await tester.tap(find.text(kDedupeToolbarLabel));
  await pumpFrames(tester);
}

Finder inDedupe(Finder matching) =>
    find.descendant(of: find.byType(DedupeDialog), matching: matching);

FakeFacade facadeWith({Map<String, Object?>? duplicates,
    Map<String, Object?>? verify, Map<String, Object?>? scan,
    String? dedupeRefusal, String? verifyRefusal}) {
  return FakeFacade(
    total: 0,
    scopes: kFakeBulkScopes,
    duplicatesState: duplicates,
    verifyState: verify,
    scanState: scan,
    dedupeRefusal: dedupeRefusal,
    verifyRefusal: verifyRefusal,
  );
}

void main() {
  testWidgets('группы копий: выбор копии -> подтверждение §3.8 с N -> '
      'dedupe_resolve {video_id, keep_file_id}', (tester) async {
    final facade = facadeWith(duplicates: duplicatesFixture(),
        verify: idleVerify());
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openDedupe(tester);

    expect(find.textContaining(kDedupeGroupsPrefix), findsOneWidget);
    expect(find.text(r'D:\Копии\a.mp4'), findsOneWidget);

    await tester.tap(find.text(r'D:\Копии\a.mp4'));
    await pumpFrames(tester);
    await tester.tap(find.text(kDedupeKeepSelected));
    await pumpFrames(tester);

    expect(find.byType(DiskConfirmDialog), findsOneWidget,
        reason: 'удаление копий началось без подтверждения (§3.8)');
    expect(find.textContaining('${kDedupeConfirmCountPrefix}1'), findsOneWidget,
        reason: 'подтверждение не называет N удаляемых файлов');
    expect(tester.widget<FilledButton>(
        find.descendant(of: find.byType(DiskConfirmDialog),
            matching: find.byType(FilledButton))).onPressed, isNull,
        reason: '«Принять» активна до галки');
    await tester.tap(find.descendant(of: find.byType(DiskConfirmDialog),
        matching: find.byType(Checkbox)));
    await pumpFrames(tester);
    await tester.tap(find.text(kDiskAcceptLabel));
    await pumpFrames(tester);

    final Map<String, Object?> resolve = facade.diskRequests.lastWhere(
        (Map<String, Object?> e) => e['name'] == 'dedupe_resolve');
    expect(resolve['request'], <String, Object?>{
      'video_id': 7, 'keep_file_id': 71,
    }, reason: 'тело не канонное bindDedupe (app.js:2792-2794)');
  });

  testWidgets('отказ разбора назван, группа остаётся', (tester) async {
    final facade = facadeWith(duplicates: duplicatesFixture(),
        verify: idleVerify(),
        dedupeRefusal: 'Не удалось удалить копию: мок');
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openDedupe(tester);

    await tester.tap(find.text(kDedupeKeepSelected));
    await pumpFrames(tester);
    await tester.tap(find.descendant(of: find.byType(DiskConfirmDialog),
        matching: find.byType(Checkbox)));
    await pumpFrames(tester);
    await tester.tap(find.text(kDiskAcceptLabel));
    await pumpFrames(tester);

    expect(find.text('Не удалось удалить копию: мок'), findsOneWidget);
    expect(find.text(r'D:\Копии\a.mp4'), findsOneWidget,
        reason: 'отказ снял группу: состояние изменилось отказом');
  });

  testWidgets('возможный переезд: «Переехал» -> {video_id, keep_path}', (tester) async {
    final facade = facadeWith(scan: <String, Object?>{
      'running': false, 'move_count': 1, 'dup_count': 0,
      'possible_moves': <Map<String, Object?>>[
        <String, Object?>{
          'path': r'D:\Новое\a.mp4', 'video_id': 5, 'title': 'Клип 5',
          'from': r'D:\Старое',
        },
      ],
    });
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openDedupe(tester);

    expect(find.text('${kDedupeMovesPrefix}1)'), findsOneWidget);
    await tester.tap(find.text(kDedupeMoveKeep));
    await pumpFrames(tester);

    final Map<String, Object?> resolve = facade.diskRequests.lastWhere(
        (Map<String, Object?> e) => e['name'] == 'dedupe_resolve');
    expect(resolve['request'], <String, Object?>{
      'video_id': 5, 'keep_path': r'D:\Новое\a.mp4',
    }, reason: 'тело не канонное (app.js:2758-2759)');
    expect(find.textContaining(kDedupeKeptPrefix), findsOneWidget);
  });

  testWidgets('возможный переезд: «Это копия» скрывает строку, диск не тронут',
      (tester) async {
    final facade = facadeWith(scan: <String, Object?>{
      'running': false, 'move_count': 1, 'dup_count': 0,
      'possible_moves': <Map<String, Object?>>[
        <String, Object?>{
          'path': r'D:\Новое\a.mp4', 'video_id': 5, 'title': 'Клип 5',
          'from': r'D:\Старое',
        },
      ],
    });
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openDedupe(tester);

    await tester.tap(find.text(kDedupeMoveCopy));
    await pumpFrames(tester);

    expect(find.text(r'D:\Новое\a.mp4'), findsNothing);
    expect(find.text(kDedupeCopyToast), findsOneWidget);
    expect(facade.diskRequests.any((Map<String, Object?> e) =>
        e['name'] == 'dedupe_resolve'), isFalse);
  });

  testWidgets('проверка целостности: verify_start той же формой, ход из poll, '
      'остановка', (tester) async {
    final facade = facadeWith(verify: idleVerify());
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openDedupe(tester);

    await tester.tap(inDedupe(find.text(kVerifyButton)));
    await pumpFrames(tester);

    final Map<String, Object?> start = facade.diskRequests.lastWhere(
        (Map<String, Object?> e) => e['name'] == 'verify_start');
    expect(start['request'], <String, Object?>{
      'scope': <String, Object?>{'type': 'pool'},
    }, reason: 'verify_start ушёл не формой repackRequest (app.js:7375)');
    expect(find.textContaining('Проверка 0 / 3'), findsOneWidget);

    await tester.tap(inDedupe(find.text(kVerifyStopLabel)));
    await pumpFrames(tester);
    expect(facade.diskRequests.any((Map<String, Object?> e) =>
        e['name'] == 'verify_stop'), isTrue);
  });

  testWidgets('ремонт битых: сводка сервера, N, repair_broken под queue',
      (tester) async {
    final facade = facadeWith(verify: <String, Object?>{
      ...idleVerify(),
      'summary': 'Проверено 1 из 1 · битых 1 · без хеша 0 · нет файла 0',
      'broken': <Map<String, Object?>>[
        <String, Object?>{
          'video_id': 3, 'file_id': 30, 'path': r'D:\a.mp4',
          'title': 'Клип 3',
        },
      ],
      'broken_total': 1,
    });
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openDedupe(tester);

    expect(find.textContaining('битых 1'), findsOneWidget);
    await tester.tap(inDedupe(find.text('${kVerifyRepairPrefix}1$kVerifyRepairSuffix')));
    await pumpFrames(tester);

    expect(facade.diskRequests.any((Map<String, Object?> e) =>
        e['name'] == 'repair_broken'), isTrue);
    expect(find.text('${kVerifyQueuedPrefix}1'), findsOneWidget);
  });

  testWidgets('пустой прочитанный список назван канонным «копий не найдено»',
      (tester) async {
    final facade = facadeWith();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openDedupe(tester);

    expect(find.text(kDedupeEmpty), findsOneWidget);
  });

  testWidgets('ответ без groups - непрочитанное, а не «копий нет»', (tester) async {
    final facade = facadeWith(duplicates: <String, Object?>{});
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openDedupe(tester);

    expect(find.text(kDuplicatesNoField), findsOneWidget);
    expect(find.text(kDedupeEmpty), findsNothing,
        reason: 'молчание сервера выдано за пустой список (§8)');
  });

  testWidgets('ход проверки не прочитан: подпись называет источник',
      (tester) async {
    final facade = facadeWith();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openDedupe(tester);

    expect(find.text(kVerifyPendingState), findsOneWidget);
  });
}
