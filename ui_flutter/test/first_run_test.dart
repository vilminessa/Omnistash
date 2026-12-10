/// Первый запуск окна (W6): глобальный диалог правил (LEG-1) и оверлей
/// первого хранилища.
///
/// Что сверяет тест (через OmnistashApp и FakeFacade - проводка пишется):
///   * правила спрашиваются по legal_state (aup_accepted_at пуст), галка
///     обязательна, «Принять» до неё неактивна; принятие шлёт legal_accept
///     {aup, first_send} под правом queue и больше не повторяется;
///   * отказ (Escape/«Отклонить») ничего не пишет и назван текстом;
///   * без права queue принятие не отправляется, причина названа;
///   * оверлей «Где хранить видео?» показывается только на прочитанный
///     пустой storages_list; «Настроить позже» скрывает его на сессию;
///     «Добавить папку» шлёт storage_add {path}, пустой путь назван до
///     запроса, отказ сервера показан в оверлее, а не проглочен;
///   * без права read список не читается и оверлей не выдумывается.

library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/first_run.dart';
import 'package:omnistash_ui/library_view.dart' show kPollIntervalMs;
import 'package:omnistash_ui/storages_card.dart' show kAlreadyAdded, kStoragePathNone;

import 'fake_facade.dart';

Future<void> _pump(WidgetTester tester) async {
  // Библиотека опрашивает poll каждые kPollIntervalMs; переход табов и
  // диалогов анимируется - кадры фиксированные, pumpAndSettle с таймером
  // не завершится.
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 300));
  await tester.pump(const Duration(milliseconds: kPollIntervalMs));
}

Future<void> _openAup(WidgetTester tester, FakeFacade facade) async {
  await tester.pumpWidget(OmnistashApp(facade: facade));
  await _pump(tester);
  expect(find.text(kAupTitle), findsOneWidget,
      reason: 'правила не спрошены при первом открытии (Legal-1)');
}

Future<void> _accept(WidgetTester tester) async {
  final FilledButton accept = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, kAupAccept));
  expect(accept.onPressed, isNull,
      reason: '«Принять» активна до галки - согласие принялось бы без человека (§3.8)');
  await tester.tap(find.byKey(const ValueKey<String>('aup-check')));
  await tester.pump();
  await tester.tap(find.text(kAupAccept));
  await _pump(tester);
}

void main() {
  testWidgets('правила: галка обязательна, принятие шлёт legal_accept и не повторяется',
      (tester) async {
    final facade = FakeFacade(aupAcceptedAt: '');
    await _openAup(tester, facade);

    await _accept(tester);

    expect(facade.legalRequests, hasLength(1));
    expect(facade.legalRequests.single['name'], 'legal_accept');
    expect(facade.legalRequests.single['request'],
        <String, Object?>{'aup': true, 'first_send': true},
        reason: 'принятие не той проводки, что канон boot (aup + first_send)');
    expect(find.text(kAupTitle), findsNothing, reason: 'диалог не закрылся');
    expect(find.text(kAupAccepted), findsOneWidget,
        reason: 'успех не назван текстом канона');
    // Повтор не спрашивается: следующий тик не поднимает диалог снова.
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));
    expect(find.text(kAupTitle), findsNothing,
        reason: 'диалог правил повторно спрашивается после принятия');
  });

  testWidgets('отказ: Escape ничего не пишет и назван текстом', (tester) async {
    final facade = FakeFacade(aupAcceptedAt: '');
    await _openAup(tester, facade);

    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await _pump(tester);

    expect(facade.legalRequests, isEmpty,
        reason: 'отказ записал согласие - Escape принял правила');
    expect(find.text(kAupTitle), findsNothing);
    expect(find.text(kAupDenied), findsOneWidget,
        reason: 'отказ не назван - выглядел бы принятием');
  });

  testWidgets('правила: клик мимо окна не закрывает диалог', (tester) async {
    final facade = FakeFacade(aupAcceptedAt: '');
    await _openAup(tester, facade);

    // Барьер не закрывает диалог (канон legalDialog): мимо окна ничего не
    // решается, и согласие не может «пропасть» кликом.
    await tester.tapAt(const Offset(5, 5));
    await _pump(tester);

    expect(find.text(kAupTitle), findsOneWidget,
        reason: 'клик мимо окна закрыл диалог правил');
    expect(facade.legalRequests, isEmpty);
  });

  testWidgets('ответ правил гаснет по сроку тоста, а не живёт вечно',
      (tester) async {
    final facade = FakeFacade(aupAcceptedAt: '');
    await _openAup(tester, facade);

    await _accept(tester);
    expect(find.text(kAupAccepted), findsOneWidget);
    await tester.pump(const Duration(milliseconds: kLegalNoticeMs + 100));
    expect(find.text(kAupAccepted), findsNothing,
        reason: 'ответ правил остался над табами навсегда');
  });

  testWidgets('кнопка «Отклонить» - тоже отказ без записи', (tester) async {
    final facade = FakeFacade(aupAcceptedAt: '');
    await _openAup(tester, facade);

    await tester.tap(find.text(kAupDecline));
    await _pump(tester);

    expect(facade.legalRequests, isEmpty);
    expect(find.text(kAupDenied), findsOneWidget);
  });

  testWidgets('без права queue принятие не отправляется, причина названа',
      (tester) async {
    final facade = FakeFacade(aupAcceptedAt: '', scopes: const <String>['read']);
    await _openAup(tester, facade);

    await _accept(tester);

    expect(facade.legalRequests, isEmpty,
        reason: 'legal_accept ушёл без подписанного права queue (§4)');
    expect(find.text(kScopeDeniedText), findsOneWidget,
        reason: 'отказ по праву не назван текстом i18n');
  });

  testWidgets('принятые правила не спрашиваются', (tester) async {
    final facade = FakeFacade(); // aup_accepted_at подмены не пуст
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(find.text(kAupTitle), findsNothing);
  });

  testWidgets('хранилище: оверлей первого запуска, «Настроить позже» скрывает на сессию',
      (tester) async {
    final facade = FakeFacade(storages: const <Map<String, Object?>>[]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(find.text(kWizardTitle), findsOneWidget,
        reason: 'пустой список хранилищ не спросил, где хранить видео');
    await tester.tap(find.text(kWizardLater));
    await _pump(tester);
    expect(find.text(kWizardTitle), findsNothing);
    // Следующий тик не возвращает оверлей: решение «позже» - на сессию.
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));
    expect(find.text(kWizardTitle), findsNothing,
        reason: 'оверлей вернулся после «Настроить позже»');
  });

  testWidgets('хранилище: добавление папки проводкой storage_add {path}',
      (tester) async {
    final facade = FakeFacade(
        scopes: kFakeBulkScopes, storages: const <Map<String, Object?>>[]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    await tester.enterText(
        find.byKey(const ValueKey<String>('wizard-path')), r'D:\Видео');
    await tester.tap(find.text(kWizardAdd));
    await _pump(tester);

    expect(facade.storageRequests.single,
        <String, Object?>{'path': r'D:\Видео'},
        reason: 'добавление папки не той проводки, что канон (storage_add {path})');
    expect(find.text(kWizardTitle), findsNothing,
        reason: 'оверлей не закрылся после добавления хранилища');
  });

  testWidgets('хранилище: пустой путь назван до запроса',
      (tester) async {
    final facade = FakeFacade(storages: const <Map<String, Object?>>[]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    await tester.tap(find.text(kWizardAdd));
    await tester.pump();

    expect(find.text(kStoragePathNone), findsOneWidget,
        reason: 'пустой путь не назван - сервер получил бы пустую строку');
    expect(facade.storageRequests, isEmpty);
  });

  testWidgets('хранилище: отказ сервера назван в оверлее, оверлей остаётся',
      (tester) async {
    final facade = FakeFacade(
      scopes: kFakeBulkScopes,
      storages: const <Map<String, Object?>>[],
      storageWriteRefusal: 'нет права sources',
    );
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    await tester.enterText(
        find.byKey(const ValueKey<String>('wizard-path')), r'D:\Видео');
    await tester.tap(find.text(kWizardAdd));
    await _pump(tester);

    expect(find.text('нет права sources'), findsOneWidget,
        reason: 'отказ storage_add не назван - добавление выглядело успешным');
    expect(find.text(kWizardTitle), findsOneWidget,
        reason: 'оверлей закрылся вопреки отказу');
  });

  testWidgets('отказ чтения хранилищ не выдан за пустой список',
      (tester) async {
    final facade = FakeFacade(
      storagesRefusal: 'база не открыта - хранилища не читаются',
    );
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(find.text(kWizardTitle), findsNothing,
        reason: 'отказ чтения выдан пустым списком - оверлей выдуман (§8)');
    expect(find.text('база не открыта - хранилища не читаются'), findsOneWidget,
        reason: 'отказ сервера внутри 200 проглочен - причина не названа');
  });

  testWidgets('хранилище: ответ без поля storages не выдан за пустой',
      (tester) async {
    final facade = FakeFacade(storagesUnread: true);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(find.text(kWizardTitle), findsNothing,
        reason: 'непрочитанный список поднял оверлей - нет данных ≠ пусто (§8)');
  });

  testWidgets('хранилище: Escape закрывает оверлей как «Настроить позже»',
      (tester) async {
    final facade = FakeFacade(storages: const <Map<String, Object?>>[]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);
    expect(find.text(kWizardTitle), findsOneWidget);

    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await _pump(tester);

    expect(find.text(kWizardTitle), findsNothing);
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));
    expect(find.text(kWizardTitle), findsNothing,
        reason: 'оверлей вернулся после Escape - отказ не на сессию');
  });

  testWidgets('хранилище: пока добавление идёт, «Добавить папку» неактивна',
      (tester) async {
    final facade = FakeFacade(
        scopes: kFakeBulkScopes,
        storages: const <Map<String, Object?>>[],
        storageAddPending: true);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    await tester.enterText(
        find.byKey(const ValueKey<String>('wizard-path')), r'D:\Видео');
    await tester.tap(find.text(kWizardAdd));
    await tester.pump();

    final FilledButton add = tester.widget<FilledButton>(
        find.widgetWithText(FilledButton, kWizardAdd));
    expect(add.onPressed, isNull,
        reason: 'вторая цель ушла бы, пока первая не ответила');
    expect(find.text(kWizardTitle), findsOneWidget);

    facade.storageAddCompleter!.complete(<String, Object?>{
      'ok': true,
      'storage': <String, Object?>{'id': 'st_new', 'label': 'Видео'},
    });
    await _pump(tester);
    expect(find.text(kWizardTitle), findsNothing,
        reason: 'оверлей не закрылся после ответа сервера');
  });

  testWidgets('хранилище: hint сервера - названный отказ, оверлей остаётся',
      (tester) async {
    final facade = FakeFacade(
        scopes: kFakeBulkScopes,
        storages: const <Map<String, Object?>>[],
        addHint: 'detached');
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    await tester.enterText(
        find.byKey(const ValueKey<String>('wizard-path')), r'D:\Видео');
    await tester.tap(find.text(kWizardAdd));
    await _pump(tester);

    expect(find.textContaining('Вернуть её?'), findsOneWidget,
        reason: 'hint отвязанной папки проглочен - добавление выглядело успешным');
    expect(find.text(kWizardTitle), findsOneWidget,
        reason: 'оверлей закрылся, хотя папка не добавлена');
  });

  testWidgets('хранилище: hint «уже добавлено» назван, оверлей остаётся',
      (tester) async {
    final facade = FakeFacade(
        scopes: kFakeBulkScopes,
        storages: const <Map<String, Object?>>[],
        addHint: 'already');
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    await tester.enterText(
        find.byKey(const ValueKey<String>('wizard-path')), r'D:\Видео');
    await tester.tap(find.text(kWizardAdd));
    await _pump(tester);

    expect(find.text(kAlreadyAdded), findsOneWidget,
        reason: 'hint already проглочен - добавление выглядело успешным');
    expect(find.text(kWizardTitle), findsOneWidget);
  });

  testWidgets('права не прочитаны - оверлей хранилища не выдуман',
      (tester) async {
    final facade = FakeFacade(
      accessRefusal: kUnpairedText,
      storages: const <Map<String, Object?>>[],
    );
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await _pump(tester);

    expect(find.text(kWizardTitle), findsNothing,
        reason: 'без прочитанных прав список выдан за пустой - оверлей выдуман (§4, §8)');
  });
}
