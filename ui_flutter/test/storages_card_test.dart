/// Карточка хранилищ (W3b, шаг 3): право подписано до запроса, путь текстом
/// (§8: проводник удалён с окном), пустой путь назван до запроса, отвязка -
/// два шага по канону с подсчётом потерь, hint добавления решается текстом
/// бэкенка, отказ цели назван текстом, молча «Хранилищ нет» из непрочитанного
/// списка не рисуется.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/settings.dart';
import 'package:omnistash_ui/storages_card.dart';

import 'fake_facade.dart';

/// Права карточки мутаций (тот же список, что пресет operator в scopes.py).
const List<String> kWriteScopes = <String>[
  'read', 'watch', 'queue', 'mark', 'sources', 'mesh', 'accounts',
  'server_config',
];

const Map<String, Object?> kRowActive = <String, Object?>{
  'id': 'st1', 'label': 'библиотека', 'path': r'D:\lib', 'status': 'active',
  'enabled': 1, 'available': 1, 'free_bytes': 200000,
};

const Map<String, Object?> kRowLost = <String, Object?>{
  'id': 'st2', 'label': 'Внешний 4ТБ', 'path': r'E:\ext', 'status': 'active',
  'enabled': 0, 'available': 0, 'free_bytes': null,
};

const Map<String, Object?> kRowDetached = <String, Object?>{
  'id': 'st3', 'label': 'Отвязанная', 'path': r'F:\old', 'status': 'detached',
  'enabled': 0, 'available': 0, 'free_bytes': null,
};

Future<void> _pump(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 120));
}

Finder segmentsText(String text) => find.byWidgetPredicate(
    (Widget widget) => widget is Text && widget.data == text);

Finder radio(String id) => find.byWidgetPredicate((Widget widget) =>
    widget is Radio<String> && widget.value == id);

Future<void> pumpCard(WidgetTester tester, FakeFacade facade,
    {VoidCallback? onReload}) async {
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(body: SingleChildScrollView(
      child: StoragesCard(facade: facade, onReload: onReload),
    )),
  ));
  await _pump(tester);
}

void main() {
  test('подписи строки канона: отвязано, нет носителя, свободно, —', () {
    // Тот же канон free-колонки app.js:4361-4368 и title точки 4402.
    expect(storageStateText(kRowDetached), kStateDetached);
    expect(storageStateText(kRowLost), kStateUnavailable);
    expect(storageStateText(kRowActive), kStateAvailable);
    expect(storageFreeText(kRowDetached), kStateDetached);
    expect(storageFreeText(kRowLost), kNoMedium);
    expect(storageFreeText(kRowActive).endsWith(kFreeSuffix), true,
        reason: 'свободное место не названо суффиксом канона');
    expect(storageFreeText(kRowActive).startsWith('—'), false,
        reason: 'число размера выдумано: читается humanSize канона');
    expect(storageFreeText(<String, Object?>{
      'status': 'active', 'available': 1, 'free_bytes': 0,
    }), kNoSize);
  });

  testWidgets('список не прочитан: подпись названа, а не «Хранилищ нет»',
      (tester) async {
    final facade = FakeFacade(storages: const <Map<String, Object?>>[]);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(
        child: StoragesCard(facade: facade),
      )),
    ));
    // Первый кадр: ответ цели ещё не пришёл - молчание читалось бы «пусто».
    expect(find.text(kStoragesPending), findsOneWidget,
        reason: 'непрочитанный список выглядит «Хранилищ нет»: пустота из молчания');
    final handle = tester.ensureSemantics();
    expect(tester.getSemantics(find.text(kStoragesPending)).flagsCollection
        .isLiveRegion, true,
        reason: 'подпись не live-region: перестроение списка AT не прочитает');
    handle.dispose();

    await _pump(tester);
    expect(facade.calls.contains('storages_list'), true,
        reason: 'список не прочитан через storages_list (цель бэкенка)');
    expect(find.textContaining(kStoragesEmpty), findsOneWidget,
        reason: 'сервер сказал «нет хранилищ» - карточка обязана назвать это словами');
    expect(find.textContaining(kStorageClientNote), findsOneWidget,
        reason: 'пустой список не называет, что хранилища правит сервер (§8)');
  });

  testWidgets('отказ чтения назван текстом сервера, списка нет', (tester) async {
    final facade = FakeFacade(storagesRefusal: 'база не открыта - хранилища не читаются');
    await pumpCard(tester, facade);
    expect(find.textContaining('база не открыта'), findsOneWidget,
        reason: 'отказ чтения показан молча: карточка выглядела бы пустой');
    expect(find.text(kStoragesEmpty), findsNothing,
        reason: 'отказ превратился в «Хранилищ нет» - ложь о состоянии');
  });

  testWidgets('право sources подписано до запроса (мутация не уходит)',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>['read'],
        storages: const <Map<String, Object?>>[kRowActive]);
    await pumpCard(tester, facade);
    await tester.ensureVisible(segmentsText(kStorageEnableOff));
    await tester.tap(segmentsText(kStorageEnableOff));
    await _pump(tester);
    expect(facade.storageRequests.isEmpty, true,
        reason: 'storage_enable ушёл без права sources: запись чужой рукой');
    expect(find.textContaining('право не выдано сервером'), findsOneWidget,
        reason: 'отказ права не назван текстом i18n http.scope');
  });

  testWidgets('строки прочитаны: метка, путь, состояние и контролы канона',
      (tester) async {
    final facade = FakeFacade(scopes: kWriteScopes,
        storages: const <Map<String, Object?>>[kRowActive, kRowLost, kRowDetached],
        defaultStorage: 'st1');
    await pumpCard(tester, facade);

    expect(find.text('библиотека'), findsOneWidget);
    // Путь виден дважды: подпись строки и поле пути (канон input value).
    expect(find.text(r'D:\lib'), findsAtLeastNWidgets(1));
    // Состояние названо дважды, как канон: title точки и free-колонка.
    expect(find.text(kStateUnavailable), findsAtLeastNWidgets(1),
        reason: 'строка без носителя не названа состоянием канона');
    expect(find.text(kStateDetached), findsAtLeastNWidgets(1));
    expect(find.text(kStorageEnableOff), findsAtLeastNWidgets(1),
        reason: 'включённое хранилище не имеет «отключить»');
    expect(find.text(kStorageEnableOn), findsAtLeastNWidgets(1),
        reason: 'выключенное хранилище не имеет «включить»');
    expect(find.text(kStorageDetach), findsAtLeastNWidgets(1),
        reason: 'активная строка не имеет «отвязать»');
    expect(find.text(kStoragePathApply), findsAtLeastNWidgets(1),
        reason: 'активная строка не имеет поля пути и «Применить путь» (§8)');
    expect(find.text(kStorageRestore), findsAtLeastNWidgets(1),
        reason: 'отвязанная строка не имеет «вернуть» (§8: возврат без перекачки)');
    expect(find.text(kStorageForget), findsAtLeastNWidgets(1),
        reason: 'отвязанная строка не имеет «забыть навсегда»');
    expect(find.text(kStorageAdd), findsOneWidget);
    expect(find.text(kStorageCheck), findsOneWidget);
    // Проводника нет: путь пишется текстом, недоступность названа подсказкой.
    expect(find.textContaining(kStoragePathTip), findsWidgets,
        reason: 'подпись «диалог папки только на сервере» не названа (§2, §4)');
    expect(find.text('путь…'), findsNothing,
        reason: 'кнопка проводника вернулась: у клиента её нет (§4)');
  });

  Future<void> tapToggle(WidgetTester tester, FakeFacade facade) async {
    await tester.ensureVisible(segmentsText(kStorageEnableOff));
    await tester.tap(segmentsText(kStorageEnableOff));
    await _pump(tester);
  }

  testWidgets('переключатель: проводка {id, enabled} и перечитывание списка',
      (tester) async {
    final facade = FakeFacade(scopes: kWriteScopes,
        storages: const <Map<String, Object?>>[kRowActive]);
    await pumpCard(tester, facade);
    await tapToggle(tester, facade);
    expect(facade.storageRequests.last, <String, Object?>{'id': 'st1', 'enabled': false},
        reason: 'проводка storage_enable не та, что канон {id, enabled}');
    expect(find.text(kStorageEnableOn), findsOneWidget,
        reason: 'список не перечитан после записи: кнопка зависла бы на «отключить»');
  });

  testWidgets('отказ записи назван текстом, состояние не изменено молча',
      (tester) async {
    final facade = FakeFacade(scopes: kWriteScopes,
        storages: const <Map<String, Object?>>[kRowActive],
        storageWriteRefusal: 'на сервере уже выполняется другая операция');
    await pumpCard(tester, facade);
    await tapToggle(tester, facade);
    expect(find.textContaining('на сервере уже выполняется'), findsOneWidget,
        reason: 'отказ записи показан молча: карточка выглядела бы записанной');
    expect(find.text(kStorageEnableOff), findsOneWidget,
        reason: 'отказанная запись изменила состояние строки');
  });

  testWidgets('выбор по умолчанию: проводка {id} и перечитывание снимка',
      (tester) async {
    var reloads = 0;
    final facade = FakeFacade(scopes: kWriteScopes,
        storages: const <Map<String, Object?>>[kRowActive, kRowLost],
        defaultStorage: 'st1');
    await pumpCard(tester, facade, onReload: () => reloads++);
    await tester.ensureVisible(radio('st2'));
    await tester.tap(radio('st2'));
    await _pump(tester);
    expect(facade.storageRequests.last, <String, Object?>{'id': 'st2'},
        reason: 'проводка storage_set_default не та, что канон {id}');
    expect(reloads, 1,
        reason: 'снимок не перечитан: settings_rev на сервере изменился (§8)');
  });

  testWidgets('путь текстом: пустой назван до запроса, вписанный уходит',
      (tester) async {
    final facade = FakeFacade(scopes: kWriteScopes,
        storages: const <Map<String, Object?>>[kRowActive]);
    await pumpCard(tester, facade);
    // Поле prefilled текущим путём (канон value): пустое оно только после
    // очистки - тогда отказ назван до запроса (§8).
    await tester.enterText(find.byType(TextField).first, '');
    await tester.ensureVisible(segmentsText(kStoragePathApply));
    await tester.tap(segmentsText(kStoragePathApply));
    await _pump(tester);
    expect(facade.storageRequests.isEmpty, true,
        reason: 'пустой путь отправлен: отказ должен быть назван до запроса (§8)');
    expect(find.textContaining(kStoragePathNone), findsOneWidget);

    await tester.enterText(find.byType(TextField).first, r'D:\lib2');
    await tester.ensureVisible(segmentsText(kStoragePathApply));
    await tester.tap(segmentsText(kStoragePathApply));
    await _pump(tester);
    expect(facade.storageRequests.last,
        <String, Object?>{'id': 'st1', 'path': r'D:\lib2'},
        reason: 'проводка storage_set_path не та, что канон {id, path}');
    expect(find.textContaining('Переехало файлов: 3'), findsOneWidget,
        reason: 'сводка переезда не названа (файлов и найдено на месте)');
    expect(find.text(r'D:\lib2'), findsAtLeastNWidgets(1),
        reason: 'список не перечитан после переезда: путь завис бы на старом');
  });

  testWidgets('отвязка: подсчёт потерь, диалог, вопрос про след, проводка',
      (tester) async {
    final facade = FakeFacade(scopes: kWriteScopes,
        storages: const <Map<String, Object?>>[kRowActive]);
    await pumpCard(tester, facade);
    await tester.ensureVisible(segmentsText(kStorageDetach));
    await tester.tap(segmentsText(kStorageDetach));
    await tester.pump();
    expect(facade.storageRequests.first, <String, Object?>{'id': 'st1'},
        reason: 'отвязка не спросила подсчёт (storage_preview_detach - канон 5144)');
    expect(find.textContaining('Будет забыто файлов: 5'), findsOneWidget,
        reason: 'диалог не называет, сколько будет забыто (§3.8)');
    expect(find.textContaining('Копия в другом хранилище не пострадает: 2'),
        findsOneWidget);

    final accept1 = find.descendant(of: find.byType(Dialog),
        matching: find.byType(FilledButton));
    await tester.ensureVisible(accept1);
    await tester.tap(accept1);
    await tester.pumpAndSettle();
    expect(find.textContaining(kTraceAccept), findsAtLeastNWidgets(1),
        reason: 'вопрос про след папки не задан (канон второй confirm)');
    expect(find.textContaining(kTraceDecline), findsAtLeastNWidgets(1),
        reason: 'ветка «забыть совсем» не названа (§3.8: разрушительный выбор)');
    final accept2 = find.descendant(of: find.byType(Dialog),
        matching: find.byType(FilledButton));
    await tester.ensureVisible(accept2);
    await tester.tap(accept2);
    await tester.pumpAndSettle();
    expect(facade.storageRequests.last,
        <String, Object?>{'id': 'st1', 'keep_trace': true},
        reason: 'проводка storage_detach не та, что канон {id, keep_trace}');
    expect(find.textContaining('Отвязано «библиотека»'), findsOneWidget,
        reason: 'сводка отвязки не названа (§8: что забыто и остался ли след)');
    expect(find.text(kStateDetached), findsAtLeastNWidgets(1),
        reason: 'список не перечитан: строка осталась активной');
    expect(find.text(kStorageRestore), findsOneWidget,
        reason: 'отвязанная строка не имеет «вернуть»');
  });

  testWidgets('отказ в диалоге отвязки: цель не уходит (§3.8 дефолт - decline)',
      (tester) async {
    final facade = FakeFacade(scopes: kWriteScopes,
        storages: const <Map<String, Object?>>[kRowActive]);
    await pumpCard(tester, facade);
    await tester.ensureVisible(segmentsText(kStorageDetach));
    await tester.tap(segmentsText(kStorageDetach));
    await tester.pump();
    await tester.ensureVisible(find.descendant(of: find.byType(Dialog),
        matching: find.byType(OutlinedButton)));
    await tester.tap(find.descendant(of: find.byType(Dialog),
        matching: find.byType(OutlinedButton)));
    await tester.pumpAndSettle();
    expect(facade.storageRequests.length, 1,
        reason: 'storage_detach ушёл после отказа человека: файл забыт без согласия');
    expect(find.text(kStateDetached), findsNothing,
        reason: 'отказанная отвязка изменила состояние строки');
  });

  testWidgets('забыть навсегда требует диалога и перечитывает список',
      (tester) async {
    final facade = FakeFacade(scopes: kWriteScopes,
        storages: const <Map<String, Object?>>[kRowDetached]);
    await pumpCard(tester, facade);
    await tester.ensureVisible(segmentsText(kStorageForget));
    await tester.tap(segmentsText(kStorageForget));
    await tester.pump();
    expect(find.textContaining(kForgetPrompt), findsAtLeastNWidgets(1),
        reason: 'диалог не называет, что след теряется совсем (§3.8)');
    expect(facade.storageRequests.isEmpty, true,
        reason: 'storage_forget ушёл до согласия человека: след удалён молча');
    await tester.ensureVisible(find.descendant(of: find.byType(Dialog),
        matching: find.byType(FilledButton)));
    await tester.tap(find.descendant(of: find.byType(Dialog),
        matching: find.byType(FilledButton)));
    await tester.pumpAndSettle();
    expect(facade.storageRequests.last, <String, Object?>{'id': 'st3'},
        reason: 'проводка storage_forget не та, что канон {id}');
    expect(find.textContaining(kStoragesEmpty), findsOneWidget,
        reason: 'список после удаления не перестроен');
    expect(find.textContaining(kStorageClientNote), findsOneWidget,
        reason: 'пустой список не называет, что хранилища правит сервер (§8)');
  });

  testWidgets('добавление папки: пустой путь назван, hint решается бэкенком',
      (tester) async {
    final facade = FakeFacade(scopes: kWriteScopes);
    await pumpCard(tester, facade);
    await tester.ensureVisible(segmentsText(kStorageAdd));
    await tester.tap(segmentsText(kStorageAdd));
    await _pump(tester);
    expect(facade.storageRequests.isEmpty, true,
        reason: 'пустой путь отправлен на storage_add (§8)');
    expect(find.textContaining(kStoragePathNone), findsOneWidget);

    await tester.enterText(find.byType(TextField).last, r'G:\new');
    await tester.ensureVisible(segmentsText(kStorageAdd));
    await tester.tap(segmentsText(kStorageAdd));
    await _pump(tester);
    expect(facade.storageRequests.last, <String, Object?>{'path': r'G:\new'},
        reason: 'проводка storage_add не та, что канон {path}');
    expect(find.textContaining('Хранилище добавлено: new'), findsOneWidget,
        reason: 'добавление не названо (канонный тост addStorageAtPath)');

    final already = FakeFacade(scopes: kWriteScopes, addHint: 'already');
    await pumpCard(tester, already);
    await tester.enterText(find.byType(TextField).last, r'G:\new');
    await tester.ensureVisible(segmentsText(kStorageAdd));
    await tester.tap(segmentsText(kStorageAdd));
    await _pump(tester);
    expect(find.textContaining(kAlreadyAdded), findsOneWidget,
        reason: 'hint «уже есть» показан молча: дубль выглядел бы добавленным');
  });

  testWidgets('hint «отвязанную» возвращает диалог, переезд - новый путь',
      (tester) async {
    final detached = FakeFacade(scopes: kWriteScopes, addHint: 'detached',
        storages: const <Map<String, Object?>>[kRowDetached],
        addStorage: <String, Object?>{'id': 'st3', 'label': 'Отвязанная',
          'path': r'F:\old', 'status': 'detached', 'enabled': 0,
          'available': 0, 'free_bytes': null});
    await pumpCard(tester, detached);
    await tester.enterText(find.byType(TextField).last, r'F:\old');
    await tester.ensureVisible(segmentsText(kStorageAdd));
    await tester.tap(segmentsText(kStorageAdd));
    await tester.pump();
    expect(find.textContaining('Папка уже была в библиотеке как'),
        findsAtLeastNWidgets(1),
        reason: 'диалог возврата отвязанной папки не назван (канон 5236)');
    await tester.ensureVisible(find.descendant(of: find.byType(Dialog),
        matching: find.byType(FilledButton)));
    await tester.tap(find.descendant(of: find.byType(Dialog),
        matching: find.byType(FilledButton)));
    await tester.pumpAndSettle();
    expect(detached.storageRequests.last, <String, Object?>{'id': 'st3'},
        reason: 'storage_restore не вызван после согласия человека');
    expect(find.textContaining('возвращено - запустите переиндексацию'),
        findsOneWidget);

    final moved = FakeFacade(scopes: kWriteScopes, addHint: 'known_root',
        storages: const <Map<String, Object?>>[kRowActive],
        addStorage: <String, Object?>{'id': 'st1', 'label': 'библиотека',
          'path': r'D:\old', 'status': 'active', 'enabled': 1,
          'available': 1, 'free_bytes': null});
    await pumpCard(tester, moved);
    await tester.enterText(find.byType(TextField).last, r'D:\new');
    await tester.ensureVisible(segmentsText(kStorageAdd));
    await tester.tap(segmentsText(kStorageAdd));
    await tester.pump();
    expect(find.textContaining('но раньше оно лежало по другому пути'),
        findsAtLeastNWidgets(1),
        reason: 'переезд не назван: молча переписал бы путь активного хранилища');
    await tester.ensureVisible(find.descendant(of: find.byType(Dialog),
        matching: find.byType(FilledButton)));
    await tester.tap(find.descendant(of: find.byType(Dialog),
        matching: find.byType(FilledButton)));
    await tester.pumpAndSettle();
    expect(moved.storageRequests.last,
        <String, Object?>{'id': 'st1', 'path': r'D:\new'},
        reason: 'переезд не прошёл проводкой {id, path}');
  });

  testWidgets('проверка доступности: сервер решает фоном, ход назван',
      (tester) async {
    final facade = FakeFacade(scopes: kWriteScopes,
        storages: const <Map<String, Object?>>[kRowActive], checkBusy: true);
    await pumpCard(tester, facade);
    await tester.ensureVisible(segmentsText(kStorageCheck));
    await tester.tap(segmentsText(kStorageCheck));
    await _pump(tester);
    expect(facade.storageRequests.last, <String, Object?>{},
        reason: 'storage_check не вызван без тела (канон: аргумента нет)');
    expect(find.textContaining(kChecking), findsOneWidget,
        reason: 'проверка не названа: фон на сервере выглядел бы бездействием');
  });

  testWidgets('карточка встроена в карточку настроек без заглушки',
      (tester) async {
    final facade = FakeFacade(scopes: kWriteScopes,
        storages: const <Map<String, Object?>>[kRowActive]);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade)),
    ));
    await _pump(tester);
    expect(find.byType(StoragesCard), findsOneWidget,
        reason: 'transient-виджет хранилищ не построен: карточка выглядела бы полной');
    expect(kSettingsWidgetsBuilt.contains('_storages'), true);
    expect(kSettingsWidgetsNotBuilt.containsKey('_storages'), false,
        reason: 'построенный виджет имеет заглушку - она пряжет карточку');
    expect(find.text('Хранилища'), findsOneWidget,
        reason: 'подпись поля схемы не названа над виджетом (канон renderField)');
  });
}
