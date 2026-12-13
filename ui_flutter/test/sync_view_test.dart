/// Вкладка «Синхронизация» (W6): источники, расписание, ход синка, итог и
/// журнал запусков из poll; цели sync_start/sync_stop под правом sources.
///
/// Что сверяет тест (через FakeFacade - проводка записывается):
///   * строки источников - поля repo.sources (название, тип, режим, куда,
///     счётчики, последний синк, аккаунт) и пустой прочитанный список -
///     текстом канона, а не молчанием;
///   * непрочитанные снимки (poll без полей) названы источником чтения, а
///     не выданы за пустые списки (§8);
///   * строка расписания - интервал, срок в минутах и последний запуск;
///   * ход синка - этапы 1/2 и 2/2, записи выборки, подписи этапов записи;
///   * итог по источникам и журнал запусков - числа и сводка stats;
///   * разделы «Источники | Итог | Журнал» переключаются сегментом (одна
///     таблица за раз), а на узком окне строка источника переносится в две
///     строки с подписями колонок;
///   * кнопки «Актуализировать»/«Остановить» по running и «Синк» строки
///     проводят ту же цель, что канон; право sources подписано до запроса,
///     отказ сервера назван его текстом.

library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/library_view.dart' show kPollIntervalMs;
import 'package:omnistash_ui/sync_view.dart';
import 'package:omnistash_ui/theme.dart';

import 'fake_facade.dart';

Future<void> _pump(WidgetTester tester, FakeFacade facade) async {
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(kDefaultThemeId),
    home: Scaffold(body: SyncHome(facade: facade)),
  ));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: kPollIntervalMs));
}

void main() {
  testWidgets('источники: строки и счётчики из poll поля sources',
      (tester) async {
    final facade = FakeFacade(sourceRows: <Map<String, Object?>>[
      source(1, title: 'Мой канал', kind: 'uploads', syncMode: 'full',
          storageLabel: 'Второй диск', accountLabel: 'куки@example.com',
          total: 10, downloaded: 4, pending: 6,
          lastSyncedAt: '2026-12-01T10:00:00'),
      source(2, title: 'Плейлист', kind: 'playlist', syncMode: 'manual', total: 3,
          downloaded: 3, pending: 0, lastSyncedAt: null),
    ]);
    await _pump(tester, facade);

    expect(find.text('Мой канал'), findsOneWidget);
    expect(find.text('Канал'), findsOneWidget);
    expect(find.text(kModeFull), findsOneWidget);
    expect(find.text(kModeManual), findsOneWidget);
    expect(find.text('Второй диск'), findsOneWidget);
    expect(find.text('$kSourceAccountPrefixкуки@example.com'), findsOneWidget);
    // Второй источник без хранилища - честное «по умолчанию».
    expect(find.text(kSourceDefaultStorage), findsOneWidget);
    expect(find.text('10'), findsOneWidget);
    expect(find.text('4'), findsOneWidget);
    expect(find.text('2026-12-01 10:00'), findsOneWidget);
    // Пустой last_synced_at - «—» канона shortTime, а не пусто.
    expect(find.text('—'), findsOneWidget);
    expect(find.text(kSourcesEmpty), findsNothing);
  });

  testWidgets('непрочитанные снимки названы, а не выданы за пустые',
      (tester) async {
    final facade = FakeFacade(syncUnread: true);
    await _pump(tester, facade);

    expect(find.text(kSourcesPending), findsOneWidget,
        reason: 'непрочитанные источники выглядят пустым списком (§8)');
    expect(find.text(kSyncPending), findsOneWidget,
        reason: 'непрочитанный ход синка не назван');
    expect(find.textContaining(kScheduleNote), findsNothing,
        reason: 'непрочитанное расписание выдано за «выключено» (§8)');
    expect(find.text(kSourcesEmpty), findsNothing,
        reason: 'молчание прочиталось «Источников пока нет»');
    // Журнал живёт в своём разделе: непрочитанный журнал назван там, а не
    // выдан за пустой журнал (§8).
    await tester.tap(find.byKey(const ValueKey<String>('sync-seg-runs')));
    await tester.pump();
    expect(find.text(kRunsPending), findsOneWidget,
        reason: 'непрочитанный журнал выглядят пустым журналом (§8)');
    expect(find.text(kRunsEmpty), findsNothing,
        reason: 'молчание прочиталось «Журнал пуст»');
  });

  testWidgets('прочитанные пустые списки названы каноном', (tester) async {
    final facade = FakeFacade();
    await _pump(tester, facade);

    expect(find.text(kSourcesEmpty), findsOneWidget);
    expect(find.text(kSourcesEmptyHint), findsOneWidget);
    expect(find.text(kSyncPending), findsNothing);
    // В простое цели хода нет: только «Актуализировать» (канон hidden).
    expect(find.text(kSyncAll), findsOneWidget);
    expect(find.text(kSyncStop), findsNothing,
        reason: '«Остановить» видна в простое - нечего останавливать');
    // Журнал - отдельный раздел: прочитанный пустой журнал назван каноном.
    await tester.tap(find.byKey(const ValueKey<String>('sync-seg-runs')));
    await tester.pump();
    expect(find.text(kRunsEmpty), findsOneWidget);
    // Итог без строк назван, а не нарисован пустой таблицей.
    await tester.tap(find.byKey(const ValueKey<String>('sync-seg-results')));
    await tester.pump();
    expect(find.text(kSyncResultsEmpty), findsOneWidget);
  });

  testWidgets('расписание: интервал, срок в минутах и последний запуск',
      (tester) async {
    final facade = FakeFacade(scheduleState: <String, Object?>{
      'scan': <String, Object?>{
        'interval': 30, 'next_in': 300, 'last': '2026-12-01T09:00:00',
      },
      'sync': <String, Object?>{'interval': 0, 'next_in': null, 'last': null},
    });
    await _pump(tester, facade);

    expect(
        find.text('$kScheduleScan$kScheduleColon${kScheduleEvery}30'
            '$kScheduleMinutes${kScheduleNext}5$kScheduleMinutes'
            '${kScheduleLast}2026-12-01 09:00'
            '$kScheduleJoin$kScheduleSync$kScheduleColon$kScheduleOff'
            ' $kScheduleNote'),
        findsOneWidget,
        reason: 'строка расписания расходится с renderSchedule канона');
  });

  testWidgets('ход синка: этап 1/2, записи выборки и этап записи',
      (tester) async {
    final facade = FakeFacade(sourceRows: <Map<String, Object?>>[source(1)],
        syncState: <String, Object?>{
          'running': true, 'index': 2, 'total': 3, 'current': 'Плейлист А',
          'fetch': <String, Object?>{'got': 5, 'total': 10},
          'stage': <String, Object?>{
            'id': 'videos', 'state': 'run', 'current': 3, 'total': 7,
          },
          'results': <Map<String, Object?>>[
            <String, Object?>{'title': 'Первый'},
          ],
          'new_total': 4, 'queued': 0, 'error': null,
          'meta_active': false, 'meta': null,
        });
    await _pump(tester, facade);

    expect(find.text('Плейлист А'), findsOneWidget);
    expect(find.text('${kSyncStageOne}2${kSyncSlash}3${kSyncFetchPrefix}5'
        '${kSyncSlash}10$kSyncDotВидео 3${kSyncSlash}7'), findsOneWidget,
        reason: 'подпись хода не повторяет этапы канона');
    expect(find.text('${kSyncNewPrefix}4'), findsOneWidget);
    // Полоса этапа 1/2 - по записям выборки: got / total (app.js:4082-4083).
    final LinearProgressIndicator bar = tester.widget<LinearProgressIndicator>(
        find.byType(LinearProgressIndicator));
    expect(bar.value, 0.5,
        reason: 'полоса этапа 1/2 не по формуле fetch got/total канона');
    // Идёт - только остановка (канон hidden по running).
    expect(find.text(kSyncStop), findsOneWidget);
    expect(find.text(kSyncAll), findsNothing);
  });

  testWidgets('этап 2/2: метаданные с текущей строкой и ошибками',
      (tester) async {
    final facade = FakeFacade(syncState: <String, Object?>{
      'running': true, 'index': 1, 'total': 1, 'current': 'Плейлист А',
      'fetch': null, 'stage': null,
      'results': <Map<String, Object?>>[
        <String, Object?>{'title': 'Первый'},
      ],
      'new_total': 4, 'queued': 0, 'error': null,
      'meta_active': true,
      'meta': <String, Object?>{
        'done': 3, 'total': 10, 'current': 'Клип 3', 'errors': 2,
      },
    });
    await _pump(tester, facade);

    expect(find.text(kSyncMetaTitle), findsOneWidget);
    expect(find.text('${kSyncStageTwo}3${kSyncSlash}10$kSyncDotКлип 3'
        '$kSyncDot${kSyncErrorsPrefix}2'), findsOneWidget,
        reason: 'второй этап не называет счётчики метаданных');
    // Полоса этапа 2/2 - done / total метаданных (app.js:4071-4073).
    final LinearProgressIndicator bar = tester.widget<LinearProgressIndicator>(
        find.byType(LinearProgressIndicator));
    expect(bar.value, 0.3,
        reason: 'полоса этапа 2/2 не по формуле meta done/total канона');
    // Счётчики этапа 1 на втором этапе очищены (app.js:4078).
    expect(find.text('${kSyncNewPrefix}4'), findsNothing,
        reason: 'счётчики источника остались на этапе метаданных');
  });

  testWidgets('после прогона заголовок - итог, подпись - ошибка, а не этап 1/2',
      (tester) async {
    final facade = FakeFacade(syncState: <String, Object?>{
      'running': false, 'index': 1, 'total': 2, 'current': null,
      'fetch': null, 'stage': null,
      'results': <Map<String, Object?>>[
        <String, Object?>{'title': 'Плейлист А'},
      ],
      'new_total': 1, 'queued': 0, 'error': 'площадка недоступна',
      'meta_active': false, 'meta': null,
    });
    await _pump(tester, facade);

    expect(find.text(kSyncAborted), findsOneWidget,
        reason: 'после прогона заголовок остался «…» (канон app.js:4106)');
    expect(find.text('площадка недоступна'), findsOneWidget,
        reason: 'текст ошибки сервера не назван подписью (app.js:4107)');
    expect(find.textContaining(kSyncStageOne), findsNothing,
        reason: 'подпись осталась хвостом этапа 1/2 после завершения');
  });

  testWidgets('итог по источникам и журнал запусков', (tester) async {
    final facade = FakeFacade(
      runRows: <Map<String, Object?>>[
        run(3, kind: 'sync',
            stats: <String, Object?>{'new': 3, 'removed': 1}),
        run(2, kind: 'scan', startedAt: '2026-12-01T09:00:00',
            finishedAt: '2026-12-01T09:01:00',
            stats: const <String, Object?>{}),
      ],
      syncState: <String, Object?>{
        'running': false, 'index': 1, 'total': 2, 'current': null,
        'fetch': null, 'stage': null,
        'results': <Map<String, Object?>>[
          <String, Object?>{
            'title': 'Плейлист А', 'kind': 'Плейлист', 'mode': 'partial',
            'new': 2, 'known': 8, 'removed': 1, 'queued': 0, 'error': null,
          },
          <String, Object?>{
            'title': 'Канал Б', 'kind': 'Канал', 'mode': 'full',
            'new': 0, 'known': 5, 'removed': 0, 'queued': 0,
            'error': 'площадка недоступна',
          },
        ],
        'new_total': 2, 'queued': 0, 'error': null,
        'meta_active': false, 'meta': null,
      },
    );
    await _pump(tester, facade);

    // Ход прогона - над разделами: он общий для всех.
    expect(find.text(kSyncDone), findsOneWidget);
    final LinearProgressIndicator bar = tester.widget<LinearProgressIndicator>(
        find.byType(LinearProgressIndicator));
    expect(bar.value, 1.0,
        reason: 'завершённый прогон не рисует полную полосу (канон 100%)');
    expect(find.text('источников 2${kSyncSlash}2${kSyncSummaryNew}2'),
        findsOneWidget,
        reason: 'сводка итога не канонной формы');

    // Итог - свой раздел: строки источников с ошибкой и честный остаток канона.
    await tester.tap(find.byKey(const ValueKey<String>('sync-seg-results')));
    await tester.pump();
    expect(find.text(kSyncResultsTitle), findsOneWidget);
    expect(find.text('Плейлист А'), findsOneWidget);
    expect(find.text('площадка недоступна'), findsOneWidget,
        reason: 'ошибка источника не названа в итоге');
    expect(find.text(kSyncQueueNotBuilt), findsOneWidget,
        reason: 'непостроенная постановка в очередь не названа');

    // Журнал - свой раздел: сводка stats и прочерк пустой.
    await tester.tap(find.byKey(const ValueKey<String>('sync-seg-runs')));
    await tester.pump();
    expect(find.text('new: 3, removed: 1'), findsOneWidget);
    expect(find.text(kRunsStatsDash), findsOneWidget);
    expect(find.text(kSyncResultsTitle), findsNothing,
        reason: 'таблицы синхронизации снова стоят подряд - раздел не один');
  });

  testWidgets('право sources подписано до запроса: без него цель не уходит',
      (tester) async {
    final facade = FakeFacade(
      scopes: const <String>['read'],
      sourceRows: <Map<String, Object?>>[source(1)],
    );
    await _pump(tester, facade);
    await tester.tap(find.text(kSyncAll));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));

    expect(facade.syncRequests, isEmpty,
        reason: 'sync_start ушёл без подписанного права sources (§4)');
    expect(find.text(kScopeDeniedText), findsOneWidget,
        reason: 'отказ по праву не назван текстом i18n');
  });

  testWidgets('старт, стоп и синк строки проводят те же цели, что канон',
      (tester) async {
    final facade = FakeFacade(
      scopes: <String>['read', 'sources'],
      sourceRows: <Map<String, Object?>>[source(5)],
    );
    await _pump(tester, facade);

    await tester.tap(find.text(kSyncAll));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));
    expect(facade.syncRequests.single['name'], 'sync_start');
    expect(facade.syncRequests.single['request'], isNull,
        reason: '«Актуализировать» шлёт аргумент - канон зовёт без него');

    // Старт перевёл снимок в running - кнопки сменились, стоп шлёт свою цель.
    await tester.tap(find.text(kSyncStop));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));
    expect(facade.syncRequests.last['name'], 'sync_stop');
    expect(facade.syncRequests.last['request'], isNull,
        reason: 'sync_stop шлётся без тела - канон зовёт null');

    await tester.tap(find.text(kSyncRow));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));
    expect(facade.syncRequests.last['name'], 'sync_start');
    expect(facade.syncRequests.last['request'],
        <String, Object?>{'source_id': 5},
        reason: 'синк строки не передал source_id канонной формы');
  });

  testWidgets('отказ сервера назван его текстом', (tester) async {
    final facade = FakeFacade(
      scopes: <String>['read', 'sources'],
      syncRefusal: 'Синхронизация уже идёт',
    );
    await _pump(tester, facade);
    await tester.tap(find.text(kSyncAll));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));

    expect(find.text('Синхронизация уже идёт'), findsOneWidget,
        reason: 'отказ цели не назван - кнопка выглядела бы успешной (§8)');
  });

  testWidgets('poll просит только новые записи по курсору журнала',
      (tester) async {
    final facade = FakeFacade(logs: <String>['а', 'б']);
    await _pump(tester, facade);

    // Первый тик - с нуля, следующий - с курсора ответа (канон
    // `state.since = snap.log_cursor`, app.js:1038): журнал не шлётся заново.
    expect(facade.pollRequests.first, <String, Object?>{'since': 0});
    expect(facade.pollRequests.last, <String, Object?>{'since': 2},
        reason: 'тик шлёт since: 0 вместо курсора - весь журнал каждый раз');
  });

  testWidgets('узкое окно: строка источника в две строки с подписями',
      (tester) async {
    // 500 px - панель уже порога kSyncNarrowWidth (640): восемь колонок
    // таблицы сжались бы до нечитаемых.
    await tester.binding.setSurfaceSize(const Size(500, 700));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final facade = FakeFacade(sourceRows: <Map<String, Object?>>[
      source(1, title: 'Мой канал', kind: 'uploads', syncMode: 'full',
          storageLabel: 'Второй диск', accountLabel: 'куки@example.com',
          total: 10, downloaded: 4, pending: 6,
          lastSyncedAt: '2026-12-01T10:00:00'),
    ]);
    await _pump(tester, facade);

    expect(find.text(kSyncColKind), findsNothing,
        reason: 'узкая шапка таблицы осталась - колонки не перенесены');
    expect(find.text('Мой канал$kSyncDotКанал$kSyncDot$kModeFull'),
        findsOneWidget,
        reason: 'первая строка узкого вида не называет имя, тип и режим');
    expect(
        find.text('Второй диск$kSyncDot$kSourceAccountPrefixкуки@example.com'
            '$kSyncDot$kSyncColTotal 10$kSyncDot$kSyncColDownloaded 4'
            '$kSyncDot$kSyncColPending 6$kSyncDot$kSyncColLast 2026-12-01 10:00'),
        findsOneWidget,
        reason: 'вторая строка узкого вида не подписывает счётчики - в узком '
            'виде шапки нет, числа без подписей немые');
    expect(find.text(kSyncRow), findsOneWidget);
  });
}
