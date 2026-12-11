/// Демо-галерея системы веяний (motion.dart): все примитивы на одном экране.
/// В навигацию окна не подключена - app.dart/tabs.dart не трогаются, экран
/// запускается тестом или стендом сам по себе.
library;

import 'package:flutter/material.dart';

import 'motion.dart';
import 'theme.dart';

/// Галерея веяний: затухание, сжатие, вход панели, переключатель и прогресс.
class MotionPreview extends StatefulWidget {
  const MotionPreview({super.key});

  @override
  State<MotionPreview> createState() => _MotionPreviewState();
}

class _MotionPreviewState extends State<MotionPreview> {
  bool _fade = true;
  bool _slide = true;
  bool _pressed = false;
  int _page = 0;
  double _progress = 0.25;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Scaffold(
      backgroundColor: theme.colorScheme.surfaceContainerLowest,
      body: SafeArea(
        child: SingleChildScrollView(
          padding: EdgeInsets.all(kMetrics.s5),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text('Веяния', style: theme.textTheme.headlineSmall),
              SizedBox(height: kMetrics.s2),
              Text(
                  'Демо системы motion.dart: к навигации окна не подключено.',
                  style: theme.textTheme.bodySmall),
              SizedBox(height: kMetrics.s5),
              _Section(
                title: 'MotionFade',
                children: <Widget>[
                  MotionFade(
                    visible: _fade,
                    child: const _Box(child: Text('Затухание без сдвига')),
                  ),
                  OutlinedButton(
                    onPressed: () => setState(() => _fade = !_fade),
                    child: Text(_fade ? 'Скрыть' : 'Показать'),
                  ),
                ],
              ),
              _Section(
                title: 'MotionScale',
                children: <Widget>[
                  MotionScale(
                    pressed: _pressed,
                    child: GestureDetector(
                      onTapDown: (_) => setState(() => _pressed = true),
                      onTapUp: (_) => setState(() => _pressed = false),
                      onTapCancel: () => setState(() => _pressed = false),
                      child: const _Box(child: Text('Нажми и удержи')),
                    ),
                  ),
                ],
              ),
              _Section(
                title: 'MotionSlide',
                children: <Widget>[
                  MotionSlide(
                    visible: _slide,
                    child: const _Box(child: Text('Панель входит на место')),
                  ),
                  OutlinedButton(
                    onPressed: () => setState(() => _slide = !_slide),
                    child: Text(_slide ? 'Убрать' : 'Вернуть'),
                  ),
                ],
              ),
              _Section(
                title: 'MotionSwitcher',
                children: <Widget>[
                  MotionSwitcher(
                    index: _page,
                    children: const <Widget>[
                      _CounterPage(label: 'Вкладка A'),
                      _CounterPage(label: 'Вкладка B'),
                    ],
                  ),
                  Row(
                    mainAxisSize: MainAxisSize.min,
                    children: <Widget>[
                      OutlinedButton(
                        onPressed: () => setState(() => _page = 0),
                        child: const Text('A'),
                      ),
                      SizedBox(width: kMetrics.s2),
                      OutlinedButton(
                        onPressed: () => setState(() => _page = 1),
                        child: const Text('B'),
                      ),
                    ],
                  ),
                  Text('Счётчик вкладки живёт при переключении.',
                      style: theme.textTheme.bodySmall),
                ],
              ),
              _Section(
                title: 'MotionProgress',
                children: <Widget>[
                  SizedBox(
                    width: kMetrics.tileMin,
                    child: MotionProgress(
                      value: _progress,
                      semanticLabel: 'Демо-прогресс',
                    ),
                  ),
                  Row(
                    mainAxisSize: MainAxisSize.min,
                    children: <Widget>[
                      OutlinedButton(
                        onPressed: () => setState(() => _progress =
                            (_progress + 0.2).clamp(0.0, 1.0).toDouble()),
                        child: const Text('+ 20 %'),
                      ),
                      SizedBox(width: kMetrics.s3),
                      Text('${(_progress * 100).round()} %'),
                    ],
                  ),
                  Text('Полоса не идёт назад: уменьшение значения не откатывает её.',
                      style: theme.textTheme.bodySmall),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Секция галереи: заголовок и ряд примеров.
class _Section extends StatelessWidget {
  const _Section({required this.title, required this.children});

  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Padding(
      padding: EdgeInsets.only(bottom: kMetrics.s5),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(title, style: theme.textTheme.titleMedium),
          SizedBox(height: kMetrics.s3),
          Wrap(
            spacing: kMetrics.s4,
            runSpacing: kMetrics.s4,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: children,
          ),
        ],
      ),
    );
  }
}

/// Плитка примера: поверхность темы с границей - тень не несёт смысл одна.
class _Box extends StatelessWidget {
  const _Box({required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Container(
      padding: EdgeInsets.symmetric(
          horizontal: kMetrics.s4, vertical: kMetrics.s3),
      decoration: BoxDecoration(
        color: theme.colorScheme.surface,
        border: Border.all(color: theme.colorScheme.outlineVariant),
        borderRadius: BorderRadius.circular(kMetrics.r3),
      ),
      child: DefaultTextStyle.merge(
        style: theme.textTheme.bodyMedium,
        child: child,
      ),
    );
  }
}

/// Вкладка со счётчиком: проверяет, что MotionSwitcher сохраняет State.
class _CounterPage extends StatefulWidget {
  const _CounterPage({required this.label});

  final String label;

  @override
  State<_CounterPage> createState() => _CounterPageState();
}

class _CounterPageState extends State<_CounterPage> {
  int _count = 0;

  @override
  Widget build(BuildContext context) {
    return _Box(
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Text('${widget.label}: $_count'),
          SizedBox(width: kMetrics.s3),
          TextButton(
            onPressed: () => setState(() => _count++),
            child: const Text('+1'),
          ),
        ],
      ),
    );
  }
}
