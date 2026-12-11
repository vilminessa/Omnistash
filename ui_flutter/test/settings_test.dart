/// Карточка настроек (W3 шаг 1): значения из снимка, проводка save_setting
/// только при изменении, право подписано до запроса, отказ назван текстом
/// сервера, hidden не рисуются, виджет-заглушки называют волну, секретные
/// ключи читают признак «установлен» вместо значения. На шаге W3b карточка
/// доступа по HTTPS построена (`serve_card.dart`) и заглушки не имеет -
/// построенный виджет под заглушкой выглядел бы отсутствием; на шаге W3c
/// карточка участников построена (`peers_card.dart`), заглушек 0.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/account_card.dart';
import 'package:omnistash_ui/ffmpeg_card.dart';
import 'package:omnistash_ui/neumorphism.dart';
import 'package:omnistash_ui/peers_card.dart';
import 'package:omnistash_ui/refresh_card.dart';
import 'package:omnistash_ui/serve_card.dart';
import 'package:omnistash_ui/settings.dart';
import 'package:omnistash_ui/storages_card.dart';

import 'fake_facade.dart';

/// Снимок: значения карточки из настроек бэкенда (as_public форма).
Map<String, Object?> snapshot({
  String theme = 'dark',
  Object? colViews = true,
  Map<String, Object?> extra = const <String, Object?>{},
}) =>
    <String, Object?>{
      'theme': theme,
      'font_size': 13,
      'col_views': colViews,
      ...extra,
    };

Future<void> _pump(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 120));
}

/// `SegmentedButton<String>` - generic-виджет: `find.byType(SegmentedButton)`
/// сравнивает runtimeType ровно (`SegmentedButton<dynamic>`) и не находит его;
/// сверка идёт через predicate - тот же приём, что в tiles сьюте.
Finder segments() => find.byWidgetPredicate(
    (Widget widget) => widget is SegmentedButton<String>);

/// Поля зеркала находим по ключу схемы (ValueKey `field-<key>`): карточки
/// transient-виджетов (доступ, хранилища) добавляют свои TextField, и индекс
/// съезжал бы молча - сверка по позиции была бы ложью.
Finder mirrorFields() => find.byWidgetPredicate((Widget widget) =>
    widget is NeumorphicTextField && widget.key is ValueKey<String> &&
    (widget.key as ValueKey<String>).value.startsWith('field-'));

Finder field(String key) => find.byKey(ValueKey<String>('field-$key'));

/// Тап и ввод требуют видимости: карточка длиннее тестового окна 600 px,
/// ensureVisible прокручивает Scrollable к контролу (иначе tap мимо кадра).
Future<void> reveal(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pump();
}

void main() {
  testWidgets('карточка: секции, контролы и заглушки виджетов',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);

    expect(find.textContaining(kSettingsIntro), findsOneWidget);
    // Порядок секций по зеркалу: «Загрузка» и «Внешний вид» встречаются
    // дважды (схема не непрерывна), «Аккаунт Google» - поле куков и OAuth.
    expect(find.text('Библиотека'), findsOneWidget);
    expect(find.text('Загрузка'), findsNWidgets(2));
    expect(find.text('Аккаунт Google'), findsNWidgets(2));
    expect(find.text('Mesh'), findsOneWidget);
    expect(find.text('Доступ по HTTPS'), findsOneWidget);
    expect(find.text('Расписание'), findsOneWidget);
    expect(find.text('Внешний вид'), findsNWidgets(2));
    expect(find.text('Метаданные API'), findsOneWidget);
    // Simple-поля из схемы: bool-флажки, choice-сегменты, text/int-поля.
    // Числа измерены после добавления relay_* (1 bool + 3 int): было 20/15/22.
    expect(find.byType(NeumorphicSwitch), findsNWidgets(21));
    expect(segments(), findsNWidgets(15));
    expect(mirrorFields(), findsNWidgets(25),
        reason: 'Simple-поля зеркала не покрыты: карточка рисует не тот набор');
    // Скрытые поля схемы не рисуются: подпись keep_sidecar не видна.
    expect(find.text('Сохранять post.json рядом с файлом'), findsNothing);
    // Каждый transient-виджет назван заглушкой с волной - молчания нет.
    for (final key in kSettingsWidgetsNotBuilt.keys) {
      expect(find.text(kSettingsWidgetsNotBuilt[key]!), findsOneWidget,
          reason: 'заглушка виджета $key не показана: карточка выглядела бы полной');
    }
    expect(find.text(kFlutterAppliedNotes['language']!), findsOneWidget,
        reason: 'язык: расхождение Dart-текстов не названо');
  });

  testWidgets('флажок пишет только изменённое значение и перечитывает снимок',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>[
      'read', 'watch', 'queue', 'server_config',
    ]);
    var reloads = 0;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(
        facade: facade,
        settings: snapshot(colViews: false),
        onReload: () => reloads++,
      )),
    ));
    await _pump(tester);

    // col_views - третий видимый bool-флажок зеркала (save_thumb,
    // compute_hash, col_views).
    final colSwitch = find.byType(NeumorphicSwitch).at(2);
    await reveal(tester, colSwitch);
    await tester.tap(colSwitch);
    await _pump(tester);
    expect(facade.savedSettings, <Map<String, Object?>>[
      <String, Object?>{'key': 'col_views', 'value': true},
    ], reason: 'проводка save_setting не та, что канон {key, value}');
    expect(reloads, 1, reason: 'успешная запись не перечитала снимок');
    expect(facade.savedSettings.length, 1);
  });

  testWidgets('отказ save_setting назван текстом сервера, снимок не изменён',
      (tester) async {
    final facade = FakeFacade(
      scopes: const <String>['read', 'watch', 'queue', 'server_config'],
      persistError: 'не выдан скоуп server_config',
    );
    var reloads = 0;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(
        facade: facade,
        settings: snapshot(colViews: false),
        onReload: () => reloads++,
      )),
    ));
    await _pump(tester);

    final colSwitch = find.byType(NeumorphicSwitch).at(2);
    await reveal(tester, colSwitch);
    await tester.tap(colSwitch);
    await _pump(tester);
    expect(find.textContaining('не выдан скоуп server_config'), findsOneWidget,
        reason: 'отказ внутри 200 показан молча: человек не знает причину');
    expect(reloads, 0);
    // Значение остаётся прежним (отказ не «применён»).
    final switchWidget = tester.widget<NeumorphicSwitch>(find.byType(NeumorphicSwitch).at(2));
    expect(switchWidget.value, false,
        reason: 'отказанный флажок остался включённым - отказ не показан');
  });

  testWidgets('транспортный отказ (403) назван, запись не применяется',
      (tester) async {
    final facade = FakeFacade(
      scopes: const <String>['read', 'watch', 'queue', 'server_config'],
      persistThrow: true,
    );
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot(colViews: false))),
    ));
    await _pump(tester);

    final colSwitch = find.byType(NeumorphicSwitch).at(2);
    await reveal(tester, colSwitch);
    await tester.tap(colSwitch);
    await _pump(tester);
    expect(find.textContaining('запись не прошла'), findsOneWidget,
        reason: 'транспортный отказ показан молча');
    expect(find.textContaining('403'), findsOneWidget,
        reason: 'код отказа не назван в тексте');
  });

  testWidgets('право server_config подписывается до запроса', (tester) async {
    final facade = FakeFacade(scopes: const <String>['read', 'watch']);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot(colViews: false))),
    ));
    await _pump(tester);

    final colSwitch = find.byType(NeumorphicSwitch).at(2);
    await reveal(tester, colSwitch);
    await tester.tap(colSwitch);
    await _pump(tester);
    expect(facade.calls.contains('save_setting'), false,
        reason: 'вызов без права ушёл на сервер: подпись до запроса потеряна');
    expect(find.textContaining(kScopeDeniedText), findsOneWidget,
        reason: 'отказ права не назван текстом i18n http.scope');
  });

  testWidgets('права не прочитаны: запись не отправляется, причина названа',
      (tester) async {
    final facade = FakeFacade(
      accessRefusal: 'ключ доступа не принят - привязка не завершена');
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot(colViews: false))),
    ));
    await _pump(tester);

    final colSwitch = find.byType(NeumorphicSwitch).at(2);
    await reveal(tester, colSwitch);
    await tester.tap(colSwitch);
    await _pump(tester);
    expect(facade.calls.contains('save_setting'), false);
    // Отказ whoami назван в каждой карточке, которая не имеет права:
    // настроек, доступа и хранилищ - молча «не сохранено» не выглядит.
    expect(find.textContaining('привязка не завершена'), findsAtLeastNWidgets(1),
        reason: 'отказ whoami показан молча: человек не знает, что ключ не принят');
  });

  testWidgets('choice: сегмент выбран по снимку, повтор не пишет, выбор пишет',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>[
      'read', 'watch', 'queue', 'server_config',
    ]);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);

    // quality по умолчанию high - сегмент «Высокое» уже выбран.
    expect(find.text('Высокое'), findsOneWidget);
    await reveal(tester, find.text('Высокое'));
    await tester.tap(find.text('Высокое'));
    await _pump(tester);
    expect(facade.savedSettings, isEmpty,
        reason: 'повторный выбор того же значения пишет настройку молча');

    await reveal(tester, find.text('Светлая'));
    await tester.tap(find.text('Светлая'));
    await _pump(tester);
    expect(facade.savedSettings, <Map<String, Object?>>[
      <String, Object?>{'key': 'theme', 'value': 'light'},
    ], reason: 'выбор темы не проведён проводкой {key, value}');
    final themeButton = tester.widget<SegmentedButton<String>>(segments().at(12));
    expect(themeButton.selected.contains('light'), true,
        reason: 'выбранная тема не отражена в сегменте после записи');
  });

  testWidgets('битое значение choice возвращается дефолтом (не серый экран)',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot(theme: 'klingon'))),
    ));
    await _pump(tester);
    final themeButton = tester.widget<SegmentedButton<String>>(segments().at(12));
    expect(themeButton.selected, <String>{'dark'},
        reason: 'битая тема selected не нормализована дефолтом');
  });

  testWidgets('int: Enter пишет значение, пустое поле названо причиной',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>[
      'read', 'watch', 'queue', 'server_config',
    ]);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);

    final delayField = field('delay_ms');
    await reveal(tester, delayField);
    await tester.enterText(delayField, '1000');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await _pump(tester);
    expect(facade.savedSettings, <Map<String, Object?>>[
      <String, Object?>{'key': 'delay_ms', 'value': 1000},
    ], reason: 'int-проводка не та, что канон {key, value}');

    await reveal(tester, delayField);
    // Enter снимает фокус с поля (канон TextField): второй ввод начинается
    // с явного фокуса, иначе тестовый ввод не переподключается.
    tester
        .widget<TextField>(find.descendant(
            of: delayField, matching: find.byType(TextField)))
        .focusNode!
        .requestFocus();
    await tester.pump();
    await tester.enterText(delayField, 'не число');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await _pump(tester);
    expect(find.textContaining('запись не отправляется'), findsOneWidget,
        reason: 'битый int показан молча: запись ушла бы выдуманным значением');
    expect(facade.savedSettings.length, 1,
        reason: 'битый текст записался сверх честной причины отказа');
  });

  testWidgets('str: одинаковое значение не пишется, изменённое - да',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>[
      'read', 'watch', 'queue', 'server_config',
    ]);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);

    final nick = field('mesh_nick');
    await reveal(tester, nick);
    await tester.enterText(nick, 'Сосед');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await _pump(tester);
    expect(facade.savedSettings, <Map<String, Object?>>[
      <String, Object?>{'key': 'mesh_nick', 'value': 'Сосед'},
    ]);
    await tester.enterText(nick, 'Сосед');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await _pump(tester);
    expect(facade.savedSettings.length, 1,
        reason: 'повтор того же текста пишет настройку молча');
  });

  testWidgets('секретный ключ: признак «установлен» вместо значения',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>[
      'read', 'watch', 'queue', 'server_config',
    ]);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(
        facade: facade,
        settings: snapshot(extra: <String, Object?>{'bot_token_set': true}),
      )),
    ));
    await _pump(tester);

    expect(find.textContaining('значение сейчас установлен'), findsOneWidget,
        reason: 'признак bot_token_set не прочитан вместо значения');
    final secretField = field('bot_token');
    await reveal(tester, secretField);
    final widget = tester.widget<TextField>(
        find.descendant(of: secretField, matching: find.byType(TextField)));
    expect(widget.obscureText, true,
        reason: 'вписанный секрет виден текстом - его не надо светить');
    await tester.enterText(secretField, 'web.gvs+token');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await _pump(tester);
    expect(facade.savedSettings, <Map<String, Object?>>[
      <String, Object?>{'key': 'bot_token', 'value': 'web.gvs+token'},
    ], reason: 'вписанный секрет не проведён save_setting');
  });

  testWidgets('заглушки виджетов называют волну и цели, а не пустоту',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot())),
    ));
    await _pump(tester);
    for (final text in kSettingsWidgetsNotBuilt.values) {
      expect(RegExp('волна W\\d').hasMatch(text), true,
          reason: 'заглушка виджета не называет волну: когда карточка появится');
    }
    expect(find.byType(ServeAccessCard), findsOneWidget,
        reason: 'карточка доступа не встроена в карточку настроек (§5, §7)');
    expect(find.byType(StoragesCard), findsOneWidget,
        reason: 'карточка хранилищ не встроена в карточку настроек (§8)');
    expect(find.byType(FfmpegCard), findsOneWidget,
        reason: 'карточка ffmpeg не встроена в карточку настроек (§3.7)');
    expect(find.byType(AccountCard), findsOneWidget,
        reason: 'карточка аккаунтов не встроена в карточку настроек (§2)');
    expect(find.byType(RefreshMetaCard), findsOneWidget,
        reason: 'карточка метаданных не встроена в карточку настроек (§8)');
    expect(find.byType(PeersCard), findsOneWidget,
        reason: 'карточка участников не встроена в карточку настроек (§4, §8)');
    expect(find.textContaining('serve_pair_begin'), findsNothing,
        reason: 'заглушка доступа осталась под построенной карточкой: §5 не виден');
    expect(find.textContaining('storage_enable'), findsNothing,
        reason: 'заглушка хранилищ осталась под построенной карточкой: §8 не виден');
    expect(find.textContaining('ffmpeg_start'), findsNothing,
        reason: 'заглушка ffmpeg осталась под построенной карточкой: §3.7 не виден');
    expect(find.textContaining('account_import'), findsNothing,
        reason: 'заглушка аккаунтов осталась под построенной карточкой: §2 не виден');
    expect(find.textContaining('refresh_meta_start'), findsNothing,
        reason: 'заглушка метаданных осталась под построенной карточкой: §8 не виден');
    expect(find.textContaining('peer_profile'), findsNothing,
        reason: 'заглушка участников осталась под построенной карточкой: §4 не виден');
    expect(kSettingsWidgetsBuilt.contains('_serve_access'), true,
        reason: 'построенный виджет доступа не назван в списке построенных');
    expect(kSettingsWidgetsBuilt.contains('_storages'), true,
        reason: 'построенный виджет хранилищ не назван в списке построенных');
    expect(kSettingsWidgetsBuilt.contains('_ffmpeg'), true,
        reason: 'построенный виджет ffmpeg не назван в списке построенных');
    expect(kSettingsWidgetsBuilt.contains('_google_account'), true,
        reason: 'построенный виджет аккаунтов не назван в списке построенных');
    expect(kSettingsWidgetsBuilt.contains('_refresh_meta'), true,
        reason: 'построенный виджет метаданных не назван в списке построенных');
    expect(kSettingsWidgetsBuilt.contains('_peers'), true,
        reason: 'построенный виджет участников не назван в списке построенных');
    expect(kSettingsWidgetsNotBuilt.length, 0,
        reason: 'заглушек виджетов не 0: построенный виджет имеет заглушку');
  });

  testWidgets('семантика: флажок назван подписью поля', (tester) async {
    final handle = tester.ensureSemantics();
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade,
          settings: snapshot(colViews: false))),
    ));
    await _pump(tester);
    await reveal(tester, find.byType(NeumorphicSwitch).at(2));
    final flags = tester.getSemantics(find.byType(NeumorphicSwitch).at(2)).flagsCollection;
    expect(flags.isToggled.toBoolOrNull(), false,
        reason: 'флажок col_views=false не назван toggled=false - Narrator '
            'прочитал бы галку включённой');
    handle.dispose();
  });

  testWidgets('включение mesh без AUP: диалог правил, отказ не включает',
      (tester) async {
    final facade = FakeFacade(
        scopes: const <String>['read', 'server_config'], aupAcceptedAt: '');
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot()))));
    await _pump(tester);
    final Finder mesh = find.byKey(const ValueKey<String>('switch-mesh_enabled'));
    await tester.ensureVisible(mesh);
    await tester.tap(mesh);
    await tester.pumpAndSettle();
    expect(find.text(kLegalAupTitle), findsOneWidget,
        reason: 'включение mesh без принятых правил не спрашивает AUP');
    expect(facade.legalRequests, isEmpty,
        reason: 'согласие записано до решения человека');
    await tester.tap(find.text(kLegalDecline));
    await tester.pumpAndSettle();
    expect(tester.widget<NeumorphicSwitch>(mesh).value, false,
        reason: 'отказ правил должен оставить переключатель выключенным');
    expect(facade.savedSettings.any(
            (Map<String, Object?> row) => row['key'] == 'mesh_enabled'), false,
        reason: 'mesh_enabled записан, хотя человек отказался от правил');
  });

  testWidgets('включение mesh: AUP, подтверждение и запись true',
      (tester) async {
    final facade = FakeFacade(
        scopes: const <String>['read', 'server_config'], aupAcceptedAt: '');
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot()))));
    await _pump(tester);
    final Finder mesh = find.byKey(const ValueKey<String>('switch-mesh_enabled'));
    await tester.ensureVisible(mesh);
    await tester.tap(mesh);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey<String>('legal-aup-check')));
    await tester.pumpAndSettle();
    await tester.tap(find.text(kLegalAccept));
    await tester.pumpAndSettle();
    expect(facade.legalRequests.single['request'],
        <String, Object?>{'aup': true, 'first_send': true},
        reason: 'согласие ушло не канонной формой legal_accept');
    expect(find.text(kMeshConfirmTitle), findsOneWidget,
        reason: 'после принятия правил канон показывает, что уходит наружу');
    await tester.tap(find.text('Продолжить'));
    await tester.pumpAndSettle();
    expect(facade.savedSettings.last,
        <String, Object?>{'key': 'mesh_enabled', 'value': true});
  });

  testWidgets('AUP уже принят: только подтверждение, отказ не пишет',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>['read', 'server_config'],
        aupAcceptedAt: '2026-12-01T10:00:00');
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: SettingsHome(facade: facade, settings: snapshot()))));
    await _pump(tester);
    final Finder mesh = find.byKey(const ValueKey<String>('switch-mesh_enabled'));
    await tester.ensureVisible(mesh);
    await tester.tap(mesh);
    await tester.pumpAndSettle();
    expect(find.text(kLegalAupTitle), findsNothing,
        reason: 'принятые правила не спрашивают повторно');
    expect(find.text(kMeshConfirmTitle), findsOneWidget);
    await tester.tap(find.text(kLegalDecline));
    await tester.pumpAndSettle();
    expect(facade.savedSettings.any(
            (Map<String, Object?> row) => row['key'] == 'mesh_enabled'), false);
    expect(facade.legalRequests, isEmpty,
        reason: 'уже принятый AUP не переписывается');
  });
}
