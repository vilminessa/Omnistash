/// Виджет-тесты флоу добавления источника (W6): фазы A-D, отмена, гейт 18+
/// и отказы. Диалог открывается тем же путём, что из библиотеки
/// (`showAddSourceDialog`), фасад - подмена формы app/api/add.py.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/add_flow.dart';
import 'package:omnistash_ui/dialog_trap.dart';
import 'package:omnistash_ui/theme.dart';

import 'fake_facade.dart';
import 'harness.dart';

/// Открыть диалог добавления поверх подмены и дождаться первого снимка poll
/// (период полосы состояния снимается фиксированными кадрами, как везде).
Future<FakeOpener> openAddFlow(
  WidgetTester tester,
  FakeFacade facade, {
  Access? access,
}) async {
  final opener = FakeOpener();
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme('coolors'),
    home: Scaffold(
      body: Builder(
        builder: (BuildContext context) => TextButton(
          onPressed: () => showAddSourceDialog(
            context,
            facade: facade,
            access: access ?? Access(scopes: kFakeBulkScopes),
            opener: opener,
          ),
          child: const Text('открыть'),
        ),
      ),
    ),
  ));
  await tester.tap(find.text('открыть'));
  await pumpFrames(tester);
  return opener;
}

/// Ввести ссылку в поле формы.
Future<void> enterUrl(WidgetTester tester, String url) async {
  await tester.enterText(find.byType(TextField), url);
  await pumpFrames(tester);
}

/// Подмена с целью `mesh_request_video`: общий FakeFacade держит mesh-цели
/// карточки (по id), а запрос по ссылке из add-flow - своя цель; тест ловит
/// её проводку здесь, не трогая общий файл подмены.
class MeshFacade extends FakeFacade {
  final List<Map<String, Object?>> meshUrlRequests = <Map<String, Object?>>[];
  String? meshUrlRefusal;

  @override
  Future<Map<String, Object?>> call(String name, Object? arg) async {
    if (name == 'mesh_request_video') {
      meshUrlRequests.add(Map<String, Object?>.from(arg! as Map));
      if (meshUrlRefusal != null) {
        return <String, Object?>{'error': meshUrlRefusal!};
      }
      return <String, Object?>{'ok': true, 'remote_id': 'abc'};
    }
    return super.call(name, arg);
  }
}

void main() {
  testWidgets('форма называет режимы, хранилище и аккаунт канона',
      (tester) async {
    final facade = FakeFacade(accountState: <String, Object?>{
      'accounts': <Map<String, Object?>>[account('acc1')],
    });
    await openAddFlow(tester, facade);

    expect(find.text(kAddTitle), findsOneWidget,
        reason: 'заголовок канона add-overlay не показан');
    expect(find.text(kAddUrlLabel), findsOneWidget);
    for (final ({String id, String label, String tip}) mode in kAddModes) {
      expect(find.text(mode.label), findsOneWidget,
          reason: 'режим ${mode.id} канона ADD_MODES не назван');
    }
    expect(find.text(kAddModePartialTip), findsOneWidget,
        reason: 'подсказка выбранного режима не показана');
    expect(find.text(kAddStorageLabel), findsOneWidget);
    final List<DropdownButton<String>> dropdowns =
        tester.widgetList<DropdownButton<String>>(
            find.byType(DropdownButton<String>)).toList();
    expect(
        dropdowns.first.items!.map((DropdownMenuItem<String> item) =>
            (item.child as Text).data),
        contains('Основное'),
        reason: 'хранилище из storages_list не попало в селект');
    expect(find.text(kAddAccountLabel), findsOneWidget);
    expect(
        dropdowns.last.items!.map((DropdownMenuItem<String> item) =>
            (item.child as Text).data),
        contains('куки@example.com'),
        reason: 'аккаунт из poll.account.accounts не попал в селект');
    expect(find.text(kAddIndex), findsOneWidget);
    expect(find.text(kAddCancel), findsOneWidget);
    expect(facade.calls, contains('poll'),
        reason: 'диалог не опрашивает add_flow тем же poll, что канон');
  });

  testWidgets('пустая ссылка названа и цель не уходит', (tester) async {
    final facade = FakeFacade();
    await openAddFlow(tester, facade);
    await tester.tap(find.text(kAddIndex));
    await pumpFrames(tester);

    expect(find.text(kAddNoUrl), findsOneWidget,
        reason: 'пустая ссылка не названа (канон toast «Вставьте ссылку»)');
    expect(facade.addRequests, isEmpty,
        reason: 'add_start ушёл с пустой ссылкой');
  });

  testWidgets('add_start несёт форму; фаза A показывает прогресс и отменяется',
      (tester) async {
    final facade = FakeFacade();
    await openAddFlow(tester, facade);
    await enterUrl(tester, 'https://youtube.com/playlist?list=PL1');
    await tester.tap(find.text(kAddModeFull));
    await pumpFrames(tester);
    await tester.tap(find.text(kAddIndex));
    await pumpFrames(tester);

    expect(facade.addRequests, hasLength(1));
    final Map<String, Object?> request =
        facade.addRequests.single['request'] as Map<String, Object?>;
    expect(request['url'], 'https://youtube.com/playlist?list=PL1');
    expect(request['mode'], 'full',
        reason: 'выбранный режим не ушёл в add_start');
    expect(request['storage_id'], 'main',
        reason: 'хранилище по умолчанию не ушло в add_start');
    expect(find.text(kAddFetchTitle), findsOneWidget);

    facade.addFlowState = addFlowFetching(got: 4, total: 10);
    await pumpFrames(tester);
    expect(find.text('Получаем записи 4 / 10'), findsOneWidget,
        reason: 'ход выборки fetch.got/total не показан');

    await tester.tap(find.text(kAddCancel));
    await pumpFrames(tester);
    expect(facade.addRequests.last['name'], 'add_close',
        reason: 'отмена фазы A не позвала add_close (остановка воркера)');
    expect(find.byType(AddSourceDialog), findsNothing);
  });

  testWidgets('план: счётчики, микс и подтверждение выбранным режимом',
      (tester) async {
    final facade = FakeFacade();
    await openAddFlow(tester, facade);
    facade.addFlowState = addFlowConfirm(isMix: true);
    await pumpFrames(tester);

    expect(find.text(kAddConfirmTitle), findsOneWidget);
    expect(find.text('Плейлист мок'), findsOneWidget);
    expect(find.text('Канал мок · плейлист · 10 записей'), findsOneWidget);
    expect(find.text('новых, ещё 1 уже в индексе'), findsOneWidget);
    expect(find.text('новых, уже в библиотеке 3'), findsOneWidget);
    expect(find.text('создать, уже связано 2'), findsOneWidget);
    expect(find.text(kAddMixWarn), findsOneWidget,
        reason: 'предупреждение о миксе канона потеряно');

    await tester.ensureVisible(find.text(kAddModeManual));
    await tester.tap(find.text(kAddModeManual));
    await pumpFrames(tester);
    await tester.tap(find.text(kAddConfirm));
    await pumpFrames(tester);

    expect(facade.addRequests.last['name'], 'add_confirm');
    final Map<String, Object?> request =
        facade.addRequests.last['request'] as Map<String, Object?>;
    expect(request['mode'], 'manual',
        reason: 'режим, выбранный на плане, не ушёл в add_confirm');
    expect(find.text(kAddCommitTitle), findsOneWidget,
        reason: 'после подтверждения не показана фаза записи');
  });

  testWidgets('фаза C называет стадии и их ход', (tester) async {
    final facade = FakeFacade();
    await openAddFlow(tester, facade);
    facade.addFlowState = addFlowCommitting(current: 2, total: 5);
    await pumpFrames(tester);

    expect(find.text(kAddCommitTitle), findsOneWidget);
    expect(find.text(kAddCommitText), findsOneWidget);
    expect(find.text('✓'), findsOneWidget);
    expect(find.text('…'), findsOneWidget);
    expect(find.text('○'), findsNWidgets(2));
    expect(find.text('2 / 5'), findsOneWidget);
    expect(find.text('1 / 1'), findsOneWidget);
  });

  testWidgets('итог: строки результата и «Закрыть» шлёт add_close',
      (tester) async {
    final facade = FakeFacade();
    await openAddFlow(tester, facade);
    facade.addFlowState = addFlowDone(
      storageLabel: 'Основное',
      accountLabel: 'куки@example.com',
      stats: <String, Object?>{
        'new_videos': 5, 'known_videos': 3, 'links_to_create': 8,
        'removed': 2,
      },
    );
    await pumpFrames(tester);

    expect(find.text(kAddDoneTitle), findsOneWidget);
    expect(find.text('Плейлист: Плейлист мок'), findsOneWidget);
    expect(find.text('Новых видео: 5'), findsOneWidget);
    expect(find.text('Уже было в библиотеке: 3'), findsOneWidget);
    expect(find.text('Связей создано: 8'), findsOneWidget);
    expect(find.text('Куда качать: Основное'), findsOneWidget);
    expect(find.text('Аккаунт: куки@example.com'), findsOneWidget);
    expect(find.text('Убрано из плейлиста: 2'), findsOneWidget);

    await tester.tap(find.text(kAddClose));
    await pumpFrames(tester);
    expect(facade.addRequests.last['name'], 'add_close');
    expect(find.byType(AddSourceDialog), findsNothing);
  });

  testWidgets('пикер фазы D: выбор включает кнопку и ставит enqueue',
      (tester) async {
    final facade = FakeFacade();
    await openAddFlow(tester, facade);
    facade.addFlowState = addFlowDone(
      picker: <Map<String, Object?>>[pickerRow(1), pickerRow(2)],
      pickerTotal: 5,
    );
    await pumpFrames(tester);

    expect(find.text('Что скачать сейчас: 5 (показаны первые 2 из 5)'),
        findsOneWidget);
    expect(find.text(kAddPickerGo), findsOneWidget);
    FilledButton go() => tester
        .widget<FilledButton>(find.widgetWithText(FilledButton, kAddPickerGo));
    expect(go().onPressed, isNull,
        reason: 'кнопка скачивания активна без выбора (канон updatePickCount)');

    await tester.tap(find.byType(Checkbox).first);
    await pumpFrames(tester);
    expect(find.text('Загрузить выбранные (1)'), findsOneWidget,
        reason: 'счётчик выбранного не виден на кнопке');
    await tester.tap(find.text('Загрузить выбранные (1)'));
    await pumpFrames(tester);

    expect(facade.enqueueRequests, hasLength(1));
    expect(facade.enqueueRequests.single['ids'], <int>[1]);
    expect(facade.enqueueRequests.single['storage_id'], 'main');
    expect(find.byType(AddSourceDialog), findsNothing);
  });

  testWidgets('отказ сервера его текстом; повтор возвращает форму',
      (tester) async {
    final facade = FakeFacade();
    await openAddFlow(tester, facade);
    facade.addFlowState =
        addFlowError(error: 'Площадка блокирует запрос', kind: 'blocked');
    await pumpFrames(tester);

    expect(find.text(kAddErrorTitle), findsOneWidget);
    expect(find.text('Площадка блокирует запрос'), findsOneWidget,
        reason: 'текст отказа сервера не показан или переписан клиентом');
    expect(find.text(kAddMesh), findsOneWidget);
    expect(find.text(kAddSite), findsOneWidget);

    await tester.tap(find.text(kAddRetry));
    await pumpFrames(tester);
    expect(facade.addRequests.last['name'], 'add_close',
        reason: 'повтор не закрыл прежний флоу');
    expect(find.text(kAddTitle), findsOneWidget,
        reason: 'повтор не вернул форму добавления');
  });

  testWidgets('отказ сети не обещает кнопок недоступной площадки',
      (tester) async {
    final facade = FakeFacade();
    await openAddFlow(tester, facade);
    facade.addFlowState =
        addFlowError(error: 'Нет сети', kind: 'network');
    await pumpFrames(tester);

    expect(find.text('Нет сети'), findsOneWidget);
    expect(find.text(kAddSite), findsNothing);
    expect(find.text(kAddMesh), findsNothing);
  });

  testWidgets('«Запросить у участников сети» проводит mesh_request_video {url}',
      (tester) async {
    final facade = MeshFacade();
    await openAddFlow(tester, facade,
        access: Access(scopes: <String>['read', 'queue', 'mesh']));
    facade.addFlowState =
        addFlowError(error: 'Площадка блокирует запрос', kind: 'blocked');
    await pumpFrames(tester);

    expect(find.text(kAddMesh), findsOneWidget);
    await tester.tap(find.text(kAddMesh));
    await pumpFrames(tester);

    expect(facade.meshUrlRequests.single,
        <String, Object?>{'url': 'https://youtube.com/playlist?list=PL1'},
        reason: 'запрос по ссылке ушёл не той формой, что app.js:5708');
    expect(find.textContaining('Запрос участникам запущен'), findsOneWidget,
        reason: 'успех запроса не назван (тост канона app.js:5711)');
  });

  testWidgets('без права mesh запрос у участников не уходит, отказ назван',
      (tester) async {
    final facade = MeshFacade();
    await openAddFlow(tester, facade);
    facade.addFlowState = addFlowError(kind: 'blocked');
    await pumpFrames(tester);

    await tester.tap(find.text(kAddMesh));
    await pumpFrames(tester);

    expect(facade.meshUrlRequests, isEmpty,
        reason: 'mesh_request_video ушёл без подписанного права mesh (§4)');
    expect(find.textContaining(kScopeDeniedText), findsOneWidget,
        reason: 'отказ по праву не назван текстом i18n');
  });

  testWidgets('гейт 18+: adult_confirm спрашивает и повторяет add_start',
      (tester) async {
    final facade = FakeFacade(adultConfirm: true);
    await openAddFlow(tester, facade);
    await enterUrl(tester, 'https://youtube.com/playlist?list=PL1');
    await tester.tap(find.text(kAddIndex));
    await pumpFrames(tester);

    expect(find.text(kAddAdultTitle), findsOneWidget,
        reason: 'отказ adult_confirm не открыл диалог «мне есть 18»');
    expect(find.text(kAddAdultText), findsOneWidget);
    final Finder accept = find.descendant(
        of: find.byType(DialogScaffold).last,
        matching: find.text(kAddAccept));
    expect(
        tester
            .widget<FilledButton>(find.ancestor(
                of: accept, matching: find.byType(FilledButton)))
            .onPressed,
        isNull,
        reason: '«Принять» активна до галки (§3.8)');

    await tester.tap(find.byType(Checkbox).last);
    await pumpFrames(tester);
    await tester.tap(accept);
    await pumpFrames(tester);

    expect(facade.legalRequests.any(
        (Map<String, Object?> item) => item['name'] == 'legal_accept'), isTrue,
        reason: 'подтверждение 18+ не записано legal_accept');
    final Map<String, Object?> legal =
        facade.legalRequests.last['request'] as Map<String, Object?>;
    expect(legal['adult'], isTrue);
    expect(legal['aup'], isTrue,
        reason: 'канон фиксирует оба факта одним принятием');
    expect(
        facade.addRequests
            .where((Map<String, Object?> item) => item['name'] == 'add_start')
            .length,
        2,
        reason: 'после подтверждения add_start не повторён');
    expect(find.text(kAddFetchTitle), findsOneWidget);
  });

  testWidgets('отказ 18+ назван и запуск не повторяется', (tester) async {
    final facade = FakeFacade(adultConfirm: true);
    await openAddFlow(tester, facade);
    await enterUrl(tester, 'https://youtube.com/playlist?list=PL1');
    await tester.tap(find.text(kAddIndex));
    await pumpFrames(tester);

    final Finder decline = find.descendant(
        of: find.byType(DialogScaffold).last,
        matching: find.text(kAddDecline));
    await tester.tap(decline);
    await pumpFrames(tester);

    expect(find.text(kAddAdultDenied), findsOneWidget,
        reason: 'отказ 18+ не назван текстом словаря');
    expect(
        facade.addRequests
            .where((Map<String, Object?> item) => item['name'] == 'add_start')
            .length,
        1,
        reason: 'без подтверждения add_start ушёл повторно');
    expect(facade.legalRequests.any(
        (Map<String, Object?> item) => item['name'] == 'legal_accept'), isFalse);
  });

  testWidgets('без права queue цель не уходит, отказ назван', (tester) async {
    final facade = FakeFacade();
    await openAddFlow(tester, facade, access: Access(scopes: <String>['read']));
    await enterUrl(tester, 'https://youtube.com/playlist?list=PL1');
    await tester.tap(find.text(kAddIndex));
    await pumpFrames(tester);

    expect(find.textContaining(kScopeDeniedText), findsOneWidget,
        reason: 'отказ по праву не назван до запроса (§4)');
    expect(facade.addRequests, isEmpty,
        reason: 'add_start ушёл без подписанного права queue');
  });

  testWidgets('непрочитанный add_flow назван, а не выдан за форму',
      (tester) async {
    final facade = FakeFacade(addFlowUnread: true);
    await openAddFlow(tester, facade);

    expect(find.text(kAddFlowPending), findsOneWidget,
        reason: 'отсутствие поля add_flow выдано за праздный флоу (§8)');
    expect(find.text(kAddIndex), findsNothing);
  });

  testWidgets('отказ add_start показан текстом сервера', (tester) async {
    final facade = FakeFacade(addStartRefusal: 'Добавление уже идёт');
    await openAddFlow(tester, facade);
    await enterUrl(tester, 'https://youtube.com/playlist?list=PL1');
    await tester.tap(find.text(kAddIndex));
    await pumpFrames(tester);

    expect(find.textContaining('Добавление уже идёт'), findsOneWidget);
  });
}
