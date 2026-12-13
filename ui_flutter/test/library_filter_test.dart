/// Редактор фильтра медиатеки (Б6c): спецификация формы, живое превью,
/// сохранение, удаление и права. Формы запросов сверяются с app/api/
/// libraries.py и app/library_filters.py через FakeFacade - тест меряет
/// проводку клиента, а не «по ощущению».
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/bulk_bar.dart' show kAcceptLabel;
import 'package:omnistash_ui/library_filter.dart';
import 'package:omnistash_ui/library_tree.dart'
    show LibraryTree, kLibraryCreateLabel, kLibraryEditLabel;

import 'fake_facade.dart';
import 'harness.dart';

/// Снимок repo.tree той же формы, что отдаёт сервер: пул и узел медиатеки
/// (id/name/preset - счётчика у неё в дереве нет: COUNT живёт в
/// libraries_list).
Map<String, Object?> treeFixture() => <String, Object?>{
  'pool': <String, Object?>{'total': 12},
  'channels': <Object?>[],
  'playlists': <Object?>[],
  'collections': <Object?>[],
  'libraries': <Map<String, Object?>>[
    <String, Object?>{'id': 5, 'name': 'Медиатека В', 'preset': 'mixed'},
  ],
};

/// Строка `libraries_list` (app/repo.py: id, name, preset, filter, sort,
/// position, created_at, updated_at, total).
Map<String, Object?> library(int id, String name,
        {int total = 0, Map<String, Object?>? filter}) =>
    <String, Object?>{
      'id': id,
      'name': name,
      'preset': 'mixed',
      'filter': filter ?? <String, Object?>{},
      'sort': null,
      'position': id,
      'total': total,
    };

Future<void> pumpLibrary(WidgetTester tester, FakeFacade facade) async {
  // Широкое окно: дерево - постоянный рейл, его цели видны без гамбургера.
  tester.view.physicalSize = const Size(1400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(OmnistashApp(facade: facade));
  await pumpFrames(tester);
}

/// Тап по цели в прокручиваемой шапке/диалоге: цель сначала показывается.
Future<void> tapVisible(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pump();
  await tester.tap(finder);
  await pumpFrames(tester);
}

/// Открыть редактор новой медиатеки из заголовка группы медиатек дерева.
Future<void> openCreate(WidgetTester tester) async {
  await tapVisible(tester, find.byTooltip(kLibraryCreateLabel));
}

/// Узел дерева по подписи.
Finder treeNode(String label) =>
    find.descendant(of: find.byType(LibraryTree), matching: find.text(label));

/// Открыть редактор выбранной медиатеки: область выбирается в дереве, затем
/// «Редактировать» в заголовке группы.
Future<void> openEdit(WidgetTester tester) async {
  await tapVisible(tester, treeNode('Медиатека В'));
  await tapVisible(tester, find.byTooltip(kLibraryEditLabel));
}

Finder chip(String label) => find.widgetWithText(FilterChip, label);

void main() {
  // -- спецификация: правила читаются и пишутся без потерь -------------------

  test('правила формы читаются из спецификации, чужие сохраняются как есть',
      () {
    final LibraryFilterState state = LibraryFilterState.fromSpec(<String, Object?>{
      'version': 1,
      'match': 'all',
      'rules': <Map<String, Object?>>[
        <String, Object?>{
          'field': 'media_type', 'op': 'in', 'values': <String>['video', 'audio'],
        },
        <String, Object?>{'field': 'rating_min', 'op': 'gte', 'values': <int>[3]},
        <String, Object?>{
          'field': 'watched', 'op': 'eq', 'values': <String>['yes'],
        },
        <String, Object?>{'field': 'query', 'op': 'match', 'values': <String>['lofi']},
        // Не строятся формой: другое поле, инверсия и второе правило поля.
        <String, Object?>{'field': 'channel', 'op': 'in', 'values': <int>[7]},
        <String, Object?>{
          'field': 'platform', 'op': 'in', 'values': <String>['youtube'],
          'not': true,
        },
        <String, Object?>{
          'field': 'media_type', 'op': 'not_in', 'values': <String>['image'],
        },
      ],
    });

    expect(state.mediaTypes, <String>{'video', 'audio'});
    expect(state.ratingMin, 3);
    expect(state.watched, 'yes');
    expect(state.query, 'lofi');
    expect(state.otherRuleCount, 3,
        reason: 'правила вне формы потеряны - сохранение срезало бы фильтр');

    final Map<String, Object?> spec = state.toSpec();
    expect(spec['version'], kSpecVersion);
    expect(spec['match'], kSpecMatch);
    final List<Object?> rules = spec['rules'] as List<Object?>;
    expect(rules.first, <String, Object?>{
      'field': 'media_type', 'op': 'in', 'values': <String>['audio', 'video'],
    }, reason: 'правило типа медиа не собрано тем же оператором in');
    expect(rules, contains(equals(<String, Object?>{
      'field': 'channel', 'op': 'in', 'values': <int>[7],
    })), reason: 'чужое правило не вернулось как пришло');
    expect(rules, contains(equals(<String, Object?>{
      'field': 'platform', 'op': 'in', 'values': <String>['youtube'],
      'not': true,
    })), reason: 'инверсия правила потеряна формой');
  });

  test('пустой фильтр - пустая спецификация с version/match', () {
    final LibraryFilterState state = LibraryFilterState.fromSpec(null);
    expect(state.toSpec(), <String, Object?>{
      'version': kSpecVersion, 'match': kSpecMatch, 'rules': <Object?>[],
    });
  });

  // -- v2: группы условий ---------------------------------------------------

  test('v2: группы с match и правилами читаются, чужие группы сохраняются',
      () {
    final LibraryFilterState state = LibraryFilterState.fromSpec(<String, Object?>{
      'version': 2,
      'match': 'any',
      'rules': <Map<String, Object?>>[
        <String, Object?>{
          'field': 'platform', 'op': 'in', 'values': <String>['youtube'],
        },
      ],
      'groups': <Object?>[
        <String, Object?>{
          'match': 'any',
          'rules': <Map<String, Object?>>[
            <String, Object?>{
              'field': 'media_type', 'op': 'in', 'values': <String>['audio'],
            },
            <String, Object?>{'field': 'channel', 'op': 'in', 'values': <int>[7]},
          ],
        },
        // Match вне all/any форма не понимает - группа вернётся как пришла.
        <String, Object?>{'match': 'xor', 'rules': <Object?>[]},
        // Вложенные группы форма не рисует - сохраняются как пришли.
        <String, Object?>{
          'match': 'all',
          'rules': <Object?>[],
          'groups': <Object?>[
            <String, Object?>{'match': 'any', 'rules': <Object?>[]},
          ],
        },
      ],
    });

    expect(state.match, kSpecMatchAny);
    expect(state.platforms, <String>{'youtube'});
    expect(state.groups.length, 1);
    expect(state.groups.single.match, kSpecMatchAny);
    expect(state.groups.single.mediaTypes, <String>{'audio'});
    expect(state.groups.single.otherRuleCount, 1);
    expect(state.otherRuleCount, 1,
        reason: 'чужое правило группы потеряно счётчиком');

    final Map<String, Object?> spec = state.toSpec();
    expect(spec['version'], kSpecVersion);
    expect(spec['match'], kSpecMatchAny);
    final List<Object?> groups = spec['groups'] as List<Object?>;
    expect(groups.first, <String, Object?>{
      'match': kSpecMatchAny,
      'rules': <Object?>[
        <String, Object?>{
          'field': 'media_type', 'op': 'in', 'values': <String>['audio'],
        },
        <String, Object?>{'field': 'channel', 'op': 'in', 'values': <int>[7]},
      ],
    }, reason: 'группа не вернулась с тем же match и правилами');
    expect(groups[1], <String, Object?>{'match': 'xor', 'rules': <Object?>[]},
        reason: 'группа с незнакомым match подменена формой');
    expect(groups.last, <String, Object?>{
      'match': 'all',
      'rules': <Object?>[],
      'groups': <Object?>[
        <String, Object?>{'match': 'any', 'rules': <Object?>[]},
      ],
    }, reason: 'вложенная группа срезана формой');
  });

  test('v2: match и группы переключаются, пустая группа сохраняется', () {
    final LibraryFilterState state = LibraryFilterState();
    expect(state.match, kSpecMatch);
    state.match = kSpecMatchAny;
    final LibraryFilterNode group = LibraryFilterNode(match: kSpecMatchAny);
    state.groups.add(group);
    expect((state.toSpec()['groups'] as List<Object?>).single,
        <String, Object?>{'match': kSpecMatchAny, 'rules': <Object?>[]},
        reason: 'добавленная пустая группа потеряна при сохранении');
    group.platforms.add('vk');
    final Map<String, Object?> spec = state.toSpec();
    expect(spec['match'], kSpecMatchAny);
    expect((spec['groups'] as List<Object?>).single, <String, Object?>{
      'match': kSpecMatchAny,
      'rules': <Object?>[
        <String, Object?>{
          'field': 'platform', 'op': 'in', 'values': <String>['vk'],
        },
      ],
    });
    state.groups.clear();
    expect(state.toSpec().containsKey('groups'), isFalse,
        reason: 'пустой список групп попал в спецификацию');
  });

  // -- диалог: превью сервера, debounce и отказ ------------------------------

  testWidgets('правка правила уходит в превью после debounce одним запросом',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);
    await openCreate(tester);
    // Открытие сразу спросило превью - ждать правки нечего.
    expect(facade.previewRequests.length, 1,
        reason: 'открытие редактора не спросило превью');

    await tester.tap(chip('видео'));
    await tester.pump();
    expect(facade.previewRequests.length, 1,
        reason: 'правка ушла на сервер без debounce');

    await tester.pump(const Duration(milliseconds: 100));
    await tester.tap(chip('аудио'));
    await tester.pump(const Duration(milliseconds: 100));
    expect(facade.previewRequests.length, 1,
        reason: 'серия правок не коалесится в один запрос');

    await tester.pump(const Duration(milliseconds: kPreviewDebounceMs));
    await tester.pump();
    expect(facade.previewRequests.length, 2,
        reason: 'после срока debounce превью не переспрошено ровно один раз');
    final Map<String, Object?> filter =
        facade.previewRequests.last['filter'] as Map<String, Object?>;
    expect((filter['rules'] as List<Object?>).single, <String, Object?>{
      'field': 'media_type', 'op': 'in', 'values': <String>['audio', 'video'],
    }, reason: 'чипсы не собрали правило media_type in [...]');
  });

  testWidgets('группа: добавить, переключить И/ИЛИ, правило внутри и удалить',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);
    await openCreate(tester);

    // Добавить группу - появляется карточка с заголовком.
    await tapVisible(tester, find.text(kFilterGroupAddLabel));
    expect(find.text('${kFilterGroupTitlePrefix}1'), findsOneWidget,
        reason: 'группа не добавлена');
    final Finder group =
        find.byKey(const ValueKey<String>('library-filter-group-0'));

    // Верхний уровень и группа переключаются в ИЛИ (верхний ряд - первый).
    await tapVisible(tester,
        find.widgetWithText(ChoiceChip, kFilterMatchAny).first);
    await tapVisible(tester,
        find.descendant(
            of: group,
            matching: find.widgetWithText(ChoiceChip, kFilterMatchAny)));

    // Правило внутри группы: чипс «видео» именно группы.
    await tapVisible(tester,
        find.descendant(
            of: group, matching: find.widgetWithText(FilterChip, 'видео')));

    Map<String, Object?> filter() =>
        facade.previewRequests.last['filter'] as Map<String, Object?>;
    expect(filter()['match'], kSpecMatchAny,
        reason: 'match верхнего уровня не ушёл в превью');
    final Map<String, Object?> spec =
        (filter()['groups'] as List<Object?>).single as Map<String, Object?>;
    expect(spec['match'], kSpecMatchAny, reason: 'match группы не переключён');
    expect(spec['rules'], <Object?>[
      <String, Object?>{
        'field': 'media_type', 'op': 'in', 'values': <String>['video'],
      },
    ], reason: 'правило группы не попало в спецификацию превью');

    // Удалить группу - она исчезает из формы и из спецификации.
    await tapVisible(tester, find.byTooltip(kFilterGroupRemoveLabel));
    expect(find.text('${kFilterGroupTitlePrefix}1'), findsNothing);
    expect(filter().containsKey('groups'), isFalse,
        reason: 'удалённая группа осталась в спецификации');
  });

  testWidgets('отказ превью показывается текстом сервера', (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), total: 0,
        previewRefusal: 'правило #1: неизвестное поле фильтра');
    await pumpLibrary(tester, facade);
    await openCreate(tester);

    expect(find.text('правило #1: неизвестное поле фильтра'), findsOneWidget,
        reason: 'отказ компилятора не назван его текстом');
  });

  testWidgets('ответ превью без счётчика назван непрочитанным, а не нулём',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0, previewTotal: null);
    await pumpLibrary(tester, facade);
    await openCreate(tester);

    expect(find.text(kFilterPreviewNoCount), findsOneWidget,
        reason: 'отсутствие total выдано за ноль подходящих строк (§8)');
  });

  // -- сохранение: сервер - валидатор ---------------------------------------

  testWidgets('сохранение валидной медиатеки шлёт library_create и открывает её',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), total: 0, scopes: kFakeBulkScopes,
        previewTotal: 7,
        libraries: <Map<String, Object?>>[library(5, 'Медиатека В', total: 9)]);
    await pumpLibrary(tester, facade);
    await openCreate(tester);

    await tester.enterText(
        find.byKey(const Key('library-filter-name')), 'Новинки');
    await tester.tap(chip('видео'));
    await tester.pump(const Duration(milliseconds: kPreviewDebounceMs));
    await tester.pump();
    await tester.tap(find.text(kFilterSaveLabel));
    await pumpFrames(tester);

    expect(facade.libraryRequests.single['name'], 'library_create');
    expect(facade.libraryRequests.single['request'], <String, Object?>{
      'name': 'Новинки',
      'filter': <String, Object?>{
        'version': kSpecVersion, 'match': kSpecMatch,
        'rules': <Map<String, Object?>>[
          <String, Object?>{
            'field': 'media_type', 'op': 'in', 'values': <String>['video'],
          },
        ],
      },
    }, reason: 'тело library_create не {name, filter} (app/api/libraries.py)');
    expect(find.text(kFilterCreateTitle), findsNothing,
        reason: 'после успеха диалог не закрыт');
    expect(facade.scopeRequests.last,
        <String, Object?>{'type': 'library', 'id': 6},
        reason: 'созданная медиатека не открыта - человек не видит результата');
    expect(find.text('$kFilterSavedPrefixНовинки'), findsOneWidget,
        reason: 'успех не назван полосой ответа');
  });

  testWidgets('отказ валидации назван текстом и форма не закрывается',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), total: 0, scopes: kFakeBulkScopes,
        libraryRefusal: 'медиатеке нужно имя');
    await pumpLibrary(tester, facade);
    await openCreate(tester);

    await tester.tap(find.text(kFilterSaveLabel));
    await pumpFrames(tester);

    expect(facade.libraryRequests.single['name'], 'library_create');
    expect(find.text('медиатеке нужно имя'), findsOneWidget,
        reason: 'отказ сервера не назван его текстом');
    expect(find.text(kFilterCreateTitle), findsOneWidget,
        reason: 'форма закрылась на отказе - правка потеряна');
  });

  testWidgets('правка медиатеки шлёт library_edit с id, именем и фильтром',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), total: 0, scopes: kFakeBulkScopes,
        libraries: <Map<String, Object?>>[
          library(5, 'Медиатека В', total: 9, filter: <String, Object?>{
            'version': 1, 'match': 'all',
            'rules': <Map<String, Object?>>[
              <String, Object?>{
                'field': 'platform', 'op': 'in', 'values': <String>['youtube'],
              },
            ],
          }),
        ]);
    await pumpLibrary(tester, facade);
    await openEdit(tester);

    // Форма открылась с сохранённым правилом и сняла его тем же чипсом.
    await tester.tap(chip('YouTube'));
    await tester.pump(const Duration(milliseconds: kPreviewDebounceMs));
    await tester.pump();
    await tester.tap(find.text(kFilterSaveLabel));
    await pumpFrames(tester);

    expect(facade.libraryRequests.single['name'], 'library_edit');
    expect(facade.libraryRequests.single['request'], <String, Object?>{
      'id': 5,
      'name': 'Медиатека В',
      'filter': <String, Object?>{
        'version': kSpecVersion, 'match': kSpecMatch, 'rules': <Object?>[],
      },
    }, reason: 'тело library_edit не {id, name, filter}');
  });

  // -- удаление -------------------------------------------------------------

  testWidgets('удаление называет N, требует галку и шлёт confirm: true',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), total: 0, scopes: kFakeBulkScopes,
        previewTotal: 42,
        libraries: <Map<String, Object?>>[library(5, 'Медиатека В', total: 9)]);
    await pumpLibrary(tester, facade);
    await openEdit(tester);

    await tester.tap(find.text(kFilterDeleteLabel));
    await pumpFrames(tester);

    expect(find.text('Удалить медиатеку «Медиатека В»?'), findsOneWidget,
        reason: 'диалог не называет медиатеку');
    expect(find.textContaining('подходит 42 строки'), findsOneWidget,
        reason: 'диалог не называет N подходящих строк (§3.7)');
    final FilledButton accept = tester.widget<FilledButton>(
        find.widgetWithText(FilledButton, kAcceptLabel));
    expect(accept.onPressed, isNull,
        reason: '«Принять» активна до галки - удаление прошло бы по Enter');

    await tester.tap(find.descendant(
        of: find.byType(LibraryDeleteDialog),
        matching: find.byType(Checkbox)));
    await pumpFrames(tester);
    await tester.tap(find.text(kAcceptLabel));
    await pumpFrames(tester);

    expect(facade.libraryRequests.single['name'], 'library_delete');
    expect(facade.libraryRequests.single['request'],
        <String, Object?>{'id': 5, 'confirm': true},
        reason: 'library_delete ушёл без confirm: true (app/api/libraries.py)');
    expect(find.text(kFilterDeleted), findsOneWidget,
        reason: 'удаление не названо полосой ответа');
    expect(facade.scopeRequests.last, <String, Object?>{'type': 'pool'},
        reason: 'удалённая медиатека осталась открытой областью');
  });

  // -- права: подписаны до запроса ------------------------------------------

  testWidgets('без права sources сохранение не уходит и отказ назван',
      (tester) async {
    // Права по умолчанию: read+watch+queue - sources не выдан.
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);
    await openCreate(tester);

    await tester.tap(find.text(kFilterSaveLabel));
    await pumpFrames(tester);

    expect(facade.libraryRequests, isEmpty,
        reason: 'без права sources цель ушла на сервер');
    expect(find.textContaining(kScopeDeniedText), findsOneWidget,
        reason: 'отказ по праву не назван текстом i18n http.scope');
  });

  testWidgets('без права read превью не уходит и отказ назван',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), total: 0, scopes: <String>['sources']);
    await pumpLibrary(tester, facade);
    await openCreate(tester);

    expect(facade.previewRequests, isEmpty,
        reason: 'без права read превью ушло на сервер');
    expect(find.textContaining(kScopeDeniedText), findsWidgets,
        reason: 'отказ по праву чтения не назван текстом i18n http.scope');
  });

  testWidgets('«+ медиатека» видна всегда, «Редактировать» - у выбранной',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), total: 0,
        libraries: <Map<String, Object?>>[library(5, 'Медиатека В', total: 9)]);
    await pumpLibrary(tester, facade);

    expect(find.byTooltip(kLibraryCreateLabel), findsOneWidget);
    expect(find.byTooltip(kLibraryEditLabel), findsNothing,
        reason: '«Редактировать» видна вне выбранной медиатеки');

    await tapVisible(tester, treeNode('Медиатека В'));
    expect(find.byTooltip(kLibraryEditLabel), findsOneWidget,
        reason: '«Редактировать» не появилась у выбранной медиатеки');
  });
}
