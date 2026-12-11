import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/neumorphism.dart';
import 'package:omnistash_ui/neumorphism_preview.dart';
import 'package:omnistash_ui/theme.dart';

Widget host(Widget child, {String themeId = kDefaultThemeId}) => MaterialApp(
      theme: buildTheme(themeId),
      home: Scaffold(body: Center(child: child)),
    );

/// Внешняя оболочка поверхности: Container с BoxDecoration, который она рисует.
BoxDecoration surfaceDecoration(WidgetTester tester) {
  final Container container = tester.widget<Container>(find
      .descendant(
          of: find.byType(NeumorphicSurface),
          matching: find.byType(Container))
      .first);
  return container.decoration! as BoxDecoration;
}

Finder insetPainter() => find.byWidgetPredicate((Widget widget) =>
    widget is CustomPaint && widget.painter is NeumorphicInsetPainter);

void main() {
  testWidgets('raised рисует внешнюю пару теней', (WidgetTester tester) async {
    await tester
        .pumpWidget(host(const NeumorphicSurface(child: Text('raised'))));
    final BoxDecoration decoration = surfaceDecoration(tester);
    expect(decoration.boxShadow, hasLength(2),
        reason: 'выпуклая поверхность не рисует пару светлая/тёмная');
    expect(decoration.boxShadow!.every((BoxShadow s) => s.blurRadius > 0),
        isTrue,
        reason: 'тень выпуклой поверхности без размытия');
    expect(insetPainter(), findsNothing,
        reason: 'выпуклая поверхность рисует внутренние тени');
  });

  testWidgets('inset рисует внутреннюю пару, а не внешнюю',
      (WidgetTester tester) async {
    await tester.pumpWidget(host(const NeumorphicSurface(
        depth: NeumorphicDepth.inset, child: Text('inset'))));
    expect(surfaceDecoration(tester).boxShadow, isEmpty,
        reason: 'вдавленная поверхность держит внешнюю тень');
    expect(insetPainter(), findsOneWidget,
        reason: 'вдавленная поверхность не рисует внутренние тени');
    final NeumorphicInsetPainter painter =
        tester.widget<CustomPaint>(insetPainter()).painter!
            as NeumorphicInsetPainter;
    expect(painter.pair.inset, isTrue);
    expect(painter.pair.light, isNot(painter.pair.dark),
        reason: 'обе половины пары одного цвета - глубина не читается');
  });

  test('pressed мельче raised: шаг и размытие меньше', () {
    final ColorScheme scheme = buildTheme(kDefaultThemeId).colorScheme;
    final NeumorphicShadowPair raised =
        neumorphicShadowsFor(scheme, depth: NeumorphicDepth.raised);
    final NeumorphicShadowPair pressed =
        neumorphicShadowsFor(scheme, depth: NeumorphicDepth.pressed);
    expect(raised.inset, isFalse);
    expect(pressed.inset, isTrue);
    expect(pressed, isNot(raised), reason: 'нажатая тень не отличается');
    expect(pressed.offset, lessThan(raised.offset));
    expect(pressed.blur, lessThan(raised.blur));
  });

  testWidgets('кнопка: нажатие меняет глубину, отпускание возвращает',
      (WidgetTester tester) async {
    await tester.pumpWidget(
        host(NeumorphicButton(onPressed: () {}, label: 'Нажать')));
    NeumorphicDepth depth() =>
        tester.widget<NeumorphicSurface>(find.byType(NeumorphicSurface)).depth;
    expect(depth(), NeumorphicDepth.raised);
    final TestGesture gesture = await tester.startGesture(
        tester.getCenter(find.byType(NeumorphicButton)));
    await tester.pump(kPressTimeout);
    expect(depth(), NeumorphicDepth.pressed,
        reason: 'нажатая кнопка не сменила глубину');
    await gesture.up();
    await tester.pump();
    expect(depth(), NeumorphicDepth.raised);
  });

  testWidgets('enabled кликается, disabled - нет', (WidgetTester tester) async {
    int taps = 0;
    await tester.pumpWidget(host(NeumorphicButton(
        onPressed: () => taps++, label: 'Можно')));
    await tester.tap(find.byType(NeumorphicButton));
    await tester.pump();
    expect(taps, 1);

    await tester.pumpWidget(host(const NeumorphicButton(
        onPressed: null, label: 'Недоступна')));
    final GestureDetector gesture = tester.widget<GestureDetector>(
        find.descendant(
            of: find.byType(NeumorphicButton),
            matching: find.byType(GestureDetector)));
    expect(gesture.onTap, isNull, reason: 'disabled-кнопка подписана на нажатие');
    await tester.tap(find.byType(NeumorphicButton));
    await tester.pump();
    expect(tester.takeException(), isNull);
    expect(taps, 1, reason: 'disabled-кнопка вызвала обработчик');
  });

  testWidgets('focus-кольцо видно и это граница, а не только тень',
      (WidgetTester tester) async {
    final FocusNode node = FocusNode();
    addTearDown(node.dispose);
    await tester.pumpWidget(host(NeumorphicButton(
        onPressed: () {}, label: 'Фокус', focusNode: node)));
    final Finder ringFinder =
        find.byKey(const ValueKey<String>(kNeumorphicFocusRingKey));
    expect(ringFinder, findsNothing);
    node.requestFocus();
    await tester.pump();
    expect(ringFinder, findsOneWidget, reason: 'фокус не нарисовал кольцо');
    final BoxDecoration decoration =
        tester.widget<Container>(ringFinder).decoration! as BoxDecoration;
    expect(decoration.border, isNotNull,
        reason: 'кольцо фокуса - только тень, границы нет');
    expect((decoration.border! as Border).top.color,
        focusRing(kDefaultThemeId).ring,
        reason: 'кольцо фокуса не из роли focus');
  });

  testWidgets('switch переключается нажатием', (WidgetTester tester) async {
    bool value = false;
    await tester.pumpWidget(host(StatefulBuilder(
      builder: (BuildContext context, StateSetter setState) => NeumorphicSwitch(
        value: value,
        onChanged: (bool next) => setState(() => value = next),
        semanticLabel: 'Демо-переключатель',
      ),
    )));
    expect(value, isFalse);
    await tester.tap(find.byType(NeumorphicSwitch));
    await tester.pumpAndSettle();
    expect(value, isTrue, reason: 'переключатель не сменил значение');
  });

  testWidgets('progress рисует значение', (WidgetTester tester) async {
    await tester.pumpWidget(host(const NeumorphicProgress(value: 0.5)));
    final FractionallySizedBox fill =
        tester.widget<FractionallySizedBox>(find.byType(FractionallySizedBox));
    expect(fill.widthFactor, 0.5);
  });

  testWidgets('progress обрезает значение по границам',
      (WidgetTester tester) async {
    await tester.pumpWidget(host(const NeumorphicProgress(value: 2)));
    final FractionallySizedBox fill =
        tester.widget<FractionallySizedBox>(find.byType(FractionallySizedBox));
    expect(fill.widthFactor, 1.0);
  });

  for (final String themeId in <String>['dark', 'light']) {
    testWidgets('галерея не падает в теме $themeId',
        (WidgetTester tester) async {
      await tester.pumpWidget(MaterialApp(
        theme: buildTheme(themeId),
        home: const NeumorphismPreview(),
      ));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.byType(NeumorphicButton), findsWidgets);
      expect(find.byType(NeumorphicProgress), findsOneWidget);
    });
  }
}
