/// Вкладки площадок и панель площадки (W6, Ш1.7).
///
/// Что сверяет тест (через OmnistashApp и FakeFacade - проводка пишется):
///   * вкладки - только реально пришедшие площадки с контентом, не скрытые;
///     взрослая не появляется без 18+ и флага (чистая проверка фильтра);
///   * ответ без поля platforms назван непрочитанным, а не пустым рядом;
///   * список площадки - `list_videos` с platform/query/tag/order/offset/
///     limit 100 (канон phLoad), поиск коалесится, тег и сортировка меняют
///     запрос, догрузка идёт с offset = показанные строки;
///   * отказ списка назван его текстом, непрочитанные rows/total не
///     выдаются за пустую библиотеку;
///   * сегмент «Каталог» строит CatalogView.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/catalog_view.dart';
import 'package:omnistash_ui/library_view.dart'
    show kFiltersCollapseGlyph, kFiltersExpandGlyph;
import 'package:omnistash_ui/platform_tabs.dart';

import 'fake_facade.dart';

Future<void> _pump(WidgetTester tester) async {
  // Библиотека опрашивает poll каждые kPollIntervalMs; переход вкладок
  // анимируется - кадры фиксированные (pumpAndSettle с таймером не завершится).
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 300));
  await tester.pump(const Duration(milliseconds: 500));
}

FakeFacade _facade({
  List<Map<String, Object?>> platforms = kFakePlatforms,
  bool platformsUnread = false,
  String? platformsRefusal,
  int total = 0,
  List<List<Map<String, Object?>>> pages = const <List<Map<String, Object?>>>[],
  bool listNoRows = false,
  String? refusal,
  List<Map<String, Object?>> tags = kFakeTags,
}) =>
    FakeFacade(
      platformRows: platforms,
      platformsUnread: platformsUnread,
      platformsRefusal: platformsRefusal,
      total: total,
      pages: pages,
      listNoRows: listNoRows,
      refusal: refusal,
      tagRows: tags,
    );

Future<FakeFacade> _openYouTube(WidgetTester tester, FakeFacade facade) async {
  await tester.pumpWidget(OmnistashApp(facade: facade));
  await _pump(tester);
  await tester.tap(find.text('YouTube'));
  await _pump(tester);
  return facade;
}

void main() {
  test('фильтр площадок: контент, не скрыта, взрослая только при 18+', () {
    const PlatformInfo empty = PlatformInfo(id: 'a', label: 'A', count: 0);
    const PlatformInfo hidden =
        PlatformInfo(id: 'b', label: 'B', count: 3, hidden: true);
    const PlatformInfo adult = PlatformInfo(id: 'c', label: 'C', adult: true, count: 3);
    const PlatformInfo shown = PlatformInfo(id: 'd', label: 'D', count: 3);
    expect(
        visiblePlatforms(<PlatformInfo>[empty, hidden, adult, shown],
            adultVisible: false),
        <PlatformInfo>[shown]);
    expect(
        visiblePlatforms(<PlatformInfo>[empty, hidden, adult, shown],
            adultVisible: true),
        <PlatformInfo>[adult, shown]);
  });

  testWidgets('вкладки площадок: пришедшие с контентом, без скрытых и взрослых',
      (tester) async {
    final facade = _facade(platforms: <Map<String, Object?>>[
      <String, Object?>{
        'id': 'youtube', 'label': 'YouTube', 'adult': false, 'count': 5,
        'hidden': false, 'catalog': true, 'channels': true,
      },
      <String, Object?>{
        'id': 'vk', 'label': 'VK', 'adult': false, 'count': 0,
        'hidden': false, 'catalog': false, 'channels': false,
      },
      <String, Object?>{
        'id': 'hiddenone', 'label': 'Скрытая', 'adult': false, 'count': 3,
        'hidden': true, 'catalog': false, 'channels': false,
      },
      <String, Object?>{
        'id': 'adultone', 'label': 'Взрослая X', 'adult': true, 'count': 3,
        'hidden': false, 'catalog': false, 'channels': false,
      },
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(find.text('YouTube'), findsOneWidget,
        reason: 'площадка с контентом не показана вкладом');
    expect(find.text('VK'), findsNothing,
        reason: 'площадка без строк показана - вкладка выдумана');
    expect(find.text('Скрытая'), findsNothing,
        reason: 'скрытая человеком площадка показана снова');
    expect(find.text('Взрослая X'), findsNothing,
        reason: 'взрослая площадка показана без подтверждения 18+ и флага');
    expect(find.byType(PlatformTabsBar), findsOneWidget);
  });

  testWidgets('ответ без поля platforms назван непрочитанным, а не пустым',
      (tester) async {
    final facade = _facade(platformsUnread: true);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(find.textContaining('platforms'), findsOneWidget,
        reason: 'непрочитанный список площадок не назван - пустой ряд '
            'выглядел бы «площадок нет» (§8)');
    expect(find.byType(PlatformTabsBar), findsNothing);
  });

  testWidgets('список площадки: канонный запрос list_videos и строки',
      (tester) async {
    final facade = _facade(
      total: 2,
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(1), row(2)],
      ],
    );
    await _openYouTube(tester, facade);

    final Map<String, Object?> request = facade.listRequests.last;
    expect(request['platform'], 'youtube',
        reason: 'список площадки не фильтруется площадкой (канон phLoad)');
    expect(request['limit'], kPlatformPageLimit,
        reason: 'страница площадки не 100 строк канона');
    expect(request['offset'], 0);
    expect(request['query'], '');
    expect(request['tag'], '');
    expect(request['order'], <String, Object?>{'col': 'date', 'dir': 'desc'},
        reason: 'порядок по умолчанию не date:desc канона');
    expect(find.text('Клип 1'), findsOneWidget);
    expect(find.text('найдено: 2'), findsOneWidget,
        reason: 'счётчик прочитанного списка не назван');
  });

  testWidgets('поиск коалесится и уходит query, тег - отдельным аргументом',
      (tester) async {
    final facade = await _openYouTube(tester, _facade(total: 1, pages: [
      <Map<String, Object?>>[row(1)],
    ]));
    final int before = facade.listRequests.length;
    await tester.enterText(find.byType(TextField).first, 'клип');
    await tester.pump();
    expect(facade.listRequests.length, before,
        reason: 'поиск ушёл на каждую букву без задержки канона');
    await tester.pump(const Duration(milliseconds: kPlatformSearchDebounceMs));
    await tester.pump();
    expect(facade.listRequests.last['query'], 'клип',
        reason: 'введённый запрос не ушёл в list_videos');

    // Секция тегов свёрнута по умолчанию (M4): чипсы внутри неё.
    expect(find.text('lofi (4)'), findsNothing,
        reason: 'свёрнутая секция всё равно держит чипсы');
    await tester.tap(
        find.byKey(const ValueKey<String>('platform-tags-toggle')));
    await tester.pump();
    await tester.tap(find.text('lofi (4)'));
    await _pump(tester);
    expect(facade.listRequests.last['tag'], 'lofi',
        reason: 'чипс тега не сузил список по тегу площадки');
  });

  testWidgets('секция тегов: бейдж числа и выбранный тег держит её открытой',
      (tester) async {
    final facade = await _openYouTube(tester, _facade(total: 1, pages: [
      <Map<String, Object?>>[row(1)],
    ]));
    // Бейдж - число пришедших тегов, не обещание: чипсов внутри ещё нет.
    expect(find.text('$kPlatformTagsTitle (2) $kFiltersExpandGlyph'),
        findsOneWidget,
        reason: 'заголовок секции не называет число тегов');
    await tester.tap(
        find.byKey(const ValueKey<String>('platform-tags-toggle')));
    await tester.pump();
    await tester.tap(find.text('lofi (4)'));
    await _pump(tester);
    // Выбранный тег не прячется при сворачивании.
    await tester.tap(
        find.byKey(const ValueKey<String>('platform-tags-toggle')));
    await tester.pump();
    expect(find.text('lofi (4)'), findsOneWidget,
        reason: 'активный фильтр спрятан в свёрнутой секции');
    expect(find.text('$kPlatformTagsTitle (2) $kFiltersCollapseGlyph'),
        findsOneWidget);
    expect(facade.listRequests.last['tag'], 'lofi');
  });

  testWidgets('поиск и сортировка - одна строка шапки', (tester) async {
    await _openYouTube(tester, _facade());
    final Rect search = tester.getRect(find.byType(TextField).first);
    final Rect sort = tester.getRect(find.byType(DropdownButton<String>));
    expect((search.center.dy - sort.center.dy).abs(),
        lessThan(search.height),
        reason: 'сортировка стоит отдельной полосой под поиском');
    expect(search.right, lessThanOrEqualTo(sort.left),
        reason: 'сортировка не рядом с поиском');
  });

  testWidgets('сортировка меняет order запроса', (tester) async {
    final facade = await _openYouTube(tester, _facade());
    await tester.tap(find.text('по дате (новые)'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('по просмотрам').last);
    await tester.pumpAndSettle();
    expect(facade.listRequests.last['order'],
        <String, Object?>{'col': 'views', 'dir': 'desc'},
        reason: 'выбор сортировки не повлиял на запрос списка');
  });

  testWidgets('догрузка идёт с offset = показанные строки', (tester) async {
    final List<Map<String, Object?>> first =
        List<Map<String, Object?>>.generate(100, (int i) => row(i));
    final facade = await _openYouTube(
      tester,
      _facade(total: 101, pages: <List<Map<String, Object?>>>[
        first,
        <Map<String, Object?>>[row(100)],
      ]),
    );
    expect(find.text(kPlatformMore), findsOneWidget,
        reason: 'строк меньше total, а догрузка не предложена');
    await tester.tap(find.text(kPlatformMore));
    await _pump(tester);
    expect(facade.listRequests.last['offset'], 100,
        reason: 'offset догрузки не равен числу показанных строк (канон '
            'ph-more: platState.offset = platState.rows.length)');
    expect(find.text(kPlatformMore), findsNothing,
        reason: 'после последней страницы догрузка осталась');
  });

  testWidgets('непрочитанные rows/total не выданы пустой библиотекой',
      (tester) async {
    await _openYouTube(tester, _facade(listNoRows: true));
    expect(find.text(kPlatformRowsPending), findsWidgets,
        reason: 'непрочитанный список назван причиной');
    expect(find.text(kPlatformEmpty), findsNothing,
        reason: 'непрочитанное выдано пустым списком - «Пока пусто» соврало бы');
  });

  testWidgets('отказ списка назван текстом сервера, а не пустотой',
      (tester) async {
    await _openYouTube(tester, _facade(refusal: 'сервер: список не отдан'));
    expect(find.text('сервер: список не отдан'), findsWidgets,
        reason: 'отказ list_videos не назван');
    expect(find.text(kPlatformEmpty), findsNothing,
        reason: 'отказ выдан пустым списком');
  });

  testWidgets('сегмент «Каталог» строит каталог площадки', (tester) async {
    await _openYouTube(tester, _facade());
    await tester.tap(find.text('Каталог'));
    await _pump(tester);
    expect(find.byType(CatalogView), findsOneWidget,
        reason: 'сегмент «Каталог» не построил каталог площадки');
  });

  // -- M3: единый язык вкладок ----------------------------------------------

  testWidgets('площадки - второй ряд под основными вкладками', (tester) async {
    await tester.pumpWidget(OmnistashApp(facade: _facade()));
    await _pump(tester);

    expect(find.byType(PlatformTabsBar), findsOneWidget);
    expect(
        tester.getTopLeft(find.byType(PlatformTabsBar)).dy,
        greaterThanOrEqualTo(tester.getBottomLeft(find.byType(TabBar)).dy),
        reason: 'ряд площадок стоит не под основным рядом - вкладки смешаны '
            'в одной строке');
  });

  testWidgets('открытая площадка: главный ряд без ложного selected, крошки',
      (tester) async {
    await _openYouTube(tester, _facade());

    // TabBar всегда держит выбранный индекс - при открытой площадке он
    // уступает нейтральному ряду: «Библиотека» не выглядит активной.
    expect(find.byType(TabBar), findsNothing,
        reason: 'главный ряд показывает ложный selected, пока открыта '
            'панель площадки');
    expect(find.text('Библиотека / YouTube'), findsOneWidget,
        reason: 'крошки не называют путь до открытой площадки');

    final ChoiceChip open = tester
        .widget<ChoiceChip>(find.byKey(const ValueKey<String>('pf:youtube')));
    expect(open.selected, isTrue,
        reason: 'открытая площадка не названа выбранной в своём ряду');

    // Возврат по подписи главного ряда: TabBar снова на месте, крошки ушли.
    await tester.tap(find.byKey(const ValueKey<String>('main:Библиотека')));
    await _pump(tester);
    expect(find.byType(TabBar), findsOneWidget);
    expect(find.text('Библиотека / YouTube'), findsNothing);
  });
}
