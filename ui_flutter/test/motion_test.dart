import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/motion.dart';
import 'package:omnistash_ui/motion_preview.dart';
import 'package:omnistash_ui/theme.dart';

/// Оболочка с MediaQuery: disableAnimations включается так же, как его
/// выставляет системная настройка «уменьшить движение».
Widget host(Widget child, {bool disableAnimations = false}) => MaterialApp(
      theme: buildTheme(kDefaultThemeId),
      home: Builder(
        builder: (BuildContext context) => MediaQuery(
          data: MediaQuery.of(context)
              .copyWith(disableAnimations: disableAnimations),
          child: Scaffold(body: Center(child: child)),
        ),
      ),
    );

/// Оболочка без MediaQuery-подмены: настройка приходит из
/// platformDispatcher.accessibilityFeatures, как в настоящем окне.
Widget plainHost(Widget child) => MaterialApp(
      theme: buildTheme(kDefaultThemeId),
      home: Scaffold(body: Center(child: child)),
    );

void main() {
  test('длительности названы один раз и укладываются в предел отклика', () {
    expect(motionDuration(MotionName.fast), durationFast());
    expect(motionDuration(MotionName.medium), durationMove());
    expect(motionDuration(MotionName.long), durationToast());
    expect(MotionName.values.map(motionDuration).toSet(),
        hasLength(MotionName.values.length),
        reason: 'два имени делят одну длительность - шкала не различима');
    for (final MotionName name in MotionName.values) {
      expect(motionDuration(name), lessThanOrEqualTo(kMotionFeedbackLimit),
          reason: 'длительность $name длиннее 300 мс - это уже ожидание');
    }
  });

  test('кривые названы и совпадают с токенами темы', () {
    expect(motionCurve(MotionCurve.standard), kMetrics.easeProductive);
    expect(motionCurve(MotionCurve.emphasized), kMetrics.easeExpressive);
    expect(motionCurve(MotionCurve.decelerate), Curves.decelerate);
  });

  testWidgets('reduced motion превращает длительность в ноль',
      (WidgetTester tester) async {
    late BuildContext captured;
    Widget probe() => Builder(builder: (BuildContext context) {
          captured = context;
          return const SizedBox.shrink();
        });

    await tester.pumpWidget(host(probe(), disableAnimations: true));
    expect(reducedMotionOf(captured), isTrue);
    expect(motionOf(captured, MotionName.long), Duration.zero);

    await tester.pumpWidget(host(probe()));
    expect(reducedMotionOf(captured), isFalse);
    expect(motionOf(captured, MotionName.long), motionDuration(MotionName.long));
  });

  testWidgets('accessibilityFeatures.disableAnimations доходит до примитива',
      (WidgetTester tester) async {
    tester.platformDispatcher.accessibilityFeaturesTestValue =
        const FakeAccessibilityFeatures(disableAnimations: true);
    addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);

    await tester.pumpWidget(plainHost(
        const MotionFade(child: SizedBox(width: 40, height: 20))));
    final TweenAnimationBuilder<double> fade = tester.widget<
            TweenAnimationBuilder<double>>(
        find.descendant(
            of: find.byType(MotionFade),
            matching: find.byType(TweenAnimationBuilder<double>)));
    expect(fade.duration, Duration.zero,
        reason: 'reduced motion не отключил анимацию');
    final Opacity opacity = tester.widget<Opacity>(find.descendant(
        of: find.byType(MotionFade), matching: find.byType(Opacity)));
    expect(opacity.opacity, 1.0,
        reason: 'без анимации содержимое не показано сразу');
  });

  testWidgets('MotionFade меняет прозрачность, а не layout',
      (WidgetTester tester) async {
    bool visible = true;
    late StateSetter setOuter;
    await tester.pumpWidget(host(StatefulBuilder(
      builder: (BuildContext context, StateSetter setState) {
        setOuter = setState;
        return MotionFade(
          visible: visible,
          child: const SizedBox(width: 120, height: 40),
        );
      },
    )));
    await tester.pumpAndSettle();
    final Size size = tester.getSize(find.byType(MotionFade));

    setOuter(() => visible = false);
    await tester.pumpAndSettle();
    expect(tester.getSize(find.byType(MotionFade)), size,
        reason: 'затухание изменило layout - соседи сдвинулись');
    final Opacity opacity = tester.widget<Opacity>(find.descendant(
        of: find.byType(MotionFade), matching: find.byType(Opacity)));
    expect(opacity.opacity, 0.0);
  });

  testWidgets('MotionScale сжимает нажатие и возвращается',
      (WidgetTester tester) async {
    bool pressed = false;
    late StateSetter setOuter;
    await tester.pumpWidget(host(StatefulBuilder(
      builder: (BuildContext context, StateSetter setState) {
        setOuter = setState;
        return MotionScale(
          pressed: pressed,
          child: const SizedBox(width: 80, height: 40),
        );
      },
    )));
    await tester.pumpAndSettle();
    double scale() => tester
        .widget<Transform>(find.descendant(
            of: find.byType(MotionScale), matching: find.byType(Transform)))
        .transform
        .storage[0];

    expect(scale(), closeTo(1.0, 0.001));
    setOuter(() => pressed = true);
    await tester.pumpAndSettle();
    expect(scale(), closeTo(kMotionPressScale, 0.001));
    setOuter(() => pressed = false);
    await tester.pumpAndSettle();
    expect(scale(), closeTo(1.0, 0.001));
  });

  testWidgets('MotionSwitcher не теряет состояние и не меняет размер',
      (WidgetTester tester) async {
    int page = 0;
    late StateSetter setOuter;
    await tester.pumpWidget(host(StatefulBuilder(
      builder: (BuildContext context, StateSetter setState) {
        setOuter = setState;
        return MotionSwitcher(
          index: page,
          children: const <Widget>[
            _Counter(label: 'A'),
            _Counter(label: 'B'),
          ],
        );
      },
    )));
    await tester.pumpAndSettle();
    final Size size = tester.getSize(find.byType(MotionSwitcher));

    await tester.tap(find.text('A +1'));
    await tester.pump();
    expect(find.text('A: 1'), findsOneWidget);

    setOuter(() => page = 1);
    await tester.pumpAndSettle();
    expect(tester.getSize(find.byType(MotionSwitcher)), size,
        reason: 'переключение изменило layout');
    await tester.tap(find.text('B +1'));
    await tester.pump();
    expect(find.text('B: 1'), findsOneWidget);

    setOuter(() => page = 0);
    await tester.pumpAndSettle();
    expect(find.text('A: 1'), findsOneWidget,
        reason: 'State ушедшего ребёнка потерян - счётчик сброшен');
  });

  testWidgets('MotionProgress идёт только вперёд', (WidgetTester tester) async {
    double value = 0.2;
    late StateSetter setOuter;
    await tester.pumpWidget(host(StatefulBuilder(
      builder: (BuildContext context, StateSetter setState) {
        setOuter = setState;
        return SizedBox(
          width: 200,
          child: MotionProgress(value: value),
        );
      },
    )));
    await tester.pumpAndSettle();
    double shown() => tester
        .widget<FractionallySizedBox>(find.descendant(
            of: find.byType(MotionProgress),
            matching: find.byType(FractionallySizedBox)))
        .widthFactor!;

    expect(shown(), closeTo(0.2, 0.001));

    setOuter(() => value = 0.8);
    await tester.pump();
    double previous = shown();
    for (int frame = 0; frame < 10; frame++) {
      await tester.pump(const Duration(milliseconds: 16));
      final double current = shown();
      expect(current, greaterThanOrEqualTo(previous),
          reason: 'полоса прыгнула назад внутри анимации');
      previous = current;
    }
    await tester.pumpAndSettle();
    expect(shown(), closeTo(0.8, 0.001));

    setOuter(() => value = 0.3);
    await tester.pumpAndSettle();
    expect(shown(), closeTo(0.8, 0.001),
        reason: 'уменьшение значения откатило полосу назад');
  });

  testWidgets('reduced motion доводит прогресс сразу',
      (WidgetTester tester) async {
    await tester.pumpWidget(host(
        const SizedBox(width: 200, child: MotionProgress(value: 0.6)),
        disableAnimations: true));
    await tester.pump();
    final FractionallySizedBox fill = tester.widget<FractionallySizedBox>(
        find.descendant(
            of: find.byType(MotionProgress),
            matching: find.byType(FractionallySizedBox)));
    expect(fill.widthFactor, closeTo(0.6, 0.001),
        reason: 'при reduced motion полоса не дошла до значения сразу');
  });

  testWidgets('анимация не ломает dispose', (WidgetTester tester) async {
    await tester.pumpWidget(
        host(const MotionSlide(child: SizedBox(width: 50, height: 50))));
    await tester.pump(const Duration(milliseconds: 50));
    await tester.pumpWidget(host(const MotionProgress(value: 0.5)));
    await tester.pump(const Duration(milliseconds: 10));
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump();
    expect(tester.takeException(), isNull,
        reason: 'dispose посреди анимации бросил исключение');
    expect(tester.hasRunningAnimations, isFalse,
        reason: 'контроллер анимации пережил dispose');
  });

  for (final String themeId in <String>['dark', 'light']) {
    testWidgets('демо-галерея строится в теме $themeId',
        (WidgetTester tester) async {
      await tester.pumpWidget(
          MaterialApp(theme: buildTheme(themeId), home: const MotionPreview()));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.byType(MotionSwitcher), findsOneWidget);
      expect(find.byType(MotionProgress), findsOneWidget);
    });
  }
}

/// Вкладка со счётчиком: состояние должно пережить уход с экрана.
class _Counter extends StatefulWidget {
  const _Counter({required this.label});

  final String label;

  @override
  State<_Counter> createState() => _CounterState();
}

class _CounterState extends State<_Counter> {
  int _count = 0;

  @override
  Widget build(BuildContext context) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Text('${widget.label}: $_count'),
        TextButton(
          onPressed: () => setState(() => _count++),
          child: Text('${widget.label} +1'),
        ),
      ],
    );
  }
}
