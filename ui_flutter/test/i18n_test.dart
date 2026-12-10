/// Локализация окна (W3, этап 2): язык настройки сервера (`language`)
/// применяется к подписям окна через AppLocalizations, ru - дефолт.
///
/// Словарь покрывает не всё окно: непереведённая подпись остаётся русской
/// константой (fallback честного промежуточного шага, назван в README).
/// Виджет без локализации MaterialApp (так его собирают многие тесты
/// карточек) читает fallback, а не падает.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/i18n.dart';
import 'package:omnistash_ui/serve_card.dart';

import 'fake_facade.dart';

Future<void> _pump(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 120));
}

/// Подпись внутри панели вкладок: заголовки карточек и секций не путаются с
/// ярлыками табов.
Finder _tab(String text) =>
    find.descendant(of: find.byType(TabBar), matching: find.text(text));

/// MaterialApp с делегатами gen_l10n и привязкой словаря (как окно):
/// язык задаётся локалью, поддерево - тем же L10nBinder, что в app.dart.
Widget _window(Locale locale, Widget home) => MaterialApp(
      locale: locale,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: L10nBinder(child: home),
    );

void main() {
  test('localeOfSettings: language=en - английская локаль, прочее - ru', () {
    expect(localeOfSettings(<String, Object?>{'language': 'en'}).languageCode,
        'en');
    expect(localeOfSettings(<String, Object?>{'language': 'ru'}).languageCode,
        'ru');
    expect(localeOfSettings(const <String, Object?>{}).languageCode, 'ru',
        reason: 'пустой снимок обязан дать дефолт ru, а не пустую локаль');
    expect(localeOfSettings(<String, Object?>{'language': 'fr'}).languageCode,
        'ru',
        reason: 'незнакомый язык не оставляет окно без подписей');
  });

  test('AppI18n без словаря читает русский fallback константы', () {
    AppI18n.current = null;
    expect(AppI18n.text((l10n) => l10n.httpScope, kScopeDeniedText),
        kScopeDeniedText);
  });

  testWidgets('language=en из настроек переводит подписи окна', (tester) async {
    final facade = FakeFacade(
        settingsExtra: <String, Object?>{'language': 'en'});
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(_tab('Library'), findsOneWidget,
        reason: 'язык из снимка настроек не применён к вкладкам окна');
    expect(_tab('Settings'), findsOneWidget);
    expect(_tab('Библиотека'), findsNothing,
        reason: 'русская подпись осталась при language=en');
  });

  testWidgets('ru - дефолт окна: без language подписи русские', (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(_tab('Библиотека'), findsOneWidget);
  });

  testWidgets('карточка serve читает словарь: en-подписи, ru-дефолт',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(_window(
        const Locale('en'), Scaffold(body: ServeAccessCard(facade: facade))));
    await _pump(tester);
    expect(find.text('Read the access state'), findsOneWidget,
        reason: 'кнопка карточки не читает AppLocalizations в en');
    expect(find.text(kServeRefresh), findsNothing,
        reason: 'русская константа показана при en-локали');

    await tester.pumpWidget(_window(
        const Locale('ru'), Scaffold(body: ServeAccessCard(facade: facade))));
    await _pump(tester);
    expect(find.text(kServeRefresh), findsOneWidget,
        reason: 'ru-шаблон не вернул канонную подпись');
  });

  testWidgets('Access.denial в en называет отказ словарём, константа - ru',
      (tester) async {
    late BuildContext captured;
    await tester.pumpWidget(_window(
      const Locale('en'),
      Builder(builder: (BuildContext context) {
        captured = context;
        return const SizedBox();
      }),
    ));
    expect(captured, isNotNull);
    expect(Access().denial('read'), 'the server did not grant this right',
        reason: 'код без BuildContext не читает текущий словарь (AppI18n)');
    expect(kScopeDeniedText, 'право не выдано сервером',
        reason: 'fallback-константа перестала быть русским текстом i18n');
  });
}
