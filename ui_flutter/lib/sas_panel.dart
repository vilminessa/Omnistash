/// SAS-сверка (W3c шаг 2): тот же канон, что `trust-sas` в ui_src/app.js и
/// `app/mesh/sas.py`. Человек сверяет показ ГОЛОСОМ с собеседником и только
/// потом подтверждает: устройство становится verified по его решению, а не
/// по факту открытого канала.
///
/// Формат выбирает инициатор (words/emoji/icons/digits). Иконки Flutter
/// рисует сам по байтовым индексам 0..63 из ответа (`shown_indexes`):
/// форма = index % 8, цвет = index // 8 - ровно как sas._ICON_SHAPES и
/// _ICON_COLORS в Python. Списки ниже сверяет зеркальный страж
/// (tools/check_flutter_mirror.py), поэтому расхождение ловится тестом.
library;

import 'package:flutter/material.dart';

import 'theme.dart';
import 'i18n.dart';

/// Форматы сверки (app/mesh/sas.py: METHODS).
const List<String> kSasMethods = <String>['words', 'emoji', 'icons', 'digits'];

/// Подписи форматов (app/mesh/sas.py: METHOD_LABELS).
const Map<String, String> kSasMethodLabels = <String, String>{
  'words': '12 слов',
  'emoji': 'эмодзи',
  'icons': 'иконки',
  'digits': 'цифры',
};

/// Формы пиктограмм по индексу (app/mesh/sas.py: _ICON_SHAPES).
const List<String> kSasIconShapes = <String>[
  'circle', 'square', 'triangle', 'star',
  'hexagon', 'diamond', 'cross', 'ring',
];

/// Цвета пиктограмм по старшей части индекса (app/mesh/sas.py: _ICON_COLORS,
/// те же hex-значения в ARGB).
const List<int> kSasIconColors = <int>[
  0xFFE5484D, 0xFFF76B15, 0xFFFFC53D, 0xFF46A758,
  0xFF12A594, 0xFF0091FF, 0xFF8E4EC6, 0xFF8D6E63,
];

/// Заголовок панели сверки (канон app.js:7505-7508, части без значений).
const String kSasTitlePrefix = 'Ваша сверка «';
const String kSasTitleMiddle = '» - сверьте ГОЛОСОМ с собеседником '
    '(его сверка - на его устройстве):';
const String kSasQuestion = 'Совпали?';
const String kSasConfirmPrefix = 'Совпало - подтвердить ';
const String kSasConfirmButton = 'Совпало';
const String kSasCancelButton = 'Не совпало';
const String kSasCancelled = 'Сверка отменена - устройство не подтверждено';
const String kSasConfirmed = 'Устройство подтверждено сверкой';
const String kSasNoAddr = 'Нет адреса устройства - сначала проверьте адрес';
const String kSasStartButton = 'Сверить…';
const String kSasBusy = 'Сверяю…';
const String kSasFormatLabel = 'Формат сверки';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get sasPanelTitlePrefix => AppI18n.text((l10n) => l10n.uiSasPanelTitlePrefix, kSasTitlePrefix);
  static String get sasPanelTitleMiddle => AppI18n.text((l10n) => l10n.uiSasPanelTitleMiddle, kSasTitleMiddle);
  static String get sasPanelQuestion => AppI18n.text((l10n) => l10n.uiSasPanelQuestion, kSasQuestion);
  static String get sasPanelConfirmPrefix => AppI18n.text((l10n) => l10n.uiSasPanelConfirmPrefix, kSasConfirmPrefix);
  static String get sasPanelConfirmButton => AppI18n.text((l10n) => l10n.uiSasPanelConfirmButton, kSasConfirmButton);
  static String get sasPanelCancelButton => AppI18n.text((l10n) => l10n.uiSasPanelCancelButton, kSasCancelButton);
}

/// Иконка по индексу 0..63 (та же геометрия 64x64, что sas.svg_icon).
class SasIconPainter extends CustomPainter {
  const SasIconPainter(this.index);

  final int index;

  @override
  void paint(Canvas canvas, Size size) {
    final int i = index & 0x3F;
    final Paint paint = Paint()..color = Color(kSasIconColors[(i ~/ 8) & 7]);
    canvas.save();
    canvas.scale(size.width / 64.0, size.height / 64.0);
    switch (kSasIconShapes[i % 8]) {
      case 'circle':
        canvas.drawCircle(const Offset(32, 32), 22, paint);
        break;
      case 'square':
        canvas.drawRRect(
            RRect.fromRectAndRadius(
                const Rect.fromLTWH(12, 12, 40, 40), const Radius.circular(6)),
            paint);
        break;
      case 'triangle':
        canvas.drawPath(_polygon(<double>[32, 10, 54, 52, 10, 52]), paint);
        break;
      case 'star':
        canvas.drawPath(_polygon(<double>[
          32, 8, 39, 26, 58, 26, 43, 37, 49, 56,
          32, 45, 15, 56, 21, 37, 6, 26, 25, 26,
        ]), paint);
        break;
      case 'hexagon':
        canvas.drawPath(_polygon(<double>[
          32, 8, 52, 20, 52, 44, 32, 56, 12, 44, 12, 20,
        ]), paint);
        break;
      case 'diamond':
        canvas.drawPath(_polygon(<double>[32, 8, 56, 32, 32, 56, 8, 32]), paint);
        break;
      case 'cross':
        canvas.drawPath(
            Path()
              ..moveTo(20, 8)..lineTo(44, 8)..lineTo(44, 20)..lineTo(56, 20)
              ..lineTo(56, 44)..lineTo(44, 44)..lineTo(44, 56)..lineTo(20, 56)
              ..lineTo(20, 44)..lineTo(8, 44)..lineTo(8, 20)..lineTo(20, 20)
              ..close(),
            paint);
        break;
      default: // ring: внешний круг минус внутренний (fill-rule evenodd)
        canvas.drawPath(
            Path()
              ..fillType = PathFillType.evenOdd
              ..addOval(Rect.fromCircle(center: const Offset(32, 32), radius: 24))
              ..addOval(Rect.fromCircle(center: const Offset(32, 32), radius: 12)),
            paint);
    }
    canvas.restore();
  }

  static Path _polygon(List<double> points) {
    final Path path = Path()..moveTo(points[0], points[1]);
    for (int i = 2; i + 1 < points.length; i += 2) {
      path.lineTo(points[i], points[i + 1]);
    }
    return path..close();
  }

  @override
  bool shouldRepaint(SasIconPainter oldDelegate) => oldDelegate.index != index;
}

/// Восемь пиктограмм по индексам (0..63) - сетка фиксированного размера.
class SasIconGrid extends StatelessWidget {
  const SasIconGrid({super.key, required this.indexes, this.size = 32});

  final List<int> indexes;
  final double size;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: kMetrics.s2,
      runSpacing: kMetrics.s2,
      children: <Widget>[
        for (final int index in indexes)
          CustomPaint(
            key: ValueKey<String>('sas-icon-$index'),
            size: Size.square(size),
            painter: SasIconPainter(index),
          ),
      ],
    );
  }
}

/// Показ сверки выбранного формата: слова и эмодзи - чипсами, цифры -
/// моноширинной строкой, иконки - рисованные по индексам.
class SasShow extends StatelessWidget {
  const SasShow({super.key, required this.result});

  final Map<String, Object?> result;

  @override
  Widget build(BuildContext context) {
    final String method = '${result['method'] ?? 'words'}';
    final Object? shown = result['shown'];
    if (method == 'icons') {
      final Object? raw = result['shown_indexes'];
      final List<int> indexes = raw is List
          ? raw.whereType<int>().toList()
          : const <int>[];
      if (indexes.isEmpty) {
        return Text('${kSasMethodLabels['icons']}: индексы не получены',
            style: Theme.of(context).textTheme.bodySmall);
      }
      return SasIconGrid(key: const ValueKey<String>('sas-icons'),
          indexes: indexes);
    }
    if (method == 'digits') {
      return Text('${shown ?? ''}',
          key: const ValueKey<String>('sas-digits'),
          style: Theme.of(context).textTheme.headlineSmall
              ?.copyWith(fontFeatures: const <FontFeature>[
                FontFeature.tabularFigures(),
              ]));
    }
    final List<String> parts = shown is List
        ? shown.map((Object? item) => '$item').toList()
        : <String>['$shown'];
    return Wrap(
      key: ValueKey<String>('sas-$method'),
      spacing: kMetrics.s2,
      runSpacing: kMetrics.s2,
      children: <Widget>[
        for (final String part in parts)
          Chip(label: Text(part)),
      ],
    );
  }
}

/// Панель под устройствами: показ сверки и два решения человека.
/// Ошибка бэкенка печатается его текстом (§8: молчания нет).
class SasPanel extends StatelessWidget {
  const SasPanel({
    super.key,
    required this.result,
    required this.error,
    required this.notice,
    required this.busy,
    required this.onConfirm,
    required this.onCancel,
  });

  final Map<String, Object?>? result;
  final String error;
  final String notice;
  final bool busy;
  final VoidCallback onConfirm;
  final VoidCallback onCancel;

  @override
  Widget build(BuildContext context) {
    final TextTheme text = Theme.of(context).textTheme;
    final List<Widget> parts = <Widget>[];
    if (notice.isNotEmpty) {
      parts.add(Semantics(liveRegion: true, label: notice,
          child: Text(notice, style: text.bodySmall)));
    }
    if (error.isNotEmpty) {
      parts.add(Semantics(liveRegion: true, label: error,
          child: Text(error, style: text.bodySmall)));
    }
    final Map<String, Object?>? shown = result;
    if (shown != null) {
      final String method = '${shown['method'] ?? 'words'}';
      parts.add(Text(
          '${_L10n.sasPanelTitlePrefix}${kSasMethodLabels[method] ?? method}${_L10n.sasPanelTitleMiddle}',
          style: text.titleSmall));
      parts.add(SasShow(result: shown));
      parts.add(Text('${_L10n.sasPanelQuestion} ${_L10n.sasPanelConfirmPrefix}'
          '${shown['fingerprint'] ?? ''}', style: text.bodySmall));
      parts.add(Wrap(
        spacing: kMetrics.s2,
        runSpacing: kMetrics.s2,
        children: <Widget>[
          FilledButton(
              key: const ValueKey<String>('sas-confirm'),
              onPressed: busy ? null : onConfirm,
              child: Text(_L10n.sasPanelConfirmButton)),
          OutlinedButton(
              key: const ValueKey<String>('sas-cancel'),
              onPressed: busy ? null : onCancel,
              child: Text(_L10n.sasPanelCancelButton)),
        ],
      ));
    }
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s3),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start,
          children: parts),
    );
  }
}
