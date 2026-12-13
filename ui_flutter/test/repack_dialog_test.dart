import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/repack_dialog.dart';

import 'fake_facade.dart';
import 'harness.dart';

/// Открыть диалог переупаковки из меню «⋯» toolbar.
Future<void> openRepack(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('library-menu')));
  await tester.pump();
  await tester.tap(find.text(kRepackToolbarLabel));
  await pumpFrames(tester);
}

FakeFacade facadeWith({Map<String, Object?>? state, String? previewRefusal,
    String? startRefusal, List<String>? scopes}) {
  return FakeFacade(
    total: 1,
    scopes: scopes ?? kFakeBulkScopes,
    pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0)],
    ],
    repackState: state,
    repackPreviewRefusal: previewRefusal,
    repackRefusal: startRefusal,
  );
}

void main() {
  testWidgets('превью уходит формой {scope}, старт - той же; ход из poll, '
      'остановка снимает прогон', (tester) async {
    final facade = facadeWith();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openRepack(tester);

    expect(find.text(kRepackTitle), findsOneWidget);
    expect(facade.diskRequests.first['name'], 'repack_preview');
    expect(facade.diskRequests.first['request'], <String, Object?>{
      'scope': <String, Object?>{'type': 'pool'},
    }, reason: 'тело превью не канонное repackRequest (app.js:2542-2546)');
    expect(find.text(kRepackFactRename), findsOneWidget);

    await tester.tap(find.text('${kRepackStartPrefix}2)'));
    await pumpFrames(tester);
    final Map<String, Object?> start = facade.diskRequests
        .lastWhere((Map<String, Object?> e) => e['name'] == 'repack_start');
    expect(start['request'], <String, Object?>{
      'scope': <String, Object?>{'type': 'pool'},
    }, reason: 'старт отправлен другой формой, чем превью (канон repackRequest)');
    expect(find.textContaining('0 / 2'), findsOneWidget,
        reason: 'ход не читается из poll поля repack (app.js:2574-2576)');

    await tester.tap(find.text(kRepackStop));
    await pumpFrames(tester);
    expect(facade.diskRequests.any((Map<String, Object?> e) =>
        e['name'] == 'repack_stop'), isTrue);
    expect(find.textContaining('Остановлено: переупаковка'), findsOneWidget,
        reason: 'итог остановки не показан текстом сервера');
  });

  testWidgets('выделение сильнее области: тело {ids: [...]}', (tester) async {
    final facade = facadeWith();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await tester.tap(find.descendant(
        of: find.byType(ListView), matching: find.byType(Checkbox)).first);
    await pumpFrames(tester);
    await openRepack(tester);

    expect(facade.diskRequests.first['request'],
        <String, Object?>{'ids': <int>[0]});
  });

  testWidgets('отказ превью назван и не выдан за пустое превью', (tester) async {
    final facade = facadeWith(previewRefusal: 'мок: отказ превью');
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openRepack(tester);

    expect(find.text('мок: отказ превью'), findsOneWidget);
    expect(find.text(kRepackFactRename), findsNothing,
        reason: 'отказ показан фактами пустого превью');
  });

  testWidgets('отказ старта назван, диалог и превью остаются', (tester) async {
    final facade = facadeWith(startRefusal: 'Нечего переупаковывать: мок');
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openRepack(tester);

    await tester.tap(find.text('${kRepackStartPrefix}2)'));
    await pumpFrames(tester);

    expect(find.text('Нечего переупаковывать: мок'), findsOneWidget);
    expect(find.text(kRepackFactRename), findsOneWidget,
        reason: 'отказ старта сбросил превью');
  });

  testWidgets('без права sources старт назван текстом и не отправлен',
      (tester) async {
    final facade = facadeWith(scopes: kFakeScopes);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openRepack(tester);

    await tester.tap(find.text('${kRepackStartPrefix}2)'));
    await pumpFrames(tester);

    expect(find.text('право не выдано сервером'), findsOneWidget);
    expect(facade.diskRequests.any((Map<String, Object?> e) =>
        e['name'] == 'repack_start'), isFalse,
        reason: 'цель отправлена без подписанного права (app/http/scopes.py)');
  });

  testWidgets('ход не прочитан: подпись называет источник, а не пустой ход',
      (tester) async {
    final facade = facadeWith();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await openRepack(tester);

    expect(find.text(kRepackPendingState), findsOneWidget);
  });
}
