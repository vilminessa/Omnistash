/// Вкладка «Очередь» (W6): строки и ход из poll, кнопки воркера, флаг
/// «другая дорога», повтор строки, пометки ffmpeg/bot и подпись права queue.
///
/// Канон - `renderQueue`/`renderDl` (ui_src/app.js:4017-4168), панель
/// index.html:300-356, цели app/api/queue_sync.py под правом queue
/// (app/http/scopes.py). Подмена фасада пишет проводку целей: тест сверяет
/// тело `queue_retry {attempt_chain}` и `enqueue {ids}` с каноном, а не
/// «по ощущению».
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/library_view.dart' show kPollIntervalMs;
import 'package:omnistash_ui/queue_view.dart';

import 'fake_facade.dart';

const List<String> kQueueScopes = <String>['read', 'watch', 'queue'];

final Map<String, Object?> kIdleDl = <String, Object?>{
  'running': false, 'done': 0, 'failed': 1, 'attempted': 0,
  'current': null, 'error': null, 'bot_hint': false,
};

final Map<String, Object?> kRunningDl = <String, Object?>{
  'running': true, 'done': 2, 'failed': 1, 'attempted': 3,
  'current': <String, Object?>{
    'id': 51, 'title': 'Ночной дождик', 'percent': 42,
    'stage': 'файл', 'speed': 1048576, 'eta': 7,
  },
  'error': null, 'bot_hint': false,
};

final List<Map<String, Object?>> kRows = <Map<String, Object?>>[
  <String, Object?>{
    'id': 51, 'key': 'youtube:aaa111bbb22', 'title': 'Проблемное видео',
    'status': 'failed', 'status_label': 'ошибка',
    'updated_at': '2026-10-07T02:10:00',
    'last_error': 'нет хранилища: Внешний 4ТБ не подключён',
  },
  <String, Object?>{
    'id': 52, 'key': 'youtube:ccc333ddd44', 'title': 'Ждёт очереди',
    'status': 'queued', 'status_label': 'в очереди',
    'updated_at': '2026-10-07T02:11:00', 'last_error': null,
  },
];

Future<void> _pump(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 120));
}

Future<void> pumpQueue(
  WidgetTester tester,
  FakeFacade facade, {
  VoidCallback? onOpenFfmpeg,
  VoidCallback? onOpenAccounts,
}) async {
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: QueueHome(
        facade: facade,
        onOpenFfmpeg: onOpenFfmpeg,
        onOpenAccounts: onOpenAccounts,
      ),
    ),
  ));
  await _pump(tester);
}

void main() {
  test('счётчики, полоса хода и подписи - форма канона', () {
    expect(queueProgressText(kRunningDl['current'] as Map<String, Object?>),
        '42% · 1.0 МиБ/с · осталось 0:07',
        reason: 'процент/скорость/ETA собраны не по renderDl (app.js:4161-4164)');
    expect(queueCountersText(kRunningDl),
        'скачано 2 · ошибок 1 · в этой сессии 3');
    expect(queueCountersText(kIdleDl), 'скачано 0 · ошибок 1',
        reason: 'нулевая сессия не печатается (канон dl.attempted ? ... : "")');
    expect(queueProgressText(const <String, Object?>{}), '',
        reason: 'пустой current обещает «0%» (канон renderDl печатает ход '
            'только при current)');
    expect(queueProgressText(<String, Object?>{'percent': 'не число'}),
        '0%',
        reason: 'нечисловой percent уронил бы панель кастом as num');
    expect(queueCountersText(<String, Object?>{'done': 1, 'failed': 'много'}),
        'скачано 1 · ошибок много',
        reason: 'счётчики - то, что назвал сервер, без падений');
    expect(queueRetryLabel(1), 'Повторить упавшие (1)',
        reason: 'число упавших не доклеено к подписи канона');
    expect(kQueuePending.contains('queue'), true,
        reason: 'подпись непрочитанной очереди не называет poll поле queue (§8)');
    expect(kQueuePending.contains(kQueueEmpty), false,
        reason: 'непрочитанная очередь притворяется пустой');
  });

  testWidgets('пустая очередь названа текстом канона, не молчанием',
      (tester) async {
    final facade = FakeFacade(scopes: kQueueScopes);
    await pumpQueue(tester, facade);
    expect(facade.calls.contains('poll'), true,
        reason: 'очередь не прочитана из poll (канон app.js:1061)');
    expect(find.text(kQueueEmpty), findsOneWidget,
        reason: 'прочитанная пустая очередь не названа (index.html:354)');
    expect(find.text(kQueuePending), findsNothing);
  });

  testWidgets('строки очереди: статус, название, причина падения, ключ',
      (tester) async {
    final facade =
        FakeFacade(scopes: kQueueScopes, queueRows: kRows, dlState: kIdleDl);
    await pumpQueue(tester, facade);
    expect(find.text('ошибка'), findsOneWidget);
    expect(find.text('в очереди'), findsOneWidget);
    expect(find.text('Проблемное видео'), findsOneWidget);
    expect(find.text('нет хранилища: Внешний 4ТБ не подключён'),
        findsOneWidget,
        reason: 'причина падения живёт в строке (канон row-reason)');
    expect(find.text('youtube:aaa111bbb22'), findsOneWidget);
    expect(find.text(kQueueRowRetry), findsOneWidget,
        reason: 'повтор строки есть только у упавшей строки (канон failed)');
  });

  testWidgets('«Запустить»/«Остановить» проводят queue_start/queue_stop',
      (tester) async {
    final facade = FakeFacade(scopes: kQueueScopes, dlState: kIdleDl);
    await pumpQueue(tester, facade);
    expect(find.text(kQueueStart), findsOneWidget);
    expect(find.text(kQueueStop), findsNothing,
        reason: 'остановка видна без идущей загрузки (канон hidden)');
    await tester.tap(find.text(kQueueStart));
    await _pump(tester);
    expect(facade.queueRequests.last['name'], 'queue_start');
    expect(find.text(kQueueStop), findsOneWidget,
        reason: 'poll сказал running - кнопка остановки обязана появиться');
    expect(find.text(kQueueStart), findsNothing);
    await tester.tap(find.text(kQueueStop));
    await _pump(tester);
    expect(facade.queueRequests.last['name'], 'queue_stop');
    expect(find.text(kQueueStart), findsOneWidget);
  });

  testWidgets('повтор упавших шлёт attempt_chain из флага «другая дорога»',
      (tester) async {
    final facade =
        FakeFacade(scopes: kQueueScopes, queueRows: kRows, dlState: kIdleDl);
    await pumpQueue(tester, facade);
    expect(find.text('Повторить упавшие (1)'), findsOneWidget);
    await tester.tap(find.text('Повторить упавшие (1)'));
    await _pump(tester);
    expect(facade.queueRequests.last['name'], 'queue_retry');
    expect(
        (facade.queueRequests.last['request']
            as Map<String, Object?>)['attempt_chain'],
        false);
    await tester.tap(find.byType(Checkbox));
    await _pump(tester);
    await tester.tap(find.text('Повторить упавшие (1)'));
    await _pump(tester);
    final Map<String, Object?> request =
        facade.queueRequests.last['request'] as Map<String, Object?>;
    expect(request['attempt_chain'], true,
        reason: 'флаг «другая дорога» не доехал до queue_retry');
    expect(find.textContaining(kQueueChainOn), findsOneWidget,
        reason: 'сводка не назвала, какая дорога прогоняется');
  });

  testWidgets('«повторить эту» ставит строку в очередь без storage_id',
      (tester) async {
    final facade =
        FakeFacade(scopes: kQueueScopes, queueRows: kRows, dlState: kIdleDl);
    await pumpQueue(tester, facade);
    await tester.tap(find.text(kQueueRowRetry));
    await _pump(tester);
    expect(facade.enqueueRequests, hasLength(1));
    expect(facade.enqueueRequests.single['ids'], <int>[51]);
    expect(facade.enqueueRequests.single.containsKey('storage_id'), false,
        reason: 'канон повтора строки не шлёт storage_id (coalesce в enqueue)');
    expect(find.textContaining(kQueueRequeuedPrefix), findsOneWidget);
  });

  testWidgets('без права queue цель не уходит, отказ назван текстом',
      (tester) async {
    final facade =
        FakeFacade(scopes: const <String>['read'], dlState: kIdleDl);
    await pumpQueue(tester, facade);
    await tester.tap(find.text(kQueueStart));
    await _pump(tester);
    expect(facade.queueRequests, isEmpty,
        reason: 'queue_start ушёл без права queue: чужая рука качала бы');
    expect(find.textContaining('право не выдано сервером'), findsOneWidget,
        reason: 'отказ права не назван текстом i18n http.scope');
  });

  testWidgets('отказ сервера показывается его текстом', (tester) async {
    final facade = FakeFacade(
        scopes: kQueueScopes, dlState: kIdleDl, queueRefusal: 'Очередь пуста');
    await pumpQueue(tester, facade);
    await tester.tap(find.text(kQueueStart));
    await _pump(tester);
    expect(find.text('Очередь пуста'), findsOneWidget,
        reason: 'клиент выдумал причину вместо текста сервера (§8)');
  });

  testWidgets('пометки ffmpeg и «не бот» видны по снимку и гаснут кнопкой',
      (tester) async {
    final facade = FakeFacade(
      scopes: kQueueScopes,
      dlState: <String, Object?>{...kIdleDl, 'bot_hint': true},
      ffmpegState: <String, Object?>{'degraded': 1, 'found': 0, 'running': 0},
    );
    await pumpQueue(tester, facade,
        onOpenFfmpeg: () {}, onOpenAccounts: () {});
    expect(find.text(kQueueFfmpegNote), findsOneWidget,
        reason: 'тихая деградация без ffmpeg не показана');
    expect(find.text(kQueueBotNote), findsOneWidget,
        reason: 'площадка просила вход (kind=bot), а подсказки нет');
    await tester.tap(find.text(kQueueHide).first);
    await _pump(tester);
    expect(find.text(kQueueFfmpegNote), findsNothing);
    expect(find.text(kQueueBotNote), findsOneWidget);
    await tester.tap(find.text(kQueueHide));
    await _pump(tester);
    expect(find.text(kQueueBotNote), findsNothing);
  });

  testWidgets('подсказка «не бот» гаснет, когда аккаунт привязан',
      (tester) async {
    final facade = FakeFacade(
      scopes: kQueueScopes,
      dlState: <String, Object?>{...kIdleDl, 'bot_hint': true},
      accountState: <String, Object?>{
        'accounts': <Map<String, Object?>>[account('acc1')],
      },
    );
    await pumpQueue(tester, facade);
    expect(find.text(kQueueBotNote), findsNothing,
        reason: 'подсказка висит при привязанном аккаунте (канон updateBotNote)');
  });

  testWidgets('полоса хода: текущая закачка и счётчики из poll',
      (tester) async {
    final facade = FakeFacade(
        scopes: kQueueScopes, dlState: kRunningDl, queueRows: kRows);
    await pumpQueue(tester, facade);
    expect(find.text('Ночной дождик'), findsOneWidget);
    expect(find.text('файл'), findsOneWidget);
    expect(find.text('42% · 1.0 МиБ/с · осталось 0:07'), findsOneWidget);
    expect(find.text('скачано 2 · ошибок 1 · в этой сессии 3'), findsOneWidget);
    expect(find.byType(LinearProgressIndicator), findsOneWidget);
  });

  testWidgets('непрочитанная очередь названа источником, а не пустой',
      (tester) async {
    final facade =
        FakeFacade(scopes: kQueueScopes, queueUnread: true, dlState: kIdleDl);
    await pumpQueue(tester, facade);
    expect(find.text(kQueuePending), findsOneWidget,
        reason: 'poll без поля queue не назван - пустота прочиталась бы '
            'пустой очередью (§8)');
    expect(find.text(kQueueEmpty), findsNothing);
  });

  testWidgets('отказ queue_retry показан текстом сервера', (tester) async {
    final facade = FakeFacade(
        scopes: kQueueScopes, queueRows: kRows, dlState: kIdleDl,
        queueRefusal: 'нечего повторять');
    await pumpQueue(tester, facade);
    await tester.tap(find.text('Повторить упавшие (1)'));
    await _pump(tester);
    expect(find.text('нечего повторять'), findsOneWidget,
        reason: 'отказ повтора упавших проглочен: кнопка выглядела бы успехом');
  });

  testWidgets('отказ enqueue при повторе строки показан текстом сервера',
      (tester) async {
    final facade = FakeFacade(
        scopes: kQueueScopes, queueRows: kRows, dlState: kIdleDl,
        enqueueRefusal: 'Хранилище не найдено или отвязано');
    await pumpQueue(tester, facade);
    await tester.tap(find.text(kQueueRowRetry));
    await _pump(tester);
    expect(find.text('Хранилище не найдено или отвязано'), findsOneWidget,
        reason: 'отказ постановки строки не назван - «повторить эту» '
            'выглядела бы успехом');
  });

  testWidgets('в простое очередь перечитывается по таймеру (канон setInterval)',
      (tester) async {
    final facade = FakeFacade(scopes: kQueueScopes, dlState: kIdleDl);
    await pumpQueue(tester, facade);
    int polls() => facade.calls.where((String name) => name == 'poll').length;
    final int before = polls();
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));
    await tester.pump();
    expect(polls(), greaterThan(before),
        reason: 'в простое poll не повторяется: смена очереди сервером или '
            'другой вкладкой не появилась бы (канон app.js:7786)');
  });
}
