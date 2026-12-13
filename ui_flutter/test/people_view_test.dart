/// Экран «Люди» (этап L2.4): сетка людей, поиск, скрытые, неразобранные
/// лица и пересборка групп - на подмене фасада, без сети.
///
/// Что сверяется через FakeFacade (он пишет тела запросов):
///   * вход - из карточки «Лица» (faces_card.dart), а не пятой вкладкой;
///   * обложки - кропы `get_face_thumbs` по cover_face_id, имя или «Без
///     имени» и число лиц - из `people_list`;
///   * поиск фильтрует по имени, «Показать скрытых» возвращает скрытых;
///   * неразобранные и пересборка уходят `faces_recluster` режимами
///     cluster/rebuild только под правом sources, без права - отказ текстом;
///   * взрослый человек без adult_ok скрыт, его кроп не запрашивается, а
///     отказ бэкенда (adult_confirm) называется его текстом;
///   * без права read `people_list` не вызывается вовсе.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/faces_card.dart';
import 'package:omnistash_ui/people_view.dart';

import 'fake_facade.dart';

/// Все права, которые трогает экран: чтение, правки и группы, дата 18+.
const List<String> kFakePeopleScopes = <String>[
  'read', 'mark', 'sources', 'queue',
];

const String kThumbUri =
    'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1Pe'
    'AAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC';

Map<String, Object?> personRow(int id,
        {String name = '',
        bool hidden = false,
        bool adult = false,
        int? cover}) =>
    <String, Object?>{
      'id': id,
      'name': name,
      'hidden': hidden,
      'adult': adult,
      'cover_face_id': cover,
    };

Map<String, Object?> faceRow(int id, {int videoId = 10}) => <String, Object?>{
      'id': id,
      'video_id': videoId,
      'frame_ts': 1.5,
      'bbox': <num>[1, 2, 3, 4],
      'det_score': 0.9,
      'assigned_by': 'cluster',
      'has_crop': true,
    };

Future<void> pumpPeople(WidgetTester tester, FakeFacade facade) async {
  // Экран длиннее тестового окна 800x600: большая поверхность держит все
  // контролы в кадре без ensureVisible перед каждым тапом.
  tester.view.physicalSize = const Size(1200, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(
      MaterialApp(home: PeopleView(facade: facade)));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('сетка: обложки-кропы, имя/«Без имени» и число лиц',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(
      scopes: kFakePeopleScopes,
      people: <Map<String, Object?>>[
        personRow(1, name: 'Анна', cover: 11),
        personRow(2, cover: 12),
      ],
      personFaces: <int, List<Map<String, Object?>>>{
        1: <Map<String, Object?>>[faceRow(11), faceRow(12)],
        2: <Map<String, Object?>>[faceRow(13)],
      },
      faceThumbUris: <String, String>{
        '11': kThumbUri, '12': kThumbUri, '13': kThumbUri,
      },
      facesCounts: <String, Object?>{'unassigned': 2},
    );
    await pumpPeople(tester, facade);

    expect(find.text('Анна'), findsOneWidget);
    expect(find.text(kPeopleUnnamed), findsOneWidget,
        reason: 'безымянный человек не назван «Без имени»');
    expect(find.text('${kPeopleFacesPrefix}2'), findsOneWidget);
    expect(find.text('${kPeopleFacesPrefix}1'), findsOneWidget);
    expect(facade.faceThumbRequests.expand((List<int> ids) => ids).toSet(),
        <int>{11, 12},
        reason: 'обложки запрошены не по cover_face_id');
    expect(find.text('$kPeopleUnassigned (2)'), findsOneWidget,
        reason: 'счётчик неразобранных не прочитан из faces_status');
  });

  testWidgets('поиск по имени и «Показать скрытых»',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(
      scopes: kFakePeopleScopes,
      people: <Map<String, Object?>>[
        personRow(1, name: 'Анна'),
        personRow(2, name: 'Борис', hidden: true),
      ],
    );
    await pumpPeople(tester, facade);

    expect(find.byKey(const ValueKey<String>('person-2')), findsNothing,
        reason: 'скрытый человек показан без «Показать скрытых»');
    await tester.tap(find.byKey(const Key('people-show-hidden')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey<String>('person-2')), findsOneWidget);

    await tester.enterText(find.byKey(const Key('people-search')), 'анн');
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey<String>('person-1')), findsOneWidget);
    expect(find.byKey(const ValueKey<String>('person-2')), findsNothing,
        reason: 'поиск не отсеял имя');
  });

  testWidgets('без права read people_list не вызывается, отказ назван',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(scopes: const <String>['mark']);
    await pumpPeople(tester, facade);

    expect(facade.calls.contains('people_list'), false,
        reason: 'цель ушла без права read');
    expect(find.text(kScopeDeniedText), findsOneWidget);
  });

  testWidgets('неразобранные: faces_recluster cluster под sources',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(
      scopes: kFakePeopleScopes,
      people: <Map<String, Object?>>[],
      personFaces: <int, List<Map<String, Object?>>>{
        0: <Map<String, Object?>>[faceRow(21)],
      },
      facesCounts: <String, Object?>{'unassigned': 1},
    );
    await pumpPeople(tester, facade);

    await tester.tap(find.byKey(const Key('people-unassigned')));
    await tester.pumpAndSettle();
    final Map<String, Object?> request = facade.faceRequests.last;
    expect(request['name'], 'faces_recluster');
    expect((request['request']! as Map<String, Object?>)['mode'], 'cluster',
        reason: 'неразобранные не переданы режимом cluster');
    expect(find.text(kPeopleUnassignedDone), findsOneWidget);
    expect(find.text(kPeopleUnnamed), findsOneWidget,
        reason: 'новый безымянный человек не появился после кластеризации');
  });

  testWidgets('пересборка групп: faces_recluster rebuild',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(scopes: kFakePeopleScopes);
    await pumpPeople(tester, facade);

    await tester.tap(find.byKey(const Key('people-recluster')));
    await tester.pumpAndSettle();
    final Map<String, Object?> request = facade.faceRequests.last;
    expect(request['name'], 'faces_recluster');
    expect((request['request']! as Map<String, Object?>)['mode'], 'rebuild');
    expect(find.text(kPeopleReclusterDone), findsOneWidget);
  });

  testWidgets('без права sources группы не пересобираются',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(scopes: const <String>['read']);
    await pumpPeople(tester, facade);

    await tester.tap(find.byKey(const Key('people-recluster')));
    await tester.pumpAndSettle();
    expect(facade.faceRequests, isEmpty,
        reason: 'пересборка ушла без права sources');
    expect(find.text(kScopeDeniedText), findsOneWidget);
  });

  testWidgets('взрослый без adult_ok скрыт, кроп не запрашивается',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(
      scopes: kFakePeopleScopes,
      people: <Map<String, Object?>>[
        personRow(3, name: 'Взрослый', adult: true, cover: 13),
      ],
      personFaces: <int, List<Map<String, Object?>>>{
        3: <Map<String, Object?>>[faceRow(13)],
      },
      faceThumbUris: <String, String>{'13': kThumbUri},
    );
    await pumpPeople(tester, facade);

    expect(find.byKey(const ValueKey<String>('person-3')), findsNothing,
        reason: 'взрослый человек показан без подтверждения 18+');
    expect(find.text(kPeopleAdultHidden), findsOneWidget);
    expect(facade.faceThumbRequests, isEmpty,
        reason: 'кроп взрослого запрошен без adult_ok - бэкенд всё равно откажет');
  });

  testWidgets('с adult_ok взрослый показан и кроп прочитан',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(
      scopes: kFakePeopleScopes,
      people: <Map<String, Object?>>[
        personRow(3, name: 'Взрослый', adult: true, cover: 13),
      ],
      personFaces: <int, List<Map<String, Object?>>>{
        3: <Map<String, Object?>>[faceRow(13)],
      },
      faceThumbUris: <String, String>{'13': kThumbUri},
    )..adultOk = '2026-12-08T12:00:00';
    await pumpPeople(tester, facade);

    expect(find.byKey(const ValueKey<String>('person-3')), findsOneWidget);
    expect(find.text(kPeopleAdultHidden), findsNothing);
    expect(facade.faceThumbRequests.expand((List<int> ids) => ids),
        contains(13));
  });

  testWidgets('отказ бэкенда на кропы назван его текстом',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(
      scopes: kFakePeopleScopes,
      people: <Map<String, Object?>>[
        personRow(3, adult: true, cover: 13),
      ],
      faceThumbUris: <String, String>{'13': kThumbUri},
      faceThumbsRefusal: kFaceAdultGateText,
    )..adultOk = '2026-12-08T12:00:00';
    await pumpPeople(tester, facade);

    expect(find.text(kFaceAdultGateText), findsOneWidget,
        reason: 'отказ бэкенда не назван - клиент выдумал бы свой текст');
  });

  testWidgets('вход в «Люди» - из карточки лиц, не вкладкой',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(scopes: kFakePeopleScopes);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: SingleChildScrollView(child: FacesCard(facade: facade)),
      ),
    ));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey<String>('faces-people')));
    await tester.pumpAndSettle();
    expect(find.byType(PeopleView), findsOneWidget,
        reason: 'кнопка «Люди» в карточке лиц не открывает экран людей');
  });
}
