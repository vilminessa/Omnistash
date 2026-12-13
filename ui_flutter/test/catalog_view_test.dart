/// Каталог площадки (W6, Ш1.7): виды отказа, ход, карточки и добавление.
///
/// Что сверяет тест (через OmnistashApp и FakeFacade - проводка пишется):
///   * kind отказа каталога называется как есть: blocked даёт подсказку
///     канона и «Повторить», unsupported - без повтора, неизвестный вид
///     печатается, а не смазывается в empty;
///   * непрочитанное поле статуса не чистит уже показанные карточки и не
///     выдаётся «карточек нет» (§8);
///   * прогресс: известный итог - проценты, неизвестный - бегущая полоса;
///   * карточки, чипсы тегов/исполнителей и каналов, догрузка листа;
///   * «+ Добавить» - add_start {url, auto, storage_id}, ход из poll
///     add_flow, карточка становится «В библиотеке»;
///   * взрослый гейт не принимается молча (need_adult назван, legal_accept
///     не отправлен).
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/catalog_view.dart';
import 'package:omnistash_ui/library_view.dart'
    show kFiltersCollapseGlyph, kFiltersExpandGlyph;

import 'fake_facade.dart';

/// Открыть каталог YouTube нулевыми кадрами: таймер опроса (300 мс) не
/// срабатывает, пока тест сам не продвинет время - ход шагается явно.
Future<void> _openCatalog(WidgetTester tester, FakeFacade facade) async {
  await tester.pumpWidget(OmnistashApp(facade: facade));
  await tester.pump();
  await tester.pump();
  await tester.tap(find.text('YouTube'));
  await tester.pump();
  await tester.pump();
  await tester.pump();
  await tester.tap(find.text('Каталог'));
  await tester.pump();
  await tester.pump();
  await tester.pump();
}

/// Снимок site_catalog_status в форме app/api/catalog.py:site_catalog_status.
/// Поля, которых тест не назвал, отсутствуют - это и есть непрочитанное.
Map<String, Object?> _status({
  bool running = true,
  List<Map<String, Object?>>? items,
  Map<String, Object?>? progress,
  String stage = '',
  int pages = 1,
  String? error,
  String? kind,
  int nextPage = 2,
  int maxPages = kCatalogMaxPages,
  bool end = false,
  bool hasMore = true,
  bool partial = false,
  String mode = 'trending',
}) =>
    <String, Object?>{
      'ok': true,
      'platform': 'youtube',
      'mode': mode,
      'query': '',
      'running': running,
      'items': ?items,
      'progress': ?progress,
      'stage': stage,
      'pages': pages,
      'error': ?error,
      'kind': ?kind,
      'next_page': nextPage,
      'max_pages': maxPages,
      'end': end,
      'has_more': hasMore,
      'partial': partial,
    };

/// Карточка каталога формы app/catalog.py:_normalize (поля сервера) плюс
/// клиентские пометки added/failed.
Map<String, Object?> card(
  int id, {
  String? url,
  String title = '',
  Object? views = 10,
  String? uploadedAt = '2026-12-01T10:00:00',
  List<String> people = const <String>[],
  List<String> tags = const <String>[],
  bool added = false,
}) =>
    <String, Object?>{
      'url': url ?? 'https://www.youtube.com/watch?v=v$id',
      'video_id': 'v$id',
      'platform': 'youtube',
      'title': title.isEmpty ? 'Клип $id' : title,
      'thumb': null,
      'duration_s': 125,
      'views': views,
      'uploaded_at': uploadedAt,
      'author': 'Канал',
      'tags': tags,
      'people': people,
      'added': added,
    };

void main() {
  testWidgets('прогресс: известный итог - проценты, неизвестный - полоса хода',
      (tester) async {
    final facade = FakeFacade(
      catalogRunning: true,
      catalogStatuses: <Map<String, Object?>>[
        _status(running: true, items: <Map<String, Object?>>[card(1)],
            progress: <String, Object?>{'done': 2, 'total': 10, 'cards': 1}),
        _status(
            running: false,
            items: <Map<String, Object?>>[card(1), card(2)],
            progress: <String, Object?>{'done': 10, 'total': 10, 'cards': 2},
            end: true,
            hasMore: false),
      ],
    );
    await _openCatalog(tester, facade);
    expect(find.text('Клип 1'), findsNothing,
        reason: 'статус прочитан до первого тика опроса');

    await tester.pump(const Duration(milliseconds: kCatalogPollMs));
    final LinearProgressIndicator bar =
        tester.widget(find.byType(LinearProgressIndicator).first);
    expect(bar.value, closeTo(0.2, 1e-9),
        reason: 'известный итог не показан процентами (done 2 из total 10)');
    expect(find.text('Клип 1'), findsOneWidget,
        reason: 'карточки, пришедшие частями, не показаны во время прогона');

    await tester.pump(const Duration(milliseconds: kCatalogPollMs));
    expect(find.text('Клип 2'), findsOneWidget,
        reason: 'финальный список не применён');
    expect(find.byType(LinearProgressIndicator), findsNothing,
        reason: 'полоса хода осталась после итога - прогон выглядел идущим');
  });

  testWidgets('progress без total - бегущая полоса со счётчиком карточек',
      (tester) async {
    final facade = FakeFacade(
      catalogRunning: true,
      catalogStatuses: <Map<String, Object?>>[
        _status(running: true, items: <Map<String, Object?>>[card(1)],
            progress: <String, Object?>{'done': 3, 'total': 0, 'cards': 1}),
      ],
    );
    await _openCatalog(tester, facade);
    await tester.pump(const Duration(milliseconds: kCatalogPollMs));
    final LinearProgressIndicator bar =
        tester.widget(find.byType(LinearProgressIndicator).first);
    expect(bar.value, isNull,
        reason: 'без названного итога полоса выдаёт честные проценты');
    expect(find.textContaining('карточек 1'), findsOneWidget);
  });

  testWidgets('blocked: подсказка канона и «Повторить»', (tester) async {
    final facade = FakeFacade(
      catalogSiteRefusal: 'Площадка не ответила',
      catalogSiteKind: kCatalogKindBlocked,
    );
    await _openCatalog(tester, facade);
    expect(find.text('Площадка не ответила'), findsOneWidget);
    expect(find.text(kCatalogBlockedHint), findsOneWidget,
        reason: 'вид blocked не отличён от общего отказа - подсказка VPN потеряна');
    expect(find.text(kCatalogRetry), findsOneWidget);
  });

  testWidgets('unsupported: без повтора, с поиском по запросу', (tester) async {
    final facade = FakeFacade(
      catalogSiteRefusal: 'Каталог этой площадки не поддерживается',
      catalogSiteKind: kCatalogKindUnsupported,
    );
    await _openCatalog(tester, facade);
    expect(find.text('Каталог этой площадки не поддерживается'), findsOneWidget);
    expect(find.text(kCatalogRetry), findsNothing,
        reason: 'повтор предложен там, где площадка каталог не поддерживает');
    expect(find.text(kCatalogSearchButton), findsOneWidget);
  });

  testWidgets('неизвестный вид отказа напечатан, а не выдан за empty',
      (tester) async {
    final facade = FakeFacade(
      catalogSiteRefusal: 'Странный отказ',
      catalogSiteKind: 'weird',
    );
    await _openCatalog(tester, facade);
    expect(find.textContaining('weird'), findsOneWidget,
        reason: 'неизвестный kind смазан в empty - причина потеряна');
  });

  testWidgets('need_adult: гейт назван, legal_accept не отправлен молча',
      (tester) async {
    final facade = FakeFacade(catalogNeedAdult: true);
    await _openCatalog(tester, facade);
    expect(find.textContaining('Нужно подтверждение 18+'), findsOneWidget);
    expect(find.text(kCatalogAdultNeedsTab), findsOneWidget);
    expect(facade.calls, isNot(contains('legal_accept')),
        reason: 'каталог принял 18+ без явного подтверждения человека');
  });

  testWidgets('непрочитанные items/progress не чистят показанные карточки',
      (tester) async {
    final facade = FakeFacade(
      catalogRunning: true,
      catalogStatuses: <Map<String, Object?>>[
        _status(running: true, items: <Map<String, Object?>>[card(1)],
            progress: <String, Object?>{'done': 1, 'total': 0, 'cards': 1}),
        _status(running: true),
        _status(running: false, items: <Map<String, Object?>>[card(1), card(2)],
            end: true, hasMore: false),
      ],
    );
    await _openCatalog(tester, facade);
    await tester.pump(const Duration(milliseconds: kCatalogPollMs));
    expect(find.text('Клип 1'), findsOneWidget);
    await tester.pump(const Duration(milliseconds: kCatalogPollMs));
    expect(find.text('Клип 1'), findsOneWidget,
        reason: 'ответ без items выдал прежний список за пустой (§8)');
    expect(find.text(kCatalogCardsEmpty), findsNothing,
        reason: 'непрочитанное поле названо пустым каталогом');
    await tester.pump(const Duration(milliseconds: kCatalogPollMs));
    expect(find.text('Клип 2'), findsOneWidget);
  });

  testWidgets('отмена называет остановку и сохраняет пришедшие карточки',
      (tester) async {
    final facade = FakeFacade(
      catalogRunning: true,
      catalogStatuses: <Map<String, Object?>>[
        _status(running: true, items: <Map<String, Object?>>[card(1)],
            progress: <String, Object?>{'done': 1, 'total': 0, 'cards': 1}),
        _status(
            running: false,
            items: <Map<String, Object?>>[card(1)],
            error: 'Загрузка остановлена',
            kind: kCatalogKindCancelled,
            partial: true),
      ],
    );
    await _openCatalog(tester, facade);
    await tester.pump(const Duration(milliseconds: kCatalogPollMs));
    await tester.tap(find.text('Отменить загрузку'));
    await tester.pump();
    expect(facade.catalogCancelCalls, 1,
        reason: 'кнопка отмены не позвала site_catalog_cancel');
    await tester.pump(const Duration(milliseconds: kCatalogPollMs));
    expect(find.text(kCatalogCancelled), findsOneWidget);
    expect(find.text('Клип 1'), findsOneWidget,
        reason: 'отмена стерла уже пришедшие карточки (канон их сохраняет)');
  });

  testWidgets('чипсы тегов и исполнителей из карточек сужают прогон',
      (tester) async {
    final facade = FakeFacade(
      catalogItems: <Map<String, Object?>>[
        card(1, people: <String>['Аня'], tags: <String>['lofi']),
      ],
    );
    await _openCatalog(tester, facade);
    // Секция свёрнута по умолчанию (M4) - чипсы живут под её заголовком.
    expect(find.text('Аня (1)'), findsNothing,
        reason: 'свёрнутая секция всё равно держит чипсы');
    await tester.tap(find.byKey(const ValueKey<String>('catalog-chips-toggle')));
    await tester.pump();
    expect(find.text('Аня (1)'), findsOneWidget);
    await tester.tap(find.text('lofi (1)'));
    await tester.pump();
    await tester.pump();
    final Map<String, Object?> request = facade.catalogRequests
        .lastWhere((Map<String, Object?> call) =>
            call['name'] == 'site_catalog')['request'] as Map<String, Object?>;
    expect(request['mode'], 'tag',
        reason: 'чипс тега не перевёл прогон в режим тег');
    expect(request['query'], 'lofi');
  });

  testWidgets('чипсы каналов сужают прогон до загрузок канала',
      (tester) async {
    final facade = FakeFacade(
      catalogChannels: <Map<String, Object?>>[
        <String, Object?>{
          'remote_id': 'UC1', 'title': 'Канал 1',
          'url': 'https://youtube.com/channel/UC1', 'n': 3,
        },
      ],
    );
    await _openCatalog(tester, facade);
    expect(find.text('Канал 1 (3)'), findsNothing,
        reason: 'секция каналов свёрнута по умолчанию, но чипсы видны');
    await tester
        .tap(find.byKey(const ValueKey<String>('catalog-channels-toggle')));
    await tester.pump();
    expect(find.text('Канал 1 (3)'), findsOneWidget);
    await tester.tap(find.text('Канал 1 (3)'));
    await tester.pump();
    await tester.pump();
    final Map<String, Object?> request = facade.catalogRequests
        .lastWhere((Map<String, Object?> call) =>
            call['name'] == 'site_catalog')['request'] as Map<String, Object?>;
    expect(request['mode'], 'channel');
    expect(request['query'], 'https://youtube.com/channel/UC1');
  });

  testWidgets('секции чипсов: бейдж числа, свёрнуты по умолчанию',
      (tester) async {
    final facade = FakeFacade(
      catalogItems: <Map<String, Object?>>[
        card(1, people: <String>['Аня', 'Боря'], tags: <String>['lofi']),
      ],
      catalogChannels: <Map<String, Object?>>[
        <String, Object?>{'remote_id': 'UC1', 'title': 'Канал 1', 'n': 3},
        <String, Object?>{'remote_id': 'UC2', 'title': 'Канал 2', 'n': 1},
      ],
    );
    await _openCatalog(tester, facade);
    expect(find.text('$kCatalogChannelsTitle (2) $kFiltersExpandGlyph'),
        findsOneWidget,
        reason: 'бейдж каналов не называет число пришедших каналов');
    expect(find.text('$kCatalogTagsTitle (3) $kFiltersExpandGlyph'),
        findsOneWidget,
        reason: 'бейдж тегов/исполнителей не называет число чипсов');
    await tester
        .tap(find.byKey(const ValueKey<String>('catalog-channels-toggle')));
    await tester.pump();
    expect(find.text('$kCatalogChannelsTitle (2) $kFiltersCollapseGlyph'),
        findsOneWidget);
  });

  testWidgets('поиск и сортировка каталога - одна строка', (tester) async {
    await _openCatalog(tester, FakeFacade());
    final Rect search = tester.getRect(find.byType(TextField));
    final Offset sort = tester.getCenter(find.text('по дате'));
    expect((sort.dy - search.center.dy).abs(), lessThan(search.height / 2),
        reason: 'сортировка стоит отдельной полосой под поиском');
    expect(sort.dx, greaterThan(search.right),
        reason: 'сортировка не рядом с поиском');
    expect(tester.getCenter(find.text(kCatalogModeTrendingLabel)).dy,
        greaterThan(search.bottom),
        reason: 'селект режима должен остаться вторым рядом шапки');
  });

  testWidgets('«+ Добавить»: add_start и ход из poll add_flow',
      (tester) async {
    const String url = 'https://www.youtube.com/watch?v=v1';
    final facade = FakeFacade(
      catalogItems: <Map<String, Object?>>[card(1, url: url)],
    );
    await _openCatalog(tester, facade);
    await tester.tap(find.descendant(
        of: find.byType(CatalogView), matching: find.text(kCatalogAddLabel)));
    await tester.pump();
    final Map<String, Object?> call = facade.addRequests.last;
    expect(call['name'], 'add_start');
    final Map<String, Object?> request = call['request'] as Map<String, Object?>;
    expect(request['url'], url);
    expect(request['auto'], true,
        reason: 'карточка каталога не пишется сразу (канон catStart auto:true)');
    expect(request['storage_id'], 'main',
        reason: 'хранилище по умолчанию не прочитано из storages_list');

    facade.addFlowState =
        <String, Object?>{...addFlowDone(queued: 1, storageLabel: 'Основное'),
            'url': url};
    await tester.pump(const Duration(milliseconds: 500));
    expect(find.text(kCatalogInLibrary), findsOneWidget,
        reason: 'карточка не помечена добавленной после итога add_flow');
    expect(find.textContaining('в очереди загрузки 1'), findsOneWidget);
  });

  testWidgets('догрузка листа просит следующую страницу', (tester) async {
    final facade = FakeFacade(
      catalogRunning: true,
      catalogStatuses: <Map<String, Object?>>[
        _status(
            running: false,
            items: <Map<String, Object?>>[card(1)],
            pages: 1,
            nextPage: 2,
            end: false,
            hasMore: true),
      ],
    );
    await _openCatalog(tester, facade);
    await tester.pump(const Duration(milliseconds: kCatalogPollMs));
    expect(find.text(kCatalogMoreCapped), findsOneWidget);
    await tester.tap(find.text(kCatalogMoreCapped));
    await tester.pump();
    await tester.pump();
    final Map<String, Object?> request = facade.catalogRequests
        .lastWhere((Map<String, Object?> call) =>
            call['name'] == 'site_catalog')['request'] as Map<String, Object?>;
    expect(request['page'], 2,
        reason: 'догрузка не продолжила лист со следующей страницы');
  });
}
