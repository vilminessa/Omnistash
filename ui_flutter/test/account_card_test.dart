/// Карточка аккаунтов Google и OAuth (W3b, шаг 5): список из poll полем
/// `account`, право `accounts` подписано до каждой цели, OAuth начинается
/// только по явному нажатию в оверлее (не при открытии), ход цикла читается
/// `oauth_status` текстом сервера, куки приходят содержимым в запросе (§2:
/// окон входа нет), пустое содержимое и busy отказывают текстом бэкенка,
/// сводки названы, а не молчанием (§8); вход оверлея - «Закрыть» (§3.8).
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/account_card.dart';
import 'package:omnistash_ui/settings.dart';
import 'package:omnistash_ui/video_card.dart' show shortTimeOf;

import 'fake_facade.dart';

const List<String> kAccountsScopes = <String>['read', 'accounts'];

final Map<String, Object?> kAccOne = <String, Object?>{
  'accounts': <Map<String, Object?>>[account('acc1')],
  'note': 'Аккаунт добавлен: куки@example.com - привяжите его к источнику',
  'browser_warning': '',
};

final Map<String, Object?> kAccEmpty = <String, Object?>{
  'accounts': <Map<String, Object?>>[],
  'note': '',
  'browser_warning': '',
};

const String kChromeWarning =
    'Chrome v127+ шифрует куки (App-Bound Encryption) - прочитать их '
    'напрямую невозможно. Рабочие пути: Firefox или импорт cookies.txt.';

final Map<String, Object?> kAccWarned = <String, Object?>{
  'accounts': <Map<String, Object?>>[],
  'note': '',
  'browser_warning': kChromeWarning,
};

/// Имитация хода OAuth-цикла в потоке сервера (app/gui.py: _oauth_worker →
/// oauth.run_flow): перечитывание oauth_status называет фазы по очереди.
const Map<String, Object?> kOAuthExchanging = <String, Object?>{
  'phase': 'exchanging',
  'url': 'https://accounts.google.com/o/oauth2/authorize?client_id=мок',
  'reason': 'Обмен кода на токены (PKCE)',
};
const Map<String, Object?> kOAuthDone = <String, Object?>{
  'phase': 'done', 'url': '', 'reason': 'Вход выполнен: refresh-токен сохранён',
};

Future<void> _pump(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 120));
}

Finder segmentsText(String text) => find.byWidgetPredicate(
    (Widget widget) => widget is Text && widget.data == text);

Future<void> pumpCard(WidgetTester tester, FakeFacade facade) async {
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(body: SingleChildScrollView(
      child: AccountCard(facade: facade),
    )),
  ));
  await _pump(tester);
}

Future<void> openOverlay(WidgetTester tester) async {
  await tester.ensureVisible(segmentsText(kAccountsOpenButton));
  await tester.tap(segmentsText(kAccountsOpenButton));
  await _pump(tester);
}

Future<void> tapInDialog(WidgetTester tester, String text) async {
  final Finder button = find.descendant(
      of: find.byType(Dialog), matching: segmentsText(text));
  await tester.ensureVisible(button);
  await tester.tap(button);
  await tester.pumpAndSettle();
}

void main() {
  test('подпись строки и фазы входа - канон, выдуманных слов нет', () {
    expect(accountRowText(account('acc1')),
        'куки@example.com$kAccountDot${shortTimeOf('2026-11-16T12:00:00')}');
    expect(accountRowText(<String, Object?>{'id': 'acc9'}),
        'acc9$kAccountDot—',
        reason: 'метка отсутствует - строка названа id, время «—» (канон)');
    expect(
        accountOAuthLine(<String, Object?>{'phase': 'waiting',
          'url': 'https://accounts.example/consent?code=1'}),
        '$kAccountWaitingLine${kAccountUrlDash}https://accounts.example/consent?code=1.');
    expect(accountOAuthLine(<String, Object?>{'phase': 'waiting', 'url': ''}),
        '$kAccountWaitingLine.',
        reason: 'без url канон не дописывает ссылку');
    expect(accountOAuthLine(kOAuthExchanging), kAccountExchanging);
    expect(accountOAuthLine(<String, Object?>{'phase': 'done'}), kAccountDone);
    expect(
        accountOAuthLine(<String, Object?>{'phase': 'error',
          'error': 'Браузер не открылся: отказ', 'reason': 'Запуск OAuth-цикла'}),
        'Браузер не открылся: отказ',
        reason: 'отказ сервера печатается текстом бэкенка, а не reason');
    expect(
        accountOAuthLine(<String, Object?>{'phase': 'cancelled',
          'reason': 'Вход не вернулся за 300 секунд'}),
        'Вход не вернулся за 300 секунд',
        reason: 'фаза вне канона называется текстом сервера: молчания нет');
    expect(accountOAuthLine(<String, Object?>{}), '');
  });

  testWidgets('непрочитанный список назван с источником, а не «Аккаунтов нет»',
      (tester) async {
    final facade = FakeFacade(scopes: kAccountsScopes);
    await pumpCard(tester, facade);
    expect(facade.calls.contains('poll'), true,
        reason: 'список не прочитан из poll (поле account - канон app.js:1121)');
    expect(find.textContaining(kAccountsPending), findsOneWidget,
        reason: 'подпись «не прочитано» не названа: пустота выглядела бы списком');
    expect(find.text(kAccountEmptyNote), findsNothing,
        reason: '«Аккаунтов нет» показан до ответа сервера (§8)');
  });

  testWidgets('прочитанный пустой список назван подписью канона',
      (tester) async {
    final facade = FakeFacade(scopes: kAccountsScopes, accountState: kAccEmpty);
    await pumpCard(tester, facade);
    expect(find.text(kAccountEmptyNote), findsOneWidget,
        reason: 'пустой прочитанный список не назван текстом app.js:2227');
    expect(find.textContaining(kAccountsPending), findsNothing,
        reason: 'прочитанный список выглядит непрочитанным');
  });

  testWidgets('список аккаунтов: метка · время, «забыть», note и предупреждение',
      (tester) async {
    final facade = FakeFacade(scopes: kAccountsScopes, accountState: kAccOne);
    await pumpCard(tester, facade);
    expect(find.text('куки@example.com· 2026-11-16 12:00'), findsOneWidget,
        reason: 'строка реестра не названа меткой и временем канона');
    expect(find.text(kAccountForgetButton), findsOneWidget,
        reason: 'кнопка «забыть» потеряна: аккаунт нельзя удалить (§8)');
    expect(find.textContaining('привяжите его к источнику'), findsOneWidget,
        reason: 'note бэкенка не названа: человек не видит, что делать дальше');
    expect(find.text(kChromeWarning), findsNothing,
        reason: 'предупреждение показано при пустом browser_warning');
  });

  testWidgets('предупреждение браузера из poll названо текстом бэкенка',
      (tester) async {
    final warned = FakeFacade(scopes: kAccountsScopes, accountState: kAccWarned);
    await pumpCard(tester, warned);
    expect(find.text(kChromeWarning), findsOneWidget,
        reason: 'browser_warning из poll не показан (канон .notice.warn, '
            'app/gui.py:540 - App-Bound Encryption названа честно)');
    expect(find.text(kAccountEmptyNote), findsOneWidget,
        reason: 'пустой прочитанный список с предупреждением не назван подписью канона');
  });

  testWidgets('право accounts подписано до запроса (§4)', (tester) async {
    final facade = FakeFacade(scopes: const <String>['read']);
    await pumpCard(tester, facade);
    await tester.ensureVisible(segmentsText(kAccountsOpenButton));
    await tester.tap(segmentsText(kAccountsOpenButton));
    await _pump(tester);
    expect(find.byType(Dialog), findsNothing,
        reason: 'оверлей открылся без права accounts');
    expect(find.textContaining('право не выдано сервером'), findsOneWidget,
        reason: 'отказ права не назван текстом i18n http.scope');
    expect(facade.accountRequests.isEmpty, true,
        reason: 'oauth_status ушёл без права accounts: карточка читала бы чужой ключ');
  });

  testWidgets('оверлей называет канон и не начинает вход молча',
      (tester) async {
    final facade = FakeFacade(scopes: kAccountsScopes, accountState: kAccEmpty);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    expect(find.text(kAccountOverlayTitle), findsOneWidget,
        reason: 'заголовок оверлея из index.html:635 не напечатан');
    expect(find.text(kAccountHead), findsOneWidget,
        reason: 'шапка оверлея не называет, зачем качалке куки');
    expect(find.text(kAccountHowNote), findsOneWidget,
        reason: 'текст про браузер машины сервера, DPAPI и «наружу ничего» не назван (§2)');
    for (final String label in <String>[kOAuthStartButton, kOAuthStatusButton,
        kOAuthForgetButton, kCookiesApplyButton, kAccountClose]) {
      expect(find.text(label), findsOneWidget,
          reason: 'кнопка оверлея потеряна: $label');
    }
    expect(find.text(kCookiesPlaceholder), findsOneWidget,
        reason: 'подсказка поля куков канона не показана');
    expect(facade.accountRequests.map((Map<String, Object?> r) => r['name']),
        contains('oauth_status'),
        reason: 'фаза входа не прочитана при открытии (refreshOAuth канона, app.js:2248)');
    expect(facade.accountRequests.map((Map<String, Object?> r) => r['name']),
        isNot(contains('oauth_start')),
        reason: 'oauth_start ушёл при открытии оверлея: человек не нажимал вход');
  });

  testWidgets('«забыть» проводит {id}, строка уходит, сводка названа',
      (tester) async {
    final facade = FakeFacade(scopes: kAccountsScopes, accountState: kAccOne);
    await pumpCard(tester, facade);
    await tester.ensureVisible(segmentsText(kAccountForgetButton));
    await tester.tap(segmentsText(kAccountForgetButton));
    await tester.pumpAndSettle();
    final request = facade.accountRequests.single;
    expect(request['name'], 'account_forget');
    expect(request['request'], <String, Object?>{'id': 'acc1'},
        reason: 'форма тела не {id} (app/gui.py: account_forget берёт id)');
    expect(find.text('куки@example.com· 2026-11-16 12:00'), findsNothing,
        reason: 'забытый аккаунт остался в списке: карточка не перечитала poll');
    expect(find.text('Аккаунт забыт'), findsOneWidget,
        reason: 'сводка бэкенка после «забыть» не названа: молчание выглядело бы списком');
  });

  testWidgets('куки содержимым в запросе; успех назван; оверлей остаётся',
      (tester) async {
    final facade = FakeFacade(scopes: kAccountsScopes, accountState: kAccEmpty);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    final field = find.byKey(const ValueKey<String>('cookies-text'));
    await tester.ensureVisible(field);
    await tester.enterText(field, 'youtube.com TRUE / SESSION');
    await tapInDialog(tester, kCookiesApplyButton);
    expect(facade.accountRequests.map((Map<String, Object?> r) => r['name']),
        contains('account_import'),
        reason: 'цель account_import не проведена (§2: диалога файла больше нет)');
    final sent = facade.accountRequests
        .firstWhere((Map<String, Object?> r) => r['name'] == 'account_import');
    expect((sent['request'] as Map<String, Object?>)['text'],
        'youtube.com TRUE / SESSION',
        reason: 'содержимое не ушло в поле text (app.js: call account_import {text})');
    expect(find.text(kImportToast), findsOneWidget,
        reason: 'сводка добавления канона не названа (§8)');
    expect(find.byType(Dialog), findsOneWidget,
        reason: 'оверлей закрылся сам после добавления: канон остаёт открытым');
    await tapInDialog(tester, kAccountClose);
    expect(find.text('куки@example.com· 2026-11-16 12:00'), findsOneWidget,
        reason: 'список не перечитан после закрытия: добавленный аккаунт не виден');
  });

  testWidgets('пустые куки: отказ назван текстом бэкенка (не выдуман)',
      (tester) async {
    final facade = FakeFacade(scopes: kAccountsScopes, accountState: kAccEmpty);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tapInDialog(tester, kCookiesApplyButton);
    expect(find.textContaining('Куки не переданы'), findsOneWidget,
        reason: 'пустой текст не назван отказом app/gui.py:4557-4562 (§8)');
    expect(find.text('куки@example.com'), findsNothing,
        reason: 'выдумный аккаунт появился из пустого запроса');
  });

  testWidgets('вход OAuth по нажатию: waiting, затем фазы из oauth_status',
      (tester) async {
    final facade = FakeFacade(scopes: kAccountsScopes, accountState: kAccEmpty,
        oauthNext: kOAuthExchanging, oauthDone: kOAuthDone);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tapInDialog(tester, kOAuthStartButton);
    expect(facade.accountRequests.map((Map<String, Object?> r) => r['name']),
        contains('oauth_start'),
        reason: 'цель oauth_start не проведена (app/gui.py: oauth_start без тела)');
    expect(find.textContaining(kOAuthStartToast), findsOneWidget,
        reason: 'сводка запуска канона не названа: человек не знает, где подтверждать');
    expect(find.text('$kAccountWaitingLine.'), findsOneWidget,
        reason: 'фаза waiting не названа после запуска');
    await tapInDialog(tester, kOAuthStatusButton);
    expect(find.text(kAccountExchanging), findsOneWidget,
        reason: 'фаза exchanging из сервера не прочитана (ход был бы придуман клиентом)');
    await tapInDialog(tester, kOAuthStatusButton);
    expect(find.text(kAccountDone), findsOneWidget,
        reason: 'фаза done не прочитана: вход выглядел незавершённым (§8)');
  });

  testWidgets('busy и client_id не задан: тексты отказов бэкенка',
      (tester) async {
    final busy = FakeFacade(scopes: kAccountsScopes, accountState: kAccEmpty,
        oauthBusy: true);
    await pumpCard(tester, busy);
    await openOverlay(tester);
    await tapInDialog(tester, kOAuthStartButton);
    expect(find.textContaining('Вход уже идёт'), findsOneWidget,
        reason: 'busy отказ показан молча: вторая цель выглядела бы запущенной');
    // Оверлей busy закрывается до новой карточки: иначе следующий openOverlay
    // жал бы на модальный барьер (кнопка перекрыта), а «Не задано client_id»
    // проверялся бы в старом диалоге, пережившем pumpWidget.
    await tapInDialog(tester, kAccountClose);
    final unconfigured = FakeFacade(scopes: kAccountsScopes,
        accountState: kAccEmpty, oauthConfigured: false);
    await pumpCard(tester, unconfigured);
    await openOverlay(tester);
    await tapInDialog(tester, kOAuthStartButton);
    expect(find.textContaining('Не задано OAuth client_id'), findsOneWidget,
        reason: 'отказ без client_id не назван текстом app/gui.py:4616-4619');
  });

  testWidgets('забыть вход OAuth: цель, сводка и фаза idle названы',
      (tester) async {
    final facade = FakeFacade(scopes: kAccountsScopes, accountState: kAccEmpty,
        oauthNext: kOAuthDone);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    await tapInDialog(tester, kOAuthStartButton);
    await tapInDialog(tester, kOAuthForgetButton);
    expect(facade.accountRequests.map((Map<String, Object?> r) => r['name']),
        contains('oauth_forget'),
        reason: 'цель oauth_forget не проведена (app/gui.py: oauth_forget)');
    expect(find.text(kOAuthForgetToast), findsOneWidget,
        reason: 'сводка удаления токенов канона не названа (§8)');
    expect(find.text(kOAuthForgetReason), findsOneWidget,
        reason: 'фаза idle с reason «Вход забыт» не показана: вход выглядел идущим');
    expect(find.text(kAccountDone), findsNothing,
        reason: 'забытый вход остался с подписью done');
  });

  testWidgets('окна входа не возвращаются (§2): цели NATIVE не вызываются',
      (tester) async {
    final facade = FakeFacade(scopes: kAccountsScopes, accountState: kAccOne);
    await pumpCard(tester, facade);
    await openOverlay(tester);
    final cookies = find.byKey(const ValueKey<String>('cookies-text'));
    // Поле выше видимой части прокрутки диалога: без прокрутки его центр
    // накрыт рядом действий, и тап попадал бы в кнопку «Состояние входа»,
    // а тест проверял бы не то. ensureVisible делает цель настоящей.
    await tester.ensureVisible(cookies);
    await tester.tap(cookies);
    await tester.pump();
    expect(facade.calls, isNot(contains('account_login_start')),
        reason: 'окно входа вернулось бы как цель (app/http/scopes.py: NATIVE reserved)');
    expect(facade.calls, isNot(contains('account_capture_now')),
        reason: 'захват куков окном вернулся бы как цель (§2)');
  });

  testWidgets('карточка встроена в карточку настроек без заглушки',
      (tester) async {
    final facade = FakeFacade(scopes: kAccountsScopes, accountState: kAccOne);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SettingsHome(facade: facade)),
    ));
    await _pump(tester);
    expect(find.byType(AccountCard), findsOneWidget,
        reason: 'transient-виджет аккаунтов не построен: OAuth и куки не видны (§2)');
    expect(find.text(kAccountsOpenButton), findsOneWidget,
        reason: 'кнопка поля из канона app.js:4305 не напечатана');
    expect(kSettingsWidgetsBuilt.contains('_google_account'), true);
    expect(kSettingsWidgetsNotBuilt.containsKey('_google_account'), false,
        reason: 'построенный виджет имеет заглушку - она пряжет карточку');
    expect(find.textContaining('не построен'), findsNothing,
        reason: 'заглушек transient-виджетов не 0: карточка аккаунтов построена, '
            'остаточки диалога участников живут внутри карточки (видны при открытии)');
    expect(find.textContaining('account_import'), findsNothing,
        reason: 'заглушка аккаунтов осталась под построенной карточкой');
  });
}
