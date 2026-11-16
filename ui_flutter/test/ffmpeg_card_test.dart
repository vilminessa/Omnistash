/// Карточка ffmpeg (W3b, шаг 4): состояние из poll по канону, право
/// server_config подписано до запроса, качает человек по явной кнопке оверлея
/// (GPL не вшиваем), ход установки читается тем же опросом, остановка -
/// отдельная цель, успех назван, а не молчанием; без ffmpeg перекодировки нет -
/// пометка названа текстом канона.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/ffmpeg_card.dart';
import 'package:omnistash_ui/settings.dart';

import 'fake_facade.dart';

const List<String> kServerConfigScopes = <String>[
  'read', 'watch', 'queue', 'mark', 'sources', 'mesh', 'accounts',
  'server_config',
];

const Map<String, Object?> kFfFound = <String, Object?>{
  'found': 1, 'path': r'C:\Users\VilmiPcc\AppData\Local\Omnistash\bin\ffmpeg.exe',
  'running': 0, 'phase': '', 'pct': 0, 'error': '',
  'encoders': <String>['h264'], 'degraded': 0,
};

const Map<String, Object?> kFfAbsent = <String, Object?>{
  'found': 0, 'path': '', 'running': 0, 'phase': '', 'pct': 0, 'error': '',
  'encoders': <Object?>[], 'degraded': 0,
};

const Map<String, Object?> kFfRunning = <String, Object?>{
  'found': 0, 'path': '', 'running': 1, 'phase': 'download', 'pct': 40,
  'error': '', 'encoders': <Object?>[], 'degraded': 0,
};

const Map<String, Object?> kFfFailed = <String, Object?>{
  'found': 0, 'path': '', 'running': 0, 'phase': 'error', 'pct': 0,
  'error': 'gyan.dev не отвечает (3 попытки)', 'encoders': <Object?>[],
  'degraded': 0,
};

const Map<String, Object?> kFfDone = <String, Object?>{
  'found': 1, 'path': r'C:\Users\VilmiPcc\AppData\Local\Omnistash\bin\ffmpeg.exe',
  'running': 0, 'phase': 'done', 'pct': 100, 'error': '',
  'encoders': <String>['h264'], 'degraded': 0,
};

Future<void> _pump(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 120));
}

Finder segmentsText(String text) => find.byWidgetPredicate(
    (Widget widget) => widget is Text && widget.data == text);

Future<void> pumpCard(WidgetTester tester, FakeFacade facade) async {
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(body: SingleChildScrollView(
      child: FfmpegCard(facade: facade, actionLabel: 'Скачать ffmpeg'),
    )),
  ));
  await _pump(tester);
}

Future<void> openOverlay(WidgetTester tester) async {
  await tester.ensureVisible(segmentsText('Скачать ffmpeg'));
  await tester.tap(segmentsText('Скачать ffmpeg'));
  await tester.pump();
}

void main() {
  test('подпись состояния и фазы - канон, выдуманных слов нет', () {
    expect(ffmpegStateText(kFfFound), '$kFfmpegFound${kFfFound['path']}');
    expect(ffmpegStateText(kFfRunning), '${kFfmpegDownloading}40$kFfmpegPercent');
    expect(ffmpegStateText(kFfAbsent), kFfmpegAbsent);
    expect(ffmpegPhaseText(kFfRunning), 'скачиваем');
    expect(ffmpegPhaseText(<String, Object?>{'phase': 'cancelled'}), 'cancelled',
        reason: 'неизвестную фазу канон печатает как есть: молчания нет');
    expect(ffmpegPhaseText(<String, Object?>{}), '');
  });

  testWidgets('без ffmpeg: состояние названо и пометка канона видна',
      (tester) async {
    final facade = FakeFacade(scopes: kServerConfigScopes, ffmpegState: kFfAbsent);
    await pumpCard(tester, facade);
    expect(facade.calls.contains('poll'), true,
        reason: 'состояние не прочитано из poll (поле ffmpeg - канон app.js:1117)');
    expect(find.text(kFfmpegAbsent), findsOneWidget,
        reason: 'состояние «не установлен» не названо: карточка выглядела бы установленной');
    expect(find.textContaining(kTranscodeAbsentNote), findsOneWidget,
        reason: 'пометка про перекодировку без ffmpeg не названа (канон 4261)');
    expect(find.text(kInstallFromNote), findsOneWidget,
        reason: 'кнопка установки из пометки потеряна (§3.7: качает человек)');
  });

  testWidgets('оверлей называет GPL и не качает молча', (tester) async {
    final facade = FakeFacade(scopes: kServerConfigScopes, ffmpegState: kFfAbsent);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    expect(find.text(kFfmpegHead), findsOneWidget,
        reason: 'шапка оверлея не называет, зачем нужен ffmpeg');
    expect(find.text(kFfmpegGplNote), findsOneWidget,
        reason: 'текст про GPL и источник скачивания не назван (§3.7)');
    expect(find.text(kFfmpegCancel), findsOneWidget);
    expect(find.text(kFfmpegInstall), findsOneWidget);
    expect(facade.ffmpegCalls.isEmpty, true,
        reason: 'ffmpeg_start ушёл без явного нажатия человека (§3.7)');
  });

  testWidgets('право server_config подписано до запроса', (tester) async {
    final facade = FakeFacade(scopes: const <String>['read', 'watch'],
        ffmpegState: kFfAbsent);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tester.tap(find.descendant(of: find.byType(Dialog),
        matching: find.byType(FilledButton)));
    await tester.pumpAndSettle();
    expect(facade.ffmpegCalls.isEmpty, true,
        reason: 'ffmpeg_start ушёл без права server_config: качал бы чужой ключ');
    expect(find.textContaining('право не выдано сервером'), findsOneWidget,
        reason: 'отказ права не назван текстом i18n http.scope');
  });

  testWidgets('установка: проводка ffmpeg_start, ход из poll и таймер опроса',
      (tester) async {
    final facade = FakeFacade(scopes: kServerConfigScopes, ffmpegState: kFfAbsent);
    await pumpCard(tester, facade);
    final pollsBefore = facade.calls.where((String c) => c == 'poll').length;
    await openOverlay(tester);
    await tester.ensureVisible(find.descendant(of: find.byType(Dialog),
        matching: find.byType(FilledButton)));
    await tester.tap(find.descendant(of: find.byType(Dialog),
        matching: find.byType(FilledButton)));
    await tester.pumpAndSettle();
    expect(facade.ffmpegCalls, <String>['ffmpeg_start'],
        reason: 'проводка установки не ffmpeg_start (app/gui.py: ffmpeg_start)');
    expect(find.text('${kFfmpegDownloading}0$kFfmpegPercent'), findsOneWidget,
        reason: 'ход установки не назван: человек не видит, что качается');
    expect(find.text(kFfmpegPhases['start']!), findsOneWidget,
        reason: 'фаза «начинаем» не названа (канон phases)');
    await tester.pump(const Duration(milliseconds: 500));
    await _pump(tester);
    expect(facade.calls.where((String c) => c == 'poll').length,
        greaterThan(pollsBefore),
        reason: 'ход не перечитывается тем же опросом: процент завис бы на старом');
  });

  testWidgets('установка уже идёт: отказ назван текстом бэкенка',
      (tester) async {
    final facade = FakeFacade(scopes: kServerConfigScopes, ffmpegState: kFfAbsent,
        ffmpegBusy: true);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tester.tap(find.descendant(of: find.byType(Dialog),
        matching: find.byType(FilledButton)));
    await tester.pumpAndSettle();
    expect(find.textContaining('Установка ffmpeg уже идёт'), findsOneWidget,
        reason: 'busy отказ показан молча: вторая установка выглядела бы started');
  });

  testWidgets('ход установки: фаза и процент из снимка, диалог ведёт на «Остановить»',
      (tester) async {
    final facade = FakeFacade(scopes: kServerConfigScopes, ffmpegState: kFfRunning);
    await pumpCard(tester, facade);
    expect(find.text('${kFfmpegDownloading}40$kFfmpegPercent'), findsOneWidget);
    expect(find.text('скачиваем'), findsOneWidget);
    await openOverlay(tester);
    expect(find.text(kFfmpegStop), findsOneWidget,
        reason: 'установка не имеет «Остановить» (канон data-ffmpeg="stop")');
    expect(find.text(kFfmpegInstall), findsNothing,
        reason: 'кнопка скачивания вернулась во время установки: началась бы вторая');
    await tester.tap(find.descendant(of: find.byType(Dialog),
        matching: segmentsText(kFfmpegStop)));
    await tester.pumpAndSettle();
    expect(facade.ffmpegCalls, <String>['ffmpeg_stop'],
        reason: 'проводка остановки не ffmpeg_stop (app/gui.py: ffmpeg_stop)');
    expect(find.text(kFfmpegAbsent), findsOneWidget,
        reason: 'состояние после остановки не перечитано: «скачивается» висело бы');
  });

  testWidgets('найденный ffmpeg: путь назван, скачивания нет', (tester) async {
    final facade = FakeFacade(scopes: kServerConfigScopes, ffmpegState: kFfFound);
    await pumpCard(tester, facade);
    expect(find.textContaining(kFfmpegFound), findsOneWidget,
        reason: 'найденный ffmpeg не назван путём (канон span)');
    expect(find.text(kTranscodeAbsentNote), findsNothing,
        reason: 'пометка «перекодировка недоступна» показана при установленном ffmpeg');
    await openOverlay(tester);
    expect(find.text(kFfmpegClose), findsOneWidget);
    expect(find.text(kFfmpegInstall), findsNothing,
        reason: 'качать повторно при найденном инструменте - лишняя загрузка (§3.7)');
  });

  testWidgets('ошибка установки названа текстом и «Повторить» ведёт цель',
      (tester) async {
    final facade = FakeFacade(scopes: kServerConfigScopes, ffmpegState: kFfFailed);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    expect(find.textContaining('${kFfmpegFailed}gyan.dev не отвечает'), findsOneWidget,
        reason: 'ошибка установки показана молча: карточка выглядела бы «не установлен»');
    expect(find.text(kFfmpegRetry), findsOneWidget,
        reason: 'ошибочная установка не имеет «Повторить» (канон 2188)');
    await tester.tap(find.descendant(of: find.byType(Dialog),
        matching: segmentsText(kFfmpegRetry)));
    await tester.pumpAndSettle();
    expect(facade.ffmpegCalls, <String>['ffmpeg_start'],
        reason: '«Повторить» не провёл ffmpeg_start');
  });

  testWidgets('установка завершилась: успех назван, таймер перечитывает poll',
      (tester) async {
    final facade = FakeFacade(scopes: kServerConfigScopes, ffmpegState: kFfRunning,
        ffmpegNext: kFfDone);
    await pumpCard(tester, facade);
    expect(find.text('${kFfmpegDownloading}40$kFfmpegPercent'), findsOneWidget);
    await tester.pump(const Duration(milliseconds: 500));
    await _pump(tester);
    expect(find.textContaining(kFfmpegInstalled), findsOneWidget,
        reason: 'завершение установки молча: канон называет «FFmpeg установлен»');
    expect(find.textContaining(kFfmpegFound), findsOneWidget,
        reason: 'состояние после done не перечитано: путь не показан');
  });

  testWidgets('карточка встроена в карточку настроек без заглушки',
      (tester) async {
    final facade = FakeFacade(scopes: kServerConfigScopes, ffmpegState: kFfFound);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade)),
    ));
    await _pump(tester);
    expect(find.byType(FfmpegCard), findsOneWidget,
        reason: 'transient-виджет ffmpeg не построен: GPL-инструмент не виден (§3.7)');
    expect(find.text('Скачать ffmpeg'), findsOneWidget,
        reason: 'подпись кнопки из схемы (action_label) не напечатана');
    expect(kSettingsWidgetsBuilt.contains('_ffmpeg'), true);
    expect(kSettingsWidgetsNotBuilt.containsKey('_ffmpeg'), false,
        reason: 'построенный виджет имеет заглушку - она пряжет карточку');
    expect(kSettingsWidgetsNotBuilt.length, 3,
        reason: 'заглушек виджетов не 3: построенный виджет имеет заглушку');
  });
}
