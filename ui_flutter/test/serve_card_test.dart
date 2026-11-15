/// Карточка «Доступ по HTTPS» (W3b шаг 1): право подписано до запроса,
/// цели окна-только (§5, §7) с чужого адреса не отправляются и названы
/// текстом словаря, код показан только человеку у сервера, диалог согласия
/// по §3.8 (галка gating «Принять», отказ отправляет accept:false), отзыв
/// ключа по метке, привязка POST /pair с текстом сервера.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/serve_card.dart';
import 'package:omnistash_ui/settings.dart';

import 'fake_facade.dart';

/// Права dev-окна (operator без desktop) - тот же список, что выдаёт
/// пресет operator в app/http/scopes.py; цели карточки требуют server_config.
const List<String> kOperatorScopes = <String>[
  'read', 'watch', 'queue', 'mark', 'sources', 'mesh', 'accounts',
  'server_config',
];

const Map<String, Object?> kStateUp = <String, Object?>{
  'enabled': true,
  'running': true,
  'url': 'https://127.0.0.1:1001',
  'mode': 'loopback',
  'consent': false,
  'allowlist': '',
  'note': '',
  'problem': '',
  'error': '',
  'count': 1,
  'tokens': <Map<String, Object?>>[
    <String, Object?>{
      'id': 't1', 'label': 'окно dev', 'scopes': <String>['read', 'watch'],
      'created_at': '2026-11-15T12:00:00',
    },
  ],
  'pairing': <String, Object?>{
    'active': 0, 'expires_at': 0.0, 'scopes': <String>['viewer'],
    'wrong_attempts': 2, 'error': '',
  },
};

/// Тот же снимок с активным кодом: caption обязан назвать срок, а не «код не показан».
final Map<String, Object?> kStateWithCode = <String, Object?>{
  ...kStateUp,
  'pairing': <String, Object?>{
    'active': 1, 'expires_at': 0.0, 'scopes': <String>['viewer'],
    'wrong_attempts': 0, 'error': '',
  },
};

Future<void> _pump(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 120));
}

Finder segmentsText(String text) => find.byWidgetPredicate(
    (Widget widget) => widget is Text && widget.data == text);

void main() {
  test('caption канона: активный код назван сроком, истёкший - словами', () {
    // Тот же serveCaption, что app.js:4494: часть про active-код и часть про
    // «не показан» исключают друг друга - молча «код активен» без срока было бы
    // ложью, как и «код не показан» при активном коде.
    final active = serveCaption(kStateWithCode);
    expect(active.contains(kPairCodeActive), true);
    expect(active.contains('$kPairCodeExpires 0 мин'), true,
        reason: 'срок активного кода не назван: человек не знает, сколько жить коду');
    expect(active.contains(kPairCodeNone), false);
    final none = serveCaption(kStateUp);
    expect(none.contains(kPairCodeNone), true);
    expect(none.contains('$kPairAttempts 2'), true);
  });

  testWidgets('состояние не прочитано: подпись названа, а не пустой список',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: facade)),
    ));
    await _pump(tester);

    expect(find.text(kServePending), findsOneWidget,
        reason: 'карточка молча выглядит «ноль ключей и не поднят»');
    expect(find.text(kServeRefresh), findsOneWidget);
    expect(find.text(kPairSubmit), findsNothing,
        reason: 'mock-окно не http-клиент: поле кода не рисуется (канон serveWidget)');
    expect(find.text(kPairBegin), findsOneWidget,
        reason: 'mock-окно - ветка «у сервера»: кнопка кода должна быть видна');
    expect(find.text(kExposeTitle), findsOneWidget);
    expect(find.text(kPairNote), findsOneWidget,
        reason: 'подпись §5 про показ кода человеком у сервера не названа');

    final handle = tester.ensureSemantics();
    // Поля Semantics в этом SDK приватные (widget-предикат не читает
    // liveRegion), поэтому проверка ведётся по узлу семантического дерева:
    // подпись состояния - live-region, как `role="status" aria-live` канона.
    expect(tester.getSemantics(find.text(kServePending)).flagsCollection
        .isLiveRegion, true,
        reason: 'подпись состояния не live-region: AT не прочитает изменение');
    handle.dispose();
  });

  testWidgets('право server_config подписывается до запроса (serve_state)',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>['read', 'watch']);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: facade)),
    ));
    await _pump(tester);

    await tester.tap(segmentsText(kServeRefresh));
    await _pump(tester);
    expect(facade.calls.contains('serve_state'), false,
        reason: 'serve_state ушёл на сервер без права: подпись до запроса потеряна');
    expect(find.text(kScopeDeniedText), findsOneWidget,
        reason: 'отказ права не назван текстом i18n http.scope');
  });

  testWidgets('состояние прочитано: caption по канону и ключи без значений',
      (tester) async {
    final facade = FakeFacade(scopes: kOperatorScopes, serveState: kStateUp);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: facade)),
    ));
    await _pump(tester);

    await tester.tap(segmentsText(kServeRefresh));
    await _pump(tester);

    expect(find.textContaining(kPairRunning), findsOneWidget);
    expect(find.textContaining('https://127.0.0.1:1001'), findsOneWidget);
    expect(find.textContaining('$kPairMode loopback'), findsOneWidget);
    expect(find.textContaining(kPairConsentOff), findsOneWidget);
    expect(find.textContaining('$kPairKeys: 1'), findsOneWidget);
    expect(find.textContaining(kPairCodeNone), findsOneWidget,
        reason: 'код не показан: caption обязан назвать это словами');
    expect(find.textContaining('$kPairAttempts 2'), findsOneWidget,
        reason: 'перебор попыток не назван (§5: лимит виден человеку)');
    // Метка, скоупы и дата - Token.public; значение токена не светится.
    expect(find.textContaining('окно dev · read · watch · 2026-11-15T12:00:00'),
        findsOneWidget);
    expect(find.text(kPairRevoke), findsOneWidget);
    expect(find.text(kPairKeysNone), findsNothing);
  });

  testWidgets('отказ serve_state назван текстом сервера, молчания нет',
      (tester) async {
    final facade = FakeFacade(scopes: kOperatorScopes, serveStateRefusal: 'реестр ключей не открыт: доступ по HTTPS не включён');
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: facade)),
    ));
    await _pump(tester);

    await tester.tap(segmentsText(kServeRefresh));
    await _pump(tester);
    expect(find.textContaining('реестр ключей не открыт'), findsOneWidget,
        reason: 'отказ чтения состояния показан молча: пустой caption был бы ложью');
  });

  testWidgets('человек у сервера: код показан проводкой {format: digits}',
      (tester) async {
    final facade = FakeFacade(scopes: kOperatorScopes, serveState: kStateUp, pairBegin: <String, Object?>{
      'ok': true, 'code': '123456', 'format': 'digits',
      'scopes': <String>['read', 'watch'], 'preset_label': 'Читатель и плеер',
      'expires_at': DateTime.now().millisecondsSinceEpoch / 1000.0 + 180,
      'minutes': 3.0,
    });
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: facade)),
    ));
    await _pump(tester);

    await tester.tap(segmentsText(kPairBegin));
    await _pump(tester);
    expect(facade.serveRequests, <Map<String, Object?>>[
      <String, Object?>{'format': 'digits'},
    ], reason: 'проводка serve_pair_begin не та, что канон {format}');
    expect(find.textContaining('$kPairCodeLabel: 123456'), findsOneWidget);
    expect(find.textContaining('123456 · $kPairCodeDigits'), findsOneWidget,
        reason: 'формат кода (6 цифр) не назван в строке кода');
    expect(find.textContaining(kAccessGranted), findsOneWidget,
        reason: 'права, которые выдаёт код, не названы (§5: человек видит пресет)');
  });

  testWidgets('чужий адрес: цели окна-только не отправляются, отказ назван',
      (tester) async {
    final facade = FakeFacade(httpMode: true, serverSide: false, scopes: kOperatorScopes, serveState: kStateUp);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: facade)),
    ));
    await _pump(tester);

    // Удалённый http-клиент: поле кода показано, кнопки кода и согласия -
    // нет (канон serveWidget: только ветка у сервера их строит).
    expect(find.text(kPairBegin), findsNothing);
    expect(find.text(kExposeTitle), findsNothing);
    expect(find.text(kPairSubmit), findsOneWidget,
        reason: 'клиенту негде ввести код, который показал человек у сервера');

    await tester.tap(segmentsText(kServeRefresh));
    await _pump(tester);
    expect(facade.calls.contains('serve_state'), true,
        reason: 'serve_state не окно-цель: с правом его читать удалённому клиенту можно');

    // even в mock-ветке с serverSide=false отказ назван текстом словаря и
    // цель не уходит (гейт в коде карточке):
    final remote = FakeFacade(serverSide: false);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: remote)),
    ));
    await _pump(tester);
    await tester.tap(segmentsText(kPairBegin));
    await _pump(tester);
    expect(remote.calls.contains('serve_pair_begin'), false,
        reason: 'serve_pair_begin ушёл с чужого адреса: значение кода получил бы удалённый ключ');
    expect(find.textContaining(kPairCodeLocal), findsOneWidget,
        reason: 'отказ §5 не назван текстом i18n http.pair_code_local');
    await tester.tap(segmentsText(kExposeTitle));
    await _pump(tester);
    expect(remote.calls.contains('serve_consent_accept'), false,
        reason: 'согласие принято удалённой рукой (§7 нарушен)');
    expect(find.textContaining(kExposeConsentRemote), findsOneWidget,
        reason: 'отказ §7 не назван текстом i18n http.expose_consent');
  });

  testWidgets('отказ цели кода назван текстом сервера, строка кода скрыта',
      (tester) async {
    final facade = FakeFacade(
      scopes: kOperatorScopes,
      serveState: kStateUp,
      pairBeginRefusal: 'слушатель не поднят - привязка невозможна (включите доступ по HTTPS)',
    );
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: facade)),
    ));
    await _pump(tester);

    await tester.tap(segmentsText(kPairBegin));
    await _pump(tester);
    expect(find.textContaining('слушатель не поднят'), findsOneWidget,
        reason: 'причина отказа кода показана молча');
    expect(find.textContaining('123456'), findsNothing,
        reason: 'выдуманный код показан после отказа');
  });

  testWidgets('диалог согласия §3.8: галка включает «Принять», отказ шлёт accept:false',
      (tester) async {
    final facade = FakeFacade(scopes: kOperatorScopes, serveState: kStateUp, consentResult: <String, Object?>{
      'ok': true, 'consent': true,
      'serve': <String, Object?>{...kStateUp, 'consent': true},
      'problem': '', 'settings': <String, Object?>{}, 'settings_rev': 2,
    });
    var reloads = 0;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: facade, onReload: () => reloads++)),
    ));
    await _pump(tester);

    await tester.tap(segmentsText(kExposeTitle));
    await tester.pump();
    expect(find.text(kExposeText), findsOneWidget,
        reason: 'диалог §7 не называет, что уходит наружу');
    expect(find.text(kExposeDpi), findsOneWidget,
        reason: 'предупреждение про зону перехвата DPI не названо');
    expect(find.text(kExposeCheck), findsOneWidget);

    // До галки «Принять» неактивна (канон legalDialog: disabled до check).
    final acceptButton = tester.widget<FilledButton>(
        find.descendant(of: find.byType(Dialog), matching: find.byType(FilledButton)));
    expect(acceptButton.onPressed, null,
        reason: '«Принять» активна без галки человека: согласие было бы принято молча');

    // Тело диалога прокручивается: галка и кнопка могут быть вне окна 600 px.
    await tester.ensureVisible(find.byType(CheckboxListTile));
    await tester.tap(find.byType(CheckboxListTile));
    await tester.pump();
    expect(tester.widget<FilledButton>(
        find.descendant(of: find.byType(Dialog), matching: find.byType(FilledButton)))
        .onPressed, isNotNull,
        reason: 'галка человека не включила «Принять»: согласие осталось бы непринимаемым');
    await tester.ensureVisible(segmentsText('Принять'));
    await tester.tap(segmentsText('Принять'));
    await tester.pumpAndSettle();
    expect(find.byType(Dialog), findsNothing,
        reason: 'диалог §7 не закрылся после согласия: trap и Escape остались бы живыми');
    expect(facade.serveRequests, <Map<String, Object?>>[
      <String, Object?>{'accept': true},
    ], reason: 'проводка serve_consent_accept не та, что канон {accept}');
    expect(reloads, 1, reason: 'согласие не перечитало снимок (settings_rev на сервере изменился)');
    expect(find.textContaining(kPairConsentOn), findsOneWidget,
        reason: 'состояние после согласия не перечитано из ответа сервера');
    expect(find.textContaining(kExposeCheck), findsOneWidget);
  });

  testWidgets('отклонение согласия отправляет accept:false и называет причину',
      (tester) async {
    final facade = FakeFacade(scopes: kOperatorScopes, serveState: kStateUp, consentResult: <String, Object?>{
      'ok': true, 'consent': false, 'serve': kStateUp, 'problem': '',
      'settings': <String, Object?>{}, 'settings_rev': 2,
    });
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: facade)),
    ));
    await _pump(tester);

    await tester.tap(segmentsText(kExposeTitle));
    await tester.pump();
    await tester.ensureVisible(find.descendant(of: find.byType(Dialog),
        matching: segmentsText('Отклонить')));
    await tester.tap(find.descendant(of: find.byType(Dialog),
        matching: segmentsText('Отклонить')));
    await tester.pumpAndSettle();
    expect(facade.serveRequests, <Map<String, Object?>>[
      <String, Object?>{'accept': false},
    ], reason: 'отказ не отправлен на сервер: настройка осталась бы не-known');
    expect(find.textContaining(kExposeDenied), findsOneWidget,
        reason: 'отказ согласия показан молча');
    expect(find.textContaining(kPairConsentOff), findsOneWidget);
  });

  testWidgets('отзыв ключа по метке: проводка {id} и перечитывание состояния',
      (tester) async {
    final facade = FakeFacade(scopes: kOperatorScopes, serveState: kStateUp, revokeResult: <String, Object?>{
      'ok': true, 'revoked': 't1', 'tokens': <Map<String, Object?>>[], 'count': 0,
    });
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: facade)),
    ));
    await _pump(tester);

    await tester.tap(segmentsText(kServeRefresh));
    await _pump(tester);
    await tester.ensureVisible(segmentsText(kPairRevoke));
    await tester.tap(segmentsText(kPairRevoke));
    await _pump(tester);
    expect(facade.serveRequests, <Map<String, Object?>>[
      <String, Object?>{},
      <String, Object?>{'id': 't1'},
      <String, Object?>{},
    ], reason: 'после отзыва состояние не перечитано: список ключей завис бы на старом');
    expect(find.textContaining('$kTokensRevoked (t1)'), findsOneWidget);
    expect(find.text(kPairKeysNone), findsOneWidget,
        reason: 'список ключей после отзыва не перестроен');
  });

  testWidgets('отзыв отсутствующего ключа назван отказом, не тихим успехом',
      (tester) async {
    final facade = FakeFacade(scopes: kOperatorScopes, serveState: kStateUp, revokeRefusal: 'ключи не выданы или не найдены');
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: facade)),
    ));
    await _pump(tester);

    await tester.tap(segmentsText(kServeRefresh));
    await _pump(tester);
    await tester.ensureVisible(segmentsText(kPairRevoke));
    await tester.tap(segmentsText(kPairRevoke));
    await _pump(tester);
    expect(find.textContaining('ключи не выданы или не найдены'), findsOneWidget,
        reason: 'False от реестра показан как успех: «отозван» был бы враньём');
  });

  testWidgets('привязка POST /pair: пустой код назван, успех принимает ключ',
      (tester) async {
    final facade = FakeFacade(httpMode: true, scopes: kOperatorScopes, serveState: kStateUp,
      pairStatus: 200, pairBody: <String, Object?>{
        'ok': true, 'paired': true, 'token': 'мок-выданный-токен',
        'scopes': <String>['read', 'watch'], 'label': 'Клиент: read+watch',
      });
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: facade)),
    ));
    await _pump(tester);

    await tester.ensureVisible(segmentsText(kPairSubmit));
    await tester.tap(segmentsText(kPairSubmit));
    await _pump(tester);
    expect(facade.pairRequests.isEmpty, true,
        reason: 'пустой код отправлен: отказ должен быть назван до запроса');
    expect(find.textContaining(kPairEmpty), findsOneWidget);

    await tester.enterText(find.byType(TextField), ' 123456 ');
    await tester.ensureVisible(segmentsText(kPairSubmit));
    await tester.tap(segmentsText(kPairSubmit));
    await _pump(tester);
    expect(facade.pairRequests, <String>['123456'],
        reason: 'код не нормализован trim-ом перед POST /pair');
    expect(facade.adoptedTokens, <String>['мок-выданный-токен'],
        reason: 'выданный ключ принят не был: дальнейшие вызовы идут со старым');
    expect(find.textContaining('$kPairPairing read · watch'), findsOneWidget,
        reason: 'правы выданного ключа не названы после привязки');
    expect(facade.calls.where((String c) => c == 'whoami').length, 2,
        reason: 'после привязки права не перечитаны (§8: карточка до привязки была отказана)');

    final throttled = FakeFacade(httpMode: true, pairStatus: 429, pairBody: <String, Object?>{
      'error': 'слишком много неверных попыток с этого адреса - подождите (30 с)',
      'code': 'throttle', 'retry_in': 30,
    });
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: throttled)),
    ));
    await _pump(tester);
    await tester.enterText(find.byType(TextField), '999999');
    await tester.ensureVisible(segmentsText(kPairSubmit));
    await tester.tap(segmentsText(kPairSubmit));
    await _pump(tester);
    expect(find.textContaining('подождите (30 с)'), findsOneWidget,
        reason: 'тормоз перебора назван без retry_in: человек не знает, сколько ждать');
  });

  testWidgets('привязка с отказом названа текстом сервера', (tester) async {
    final facade = FakeFacade(httpMode: true, serveState: kStateUp,
      pairStatus: 401, pairBody: <String, Object?>{
        'error': 'код привязки истёк - покажите новый код', 'code': 'pairing',
      });
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ServeAccessCard(facade: facade)),
    ));
    await _pump(tester);

    await tester.enterText(find.byType(TextField), '000000');
    await tester.ensureVisible(segmentsText(kPairSubmit));
    await tester.tap(segmentsText(kPairSubmit));
    await _pump(tester);
    expect(find.textContaining('код привязки истёк'), findsOneWidget,
        reason: 'причина отказа привязки выдумана клиентом вместо текста сервера');
    expect(facade.adoptedTokens.isEmpty, true,
        reason: 'отказанный ответ принял ключ: доступ появился бы молча');
  });

  testWidgets('карточка встройки в карточку настроек без заглушки §serve',
      (tester) async {
    final facade = FakeFacade(scopes: kOperatorScopes, serveState: kStateUp);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade)),
    ));
    await _pump(tester);

    expect(find.byType(ServeAccessCard), findsOneWidget,
        reason: 'transient-виджет доступа не построен: карточка выглядела бы полной');
    expect(kSettingsWidgetsBuilt.contains('_serve_access'), true);
    expect(kSettingsWidgetsNotBuilt.containsKey('_serve_access'), false,
        reason: 'построенный виджет имеет заглушку - она пряжет построенную карточку');
    expect(find.textContaining(kServePending), findsOneWidget,
        reason: 'в карточке настроек caption не прочитан: молчание вместо подписи');
  });
}
