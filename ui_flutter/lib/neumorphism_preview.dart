/// Демо-галерея кита неоморфизма (neumorphism.dart): все состояния на одном
/// экране. В навигацию окна не подключена - app.dart/tabs.dart не трогаются,
/// экран запускается тестом или стендом сам по себе.
library;

import 'package:flutter/material.dart';

import 'neumorphism.dart';
import 'theme.dart';

/// Галерея состояний кита: поверхности, кнопки, карточка, переключатель и ход.
class NeumorphismPreview extends StatefulWidget {
  const NeumorphismPreview({super.key});

  @override
  State<NeumorphismPreview> createState() => _NeumorphismPreviewState();
}

class _NeumorphismPreviewState extends State<NeumorphismPreview> {
  bool _switchOn = true;
  bool _buttonEnabled = true;
  double _progress = 0.4;
  bool _chipSelected = true;
  int _tabIndex = 0;
  final TextEditingController _text = TextEditingController();

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _openDialog() => showDialog<void>(
        context: context,
        builder: (BuildContext context) => NeumorphicDialog(
          title: 'Демо-диалог',
          onClose: () => Navigator.of(context).pop(),
          actions: <Widget>[
            NeumorphicButton(
              onPressed: () => Navigator.of(context).pop(),
              label: 'Закрыть',
            ),
          ],
          child: Text(
              'Тело диалога плоское: неоморфизм живёт на его плоскости, а не на подложке.',
              style: Theme.of(context).textTheme.bodyMedium),
        ),
      );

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
              Text('Неоморфизм', style: theme.textTheme.headlineSmall),
              SizedBox(height: kMetrics.s2),
              Text(
                  'Прототип кита: галерея состояний, к навигации окна не подключён.',
                  style: theme.textTheme.bodySmall),
              SizedBox(height: kMetrics.s5),
              _Section(
                title: 'Поверхности',
                children: <Widget>[
                  NeumorphicSurface(
                    padding: EdgeInsets.all(kMetrics.s4),
                    child: Text('raised', style: theme.textTheme.bodyMedium),
                  ),
                  NeumorphicSurface(
                    depth: NeumorphicDepth.inset,
                    padding: EdgeInsets.all(kMetrics.s4),
                    child: Text('inset', style: theme.textTheme.bodyMedium),
                  ),
                  NeumorphicSurface(
                    depth: NeumorphicDepth.pressed,
                    padding: EdgeInsets.all(kMetrics.s4),
                    child: Text('pressed', style: theme.textTheme.bodyMedium),
                  ),
                ],
              ),
              _Section(
                title: 'Кнопки',
                children: <Widget>[
                  NeumorphicButton(
                    onPressed: () =>
                        setState(() => _buttonEnabled = !_buttonEnabled),
                    label: _buttonEnabled ? 'Выключить' : 'Включить',
                  ),
                  NeumorphicButton(
                    onPressed: () {},
                    icon: Icons.add,
                    label: 'Добавить',
                  ),
                  const NeumorphicButton(
                    onPressed: null,
                    label: 'Недоступна',
                  ),
                ],
              ),
              _Section(
                title: 'Иконка-кнопка и чипс',
                children: <Widget>[
                  NeumorphicIconButton(
                    icon: Icons.add,
                    label: 'Добавить',
                    onTap: () {},
                  ),
                  const NeumorphicIconButton(
                    icon: Icons.delete_outline,
                    label: 'Удалить',
                    enabled: false,
                  ),
                  NeumorphicChip(
                    label: 'Фильтр',
                    selected: _chipSelected,
                    onTap: () =>
                        setState(() => _chipSelected = !_chipSelected),
                  ),
                  NeumorphicChip(
                    label: 'С крестиком',
                    onTap: () {},
                    onDeleted: () {},
                    deleteLabel: 'Убрать фильтр',
                  ),
                  const NeumorphicChip(label: 'Недоступен', enabled: false),
                ],
              ),
              _Section(
                title: 'Поле ввода',
                children: <Widget>[
                  SizedBox(
                    width: kMetrics.tileMin,
                    child: NeumorphicTextField(
                      controller: _text,
                      label: 'Поиск',
                      hint: 'Подпись не заменяется хинтом',
                      semanticLabel: 'Демо-поле поиска',
                    ),
                  ),
                  SizedBox(
                    width: kMetrics.tileMin,
                    child: const NeumorphicTextField(
                      label: 'Недоступное',
                      hint: 'Поле выключено',
                      enabled: false,
                    ),
                  ),
                  SizedBox(
                    width: kMetrics.tileMin,
                    child: const NeumorphicTextField(
                      label: 'С ошибкой',
                      errorText: 'Значение не подходит',
                    ),
                  ),
                ],
              ),
              _Section(
                title: 'Табы',
                children: <Widget>[
                  NeumorphicSegmented(
                    labels: <String>[
                      'Библиотека',
                      'Синхронизация',
                      'Очередь',
                    ],
                    selectedIndex: _tabIndex,
                    onChanged: (int index) =>
                        setState(() => _tabIndex = index),
                    semanticLabel: 'Разделы окна',
                  ),
                  NeumorphicTab(
                    label: 'Отдельный таб',
                    selected: true,
                    onTap: () {},
                  ),
                ],
              ),
              _Section(
                title: 'Диалог',
                children: <Widget>[
                  NeumorphicButton(
                    onPressed: _openDialog,
                    label: 'Открыть диалог',
                  ),
                ],
              ),
              _Section(
                title: 'Карточка',
                children: <Widget>[
                  NeumorphicCard(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text('Карточка', style: theme.textTheme.titleMedium),
                        SizedBox(height: kMetrics.s2),
                        Text(
                            'Текст на поверхности читается: тени лежат под содержимым.',
                            style: theme.textTheme.bodySmall),
                      ],
                    ),
                  ),
                ],
              ),
              _Section(
                title: 'Переключатель и ход',
                children: <Widget>[
                  NeumorphicSwitch(
                    value: _switchOn,
                    onChanged: (bool on) => setState(() => _switchOn = on),
                    semanticLabel: 'Демо-переключатель',
                  ),
                  NeumorphicButton(
                    onPressed: () => setState(
                        () => _progress = _progress >= 1 ? 0 : _progress + 0.2),
                    label: 'Шаг хода',
                  ),
                  SizedBox(
                    width: kMetrics.tileMin,
                    child: NeumorphicProgress(
                      value: _progress,
                      semanticLabel: 'Демо-прогресс',
                    ),
                  ),
                  SizedBox(
                    width: kMetrics.tileMin,
                    child: const NeumorphicProgress(
                      value: 0.3,
                      semanticLabel: 'Демо-ошибка',
                      errorText: 'Не удалось прочитать источник',
                    ),
                  ),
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
            children: children,
          ),
        ],
      ),
    );
  }
}
