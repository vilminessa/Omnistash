/// Вкладка «Очередь» (W6): строки и ход из poll, кнопки воркера, флаг
/// «другая дорога», повтор строки, пометки ffmpeg/bot и подпись права queue.
///
/// Канон - `renderQueue`/`renderDl` (ui_src/app.js:4017-4168), панель
/// index.html:300-356, цели app/api/queue_sync.py под правом queue
/// (app/http/scopes.py). Подмена фасада пишет проводку целей: тест сверяет
/// тело `queue_retry {attempt_chain}` и `enqueue {ids}` с каноном, а не
/// «по ощущению».
library;

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/library_view.dart' show kPollIntervalMs;
import 'package:omnistash_ui/motion.dart';
import 'package:omnistash_ui/neumorphism.dart';
import 'package:omnistash_ui/queue_view.dart';
import 'package:omnistash_ui/theme.dart';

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
  VoidCallback? onOpenLibrary,
}) async {
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: QueueHome(
        facade: facade,
        onOpenFfmpeg: onOpenFfmpeg,
        onOpenAccounts: onOpenAccounts,
        onOpenLibrary: onOpenLibrary,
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
    // Подсказка входа и честный отказ перехода, если экран открыт вне
    // оболочки вкладок (M4).
    expect(find.text(kQueueEmptyHint), findsOneWidget);
    expect(find.text(kQueueNoLibraryLink), findsOneWidget,
        reason: 'бесполезная кнопка перехода нарисована без оболочки');
  });

  testWidgets('пустая очередь ведёт в библиотеку, когда переход есть',
      (tester) async {
    int opened = 0;
    final facade = FakeFacade(scopes: kQueueScopes);
    await pumpQueue(tester, facade, onOpenLibrary: () => opened += 1);
    expect(find.text(kQueueNoLibraryLink), findsNothing);
    await tester.tap(find.byKey(const ValueKey<String>('queue-open-library')));
    await _pump(tester);
    expect(opened, 1, reason: 'кнопка пустой очереди не позвала переход');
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
    expect(find.byType(NeumorphicProgress), findsOneWidget);
    expect(find.byType(LinearProgressIndicator), findsNothing,
        reason: 'Material-полоса осталась рядом с неоморфной');
  });

  testWidgets('ошибка воркера названа, повтор и «другая дорога» рядом с ней',
      (tester) async {
    final facade = FakeFacade(
      scopes: kQueueScopes,
      queueRows: kRows,
      dlState: <String, Object?>{
        ...kIdleDl, 'failed': 2, 'error': 'сеть недоступна',
      },
    );
    await pumpQueue(tester, facade);
    expect(find.text('сеть недоступна'), findsOneWidget,
        reason: 'ошибка воркера из dl.error не показана');
    expect(find.text(queueRetryLabel(2)), findsOneWidget,
        reason: 'повтор упавших не стоит у ошибки');
    expect(find.text(kQueueChain), findsOneWidget,
        reason: 'флаг «другая дорога» не стоит у ошибки');
    expect(find.text('скачано 0 · ошибок 2'), findsOneWidget,
        reason: 'счётчики не одной строкой канона');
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

  // -- неоморфный материал и короткие движения -------------------------------

  testWidgets('сводка и действия - raised-плоскость с коротким входом',
      (tester) async {
    final facade = FakeFacade(scopes: kQueueScopes, dlState: kIdleDl);
    await pumpQueue(tester, facade);

    final Finder panel =
        find.byKey(const ValueKey<String>('queue-summary-surface'));
    expect(panel, findsOneWidget, reason: 'сводка не отмечена плоскостью');
    final NeumorphicSurface surface = tester.widget<NeumorphicSurface>(panel);
    expect(surface.depth, NeumorphicDepth.raised,
        reason: 'сводка и действия не выпуклая поверхность');
    final MotionSlide slide = tester.widget<MotionSlide>(
        find.ancestor(of: panel, matching: find.byType(MotionSlide)).first);
    expect(slide.duration, MotionName.fast,
        reason: 'вход панели не короткий из шкалы motion.dart');
  });

  testWidgets('строки очереди плоские: hover/selected заливки без тени',
      (tester) async {
    final facade = FakeFacade(
        scopes: kQueueScopes, queueRows: kRows, dlState: kRunningDl);
    await pumpQueue(tester, facade);
    final BuildContext context = tester.element(
        find.byKey(const ValueKey<String>('queue-row-surface-51')));
    final String themeId = themeIdOf(context);
    BoxDecoration surfaceOf(int id) => tester
        .widget<AnimatedContainer>(
            find.byKey(ValueKey<String>('queue-row-surface-$id')))
        .decoration as BoxDecoration;

    expect(surfaceOf(51).color, roleColor(themeId, 'selected'),
        reason: 'строка текущей загрузки не взяла selected-заливку');
    expect(surfaceOf(51).boxShadow, anyOf(isNull, isEmpty),
        reason: 'строка несёт пару теней вместо плоской заливки');
    expect(surfaceOf(52).color, Colors.transparent,
        reason: 'строка в покое закрашена своим тоном вместо плоскости');

    final TestGesture mouse =
        await tester.createGesture(kind: PointerDeviceKind.mouse);
    await mouse.addPointer(location: Offset.zero);
    addTearDown(mouse.removePointer);
    await mouse.moveTo(tester
        .getCenter(find.byKey(const ValueKey<String>('queue-row-surface-52'))));
    await tester.pump(const Duration(milliseconds: 120));
    expect(surfaceOf(52).color, roleColor(themeId, 'hover'),
        reason: 'hover не взял роль --hover');
    expect(surfaceOf(52).boxShadow, anyOf(isNull, isEmpty),
        reason: 'hover вырастил тень на строке');
    final Border border = surfaceOf(52).border! as Border;
    expect(border.bottom.color, Theme.of(context).colorScheme.outlineVariant,
        reason: 'разделитель строки не --line канона');

    await mouse.moveTo(Offset.zero);
    await tester.pump(const Duration(milliseconds: 120));
    expect(surfaceOf(52).color, Colors.transparent,
        reason: 'hover не снялся при уходе курсора');
  });

  testWidgets('прогресс загрузки - NeumorphicProgress с коротким затуханием',
      (tester) async {
    final facade = FakeFacade(
        scopes: kQueueScopes, queueRows: kRows, dlState: kRunningDl);
    await pumpQueue(tester, facade);
    final Finder progress = find.byType(NeumorphicProgress);
    expect(progress, findsOneWidget,
        reason: 'ход загрузки не построен материалом кита');
    final MotionFade fade = tester.widget<MotionFade>(
        find.ancestor(of: progress, matching: find.byType(MotionFade)).first);
    expect(fade.duration, MotionName.fast,
        reason: 'появление прогресса не короткое из шкалы motion.dart');
  });

  testWidgets('кнопки панели - из кита, повтор строки остаётся ссылкой',
      (tester) async {
    final facade = FakeFacade(
        scopes: kQueueScopes, queueRows: kRows, dlState: kIdleDl);
    await pumpQueue(tester, facade);

    expect(
        find.ancestor(
            of: find.text(kQueueStart),
            matching: find.byType(NeumorphicButton)),
        findsOneWidget,
        reason: '«Запустить» не кнопка кита');
    expect(
        find.ancestor(
            of: find.text(queueRetryLabel(1)),
            matching: find.byType(NeumorphicButton)),
        findsOneWidget,
        reason: '«Повторить упавшие» не кнопка кита');
    expect(find.byType(FilledButton), findsNothing,
        reason: 'Material-кнопка осталась рядом с кнопкой кита');
    expect(find.byType(OutlinedButton), findsNothing,
        reason: 'Material-кнопка осталась рядом с кнопкой кита');
    expect(
        find.ancestor(
            of: find.text(kQueueRowRetry),
            matching: find.byType(TextButton)),
        findsOneWidget,
        reason: 'плотная строка получила тень кнопки кита');
  });

  testWidgets('reduced motion: вход панели, прогресса и строки без кадров',
      (tester) async {
    tester.platformDispatcher.accessibilityFeaturesTestValue =
        const FakeAccessibilityFeatures(disableAnimations: true);
    addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
    final facade = FakeFacade(
        scopes: kQueueScopes, queueRows: kRows, dlState: kRunningDl);
    await pumpQueue(tester, facade);

    Duration tweenDuration<T>(Finder root) => tester
        .widget<TweenAnimationBuilder<T>>(find
            .descendant(
                of: root, matching: find.byType(TweenAnimationBuilder<T>))
            .first)
        .duration;

    final Finder panel =
        find.byKey(const ValueKey<String>('queue-summary-surface'));
    expect(
        tweenDuration<Offset>(
            find.ancestor(of: panel, matching: find.byType(MotionSlide)).first),
        Duration.zero,
        reason: 'reduced motion не выключил вход сводки');
    final Finder progress = find.byType(NeumorphicProgress);
    expect(
        tweenDuration<double>(
            find.ancestor(of: progress, matching: find.byType(MotionFade)).first),
        Duration.zero,
        reason: 'reduced motion не выключил появление прогресса');
    final AnimatedContainer row = tester.widget<AnimatedContainer>(
        find.byKey(const ValueKey<String>('queue-row-surface-51')));
    expect(row.duration, Duration.zero,
        reason: 'reduced motion не выключил отклик строки');
  });
}
