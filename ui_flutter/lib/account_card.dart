/// Карточка аккаунтов Google (W3b, шаг 5): тот же канон, что поле-виджет
/// `type "account"` из ui_src/app.js (`renderAccountState`,
/// `renderAccountOverlayBody`) и оверлей «Вход в Google» из index.html.
/// Окна входа больше нет (§2): OAuth поднимает страницу подтверждения в
/// системном браузере машины сервера (PKCE + loopback-приёмник кода), куки
/// приходят содержимым в запросе; все пять целей (`account_forget`,
/// `account_import`, `oauth_forget`, `oauth_start`, `oauth_status`) под
/// правом `accounts` (§4), право подписывается до запроса (§8). Значения
/// токенов и client_id карточка не печатает: фаза входа читается текстом
/// сервера, молчания нет (§8). Диалог не-разрушительный: вход ведётся на
/// «Закрыть» (§3.8), OAuth не начинается при открытии оверлея - только по
/// явному нажатию человека.
library;

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'theme.dart';
import 'video_card.dart' show shortTimeOf;
import 'i18n.dart';

/// Право всех целей карточки (app/http/scopes.py: account_* и oauth_*).
const String kAccountScope = 'accounts';

/// Цели карточки (страж сверяет право каждой со SCOPE_OF бэкенка).
const List<String> kAccountTargets = <String>[
  'account_forget', 'account_import', 'oauth_forget', 'oauth_start',
  'oauth_status',
];

/// Кнопки поля-виджета (app.js:4305-4310): обе открывают один оверлей
/// (app.js:5063-5069 - окон входа нет, §2).
const String kAccountsOpenButton = 'Аккаунты: вход и куки…';
const String kAccountsImportButton = 'Импортировать cookies.txt…';

/// Строка списка (app.js:2210-2215): метка или id, « · » канона строки и
/// «забыть» - цель account_forget по id (не по значению куки).
const String kAccountForgetButton = 'забыть';
const String kAccountDot = '· ';

/// Пустой прочитанный список (app.js:2227-2228) и подпись непрочитанного
/// (факт карточки, не состояние бэкенда: текст обязан называть источник
/// чтения, страж сверяет - пустота из молчания не читается «Аккаунтов нет»).
const String kAccountEmptyNote =
    'Аккаунтов нет: куки применяются только у источников, к которым '
    'аккаунт привязан.';
const String kAccountsPending =
    'аккаунты не прочитаны - список пуст до ответа сервера (poll поле '
    'account)';

/// Заголовок оверлея (index.html:635) и шапка тела (app.js:2273-2274).
const String kAccountOverlayTitle = 'Вход в Google';
const String kAccountHead =
    'Чтобы качать возрастной контент и не получать «подтвердите, что вы '
    'не бот», качалке нужны куки вашей сессии YouTube.';

/// Текст «как это работает» (app.js:2275-2285): канон несёт <b> для
/// выделения, AT читает текст без тегов; страж сверяет фрагменты канона.
const String kAccountHowNote =
    'Как это работает: отдельное окно входа больше не открывается - вход '
    'OAuth поднимает страницу подтверждения в системном браузере на машине '
    'сервера (PKCE, client_secret нигде), подтверждённый код возвращается '
    'на loopback этой машины и становится аккаунтом. Второй путь: вставьте '
    'ниже содержимое cookies.txt (экспорт из Firefox; из свежих Chrome/Edge '
    'экспорт сломан - шифрование v127+). Копии кук хранятся '
    'зашифрованными'
    ' (DPAPI - привязка к Windows-учётке сервера, на другой машине файл '
    'бесполезен). Мы ничего не отправляем наружу: и запросы, и хранение - '
    'только на этом компьютере. Войдя, вы соглашаетесь с правилами '
    'площадки; аккаунт можно забыть в любой момент.';

/// Фазы OAuth-цикла (app.js:2256-2264): waiting - страница в браузере
/// сервера (url называется, когда сервер его называет), exchanging, done;
/// отказ и неизвестная фаза печатаются текстом сервера как есть.
const String kAccountWaitingLine =
    'Вход ждёт подтверждения: откройте страницу в браузере на машине '
    'сервера';
const String kAccountUrlDash = ' - ';
const String kAccountExchanging = 'Обмен кода на ключ…';
const String kAccountDone =
    'Вход выполнен: refresh-токен сохранён в профиле сервера.';

/// Поле куков (app.js:2287-2289): Netscape-формат содержимым в запросе.
const String kCookiesPlaceholder =
    'содержимое cookies.txt (Netscape-формат)…';
const String kCookiesAriaLabel = 'Содержимое cookies.txt';

/// Кнопки оверлея (app.js:2291-2299) и сводки после целей (2313, 2327, 2346).
const String kOAuthStartButton = 'Войти через браузер сервера (OAuth)';
const String kOAuthStatusButton = 'Состояние входа';
const String kOAuthForgetButton = 'Забыть вход OAuth';
const String kCookiesApplyButton = 'Добавить куки из вставленного текста';
const String kAccountClose = 'Закрыть';
const String kOAuthStartToast =
    'Вход идёт: подтвердите его в браузере на машине сервера';
const String kOAuthForgetToast =
    'Вход OAuth забыт: сохранённые токены удалены из профиля';
const String kImportToast = 'Аккаунт добавлен из переданных кук';

/// Локальные подписи после целей (app.js:2325, 2344): сервер называет фазу
/// сам через oauth_status, карточка не выдумывает ход цикла.
const String kOAuthStartReason = 'Запуск OAuth-цикла';
const String kOAuthForgetReason = 'Вход забыт';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get accountCardAccountWaitingLine => AppI18n.text((l10n) => l10n.uiAccountCardAccountWaitingLine, kAccountWaitingLine);
  static String get accountCardAccountsOpenButton => AppI18n.text((l10n) => l10n.uiAccountCardAccountsOpenButton, kAccountsOpenButton);
  static String get accountCardAccountsImportButton => AppI18n.text((l10n) => l10n.uiAccountCardAccountsImportButton, kAccountsImportButton);
  static String get accountCardAccountForgetButton => AppI18n.text((l10n) => l10n.uiAccountCardAccountForgetButton, kAccountForgetButton);
  static String get accountCardAccountEmptyNote => AppI18n.text((l10n) => l10n.uiAccountCardAccountEmptyNote, kAccountEmptyNote);
  static String get accountCardAccountsPending => AppI18n.text((l10n) => l10n.uiAccountCardAccountsPending, kAccountsPending);
  static String get accountCardAccountOverlayTitle => AppI18n.text((l10n) => l10n.uiAccountCardAccountOverlayTitle, kAccountOverlayTitle);
  static String get accountCardAccountHead => AppI18n.text((l10n) => l10n.uiAccountCardAccountHead, kAccountHead);
  static String get accountCardAccountHowNote => AppI18n.text((l10n) => l10n.uiAccountCardAccountHowNote, kAccountHowNote);
  static String get accountCardAccountExchanging => AppI18n.text((l10n) => l10n.uiAccountCardAccountExchanging, kAccountExchanging);
  static String get accountCardAccountDone => AppI18n.text((l10n) => l10n.uiAccountCardAccountDone, kAccountDone);
  static String get accountCardCookiesPlaceholder => AppI18n.text((l10n) => l10n.uiAccountCardCookiesPlaceholder, kCookiesPlaceholder);
  static String get accountCardCookiesAriaLabel => AppI18n.text((l10n) => l10n.uiAccountCardCookiesAriaLabel, kCookiesAriaLabel);
  static String get accountCardOAuthStartButton => AppI18n.text((l10n) => l10n.uiAccountCardOAuthStartButton, kOAuthStartButton);
  static String get accountCardOAuthStatusButton => AppI18n.text((l10n) => l10n.uiAccountCardOAuthStatusButton, kOAuthStatusButton);
  static String get accountCardOAuthForgetButton => AppI18n.text((l10n) => l10n.uiAccountCardOAuthForgetButton, kOAuthForgetButton);
  static String get accountCardCookiesApplyButton => AppI18n.text((l10n) => l10n.uiAccountCardCookiesApplyButton, kCookiesApplyButton);
  static String get accountCardAccountClose => AppI18n.text((l10n) => l10n.uiAccountCardAccountClose, kAccountClose);
  static String get accountCardOAuthStartToast => AppI18n.text((l10n) => l10n.uiAccountCardOAuthStartToast, kOAuthStartToast);
  static String get accountCardOAuthForgetToast => AppI18n.text((l10n) => l10n.uiAccountCardOAuthForgetToast, kOAuthForgetToast);
  static String get accountCardImportToast => AppI18n.text((l10n) => l10n.uiAccountCardImportToast, kImportToast);
  static String get accountCardOAuthStartReason => AppI18n.text((l10n) => l10n.uiAccountCardOAuthStartReason, kOAuthStartReason);
  static String get accountCardOAuthForgetReason => AppI18n.text((l10n) => l10n.uiAccountCardOAuthForgetReason, kOAuthForgetReason);
}

/// Разметка строки строки списка по канону (item.label || item.id · время).
String accountRowText(Map<String, Object?> item) {
  final Object? label = item['label'];
  final String shown = (label is String && label.isNotEmpty)
      ? label
      : '${item['id'] ?? ''}';
  return '$shown$kAccountDot${shortTimeOf(item['since'])}';
}

/// Подпись фазы входа по канону (app.js:2254-2270): тот же порядок веток -
/// waiting/exchanging/done по фазе, затем отказ сервера, затем reason.
/// Фаза вне канона называется текстом сервера, молчания нет (§8).
String accountOAuthLine(Map<String, Object?> oauth) {
  final Object? phase = oauth['phase'];
  if (phase == 'waiting') {
    final Object? url = oauth['url'];
    final String link =
        (url is String && url.isNotEmpty) ? '$kAccountUrlDash$url' : '';
    return '${_L10n.accountCardAccountWaitingLine}$link.';
  }
  if (phase == 'exchanging') return _L10n.accountCardAccountExchanging;
  if (phase == 'done') return _L10n.accountCardAccountDone;
  final Object? error = oauth['error'];
  if (error is String && error.isNotEmpty) return error;
  final Object? reason = oauth['reason'];
  if (reason is String && reason.isNotEmpty) return reason;
  return '';
}

class AccountCard extends StatefulWidget {
  const AccountCard({super.key, required this.facade});

  final Facade facade;

  @override
  State<AccountCard> createState() => _AccountCardState();
}

class _AccountCardState extends State<AccountCard> {
  Access? _access;

  /// Снимок `account` из poll (accounts, note, browser_warning) - тот же
  /// источник, что у канона (app.js:1121-1123); null - список не прочитан.
  Map<String, Object?>? _acc;
  String _notice = '';

  /// Состояние диалога: фаза OAuth из oauth_status и сводка цели. Диалог
  /// живёт в отдельном route, поэтому состояние правится полями карточки с
  /// setDialogState - тот же приём, что галка согласия в serve_card.dart.
  Map<String, Object?>? _oauth;
  String _dialogNotice = '';
  /// Поле куков диалога: contents текста для account_import (§2: куки
  /// приходят в запросе, проводника файла нет). Controller живёт до
  /// следующего открытия или до dispose карточки: disposing сразу после
  /// pop ловит анимацию выхода route с мёртвым controller (факт SDK -
  /// TextField перестроится на последнем кадре гасания).
  TextEditingController? _cookies;

  @override
  void dispose() {
    _cookies?.dispose();
    _cookies = null;
    super.dispose();
  }

  @override
  void initState() {
    super.initState();
    widget.facade.access().then((Access access) {
      if (mounted) setState(() => _access = access);
    });
    _readState();
  }

  void _notify(String text) => setState(() => _notice = text);

  /// Список аккаунтов читается из poll полем `account` (app/gui.py:536-544:
  /// реестр меток без секретов); после мутации перечитывается, иначе «забыть»
  /// оставил бы строку на экране сервера навсегда.
  Future<void> _readState() async {
    try {
      final Map<String, Object?> res =
          await widget.facade.call('poll', <String, Object?>{'since': 0});
      final Object? acc = res['account'];
      if (acc is Map) {
        setState(() => _acc = Map<String, Object?>.from(acc));
      }
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  /// Право подписано до запроса (§4): пять целей карточки под accounts.
  Future<bool> _gate() async {
    final Access access = _access ?? await widget.facade.access();
    if (!access.has(kAccountScope)) {
      _notify(access.denial(kAccountScope));
      return false;
    }
    return true;
  }

  /// «забыть» по id: цель account_forget с телом {id} (app/gui.py:
  /// account_forget); отказ бэкенка назван текстом, не молчанием.
  Future<void> _forget(String id) async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'account_forget', <String, Object?>{'id': id});
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _notify(refusal);
        return;
      }
      await _readState();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  /// Оверлей канона: обе кнопки поля открывают его (app.js:5069); фаза
  /// OAuth читается oauth_status при открытии (refreshOAuth app.js:2248) -
  /// это чтение состояния, не начало входа (§3.7: вход начинается по кнопке).
  Future<void> _openOverlay() async {
    if (!await _gate()) return;
    String dialogNotice = '';
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'oauth_status', null);
      _oauth = Map<String, Object?>.from(res);
    } on ApiFailure catch (failure) {
      _oauth = <String, Object?>{};
      dialogNotice = failure.reason;
    }
    if (!mounted) return;
    // Куки живут в поле диалога: цель account_import читает содержимое
    // вставленного текста (app.js:2310), а не путь файла (§2).
    final TextEditingController cookies = TextEditingController();
    _cookies?.dispose(); // прошлый диалог закрыт: его controller больше не нужен
    _cookies = cookies;
    _dialogNotice = dialogNotice;
    await showDialog<void>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => StatefulBuilder(
        builder: (BuildContext context, StateSetter setDialogState) {
          final String line = accountOAuthLine(_oauth ?? <String, Object?>{});
          return DialogScaffold(
            title: _L10n.accountCardAccountOverlayTitle,
            exitName: 'close',
            showExitIcon: true,
            body: (BuildContext context, DialogTrap trap) => <Widget>[
              Text(_L10n.accountCardAccountHead, style: Theme.of(context).textTheme.bodyMedium),
              SizedBox(height: kMetrics.s3),
              Text(_L10n.accountCardAccountHowNote, style: Theme.of(context).textTheme.bodySmall),
              SizedBox(height: kMetrics.s3),
              if (line.isNotEmpty)
                Semantics(
                  liveRegion: true,
                  label: line,
                  child: Text(line, style: Theme.of(context).textTheme.bodyMedium),
                ),
              SizedBox(height: kMetrics.s3),
              Semantics(
                // Тот же канон aria-label у textarea (app.js:2289): поле
                // подписано для AT; hintText - подсказка формы канона.
                label: _L10n.accountCardCookiesAriaLabel,
                child: TextField(
                  key: const ValueKey<String>('cookies-text'),
                  focusNode: trap.node('cookies'),
                  controller: cookies,
                  minLines: 4,
                  maxLines: 6,
                  decoration: InputDecoration(
                    hintText: _L10n.accountCardCookiesPlaceholder,
                    border: const OutlineInputBorder(),
                  ),
                ),
              ),
              if (_dialogNotice.isNotEmpty)
                Semantics(
                  liveRegion: true,
                  label: _dialogNotice,
                  child: Text(_dialogNotice,
                      style: Theme.of(context).textTheme.bodySmall),
                ),
            ],
            actions: (BuildContext context, DialogTrap trap) => <Widget>[
              OutlinedButton(
                focusNode: trap.node('login'),
                onPressed: () => _startOAuth(setDialogState),
                child: Text(_L10n.accountCardOAuthStartButton),
              ),
              OutlinedButton(
                focusNode: trap.node('status'),
                onPressed: () => _refreshOAuth(setDialogState),
                child: Text(_L10n.accountCardOAuthStatusButton),
              ),
              OutlinedButton(
                focusNode: trap.node('oauth-forget'),
                onPressed: () => _forgetOAuth(setDialogState),
                child: Text(_L10n.accountCardOAuthForgetButton),
              ),
              FilledButton(
                focusNode: trap.node('apply'),
                onPressed: () => _importCookies(setDialogState),
                child: Text(_L10n.accountCardCookiesApplyButton),
              ),
              OutlinedButton(
                focusNode: trap.node('close'),
                onPressed: () => Navigator.pop(context),
                child: Text(_L10n.accountCardAccountClose),
              ),
            ],
          );
        },
      ),
    );
    // Диалог живёт в route: controller диалога остаётся живым до следующего
    // открытия (или dispose карточки) - анимация выхода перестроит TextField
    // на последнем кадре, мёртвый controller бросил бы assertion. Список
    // перечитывается после закрытия, иначе добавленный куками аккаунт
    // остался бы не виден на экране сервера.
    await _readState();
  }

  /// Вход по явному нажатию (§3.7-подобное согласие): цель oauth_start без
  /// тела (client_id берёт сервер из настройки - app/gui.py:4613-4615);
  /// отказ называется текстом бэкенка (не задан client_id, «вход уже идёт»).
  Future<void> _startOAuth(StateSetter setDialogState) async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'oauth_start', null);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setDialogState(() => _dialogNotice = refusal);
        return;
      }
      // Тот же канон (app.js:2324-2327): локальная фаза waiting с reason
      // сервера; url и ход читаются «Состоянием входа» (oauth_status).
      setDialogState(() {
        _dialogNotice = _L10n.accountCardOAuthStartToast;
        _oauth = <String, Object?>{'phase': 'waiting', 'url': '',
          'error': null, 'reason': _L10n.accountCardOAuthStartReason};
      });
    } on ApiFailure catch (failure) {
      setDialogState(() => _dialogNotice = failure.reason);
    }
  }

  /// «Состояние входа» - перечитывает фазу тем же чтением, что при открытии
  /// (app.js:2331-2336); сервер называет фазу, карточка не придумывает ход.
  Future<void> _refreshOAuth(StateSetter setDialogState) async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'oauth_status', null);
      setDialogState(() {
        _dialogNotice = '';
        _oauth = Map<String, Object?>.from(res);
      });
    } on ApiFailure catch (failure) {
      setDialogState(() => _dialogNotice = failure.reason);
    }
  }

  /// «Забыть вход OAuth» - цель oauth_forget (app/gui.py:4652-4658); сводка
  /// названа текстом канона (app.js:2346), молчания нет.
  Future<void> _forgetOAuth(StateSetter setDialogState) async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'oauth_forget', null);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setDialogState(() => _dialogNotice = refusal);
        return;
      }
      setDialogState(() {
        _dialogNotice = _L10n.accountCardOAuthForgetToast;
        _oauth = <String, Object?>{'phase': 'idle', 'url': '',
          'error': null, 'reason': _L10n.accountCardOAuthForgetReason};
      });
    } on ApiFailure catch (failure) {
      setDialogState(() => _dialogNotice = failure.reason);
    }
  }

  /// Куки содержимым в запросе (§2, диалога файла больше нет): тело {text}
  /// из поля (app.js:2310 - call("account_import", { text })). Пустое
  /// содержимое отказывает бэкенк своим текстом (app/gui.py:4557-4562) -
  /// клиент ничего не выдумывает, отказ показан как есть.
  Future<void> _importCookies(StateSetter setDialogState) async {
    if (!await _gate()) return;
    final String text = _cookies?.text ?? '';
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'account_import', <String, Object?>{'text': text});
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setDialogState(() => _dialogNotice = refusal);
        return;
      }
      setDialogState(() => _dialogNotice = _L10n.accountCardImportToast);
      // Канон держит оверлей открытым; список перечитывается после закрытия
      // (_openOverlay), а не setState карточки из-под диалога - тот же
      // приём, что заметка согласия: перестроение родителя из чужого
      // build-scope бросило бы «dirty widget in the wrong build scope».
    } on ApiFailure catch (failure) {
      setDialogState(() => _dialogNotice = failure.reason);
    }
  }

  Widget _noticeLine(BuildContext context, String text) {
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s2),
      child: Semantics(
        liveRegion: true,
        label: text,
        child: Text(text, style: Theme.of(context).textTheme.bodySmall),
      ),
    );
  }

  Widget _accountRow(BuildContext context, Map<String, Object?> item) {
    final String id = '${item['id'] ?? ''}';
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s2),
      child: Wrap(
        spacing: kMetrics.s2,
        runSpacing: kMetrics.s2,
        alignment: WrapAlignment.start,
        children: <Widget>[
          Text(accountRowText(item), style: Theme.of(context).textTheme.bodySmall),
          TextButton(
            onPressed: () => _forget(id),
            child: Text(_L10n.accountCardAccountForgetButton),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final Map<String, Object?>? acc = _acc;
    final List<Object?> accounts = acc == null
        ? const <Object?>[]
        : (acc['accounts'] as List? ?? const <Object?>[]);
    final Object? note = acc?['note'];
    final Object? warning = acc?['browser_warning'];
    final List<Widget> children = <Widget>[
      Wrap(
        spacing: kMetrics.gapCta,
        runSpacing: kMetrics.s2,
        alignment: WrapAlignment.start,
        children: <Widget>[
          OutlinedButton(onPressed: _openOverlay, child: Text(_L10n.accountCardAccountsOpenButton)),
          OutlinedButton(onPressed: _openOverlay, child: Text(_L10n.accountCardAccountsImportButton)),
        ],
      ),
      Semantics(
        // Прочитанный пустой список назван подписью канона; непрочитанный -
        // подписью с источником чтения, «Аккаунтов нет» из молчания нет (§8).
        liveRegion: true,
        label: acc == null ? _L10n.accountCardAccountsPending : (accounts.isEmpty ? _L10n.accountCardAccountEmptyNote : ''),
        child: Text(
          acc == null ? _L10n.accountCardAccountsPending : (accounts.isEmpty ? _L10n.accountCardAccountEmptyNote : ''),
          style: Theme.of(context).textTheme.bodySmall,
        ),
      ),
      for (final Object? item in accounts)
        if (item is Map) _accountRow(context, Map<String, Object?>.from(item)),
      if (note is String && note.isNotEmpty)
        Semantics(liveRegion: true, label: note,
            child: Text(note, style: Theme.of(context).textTheme.bodySmall)),
      if (warning is String && warning.isNotEmpty)
        // Тот же канон .notice.warn (app.js:2222-2226): предупреждение о
        // браузер с App-Bound Encryption названо текстом бэкенка
        // (app/gui.py:540 google_auth.browser_warning), цвет - из темы.
        Semantics(liveRegion: true, label: warning,
            child: Text(warning, style: Theme.of(context).textTheme.bodySmall)),
      if (_notice.isNotEmpty) _noticeLine(context, _notice),
    ];
    return Padding(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s3),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children),
    );
  }
}
