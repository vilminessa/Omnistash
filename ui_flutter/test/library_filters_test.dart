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

/// Открыть селект фильтра и выбрать подпись: меню - маршрут с анимацией,
/// поэтому кадры фиксированные (pumpAndSettle не завершится с таймером poll).
Future<void> pick(WidgetTester tester, Key select, String label) async {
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

    expect(facade.tagsRequests, contains(equals(<String, Object?>{'limit': 40})),
        reason: 'чипсы не спросили tags_popular с лимитом канона (app.js:6037)');
    expect(find.widgetWithText(ChoiceChip, 'lofi (4)'), findsOneWidget,
        reason: 'тег из ответа не показан подписью name (n) канона');

    await tester.tap(find.widgetWithText(ChoiceChip, 'lofi (4)'));
    await pumpFrames(tester);
    expect(facade.listRequests.last['tag'], 'lofi',
        reason: 'выбранный тег не ушёл полем tag');

    await tester.tap(find.widgetWithText(ChoiceChip, kLibTagsAll));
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

  testWidgets('шапка называет шесть счётчиков канона из poll.stats',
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
    expect(find.text('Скачано 10'), findsOneWidget,
        reason: 'счётчик downloaded не показан');
    expect(find.text('В очереди 3'), findsOneWidget,
        reason: 'счётчик queued не показан');
    expect(find.text('Плейлистов 4'), findsOneWidget,
        reason: 'счётчик playlists не показан');
    expect(find.text('Каналов 5'), findsOneWidget,
        reason: 'счётчик channels не показан');
    expect(find.text('Объём 1.5 МиБ'), findsOneWidget,
        reason: 'объём не показан единицами humanSize канона');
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

  testWidgets('отказ снимка stats назван текстом сервера', (tester) async {
    final facade = FakeFacade(total: 0, statsRefusal: 'нет права read');
    await pumpLibrary(tester, facade);

    expect(
        find.descendant(
            of: find.byKey(const ValueKey<String>('head-stats')),
            matching: find.text('нет права read')),
        findsOneWidget,
        reason: 'отказ poll не назван его текстом в шапке (§8)');
  });
}
