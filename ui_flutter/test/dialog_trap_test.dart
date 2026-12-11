/// Виджет-тесты механизма диалога §3.8: неоморфный материал §4.9,
/// хореография §3.3, ловушка фокуса и жёсткие legal/разрушительные диалоги.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/dialog_trap.dart';
import 'package:omnistash_ui/first_run.dart';
import 'package:omnistash_ui/motion.dart';
import 'package:omnistash_ui/neumorphism.dart';
import 'package:omnistash_ui/theme.dart';

/// Оболочка окна: кнопка открывает диалог маршрутом - тот же путь, что у
/// caller'ов (showDialog), поэтому вход/уход и фокус проверяются на маршруте.
Widget host(Widget dialog) => MaterialApp(
      theme: buildTheme(kDefaultThemeId),
      home: Scaffold(
        body: Builder(
          builder: (BuildContext context) => Center(
            child: TextButton(
              onPressed: () => showDialog<void>(
                context: context,
                builder: (BuildContext dialogContext) => dialog,
              ),
              child: const Text('открыть'),
            ),
          ),
        ),
      ),
    );

Future<void> open(WidgetTester tester, Widget dialog) async {
  await tester.pumpWidget(host(dialog));
  await tester.tap(find.text('открыть'));
  await tester.pumpAndSettle();
}

/// Обычный (не жёсткий) диалог с телом и рядом целей.
DialogScaffold softDialog() => DialogScaffold(
      title: 'Заголовок',
      exitName: 'close',
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        const Text('Тело'),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        TextButton(
          focusNode: trap.node('apply'),
          onPressed: () {},
          child: const Text('Применить'),
        ),
      ],
    );

void main() {
  testWidgets('неоморфная карточка: вдавленная плоскость внутри обычной тени',
      (WidgetTester tester) async {
    await open(tester, softDialog());

    expect(find.byType(Dialog), findsOneWidget,
        reason: 'внешняя карточка маршрута должна остаться обычной');
    final NeumorphicSurface surface =
        tester.widget<NeumorphicSurface>(find.byType(NeumorphicSurface));
    expect(surface.depth, NeumorphicDepth.inset,
        reason: 'неоморфизм должен жить внутри плоскости диалога (§4.9)');
    expect(find.text('Заголовок'), findsOneWidget);
    expect(find.text('Тело'), findsOneWidget);
  });

  testWidgets('вход - fade + slide длинными шагами motion.dart',
      (WidgetTester tester) async {
    await open(tester, softDialog());

    final MotionFade fade = tester.widget<MotionFade>(find.byType(MotionFade));
    final MotionSlide slide =
        tester.widget<MotionSlide>(find.byType(MotionSlide));
    expect(fade.visible, isTrue);
    expect(fade.duration, MotionName.long,
        reason: 'вход панели должен идти длинным шагом');
    expect(fade.curve, MotionCurve.emphasized);
    expect(slide.duration, MotionName.long);
    expect(slide.curve, MotionCurve.emphasized);
  });

  testWidgets('уход начинается с pop маршрута и ведёт короткий fade',
      (WidgetTester tester) async {
    await open(tester, softDialog());

    await tester.tap(find.byTooltip('Закрыть'));
    await tester.pump();
    await tester.pump();
    final MotionFade fade = tester.widget<MotionFade>(find.byType(MotionFade));
    expect(fade.visible, isFalse, reason: 'pop не начал уход панели');
    expect(fade.duration, MotionName.exit,
        reason: 'уход должен быть короче входа');
    expect(fade.curve, MotionCurve.standard);

    await tester.pumpAndSettle();
    expect(find.byType(DialogScaffold), findsNothing);
  });

  testWidgets('жёсткий диалог §3.8: ни неоморфных теней, ни хореографии',
      (WidgetTester tester) async {
    await open(
        tester,
        DialogScaffold(
          title: 'Подтверждение возраста',
          exitName: 'decline',
          showExitIcon: false,
          body: (BuildContext context, DialogTrap trap) => <Widget>[
            const Text('Текст правил'),
          ],
          actions: (BuildContext context, DialogTrap trap) => <Widget>[
            FilledButton(
              focusNode: trap.node('accept'),
              onPressed: null,
              child: const Text('Принять'),
            ),
            OutlinedButton(
              focusNode: trap.node('decline'),
              onPressed: () {},
              child: const Text('Отклонить'),
            ),
          ],
        ));

    expect(find.byType(NeumorphicSurface), findsNothing,
        reason: 'legal/18+ не получает неоморфных теней (§4.9)');
    expect(find.byType(MotionFade), findsNothing,
        reason: 'legal/18+ не «въезжает» (DESIGN-MOTION §6)');
    expect(find.byType(MotionSlide), findsNothing);
    expect(find.text('Текст правил'), findsOneWidget);
  });

  testWidgets('реальный AUP-диалог остаётся жёстким §3.8',
      (WidgetTester tester) async {
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(kDefaultThemeId),
      home: Scaffold(
        body: Builder(
          builder: (BuildContext context) => TextButton(
            onPressed: () => showAupDialog(context),
            child: const Text('правила'),
          ),
        ),
      ),
    ));
    await tester.tap(find.text('правила'));
    await tester.pumpAndSettle();

    expect(find.text(kAupTitle), findsOneWidget);
    expect(find.byType(NeumorphicSurface), findsNothing,
        reason: 'legal-диалог получил неоморфные тени');
    expect(find.byType(MotionFade), findsNothing,
        reason: 'legal-диалог получил входную хореографию');
  });

  testWidgets('явный материал перекрывает вывод из выхода',
      (WidgetTester tester) async {
    await open(
        tester,
        DialogScaffold(
          title: 'Форма',
          exitName: 'decline',
          showExitIcon: false,
          material: DialogMaterial.neumorphic,
          body: (BuildContext context, DialogTrap trap) => <Widget>[
            const Text('Тело'),
          ],
        ));
    expect(find.byType(NeumorphicSurface), findsOneWidget);
    expect(find.byType(MotionFade), findsOneWidget);
  });

  testWidgets('высокий контраст выключает тени, но не хореографию',
      (WidgetTester tester) async {
    tester.platformDispatcher.accessibilityFeaturesTestValue =
        const FakeAccessibilityFeatures(highContrast: true);
    addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);

    await open(tester, softDialog());
    expect(find.byType(NeumorphicSurface), findsNothing,
        reason: 'forced colors/высокий контраст оставляет границы, а не тени');
    expect(find.byType(MotionFade), findsOneWidget,
        reason: 'контраст не выключает движение - его снимает reduced motion');
  });

  testWidgets('reduced motion: вход мгновенный, конечное состояние сразу',
      (WidgetTester tester) async {
    tester.platformDispatcher.accessibilityFeaturesTestValue =
        const FakeAccessibilityFeatures(disableAnimations: true);
    addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);

    await tester.pumpWidget(host(softDialog()));
    await tester.tap(find.text('открыть'));
    await tester.pump();
    await tester.pump();

    final TweenAnimationBuilder<double> fade = tester.widget<
            TweenAnimationBuilder<double>>(
        find.descendant(
            of: find.byType(MotionFade),
            matching: find.byType(TweenAnimationBuilder<double>)));
    expect(fade.duration, Duration.zero,
        reason: 'reduced motion не снял длительность входа');
    final Opacity opacity = tester.widget<Opacity>(find
        .descendant(of: find.byType(MotionFade), matching: find.byType(Opacity))
        .first);
    expect(opacity.opacity, 1.0,
        reason: 'без анимации панель не показана сразу');
    await tester.pumpAndSettle();
  });

  testWidgets('Tab замыкает круг по контролам, Shift+Tab - назад, Escape закрывает',
      (WidgetTester tester) async {
    late FocusNode bodyNode;
    late FocusNode applyNode;
    await open(
        tester,
        DialogScaffold(
          title: 'Круг',
          exitName: 'close',
          body: (BuildContext context, DialogTrap trap) {
            bodyNode = trap.node('body');
            return <Widget>[
              TextButton(
                focusNode: bodyNode,
                onPressed: () {},
                child: const Text('Тело'),
              ),
            ];
          },
          actions: (BuildContext context, DialogTrap trap) {
            applyNode = trap.node('apply');
            return <Widget>[
              TextButton(
                focusNode: applyNode,
                onPressed: () {},
                child: const Text('Применить'),
              ),
            ];
          },
        ));

    final FocusNode exit =
        tester.widget<IconButton>(find.byType(IconButton)).focusNode!;
    expect(FocusManager.instance.primaryFocus, exit,
        reason: 'вход должен вести на выход (§3.8)');

    Future<void> tab() async {
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pump();
    }

    await tab();
    expect(FocusManager.instance.primaryFocus, bodyNode);
    await tab();
    expect(FocusManager.instance.primaryFocus, applyNode);
    await tab();
    expect(FocusManager.instance.primaryFocus, exit,
        reason: 'Tab не замкнулся внутри диалога');

    await tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
    await tab();
    await tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
    expect(FocusManager.instance.primaryFocus, applyNode,
        reason: 'Shift+Tab не пошёл назад по кругу');

    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(find.byType(DialogScaffold), findsNothing,
        reason: 'Escape не закрыл диалог');
  });

  testWidgets('имя диалога в семантике - заголовок (aria-labelledby)',
      (WidgetTester tester) async {
    final SemanticsHandle semantics = tester.ensureSemantics();

    await open(tester, softDialog());
    expect(find.bySemanticsLabel('Заголовок'), findsWidgets,
        reason: 'AT не получает имя диалога');
    semantics.dispose();
  });
}
