/// Фильтр библиотеки по людям (этап L2.4): чип «Люди» с мультивыбором уходит
/// в list_videos полями person_ids/person_mode (app/api/library.py:39-40;
/// app/repo.py: 'all' требует каждого человека).
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/library_view.dart';

import 'fake_facade.dart';
import 'harness.dart';

Future<void> pumpLibrary(WidgetTester tester, FakeFacade facade) async {
  await tester.pumpWidget(OmnistashApp(facade: facade));
  await pumpFrames(tester);
}

Future<void> openFilters(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('filters-toggle')));
  await tester.pump();
}

Map<String, Object?> row(int id) => <String, Object?>{
      'id': id, 'title': 'Строка $id', 'status': 'known',
    };

void main() {
  testWidgets('чип «Люди»: мультивыбор уходит person_ids и person_mode',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ],
      people: <Map<String, Object?>>[
        <String, Object?>{'id': 1, 'name': 'Анна', 'hidden': false,
          'adult': false, 'faces': 2},
        <String, Object?>{'id': 2, 'name': '', 'hidden': false,
          'adult': false, 'faces': 1},
      ],
    );
    await pumpLibrary(tester, facade);
    await openFilters(tester);

    await tester.ensureVisible(find.byKey(const Key('filter-people')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('filter-people')));
    await tester.pumpAndSettle();
    expect(facade.calls.contains('people_list'), true,
        reason: 'список людей не прочитан для выбора');

    await tester.tap(find.byKey(const ValueKey<String>('people-picker-1')));
    await tester.tap(find.byKey(const ValueKey<String>('people-picker-2')));
    await tester.pump();
    await tester.tap(find.descendant(
        of: find.byType(SegmentedButton<String>),
        matching: find.text(kPeopleFilterAllMode)));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey<String>('people-picker-apply')));
    await tester.pumpAndSettle();
    await pumpFrames(tester);

    final Map<String, Object?> request = facade.listRequests.last;
    expect(request['person_ids'], <int>[1, 2],
        reason: 'выбранные люди не ушли в list_videos');
    expect(request['person_mode'], 'all',
        reason: 'режим «все» не ушёл в list_videos');
    expect(find.textContaining('$kFilterChipPeopleАнна'),
        findsOneWidget,
        reason: 'активный фильтр не назван чипсом');
  });

  testWidgets('сброс фильтра по людям возвращает пустой набор', (tester) async {
    final facade = FakeFacade(
      total: 1,
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ],
      people: <Map<String, Object?>>[
        <String, Object?>{'id': 1, 'name': 'Анна', 'hidden': false,
          'adult': false, 'faces': 1},
      ],
    );
    await pumpLibrary(tester, facade);
    await openFilters(tester);
    await tester.ensureVisible(find.byKey(const Key('filter-people')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('filter-people')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey<String>('people-picker-1')));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey<String>('people-picker-apply')));
    await tester.pumpAndSettle();
    await pumpFrames(tester);
    expect(facade.listRequests.last['person_ids'], <int>[1]);

    await tester.ensureVisible(find.byKey(const Key('clear-filters')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('clear-filters')));
    await tester.pumpAndSettle();
    await pumpFrames(tester);
    expect(facade.listRequests.last['person_ids'], isEmpty,
        reason: 'сброс не очистил фильтр по людям');
    expect(facade.listRequests.last['person_mode'], 'any');
  });

  testWidgets('отказ people_list назван текстом, выбор не выдуман',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ],
      peopleRefusal: 'права на людей нет',
    );
    await pumpLibrary(tester, facade);
    await openFilters(tester);
    await tester.ensureVisible(find.byKey(const Key('filter-people')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('filter-people')));
    await tester.pumpAndSettle();

    expect(find.text('права на людей нет'), findsOneWidget,
        reason: 'отказ бэкенка не назван - клиент выдумал бы пустой список');
  });
}
