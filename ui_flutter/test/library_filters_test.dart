/// Поиск и фильтры библиотеки (W6, паритет-1): канон toolbar
/// ui_src/index.html:94-136 и `ensureRange` ui_src/app.js:3341-3365.
///
/// Что сверяется через FakeFacade (он пишет тела запросов):
///   * поиск коалесится debounce 260 мс и уходит полем `query` в ОДИН запрос;
///   * `query` есть во всех трёх запросах страницы: первая, догрузка,
///     перечитывание;
///   * статус, минимальный рейтинг, тип дорожки и тег чипса уходят теми же
///     полями, что у канона (`status`, `rating_min`, `media_kind`, `tag`), а
///     `exclude_adult: true` стоит в общем списке всегда;
///   * чипсы тегов - ответ `tags_popular {limit: 40}`;
///   * счётчики статусов - из снимка poll.stats.by_status; непрочитанный
///     снимок не выдаётся нулями (§8).
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/library_filter.dart' show kStatusLabels;
import 'package:omnistash_ui/library_view.dart';
import 'package:omnistash_ui/tiles.dart' show kViewListLabel;

import 'fake_facade.dart';
import 'harness.dart';

Future<void> pumpLibrary(WidgetTester tester, FakeFacade facade) async {
  await tester.pumpWidget(OmnistashApp(facade: facade));
  await pumpFrames(tester);
}

/// Ввод в поиск и ожидание срока debounce: до срока запроса нет, после -
/// ровно один.
Future<void> search(WidgetTester tester, String text) async {
  await tester.enterText(find.byKey(const Key('library-search')), text);
  await tester.pump(const Duration(milliseconds: kSearchDebounceMs));
  await tester.pump();
}

/// Раскрыть панель фильтров: одна строка фильтров держит поиск, вид и кнопку
/// «Фильтры (N) ▾», а статус/рейтинг/тип/теги живут в раскрываемой панели.
Future<void> openFilters(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('filters-toggle')));
  await tester.pump();
}

/// Открыть селект фильтра и выбрать подпись: меню - маршрут с анимацией,
/// поэтому кадры фиксированные (pumpAndSettle не завершится с таймером poll).
/// Шапка библиотеки прокручивается, поэтому цель сначала показывается.
Future<void> pick(WidgetTester tester, Key select, String label) async {
  await tester.ensureVisible(find.byKey(select));
  await tester.pump();
  await tester.tap(find.byKey(select));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 300));
  await tester.tap(find.text(label).last);
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 300));
  await pumpFrames(tester);
}

void main() {
  testWidgets('поиск: debounce 260 мс, затем один запрос с query',
      (tester) async {
    final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0)],
    ]);
    await pumpLibrary(tester, facade);
    final int before = facade.listRequests.length;

    await tester.enterText(find.byKey(const Key('library-search')), 'кли');
    await tester.pump(const Duration(milliseconds: 100));
    expect(facade.listRequests.length, before,
        reason: 'ввод ушёл на сервер до срока debounce');

    // Серия правок внутри срока - один запрос, последний текст.
    await tester.enterText(find.byKey(const Key('library-search')), 'клип');
    await tester.pump(const Duration(milliseconds: 100));
    expect(facade.listRequests.length, before,
        reason: 'серия правок не коалесится в один запрос');

    await tester.pump(const Duration(milliseconds: kSearchDebounceMs));
    await tester.pump();
    expect(facade.listRequests.length, before + 1,
        reason: 'после срока debounce поиск не переспрошен ровно один раз');
    expect(facade.listRequests.last['query'], 'клип',
        reason: 'текст поиска не ушёл полем query (канон ensureRange)');
  });

  testWidgets('query есть в первой странице, догрузке и перечитывании',
      (tester) async {
    final facade = FakeFacade(total: 250, pages: <List<Map<String, Object?>>>[
      List<Map<String, Object?>>.generate(kPageLimit, (i) => row(i)),
      List<Map<String, Object?>>.generate(250 - kPageLimit,
          (i) => row(kPageLimit + i)),
    ]);
    await pumpLibrary(tester, facade);
    await search(tester, 'икс');
    final int afterSearch = facade.listRequests.length;
    expect(facade.listRequests.last['query'], 'икс');
    expect(facade.listRequests.last['offset'], 0);

    // Перечитывание: выбор строки и «Скачать» панели выделения перечитывает
    // загруженные страницы тем же набором фильтров.
    final Finder check = find
        .descendant(of: find.byType(ListView), matching: find.byType(Checkbox))
        .first;
    await tester.ensureVisible(check);
    await tester.pump();
    await tester.tap(check);
    await pumpFrames(tester);
    final int beforeReload = facade.listRequests.length;
    await tester.ensureVisible(find.text('Скачать'));
    await tester.pump();
    await tester.tap(find.text('Скачать'));
    await pumpFrames(tester);
    expect(facade.listRequests.length, greaterThan(beforeReload),
        reason: 'перечитывание страниц не сделало ни одного запроса');
    expect(facade.listRequests.last['offset'], 0,
        reason: 'перечитывание не просит первую страницу заново');

    // Догрузка: край списка с «Ещё» - тот же путь, что в library_view_test.
    await tester.drag(find.byType(ListView), const Offset(0.0, -2500.0));
    await pumpFrames(tester);
    await tester.drag(find.byType(ListView), const Offset(0.0, -2500.0));
    await pumpFrames(tester);
    await tester.tap(find.text('Ещё (${250 - kPageLimit})'));
    await pumpFrames(tester);
    expect(facade.listRequests.last['offset'], kPageLimit,
        reason: 'догрузка не запросила вторую страницу');

    final List<Map<String, Object?>> after =
        facade.listRequests.skip(afterSearch).toList();
    expect(after.map((Map<String, Object?> r) => r['query']).toSet(), <Object?>{'икс'},
        reason: 'не все запросы после поиска несут query: '
            '${after.map((r) => r['query']).toList()}');
    expect(after.map((Map<String, Object?> r) => r['exclude_adult']).toSet(),
        <Object?>{true},
        reason: 'общий список запрошен без exclude_adult (канон app.js:3354)');
  });

  testWidgets('статус, рейтинг и тип дорожки уходят полями канона',
      (tester) async {
    final facade = FakeFacade(
        total: 1,
        stats: statsFixture(byStatus: <String, Object?>{'downloaded': 7}),
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await pumpLibrary(tester, facade);
    await openFilters(tester);

    await pick(tester, const Key('filter-status'), '${kStatusLabels['downloaded']} (7)');
    expect(facade.listRequests.last['status'], 'downloaded',
        reason: 'статус не ушёл полем status');

    await pick(tester, const Key('filter-rating'), 'рейтинг ≥ 3');
    expect(facade.listRequests.last['rating_min'], '3',
        reason: 'минимальный рейтинг не ушёл полем rating_min');

    await pick(tester, const Key('filter-media'), 'только аудио');
    expect(facade.listRequests.last['media_kind'], 'audio',
        reason: 'тип дорожки не ушёл полем media_kind');
    // Прежние фильтры не теряются: каждый запрос несёт весь набор.
    expect(facade.listRequests.last['status'], 'downloaded');
    expect(facade.listRequests.last['rating_min'], '3');

    await pick(tester, const Key('filter-status'), kStatusFilterAny);
    expect(facade.listRequests.last['status'], '',
        reason: 'снятый статус остался в запросе');
  });

  testWidgets('чипсы тегов: tags_popular {limit: 40}, тег уходит в запрос',
      (tester) async {
    final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0)],
    ]);
    await pumpLibrary(tester, facade);
    await openFilters(tester);

    expect(facade.tagsRequests, contains(equals(<String, Object?>{'limit': 40})),
        reason: 'чипсы не спросили tags_popular с лимитом канона (app.js:6037)');
    expect(find.widgetWithText(ChoiceChip, 'lofi (4)'), findsOneWidget,
        reason: 'тег из ответа не показан подписью name (n) канона');

    final Finder tagChip = find.widgetWithText(ChoiceChip, 'lofi (4)');
    await tester.ensureVisible(tagChip);
    await tester.pump();
    await tester.tap(tagChip);
    await pumpFrames(tester);
    expect(facade.listRequests.last['tag'], 'lofi',
        reason: 'выбранный тег не ушёл полем tag');

    final Finder allChip = find.widgetWithText(ChoiceChip, kLibTagsAll);
    await tester.ensureVisible(allChip);
    await tester.pump();
    await tester.tap(allChip);
    await pumpFrames(tester);
    expect(facade.listRequests.last['tag'], '',
        reason: 'чипс «все» не снял фильтр тега');
  });

  testWidgets('непрочитанные счётчики статусов не выданы нулями',
      (tester) async {
    // stats в poll нет: снимок не прочитан - подписи статусов без чисел (§8).
    final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0)],
    ]);
    await pumpLibrary(tester, facade);
    await openFilters(tester);
    await tester.tap(find.byKey(const Key('filter-status')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));

    expect(find.text(kStatusLabels['known']!), findsWidgets,
        reason: 'статус не назван без снимка stats');
    expect(find.text('${kStatusLabels['known']} (0)'), findsNothing,
        reason: 'непрочитанный снимок stats выдан нулевым счётчиком');
    await tester.tap(find.text(kStatusFilterAny).last);
    await tester.pump();
  });

  testWidgets('только право read: фильтры работают, отказа прав нет',
      (tester) async {
    final facade = FakeFacade(
        scopes: <String>['read'],
        total: 1,
        stats: statsFixture(),
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await pumpLibrary(tester, facade);
    await search(tester, 'клип');

    expect(facade.listRequests.last['query'], 'клип');
    expect(find.textContaining('не выдан скоуп'), findsNothing,
        reason: 'чтению списка достаточно права read - отказ назван зря');
    expect(facade.tagsRequests, isNotEmpty,
        reason: 'чипсы не читаются под правом read');
  });

  // -- счётчики шапки (W6, паритет-1): канон renderStats ---------------------

  testWidgets('подвал называет три счётчика канона из poll.stats',
      (tester) async {
    final facade = FakeFacade(
        total: 1,
        stats: statsFixture(
            total: 1234, downloaded: 10, queued: 3, playlists: 4,
            channels: 5, bytes: 1572864),
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await pumpLibrary(tester, facade);

    // Числа канона читаются из снимка: подписи те же, группы разрядов -
    // неразрывным пробелом (toLocaleString("ru-RU")), объём - humanSize.
    expect(find.text('Всего 1\u00A0234'), findsOneWidget,
        reason: 'счётчик total не показан подписью канона');
    expect(find.text('В очереди 3'), findsOneWidget,
        reason: 'счётчик queued не показан');
    expect(find.text('Объём 1.5 МиБ'), findsOneWidget,
        reason: 'объём не показан единицами humanSize канона');
    // Остальные числа канона не потеряны: kStatsCounters держит их
    // источник, а живут они в дереве (плейлисты, каналы) и очереди (скачано).
    expect(kStatsCounters.map((({String label, String key}) c) => c.key),
        <String>['total', 'downloaded', 'queued', 'playlists', 'channels',
          'bytes'],
        reason: 'источник счётчиков потерял числа канона renderStats');
    expect(find.text('Скачано 10'), findsNothing,
        reason: 'компактная строка подвала дублирует число очереди');
    expect(find.text('Плейлистов 4'), findsNothing,
        reason: 'компактная строка подвала дублирует число дерева');
    expect(find.text('Каналов 5'), findsNothing,
        reason: 'компактная строка подвала дублирует число дерева');
  });

  testWidgets('непрочитанный снимок stats назван, а не нулями',
      (tester) async {
    final facade = FakeFacade(total: 0);
    await pumpLibrary(tester, facade);

    expect(find.text(kStatsUnread), findsOneWidget,
        reason: 'непрочитанный снимок stats не назван');
    expect(find.text('Всего 0'), findsNothing,
        reason: 'непрочитанное выдано нулевым счётчиком');
  });

  testWidgets('отказ снимка stats назван каналом статуса', (tester) async {
    final facade = FakeFacade(total: 0, statsRefusal: 'нет права read');
    await pumpLibrary(tester, facade);

    expect(find.textContaining('нет права read'), findsOneWidget,
        reason: 'отказ poll не назван его текстом в канале статуса (§8)');
    expect(find.text(kStatsUnread), findsOneWidget,
        reason: 'непрочитанный снимок stats выдан за прочитанный');
  });

  // -- одна строка фильтров (S2 UX-аудита) ------------------------------------

  testWidgets('поиск видим всегда, панель фильтров раскрывается кнопкой',
      (tester) async {
    final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0)],
    ]);
    await pumpLibrary(tester, facade);

    expect(find.byKey(const Key('library-search')), findsOneWidget,
        reason: 'поиск скрылся вместе с панелью - он обязан быть видим всегда');
    expect(find.byKey(const Key('filter-status')), findsNothing,
        reason: 'панель фильтров раскрыта по умолчанию - строка должна быть одна');
    expect(find.text(kViewListLabel), findsOneWidget,
        reason: 'переключатель вида не в той же строке фильтров');

    await openFilters(tester);
    expect(find.byKey(const Key('filter-status')), findsOneWidget);
    expect(find.byKey(const Key('filter-rating')), findsOneWidget);
    expect(find.byKey(const Key('filter-media')), findsOneWidget);
    expect(find.widgetWithText(ChoiceChip, kLibTagsAll), findsOneWidget,
        reason: 'чипсы тегов не в панели фильтров');

    await tester.tap(find.byKey(const Key('filters-toggle')));
    await tester.pump();
    expect(find.byKey(const Key('filter-status')), findsNothing,
        reason: 'повторное нажатие не свернуло панель');
  });

  testWidgets('активный фильтр - чипс «фильтр: значение» с крестиком',
      (tester) async {
    final facade = FakeFacade(
        total: 1,
        stats: statsFixture(byStatus: <String, Object?>{'downloaded': 7}),
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await pumpLibrary(tester, facade);
    await openFilters(tester);

    await pick(tester, const Key('filter-status'),
        '${kStatusLabels['downloaded']} (7)');
    expect(find.widgetWithText(InputChip, 'статус: ${kStatusLabels['downloaded']}'),
        findsOneWidget,
        reason: 'активный статус не показан чипсом «фильтр: значение»');
    expect(find.text('Фильтры (1) ▴'), findsOneWidget,
        reason: 'кнопка не считает активные фильтры');

    // Крестик чипса снимает ровно один фильтр (глиф удаления - Icon чипа,
    // его имя зависит от Material-версии SDK).
    final Finder deleteIcon = find.descendant(
        of: find.byType(InputChip), matching: find.byType(Icon)).first;
    await tester.ensureVisible(deleteIcon);
    await tester.pump();
    await tester.tap(deleteIcon);
    await pumpFrames(tester);
    expect(facade.listRequests.last['status'], '',
        reason: 'крестик чипса не снял статус из запроса');
    expect(find.byType(InputChip), findsNothing);
  });

  testWidgets('«Сбросить» снимает все фильтры и поиск', (tester) async {
    final facade = FakeFacade(
        total: 1,
        stats: statsFixture(byStatus: <String, Object?>{'downloaded': 7}),
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await pumpLibrary(tester, facade);
    await search(tester, 'клип');
    await openFilters(tester);
    await pick(tester, const Key('filter-status'),
        '${kStatusLabels['downloaded']} (7)');
    await pick(tester, const Key('filter-rating'), 'рейтинг ≥ 3');
    expect(find.byType(InputChip), findsNWidgets(2));

    final Finder clear = find.byKey(const Key('clear-filters'));
    await tester.ensureVisible(clear);
    await tester.pump();
    await tester.tap(clear);
    await pumpFrames(tester);
    expect(find.byType(InputChip), findsNothing,
        reason: 'чипсы активных фильтров остались после сброса');
    final Map<String, Object?> last = facade.listRequests.last;
    expect(last['status'], '', reason: 'сброс не снял статус');
    expect(last['rating_min'], isNull, reason: 'сброс не снял рейтинг');
    expect(last['query'], '', reason: 'сброс не очистил поиск');
    expect(tester.widget<TextField>(
            find.byKey(const Key('library-search'))).controller!.text, '',
        reason: 'поле поиска осталось с прежним текстом');
  });
}
