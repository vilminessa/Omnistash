/// Неоморфный кит Flutter-окна: поверхности, кнопки, карточка, чипс, поле
/// ввода, табы, диалог, переключатель и полоса хода.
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
/// onSurface на surface - контраст не теряется. Выбранное состояние не
/// переносит подпись в accent (в светлой теме accent как мелкий текст не
/// проходит AA): выбор несут вдавленная глубина, галка/подчёркивание и
/// семантика selected, а текст остаётся onSurface.
///
/// Интерактивные контролы делят одну механику (_NeumorphicControl): фокус -
/// кольцо _withFocusRing, Enter/Space - тот же обработчик, что клик, disabled -
/// canRequestFocus false. Поле ввода ведёт фокус узлом TextField, группа табов -
/// перемещаемым фокусом (стрелки/Home/End).
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'dialog_trap.dart';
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
    this.border,
  });

  final Widget child;
  final NeumorphicDepth depth;
  final BorderRadius? radius;
  final EdgeInsetsGeometry? padding;
  final Color? color;

  /// Граница контрола (--line-strong в покое, --focus/--err в состоянии).
  /// Inset-поверхность без границы исчезает при выключенных тенях, поэтому
  /// поле ввода и иконка-кнопка её сохраняют (DESIGN-NEUMORPHISM §3.3/§4.6).
  final BorderSide? border;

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
        border: border == null ? null : Border.fromBorderSide(border!),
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

/// Общая механика одиночного контрола кита: фокус (только когда доступен),
/// Enter/Space как клик, нажатие для глубины и кольцо фокуса снаружи
/// поверхности. builder получает состояние и рисует свою поверхность -
/// кнопка, чипс и таб отличаются только ею.
class _NeumorphicControl extends StatefulWidget {
  const _NeumorphicControl({
    this.focusNode,
    this.autofocus = false,
    this.skipTraversal = false,
    required this.enabled,
    required this.onActivate,
    required this.radius,
    required this.builder,
  });

  final FocusNode? focusNode;
  final bool autofocus;
  final bool skipTraversal;
  final bool enabled;
  final VoidCallback? onActivate;
  final double radius;
  final Widget Function(bool focused, bool pressed) builder;

  @override
  State<_NeumorphicControl> createState() => _NeumorphicControlState();
}

class _NeumorphicControlState extends State<_NeumorphicControl> {
  bool _focused = false;
  bool _pressed = false;
  late FocusNode _node;
  bool _ownsNode = false;

  bool get _enabled => widget.enabled && widget.onActivate != null;

  @override
  void initState() {
    super.initState();
    _attach(widget.focusNode);
  }

  /// Свой узел, если внешний не дан; слушаем узел напрямую, а не полагаемся
  /// на доставку onFocusChange от Focus-виджета.
  void _attach(FocusNode? node) {
    _node = node ?? FocusNode();
    _ownsNode = node == null;
    _node.addListener(_onFocusChange);
    _focused = _node.hasFocus;
  }

  void _onFocusChange() {
    if (!mounted || _focused == _node.hasFocus) return;
    setState(() => _focused = _node.hasFocus);
  }

  @override
  void didUpdateWidget(covariant _NeumorphicControl oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.focusNode != widget.focusNode) {
      _node.removeListener(_onFocusChange);
      if (_ownsNode) _node.dispose();
      _attach(widget.focusNode);
    }
  }

  @override
  void dispose() {
    _node.removeListener(_onFocusChange);
    if (_ownsNode) _node.dispose();
    super.dispose();
  }

  void _setPressed(bool pressed) {
    if (_pressed == pressed) return;
    setState(() => _pressed = pressed);
  }

  @override
  Widget build(BuildContext context) {
    return Focus(
      focusNode: _node,
      autofocus: widget.autofocus,
      skipTraversal: widget.skipTraversal,
      canRequestFocus: _enabled,
      onKeyEvent: (FocusNode node, KeyEvent event) {
        if (!_enabled || event is! KeyDownEvent) return KeyEventResult.ignored;
        final LogicalKeyboardKey key = event.logicalKey;
        if (key == LogicalKeyboardKey.enter ||
            key == LogicalKeyboardKey.space) {
          widget.onActivate!();
          return KeyEventResult.handled;
        }
        return KeyEventResult.ignored;
      },
      child: MouseRegion(
        cursor: _enabled ? SystemMouseCursors.click : SystemMouseCursors.basic,
        child: GestureDetector(
          onTap: _enabled ? widget.onActivate : null,
          onTapDown: _enabled ? (_) => _setPressed(true) : null,
          onTapUp: _enabled ? (_) => _setPressed(false) : null,
          onTapCancel: _enabled ? () => _setPressed(false) : null,
          child: _withFocusRing(
            context,
            widget.builder(_focused, _pressed),
            focused: _enabled && _focused,
            radius: widget.radius,
          ),
        ),
      ),
    );
  }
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

/// Иконка-кнопка кита: цель 44x44, R1 + граница контрола, pressed - вдавленная.
/// Подпись обязательна: она и tooltip, и имя для AT - иконка не остаётся
/// единственным носителем смысла (DESIGN-NEUMORPHISM §4.2).
class NeumorphicIconButton extends StatelessWidget {
  const NeumorphicIconButton({
    super.key,
    required this.icon,
    required this.label,
    this.onTap,
    this.enabled = true,
    this.focusNode,
    this.autofocus = false,
  });

  final IconData icon;
  final String label;
  final VoidCallback? onTap;
  final bool enabled;
  final FocusNode? focusNode;
  final bool autofocus;

  @override
  Widget build(BuildContext context) {
    final ColorScheme scheme = Theme.of(context).colorScheme;
    final bool available = enabled && onTap != null;
    final Color content =
        available ? scheme.onSurface : scheme.onSurfaceVariant;
    return Semantics(
      button: true,
      enabled: available,
      label: label,
      child: Tooltip(
        message: label,
        excludeFromSemantics: true,
        child: _NeumorphicControl(
          focusNode: focusNode,
          autofocus: autofocus,
          enabled: available,
          onActivate: onTap,
          radius: kMetrics.r2,
          builder: (bool focused, bool pressed) => NeumorphicSurface(
            depth: pressed ? NeumorphicDepth.pressed : NeumorphicDepth.raised,
            radius: BorderRadius.circular(kMetrics.r2),
            border: BorderSide(
                color: available ? scheme.outline : scheme.outlineVariant),
            child: SizedBox(
              width: kMetrics.target,
              height: kMetrics.target,
              child: Icon(icon, size: kMetrics.s5, color: content),
            ),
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

/// Чипс кита: малый R1 с радиусом rFull. selected - вдавленная глубина, галка
/// и семантика selected (не только тон); hover спецификации §3.4 в ките пока не
/// реализован. Крестик удаления - отдельная цель targetMin с собственной
/// подписью и фокусом, а не часть основного нажатия.
class NeumorphicChip extends StatelessWidget {
  const NeumorphicChip({
    super.key,
    required this.label,
    this.selected = false,
    this.onTap,
    this.onDeleted,
    this.deleteLabel,
    this.icon,
    this.enabled = true,
    this.focusNode,
    this.autofocus = false,
  });

  final String label;
  final bool selected;
  final VoidCallback? onTap;
  final VoidCallback? onDeleted;
  final String? deleteLabel;
  final IconData? icon;
  final bool enabled;
  final FocusNode? focusNode;
  final bool autofocus;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final ColorScheme scheme = theme.colorScheme;
    final bool available = enabled && onTap != null;
    final Color content =
        available ? scheme.onSurface : scheme.onSurfaceVariant;
    return Semantics(
      button: true,
      enabled: available,
      selected: selected,
      child: _NeumorphicControl(
        focusNode: focusNode,
        autofocus: autofocus,
        enabled: available,
        onActivate: onTap,
        radius: kMetrics.rFull,
        builder: (bool focused, bool pressed) => NeumorphicSurface(
          depth: selected || pressed
              ? NeumorphicDepth.pressed
              : NeumorphicDepth.raised,
          radius: BorderRadius.circular(kMetrics.rFull),
          padding:
              EdgeInsets.symmetric(horizontal: kMetrics.s3, vertical: kMetrics.s2),
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: kMetrics.targetMin),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                if (selected) ...<Widget>[
                  Icon(Icons.check, size: kMetrics.s4, color: scheme.primary),
                  SizedBox(width: kMetrics.s1),
                ] else if (icon != null) ...<Widget>[
                  Icon(icon, size: kMetrics.s4, color: content),
                  SizedBox(width: kMetrics.s1),
                ],
                Text(label,
                    style: theme.textTheme.labelLarge?.copyWith(color: content),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis),
                if (onDeleted != null) ...<Widget>[
                  SizedBox(width: kMetrics.s1),
                  _NeumorphicDelete(
                    label: deleteLabel ?? 'Убрать: $label',
                    onPressed: onDeleted!,
                    enabled: enabled,
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Крестик чипса: отдельная цель targetMin, фокус и Enter/Space - как у
/// остальных контролов, подпись обязательна (иконка не носитель смысла).
class _NeumorphicDelete extends StatefulWidget {
  const _NeumorphicDelete({
    required this.label,
    required this.onPressed,
    required this.enabled,
  });

  final String label;
  final VoidCallback onPressed;
  final bool enabled;

  @override
  State<_NeumorphicDelete> createState() => _NeumorphicDeleteState();
}

class _NeumorphicDeleteState extends State<_NeumorphicDelete> {
  bool _focused = false;

  @override
  Widget build(BuildContext context) {
    final ColorScheme scheme = Theme.of(context).colorScheme;
    final bool enabled = widget.enabled;
    return Semantics(
      button: true,
      enabled: enabled,
      label: widget.label,
      child: Focus(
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
            widget.onPressed();
            return KeyEventResult.handled;
          }
          return KeyEventResult.ignored;
        },
        child: MouseRegion(
          cursor:
              enabled ? SystemMouseCursors.click : SystemMouseCursors.basic,
          child: GestureDetector(
            onTap: enabled ? widget.onPressed : null,
            child: _withFocusRing(
              context,
              ConstrainedBox(
                constraints: BoxConstraints(
                    minWidth: kMetrics.targetMin,
                    minHeight: kMetrics.targetMin),
                child: Icon(Icons.close,
                    size: kMetrics.s4, color: scheme.onSurfaceVariant),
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

/// Поле ввода кита: I1 + граница контрола, подпись сверху, хинт и текст
/// отказа снизу. focus - граница focus 2 px и кольцо снаружи; disabled -
/// плоская surface-2 без inset и без фокуса. Ввод и Enter ведёт TextField,
/// поэтому Space остаётся пробелом, а не активацией.
class NeumorphicTextField extends StatefulWidget {
  const NeumorphicTextField({
    super.key,
    this.controller,
    this.focusNode,
    this.label,
    this.hint,
    this.errorText,
    this.enabled = true,
    this.autofocus = false,
    this.obscureText = false,
    this.onChanged,
    this.onSubmitted,
    this.keyboardType,
    this.textInputAction,
    this.semanticLabel,
  });

  final TextEditingController? controller;
  final FocusNode? focusNode;
  final String? label;
  final String? hint;
  final String? errorText;
  final bool enabled;
  final bool autofocus;
  final bool obscureText;
  final ValueChanged<String>? onChanged;
  final ValueChanged<String>? onSubmitted;
  final TextInputType? keyboardType;
  final TextInputAction? textInputAction;
  final String? semanticLabel;

  @override
  State<NeumorphicTextField> createState() => _NeumorphicTextFieldState();
}

class _NeumorphicTextFieldState extends State<NeumorphicTextField> {
  TextEditingController? _ownedController;
  FocusNode? _ownedNode;
  late FocusNode _node;
  bool _focused = false;

  TextEditingController get _controller =>
      widget.controller ?? _ownedController!;

  @override
  void initState() {
    super.initState();
    if (widget.controller == null) _ownedController = TextEditingController();
    _node = widget.focusNode ?? FocusNode();
    if (widget.focusNode == null) _ownedNode = _node;
    _node.addListener(_onFocusChange);
  }

  void _onFocusChange() {
    if (!mounted) return;
    setState(() => _focused = _node.hasFocus);
  }

  @override
  void didUpdateWidget(NeumorphicTextField oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.focusNode != widget.focusNode) {
      _node.removeListener(_onFocusChange);
      _ownedNode?.dispose();
      _ownedNode = null;
      _node = widget.focusNode ?? FocusNode();
      if (widget.focusNode == null) _ownedNode = _node;
      _node.addListener(_onFocusChange);
      _focused = _node.hasFocus;
    }
    if (oldWidget.controller != widget.controller) {
      _ownedController?.dispose();
      _ownedController =
          widget.controller == null ? TextEditingController() : null;
    }
  }

  @override
  void dispose() {
    _node.removeListener(_onFocusChange);
    _ownedNode?.dispose();
    _ownedController?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final ColorScheme scheme = theme.colorScheme;
    final bool enabled = widget.enabled;
    final bool invalid = widget.errorText != null;
    final Color borderColor = !enabled
        ? scheme.outlineVariant
        : invalid
            ? scheme.error
            : _focused
                ? roleColor(themeIdOf(context), 'focus')
                : scheme.outline;
    final BorderSide border = _focused || invalid
        ? BorderSide(color: borderColor, width: kMetrics.s1)
        : BorderSide(color: borderColor);
    final Widget field = TextField(
      controller: _controller,
      focusNode: _node,
      enabled: enabled,
      autofocus: widget.autofocus,
      obscureText: widget.obscureText,
      keyboardType: widget.keyboardType,
      textInputAction: widget.textInputAction,
      onChanged: widget.onChanged,
      onSubmitted: widget.onSubmitted,
      style: theme.textTheme.bodyMedium?.copyWith(
          color: enabled ? scheme.onSurface : scheme.onSurfaceVariant),
      cursorColor: scheme.primary,
      decoration: InputDecoration(
        isDense: true,
        filled: false,
        border: InputBorder.none,
        enabledBorder: InputBorder.none,
        focusedBorder: InputBorder.none,
        disabledBorder: InputBorder.none,
        errorBorder: InputBorder.none,
        hintText: widget.hint,
        hintStyle:
            theme.textTheme.bodySmall?.copyWith(color: scheme.onSurfaceVariant),
        contentPadding: EdgeInsets.zero,
      ),
    );
    final EdgeInsetsGeometry fieldPadding =
        EdgeInsets.symmetric(horizontal: kMetrics.s3, vertical: kMetrics.s2);
    final Widget surface = enabled
        ? NeumorphicSurface(
            depth: NeumorphicDepth.inset,
            radius: BorderRadius.circular(kMetrics.r2),
            padding: fieldPadding,
            border: border,
            child: field,
          )
        : Container(
            decoration: BoxDecoration(
              color: scheme.surfaceContainerLow,
              borderRadius: BorderRadius.circular(kMetrics.r2),
              border: Border.fromBorderSide(border),
            ),
            padding: fieldPadding,
            child: field,
          );
    return Semantics(
      container: true,
      label: widget.semanticLabel ?? widget.label,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          if (widget.label != null) ...<Widget>[
            Text(widget.label!,
                style: theme.textTheme.bodySmall
                    ?.copyWith(color: scheme.onSurfaceVariant)),
            SizedBox(height: kMetrics.s1),
          ],
          _withFocusRing(context, surface,
              focused: enabled && _focused, radius: kMetrics.r2),
          if (widget.hint != null) ...<Widget>[
            SizedBox(height: kMetrics.s1),
            Text(widget.hint!, style: theme.textTheme.labelSmall),
          ],
          if (widget.errorText != null) ...<Widget>[
            SizedBox(height: kMetrics.s1),
            Semantics(
              liveRegion: true,
              child: Row(
                children: <Widget>[
                  Icon(Icons.error_outline,
                      size: kMetrics.s4, color: scheme.error),
                  SizedBox(width: kMetrics.s1),
                  Flexible(
                    child: Text(widget.errorText!,
                        style: theme.textTheme.bodySmall
                            ?.copyWith(color: scheme.error)),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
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

/// Таб кита: активный - R1, подчёркивание accent s1 и текст onSurface;
/// неактивный - плоско и muted. Тень не заменяет семантику selected.
class NeumorphicTab extends StatelessWidget {
  const NeumorphicTab({
    super.key,
    required this.label,
    this.selected = false,
    this.onTap,
    this.enabled = true,
    this.focusNode,
    this.autofocus = false,
    this.skipTraversal = false,
    this.icon,
  });

  final String label;
  final bool selected;
  final VoidCallback? onTap;
  final bool enabled;
  final FocusNode? focusNode;
  final bool autofocus;

  /// Ровинг-фокус группы: в обходе Tab участвует только активный таб.
  final bool skipTraversal;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final ColorScheme scheme = theme.colorScheme;
    final bool available = enabled && onTap != null;
    final Color content =
        selected && available ? scheme.onSurface : scheme.onSurfaceVariant;
    final Widget inner = Row(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        if (icon != null) ...<Widget>[
          Icon(icon, size: kMetrics.s4, color: content),
          SizedBox(width: kMetrics.s1),
        ],
        Text(label,
            style: theme.textTheme.labelLarge?.copyWith(
                color: content,
                fontWeight: selected ? FontWeight.w600 : FontWeight.w500),
            maxLines: 1,
            overflow: TextOverflow.ellipsis),
      ],
    );
    return Semantics(
      button: true,
      enabled: available,
      selected: selected,
      child: _NeumorphicControl(
        focusNode: focusNode,
        autofocus: autofocus,
        skipTraversal: skipTraversal,
        enabled: available,
        onActivate: onTap,
        radius: kMetrics.r2,
        builder: (bool focused, bool pressed) {
          final Widget body = Padding(
            padding: EdgeInsets.symmetric(
                horizontal: kMetrics.s3, vertical: kMetrics.s2),
            child: Stack(
              children: <Widget>[
                inner,
                if (selected)
                  Positioned(
                    left: 0,
                    right: 0,
                    bottom: 0,
                    child: Container(
                      height: kMetrics.s1,
                      decoration: BoxDecoration(
                        color: scheme.primary,
                        borderRadius: BorderRadius.circular(kMetrics.rFull),
                      ),
                    ),
                  ),
              ],
            ),
          );
          if (!selected && !pressed) return body;
          return NeumorphicSurface(
            depth: pressed ? NeumorphicDepth.pressed : NeumorphicDepth.raised,
            radius: BorderRadius.circular(kMetrics.r2),
            child: body,
          );
        },
      ),
    );
  }
}

/// Группа табов: один общий колодец I1, а не тень на каждом табе. Стрелки,
/// Home/End перемещают фокус и выбирают таб (автоматическая активация APG);
/// Enter/Space выбирает текущий. Фокус ровинговый: в обходе Tab - выбранный.
class NeumorphicSegmented extends StatefulWidget {
  const NeumorphicSegmented({
    super.key,
    required this.labels,
    required this.selectedIndex,
    required this.onChanged,
    this.enabled = true,
    this.semanticLabel,
    this.autofocus = false,
  }) : assert(labels.length > 0, 'группа табов без табов');

  final List<String> labels;
  final int selectedIndex;
  final ValueChanged<int> onChanged;
  final bool enabled;
  final String? semanticLabel;
  final bool autofocus;

  @override
  State<NeumorphicSegmented> createState() => _NeumorphicSegmentedState();
}

class _NeumorphicSegmentedState extends State<NeumorphicSegmented> {
  final List<FocusNode> _nodes = <FocusNode>[];

  int get _selected =>
      widget.selectedIndex.clamp(0, widget.labels.length - 1).toInt();

  @override
  void initState() {
    super.initState();
    _ensureNodes();
  }

  @override
  void didUpdateWidget(NeumorphicSegmented oldWidget) {
    super.didUpdateWidget(oldWidget);
    _ensureNodes();
  }

  /// Узлы не удаляются при сокращении подписей: удалённый узел мог быть ещё
  /// прикреплён к Focus в текущем кадре - dispose состоялся бы до размонтирования.
  void _ensureNodes() {
    while (_nodes.length < widget.labels.length) {
      _nodes.add(FocusNode());
    }
  }

  @override
  void dispose() {
    for (final FocusNode node in _nodes) {
      node.dispose();
    }
    super.dispose();
  }

  void _select(int index) {
    if (!widget.enabled) return;
    _nodes[index].requestFocus();
    if (index != widget.selectedIndex) widget.onChanged(index);
  }

  KeyEventResult _onKey(FocusNode node, KeyEvent event) {
    if (!widget.enabled || event is! KeyDownEvent) return KeyEventResult.ignored;
    final LogicalKeyboardKey key = event.logicalKey;
    final int count = widget.labels.length;
    final int focused = _nodes.indexWhere((FocusNode n) => n.hasFocus);
    final int base = focused >= 0 ? focused : _selected;
    if (key == LogicalKeyboardKey.arrowRight ||
        key == LogicalKeyboardKey.arrowDown) {
      _select((base + 1) % count);
      return KeyEventResult.handled;
    }
    if (key == LogicalKeyboardKey.arrowLeft ||
        key == LogicalKeyboardKey.arrowUp) {
      _select((base - 1 + count) % count);
      return KeyEventResult.handled;
    }
    if (key == LogicalKeyboardKey.home) {
      _select(0);
      return KeyEventResult.handled;
    }
    if (key == LogicalKeyboardKey.end) {
      _select(count - 1);
      return KeyEventResult.handled;
    }
    return KeyEventResult.ignored;
  }

  @override
  Widget build(BuildContext context) {
    return Semantics(
      container: true,
      label: widget.semanticLabel,
      child: Focus(
        canRequestFocus: false,
        skipTraversal: true,
        onKeyEvent: _onKey,
        child: NeumorphicSurface(
          depth: NeumorphicDepth.inset,
          radius: BorderRadius.circular(kMetrics.r2),
          padding: EdgeInsets.all(kMetrics.s1),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              for (int i = 0; i < widget.labels.length; i++)
                NeumorphicTab(
                  label: widget.labels[i],
                  selected: i == _selected,
                  onTap: () => _select(i),
                  enabled: widget.enabled,
                  focusNode: _nodes[i],
                  autofocus: widget.autofocus && i == _selected,
                  skipTraversal: i != _selected,
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Диалог кита: контейнер DialogScaffold (ловушка фокуса, Escape, возврат
/// фокуса), заголовок и действия внутри - плоские. Неоморфная тень на самом
/// диалоге не рисуется: подложка под ним - другая (тёмная) плоскость
/// (DESIGN-NEUMORPHISM §4.9).
class NeumorphicDialog extends StatelessWidget {
  const NeumorphicDialog({
    super.key,
    required this.title,
    this.child,
    this.actions,
    this.onClose,
    this.showClose = true,
  });

  final String title;
  final Widget? child;
  final List<Widget>? actions;
  final VoidCallback? onClose;
  final bool showClose;

  @override
  Widget build(BuildContext context) {
    return DialogScaffold(
      title: title,
      exitName: 'close',
      showExitIcon: showClose,
      onExit: onClose,
      body: (BuildContext context, DialogTrap trap) =>
          child == null ? const <Widget>[] : <Widget>[child!],
      actions: actions == null
          ? null
          : (BuildContext context, DialogTrap trap) => actions!,
    );
  }
}

/// Доля ширины жёлоба под бегущую полосу неопределённого хода: это отношение,
/// а не размер темы, поэтому в kMetrics его нет.
const double _indeterminateWidthFactor = 0.4;

/// Полоса хода кита: вдавленный жёлоб и заполнение --accent. Значение 0..1
/// обрезается по границам; Semantics.value называет процент.
///
/// Состояния: детерминированная (value), неопределённая
/// (NeumorphicProgress.indeterminate - бегущая полоса, без value и без
/// «99%») и ошибка (errorText - заполнение err, иконка и текст, а не только
/// красная полоса). При reduced motion бегущая полоса стоит.
class NeumorphicProgress extends StatelessWidget {
  const NeumorphicProgress({
    super.key,
    required this.value,
    this.semanticLabel,
    this.height,
    this.indeterminate = false,
    this.errorText,
  });

  const NeumorphicProgress.indeterminate({
    super.key,
    this.semanticLabel,
    this.height,
    this.errorText,
  })  : value = 0,
        indeterminate = true;

  final double value;
  final String? semanticLabel;
  final double? height;
  final bool indeterminate;
  final String? errorText;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final ColorScheme scheme = theme.colorScheme;
    final double progress = value.clamp(0.0, 1.0).toDouble();
    final int percent = (progress * 100).round();
    final Color fill = errorText != null ? scheme.error : scheme.primary;
    return Semantics(
      label: semanticLabel,
      value: indeterminate ? null : '$percent%',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          NeumorphicSurface(
            depth: NeumorphicDepth.inset,
            radius: BorderRadius.circular(kMetrics.rFull),
            padding: EdgeInsets.all(kMetrics.s1),
            child: SizedBox(
              height: height ?? kMetrics.s3,
              child: indeterminate
                  ? _IndeterminateBar(fill: fill)
                  : FractionallySizedBox(
                      widthFactor: progress,
                      heightFactor: 1,
                      alignment: Alignment.centerLeft,
                      child: DecoratedBox(
                        decoration: BoxDecoration(
                          color: fill,
                          borderRadius: BorderRadius.circular(kMetrics.rFull),
                        ),
                      ),
                    ),
            ),
          ),
          if (errorText != null) ...<Widget>[
            SizedBox(height: kMetrics.s1),
            Semantics(
              liveRegion: true,
              child: Row(
                children: <Widget>[
                  Icon(Icons.error_outline,
                      size: kMetrics.s4, color: scheme.error),
                  SizedBox(width: kMetrics.s1),
                  Flexible(
                    child: Text(errorText!,
                        style: theme.textTheme.bodySmall
                            ?.copyWith(color: scheme.error)),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}

/// Бегущая полоса неопределённого хода: доля ширины едет от левого края к
/// правому за durationMove, без изменения blur (дорого) - двигается готовая
/// заливка. Reduced motion оставляет её на месте.
class _IndeterminateBar extends StatefulWidget {
  const _IndeterminateBar({required this.fill});

  final Color fill;

  @override
  State<_IndeterminateBar> createState() => _IndeterminateBarState();
}

class _IndeterminateBarState extends State<_IndeterminateBar>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller =
      AnimationController(vsync: this, duration: durationMove());

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (MediaQuery.disableAnimationsOf(context)) {
      _controller.stop();
    } else if (!_controller.isAnimating) {
      _controller.repeat();
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final Widget fill = FractionallySizedBox(
      widthFactor: _indeterminateWidthFactor,
      heightFactor: 1,
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: widget.fill,
          borderRadius: BorderRadius.circular(kMetrics.rFull),
        ),
      ),
    );
    if (MediaQuery.disableAnimationsOf(context)) {
      return Align(alignment: Alignment.centerLeft, child: fill);
    }
    return AnimatedBuilder(
      animation: _controller,
      builder: (BuildContext context, Widget? child) => Align(
        alignment: Alignment(_controller.value * 2 - 1, 0),
        child: child,
      ),
      child: fill,
    );
  }
}
