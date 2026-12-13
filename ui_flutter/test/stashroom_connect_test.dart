/// Экран подключения Stashroom (W3d): адрес, пин/TOFU, код привязки,
/// проверка прав, сохранение ключа и честные отказы.
///
/// Что сверяет тест (через `StashroomConnectScreen` и свои фейки -
/// `stashroom_fakes.dart`, общий `fake_facade.dart` не трогается):
///   * успешное подключение пишет ключ, пин и адрес в хранилище, принимает
///     выданный ключ и отдаёт права из /whoami;
///   * неверный пин - отказ канала, ничего не сохранено;
///   * отказ пары назван текстом сервера;
///   * TOFU: без пина отпечаток показывается и подтверждается человеком,
///     отказ - названный отказ без записи;
///   * нет сервера - отказ пробы назван;
///   * ключ без права read не сохраняется.

library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/api_client.dart';
import 'package:omnistash_ui/stashroom_connect.dart';
import 'package:omnistash_ui/theme.dart';

import 'stashroom_fakes.dart';

Future<void> pumpConnect(
  WidgetTester tester, {
  required FakeStashroomGateway gateway,
  required FakeStashroomStore store,
  void Function(Facade, Access, StashroomSession)? onConnected,
}) async {
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(kDefaultThemeId),
    home: StashroomConnectScreen(
      gateway: gateway,
      store: store,
      onConnected: onConnected ?? (Facade _, Access _, StashroomSession _) {},
    ),
  ));
}

Future<void> enter(WidgetTester tester, String field, String text) async {
  await tester.enterText(find.byKey(ValueKey<String>(field)), text);
  await tester.pump();
}

Future<void> pressConnect(WidgetTester tester) async {
  await tester.tap(find.byKey(const ValueKey<String>('stashroom-connect')));
  await tester.pumpAndSettle();
}

/// Нажатие, после которого экран остаётся занятым (TOFU-диалог открыт):
/// индикатор хода анимируется, pumpAndSettle не завершился бы.
Future<void> pressConnectFrames(WidgetTester tester) async {
  await tester.tap(find.byKey(const ValueKey<String>('stashroom-connect')));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 300));
}

void main() {
  testWidgets('успешное подключение сохраняет ключ, пин и адрес',
      (tester) async {
    final facade = FakeStashroomFacade();
    final gateway = FakeStashroomGateway(facade: facade);
    final store = FakeStashroomStore();
    Facade? connected;
    Access? connectedAccess;
    await pumpConnect(tester,
        gateway: gateway,
        store: store,
        onConnected: (Facade f, Access a, StashroomSession s) {
          connected = f;
          connectedAccess = a;
        });

    await enter(tester, 'stashroom-address', '127.0.0.1:1001');
    await enter(tester, 'stashroom-pin', kFakePin.toUpperCase());
    await enter(tester, 'stashroom-code', '123456');
    await pressConnect(tester);

    expect(store.saved, hasLength(1),
        reason: 'успешная привязка не сохранила сессию');
    expect(store.saved.single.token, kFakeIssuedToken);
    expect(store.saved.single.pin, kFakePin,
        reason: 'пин сохранён не в том регистре - сверка ApiClient шла бы мимо');
    expect(store.saved.single.endpoint.authority, '127.0.0.1:1001');
    expect(facade.pairCodes, <String>['123456']);
    expect(facade.adopted, <String>[kFakeIssuedToken],
        reason: 'выданный ключ не принят фасадом');
    expect(connected, same(facade));
    expect(connectedAccess!.has('read'), isTrue);
    expect(gateway.opens.single, contains(kFakePin));
  });

  testWidgets('неверный пин - отказ, ключ не сохранён', (tester) async {
    final gateway = FakeStashroomGateway(facade: FakeStashroomFacade());
    final store = FakeStashroomStore();
    await pumpConnect(tester, gateway: gateway, store: store);

    await enter(tester, 'stashroom-address', '127.0.0.1:1001');
    await enter(tester, 'stashroom-pin', kOtherPin);
    await enter(tester, 'stashroom-code', '123456');
    await pressConnect(tester);

    expect(find.text(kStashroomPinMismatch), findsOneWidget,
        reason: 'отказ неверного пина не назван');
    expect(store.saved, isEmpty,
        reason: 'ключ сохранён, хотя канал не был доверен');
    expect(gateway.opens, isEmpty,
        reason: 'одноразовый код ушёл серверу с чужим сертификатом');
  });

  testWidgets('отказ пары назван текстом сервера', (tester) async {
    final facade = FakeStashroomFacade(
      pairStatus: 401,
      pairBody: <String, Object?>{
        'ok': false,
        'error': 'код неверен или истёк',
        'code': 'pair_code',
      },
    );
    final gateway = FakeStashroomGateway(facade: facade);
    final store = FakeStashroomStore();
    await pumpConnect(tester, gateway: gateway, store: store);

    await enter(tester, 'stashroom-address', '127.0.0.1:1001');
    await enter(tester, 'stashroom-pin', kFakePin);
    await enter(tester, 'stashroom-code', '000000');
    await pressConnect(tester);

    expect(find.text('код неверен или истёк'), findsOneWidget,
        reason: 'причина отказа пары не показана');
    expect(store.saved, isEmpty);
    expect(facade.adopted, isEmpty);
  });

  testWidgets('TOFU: пустой пин - отпечаток подтверждается человеком',
      (tester) async {
    final gateway = FakeStashroomGateway(facade: FakeStashroomFacade());
    final store = FakeStashroomStore();
    await pumpConnect(tester, gateway: gateway, store: store);

    await enter(tester, 'stashroom-address', '127.0.0.1:1001');
    await enter(tester, 'stashroom-code', '123456');
    await pressConnectFrames(tester);

    expect(gateway.probes, <String>['127.0.0.1:1001']);
    expect(find.byKey(const ValueKey<String>('stashroom-tofu-pin')),
        findsOneWidget,
        reason: 'отпечаток не показан до доверия');
    expect(store.saved, isEmpty, reason: 'ключ сохранён до подтверждения');

    await tester.tap(find.text('Доверять и подключиться'));
    await tester.pumpAndSettle();

    expect(store.saved.single.pin, kFakePin,
        reason: 'подтверждённый отпечаток не стал пином');
  });

  testWidgets('TOFU: отказ - названный отказ без записи', (tester) async {
    final gateway = FakeStashroomGateway(facade: FakeStashroomFacade());
    final store = FakeStashroomStore();
    await pumpConnect(tester, gateway: gateway, store: store);

    await enter(tester, 'stashroom-address', '127.0.0.1:1001');
    await enter(tester, 'stashroom-code', '123456');
    await pressConnectFrames(tester);
    await tester.tap(find.text('Отмена'));
    await tester.pumpAndSettle();

    expect(find.text(kStashroomPinDeclined), findsOneWidget);
    expect(store.saved, isEmpty);
    expect(gateway.opens, isEmpty, reason: 'канал открыт после отказа от доверия');
  });

  testWidgets('нет сервера - отказ назван', (tester) async {
    final gateway = FakeStashroomGateway(
      facade: FakeStashroomFacade(),
      fingerprintProblem:
          'Сервер не ответил по адресу 127.0.0.1:1001: Connection refused',
    );
    final store = FakeStashroomStore();
    await pumpConnect(tester, gateway: gateway, store: store);

    await enter(tester, 'stashroom-address', '127.0.0.1:1001');
    await enter(tester, 'stashroom-code', '123456');
    await pressConnect(tester);

    expect(find.textContaining('Сервер не ответил'), findsOneWidget);
    expect(store.saved, isEmpty);
  });

  testWidgets('ключ без права read не сохраняется', (tester) async {
    final facade = FakeStashroomFacade(scopes: const <String>[]);
    final gateway = FakeStashroomGateway(facade: facade);
    final store = FakeStashroomStore();
    await pumpConnect(tester, gateway: gateway, store: store);

    await enter(tester, 'stashroom-address', '127.0.0.1:1001');
    await enter(tester, 'stashroom-pin', kFakePin);
    await enter(tester, 'stashroom-code', '123456');
    await pressConnect(tester);

    expect(find.text(kStashroomNoRead), findsOneWidget,
        reason: 'ключ без read сохранён молча');
    expect(store.saved, isEmpty);
  });

  testWidgets('адрес без порта назван до сети', (tester) async {
    final gateway = FakeStashroomGateway(facade: FakeStashroomFacade());
    final store = FakeStashroomStore();
    await pumpConnect(tester, gateway: gateway, store: store);

    await enter(tester, 'stashroom-address', '127.0.0.1');
    await enter(tester, 'stashroom-code', '123456');
    await pressConnect(tester);

    expect(find.text(kStashroomBadAddress), findsOneWidget);
    expect(gateway.probes, isEmpty);
  });
}
