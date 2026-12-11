/// Экран «О программе»: версия, копирайт, лицензия, исходник и тексты.
///
/// Виджет-тест держит то, что видит человек: номер версии из окна (или
/// честное «не прочитана»), копирайт, SPDX-id, ссылку на исходник (её
/// открывает тот же UrlOpener, что адреса карточек), названные Choreia/MIT и
/// LGPL-2.1, тексты лицензий целиком и штатную страницу лицензий Flutter.
/// Байты копий сверяет tests/test_flutter_licenses.py - здесь подмена
/// загрузчика, чтобы тест не зависел от файловой системы.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show LogicalKeyboardKey;
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/about_screen.dart';
import 'package:omnistash_ui/neumorphism.dart';
import 'package:omnistash_ui/theme.dart';

import 'fake_facade.dart' show FakeOpener;

Widget _app(Widget home) =>
    MaterialApp(theme: buildTheme(kDefaultThemeId), home: home);

Finder _tile(String asset) =>
    find.byKey(ValueKey<String>('about-license-$asset'));

Finder _ring() => find.byKey(const ValueKey<String>(kNeumorphicFocusRingKey));

/// Проводит фокус Tab'ом до цели: порядок обхода - свойство дерева, а не
/// список, который тест держал бы вторым источником.
Future<void> _tabTo(WidgetTester tester, Finder target) async {
  for (int step = 0; step < 16; step++) {
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pump();
    if (find.descendant(of: target, matching: _ring()).evaluate().isNotEmpty) {
      return;
    }
  }
  fail('фокус не дошёл до $target за 16 шагов Tab');
}

void main() {
  testWidgets('версия, копирайт, лицензия и исходник видны',
      (WidgetTester tester) async {
    final FakeOpener opener = FakeOpener();
    await tester.pumpWidget(
        _app(AboutScreen(version: '0.1.11', opener: opener)));

    expect(find.textContaining('0.1.11'), findsOneWidget);
    expect(find.text('© 2026 vilminessa'), findsOneWidget);
    expect(find.text('GPL-3.0-or-later'), findsOneWidget);
    expect(find.textContaining(kAboutSourceUrl), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey<String>('about-source')));
    await tester.pump();
    expect(opener.opened, <String>[kAboutSourceUrl]);
  });

  testWidgets('версия не прочитана - честная подпись, а не пустота',
      (WidgetTester tester) async {
    await tester.pumpWidget(_app(const AboutScreen()));
    expect(find.textContaining('не прочитана'), findsOneWidget);
  });

  testWidgets('Choreia, MIT и LGPL-2.1 названы', (WidgetTester tester) async {
    await tester.pumpWidget(_app(const AboutScreen(version: '0.1.11')));
    expect(find.textContaining('Choreia'), findsWidgets);
    expect(find.textContaining('MIT'), findsWidgets);
    // libmpv-строка ниже видимой области - список ленивый, её надо догрузить.
    // Цель прокрутки - плитка по ключу: текст LGPL есть у трёх документов, и
    // scrollUntilVisible требует единственного совпадения.
    await tester.scrollUntilVisible(
        _tile('assets/licenses/libmpv/LICENSE.LGPL'), 200);
    expect(find.textContaining('LGPL-2.1-or-later'), findsWidgets);
  });

  testWidgets('текст лицензии открывается целиком из ассета',
      (WidgetTester tester) async {
    final List<String> loaded = <String>[];
    await tester.pumpWidget(_app(AboutScreen(
      version: '0.1.11',
      licenseLoader: (String asset) async {
        loaded.add(asset);
        return 'полный текст лицензии Choreia';
      },
    )));

    final Finder tile = _tile('assets/licenses/choreia/LICENSE');
    await tester.ensureVisible(tile);
    await tester.tap(tile);
    await tester.pumpAndSettle();

    expect(loaded, <String>['assets/licenses/choreia/LICENSE']);
    expect(find.byType(SelectableText), findsOneWidget);
    expect(find.textContaining('полный текст лицензии Choreia'),
        findsOneWidget);
  });

  testWidgets('непрочитанный ассет назван, а не проглочен',
      (WidgetTester tester) async {
    await tester.pumpWidget(_app(AboutScreen(
      version: '0.1.11',
      licenseLoader: (String asset) async =>
          throw StateError('ассет отсутствует'),
    )));

    final Finder tile = _tile('assets/licenses/NOTICE');
    await tester.ensureVisible(tile);
    await tester.tap(tile);
    await tester.pumpAndSettle();

    expect(find.textContaining('текст лицензии не прочитан'),
        findsOneWidget);
  });

  testWidgets('«Все лицензии» открывает страницу лицензий Flutter',
      (WidgetTester tester) async {
    await tester.pumpWidget(_app(const AboutScreen(version: '0.1.11')));
    final Finder all = find.byKey(const ValueKey<String>('about-all-licenses'));
    await tester.scrollUntilVisible(all, 200);
    // Строки карточки построены целиком, поэтому scrollUntilVisible сразу
    // зовёт ensureVisible - прыжок прокрутки надо применить кадром.
    await tester.pumpAndSettle();
    await tester.tap(all);
    await tester.pumpAndSettle();
    expect(find.byType(LicensePage), findsOneWidget);
  });

  testWidgets('неоморфная карточка рисует пару теней',
      (WidgetTester tester) async {
    await tester.pumpWidget(_app(const AboutScreen(version: '0.1.11')));
    expect(find.byType(NeumorphicCard), findsOneWidget);
    final Container surface = tester.widget<Container>(find
        .descendant(
            of: find.byType(NeumorphicCard), matching: find.byType(Container))
        .first);
    final BoxDecoration decoration = surface.decoration! as BoxDecoration;
    expect(decoration.boxShadow, hasLength(2),
        reason: 'выпуклая карточка не рисует пару светлая/тёмная');
    expect(decoration.boxShadow!.first.color,
        isNot(decoration.boxShadow!.last.color),
        reason: 'обе половины пары одного цвета - глубина не читается');
  });

  testWidgets('фокус-кольцо видно, и Enter открывает исходник',
      (WidgetTester tester) async {
    final FakeOpener opener = FakeOpener();
    await tester
        .pumpWidget(_app(AboutScreen(version: '0.1.11', opener: opener)));
    expect(_ring(), findsNothing);
    final Finder source = find.byKey(const ValueKey<String>('about-source'));
    await _tabTo(tester, source);
    expect(_ring(), findsOneWidget, reason: 'фокус не нарисовал кольцо');
    final BoxDecoration decoration =
        tester.widget<Container>(_ring()).decoration! as BoxDecoration;
    expect(decoration.border, isNotNull,
        reason: 'кольцо фокуса - только тень, границы нет');
    expect((decoration.border! as Border).top.color,
        focusRing(kDefaultThemeId).ring,
        reason: 'кольцо фокуса не из роли focus');
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(opener.opened, <String>[kAboutSourceUrl]);
  });

  testWidgets('плитка лицензии открывается с клавиатуры по Space',
      (WidgetTester tester) async {
    final List<String> loaded = <String>[];
    await tester.pumpWidget(_app(AboutScreen(
      version: '0.1.11',
      licenseLoader: (String asset) async {
        loaded.add(asset);
        return 'текст по клавиатуре';
      },
    )));
    final Finder tile = _tile('assets/licenses/LICENSE');
    await _tabTo(tester, tile);
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await tester.pumpAndSettle();
    expect(loaded, <String>['assets/licenses/LICENSE']);
    expect(find.textContaining('текст по клавиатуре'), findsOneWidget);
  });

  testWidgets('без opener ссылка не фокусируется', (WidgetTester tester) async {
    await tester.pumpWidget(_app(const AboutScreen(version: '0.1.11')));
    final Finder source = find.byKey(const ValueKey<String>('about-source'));
    final Focus focus = tester.widget<Focus>(
        find.descendant(of: source, matching: find.byType(Focus)).first);
    expect(focus.canRequestFocus, isFalse,
        reason: 'disabled-ссылка осталась в обходе Tab');
  });
}
