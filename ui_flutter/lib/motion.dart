/// Единая система веяний Flutter-окна: длительности, кривые и примитивы
/// перехода.
///
/// Числа не разбросаны по экранам: длительности читаются из kMetrics (:root
/// app.css, docs/DESIGN-UI.md §2.7) - fast = --dur-fast-01 (70 мс), medium =
/// --dur-moderate-01 (150 мс), long = --dur-moderate-02 (240 мс); кривые -
/// --ease-productive (standard), --ease-expressive (emphasized) и
/// Curves.decelerate. Все три длительности не длиннее kMotionFeedbackLimit
/// (300 мс): обратная связь не превращается в ожидание
/// (docs/DESIGN-NEOMORPHISM.md §5.5, docs/DESIGN-UI.md §4.1).
///
/// Reduced motion обязателен: при MediaQuery.disableAnimations (системная
/// настройка «уменьшить движение», AccessibilityFeatures.disableAnimations)
/// motionOf возвращает Duration.zero - переход происходит мгновенно, но
/// layout не прыгает: примитивы меняют только opacity и transform, а размер
/// содержимого остаётся прежним. Смысл состояния несут цвет, граница и
/// подпись, а не движение.
///
/// В наборе нет повторяющихся («дыхательных») анимаций - каждый переход
/// одноразовый, поэтому частоты мигания выше трёх раз в секунду не бывает.
library;

import 'package:flutter/material.dart';

import 'theme.dart';

/// Предел длительности обратной связи: дольше - уже ожидание, а не отклик
/// (docs/DESIGN-NEOMORPHISM.md §5.5 - «не больше 300 мс» для отклика).
const Duration kMotionFeedbackLimit = Duration(milliseconds: 300);

/// Масштаб нажатой поверхности: сжатие читается как «вдавили», а не как
/// смена размера - transform не трогает layout.
const double kMotionPressScale = 0.98;

/// Масштаб появления: содержимое «вырастает» из чуть меньшего состояния.
const double kMotionAppearScale = 0.96;

/// Имена единых длительностей: быстрая (нажатие/переключение), средняя
/// (затухание/небольшое раскрытие), длинная (вход панели/диалога), уход
/// (обратный ход диалога/тоста - канон 120 мс, ближайший токен --dur-fast-02).
enum MotionName { fast, medium, long, exit }

/// Имена единых кривых: рабочая (standard), появление (emphasized),
/// замедление к концу (decelerate).
enum MotionCurve { standard, emphasized, decelerate }

/// Длительность по имени - из токенов kMetrics, без литералов на местах.
Duration motionDuration(MotionName name) {
  switch (name) {
    case MotionName.fast:
      return durationFast();
    case MotionName.medium:
      return durationMove();
    case MotionName.long:
      return durationToast();
    case MotionName.exit:
      return durationFade();
  }
}

/// Кривая по имени - из токенов kMetrics (decelerate - именованная кривая
/// Flutter, а не выдуманное число).
Curve motionCurve(MotionCurve curve) {
  switch (curve) {
    case MotionCurve.standard:
      return kMetrics.easeProductive;
    case MotionCurve.emphasized:
      return kMetrics.easeExpressive;
    case MotionCurve.decelerate:
      return Curves.decelerate;
  }
}

/// Системная настройка «уменьшить движение»; её нет в контексте - движение
/// разрешено (тот же дефолт, что у MediaQueryData).
bool reducedMotionOf(BuildContext context) =>
    MediaQuery.maybeDisableAnimationsOf(context) ?? false;

/// Длительность перехода с учётом reduced motion: ноль означает мгновенный
/// переход, а не отмену изменения состояния.
Duration motionOf(BuildContext context, MotionName name) =>
    reducedMotionOf(context) ? Duration.zero : motionDuration(name);

/// Затухание/появление: opacity, без изменения размера и позиции.
///
/// Первый build с visible = true плавно проявляет содержимое; при
/// visible = false содержимое скрыто сразу. Layout не прыгает - Opacity
/// оставляет ребёнку его размеры.
class MotionFade extends StatelessWidget {
  const MotionFade({
    super.key,
    required this.child,
    this.visible = true,
    this.duration = MotionName.medium,
    this.curve = MotionCurve.standard,
  });

  final Widget child;
  final bool visible;
  final MotionName duration;
  final MotionCurve curve;

  @override
  Widget build(BuildContext context) {
    return TweenAnimationBuilder<double>(
      tween: Tween<double>(begin: 0, end: visible ? 1 : 0),
      duration: motionOf(context, duration),
      curve: motionCurve(curve),
      child: child,
      builder: (BuildContext context, double opacity, Widget? child) =>
          Opacity(opacity: opacity, child: child),
    );
  }
}

/// Сжатие нажатия и появление: scale, без изменения размера и позиции.
///
/// pressed = true сжимает поверхность до [kMotionPressScale] за быструю
/// длительность; visible = false уводит её к [kMotionAppearScale]. Обратный
/// переход возвращает к 1. Transform.scale не трогает layout - соседние
/// элементы не сдвигаются.
class MotionScale extends StatelessWidget {
  const MotionScale({
    super.key,
    required this.child,
    this.pressed = false,
    this.visible = true,
    this.duration,
    this.curve,
  });

  final Widget child;
  final bool pressed;
  final bool visible;

  /// null - длительность и кривая выбираются по состоянию: нажатие быстрое,
  /// появление - среднее.
  final MotionName? duration;
  final MotionCurve? curve;

  @override
  Widget build(BuildContext context) {
    final double target =
        pressed ? kMotionPressScale : (visible ? 1.0 : kMotionAppearScale);
    final MotionName name = duration ??
        (pressed ? MotionName.fast : MotionName.medium);
    final MotionCurve shape = curve ??
        (pressed ? MotionCurve.standard : MotionCurve.emphasized);
    return TweenAnimationBuilder<double>(
      tween: Tween<double>(
        begin: pressed ? 1.0 : kMotionAppearScale,
        end: target,
      ),
      duration: motionOf(context, name),
      curve: motionCurve(shape),
      child: child,
      builder: (BuildContext context, double scale, Widget? child) =>
          Transform.scale(scale: scale, child: child),
    );
  }
}

/// Вход панели/диалога: сдвиг к Offset.zero из скрытого положения.
///
/// Transform.translate не трогает layout - панель приходит на место, не
/// сдвигая соседей. По умолчанию сдвиг на --s-3 (8 px) вниз: тот же жест
/// появления, что у диалога (docs/DESIGN-UI.md §4.2).
class MotionSlide extends StatelessWidget {
  const MotionSlide({
    super.key,
    required this.child,
    this.visible = true,
    this.offset,
    this.duration = MotionName.long,
    this.curve = MotionCurve.emphasized,
  });

  final Widget child;
  final bool visible;

  /// Скрытое положение; null - Offset(0, kMetrics.s3).
  final Offset? offset;
  final MotionName duration;
  final MotionCurve curve;

  @override
  Widget build(BuildContext context) {
    final Offset hidden = offset ?? Offset(0, kMetrics.s3);
    return TweenAnimationBuilder<Offset>(
      tween: Tween<Offset>(
        begin: hidden,
        end: visible ? Offset.zero : hidden,
      ),
      duration: motionOf(context, duration),
      curve: motionCurve(curve),
      child: child,
      builder: (BuildContext context, Offset shift, Widget? child) =>
          Transform.translate(offset: shift, child: child),
    );
  }
}

/// Переход между виджетами без скачка и без потери состояния.
///
/// Все дети остаются в дереве (Stack + AnimatedOpacity): ушедший виджет
/// затухает, а его State живёт - возврат на прежний индекс показывает то же
/// состояние, а не созданное заново. Размер Stack равен самому крупному
/// ребёнку, поэтому переключение не меняет layout (ценой места под скрытых
/// детей). Скрытые дети не принимают ввод, не читаются AT и их тикеры
/// выключены (TickerMode) - анимация затухания при этом продолжается.
class MotionSwitcher extends StatelessWidget {
  const MotionSwitcher({
    super.key,
    required this.index,
    required this.children,
    this.duration = MotionName.medium,
    this.curve = MotionCurve.emphasized,
    this.alignment = Alignment.topLeft,
  }) : assert(children.length > 0);

  /// Активный ребёнок; вне диапазона показывается нулевой (окно не «пустое»).
  final int index;
  final List<Widget> children;
  final MotionName duration;
  final MotionCurve curve;
  final AlignmentGeometry alignment;

  @override
  Widget build(BuildContext context) {
    final int active = index >= 0 && index < children.length ? index : 0;
    final Duration length = motionOf(context, duration);
    final Curve shape = motionCurve(curve);
    return Stack(
      alignment: alignment,
      children: <Widget>[
        for (int i = 0; i < children.length; i++)
          IgnorePointer(
            ignoring: i != active,
            child: AnimatedOpacity(
              opacity: i == active ? 1 : 0,
              duration: length,
              curve: shape,
              child: ExcludeSemantics(
                excluding: i != active,
                child: TickerMode(enabled: i == active, child: children[i]),
              ),
            ),
          ),
      ],
    );
  }
}

/// Плавный прогресс без скачков: значение только растёт.
///
/// Цель - максимум из когда-либо полученных значений (0..1): уменьшение
/// [value] не откатывает полосу назад - «честный прогресс» не убывает
/// (docs/DESIGN-UI.md §4.4). Для нового отсчёта хозяин экрана меняет key
/// виджета. Длительность и кривая - из motionOf, поэтому reduced motion
/// доводит полосу до цели мгновенно, а не отменяет её.
class MotionProgress extends StatefulWidget {
  const MotionProgress({
    super.key,
    required this.value,
    this.duration = MotionName.medium,
    this.curve = MotionCurve.standard,
    this.semanticLabel,
    this.height,
  });

  /// Текущее значение 0..1; больше полученного не откатывает полосу.
  final double value;
  final MotionName duration;
  final MotionCurve curve;
  final String? semanticLabel;

  /// Высота полосы; null - --s-3.
  final double? height;

  @override
  State<MotionProgress> createState() => _MotionProgressState();
}

class _MotionProgressState extends State<MotionProgress> {
  late double _target;

  @override
  void initState() {
    super.initState();
    _target = _normalized(widget.value);
  }

  @override
  void didUpdateWidget(covariant MotionProgress oldWidget) {
    super.didUpdateWidget(oldWidget);
    final double next = _normalized(widget.value);
    // Только вперёд: откат значения не должен визуально «прыгать назад».
    if (next > _target) _target = next;
  }

  static double _normalized(double value) =>
      value.isNaN ? 0 : value.clamp(0.0, 1.0).toDouble();

  @override
  Widget build(BuildContext context) {
    final ColorScheme scheme = Theme.of(context).colorScheme;
    final int percent = (_target * 100).round();
    return Semantics(
      label: widget.semanticLabel,
      value: '$percent%',
      child: SizedBox(
        height: widget.height ?? kMetrics.s3,
        child: DecoratedBox(
          decoration: BoxDecoration(
            color: scheme.surfaceContainerHighest,
            borderRadius: BorderRadius.circular(kMetrics.rFull),
          ),
          child: TweenAnimationBuilder<double>(
            tween: Tween<double>(begin: 0, end: _target),
            duration: motionOf(context, widget.duration),
            curve: motionCurve(widget.curve),
            builder: (BuildContext context, double value, Widget? child) =>
                Align(
              alignment: Alignment.centerLeft,
              child: FractionallySizedBox(
                widthFactor: value,
                heightFactor: 1,
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    color: scheme.primary,
                    borderRadius: BorderRadius.circular(kMetrics.rFull),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
