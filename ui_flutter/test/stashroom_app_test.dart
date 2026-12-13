/// Оболочка Stashroom (W3d): повторный запуск с сохранённым ключом,
/// отклонённый ключ, отсутствие прав и названные заглушки серверных
/// разделов.
///
/// Свои фейки - `stashroom_fakes.dart`; библиотека переиспользуется как есть
/// (`LibraryHome`), поэтому тест проверяет, что она открыта по праву read,
/// а без права не рисуется пустой.

library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/library_view.dart';
import 'package:omnistash_ui/stashroom_app.dart';
import 'package:omnistash_ui/stashroom_connect.dart';

import 'stashroom_fakes.dart';

StashroomSession savedSession({String token = 'сохранённый-ключ'}) =>
    StashroomSession(
      endpoint: const StashroomEndpoint(host: '127.0.0.1', port: 1001),
      pin: kFakePin,
      token: token,
    );

/// Кадры запуска: сохранённый ключ проверяется асинхронно (/whoami), затем
/// библиотека тикает poll - фиксированные длительности вместо
/// pumpAndSettle с периодическим таймером.
Future<void> pumpApp(
  WidgetTester tester, {
  required FakeStashroomStore store,
  required FakeStashroomGateway gateway,
}) async {
  await tester.pumpWidget(StashroomApp(store: store, gateway: gateway));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 300));
}

/// Снять дерево: периодический poll библиотеки не остаётся до конца теста.
Future<void> unmount(WidgetTester tester) async {
  await tester.pumpWidget(const SizedBox());
}

void main() {
  testWidgets('повторный запуск с сохранённым ключом открывает библиотеку',
      (tester) async {
    final facade = FakeStashroomFacade();
    final gateway = FakeStashroomGateway(facade: facade);
    final store = FakeStashroomStore(savedSession());

    await pumpApp(tester, store: store, gateway: gateway);

    expect(find.byType(LibraryHome), findsOneWidget,
        reason: 'сохранённый ключ не открыл библиотеку');
    expect(find.byKey(const ValueKey<String>('stashroom-address')),
        findsNothing,
        reason: 'при сохранённом ключе снова спрошен адрес');
    expect(facade.calls, contains('whoami'),
        reason: 'права не перечитаны из /whoami при запуске');
    expect(gateway.opens.single, contains('сохранённый-ключ'),
        reason: 'фасад открыт не сохранённым ключом');
    await unmount(tester);
  });

  testWidgets('сохранённый ключ отклонён - причина названа, ключ стёрт',
      (tester) async {
    final gateway = FakeStashroomGateway(
        facade: FakeStashroomFacade(accessRefusal: kUnpairedText));
    final store = FakeStashroomStore(savedSession());

    await pumpApp(tester, store: store, gateway: gateway);

    expect(find.textContaining('Сохранённый ключ не принят сервером'),
        findsOneWidget,
        reason: 'отклонённый ключ молча оставил экран');
    expect(find.textContaining(kUnpairedText), findsOneWidget);
    expect(store.clears, 1, reason: 'отклонённый ключ остался в профиле');
    expect(find.byType(LibraryHome), findsNothing);
  });

  testWidgets('сервер не ответил - ключ не стирается, адрес подставлен',
      (tester) async {
    final gateway = FakeStashroomGateway(
        facade: FakeStashroomFacade(
            accessRefusal:
                'права не прочитаны: SocketException: Connection refused'));
    final store = FakeStashroomStore(savedSession());

    await pumpApp(tester, store: store, gateway: gateway);

    expect(find.textContaining('Права сохранённого ключа не прочитаны'),
        findsOneWidget);
    expect(store.clears, 0,
        reason: 'ключ стёрт из-за выключенного сервера - потерян бы навсегда');
    expect(
        tester
            .widget<TextField>(
                find.byKey(const ValueKey<String>('stashroom-address')))
            .controller!
            .text,
        '127.0.0.1:1001');
  });

  testWidgets('нет права read - библиотека не рисуется, причина названа',
      (tester) async {
    final gateway =
        FakeStashroomGateway(facade: FakeStashroomFacade(scopes: const <String>[]));
    final store = FakeStashroomStore(savedSession());

    await pumpApp(tester, store: store, gateway: gateway);

    expect(find.byType(LibraryHome), findsNothing);
    expect(find.text('Библиотека недоступна'), findsOneWidget);
    expect(find.byKey(const ValueKey<String>('stashroom-rights-refusal')),
        findsOneWidget);
    expect(find.byKey(const ValueKey<String>('stashroom-reconnect')),
        findsOneWidget);
  });

  testWidgets('серверные разделы названы заглушкой, а не пустотой',
      (tester) async {
    final gateway = FakeStashroomGateway(facade: FakeStashroomFacade());
    final store = FakeStashroomStore(savedSession());

    await pumpApp(tester, store: store, gateway: gateway);
    await tester.tap(find.byKey(const ValueKey<String>('stashroom-sections')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));

    for (final String title in <String>['Очередь', 'Синхронизация',
        'Настройки сервера', 'Участники и обмен']) {
      expect(find.text(title), findsOneWidget,
          reason: 'раздел «$title» не назван заглушкой');
    }
    expect(find.text(kStashroomHiddenSectionNote), findsOneWidget);
    await unmount(tester);
  });

  testWidgets('без сохранённого ключа - экран подключения', (tester) async {
    final gateway = FakeStashroomGateway(facade: FakeStashroomFacade());
    final store = FakeStashroomStore();

    await pumpApp(tester, store: store, gateway: gateway);

    expect(find.byKey(const ValueKey<String>('stashroom-address')),
        findsOneWidget);
    expect(find.byType(LibraryHome), findsNothing);
  });

  testWidgets('отключение стирает ключ и возвращает на подключение',
      (tester) async {
    final gateway = FakeStashroomGateway(facade: FakeStashroomFacade());
    final store = FakeStashroomStore(savedSession());

    await pumpApp(tester, store: store, gateway: gateway);
    await tester.tap(find.byKey(const ValueKey<String>('stashroom-disconnect')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));

    expect(store.clears, 1);
    expect(find.byKey(const ValueKey<String>('stashroom-address')),
        findsOneWidget);
  });
}
