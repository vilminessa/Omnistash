/// Карточка «Лица» (Ф8): состояние из faces_status, явное согласие на
/// биометрию (один раз), включение/выключение, отказы права и сервера -
/// на подмене фасада, без сети.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/faces_card.dart';

import 'fake_facade.dart';

/// Все права, которые трогает карточка: чтение, включение (у машины
/// сервера) и выключение.
const List<String> kFacesScopes = <String>[
  'read', 'watch', 'queue', 'sources', 'server_config',
];

Future<void> _pump(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 120));
}

Future<void> pumpCard(WidgetTester tester, FakeFacade facade) async {
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(body: SingleChildScrollView(child: FacesCard(facade: facade))),
  ));
  await _pump(tester);
}

Finder byKey(String key) => find.byKey(ValueKey<String>(key));

/// Тело вызова цели; пустая карта - цель вызвана без аргумента (null), а
/// null - цели не было вовсе: «вызвано без текста» и «не вызвано» не сливаются.
Map<String, Object?>? requestOf(FakeFacade facade, String name) {
  for (final Map<String, Object?> row in facade.facesRequests) {
    if (row['name'] == name) {
      return row['request'] is Map
          ? Map<String, Object?>.from(row['request']! as Map)
          : <String, Object?>{};
    }
  }
  return null;
}

void main() {
  testWidgets('состояние: выключено, без согласия, модель и ffmpeg названы',
      (WidgetTester tester) async {
    final FakeFacade facade =
        FakeFacade(facesModelPresent: false, facesFfmpeg: false);
    await pumpCard(tester, facade);

    expect(facade.calls.contains('faces_status'), true,
        reason: 'состояние лиц не прочитано из faces_status');
    expect(find.text(kFacesDisabled), findsOneWidget);
    expect(find.text(kFacesConsentNone), findsOneWidget);
    expect(find.text(kFacesModelMissing), findsOneWidget,
        reason: 'отсутствие моделей не названо - карточка выглядела бы готовой');
    expect(find.text(kFacesFfmpegMissing), findsOneWidget);
    expect(find.text(kFacesIndexingIdle), findsOneWidget,
        reason: 'честное состояние индексации не названо');
    expect(facade.facesRequests, isEmpty,
        reason: 'карточка включила/выключила распознавание сама');
  });

  testWidgets('согласие спрашивается явно: галка обязательна, дата пишется',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(scopes: kFacesScopes);
    await pumpCard(tester, facade);

    await tester.tap(byKey('faces-enable'));
    await tester.pumpAndSettle();
    expect(find.text(kFacesOptinTitle), findsOneWidget,
        reason: 'согласие на биометрию не спрошено до включения');
    final FilledButton accept =
        tester.widget<FilledButton>(byKey('faces-consent-accept'));
    expect(accept.onPressed, isNull,
        reason: 'без галки согласие можно отправить молча');

    await tester.ensureVisible(byKey('faces-consent-check'));
    await tester.tap(byKey('faces-consent-check'));
    await tester.pump();
    await tester.tap(byKey('faces-consent-accept'));
    await tester.pumpAndSettle();

    final Map<String, Object?>? request = requestOf(facade, 'faces_enable');
    expect(request, isNotNull, reason: 'включение не отправлено после согласия');
    expect(request!['biometrics'], true,
        reason: 'явное согласие не передано флагом biometrics');
    expect(facade.facesConsentAt.isNotEmpty, true,
        reason: 'дата согласия не записана');
    expect(find.text(kFacesEnabled), findsOneWidget);
    expect(find.textContaining(facade.facesConsentAt), findsOneWidget,
        reason: 'датированное согласие не показано после включения');
    expect(find.text(kFacesOptinTitle), findsNothing);
  });

  testWidgets('второй раз согласие не спрашивается',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(
        scopes: kFacesScopes, facesConsentAt: '2026-12-09T09:00:00');
    await pumpCard(tester, facade);

    await tester.tap(byKey('faces-enable'));
    await tester.pumpAndSettle();
    expect(find.text(kFacesOptinTitle), findsNothing,
        reason: 'повторный вопрос о уже данном согласии');
    final Map<String, Object?>? request = requestOf(facade, 'faces_enable');
    expect(request, isNotNull);
    expect(request!['biometrics'], isNot(true),
        reason: 'повторное согласие отправлено, хотя дата уже есть');
    expect(find.text(kFacesEnabled), findsOneWidget);
  });

  testWidgets('отмена диалога не включает распознавание',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(scopes: kFacesScopes);
    await pumpCard(tester, facade);

    await tester.tap(byKey('faces-enable'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(OutlinedButton, kFacesCancel));
    await tester.pumpAndSettle();

    expect(requestOf(facade, 'faces_enable'), isNull,
        reason: 'отказ в диалоге всё равно отправил включение');
    expect(find.text(kFacesDisabled), findsOneWidget);
  });

  testWidgets('выключение называет, что данные сохранены',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(
        scopes: kFacesScopes,
        facesEnabled: true,
        facesConsentAt: '2026-12-09T09:00:00');
    await pumpCard(tester, facade);
    expect(find.text(kFacesEnabled), findsOneWidget,
        reason: 'состояние «включено» не прочитано из faces_status');

    final OutlinedButton button =
        tester.widget<OutlinedButton>(byKey('faces-disable'));
    expect(button.onPressed, isNotNull, reason: 'кнопка выключения недоступна');
    await tester.tap(byKey('faces-disable'));
    await tester.pumpAndSettle();
    expect(requestOf(facade, 'faces_disable'), isNotNull,
        reason: 'выключение не отправлено');
    expect(find.text(kFacesDisableKept), findsOneWidget,
        reason: 'выключение не назвало, что данные и согласие остались');
    expect(find.text(kFacesDisabled), findsOneWidget);
    expect(find.textContaining(facade.facesConsentAt), findsOneWidget,
        reason: 'дата согласия пропала из карточки после выключения');
  });

  testWidgets('без права server_config включение не уходит',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(
        scopes: const <String>['read', 'sources'],
        facesConsentAt: '2026-12-09T09:00:00');
    await pumpCard(tester, facade);

    await tester.tap(byKey('faces-enable'));
    await tester.pumpAndSettle();
    expect(requestOf(facade, 'faces_enable'), isNull,
        reason: 'цель ушла без права server_config');
    expect(find.text(kScopeDeniedText), findsOneWidget,
        reason: 'отсутствие права не названо текстом');
  });

  testWidgets('без права sources выключение не уходит',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(
        scopes: const <String>['read', 'server_config'],
        facesEnabled: true,
        facesConsentAt: '2026-12-09T09:00:00');
    await pumpCard(tester, facade);

    await tester.tap(byKey('faces-disable'));
    await tester.pumpAndSettle();
    expect(requestOf(facade, 'faces_disable'), isNull,
        reason: 'цель ушла без права sources');
    expect(find.text(kScopeDeniedText), findsOneWidget);
  });

  testWidgets('отказ сервера без согласия назван его текстом',
      (WidgetTester tester) async {
    const String refusal =
        'Нужно явное согласие на биометрию: без него распознавание лиц не '
        'включается';
    final FakeFacade facade = FakeFacade(
        scopes: kFacesScopes,
        facesConsentAt: '2026-12-09T09:00:00',
        facesEnableRefusal: refusal);
    await pumpCard(tester, facade);

    await tester.tap(byKey('faces-enable'));
    await tester.pumpAndSettle();
    expect(find.text(refusal), findsOneWidget,
        reason: 'отказ сервера не назван - клиент выдумал бы свой текст');
    expect(find.text(kFacesDisabled), findsOneWidget);
  });

  testWidgets('с чужого адреса включение подписано отказом до запроса',
      (WidgetTester tester) async {
    final FakeFacade facade = FakeFacade(
        scopes: kFacesScopes,
        serverSide: false,
        facesConsentAt: '2026-12-09T09:00:00');
    await pumpCard(tester, facade);

    await tester.tap(byKey('faces-enable'));
    await tester.pumpAndSettle();
    expect(requestOf(facade, 'faces_enable'), isNull,
        reason: 'включение ушло с чужого адреса: его решает человек у сервера');
    expect(find.text(kFacesDeniedRemote), findsOneWidget);
  });
}
