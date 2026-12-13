/// Карточка настроек (W3 шаг 1) в форме master-detail (аудит M2): навигация
/// секций слева (на узком окне - выпадающий список сверху), справа одна
/// открытая секция; поиск по подписям и ключам фильтрует навигацию и поля;
/// редкие секции живут в группе «Дополнительно» и раскрыты, только если уже
/// настроены или несут ошибку; хинт - одна строка с «i» на полный текст;
/// длинный набор значений - выпадающий список, сегменты - только короткие;
/// «Лица» и «О программе» - пункты навигации, а не хвост секции. Проводка
/// save_setting прежняя: право подписано до запроса, значение пишется только
/// при изменении, отказ назван текстом сервера, hidden не рисуются, секретные
/// ключи читают признак «установлен» вместо значения.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/about_screen.dart';
import 'package:omnistash_ui/account_card.dart';
import 'package:omnistash_ui/faces_card.dart';
import 'package:omnistash_ui/ffmpeg_card.dart';
import 'package:omnistash_ui/neumorphism.dart';
import 'package:omnistash_ui/peers_card.dart';
import 'package:omnistash_ui/refresh_card.dart';
import 'package:omnistash_ui/serve_card.dart';
import 'package:omnistash_ui/settings.dart';
import 'package:omnistash_ui/storages_card.dart';

import 'fake_facade.dart';

/// Снимок: значения карточки из настроек бэкенда (as_public форма).
Map<String, Object?> snapshot({
  String theme = 'dark',
  Object? colViews = true,
  Map<String, Object?> extra = const <String, Object?>{},
}) =>
    <String, Object?>{
      'theme': theme,
      'font_size': 13,
      'col_views': colViews,
      ...extra,
    };

Future<void> _pump(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 120));
}

/// Секции зеркала в порядке первого появления (hidden не считаются) - тот же
/// обход, что у навигации карточки, но в тесте он независимый.
List<String> schemaSections() {
  final List<String> out = <String>[];
  for (final Map<String, Object?> entry in kSettingsFields) {
    if (entry['hidden'] == true) continue;
    final String section = entry['section'] as String;
    if (section.isEmpty || out.contains(section)) continue;
    out.add(section);
  }
  return out;
}

List<Map<String, Object?>> fieldsOf(String section) => <Map<String, Object?>>[
      for (final Map<String, Object?> entry in kSettingsFields)
        if (entry['hidden'] != true && entry['section'] == section) entry,
    ];

Finder nav(String section) =>
    find.byKey(ValueKey<String>('settings-nav-$section'));

Finder field(String key) => find.byKey(ValueKey<String>('field-$key'));

/// Контрол choice по ключу схемы: сегменты или выпадающий список.
Finder choice(String key) => find.byWidgetPredicate((Widget widget) =>
    (widget is SegmentedButton<String> &&
        widget.key == ValueKey<String>('segments-$key')) ||
    (widget is DropdownButton<String> &&
        widget.key == ValueKey<String>('choice-$key')));

/// Поля зеркала находим по ключу схемы (ValueKey `field-<key>`): карточки
/// transient-виджетов (доступ, хранилища) добавляют свои TextField, и индекс
/// съезжал бы молча - сверка по позиции была бы ложью.
Finder mirrorFields() => find.byWidgetPredicate((Widget widget) =>
    widget is NeumorphicTextField &&
    widget.key is ValueKey<String> &&
    (widget.key as ValueKey<String>).value.startsWith('field-'));

/// Ввод в текстовое поле: явный фокус узла и кадр до текста - тестовый ввод
/// подключается к полю только после того, как узел сфокусирован (факт
/// прогона master-detail: без явного фокуса receiveAction уходил в никуда),
/// затем текст и Enter - тот же путь, что у человека. Привязка тестовой
/// клавиатуры сбрасывается: после Enter поле теряет фокус, а повторная
/// установка того же EditableText соединение не открывает (факт прогона
/// второго ввода).
Future<void> submit(
    WidgetTester tester, Finder finder, String text) async {
  await tester.ensureVisible(finder);
  await tester.pump();
  // Предыдущий ввод мог оставить фокус: сначала снимаем его, чтобы связь
  // ввода закрылась и привязка тестовой клавиатуры сбросилась (факт прогона
  // второго ввода), затем фокусируем поле явно.
  FocusManager.instance.primaryFocus?.unfocus();
  await tester.pump();
  tester
      .widget<TextField>(
          find.descendant(of: finder, matching: find.byType(TextField)))
      .focusNode!
      .requestFocus();
  await tester.pump();
  await tester.enterText(finder, text);
  await tester.testTextInput.receiveAction(TextInputAction.done);
  await _pump(tester);
}

/// Пункт навигации: на широком окне - строка рельсы, на узком - элемент
/// выпадающего списка (он же текст в закрытом списке, поэтому берётся
/// последний - пункт меню лежит в оверлее).
Future<void> openSection(WidgetTester tester, String section) async {
  final Finder dropdown =
      find.byKey(const ValueKey<String>('settings-section-dropdown'));
  if (dropdown.evaluate().isNotEmpty) {
    await tester.tap(dropdown);
    await tester.pumpAndSettle();
    final Finder item = find.text(sectionTitle(section)).last;
    await tester.ensureVisible(item);
    await tester.pump();
    await tester.tap(item);
    await tester.pumpAndSettle();
    return;
  }
  if (nav(section).evaluate().isEmpty &&
      kSettingsAdvancedSections.contains(section)) {
    await openAdvanced(tester);
  }
  final Finder item = nav(section);
  expect(item, findsOneWidget, reason: 'пункт навигации $section не найден');
  await tester.ensureVisible(item);
  await tester.pump();
  await tester.tap(item);
  await tester.pump();
}

Future<void> openAdvanced(WidgetTester tester) async {
  final Finder toggle =
      find.byKey(const ValueKey<String>('settings-advanced'));
  await tester.ensureVisible(toggle);
  await tester.pump();
  await tester.tap(toggle);
  await tester.pump();
}

String sectionTitle(String section) =>
    kSettingsSectionTitles[section] ?? section;

void main() {
  testWidgets('навигация: секции зеркала по одной, группы, лица и о программе',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);

    // Вступление - о том, что видит человек, без имён кода (аудит M2).
    expect(find.textContaining(kSettingsIntro), findsOneWidget);
    expect(kSettingsIntro.contains('save_setting'), false,
        reason: 'вступление называет техническое имя save_setting');
    expect(kSettingsIntro.contains('server_config'), false,
        reason: 'вступление называет техническое имя server_config');

    // Группа «Основное»: обычные секции по одной строке навигации. Заголовок
    // группы ищется в рельсе: слово «Основное» носит и метка хранилища.
    expect(
        find.descendant(
            of: find.byKey(const ValueKey<String>('settings-nav-scroll')),
            matching: find.text(kSettingsMainGroup)),
        findsOneWidget);
    for (final String section in schemaSections()) {
      if (kSettingsAdvancedSections.contains(section)) continue;
      expect(nav(section), findsOneWidget,
          reason: 'секция $section потеряна в навигации');
    }
    // Редкие секции не раскрыты: все значения по дефолтам, ошибок нет.
    for (final String section in kSettingsAdvancedSections) {
      expect(nav(section), findsNothing,
          reason: 'редкая секция $section раскрыта без настройки и ошибки');
    }
    await openAdvanced(tester);
    for (final String section in kSettingsAdvancedSections) {
      expect(nav(section), findsOneWidget,
          reason: 'после раскрытия группы $section не видна');
    }
    // Лица и «О программе» - пункты навигации вне формы настроек.
    expect(nav(kSettingsFacesSection), findsOneWidget);
    expect(nav(kSettingsAboutSection), findsOneWidget);
  });

  testWidgets('одна открытая секция: выбор меняет видимую страницу справа',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);

    // Дефолт - первая секция аудита: Библиотека, её поля и карточки.
    expect(find.byKey(const ValueKey<String>('settings-detail-stack')),
        findsOneWidget);
    expect(find.byType(StoragesCard), findsOneWidget);
    final Finder colViews =
        find.byKey(const ValueKey<String>('switch-col_views'));
    await tester.ensureVisible(colViews);
    await tester.pump();
    expect(colViews.hitTestable(), findsOneWidget);

    await openSection(tester, 'Загрузка');
    final Finder delay = find.byKey(const ValueKey<String>('field-delay_ms'));
    await tester.ensureVisible(delay);
    await tester.pump();
    expect(delay.hitTestable(), findsOneWidget);
    // Страница Библиотеки осталась в дереве (состояние сохранено), но не
    // видна: hit-test до неё не доходит.
    expect(colViews.hitTestable(), findsNothing,
        reason: 'скрытая секция осталась доступной: открыто больше одной');
  });

  testWidgets('каждое видимое поле зеркала на своей секции - свой контрол',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);
    bool advancedOpened = false;
    for (final String section in schemaSections()) {
      if (kSettingsAdvancedSections.contains(section) && !advancedOpened) {
        await openAdvanced(tester);
        advancedOpened = true;
      }
      await openSection(tester, section);
      final Finder page =
          find.byKey(ValueKey<String>('settings-page-$section'));
      expect(page, findsOneWidget,
          reason: 'страницы секции $section нет в master-detail');
      final List<Map<String, Object?>> fields = fieldsOf(section);
      expect(
          find.descendant(of: page, matching: mirrorFields()),
          findsNWidgets(fields
              .where((Map<String, Object?> entry) =>
                  entry['type'] == 'int' || entry['type'] == 'str')
              .length),
          reason: 'текстовых полей секции $section не столько, сколько в зеркале');
      for (final Map<String, Object?> entry in fields) {
        final String key = entry['key'] as String;
        switch (entry['type'] as String) {
          case 'bool':
            expect(
                find.descendant(
                    of: page,
                    matching: find.byKey(ValueKey<String>('switch-$key'))),
                findsOneWidget,
                reason: 'флажок $key не нарисован');
          case 'int':
          case 'str':
            expect(find.descendant(of: page, matching: field(key)),
                findsOneWidget,
                reason: 'поле $key не нарисовано');
          case 'choice':
            expect(find.descendant(of: page, matching: choice(key)),
                findsOneWidget,
                reason: 'выбор $key не нарисован');
        }
      }
    }
  });

  testWidgets('построенные карточки живут в своих секциях без заглушек',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);
    // Библиотека: хранилища и метаданные с площадки.
    expect(find.byType(StoragesCard), findsOneWidget);
    expect(find.byType(RefreshMetaCard), findsOneWidget);
    // Загрузка: ffmpeg и подпись действия из схемы.
    await openSection(tester, 'Загрузка');
    expect(find.byType(FfmpegCard), findsOneWidget);
    expect(find.text('Скачать ffmpeg'), findsOneWidget);
    // Mesh: диалог участников.
    await openSection(tester, 'Mesh');
    expect(find.byType(PeersCard), findsOneWidget);
    expect(find.text('Профиль и поиск участников…'), findsOneWidget);
    // Доступ по HTTPS.
    await openSection(tester, 'Доступ по HTTPS');
    expect(find.byType(ServeAccessCard), findsOneWidget);
    // Аккаунты Google.
    await openSection(tester, 'Аккаунт Google');
    expect(find.byType(AccountCard), findsOneWidget);
    // Заглушек виджетов нет: все transient-поля схемы построены.
    expect(kSettingsWidgetsNotBuilt.length, 0);
    expect(kSettingsWidgetsBuilt.length, 6);
  });

  testWidgets('поиск: фильтрует навигацию и поля по подписям и ключам',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);
    final Finder search = find.byKey(const ValueKey<String>('settings-search'));
    await tester.enterText(search, 'mesh');
    await _pump(tester);
    // Навигация сузилась до Mesh (ключи mesh_*), Библиотека ушла.
    expect(nav('Mesh'), findsOneWidget);
    expect(nav('Библиотека'), findsNothing);
    // Запрос сужает и поля открытой секции: «Порт своего» есть только у
    // mesh_port, остальные поля Mesh уходят.
    await tester.enterText(search, 'Порт своего');
    await _pump(tester);
    await openSection(tester, 'Mesh');
    expect(field('mesh_port'), findsOneWidget);
    expect(find.byKey(const ValueKey<String>('switch-mesh_enabled')),
        findsNothing, reason: 'поле вне запроса осталось на экране');
    // Очистка запроса возвращает все поля секции.
    await tester.enterText(search, '');
    await _pump(tester);
    expect(find.byKey(const ValueKey<String>('switch-mesh_enabled')),
        findsOneWidget);
    expect(find.byKey(const ValueKey<String>('switch-relay_enabled')),
        findsOneWidget);
  });

  testWidgets('поиск по подписи поля находит секцию', (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);
    await tester.enterText(
        find.byKey(const ValueKey<String>('settings-search')), 'Порт своего');
    await _pump(tester);
    // «Порт своего mesh-сервера» - поле Mesh: текст набран в другом регистре
    // и с пробелами, поиск по подписи не зависит от регистра.
    expect(nav('Mesh'), findsOneWidget);
    expect(nav('Библиотека'), findsNothing);
  });

  testWidgets('группа Дополнительно раскрыта у настроенной секции',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
          body: SettingsHome(
              facade: facade,
              settings: snapshot(extra: <String, Object?>{
                'mesh_nick': 'Сосед',
              }))),
    ));
    await _pump(tester);
    expect(nav('Mesh'), findsOneWidget,
        reason: 'настроенная секция спрятана в свёрнутой группе');
  });

  testWidgets('ошибка записи держит группу Дополнительно раскрытой',
      (tester) async {
    final facade = FakeFacade(
      scopes: const <String>['read', 'watch', 'queue', 'server_config'],
      persistError: 'сервер не принял значение',
    );
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);
    await openAdvanced(tester);
    await openSection(tester, 'Mesh');
    await submit(tester, field('mesh_nick'), 'Сосед');
    expect(find.textContaining('сервер не принял значение'), findsOneWidget);
    // Попытка свернуть группу: ошибка не даёт спрятать её секцию.
    await openAdvanced(tester);
    expect(nav('Mesh'), findsOneWidget,
        reason: 'секция с ошибкой спряталась в свёрнутой группе');
  });

  testWidgets('узкое окно: навигация выпадающим списком сверху',
      (tester) async {
    tester.view.physicalSize = const Size(600, 500);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);
    expect(find.byKey(const ValueKey<String>('settings-section-dropdown')),
        findsOneWidget);
    expect(nav('Библиотека'), findsNothing,
        reason: 'на узком окне рельса навигации не рисуется');
    await openSection(tester, 'Загрузка');
    expect(field('delay_ms'), findsOneWidget,
        reason: 'выбор из выпадающего списка не открыл секцию');
  });

  testWidgets('флажок пишет только изменённое значение и перечитывает снимок',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>[
      'read', 'watch', 'queue', 'server_config',
    ]);
    var reloads = 0;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(
        facade: facade,
        settings: snapshot(colViews: false),
        onReload: () => reloads++,
      )),
    ));
    await _pump(tester);

    final Finder colSwitch =
        find.byKey(const ValueKey<String>('switch-col_views'));
    await tester.ensureVisible(colSwitch);
    await tester.tap(colSwitch);
    await _pump(tester);
    expect(facade.savedSettings, <Map<String, Object?>>[
      <String, Object?>{'key': 'col_views', 'value': true},
    ], reason: 'проводка save_setting не та, что канон {key, value}');
    expect(reloads, 1, reason: 'успешная запись не перечитала снимок');
    expect(facade.savedSettings.length, 1);
  });

  testWidgets('отказ save_setting назван текстом сервера, снимок не изменён',
      (tester) async {
    final facade = FakeFacade(
      scopes: const <String>['read', 'watch', 'queue', 'server_config'],
      persistError: 'не выдан скоуп server_config',
    );
    var reloads = 0;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(
        facade: facade,
        settings: snapshot(colViews: false),
        onReload: () => reloads++,
      )),
    ));
    await _pump(tester);

    final Finder colSwitch =
        find.byKey(const ValueKey<String>('switch-col_views'));
    await tester.ensureVisible(colSwitch);
    await tester.tap(colSwitch);
    await _pump(tester);
    expect(find.textContaining('не выдан скоуп server_config'), findsOneWidget,
        reason: 'отказ внутри 200 показан молча: человек не знает причину');
    expect(reloads, 0);
    // Значение остаётся прежним (отказ не «применён»).
    final switchWidget = tester.widget<NeumorphicSwitch>(colSwitch);
    expect(switchWidget.value, false,
        reason: 'отказанный флажок остался включённым - отказ не показан');
  });

  testWidgets('транспортный отказ (403) назван, запись не применяется',
      (tester) async {
    final facade = FakeFacade(
      scopes: const <String>['read', 'watch', 'queue', 'server_config'],
      persistThrow: true,
    );
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
          body: SettingsHome(facade: facade, settings: snapshot(colViews: false))),
    ));
    await _pump(tester);

    final Finder colSwitch =
        find.byKey(const ValueKey<String>('switch-col_views'));
    await tester.ensureVisible(colSwitch);
    await tester.tap(colSwitch);
    await _pump(tester);
    expect(find.textContaining('запись не прошла'), findsOneWidget,
        reason: 'транспортный отказ показан молча');
    expect(find.textContaining('403'), findsOneWidget,
        reason: 'код отказа не назван в тексте');
  });

  testWidgets('право server_config подписывается до запроса', (tester) async {
    final facade = FakeFacade(scopes: const <String>['read', 'watch']);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
          body: SettingsHome(facade: facade, settings: snapshot(colViews: false))),
    ));
    await _pump(tester);

    final Finder colSwitch =
        find.byKey(const ValueKey<String>('switch-col_views'));
    await tester.ensureVisible(colSwitch);
    await tester.tap(colSwitch);
    await _pump(tester);
    expect(facade.calls.contains('save_setting'), false,
        reason: 'вызов без права ушёл на сервер: подпись до запроса потеряна');
    expect(find.textContaining(kScopeDeniedText), findsOneWidget,
        reason: 'отказ права не назван текстом i18n http.scope');
  });

  testWidgets('права не прочитаны: запись не отправляется, причина названа',
      (tester) async {
    final facade = FakeFacade(
        accessRefusal: 'ключ доступа не принят - привязка не завершена');
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
          body: SettingsHome(facade: facade, settings: snapshot(colViews: false))),
    ));
    await _pump(tester);

    final Finder colSwitch =
        find.byKey(const ValueKey<String>('switch-col_views'));
    await tester.ensureVisible(colSwitch);
    await tester.tap(colSwitch);
    await _pump(tester);
    expect(facade.calls.contains('save_setting'), false);
    // Отказ whoami назван в каждой карточке, которая не имеет права:
    // настроек и хранилищ - молча «не сохранено» не выглядит.
    expect(find.textContaining('привязка не завершена'), findsAtLeastNWidgets(1),
        reason:
            'отказ whoami показан молча: человек не знает, что ключ не принят');
  });

  testWidgets('choice: сегменты для коротких, выпадающий список для длинных',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);
    bool advancedOpened = false;
    for (final String section in schemaSections()) {
      if (kSettingsAdvancedSections.contains(section) && !advancedOpened) {
        await openAdvanced(tester);
        advancedOpened = true;
      }
      await openSection(tester, section);
      for (final Map<String, Object?> entry in fieldsOf(section)) {
        if (entry['type'] != 'choice') continue;
        final List<List<String>> pairs =
            (entry['choices'] as List).cast<List<String>>();
        final bool compact = pairs.length <= 3 &&
            pairs.every((List<String> pair) => pair[1].length <= 16);
        final String key = entry['key'] as String;
        expect(
            find.byKey(ValueKey<String>(
                '${compact ? 'segments' : 'choice'}-$key')),
            findsOneWidget,
            reason: 'форма выбора $key не та: короткие - сегменты, '
                'длинный набор - выпадающий список (аудит M2)');
      }
    }
    // Явные примеры аудита: тема, семейство шрифта и перекодировка - списки.
    await openSection(tester, 'Внешний вид');
    expect(find.byKey(const ValueKey<String>('choice-theme')), findsOneWidget);
    expect(find.byKey(const ValueKey<String>('choice-font_family')),
        findsOneWidget);
    expect(find.byKey(const ValueKey<String>('segments-language')),
        findsOneWidget);
    await openSection(tester, 'Загрузка');
    expect(find.byKey(const ValueKey<String>('choice-transcode')),
        findsOneWidget);
  });

  testWidgets('тема: выпадающий список пишет выбор, повтор не пишет',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>[
      'read', 'watch', 'queue', 'server_config',
    ]);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);
    await openSection(tester, 'Внешний вид');
    final Finder theme = find.byKey(const ValueKey<String>('choice-theme'));
    await tester.tap(theme);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Светлая').last);
    await tester.pumpAndSettle();
    expect(facade.savedSettings, <Map<String, Object?>>[
      <String, Object?>{'key': 'theme', 'value': 'light'},
    ], reason: 'выбор темы не проведён проводкой {key, value}');
    expect(tester.widget<DropdownButton<String>>(theme).value, 'light',
        reason: 'выбранная тема не отражена в списке после записи');
    // Повтор того же значения настройку не пишет (канон app.js).
    await tester.tap(theme);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Светлая').last);
    await tester.pumpAndSettle();
    expect(facade.savedSettings.length, 1,
        reason: 'повторный выбор того же значения пишет настройку молча');
  });

  testWidgets('сегменты: выбор пишет, повтор не пишет', (tester) async {
    final facade = FakeFacade(scopes: const <String>[
      'read', 'watch', 'queue', 'server_config',
    ]);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);
    // view_mode - 2 коротких значения: сегменты. Сегмент прокручивается в
    // кадр: тап по невидимому контролу попадает мимо.
    final Finder tile = find.text('Плитка с превью');
    await tester.ensureVisible(tile);
    await tester.pump();
    await tester.tap(tile);
    await _pump(tester);
    expect(facade.savedSettings, <Map<String, Object?>>[
      <String, Object?>{'key': 'view_mode', 'value': 'grid'},
    ]);
    await tester.tap(tile);
    await _pump(tester);
    expect(facade.savedSettings.length, 1,
        reason: 'повторный выбор того же значения пишет настройку молча');
  });

  testWidgets('битое значение choice возвращается дефолтом (не серый экран)',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
          body: SettingsHome(facade: facade, settings: snapshot(theme: 'klingon'))),
    ));
    await _pump(tester);
    await openSection(tester, 'Внешний вид');
    final DropdownButton<String> theme =
        tester.widget<DropdownButton<String>>(
            find.byKey(const ValueKey<String>('choice-theme')));
    expect(theme.value, 'dark',
        reason: 'битая тема не нормализована дефолтом схемы');
  });

  testWidgets('int: Enter пишет значение, пустое поле названо причиной',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>[
      'read', 'watch', 'queue', 'server_config',
    ]);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);
    await openSection(tester, 'Загрузка');

    final Finder delayField = field('delay_ms');
    await submit(tester, delayField, '1000');
    expect(facade.savedSettings, <Map<String, Object?>>[
      <String, Object?>{'key': 'delay_ms', 'value': 1000},
    ], reason: 'int-проводка не та, что канон {key, value}');

    // Enter снимает фокус с поля (канон TextField): submit снова фокусирует
    // узел до ввода, иначе тестовый ввод не переподключается.
    await submit(tester, delayField, 'не число');
    expect(find.textContaining('запись не отправляется'), findsOneWidget,
        reason: 'битый int показан молча: запись ушла бы выдуманным значением');
    expect(facade.savedSettings.length, 1,
        reason: 'битый текст записался сверх честной причины отказа');
  });

  testWidgets('str: одинаковое значение не пишется, изменённое - да',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>[
      'read', 'watch', 'queue', 'server_config',
    ]);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);
    await openSection(tester, 'Загрузка');

    final Finder template = field('output_template');
    await submit(tester, template, 'новый шаблон [%(id)s]');
    expect(facade.savedSettings, <Map<String, Object?>>[
      <String, Object?>{'key': 'output_template', 'value': 'новый шаблон [%(id)s]'},
    ]);
    await submit(tester, template, 'новый шаблон [%(id)s]');
    expect(facade.savedSettings.length, 1,
        reason: 'повтор того же текста пишет настройку молча');
  });

  testWidgets('секретный ключ: признак «установлен» вместо значения',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>[
      'read', 'watch', 'queue', 'server_config',
    ]);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(
        facade: facade,
        settings: snapshot(extra: <String, Object?>{'bot_token_set': true}),
      )),
    ));
    await _pump(tester);
    await openSection(tester, 'Загрузка');

    expect(find.textContaining('значение сейчас установлен'), findsOneWidget,
        reason: 'признак bot_token_set не прочитан вместо значения');
    final Finder secretField = field('bot_token');
    await tester.ensureVisible(secretField);
    final TextField widget = tester.widget<TextField>(
        find.descendant(of: secretField, matching: find.byType(TextField)));
    expect(widget.obscureText, true,
        reason: 'вписанный секрет виден текстом - его не надо светить');
    await submit(tester, secretField, 'web.gvs+token');
    expect(facade.savedSettings, <Map<String, Object?>>[
      <String, Object?>{'key': 'bot_token', 'value': 'web.gvs+token'},
    ], reason: 'вписанный секрет не проведён save_setting');
  });

  testWidgets('хинт: одна строка, полный текст открывает «i»', (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);
    final Map<String, Object?> entry = kSettingsFields.firstWhere(
        (Map<String, Object?> e) => e['key'] == 'sidecar_mode');
    final String hint = entry['hint'] as String;
    final Finder info =
        find.byKey(const ValueKey<String>('hint-info-sidecar_mode'));
    await tester.ensureVisible(info);
    await tester.pump();
    // Строка хинта одна: полный текст не разлит абзацем по секции.
    final Text line = tester.widget<Text>(find.text(hint));
    expect(line.maxLines, 1, reason: 'хинт занимает больше одной строки');
    expect(line.overflow, TextOverflow.ellipsis);
    await tester.tap(info);
    await tester.pumpAndSettle();
    expect(
        find.descendant(of: find.byType(Dialog), matching: find.text(hint)),
        findsOneWidget,
        reason: '«i» не открыл полный текст подсказки');
    await tester.tap(find.byIcon(Icons.close));
    await tester.pumpAndSettle();
  });

  testWidgets('семантика: флажок назван подписью поля', (tester) async {
    final handle = tester.ensureSemantics();
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
          body: SettingsHome(facade: facade, settings: snapshot(colViews: false))),
    ));
    await _pump(tester);
    final Finder colSwitch =
        find.byKey(const ValueKey<String>('switch-col_views'));
    await tester.ensureVisible(colSwitch);
    final flags =
        tester.getSemantics(colSwitch).flagsCollection;
    expect(flags.isToggled.toBoolOrNull(), false,
        reason: 'флажок col_views=false не назван toggled=false - Narrator '
            'прочитал бы галку включённой');
    handle.dispose();
  });

  testWidgets('лица и о программе - пункты навигации, не хвост секции',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(
          facade: facade, settings: snapshot(), version: '1.2.3')),
    ));
    await _pump(tester);
    await openSection(tester, kSettingsFacesSection);
    expect(find.byType(FacesCard), findsOneWidget,
        reason: '«Лица» не открыли карточку лиц');
    await openSection(tester, kSettingsAboutSection);
    final Finder about = find.byKey(const ValueKey<String>('open-about'));
    expect(about, findsOneWidget);
    await tester.tap(about);
    await tester.pumpAndSettle();
    expect(find.byType(AboutScreen), findsOneWidget,
        reason: '«О программе» не открыло экран о программе');
    expect(find.textContaining('1.2.3'), findsOneWidget,
        reason: 'версия из get_initial не доехала до экрана');
  });

  testWidgets('включение mesh без AUP: диалог правил, отказ не включает',
      (tester) async {
    final facade = FakeFacade(
        scopes: const <String>['read', 'server_config'], aupAcceptedAt: '');
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot()))));
    await _pump(tester);
    await openAdvanced(tester);
    await openSection(tester, 'Mesh');
    final Finder mesh = find.byKey(const ValueKey<String>('switch-mesh_enabled'));
    await tester.ensureVisible(mesh);
    await tester.tap(mesh);
    await tester.pumpAndSettle();
    expect(find.text(kLegalAupTitle), findsOneWidget,
        reason: 'включение mesh без принятых правил не спрашивает AUP');
    expect(facade.legalRequests, isEmpty,
        reason: 'согласие записано до решения человека');
    await tester.tap(find.text(kLegalDecline));
    await tester.pumpAndSettle();
    expect(tester.widget<NeumorphicSwitch>(mesh).value, false,
        reason: 'отказ правил должен оставить переключатель выключенным');
    expect(
        facade.savedSettings.any(
            (Map<String, Object?> row) => row['key'] == 'mesh_enabled'),
        false,
        reason: 'mesh_enabled записан, хотя человек отказался от правил');
  });

  testWidgets('включение mesh: AUP, подтверждение и запись true',
      (tester) async {
    final facade = FakeFacade(
        scopes: const <String>['read', 'server_config'], aupAcceptedAt: '');
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot()))));
    await _pump(tester);
    await openAdvanced(tester);
    await openSection(tester, 'Mesh');
    final Finder mesh = find.byKey(const ValueKey<String>('switch-mesh_enabled'));
    await tester.ensureVisible(mesh);
    await tester.tap(mesh);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey<String>('legal-aup-check')));
    await tester.pumpAndSettle();
    await tester.tap(find.text(kLegalAccept));
    await tester.pumpAndSettle();
    expect(facade.legalRequests.single['request'],
        <String, Object?>{'aup': true, 'first_send': true},
        reason: 'согласие ушло не канонной формой legal_accept');
    expect(find.text(kMeshConfirmTitle), findsOneWidget,
        reason: 'после принятия правил канон показывает, что уходит наружу');
    await tester.tap(find.text('Продолжить'));
    await tester.pumpAndSettle();
    expect(facade.savedSettings.last,
        <String, Object?>{'key': 'mesh_enabled', 'value': true});
  });

  testWidgets('AUP уже принят: только подтверждение, отказ не пишет',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>['read', 'server_config'],
        aupAcceptedAt: '2026-12-01T10:00:00');
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot()))));
    await _pump(tester);
    await openAdvanced(tester);
    await openSection(tester, 'Mesh');
    final Finder mesh = find.byKey(const ValueKey<String>('switch-mesh_enabled'));
    await tester.ensureVisible(mesh);
    await tester.tap(mesh);
    await tester.pumpAndSettle();
    expect(find.text(kLegalAupTitle), findsNothing,
        reason: 'принятые правила не спрашивают повторно');
    expect(find.text(kMeshConfirmTitle), findsOneWidget);
    await tester.tap(find.text(kLegalDecline));
    await tester.pumpAndSettle();
    expect(
        facade.savedSettings.any(
            (Map<String, Object?> row) => row['key'] == 'mesh_enabled'),
        false);
    expect(facade.legalRequests, isEmpty,
        reason: 'уже принятый AUP не переписывается');
  });
}
