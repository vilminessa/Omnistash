/// Панель SAS (W3c шаг 2): форматы канона app/mesh/sas.py, иконки - по
/// байтовым индексам через CustomPainter, два решения человека.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/sas_panel.dart';

Future<void> pump(WidgetTester tester, Widget child) async {
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(body: SingleChildScrollView(child: child)),
  ));
}

List<int> paintedIndexes(WidgetTester tester) {
  return tester
      .widgetList<CustomPaint>(find.byType(CustomPaint))
      .map((CustomPaint paint) => paint.painter)
      .whereType<SasIconPainter>()
      .map((SasIconPainter painter) => painter.index)
      .toList();
}

void main() {
  testWidgets('слова и эмодзи - чипсами, цифры - строкой', (tester) async {
    await pump(tester, const SasShow(result: <String, Object?>{
      'method': 'words',
      'shown': <String>['дом', 'река', 'сок'],
    }));
    expect(find.byKey(const ValueKey<String>('sas-words')), findsOneWidget);
    expect(find.byType(Chip), findsNWidgets(3));

    await pump(tester, const SasShow(result: <String, Object?>{
      'method': 'emoji',
      'shown': <String>['🍎', '🍌'],
    }));
    expect(find.byKey(const ValueKey<String>('sas-emoji')), findsOneWidget);
    expect(find.text('🍎'), findsOneWidget);

    await pump(tester, const SasShow(result: <String, Object?>{
      'method': 'digits',
      'shown': '01234567',
    }));
    expect(find.byKey(const ValueKey<String>('sas-digits')), findsOneWidget);
    expect(find.text('01234567'), findsOneWidget);
  });

  testWidgets('иконки рисуются по индексам, а не SVG-строками',
      (tester) async {
    await pump(tester, const SasShow(result: <String, Object?>{
      'method': 'icons',
      'shown': <String>['<svg/>', '<svg/>'],
      'shown_indexes': <int>[0, 9, 63],
    }));
    expect(paintedIndexes(tester), <int>[0, 9, 63],
        reason: 'форма и цвет иконки берутся из индекса (index % 8, index ~/ 8)');
    // 0 - круг красного, 9 - квадрат оранжевого, 63 - кольцо коричневого.
    expect(kSasIconShapes[0], 'circle');
    expect(kSasIconShapes[9 % 8], 'square');
    expect(kSasIconColors[63 ~/ 8], 0xFF8D6E63);
  });

  testWidgets('индексов нет - названо, а не пустой экран', (tester) async {
    await pump(tester, const SasShow(result: <String, Object?>{
      'method': 'icons', 'shown': <String>[],
    }));
    expect(find.textContaining('индексы не получены'), findsOneWidget);
  });

  testWidgets('два решения человека: подтвердить или отменить',
      (tester) async {
    int confirmed = 0;
    int cancelled = 0;
    await pump(tester, SasPanel(
      result: const <String, Object?>{
        'method': 'words', 'shown': <String>['дом'], 'fingerprint': 'ab12 cd34',
      },
      error: '', notice: '', busy: false,
      onConfirm: () => confirmed++,
      onCancel: () => cancelled++,
    ));
    expect(find.textContaining('Ваша сверка «12 слов»'), findsOneWidget);
    expect(find.textContaining('ab12 cd34'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey<String>('sas-confirm')));
    await tester.tap(find.byKey(const ValueKey<String>('sas-cancel')));
    expect(confirmed, 1);
    expect(cancelled, 1);
  });

  testWidgets('без показа кнопок решений нет, отказ и заметка названы текстом',
      (tester) async {
    await pump(tester, const SasPanel(
      result: null, error: 'SAS не начался: адрес умер',
      notice: kSasCancelled, busy: false, onConfirm: _noop, onCancel: _noop,
    ));
    expect(find.byKey(const ValueKey<String>('sas-confirm')), findsNothing);
    expect(find.text('SAS не начался: адрес умер'), findsOneWidget);
    expect(find.text(kSasCancelled), findsOneWidget);
  });
}

void _noop() {}
