/// Неоморфный кит Flutter-окна: поверхности, кнопка, карточка, переключатель
/// и полоса хода.
///
/// Глубина - состояние, а не украшение: выпуклая поверхность (raised) лежит
/// над подложкой, вдавленная (inset) - под ней, нажатая (pressed) - мельче
/// вдавленной (шаг и размытие меньше). Пара теней вычисляется от поверхности
/// темы: светлая - сдвиг светлоты вверх, тёмная - вниз (HSL), поэтому тёмная
/// и светлая тема получают пару от одной формулы без выдуманных hex. На белой
/// поверхности светлая половина пары сливается с подложкой - глубина
/// читается тёмной половиной; это свойство поверхности, а не ошибка формулы.
///
/// Числа - из kMetrics (:root app.css): радиусы r2/r3/rFull, шаг s1/s2, размытие
/// s2/s3, длительность durFast01. Цвета - роли ColorScheme (surface,
/// onSurface, onSurfaceVariant, primary, primaryContainer) и роль focus из
/// theme.dart: кольцо фокуса - граница с зазором, а не только тень.
///
/// Текст не лежит под тенями: тени рисуются до содержимого, подпись читает
/// onSurface на surface - контраст не теряется.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'theme.dart';

/// Глубина поверхности кита.
enum NeumorphicDepth { raised, inset, pressed }

/// Ключ кольца фокуса: тест находит границу фокуса, а не тень.
const String kNeumorphicFocusRingKey = 'neumorphism-focus-ring';

/// Сдвиг светлоты поверхности для светлой половины пары теней.
const double _highlightShift = 0.09;

/// Сдвиг светлоты поверхности для тёмной половины пары теней.
const double _shadowShift = 0.11;

/// Пара теней глубины: светлая уходит вверх-влево, тёмная - вниз-вправо.
/// inset означает, что пара рисуется внутри контура (вдавленная поверхность).
@immutable
class NeumorphicShadowPair {
  const NeumorphicShadowPair({
    required this.light,
    required this.dark,
    required this.offset,
    required this.blur,
    required this.inset,
  });

  final Color light;
  final Color dark;
  final double offset;
  final double blur;
  final bool inset;

  /// Внешние тени выпуклой поверхности; у вдавленной их нет - она рисует
  /// внутренние тени кистью.
  List<BoxShadow> get outer => inset
      ? const <BoxShadow>[]
      : <BoxShadow>[
          BoxShadow(
              color: light,
              offset: Offset(-offset, -offset),
              blurRadius: blur),
          BoxShadow(
              color: dark, offset: Offset(offset, offset), blurRadius: blur),
        ];

  @override
  bool operator ==(Object other) =>
      other is NeumorphicShadowPair &&
      other.light == light &&
      other.dark == dark &&
      other.offset == offset &&
      other.blur == blur &&
      other.inset == inset;

  @override
  int get hashCode => Object.hash(light, dark, offset, blur, inset);
}

/// Пара теней от схемы темы: половины - сдвиг светлоты поверхности,
/// насыщенность и тон сохраняются. Глубина берёт шаг и размытие из kMetrics.
NeumorphicShadowPair neumorphicShadowsFor(ColorScheme scheme,
    {required NeumorphicDepth depth}) {
  final HSLColor surface = HSLColor.fromColor(scheme.surface);
  final Color light = surface
      .withLightness((surface.lightness + _highlightShift).clamp(0.0, 1.0))
      .toColor();
  final Color dark = surface
      .withLightness((surface.lightness - _shadowShift).clamp(0.0, 1.0))
      .toColor();
  switch (depth) {
    case NeumorphicDepth.raised:
      return NeumorphicShadowPair(
          light: light,
          dark: dark,
          offset: kMetrics.s2,
          blur: kMetrics.s3,
          inset: false);
    case NeumorphicDepth.inset:
      return NeumorphicShadowPair(
          light: light,
          dark: dark,
          offset: kMetrics.s2,
          blur: kMetrics.s3,
          inset: true);
    case NeumorphicDepth.pressed:
      return NeumorphicShadowPair(
          light: light,
          dark: dark,
          offset: kMetrics.s1,
          blur: kMetrics.s2,
          inset: true);
  }
}

/// Пара теней текущей темы окна.
NeumorphicShadowPair neumorphicShadows(BuildContext context,
        {required NeumorphicDepth depth}) =>
    neumorphicShadowsFor(Theme.of(context).colorScheme, depth: depth);

/// Поверхность кита: выпуклая, вдавленная или нажатая.
class NeumorphicSurface extends StatelessWidget {
  const NeumorphicSurface({
    super.key,
    required this.child,
    this.depth = NeumorphicDepth.raised,
    this.radius,
    this.padding,
    this.color,
  });

  final Widget child;
  final NeumorphicDepth depth;
  final BorderRadius? radius;
  final EdgeInsetsGeometry? padding;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final NeumorphicShadowPair pair = neumorphicShadows(context, depth: depth);
    final BorderRadius borderRadius =
        radius ?? BorderRadius.circular(kMetrics.r3);
    final Color fill = color ?? Theme.of(context).colorScheme.surface;
    final Widget content =
        padding == null ? child : Padding(padding: padding!, child: child);
    return Container(
      decoration: BoxDecoration(
        color: fill,
        borderRadius: borderRadius,
        boxShadow: pair.outer,
      ),
      child: pair.inset
          ? ClipRRect(
              borderRadius: borderRadius,
              child: CustomPaint(
                painter: NeumorphicInsetPainter(
                    pair: pair, fill: fill, borderRadius: borderRadius),
                child: content,
              ),
            )
          : content,
    );
  }
}

/// Внутренние тени вдавленной поверхности: контур обрезает пару, тёмная
/// половина ложится у верхнего-левого края, светлая - у нижнего-правого.
class NeumorphicInsetPainter extends CustomPainter {
  const NeumorphicInsetPainter({
    required this.pair,
    required this.fill,
    required this.borderRadius,
  });

  final NeumorphicShadowPair pair;
  final Color fill;
  final BorderRadius borderRadius;

  @override
  void paint(Canvas canvas, Size size) {
    final RRect shape = RRect.fromRectAndCorners(
      Offset.zero & size,
      topLeft: borderRadius.topLeft,
      topRight: borderRadius.topRight,
      bottomLeft: borderRadius.bottomLeft,
      bottomRight: borderRadius.bottomRight,
    );
    canvas.save();
    canvas.clipRRect(shape);
    canvas.drawRRect(shape, Paint()..color = fill);
    _inner(canvas, shape, size, Offset(pair.offset, pair.offset), pair.dark);
    _inner(canvas, shape, size, Offset(-pair.offset, -pair.offset), pair.light);
    canvas.restore();
  }

  /// Внутренняя тень: область контура минус сдвинутый контур, размытая.
  /// Сдвиг вправо-вниз оставляет полосу у верхнего-левого края.
  void _inner(
      Canvas canvas, RRect shape, Size size, Offset offset, Color color) {
    final Path path = Path()
      ..addRect((Offset.zero & size).inflate(pair.blur * 2))
      ..addRRect(shape.shift(offset))
      ..fillType = PathFillType.evenOdd;
    canvas.drawPath(
      path,
      Paint()
        ..color = color
        // BoxShadow.blurRadius ~ 2σ: та же кривая размытия, что у внешней пары.
        ..maskFilter = MaskFilter.blur(BlurStyle.normal, pair.blur / 2),
    );
  }

  @override
  bool shouldRepaint(NeumorphicInsetPainter oldDelegate) =>
      oldDelegate.pair != pair ||
      oldDelegate.fill != fill ||
      oldDelegate.borderRadius != borderRadius;
}

/// Кольцо фокуса вокруг контрола: граница с зазором к подложке, цвет и ширины
/// - из focusRing темы (--focus/--bg/--focus-ring). Не тень: видно и в
/// контрастной теме, и при выключенных тенях.
Widget _withFocusRing(BuildContext context, Widget child,
    {required bool focused, required double radius}) {
  if (!focused) return child;
  final ({Color gap, Color ring, double gapWidth, double ringWidth}) focus =
      focusRing(themeIdOf(context));
  return Container(
    key: const ValueKey<String>(kNeumorphicFocusRingKey),
    padding: EdgeInsets.all(focus.gapWidth),
    decoration: BoxDecoration(
      borderRadius: BorderRadius.circular(radius + focus.gapWidth),
      border: Border.all(color: focus.ring, width: focus.ringWidth),
    ),
    child: child,
  );
}

/// Кнопка кита: обычная (подпись) или значок (icon != null, подпись - имя для
/// AT). Состояния: disabled (onPressed == null - не кликается и не в фокусе),
/// pressed (глубина нажата, пока жест держится), focus (кольцо фокуса).
class NeumorphicButton extends StatefulWidget {
  const NeumorphicButton({
    super.key,
    required this.onPressed,
    required this.label,
    this.icon,
    this.focusNode,
    this.autofocus = false,
  });

  final VoidCallback? onPressed;
  final String label;
  final IconData? icon;
  final FocusNode? focusNode;
  final bool autofocus;

  @override
  State<NeumorphicButton> createState() => _NeumorphicButtonState();
}

class _NeumorphicButtonState extends State<NeumorphicButton> {
  bool _pressed = false;
  bool _focused = false;

  bool get _enabled => widget.onPressed != null;

  void _setPressed(bool pressed) {
    if (_pressed == pressed) return;
    setState(() => _pressed = pressed);
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final ColorScheme scheme = theme.colorScheme;
    final bool enabled = _enabled;
    final Color content = enabled ? scheme.onSurface : scheme.onSurfaceVariant;
    final bool iconOnly = widget.icon != null;
    final Widget inner = iconOnly
        ? Icon(widget.icon, size: kMetrics.s6, color: content)
        : Text(widget.label,
            style: theme.textTheme.labelLarge?.copyWith(color: content),
            maxLines: 1,
            overflow: TextOverflow.ellipsis);
    final Widget surface = NeumorphicSurface(
      depth: enabled && _pressed
          ? NeumorphicDepth.pressed
          : NeumorphicDepth.raised,
      radius: BorderRadius.circular(kMetrics.r2),
      padding: EdgeInsets.symmetric(
        horizontal: iconOnly ? kMetrics.s3 : kMetrics.s4,
        vertical: iconOnly ? kMetrics.s3 : kMetrics.s2,
      ),
      child: inner,
    );
    return Semantics(
      button: true,
      enabled: enabled,
      label: iconOnly ? widget.label : null,
      child: Focus(
        focusNode: widget.focusNode,
        autofocus: widget.autofocus,
        canRequestFocus: enabled,
        onFocusChange: (bool focused) {
          if (_focused == focused) return;
          setState(() => _focused = focused);
        },
        onKeyEvent: (FocusNode node, KeyEvent event) {
          if (!enabled || event is! KeyDownEvent) return KeyEventResult.ignored;
          final LogicalKeyboardKey key = event.logicalKey;
          if (key == LogicalKeyboardKey.enter ||
              key == LogicalKeyboardKey.space) {
            widget.onPressed!();
            return KeyEventResult.handled;
          }
          return KeyEventResult.ignored;
        },
        child: MouseRegion(
          cursor:
              enabled ? SystemMouseCursors.click : SystemMouseCursors.basic,
          child: GestureDetector(
            onTap: widget.onPressed,
            onTapDown: enabled ? (_) => _setPressed(true) : null,
            onTapUp: enabled ? (_) => _setPressed(false) : null,
            onTapCancel: enabled ? () => _setPressed(false) : null,
            child: _withFocusRing(context, surface,
                focused: enabled && _focused, radius: kMetrics.r2),
          ),
        ),
      ),
    );
  }
}

/// Карточка кита: выпуклая поверхность с радиусом r3 и полем s5 по умолчанию.
class NeumorphicCard extends StatelessWidget {
  const NeumorphicCard({
    super.key,
    required this.child,
    this.padding,
    this.radius,
  });

  final Widget child;
  final EdgeInsetsGeometry? padding;
  final BorderRadius? radius;

  @override
  Widget build(BuildContext context) => NeumorphicSurface(
        depth: NeumorphicDepth.raised,
        radius: radius ?? BorderRadius.circular(kMetrics.r3),
        padding: padding ?? EdgeInsets.all(kMetrics.s5),
        child: child,
      );
}

/// Переключатель кита: вдавленный жёлоб и выпуклая ручка. onChanged == null -
/// disabled; Space/Enter переключают, как клик.
class NeumorphicSwitch extends StatefulWidget {
  const NeumorphicSwitch({
    super.key,
    required this.value,
    required this.onChanged,
    this.semanticLabel,
    this.focusNode,
    this.autofocus = false,
  });

  final bool value;
  final ValueChanged<bool>? onChanged;
  final String? semanticLabel;
  final FocusNode? focusNode;
  final bool autofocus;

  @override
  State<NeumorphicSwitch> createState() => _NeumorphicSwitchState();
}

class _NeumorphicSwitchState extends State<NeumorphicSwitch> {
  bool _focused = false;

  bool get _enabled => widget.onChanged != null;

  void _toggle() => widget.onChanged!(!widget.value);

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final ColorScheme scheme = theme.colorScheme;
    final bool enabled = _enabled;
    final double track = kMetrics.s8;
    final double height = kMetrics.s6;
    final double thumb = height - kMetrics.s1 * 2;
    return Semantics(
      toggled: widget.value,
      enabled: enabled,
      label: widget.semanticLabel,
      child: Focus(
        focusNode: widget.focusNode,
        autofocus: widget.autofocus,
        canRequestFocus: enabled,
        onFocusChange: (bool focused) {
          if (_focused == focused) return;
          setState(() => _focused = focused);
        },
        onKeyEvent: (FocusNode node, KeyEvent event) {
          if (!enabled || event is! KeyDownEvent) return KeyEventResult.ignored;
          final LogicalKeyboardKey key = event.logicalKey;
          if (key == LogicalKeyboardKey.enter ||
              key == LogicalKeyboardKey.space) {
            _toggle();
            return KeyEventResult.handled;
          }
          return KeyEventResult.ignored;
        },
        child: MouseRegion(
          cursor:
              enabled ? SystemMouseCursors.click : SystemMouseCursors.basic,
          child: GestureDetector(
            onTap: enabled ? _toggle : null,
            child: _withFocusRing(
              context,
              NeumorphicSurface(
                depth: NeumorphicDepth.inset,
                radius: BorderRadius.circular(kMetrics.rFull),
                padding: EdgeInsets.all(kMetrics.s1),
                color: widget.value ? scheme.primaryContainer : null,
                child: SizedBox(
                  width: track,
                  height: height,
                  child: AnimatedAlign(
                    alignment: widget.value
                        ? Alignment.centerRight
                        : Alignment.centerLeft,
                    duration: durationFast(),
                    curve: kMetrics.easeProductive,
                    child: NeumorphicSurface(
                      depth: NeumorphicDepth.raised,
                      radius: BorderRadius.circular(kMetrics.rFull),
                      child: SizedBox(width: thumb, height: thumb),
                    ),
                  ),
                ),
              ),
              focused: enabled && _focused,
              radius: kMetrics.rFull,
            ),
          ),
        ),
      ),
    );
  }
}

/// Полоса хода кита: вдавленный жёлоб и заполнение --accent. Значение 0..1
/// обрезается по границам; Semantics.value называет процент.
class NeumorphicProgress extends StatelessWidget {
  const NeumorphicProgress({
    super.key,
    required this.value,
    this.semanticLabel,
    this.height,
  });

  final double value;
  final String? semanticLabel;
  final double? height;

  @override
  Widget build(BuildContext context) {
    final ColorScheme scheme = Theme.of(context).colorScheme;
    final double progress = value.clamp(0.0, 1.0).toDouble();
    final int percent = (progress * 100).round();
    return Semantics(
      label: semanticLabel,
      value: '$percent%',
      child: NeumorphicSurface(
        depth: NeumorphicDepth.inset,
        radius: BorderRadius.circular(kMetrics.rFull),
        padding: EdgeInsets.all(kMetrics.s1),
        child: SizedBox(
          height: height ?? kMetrics.s3,
          child: FractionallySizedBox(
            widthFactor: progress,
            heightFactor: 1,
            alignment: Alignment.centerLeft,
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: scheme.primary,
                borderRadius: BorderRadius.circular(kMetrics.rFull),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
