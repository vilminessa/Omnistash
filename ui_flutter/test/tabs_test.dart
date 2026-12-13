import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/account_card.dart';
import 'package:omnistash_ui/ffmpeg_card.dart';
import 'package:omnistash_ui/library_view.dart';
import 'package:omnistash_ui/peers_card.dart';
import 'package:omnistash_ui/queue_view.dart';
import 'package:omnistash_ui/refresh_card.dart';
import 'package:omnistash_ui/settings.dart';
import 'package:omnistash_ui/serve_card.dart';
import 'package:omnistash_ui/storages_card.dart';
import 'package:omnistash_ui/sync_view.dart';
import 'package:omnistash_ui/tabs.dart';

import 'fake_facade.dart';

Future<void> _pump(WidgetTester tester) async {
  // Библиотека опрашивает poll каждые kPollIntervalMs; переход табов
  // анимируется - кадры фиксированные, pumpAndSettle с таймером не завершится.
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 300));
  await tester.pump(Duration(milliseconds: kPollIntervalMs));
}

void main() {
  testWidgets('табы: четыре подписи в канонном порядке, активная вкладка выбрана',
      (tester) async {
    final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0)],
    ]);
    final handle = tester.ensureSemantics();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(kTabLabels, <String>['Библиотека', 'Синхронизация', 'Очередь', 'Настройки'],
        reason: 'порядок табов не тот, что значения TAB_RU в ui_src/app.js:5739');
    expect(find.byType(TabBar), findsOneWidget);
    expect(find.byType(Tab), findsNWidgets(kTabLabels.length));
    expect(find.byType(LibraryHome), findsOneWidget,
        reason: 'первая вкладка не построена: заглушка вместо фасада');

    // Эквивалент aria tablist/tab (TabBar строит роли сам): активная вкладка
    // названа выбранной, а не «подсвечена молча».
    final activeFlags =
        tester.getSemantics(find.byType(Tab).first).flagsCollection;
    expect(activeFlags.isSelected.toBoolOrNull(), true,
        reason: 'активная вкладка не названа selected - AT не скажет «выбран»');

    expect(find.textContaining('не построен'), findsNothing,
        reason: 'заглушки не построенных вкладок рисуются на активной вкладке');
    handle.dispose();
  });

  testWidgets('вкладки называют построенные экраны и не притворяются пустыми',
      (tester) async {
    final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0)],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    await tester.tap(find.text('Очередь'));
    await _pump(tester);
    expect(find.byType(QueueHome), findsOneWidget,
        reason: 'вкладка очереди не построена: заглушка вместо панели W6');
    expect(find.text(kQueueEmpty), findsOneWidget,
        reason: 'пустая очередь канона не названа: экран молчит');
    expect(find.textContaining('не построен'), findsNothing,
        reason: 'заглушка рисуется на построенной вкладке очереди');
    expect(find.text('Клип 0'), findsNothing,
        reason: 'панель библиотеки рисуется на вкладке очереди');

    await tester.tap(find.text('Синхронизация'));
    await _pump(tester);
    expect(find.byType(SyncHome), findsOneWidget,
        reason: 'вкладка синхронизации не построена: заглушка вместо панели W6');
    expect(find.text(kSourcesEmpty), findsOneWidget,
        reason: 'пустой список источников канона не назван: экран молчит');
    expect(find.textContaining('не построен'), findsNothing,
        reason: 'заглушка рисуется на построенной вкладке синхронизации');

    await tester.tap(find.text('Настройки'));
    await _pump(tester);
    // Вкладка построена на W3 шаг 1: карточка настроек вместо заглушки;
    // карточка доступа по HTTPS построена на W3b шаг 2, карточка хранилищ -
    // на W3b шаг 3, установка ffmpeg - на W3b шаг 4, аккаунты Google и OAuth -
    // на W3b шаг 5, метаданные с площадки - на W3b шаг 6, участники - на
    // W3c шаг 1: заглушек transient-виджетов 0, остаточки диалога участников
    // (SAS, каталоги, wormhole) названы капшонами с волной внутри карточки.
    expect(find.byType(SettingsHome), findsOneWidget,
        reason: 'вкладка настроек не построена: заглушка вместо карточки');
    expect(find.byType(ServeAccessCard), findsOneWidget,
        reason: 'карточка доступа по HTTPS не встроена: §5 и §7 не видны у сервера');
    expect(find.byType(StoragesCard), findsOneWidget,
        reason: 'карточка хранилищ не встроена: §8 (путь, доступность, отвязка) не видны');
    expect(find.byType(FfmpegCard), findsOneWidget,
        reason: 'карточка ffmpeg не встроена: §3.7 (качает человек по кнопке) не видна');
    expect(find.byType(AccountCard), findsOneWidget,
        reason: 'карточка аккаунтов не встроена: §2 (OAuth в браузере сервера, куки в запросе) не видны');
    expect(find.byType(RefreshMetaCard), findsOneWidget,
        reason: 'карточка метаданных не встроена: §8 (ход обхода из poll) не виден');
    expect(find.byType(PeersCard), findsOneWidget,
        reason: 'карточка участников не встроена: §4 (право mesh) и §8 (статусы) не видны');
    expect(find.textContaining('не построен'), findsNothing,
        reason: 'заглушки transient-виджетов остались под построенными карточками: '
            'остаточки диалога участников живут внутри карточки (видны при '
            'открытии диалога), а не на вкладке');

    // Возврат на построенную вкладку: библиотека снова читает фасад.
    // Тап по подписи валидирован через TabBar: карточка настроек на активной
    // вкладке держит свой заголовок «Библиотека» (секция зеркала).
    await tester.tap(find.descendant(of: find.byType(TabBar),
        matching: find.text('Библиотека')));
    await _pump(tester);
    expect(find.text('Клип 0'), findsOneWidget,
        reason: 'возврат на вкладку библиотеки не показал список');
    expect(find.textContaining('не построен'), findsNothing,
        reason: 'заглушки рисуются поверх построенной библиотеки');
  });

  // -- бейдж очереди (W6, паритет-1) ----------------------------------------

  testWidgets('бейдж «Очередь» - число queued, при нуле скрыт', (tester) async {
    final facade = FakeFacade(
        total: 0, stats: statsFixture(queued: 3));
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    final Finder badge = find.byKey(const ValueKey<String>(kQueueBadgeKey));
    expect(badge, findsOneWidget,
        reason: 'бейдж очереди не появился при queued > 0');
    expect(find.descendant(of: badge, matching: find.text('3')),
        findsOneWidget,
        reason: 'бейдж не называет число строк в очереди');

    // Следующий снимок poll: очередь пуста - бейдж скрыт (канон hidden).
    final empty = FakeFacade(total: 0, stats: statsFixture(queued: 0));
    await tester.pumpWidget(OmnistashApp(facade: empty));
    await _pump(tester);
    expect(find.byKey(const ValueKey<String>(kQueueBadgeKey)), findsNothing,
        reason: 'бейдж с нулём показан - канон прячет его (hidden = !queued)');
  });

  testWidgets('непрочитанный снимок не рисует бейдж', (tester) async {
    // poll без поля stats: счётчик не прочитан - бейдж не выдумывается (§8).
    final facade = FakeFacade(total: 0);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(find.byKey(const ValueKey<String>(kQueueBadgeKey)), findsNothing,
        reason: 'бейдж выдуман из непрочитанного снимка');
  });
}
