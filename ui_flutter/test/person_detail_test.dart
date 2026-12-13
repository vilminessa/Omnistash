/// Карточка человека (этап L2.4): чтение person_get, кропы, видео/фото и
/// ручные правки - на подмене фасада, без сети.
///
/// Что сверяется через FakeFacade (он пишет тела запросов):
///   * карточка и лица читаются `person_get {id}`, кропы - `get_face_thumbs`,
///     названия - `get_video`; непрочитанное названо, а не выдумано;
///   * переименование/скрытие/привязка лица - под правом mark,
///     слияние/разделение/удаление - под sources; без права цель не уходит,
///     отказ назван текстом;
///   * назначение лица: «Это <человек>» -> face_assign, «Новый человек» ->
///     person_split, «Объединить с…» -> person_merge, отвязка -> face_unassign;
///   * удаление данных - подтверждение §3.8, называющее N, цель disabled до
///     галки;
///   * взрослый человек без adult_ok не запрашивает кроп, отказ бэкенда
///     показывается его текстом.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/people_view.dart';
import 'package:omnistash_ui/person_detail.dart';

import 'fake_facade.dart';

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

const Map<String, Object?> kVideoDetail = <String, Object?>{
  'id': 10, 'title': 'Клип', 'media_kind': 'video', 'platform': 'youtube',
};

/// Карточка открывается маршрутом поверх хозяина: удаление/слияние закрывают
/// её (pop), и тест видит возврат, а не пустой Navigator.
Future<void> pumpDetail(WidgetTester tester, FakeFacade facade,
    {int id = 1}) async {
  // Карточка человека длиннее тестового окна 800x600: большая поверхность
  // избавляет от ensureVisible перед каждым тапом по лицу/диалогу.
  tester.view.physicalSize = const Size(1200, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(MaterialApp(
    home: Builder(
      builder: (BuildContext context) => Scaffold(
        body: Center(
          child: TextButton(
            onPressed: () => Navigator.of(context).push(
                MaterialPageRoute<bool>(
                    builder: (BuildContext context) =>
                        PersonDetail(facade: facade, personId: id))),
            child: const Text('открыть'),
          ),
        ),
      ),
    ),
  ));
  await tester.tap(find.text('открыть'));
  await tester.pumpAndSettle();
}

/// Последнее тело вызова цели по имени: перечитывание после правки добавило
/// в журнал и person_get, поэтому «последний вызов» не годится.
Map<String, Object?>? requestOf(FakeFacade facade, String name) {
  for (final Map<String, Object?> row in facade.faceRequests.reversed) {
    if (row['name'] != name) continue;
    return row['request'] is Map
        ? Map<String, Object?>.from(row['request']! as Map)
        : <String, Object?>{};
  }
  return null;
}

FakeFacade peopleFacade({
  List<String> scopes = kFakePeopleScopes,
  String personName = 'Анна',
  bool adult = false,
  List<Map<String, Object?>>? faces,
  Map<String, Object?>? video,
  String? personWriteRefusal,
  String? videoRefusal,
  String? faceThumbsRefusal,
  String adultOk = '',
}) {
  final List<Map<String, Object?>> personFaces =
      faces ?? <Map<String, Object?>>[faceRow(101, videoId: 10), faceRow(102, videoId: 11)];
  final FakeFacade facade = FakeFacade(
    scopes: scopes,
    people: <Map<String, Object?>>[
      personRow(1, name: personName, adult: adult, cover: 101),
      personRow(2, name: 'Борис', cover: 201),
    ],
    personFaces: <int, List<Map<String, Object?>>>{
      1: personFaces,
      2: <Map<String, Object?>>[faceRow(201)],
    },
    faceThumbUris: <String, String>{
      '101': kThumbUri, '102': kThumbUri, '201': kThumbUri,
    },
    video: video ?? kVideoDetail,
    personWriteRefusal: personWriteRefusal,
    videoRefusal: videoRefusal,
    faceThumbsRefusal: faceThumbsRefusal,
  );
  facade.adultOk = adultOk;
  return facade;
}

void main() {
  testWidgets('карточка читает человека, лица и названия видео',
      (WidgetTester tester) async {
    final FakeFacade facade = peopleFacade();
    await pumpDetail(tester, facade);

    expect(find.byKey(const ValueKey<String>('person-name')), findsOneWidget);
    expect(find.text('Анна'), findsOneWidget);
    expect(find.text('$kPersonFaces (2)'), findsOneWidget);
    expect(find.text('$kPersonVideos (2)'), findsOneWidget,
        reason: 'видео/фото не сгруппированы по уникальным id');
    expect(find.byKey(const ValueKey<String>('person-video-10')), findsOneWidget);
    expect(find.text('Клип'), findsNWidgets(2),
        reason: 'название видео не прочитано из get_video');
    expect(facade.faceThumbRequests.expand((List<int> ids) => ids).toSet(),
        <int>{101, 102});
  });

  testWidgets('переименование уходит person_rename {id, name} под mark',
      (WidgetTester tester) async {
    final FakeFacade facade = peopleFacade();
    await pumpDetail(tester, facade);

    await tester.tap(find.byKey(const ValueKey<String>('person-rename')));
    await tester.pumpAndSettle();
    await tester.enterText(
        find.byKey(const ValueKey<String>('person-rename-field')), 'Аня');
    await tester.tap(find.byKey(const ValueKey<String>('person-rename-apply')));
    await tester.pumpAndSettle();

    expect(requestOf(facade, 'person_rename'),
        <String, Object?>{'id': 1, 'name': 'Аня'});
    expect(find.text('Аня'), findsOneWidget);
  });

  testWidgets('без права mark переименование не уходит, отказ назван',
      (WidgetTester tester) async {
    final FakeFacade facade =
        peopleFacade(scopes: const <String>['read', 'sources']);
    await pumpDetail(tester, facade);

    await tester.tap(find.byKey(const ValueKey<String>('person-rename')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey<String>('person-rename-apply')));
    await tester.pumpAndSettle();

    expect(
        facade.faceRequests
            .where((Map<String, Object?> row) => row['name'] != 'person_get'),
        isEmpty,
        reason: 'правка ушла без права mark');
    expect(find.text(kScopeDeniedText), findsOneWidget);
  });

  testWidgets('скрытие уходит person_hide {id, hidden}',
      (WidgetTester tester) async {
    final FakeFacade facade = peopleFacade();
    await pumpDetail(tester, facade);

    await tester.tap(find.byKey(const ValueKey<String>('person-hide')));
    await tester.pumpAndSettle();
    expect(requestOf(facade, 'person_hide'),
        <String, Object?>{'id': 1, 'hidden': true});
    expect(find.text(kPersonShow), findsOneWidget,
        reason: 'после скрытия карточка не предлагает «Показать»');
  });

  testWidgets('слияние: выбор цели и person_merge {source, target}',
      (WidgetTester tester) async {
    final FakeFacade facade = peopleFacade();
    await pumpDetail(tester, facade);

    await tester.tap(find.byKey(const ValueKey<String>('person-merge')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey<String>('person-merge-target-2')));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey<String>('person-merge-apply')));
    await tester.pumpAndSettle();

    expect(requestOf(facade, 'person_merge'),
        <String, Object?>{'source': 1, 'target': 2});
    expect(find.text('открыть'), findsOneWidget,
        reason: 'после слияния карточка источника не закрылась');
  });

  testWidgets('разделение: отмеченные лица уходят person_split',
      (WidgetTester tester) async {
    final FakeFacade facade = peopleFacade();
    await pumpDetail(tester, facade);

    await tester.tap(find.byKey(const ValueKey<String>('person-split')));
    await tester.pumpAndSettle();
    final FilledButton apply = tester.widget<FilledButton>(
        find.byKey(const ValueKey<String>('person-split-apply')));
    expect(apply.onPressed, isNull,
        reason: 'без отмеченных лиц «Отделить» можно нажать');
    await tester.tap(
        find.byKey(const ValueKey<String>('person-split-check-101')));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey<String>('person-split-apply')));
    await tester.pumpAndSettle();

    expect(requestOf(facade, 'person_split'),
        <String, Object?>{'id': 1, 'face_ids': <int>[101]});
  });

  testWidgets('удаление: подтверждение называет N, цель disabled до галки',
      (WidgetTester tester) async {
    final FakeFacade facade = peopleFacade();
    await pumpDetail(tester, facade);

    await tester.tap(find.byKey(const ValueKey<String>('person-delete')));
    await tester.pumpAndSettle();
    expect(find.textContaining('2'), findsWidgets,
        reason: 'подтверждение не называет число лиц');
    final FilledButton apply = tester.widget<FilledButton>(
        find.byKey(const ValueKey<String>('person-delete-apply')));
    expect(apply.onPressed, isNull,
        reason: '«Удалить» доступно без галки - §3.8 нарушен');

    await tester.tap(find.byKey(const ValueKey<String>('person-delete-check')));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey<String>('person-delete-apply')));
    await tester.pumpAndSettle();

    expect(requestOf(facade, 'person_delete'), <String, Object?>{'id': 1});
    expect(find.text('открыть'), findsOneWidget,
        reason: 'после удаления карточка не закрылась');
  });

  testWidgets('«Это <человек>» уходит face_assign {face_id, person_id}',
      (WidgetTester tester) async {
    final FakeFacade facade = peopleFacade();
    await pumpDetail(tester, facade);

    await tester.tap(find.byKey(const ValueKey<String>('face-101')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey<String>('face-assign-to-2')));
    await tester.pumpAndSettle();

    expect(requestOf(facade, 'face_assign'),
        <String, Object?>{'face_id': 101, 'person_id': 2});
  });

  testWidgets('«Новый человек» уходит person_split одного лица',
      (WidgetTester tester) async {
    final FakeFacade facade = peopleFacade();
    await pumpDetail(tester, facade);

    await tester.tap(find.byKey(const ValueKey<String>('face-102')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey<String>('face-assign-new')));
    await tester.pumpAndSettle();

    expect(requestOf(facade, 'person_split'),
        <String, Object?>{'id': 1, 'face_ids': <int>[102]});
  });

  testWidgets('«Объединить с…» уходит person_merge из диалога лица',
      (WidgetTester tester) async {
    final FakeFacade facade = peopleFacade();
    await pumpDetail(tester, facade);

    await tester.tap(find.byKey(const ValueKey<String>('face-101')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey<String>('face-assign-row-2')));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey<String>('face-assign-merge')));
    await tester.pumpAndSettle();

    expect(requestOf(facade, 'person_merge'),
        <String, Object?>{'source': 1, 'target': 2});
  });

  testWidgets('отвязка лица уходит face_unassign {face_id}',
      (WidgetTester tester) async {
    final FakeFacade facade = peopleFacade();
    await pumpDetail(tester, facade);

    await tester.tap(find.byKey(const ValueKey<String>('face-101')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey<String>('face-unassign')));
    await tester.pumpAndSettle();

    expect(requestOf(facade, 'face_unassign'),
        <String, Object?>{'face_id': 101});
  });

  testWidgets('взрослый без adult_ok: кроп не запрошен, отказ бэкенда назван',
      (WidgetTester tester) async {
    final FakeFacade facade =
        peopleFacade(adult: true, faceThumbsRefusal: kFaceAdultGateText);
    await pumpDetail(tester, facade);

    expect(facade.faceThumbRequests, isEmpty,
        reason: 'кроп взрослого запрошен без adult_ok');
    expect(find.text(kPeopleAdultHidden), findsOneWidget);
  });

  testWidgets('отказ бэкенда на кропы показывается его текстом',
      (WidgetTester tester) async {
    final FakeFacade facade = peopleFacade(
        adult: true,
        adultOk: '2026-12-08T12:00:00',
        faceThumbsRefusal: kFaceAdultGateText);
    await pumpDetail(tester, facade);

    expect(find.text(kFaceAdultGateText), findsOneWidget,
        reason: 'отказ бэкенка не назван - клиент выдумал бы свой текст');
  });

  testWidgets('название видео не прочитано - строка честно называет это',
      (WidgetTester tester) async {
    final FakeFacade facade = peopleFacade(videoRefusal: 'видео не найдено');
    await pumpDetail(tester, facade);

    expect(find.text('видео не найдено'), findsOneWidget);
    expect(find.textContaining(kPersonVideoUnknown), findsWidgets,
        reason: 'строка без названия выдана названием');
  });
}
