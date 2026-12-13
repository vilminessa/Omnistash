/// Взрослая вкладка (M15, параллель W6): гейт 18+ в Flutter-оболочке.
///
/// Что сверяет тест (через OmnistashApp и FakeFacade - проводка записывается):
///   * скрыта: без adult_ok (legal_state под правом read) вкладки нет даже
///     при включённом флаге show_adult_tab - флаг сам по себе доступа не даёт
///     (app/api/legal.py: adult_tab, канон app.js:5974-5977);
///   * подтверждение: 18+ диалог (галка до «Принять», §3.8) фиксирует
///     legal_accept {adult, aup} под правом queue и adult_tab_show под правом
///     server_config - вкладка появляется только после обоих вызовов;
///   * дата: подтверждение датировано и хранится (adult_ok из legal_state;
///     повторное принятие не откатывает первую дату - app/legal.py);
///   * скрыть снова: adult_tab_hide выключает флаг, вкладка исчезает и окно
///     возвращается на Библиотеку (канон syncAdultTab, app.js:287-295);
///   * отказ: отказ сервера назван текстом, вкладка не появляется;
///   * без права read legal_state не вызывается, причина названа.

library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/library_view.dart';
import 'package:omnistash_ui/platform_tabs.dart';
import 'package:omnistash_ui/settings.dart';
import 'package:omnistash_ui/tabs.dart';

import 'fake_facade.dart';

const String _adultTab = 'Взрослая площадка 18+';

Future<void> _pump(WidgetTester tester) async {
  // Библиотека опрашивает poll каждые kPollIntervalMs; переход табов
  // анимируется - кадры фиксированные, pumpAndSettle с таймером не завершится.
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 300));
  await tester.pump(const Duration(milliseconds: kPollIntervalMs));
}

FakeFacade _facade({Map<String, Object?> settings = const <String, Object?>{},
    List<String>? scopes,
    List<Map<String, Object?>> platforms = kFakePlatforms}) =>
    FakeFacade(
      total: 1,
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ],
      settingsExtra: settings,
      platformRows: platforms,
      // Взрослая вкладка показывает/скрывает флаг под server_config
      // (app/http/scopes.py: adult_tab_show/hide), подтверждение - под queue.
      scopes: scopes ?? <String>[...kFakeScopes, 'server_config'],
    );

Future<void> _confirmAdult(WidgetTester tester) async {
  await tester.tap(find.text(kAdultConfirmLabel));
  await tester.pump();
  expect(find.text(kAdultDialogTitle), findsOneWidget,
      reason: 'диалог 18+ не открылся - подтверждение ушло бы молча');
  final FilledButton accept = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, kLegalAccept));
  expect(accept.onPressed, isNull,
      reason: '«Принять» активна до галки - согласие принялось бы без человека (§3.8)');
  await tester.tap(find.byKey(const ValueKey<String>('adult-check')));
  await tester.pump();
  await tester.tap(find.text(kLegalAccept));
  await _pump(tester);
}

void main() {
  testWidgets('скрыта: без adult_ok вкладки взрослой площадки нет',
      (tester) async {
    final facade = _facade();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(find.text(_adultTab), findsNothing,
        reason: 'вкладка взрослой площадки видна без подтверждения 18+ - '
            'гейт обойдён одним флагом (S-E1)');
    expect(find.byType(Tab), findsNWidgets(kTabLabels.length),
        reason: 'вкладка добавлена без adult_ok');
    expect(facade.calls, contains('legal_state'),
        reason: 'факт 18+ не прочитан из legal_state');
  });

  testWidgets('подтверждение: диалог 18+ даёт legal_accept и adult_tab_show',
      (tester) async {
    final facade = _facade(settings: <String, Object?>{
      'show_adult_tab': true,
    });
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    // Флаг включён, но факта нет: вкладки нет, причина названа.
    expect(find.text(_adultTab), findsNothing,
        reason: 'флаг show_adult_tab сам открыл вкладку - гейт обойдён');
    expect(find.text(kAdultHiddenNote), findsOneWidget,
        reason: 'скрытая вкладка не называет причину - молчание');

    await _confirmAdult(tester);

    final List<String> names = <String>[
      for (final Map<String, Object?> call in facade.legalRequests)
        '${call['name']}',
    ];
    expect(names, containsAll(<String>['legal_accept', 'adult_tab_show']),
        reason: 'подтверждение не провело legal_accept и adult_tab_show: '
            'вкладка не может считаться открытой');
    final Map<String, Object?> accepted = facade.legalRequests
        .firstWhere((Map<String, Object?> call) =>
            call['name'] == 'legal_accept')['request'] as Map<String, Object?>;
    expect(accepted['adult'], true,
        reason: 'факт 18+ не передан - подтверждение не датируется');
    expect(accepted['aup'], true,
        reason: '18+ принят без правил - канон фиксирует оба факта одним '
            'принятием');
    expect(facade.adultOk, isNotEmpty,
        reason: 'сервер не датировал подтверждение');
    expect(find.text(_adultTab), findsOneWidget,
        reason: 'после подтверждения и show вкладка не появилась');
  });

  testWidgets('дата: подтверждение показано датой и не переписывается',
      (tester) async {
    final facade = _facade(settings: <String, Object?>{
      'show_adult_tab': true,
    })..adultOk = '2026-01-02T03:04:05';
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    await tester.tap(find.text(_adultTab));
    await _pump(tester);
    expect(find.textContaining('2026-01-02T03:04:05'), findsOneWidget,
        reason: 'дата подтверждения 18+ не названа на панели - факт без даты');

    // Повторное принятие не откатывает первую дату (app/legal.py: даты
    // пишутся один раз - юридически важен первый момент).
    await facade.call('legal_accept', <String, Object?>{'adult': true});
    expect(facade.adultOk, '2026-01-02T03:04:05',
        reason: 'повторное принятие переписало дату 18+');
  });

  testWidgets(
      'скрыть снова: adult_tab_hide убирает вкладку и возвращает на Библиотеку',
      (tester) async {
    final facade = _facade(settings: <String, Object?>{
      'show_adult_tab': true,
    })..adultOk = '2026-01-02T03:04:05';
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);
    await tester.tap(find.text(_adultTab));
    await _pump(tester);

    await tester.tap(find.text(kAdultHideLabel));
    await _pump(tester);

    expect(
        facade.legalRequests.any((Map<String, Object?> call) =>
            call['name'] == 'adult_tab_hide'),
        isTrue,
        reason: 'скрытие не провело adult_tab_hide - флаг остался бы включён');
    expect(find.text(_adultTab), findsNothing,
        reason: 'вкладка осталась после скрытия');
    expect(find.text('Клип 0'), findsOneWidget,
        reason: 'окно не вернулось на Библиотеку (канон syncAdultTab)');
    expect(facade.adultOk, isNotEmpty,
        reason: 'скрытие сняло факт 18+ - согласие человека не снимается');
  });

  testWidgets('отказ: отказ сервера назван текстом, вкладка не появляется',
      (tester) async {
    final facade = _facade(settings: <String, Object?>{
      'show_adult_tab': true,
    })..adultRefusal = 'сервер: подтверждение отклонено';
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);
    await _confirmAdult(tester);

    expect(find.text('сервер: подтверждение отклонено'), findsOneWidget,
        reason: 'отказ сервера не назван - молчание вместо причины (§8)');
    expect(find.text(_adultTab), findsNothing,
        reason: 'вкладка появилась вопреки отказу сервера');
  });

  testWidgets('без права read legal_state не вызывается, причина названа',
      (tester) async {
    final facade = _facade(
      settings: <String, Object?>{'show_adult_tab': true},
      scopes: <String>['watch'],
    );
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(facade.calls, isNot(contains('legal_state')),
        reason: 'факт 18+ запрошен без подписанного права read (§4)');
    expect(find.text(kScopeDeniedText), findsWidgets,
        reason: 'отказ по праву не назван текстом');
    expect(find.text(_adultTab), findsNothing);
  });

  // -- M3: единый язык вкладок ----------------------------------------------

  testWidgets('взрослая - чип общего ряда с «18+» и подсказкой, без дубля',
      (tester) async {
    final facade = _facade(settings: <String, Object?>{'show_adult_tab': true})
      ..adultOk = '2026-01-02T03:04:05';
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(
        find.descendant(
            of: find.byType(PlatformTabsBar), matching: find.text(_adultTab)),
        findsOneWidget,
        reason: 'вход во взрослую панель не в общем ряду площадок или '
            'продублирован отдельной кнопкой справа');
    expect(find.byTooltip(kAdultNote), findsOneWidget,
        reason: 'подсказка чипа взрослой площадки не названа');

    // Панель открывает тот же чип, крошки называют путь.
    await tester.tap(find.text(_adultTab));
    await _pump(tester);
    expect(find.text('Библиотека / Взрослая площадка'), findsOneWidget,
        reason: 'крошки не называют открытую взрослую панель');
  });

  testWidgets('взрослая площадка из списка - один нейтральный чип',
      (tester) async {
    final facade = _facade(
      settings: <String, Object?>{'show_adult_tab': true},
      platforms: <Map<String, Object?>>[
        ...kFakePlatforms,
        <String, Object?>{
          'id': 'adultone', 'label': 'Взрослая X', 'adult': true,
          'count': 3, 'hidden': false, 'catalog': false, 'channels': false,
        },
      ],
    )..adultOk = '2026-01-02T03:04:05';
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(find.text(_adultTab), findsOneWidget,
        reason: 'взрослая площадка списка и вход гейта дали два одинаковых чипа');
    expect(find.text('Взрослая X'), findsNothing,
        reason: 'чип назвал имя взрослой площадки - подпись обязана быть '
            'нейтральной (i18n adult.site)');
  });
}
