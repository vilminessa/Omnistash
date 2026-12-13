import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/library_view.dart';
import 'package:omnistash_ui/platform_tabs.dart';
import 'package:omnistash_ui/queue_view.dart';
import 'package:omnistash_ui/settings.dart';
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

    // Пустая очередь ведёт в библиотеку (M4): переход подключён оболочкой,
    // а не оставлен мёртвой кнопкой.
    await tester.tap(find.byKey(const ValueKey<String>('queue-open-library')));
    await _pump(tester);
    expect(find.text('Клип 0'), findsOneWidget,
        reason: 'кнопка пустой очереди не вернула в библиотеку');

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
    // Вкладка построена на W3 шаг 1: карточка настроек вместо заглушки.
    // Карточки полей (доступ, хранилища, ffmpeg, аккаунты, метаданные,
    // участники) живут внутри неё секциями (M2: одна открытая секция -
    // навигация и проводка отдельных карточек сверяются settings_test и
    // тестами карточек, а не рядом вкладок).
    expect(find.byType(SettingsHome), findsOneWidget,
        reason: 'вкладка настроек не построена: заглушка вместо карточки');
    expect(find.textContaining('не построен'), findsNothing,
        reason: 'заглушки transient-виджетов остались под построенной карточкой');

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

  // -- M3: единый язык вкладок ----------------------------------------------

  testWidgets('площадки не входят в основной ряд вкладок', (tester) async {
    final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0)],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(find.byType(Tab), findsNWidgets(kTabLabels.length),
        reason: 'вкладки площадок смешаны с основными в одном TabBar - '
            'два языка вкладок в одном ряду (M3)');
    expect(find.byType(PlatformTabsBar), findsOneWidget,
        reason: 'ряд площадок не отрисован отдельно под основными вкладками');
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
