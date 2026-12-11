import 'dart:ui' show Tristate;

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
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

Finder focusRing() =>
    find.byKey(const ValueKey<String>(kNeumorphicFocusRingKey));

/// Оболочка диалога: кнопка открывает переданный диалог в маршруте.
Widget dialogHost(Widget dialog, {GlobalKey<NavigatorState>? navigator}) =>
    MaterialApp(
      navigatorKey: navigator,
      theme: buildTheme(kDefaultThemeId),
      home: Scaffold(
        body: Builder(
          builder: (BuildContext context) => Center(
            child: NeumorphicButton(
              label: 'Открыть',
              onPressed: () => showDialog<void>(
                context: context,
                builder: (BuildContext dialogContext) => dialog,
              ),
            ),
          ),
        ),
      ),
    );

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
        roleColor(kDefaultThemeId, 'focus'),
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

  testWidgets('иконка-кнопка: клик, Space и disabled',
      (WidgetTester tester) async {
    int taps = 0;
    final FocusNode node = FocusNode();
    addTearDown(node.dispose);
    await tester.pumpWidget(host(NeumorphicIconButton(
        icon: Icons.add,
        label: 'Добавить',
        onTap: () => taps++,
        focusNode: node)));
    await tester.tap(find.byType(NeumorphicIconButton));
    await tester.pump();
    expect(taps, 1);
    node.requestFocus();
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await tester.pump();
    expect(taps, 2, reason: 'Space не нажал иконку-кнопку');

    final FocusNode disabledNode = FocusNode();
    addTearDown(disabledNode.dispose);
    await tester.pumpWidget(host(NeumorphicIconButton(
        icon: Icons.add,
        label: 'Добавить',
        onTap: () => taps++,
        enabled: false,
        focusNode: disabledNode)));
    await tester.tap(find.byType(NeumorphicIconButton));
    await tester.pump();
    expect(taps, 2, reason: 'disabled-иконка вызвала обработчик');
    disabledNode.requestFocus();
    await tester.pump();
    expect(disabledNode.hasFocus, isFalse,
        reason: 'disabled-иконка получила фокус');
    expect(focusRing(), findsNothing);
  });

  testWidgets('чипс: выбор меняет глубину и семантику',
      (WidgetTester tester) async {
    final SemanticsHandle semantics = tester.ensureSemantics();
    bool selected = false;
    await tester.pumpWidget(host(StatefulBuilder(
      builder: (BuildContext context, StateSetter setState) => NeumorphicChip(
        label: 'Фильтр',
        selected: selected,
        onTap: () => setState(() => selected = !selected),
      ),
    )));
    NeumorphicDepth depth() => tester
        .widget<NeumorphicSurface>(find
            .descendant(
                of: find.byType(NeumorphicChip),
                matching: find.byType(NeumorphicSurface))
            .first)
        .depth;
    expect(depth(), NeumorphicDepth.raised);
    expect(
        tester
            .getSemantics(find.byType(NeumorphicChip))
            .flagsCollection.isSelected,
        Tristate.isFalse);
    await tester.tap(find.byType(NeumorphicChip));
    await tester.pump();
    expect(selected, isTrue);
    expect(depth(), NeumorphicDepth.pressed);
    expect(
        tester
            .getSemantics(find.byType(NeumorphicChip))
            .flagsCollection.isSelected,
        Tristate.isTrue,
        reason: 'выбранный чипс не сказал об этом AT');
    semantics.dispose();
  });

  testWidgets('чипс disabled не кликается и не фокусируется',
      (WidgetTester tester) async {
    int taps = 0;
    final FocusNode node = FocusNode();
    addTearDown(node.dispose);
    await tester.pumpWidget(host(NeumorphicChip(
        label: 'Фильтр',
        enabled: false,
        onTap: () => taps++,
        focusNode: node)));
    await tester.tap(find.byType(NeumorphicChip));
    await tester.pump();
    expect(taps, 0, reason: 'disabled-чипс вызвал обработчик');
    node.requestFocus();
    await tester.pump();
    expect(node.hasFocus, isFalse);
  });

  testWidgets('поле ввода: вводит текст, Enter отправляет',
      (WidgetTester tester) async {
    final TextEditingController controller = TextEditingController();
    addTearDown(controller.dispose);
    String? submitted;
    await tester.pumpWidget(host(NeumorphicTextField(
      controller: controller,
      label: 'Поиск',
      onSubmitted: (String value) => submitted = value,
    )));
    await tester.showKeyboard(find.byType(TextField));
    await tester.pump();
    await tester.enterText(find.byType(TextField), 'привет');
    await tester.pump();
    expect(controller.text, 'привет');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pump();
    expect(submitted, 'привет');
  });

  testWidgets('поле ввода: disabled не фокусируется',
      (WidgetTester tester) async {
    final FocusNode node = FocusNode();
    addTearDown(node.dispose);
    await tester.pumpWidget(host(NeumorphicTextField(
        label: 'Поиск', enabled: false, focusNode: node)));
    expect(tester.widget<TextField>(find.byType(TextField)).enabled, isFalse);
    node.requestFocus();
    await tester.pump();
    expect(node.hasFocus, isFalse);
    expect(focusRing(), findsNothing);
  });

  testWidgets('таб: клик и Enter выбирают', (WidgetTester tester) async {
    bool selected = false;
    final FocusNode node = FocusNode();
    addTearDown(node.dispose);
    await tester.pumpWidget(host(StatefulBuilder(
      builder: (BuildContext context, StateSetter setState) => NeumorphicTab(
        label: 'Таб',
        selected: selected,
        focusNode: node,
        onTap: () => setState(() => selected = !selected),
      ),
    )));
    await tester.tap(find.byType(NeumorphicTab));
    await tester.pump();
    expect(selected, isTrue);
    node.requestFocus();
    // Фокус применяется между кадрами: первый pump фиксирует hasFocus,
    // второй - перестраивает контрол с кольцом.
    await tester.pump();
    await tester.pump();
    expect(node.hasFocus, isTrue, reason: 'фокус не встал на таб');
    expect(focusRing(), findsOneWidget, reason: 'фокус таба не виден');
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pump();
    expect(selected, isFalse, reason: 'Enter не выбрал таб');
  });

  testWidgets('группа табов: клик, стрелки и Home выбирают',
      (WidgetTester tester) async {
    int index = 0;
    await tester.pumpWidget(host(StatefulBuilder(
      builder: (BuildContext context, StateSetter setState) =>
          NeumorphicSegmented(
        labels: const <String>['Один', 'Два', 'Три'],
        selectedIndex: index,
        onChanged: (int next) => setState(() => index = next),
        semanticLabel: 'Разделы',
      ),
    )));
    await tester.tap(find.text('Два'));
    await tester.pump();
    expect(index, 1);
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.arrowRight);
    await tester.pump();
    expect(index, 2, reason: 'стрелка не выбрала следующий таб');
    await tester.sendKeyEvent(LogicalKeyboardKey.home);
    await tester.pump();
    expect(index, 0, reason: 'Home не вернул первый таб');
  });

  testWidgets('диалог: открывается и закрывается крестиком',
      (WidgetTester tester) async {
    final GlobalKey<NavigatorState> navigator = GlobalKey<NavigatorState>();
    await tester.pumpWidget(dialogHost(
      NeumorphicDialog(
        title: 'Демо',
        onClose: () => navigator.currentState!.pop(),
        child: const Text('Тело'),
      ),
      navigator: navigator,
    ));
    await tester.tap(find.text('Открыть'));
    await tester.pumpAndSettle();
    expect(find.text('Демо'), findsOneWidget);
    expect(find.text('Тело'), findsOneWidget);
    await tester.tap(find.byTooltip('Закрыть'));
    await tester.pumpAndSettle();
    expect(find.text('Демо'), findsNothing);
  });

  testWidgets('диалог: Escape закрывает', (WidgetTester tester) async {
    await tester.pumpWidget(
        dialogHost(const NeumorphicDialog(title: 'Демо', child: Text('Тело'))));
    await tester.tap(find.text('Открыть'));
    await tester.pumpAndSettle();
    expect(find.text('Демо'), findsOneWidget);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(find.text('Демо'), findsNothing);
  });

  testWidgets('progress: неопределённый ход без процента',
      (WidgetTester tester) async {
    await tester.pumpWidget(host(
        const NeumorphicProgress.indeterminate(semanticLabel: 'Идёт скан')));
    await tester.pump(const Duration(milliseconds: 70));
    expect(tester.takeException(), isNull);
    final Semantics semantics = tester.widget<Semantics>(find
        .descendant(
            of: find.byType(NeumorphicProgress),
            matching: find.byType(Semantics))
        .first);
    expect(semantics.properties.value, isNull,
        reason: 'неопределённый ход называет процент');
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('progress: ошибка подписана текстом и цветом err',
      (WidgetTester tester) async {
    await tester.pumpWidget(host(const NeumorphicProgress(
        value: 0.3, errorText: 'Не прочитано')));
    expect(find.text('Не прочитано'), findsOneWidget);
    final Iterable<DecoratedBox> fills = tester.widgetList<DecoratedBox>(
        find.descendant(
            of: find.byType(NeumorphicProgress),
            matching: find.byType(DecoratedBox)));
    expect(
        fills.any((DecoratedBox box) =>
            (box.decoration as BoxDecoration).color ==
            buildTheme(kDefaultThemeId).colorScheme.error),
        isTrue,
        reason: 'заполнение ошибки не покрашено цветом err');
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
      expect(find.byType(NeumorphicIconButton), findsWidgets);
      expect(find.byType(NeumorphicChip), findsWidgets);
      expect(find.byType(NeumorphicTextField), findsWidgets);
      expect(find.byType(NeumorphicTab), findsWidgets);
      expect(find.byType(NeumorphicSegmented), findsOneWidget);
      expect(find.byType(NeumorphicProgress), findsNWidgets(2));
    });
  }
}
