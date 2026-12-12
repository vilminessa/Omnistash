/// Карточка «Участники» (W3c, шаг 1): профиль читается `peer_profile` под
/// правом `mesh` (§4), до ответа назван канон «Читаю профиль…» (§8),
/// статусная строка и подписи устройства - строки канона; подтверждение
/// сверки, отзыва и забытия ведётся диалогом с канонным телом и входом на
/// «Отклонить» (§3.8); поиск и проверка адреса называют обе разные болезни
/// отдельно (канон app.js:2097-2112); каталоги участников (шаг 3) проводят
/// catalog_refresh/list/restore/restore_friend под правом mesh и называют
/// отказ и пустоту канонными подписями; wormhole (шаг 4) читает статус при
/// открытии, ставится только по согласию (§3.7), отправляет {path} и
/// принимает {code} под mesh, а need_confirm ведёт legal_accept и повтор;
/// остаточков нет - капшоны и список непостроенных целей пусты (§8).
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/motion.dart';
import 'package:omnistash_ui/neumorphism.dart';
import 'package:omnistash_ui/peers_card.dart';
import 'package:omnistash_ui/sas_panel.dart';
import 'package:omnistash_ui/settings.dart';

import 'fake_facade.dart';

const List<String> kMeshScopes = <String>['read', 'watch', 'queue', 'sources',
  'mesh', 'server_config'];
const List<String> kMeshOnlyScopes = <String>['read', 'mesh'];

final Map<String, Object?> kProfileTofu = peerFixture(devices: <Map<String, Object?>>[
  peerDevice('ab12cd34e567890a', lastAddr: '192.168.1.5:38574',
    path: 'LAN', health: 'alive'),
]);

final Map<String, Object?> kProfileVerified = peerFixture(devices: <Map<String, Object?>>[
  peerDevice('ab12cd34e567890a', label: 'ноут друга', status: 'verified',
    verifiedAt: '2026-11-18T10:00:00', health: 'dead'),
]);

final Map<String, Object?> kProfileRevoked = peerFixture(devices: <Map<String, Object?>>[
  peerDevice('ab12cd34e567890a', label: 'ноут друга', status: 'revoked'),
]);

final List<Map<String, Object?>> kSearchResults = <Map<String, Object?>>[
  <String, Object?>{'nick': 'Мок Ник', 'pubkey': 'ab12cd34e567890a',
    'fingerprint': 'ab12 cd34 e567 890a', 'addr': '203.0.113.7:38574',
    'pinned': false},
];

/// Строки зеркала каталогов формы app/repo.py catalog_list: своя строка
/// (`own_id` есть) и чужая (нет в моём индексе).
final List<Map<String, Object?>> kCatalogRows = <Map<String, Object?>>[
  <String, Object?>{'origin': 'ab12cd34e567890a', 'remote_id': 'vid-1',
    'title': 'Клип А', 'synced_at': '2026-12-01T10:00:00',
    'addr': '192.168.1.5:38574', 'label': 'ноут друга', 'own_id': 7,
    'own_status': 'known'},
  <String, Object?>{'origin': 'cd34e567890aab12', 'remote_id': 'vid-2',
    'title': 'Клип Б', 'synced_at': '', 'addr': '192.168.1.6:38574',
    'label': null, 'own_id': null, 'own_status': null},
];

Future<void> _pump(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 120));
}

Finder segmentsText(String text) => find.byWidgetPredicate(
    (Widget widget) => widget is Text && widget.data == text);

/// Ввод в поле кита: диалог держит фокус на выходе, и тестовому вводу нужен
/// кадр на подключение до текста (иначе текст теряется).
Future<void> enterField(WidgetTester tester, Finder field, String text) async {
  await tester.showKeyboard(field);
  await tester.pump();
  await tester.enterText(field, text);
  await tester.pump();
}

Future<void> pumpCard(WidgetTester tester, FakeFacade facade) async {
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(body: SingleChildScrollView(
      child: PeersCard(facade: facade,
          actionLabel: 'Профиль и поиск участников…'),
    )),
  ));
  await _pump(tester);
}

Future<void> openOverlay(WidgetTester tester) async {
  await tester.ensureVisible(segmentsText('Профиль и поиск участников…'));
  await tester.tap(segmentsText('Профиль и поиск участников…'));
  await _pump(tester);
  // Диалог открывается анимацией route: до её конца геометрия тела ещё
  // промежуточная, и ensureVisible кнопок ниже сдвинутой секции промахивался
  // бы мимо цели (факт шага 3: SAS-кнопка перестала попадать под тап).
  await tester.pumpAndSettle();
}

/// Тап по кнопке диалога (любой открытый route: оверлей участников или
/// вложенный вопрос) - предикат по кнопке с канонной подписью, чтобы
/// заголовок вложенного диалога не путался с кнопкой того же имени.
Future<void> tapInDialog(WidgetTester tester, String text) async {
  final Finder button = find.descendant(
      of: find.byType(Dialog),
      matching: find.byWidgetPredicate((Widget widget) {
        final Object? child = switch (widget) {
          OutlinedButton() => widget.child,
          FilledButton() => widget.child,
          TextButton() => widget.child,
          _ => null,
        };
        return child is Text && child.data == text;
      }));
  await Scrollable.ensureVisible(tester.element(button), alignment: 0.5);
  // Прокрутка применяется кадром: без него tap считает старую геометрию и
  // промахивается мимо цели в длинном теле.
  await tester.pump();
  await tester.tap(button);
  await tester.pumpAndSettle();
}

void main() {
  test('отпечаток, статус и подпись устройства - канон, выдуманных слов нет', () {
    expect(peerFpOf('AB12CD34E567890A'), 'ab12 cd34 e567 890a');
    expect(peerFpOf('abc'), kPeerDash,
        reason: 'короткий ключ назван «—» (канон meshFp), а не молча');
    expect(peerDeviceBadge(peerDevice('k', status: 'verified',
        verifiedAt: '2026-11-18T10:00:00', health: 'alive', path: 'LAN')),
        'подтверждено 2026-11-18 · жив · LAN');
    expect(peerDeviceBadge(peerDevice('k', status: 'revoked')),
        kPeerBadgeRevoked);
    expect(peerDeviceBadge(peerDevice('k', health: 'dead')),
        '$kPeerBadgeTofu$kPeerHealthDead');
    final String status = peerStatusText(peerFixture());
    expect(status,
        'узлов в DHT: 5 · внешний IP: ещё не выучен · UPnP: не найден · '
        'объявлен ник «мок ник» (приняли 3) · '
        'LAN-приветствий получено: 0 (соседи по сети не видны) · '
        'strict: выкл · mDNS: выключен',
        reason: 'строка диагностики канона (app.js: peerStatusText) собрана неверно');
    expect(peerStatusText(peerFixture(helloRx: 2, strict: true, accepted: 0,
        mdns: <String, Object?>{'available': false, 'running': false, 'found': 0})),
        'узлов в DHT: 5 · внешний IP: ещё не выучен · UPnP: не найден · '
        'объявлен ник «мок ник» (пока не приняли) · '
        'LAN-приветствий получено: 2 · strict: вкл - только подтверждённые устройства · '
        'mDNS: zeroconf не установлена (pip install zeroconf)');
    expect(peerProbeLine(<String, Object?>{'error': 'канал не открылся'}),
        'канал не открылся', reason: 'отказ пробы печатается текстом бэкенка (§8)');
    expect(peerProbeLine(<String, Object?>{'fingerprint': 'ab cd ef gh',
      'new_pin': true}), 'канал открыт, ключ ab cd ef gh (первый контакт - запомнен)');
    expect(peerProbeLine(<String, Object?>{'fingerprint': 'ab cd ef gh',
      'trust': 'verified', 'revoked': true}),
        'канал открыт, ключ ab cd ef gh · подтверждён · ДОВЕРИЕ ОТОЗВАНО');
    for (final String caption in kPeerBlocksNotBuilt.values) {
      expect(RegExp('волна W\\d').hasMatch(caption), true,
          reason: 'остаточок диалога участников не назван волной: §8');
    }
  });

  testWidgets('поля карточки - NeumorphicTextField, ввод доходит до цели',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    for (final String key in <String>[
      'peer-nick',
      'peer-query',
      'catalog-query',
      'peer-label-ab12cd34e567890a',
    ]) {
      final Finder field = find.byKey(ValueKey<String>(key));
      expect(field, findsOneWidget);
      expect(tester.widget(field), isA<NeumorphicTextField>(),
          reason: 'поле $key не на неоморфном материале кита');
    }
    final Finder query = find.byKey(const ValueKey<String>('peer-query'));
    await enterField(tester, query, 'Мок Ник');
    expect(find.text('Мок Ник'), findsWidgets,
        reason: 'ввод в поле кита не дошёл до контроллера');
    await enterField(tester, query, 'а' * 40);
    final EditableText queryText = tester.widget(
        find.descendant(of: query, matching: find.byType(EditableText)));
    expect(queryText.controller.text.length, 32,
        reason: 'предел длины канона потерян при переводе на поле кита');
  });

  testWidgets('секции - неоморфные группы, строки плоские с разделителями',
      (tester) async {
    final facade = FakeFacade(
      scopes: kMeshOnlyScopes,
      peerProfile: peerFixture(devices: <Map<String, Object?>>[
        peerDevice('ab12cd34e567890a', lastAddr: '192.168.1.5:38574'),
        peerDevice('cd34e567890aab12', lastAddr: '192.168.1.6:38574'),
      ]),
      catalogRows: kCatalogRows,
    );
    await pumpCard(tester, facade);
    await openOverlay(tester);
    Finder groupOf(String label) => find.ancestor(
        of: find.text(label), matching: find.byType(NeumorphicSurface));
    for (final String label in <String>[
      kPeerNickLabel,
      kPeerTrustLabel,
      kPeerFindLabel,
      kPeerCatalogLabel,
    ]) {
      final Finder group = groupOf(label);
      expect(group, findsWidgets,
          reason: 'секция «$label» не лежит на неоморфной поверхности');
      expect(tester.widget<NeumorphicSurface>(group.first).depth,
          NeumorphicDepth.raised,
          reason: 'секция «$label» не выпуклая группа');
    }
    expect(
        find.descendant(
            of: groupOf(kPeerTrustLabel).first, matching: find.byType(Divider)),
        findsOneWidget,
        reason: 'две строки устройств слиплись без разделителя');
    await tapInDialog(tester, kPeerCatalogSearchButton);
    final Finder catalog = groupOf(kPeerCatalogLabel).first;
    expect(
        find.descendant(of: catalog, matching: find.byType(Divider)),
        findsOneWidget,
        reason: 'строки зеркала не разделены плоской линией');
  });

  testWidgets('SAS и разрушительное подтверждение остаются жёсткими',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    const String pubkey = 'ab12cd34e567890a';
    final Finder begin = find.byKey(const ValueKey<String>('sas-begin-$pubkey'));
    await tester.ensureVisible(begin);
    await tester.tap(begin);
    await _pump(tester);
    final Finder words = find.byKey(const ValueKey<String>('sas-words'));
    expect(words, findsOneWidget);
    final Finder nearest = find
        .ancestor(of: words, matching: find.byType(NeumorphicSurface))
        .first;
    expect(tester.widget<NeumorphicSurface>(nearest).depth,
        NeumorphicDepth.inset,
        reason: 'SAS перенесена в выпуклую группу мягкого материала');
    await tapInDialog(tester, kPeerVerifyButton);
    final Finder confirm = find.ancestor(
        of: find.text(kPeerVerifyQuestion), matching: find.byType(Dialog));
    expect(confirm, findsOneWidget);
    expect(find.descendant(of: confirm, matching: find.byType(NeumorphicSurface)),
        findsNothing,
        reason: 'разрушительное подтверждение получило мягкий материал');
    expect(find.descendant(of: confirm, matching: find.byType(MotionFade)),
        findsNothing,
        reason: 'разрушительное подтверждение анимируется (DESIGN-MOTION §6)');
  });

  testWidgets('reduced motion: появление результатов без длительности',
      (tester) async {
    final facade = FakeFacade(
        scopes: kMeshOnlyScopes,
        peerProfile: kProfileTofu,
        nickResults: kSearchResults,
        nickFound: 1);
    tester.binding.platformDispatcher.accessibilityFeaturesTestValue =
        const FakeAccessibilityFeatures(disableAnimations: true);
    addTearDown(
        tester.binding.platformDispatcher.clearAccessibilityFeaturesTestValue);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await enterField(tester,
        find.byKey(const ValueKey<String>('peer-query')), 'Мок Ник');
    await tapInDialog(tester, kPeerFindButton);
    final Finder fade = find
        .ancestor(
            of: find.text('203.0.113.7:38574'),
            matching: find.byType(MotionFade))
        .first;
    final TweenAnimationBuilder<double> tween = tester.widget(find
        .descendant(
            of: fade, matching: find.byType(TweenAnimationBuilder<double>))
        .first);
    expect(tween.duration, Duration.zero,
        reason: 'reduced motion не сократил появление результатов');
  });

  testWidgets('право mesh подписано до запроса (§4)', (tester) async {
    final facade = FakeFacade(scopes: const <String>['read']);
    await pumpCard(tester, facade);
    await tester.ensureVisible(segmentsText('Профиль и поиск участников…'));
    await tester.tap(segmentsText('Профиль и поиск участников…'));
    await _pump(tester);
    expect(find.byType(Dialog), findsNothing);
    expect(facade.peerRequests.isEmpty, true,
        reason: 'peer_profile ушёл без права mesh: панель читала бы чужой ключ');
    expect(find.textContaining('право не выдано сервером'), findsOneWidget,
        reason: 'отказ права не назван текстом i18n http.scope');
  });

  testWidgets('до ответа сервера тело называет чтение профиля (§8)',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerPending: true);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    expect(find.text(kPeerLoading), findsOneWidget,
        reason: 'пустой диалог до ответа выглядит профилем (§8)');
    facade.peerPendingCompleter!.complete(kProfileTofu);
    await _pump(tester);
    expect(find.text(kPeerLoading), findsNothing);
    expect(find.text(kPeerNickLabel), findsOneWidget);
    expect(find.text(kPeerNickHint), findsOneWidget,
        reason: 'хинт ника канона не назван: человек не знает, что уходит наружу');
    expect(find.text(kPeerFpLabel), findsOneWidget);
    expect(find.text(kPeerTrustLabel), findsOneWidget);
    expect(find.text('ab12 cd34 e567 890a'), findsWidgets,
        reason: 'отпечаток профиля канона не показан');
    expect(find.textContaining('узлов в DHT: 5'), findsOneWidget,
        reason: 'строка диагностики канона не названа (§8)');
  });

  testWidgets('отказ профиля назван текстом бэкенка, молчания нет',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes,
        peerProfileRefusal: 'ключ идентичности не создан');
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await _pump(tester);
    expect(find.textContaining('ключ идентичности не создан'), findsOneWidget,
        reason: 'отказ peer_profile показан молча (§8)');
    expect(find.text(kPeerLoading), findsNothing,
        reason: '«Читаю профиль…» висит после отказа: отказ не назван');
  });

  testWidgets('пустой список устройств назван подписью канона', (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes,
        peerProfile: peerFixture(devices: const <Map<String, Object?>>[]));
    await pumpCard(tester, facade);
    await openOverlay(tester);
    expect(find.text(kPeerDevicesEmpty), findsOneWidget,
        reason: 'пустой реестр из молчания выглядел бы «нет участников» (§8)');
  });

  testWidgets('подтверждение сверки: тело канона, вход на «Отклонить», цель verify',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    expect(find.text('запомнено автоматически (TOFU) · жив · LAN'), findsOneWidget,
        reason: 'подпись устройства канона не названа (§8)');
    expect(find.text('без имени'), findsOneWidget,
        reason: 'устройство без имени молча: канон называет «без имени»');
    await tester.ensureVisible(segmentsText('192.168.1.5:38574 · LAN'));
    await tapInDialog(tester, kPeerVerifyButton);
    expect(find.text(kPeerVerifyQuestion), findsOneWidget,
        reason: 'вопрос подтверждения канона не назван: решение человека (§3.8)');
    expect(find.text(kPeerCancel), findsOneWidget);
    expect(find.text(kPeerOk), findsOneWidget);
    // Вход - выход (§3.8): тап по «Отмена» не проводит цель.
    await tapInDialog(tester, kPeerCancel);
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        isNot(contains('trust_op')),
        reason: 'trust_op ушёл после отклонения подтверждения (§3.8)');
    await tapInDialog(tester, kPeerVerifyButton);
    await tapInDialog(tester, kPeerOk);
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        contains('trust_op'));
    final sent = facade.peerRequests
        .firstWhere((Map<String, Object?> r) => r['name'] == 'trust_op');
    expect((sent['request'] as Map<String, Object?>)['op'], 'verify',
        reason: 'форма тела не {op, pubkey} (app/gui.py: trust_op)');
    expect((sent['request'] as Map<String, Object?>)['pubkey'],
        'ab12cd34e567890a');
    expect(find.textContaining('подтверждено 2026-11-18'), findsOneWidget,
        reason: 'список не перечитан после подтверждения: badge остался бы TOFU');
    expect(find.text(kPeerDoneToast), findsOneWidget,
        reason: 'сводка канона («Готово») не названа (§8)');
    expect(find.text(kPeerRevokeButton), findsOneWidget,
        reason: 'у подтверждённого устройства нет «Отозвать доверие…» (канон)');
  });

  testWidgets('отзыв и возвращение доверия: тело {op}, сводки названы',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileVerified);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    expect(find.text('подтверждено 2026-11-18 · молчит (проба)'), findsOneWidget,
        reason: 'подписи статуса и здоровья канона не собраны (§8)');
    expect(find.text('ноут друга'), findsNWidgets(2),
        reason: 'имя устройства не показано (метка строки и поле имени - оба канонны)');
    await tapInDialog(tester, kPeerRevokeButton);
    expect(find.text(kPeerRevokeQuestion), findsOneWidget,
        reason: 'вопрос отзыва канона не назван (§3.8)');
    await tapInDialog(tester, kPeerCancel);
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        isNot(contains('trust_op')));
    await tapInDialog(tester, kPeerRevokeButton);
    await tapInDialog(tester, kPeerOk);
    final sent = facade.peerRequests
        .firstWhere((Map<String, Object?> r) => r['name'] == 'trust_op');
    expect((sent['request'] as Map<String, Object?>)['op'], 'revoke');
    expect(find.textContaining('отозвано - манифесты и файлы не принимаем'),
        findsOneWidget,
        reason: 'отзыв не перечитан: барьер восстановления выглядел бы снятым (§8)');
    expect(find.text(kPeerRestoreButton), findsOneWidget,
        reason: 'у отозванного устройства нет «Вернуть доверие» (канон)');
    // Возвращение доверия - прямая цель без подтверждения (тот же канон).
    await tapInDialog(tester, kPeerRestoreButton);
    expect(find.textContaining(kPeerBadgeTofu), findsOneWidget,
        reason: 'возвращение не перечитано: устройство осталось бы отозванным');
  });

  testWidgets('забыть устройство: подтверждение, {op forget}, строка уходит',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tapInDialog(tester, kPeerForgetButton);
    expect(find.text(kPeerForgetQuestion), findsOneWidget,
        reason: 'вопрос забытия канона не назван (§3.8)');
    await tapInDialog(tester, kPeerCancel);
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        isNot(contains('trust_op')));
    await tapInDialog(tester, kPeerForgetButton);
    await tapInDialog(tester, kPeerOk);
    final sent = facade.peerRequests
        .firstWhere((Map<String, Object?> r) => r['name'] == 'trust_op');
    expect((sent['request'] as Map<String, Object?>)['op'], 'forget');
    expect(find.textContaining(kPeerBadgeTofu), findsNothing,
        reason: 'забытое устройство осталось в списке: карточка не перечитала профиль');
    expect(find.text(kPeerDevicesEmpty), findsOneWidget,
        reason: 'пустой реестр после забытия не назван подписью канона (§8)');
  });

  testWidgets('имя устройства: {op label} без сводки, перечитывание списка',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    final field = find.byKey(const ValueKey<String>('peer-label-ab12cd34e567890a'));
    await tester.ensureVisible(field);
    await enterField(tester, field, 'коробка в мастерской');
    await tapInDialog(tester, kPeerLabelButton);
    final sent = facade.peerRequests
        .firstWhere((Map<String, Object?> r) => r['name'] == 'trust_op');
    expect((sent['request'] as Map<String, Object?>)['op'], 'label');
    expect((sent['request'] as Map<String, Object?>)['label'],
        'коробка в мастерской',
        reason: 'имя не ушло в поле label (app/gui.py: trust_op label)');
    expect(find.text('коробка в мастерской'), findsNWidgets(2),
        reason: 'список не перечитан после имени: метка осталась бы «без имени»');
    expect(find.text(kPeerDoneToast), findsNothing,
        reason: 'сводка «Готово» для имени: канон её не печатает (без текста молча)');
  });

  testWidgets('диагностика: отчёт бэкенка и пустой отчёт названы',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu,
        doctorReport: 'порт входящий открыт, DHT: 5 узлов');
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tapInDialog(tester, kPeerDoctorButton);
    expect(find.text('порт входящий открыт, DHT: 5 узлов'), findsOneWidget,
        reason: 'отчёт device_doctor не показан текстом бэкенка (§8)');
    await tapInDialog(tester, kPeerOk);
    await tapInDialog(tester, kPeerClose);
    final empty = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, empty);
    await openOverlay(tester);
    await tapInDialog(tester, kPeerDoctorButton);
    expect(find.text(kPeerReportEmpty), findsOneWidget,
        reason: 'пустой отчёт молча: канон называет «Отчёт пуст» (§8)');
  });

  testWidgets('ник: save_setting под server_config, сводка канона',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    final field = find.byKey(const ValueKey<String>('peer-nick'));
    await tester.ensureVisible(field);
    await enterField(tester, field, 'Иван Петров');
    await tapInDialog(tester, kPeerNickSave);
    final saved = facade.savedSettings.last;
    expect(saved['key'], 'mesh_nick',
        reason: 'запись ника идёт не целью save_setting с ключом mesh_nick');
    expect(saved['value'], 'Иван Петров');
    expect(find.text('Ник сохранён и объявлен в каталоге'), findsOneWidget,
        reason: 'сводка канона (app.js:7395-7396) не названа (§8)');
    await tapInDialog(tester, kPeerClose);
    final off = FakeFacade(scopes: kMeshScopes,
        peerProfile: peerFixture(enabled: false, devices: const []));
    await pumpCard(tester, off);
    await openOverlay(tester);
    expect(find.text(kPeerParticipationOff), findsOneWidget,
        reason: 'выключенное участие не названо канонной подписью (§8)');
    await tapInDialog(tester, kPeerNickSave);
    expect(find.text('Ник сохранён'), findsOneWidget,
        reason: 'сводка без объявления не названа: ник не объявится (§8)');
    expect(find.textContaining(' и объявлен в каталоге'), findsNothing);
  });

  testWidgets('отказ записи ника назван текстом бэкенка (§8)', (tester) async {
    final facade = FakeFacade(scopes: kMeshScopes, peerProfile: kProfileTofu,
        persistError: 'настройка mesh_nick не принята: пустой ник');
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tapInDialog(tester, kPeerNickSave);
    expect(find.textContaining('не принята: пустой ник'), findsOneWidget,
        reason: 'отказ save_setting показан молча (§8)');
  });

  testWidgets('поиск: проводка {query}, строки результатов, проба адреса',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu,
        nickResults: kSearchResults, nickFound: 1);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    expect(find.text(kPeerFindLabel), findsOneWidget,
        reason: 'секция поиска канона не названа (§8)');
    final hint = find.textContaining('собеседник набирает ваш ник ровно');
    expect(hint, findsOneWidget,
        reason: 'хинт поиска канона не показан: поиск точный не назван (§8)');
    final query = find.byKey(const ValueKey<String>('peer-query'));
    await tester.ensureVisible(query);
    await enterField(tester, query, 'Мок Ник');
    await tapInDialog(tester, kPeerFindButton);
    final sent = facade.peerRequests
        .firstWhere((Map<String, Object?> r) => r['name'] == 'nick_search');
    expect((sent['request'] as Map<String, Object?>)['query'], 'Мок Ник',
        reason: 'форма тела nick_search не {query} (app.js:7406)');
    expect(find.text('Мок Ник'), findsNWidgets(2),
        reason: 'ник результата и поля поиска не названы: поле и строка (§8)');
    expect(find.text('203.0.113.7:38574'), findsOneWidget,
        reason: 'адрес результата не назван (канон строка поиска)');
    expect(find.text(kPeerProbeFooter), findsOneWidget,
        reason: 'подпись «Проверить адрес» канона не названа (§8)');
    await tapInDialog(tester, kPeerProbeButton);
    final probe = facade.peerRequests
        .firstWhere((Map<String, Object?> r) => r['name'] == 'nick_probe');
    expect((probe['request'] as Map<String, Object?>)['addr'], '203.0.113.7:38574');
    expect((probe['request'] as Map<String, Object?>)['pubkey'], 'ab12cd34e567890a');
    expect(find.textContaining('канал открыт, ключ'), findsOneWidget,
        reason: 'результат пробы не назван текстом бэкенка (§8)');
    expect(find.textContaining('(первый контакт - запомнен)'), findsOneWidget,
        reason: 'первый контакт не назван канонной подписью (§8)');
  });

  testWidgets('отказ поиска назван, пустые ветки различаются (§8)',
      (tester) async {
    final refused = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu,
        nickSearchRefusal: 'DHT не поднята: включите участие');
    await pumpCard(tester, refused);
    await openOverlay(tester);
    await tapInDialog(tester, kPeerFindButton);
    expect(find.textContaining('DHT не поднята'), findsOneWidget,
        reason: 'отказ nick_search показан молча (§8)');
    await tapInDialog(tester, kPeerClose);
    final foundNoChannel = FakeFacade(scopes: kMeshOnlyScopes,
        peerProfile: kProfileTofu, nickFound: 3);
    await pumpCard(tester, foundNoChannel);
    await openOverlay(tester);
    await tapInDialog(tester, kPeerFindButton);
    expect(find.textContaining('DHT нашла адресов: 3'), findsOneWidget,
        reason: 'адреса даны, но канал не прошёл - болезнь названа отдельно (§8)');
    expect(find.text(kPeerNoAddresses), findsNothing,
        reason: 'обе пустые ветки поиска выглядели одинаково (§8)');
    await tapInDialog(tester, kPeerClose);
    final none = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, none);
    await openOverlay(tester);
    await tapInDialog(tester, kPeerFindButton);
    expect(find.text(kPeerNoAddresses), findsOneWidget,
        reason: 'ветка «адресов нет» канона не названа (§8)');
  });

  testWidgets('остаточков нет: капшоны пусты, статус wormhole читается при открытии',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    expect(kPeerBlocksNotBuilt, isEmpty,
        reason: 'wormhole построен (шаг 4) - капшон остаточка лгал бы (§8)');
    expect(kPeerNotBuiltTargets, isEmpty,
        reason: 'все цели диалога проводятся - список остаточков не пуст');
    expect(find.textContaining('не построена: волна W3c шаг 4'), findsNothing,
        reason: 'секция wormhole построена, а капшон остался бы (§8)');
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        contains('wormhole_status'),
        reason: 'статус не прочитан при открытии (канон app.js:1859-1862)');
    expect(find.text(kPeerWormholeLabel), findsOneWidget,
        reason: 'секция канона «Разовая передача по коду» не названа (§8)');
    expect(find.textContaining(kPeerWormholeNotInstalled), findsOneWidget,
        reason: 'не установленный wormhole не назван канонной подписью (§8)');
    expect(find.text(kPeerWormholeSetupButton), findsOneWidget);
    expect(find.byKey(const ValueKey<String>('wormhole-path')), findsNothing,
        reason: 'поля передачи нарисованы без установленного wormhole');
  });

  testWidgets('wormhole: установка только по согласию (§3.7), право server_config',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    final Finder setup = find.byKey(const ValueKey<String>('wormhole-setup'));
    await tester.ensureVisible(setup);
    await tester.tap(setup);
    await tester.pumpAndSettle();
    expect(find.text(kPeerWormholeSetupQuestion), findsOneWidget,
        reason: 'вопрос согласия на установку пакетов не назван (§3.7)');
    await tapInDialog(tester, kPeerCancel);
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        isNot(contains('wormhole_setup')),
        reason: 'установка ушла без согласия человека (§3.7)');
    await tester.tap(setup);
    await tester.pumpAndSettle();
    await tapInDialog(tester, kPeerOk);
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        contains('wormhole_setup'));
    expect(find.text(kPeerWormholeSetupStarted), findsOneWidget,
        reason: 'успех установки не назван сводкой канона (§8)');
    expect(find.text(kPeerWormholeBusy), findsOneWidget,
        reason: 'ход установки не назван строкой канона (§8)');
  });

  testWidgets('wormhole: без права server_config установка не уходит (§4)',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    final Finder setup = find.byKey(const ValueKey<String>('wormhole-setup'));
    await tester.ensureVisible(setup);
    await tester.tap(setup);
    await tester.pumpAndSettle();
    expect(find.textContaining('право не выдано сервером'), findsOneWidget,
        reason: 'отказ права server_config не назван текстом i18n http.scope');
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        isNot(contains('wormhole_setup')));
  });

  testWidgets('wormhole: отказ статуса назван причиной, а не молчанием',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu,
        wormholeStatusRefusal: 'сеть недоступна');
    await pumpCard(tester, facade);
    await openOverlay(tester);
    expect(find.text('сеть недоступна'), findsOneWidget,
        reason: 'канон глотает отказ статуса, но §8 запрещает молчание');
    expect(find.text(kPeerWormholeLabel), findsNothing,
        reason: 'секция нарисована без статуса - состояние выдумано');
  });

  testWidgets('карточка встроена в карточку настроек и заглушек виджетов нет',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshScopes, peerProfile: kProfileTofu);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade)),
    ));
    await _pump(tester);
    expect(find.byType(PeersCard), findsOneWidget,
        reason: 'transient-виджет участников не построен: §8 и §4 не видны');
    expect(find.text('Профиль и поиск участников…'), findsOneWidget,
        reason: 'подпись кнопки из схемы (action_label) не напечатана');
    expect(kSettingsWidgetsBuilt.contains('_peers'), true);
    expect(kSettingsWidgetsNotBuilt.containsKey('_peers'), false,
        reason: 'построенный виджет имеет заглушку - она пряжет карточку');
    expect(kSettingsWidgetsNotBuilt.length, 0,
        reason: 'заглушек transient-виджетов не 0: список схемы потерян молча');
  });

  testWidgets('SAS: формат уходит в trust_sas_begin, показ и подтверждение',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    const String pubkey = 'ab12cd34e567890a';
    final Finder begin = find.byKey(const ValueKey<String>('sas-begin-$pubkey'));
    await tester.ensureVisible(begin);
    await tester.tap(begin);
    await _pump(tester);
    final Map<String, Object?> sent = facade.peerRequests
        .firstWhere((Map<String, Object?> r) => r['name'] == 'trust_sas_begin');
    expect(sent['request'], <String, Object?>{
      'addr': '192.168.1.5:38574', 'method': 'words',
    }, reason: 'тело trust_sas_begin не {addr, method} (app/gui.py:3848-3854)');
    expect(find.byKey(const ValueKey<String>('sas-words')), findsOneWidget,
        reason: 'показ SAS-слов не отрисован после ответа');
    await tester.ensureVisible(find.byKey(const ValueKey<String>('sas-confirm')));
    await tester.tap(find.byKey(const ValueKey<String>('sas-confirm')));
    await _pump(tester);
    final Map<String, Object?> confirmed = facade.peerRequests
        .firstWhere((Map<String, Object?> r) => r['name'] == 'trust_sas_confirm');
    expect((confirmed['request'] as Map<String, Object?>)['pubkey'], pubkey,
        reason: 'подтверждение ушло не тем ключом: сверка без адресата');
    expect(find.text(kSasConfirmed), findsOneWidget);
  });

  testWidgets('SAS: «Не совпало» не подтверждает устройство', (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    const String pubkey = 'ab12cd34e567890a';
    await tester.ensureVisible(
        find.byKey(const ValueKey<String>('sas-begin-$pubkey')));
    await tester.tap(find.byKey(const ValueKey<String>('sas-begin-$pubkey')));
    await _pump(tester);
    await tester.ensureVisible(find.byKey(const ValueKey<String>('sas-cancel')));
    await tester.tap(find.byKey(const ValueKey<String>('sas-cancel')));
    await _pump(tester);
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        isNot(contains('trust_sas_confirm')),
        reason: 'отмена сверки подтвердила устройство - человек решает, а не диалог');
    expect(find.text(kSasCancelled), findsOneWidget);
  });

  testWidgets('SAS без адреса устройства назван, запрос не уходит',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes,
        peerProfile: peerFixture(devices: <Map<String, Object?>>[
          peerDevice('ab12cd34e567890a'),
        ]));
    await pumpCard(tester, facade);
    await openOverlay(tester);
    const String pubkey = 'ab12cd34e567890a';
    await tester.ensureVisible(
        find.byKey(const ValueKey<String>('sas-begin-$pubkey')));
    await tester.tap(find.byKey(const ValueKey<String>('sas-begin-$pubkey')));
    await _pump(tester);
    expect(find.text(kSasNoAddr), findsOneWidget,
        reason: 'без адреса сверка не начинается - это должно быть сказано');
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        isNot(contains('trust_sas_begin')));
  });

  testWidgets('каталоги: «Обновить каталоги» под правом mesh и сводка канона',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu,
        catalogRefreshFetched: 2);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tester.ensureVisible(segmentsText(kPeerCatalogRefreshButton));
    await tapInDialog(tester, kPeerCatalogRefreshButton);
    final sent = facade.peerRequests
        .firstWhere((Map<String, Object?> r) => r['name'] == 'catalog_refresh');
    expect(sent['request'], isNull,
        reason: 'у канона аргумента нет (call("catalog_refresh"), app.js:7521)');
    expect(find.text('${kPeerCatalogRefreshToast}2'), findsOneWidget,
        reason: 'сводка канона «Каталогов обновлено: N» не названа (§8)');
    expect(facade.peerRequests
        .where((Map<String, Object?> r) => r['name'] == 'peer_profile').length,
        greaterThan(1),
        reason: 'профиль не перечитан после обновления (канон openPeerOverlay)');
  });

  testWidgets('каталоги: поиск {query}, строки зеркала и обе кнопки',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu,
        catalogRows: kCatalogRows,
        catalogOrigins: <Map<String, Object?>>[
          <String, Object?>{'origin': 'ab12cd34e567890a', 'entries': 2,
            'label': 'ноут друга'},
        ]);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    expect(find.textContaining('Зеркала: ноут друга · 2 строк'), findsOneWidget,
        reason: 'список зеркал профиля не назван (канон catalogSectionHtml)');
    final query = find.byKey(const ValueKey<String>('catalog-query'));
    await tester.ensureVisible(query);
    await enterField(tester, query, 'Клип');
    await tapInDialog(tester, kPeerCatalogSearchButton);
    final sent = facade.peerRequests
        .firstWhere((Map<String, Object?> r) => r['name'] == 'catalog_list');
    expect((sent['request'] as Map<String, Object?>)['query'], 'Клип',
        reason: 'форма тела catalog_list не {query} (app.js:7535)');
    expect(find.text('Клип А'), findsOneWidget);
    expect(find.text('Клип Б'), findsOneWidget);
    expect(find.text(kPeerCatalogRestoreButton), findsOneWidget,
        reason: 'у своей строки нет «Восстановить…» (канон own_id)');
    expect(find.text(kPeerCatalogFriendButton), findsOneWidget,
        reason: 'у чужой строки нет «Забрать у друга…» (канон без own_id)');
    expect(find.text('ноут друга · синк 2026-12-01'), findsOneWidget,
        reason: 'метка автора и дата синка канона не названы (§8)');
    expect(find.textContaining(kPeerCatalogNotMine), findsOneWidget,
        reason: 'чужая строка не названа «нет в моём индексе» (§8)');
  });

  testWidgets('каталоги: восстановление своей строки - вопрос и тело канона',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu,
        catalogRows: kCatalogRows);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tester.ensureVisible(segmentsText(kPeerCatalogSearchButton));
    await tapInDialog(tester, kPeerCatalogSearchButton);
    await tester.ensureVisible(segmentsText(kPeerCatalogRestoreButton));
    await tapInDialog(tester, kPeerCatalogRestoreButton);
    expect(find.text(kPeerCatalogRestoreQuestion), findsOneWidget,
        reason: 'вопрос восстановления канона не назван (§3.8)');
    await tapInDialog(tester, kPeerCancel);
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        isNot(contains('catalog_restore')),
        reason: 'catalog_restore ушёл после отклонения вопроса (§3.8)');
    await tapInDialog(tester, kPeerCatalogRestoreButton);
    await tapInDialog(tester, kPeerOk);
    final sent = facade.peerRequests
        .firstWhere((Map<String, Object?> r) => r['name'] == 'catalog_restore');
    expect(sent['request'], <String, Object?>{
      'remote_id': 'vid-1', 'origin': 'ab12cd34e567890a',
      'addr': '192.168.1.5:38574',
    }, reason: 'тело catalog_restore не по форме mesh_catalog.py');
    expect(find.text('$kPeerCatalogRestoreToastКлип А'), findsOneWidget,
        reason: 'сводка восстановления не названа (§8)');
  });

  testWidgets('каталоги: забор у друга - вопрос и {remote_id, origin, addr, title}',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu,
        catalogRows: kCatalogRows);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tester.ensureVisible(segmentsText(kPeerCatalogSearchButton));
    await tapInDialog(tester, kPeerCatalogSearchButton);
    await tester.ensureVisible(segmentsText(kPeerCatalogFriendButton));
    await tapInDialog(tester, kPeerCatalogFriendButton);
    expect(find.text(kPeerCatalogFriendQuestion), findsOneWidget,
        reason: 'вопрос забора чужой строки канона не назван (§3.8)');
    await tapInDialog(tester, kPeerOk);
    final sent = facade.peerRequests.firstWhere(
        (Map<String, Object?> r) => r['name'] == 'catalog_restore_friend');
    expect(sent['request'], <String, Object?>{
      'remote_id': 'vid-2', 'origin': 'cd34e567890aab12',
      'addr': '192.168.1.6:38574', 'title': 'Клип Б',
    }, reason: 'тело catalog_restore_friend не по форме mesh_catalog.py');
    expect(find.text('$kPeerCatalogFriendToastКлип Б'), findsOneWidget,
        reason: 'сводка забора у друга не названа (§8)');
  });

  testWidgets('каталоги: отказ назван текстом бэкенка (§8)', (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu,
        catalogRefusal: 'Участие в mesh выключено в настройках (секция Mesh)');
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tester.ensureVisible(segmentsText(kPeerCatalogRefreshButton));
    await tapInDialog(tester, kPeerCatalogRefreshButton);
    expect(find.textContaining('Участие в mesh выключено'), findsOneWidget,
        reason: 'отказ catalog_refresh показан молча (§8)');
  });

  testWidgets('каталоги: пустой список назван подписью канона', (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tester.ensureVisible(segmentsText(kPeerCatalogSearchButton));
    await tapInDialog(tester, kPeerCatalogSearchButton);
    expect(find.text(kPeerCatalogEmptyRows), findsOneWidget,
        reason: 'пустой ответ catalog_list молчит: канон называет пустоту (§8)');
  });

  testWidgets('wormhole установлен: отправка {path} под mesh и вопрос канона',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshScopes, peerProfile: kProfileTofu,
        wormholeInstalled: true, firstSendAccepted: true);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    expect(find.textContaining(kPeerWormholeInstalled), findsOneWidget,
        reason: 'установленный wormhole не назван канонной подписью (§8)');
    // Пустой путь назван до запроса (канон app.js:7585).
    await tester.ensureVisible(find.byKey(const ValueKey<String>('wormhole-send')));
    await tapInDialog(tester, kPeerWormholeSendButton);
    expect(find.text(kPeerWormholePathMissing), findsOneWidget);
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        isNot(contains('wormhole_send')),
        reason: 'пустой путь ушёл на сервер - канон отказывает до запроса');
    final Finder path = find.byKey(const ValueKey<String>('wormhole-path'));
    await tester.ensureVisible(path);
    await enterField(tester, path, r'D:\видео\клип.mp4');
    await tapInDialog(tester, kPeerWormholeSendButton);
    expect(find.text(kPeerWormholeSendQuestion), findsOneWidget,
        reason: 'вопрос отправки канона не назван (§3.8)');
    await tapInDialog(tester, kPeerCancel);
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        isNot(contains('wormhole_send')),
        reason: 'wormhole_send ушёл после отклонения вопроса');
    await tapInDialog(tester, kPeerWormholeSendButton);
    await tapInDialog(tester, kPeerOk);
    final sent = facade.peerRequests.firstWhere(
        (Map<String, Object?> r) => r['name'] == 'wormhole_send');
    expect(sent['request'], <String, Object?>{'path': r'D:\видео\клип.mp4'},
        reason: 'тело wormhole_send не {path} (app/api/wormhole.py)');
    expect(find.text(kPeerWormholeSendStarted), findsOneWidget,
        reason: 'успех отправки не назван сводкой канона (§8)');
  });

  testWidgets('wormhole: need_confirm - текст сервера, legal_accept и повтор',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshScopes, peerProfile: kProfileTofu,
        wormholeInstalled: true);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    final Finder path = find.byKey(const ValueKey<String>('wormhole-path'));
    await tester.ensureVisible(path);
    await enterField(tester, path, r'D:\видео\клип.mp4');
    await tapInDialog(tester, kPeerWormholeSendButton);
    await tapInDialog(tester, kPeerOk);
    expect(find.textContaining('Вы передаёте файл ДРУГОМУ ЛИЦУ'),
        findsOneWidget,
        reason: 'текст сервера о правах на файл не показан (LEG-3, §8)');
    await tapInDialog(tester, kPeerCancel);
    expect(find.text(kPeerWormholeSendCancelled), findsOneWidget);
    expect(facade.legalRequests, isEmpty,
        reason: 'отказ от предупреждения не должен фиксировать согласие');
    // Согласие: legal_accept {first_send} под queue, затем повтор цели.
    await tapInDialog(tester, kPeerWormholeSendButton);
    await tapInDialog(tester, kPeerOk);
    await tapInDialog(tester, kPeerOk);
    expect(facade.legalRequests.single['request'],
        <String, Object?>{'first_send': true},
        reason: 'согласие LEG-3 не отправлено канонной формой {first_send}');
    expect(facade.peerRequests
        .where((Map<String, Object?> r) => r['name'] == 'wormhole_send').length,
        3,
        reason: 'после legal_accept отправка не повторена (канон whDoSend)');
    expect(find.text(kPeerWormholeSendStarted), findsOneWidget);
  });

  testWidgets('wormhole: приём {code} под mesh, код не повторяется сводкой',
      (tester) async {
    final facade = FakeFacade(scopes: kMeshOnlyScopes, peerProfile: kProfileTofu,
        wormholeInstalled: true);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tester.ensureVisible(
        find.byKey(const ValueKey<String>('wormhole-receive')));
    await tapInDialog(tester, kPeerWormholeReceiveButton);
    expect(find.text(kPeerWormholeCodeMissing), findsOneWidget);
    expect(facade.peerRequests.map((Map<String, Object?> r) => r['name']),
        isNot(contains('wormhole_receive')));
    const String code = '3-сова-мост';
    await enterField(
        tester, find.byKey(const ValueKey<String>('wormhole-code')), code);
    await tapInDialog(tester, kPeerWormholeReceiveButton);
    final sent = facade.peerRequests.firstWhere(
        (Map<String, Object?> r) => r['name'] == 'wormhole_receive');
    expect(sent['request'], <String, Object?>{'code': code},
        reason: 'тело wormhole_receive не {code} (app/api/wormhole.py)');
    expect(find.text(kPeerWormholeReceiveStarted), findsOneWidget);
    final Iterable<String> texts = tester
        .widgetList<Text>(find.byType(Text))
        .map((Text widget) => widget.data ?? '');
    expect(texts.any((String text) => text.contains(code)), false,
        reason: 'код передачи повторён текстом - он уходит только телом запроса');
  });
}
