/// Карточка «Метаданные с площадки» (W3b, шаг 6): ход читается из poll
/// полем `refresh` по канону (span поля и панель хода), право `sources`
/// подписано до запроса (§4), обход идёт по прямой кнопке (файлы не
/// трогаются - диалога подтверждения нет, тот же канон), отказ бэкенка
/// назван текстом (§8), остановка - отдельная цель, сводка печатается
/// текстом бэкенка, а не молчанием.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/refresh_card.dart';
import 'package:omnistash_ui/settings.dart';

import 'fake_facade.dart';

const List<String> kSourcesScopes = <String>['read', 'watch', 'queue', 'sources'];

final Map<String, Object?> kIdle = refreshFixture();
final Map<String, Object?> kSummaryDone = refreshFixture(
  summary: 'Метаданные обновлены: 5 из 5 · ошибок 1');
final Map<String, Object?> kRunning = refreshFixture(
  running: 1, done: 2, total: 5, current: 'Клип 12', errors: 1);
final Map<String, Object?> kRunningLater = refreshFixture(
  running: 1, done: 3, total: 5, current: 'Клип 13', errors: 1);

Future<void> _pump(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 120));
}

Finder segmentsText(String text) => find.byWidgetPredicate(
    (Widget widget) => widget is Text && widget.data == text);

Future<void> pumpCard(WidgetTester tester, FakeFacade facade) async {
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(body: SingleChildScrollView(
      child: RefreshMetaCard(facade: facade, actionLabel: 'Обновить метаданные…'),
    )),
  ));
  await _pump(tester);
}

int _pollCount(FakeFacade facade) =>
    facade.calls.where((String name) => name == 'poll').length;

void main() {
  test('подпись поля и ход прогона - канон, выдуманных слов нет', () {
    expect(refreshStateText(kRunning), 'идёт 2 / 5');
    expect(refreshStateText(kIdle), '',
        reason: 'канонный span без сводки печатает пусто: «не запущено» выдумано');
    expect(refreshStateText(kSummaryDone),
        'Метаданные обновлены: 5 из 5 · ошибок 1',
        reason: 'сводка бэкенка печатается как есть (§8)');
    expect(refreshProgressText(kRunning),
        'Метаданные 2 / 5 · Клип 12 · ошибок 1');
    expect(refreshProgressText(refreshFixture(running: 1, done: 1, total: 4)),
        'Метаданные 1 / 4',
        reason: 'текущей строки и ошибок нет - канон их не дописывает');
    expect(kRefreshPending.contains('refresh'), true,
        reason: 'подпись «не прочитано» не называет poll поле refresh (§8)');
    expect(kRefreshPending.contains('Метаданные обновлены'), false,
        reason: 'непрочитанный ход не обещает завершённый прогон');
  });

  testWidgets('непрочитанный ход назван с источником poll, «Остановить» нет',
      (tester) async {
    final facade = FakeFacade(scopes: kSourcesScopes);
    await pumpCard(tester, facade);
    expect(facade.calls.contains('poll'), true,
        reason: 'ход не прочитан из poll (поле refresh - канон app.js:1115)');
    expect(find.textContaining(kRefreshPending), findsOneWidget,
        reason: 'пустой ход до ответа сервера выглядит завершённым (§8)');
    expect(find.text(kRefreshStop), findsNothing,
        reason: 'кнопка остановки показана без идущего обхода (канон hidden)');
  });

  testWidgets('идущий обход: span поля, ход с current и ошибками, таймер опроса',
      (tester) async {
    final facade = FakeFacade(scopes: kSourcesScopes, refreshState: kRunning,
        refreshNext: kRunningLater);
    await pumpCard(tester, facade);
    expect(find.text('идёт 2 / 5'), findsOneWidget,
        reason: 'состояние поля канона (app.js:1307-1308) не названо');
    expect(find.text('Метаданные 2 / 5 · Клип 12 · ошибок 1'), findsOneWidget,
        reason: 'ход панели канона (app.js:1291-1294) не назван');
    expect(find.text(kRefreshStop), findsOneWidget,
        reason: 'обход нельзя остановить (канон refresh-stop-btn)');
    final before = _pollCount(facade);
    await tester.pump(const Duration(milliseconds: 500));
    await _pump(tester);
    expect(_pollCount(facade), greaterThan(before),
        reason: 'ход не перечитывается тем же опросом: счётчики висели бы на старом');
    expect(find.text('идёт 3 / 5'), findsOneWidget,
        reason: 'счётчики из свежного снимка poll не показаны (§8)');
  });

  testWidgets('завершённый прогон: сводка бэкенка названа, остановки нет',
      (tester) async {
    final facade = FakeFacade(scopes: kSourcesScopes, refreshState: kSummaryDone);
    await pumpCard(tester, facade);
    expect(find.text('Метаданные обновлены: 5 из 5 · ошибок 1'), findsOneWidget,
        reason: 'сводка после обхода молча: человек не видит итог (§8)');
    expect(find.text(kRefreshStop), findsNothing,
        reason: 'остановка показана после завершённого обхода');
    expect(find.textContaining(kRefreshPending), findsNothing);
  });

  testWidgets('право sources подписано до запроса (§4)', (tester) async {
    final facade = FakeFacade(scopes: const <String>['read']);
    await pumpCard(tester, facade);
    await tester.ensureVisible(segmentsText('Обновить метаданные…'));
    await tester.tap(segmentsText('Обновить метаданные…'));
    await _pump(tester);
    expect(facade.refreshCalls.isEmpty, true,
        reason: 'refresh_meta_start ушёл без права sources: чужий ключ правил бы строки');
    expect(find.textContaining('право не выдано сервером'), findsOneWidget,
        reason: 'отказ права не назван текстом i18n http.scope');
  });

  testWidgets('запуск: проводка refresh_meta_start, сводка из ответа, таймер',
      (tester) async {
    final facade = FakeFacade(scopes: kSourcesScopes, refreshState: kIdle);
    await pumpCard(tester, facade);
    await tester.ensureVisible(segmentsText('Обновить метаданные…'));
    await tester.tap(segmentsText('Обновить метаданные…'));
    await _pump(tester);
    expect(facade.refreshCalls, <String>['refresh_meta_start'],
        reason: 'проводка запуска не refresh_meta_start (app.js:5030)');
    expect(find.text('Обновление метаданных: 5 видео'), findsOneWidget,
        reason: 'сводка запуска канона (app.js:5033) не названа');
    expect(find.text('идёт 0 / 5'), findsOneWidget,
        reason: 'обход не показан идущим после запуска');
    final before = _pollCount(facade);
    await tester.pump(const Duration(milliseconds: 500));
    await _pump(tester);
    expect(_pollCount(facade), greaterThan(before),
        reason: 'после запуска ход не перечитывается опросом (§8)');
  });

  testWidgets('busy и синк и «нечего» - тексты отказов бэкенка',
      (tester) async {
    final busy = FakeFacade(scopes: kSourcesScopes, refreshState: kRunning);
    await pumpCard(tester, busy);
    await tester.ensureVisible(segmentsText('Обновить метаданные…'));
    await tester.tap(segmentsText('Обновить метаданные…'));
    await _pump(tester);
    expect(find.textContaining('Обновление метаданных уже идёт'), findsOneWidget,
        reason: 'busy отказ молча: второй обход выглядел бы started (§8)');
    final sync = FakeFacade(scopes: kSourcesScopes, refreshState: kIdle,
        refreshSyncBusy: true);
    await pumpCard(tester, sync);
    await tester.ensureVisible(segmentsText('Обновить метаданные…'));
    await tester.tap(segmentsText('Обновить метаданные…'));
    await _pump(tester);
    expect(find.textContaining('Идёт синхронизация'), findsOneWidget,
        reason: 'отказ из-за синка (app/gui.py:3326-3328) не назван');
    final empty = FakeFacade(scopes: kSourcesScopes, refreshState: kIdle,
        refreshNoRows: true);
    await pumpCard(tester, empty);
    await tester.ensureVisible(segmentsText('Обновить метаданные…'));
    await tester.tap(segmentsText('Обновить метаданные…'));
    await _pump(tester);
    expect(find.textContaining('Обновлять нечего'), findsOneWidget,
        reason: 'отказ «площадочных видео нет» (app/gui.py:3333-3334) не назван');
  });

  testWidgets('остановка: проводка refresh_meta_stop, сводка остановлена, таймер гаснет',
      (tester) async {
    final facade = FakeFacade(scopes: kSourcesScopes, refreshState: kRunning);
    await pumpCard(tester, facade);
    await tester.ensureVisible(segmentsText(kRefreshStop));
    await tester.tap(segmentsText(kRefreshStop));
    await tester.pumpAndSettle();
    expect(facade.refreshCalls, <String>['refresh_meta_stop'],
        reason: 'проводка остановки не refresh_meta_stop (app.js:7323)');
    expect(find.textContaining('Остановлено: Метаданные обновлены: 2 из 5'),
        findsOneWidget,
        reason: 'сводка остановки бэкенка не названа: обход выглядел идущим (§8)');
    expect(find.text(kRefreshStop), findsNothing,
        reason: 'кнопка остановки осталась после остановленного обхода');
    final after = _pollCount(facade);
    await tester.pump(const Duration(milliseconds: 500));
    await _pump(tester);
    expect(_pollCount(facade), after,
        reason: 'таймер опроса не погас после остановки: poll качался бы вхолостую');
  });

  testWidgets('карточка встроена в карточку настроек без заглушки',
      (tester) async {
    final facade = FakeFacade(scopes: kSourcesScopes, refreshState: kRunning);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade)),
    ));
    await _pump(tester);
    expect(find.byType(RefreshMetaCard), findsOneWidget,
        reason: 'transient-виджет метаданных не построен: обход не виден (§8)');
    expect(find.text('Обновить метаданные…'), findsOneWidget,
        reason: 'подпись кнопки из схемы (action_label) не напечатана');
    expect(kSettingsWidgetsBuilt.contains('_refresh_meta'), true);
    expect(kSettingsWidgetsNotBuilt.containsKey('_refresh_meta'), false,
        reason: 'построенный виджет имеет заглушку - она пряжет карточку');
    expect(kSettingsWidgetsNotBuilt.length, 0,
        reason: 'заглушек виджетов не 0: построены доступ, хранилища, ffmpeg, '
            'аккаунты, метаданные и участники');
    expect(find.textContaining('refresh_meta_start'), findsNothing,
        reason: 'заглушка метаданных осталась под построенной карточкой');
  });
}
