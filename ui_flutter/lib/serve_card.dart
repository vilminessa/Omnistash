/// Карточка «Доступ по HTTPS» (W3b, шаг 1): тот же канон, что виджет
/// `serveWidget`/`serveCaption`/`renderServeKeys`/`renderServeCode` из
/// ui_src/app.js (§5, §7, шаг S6) и проводка целей `serve_state`,
/// `serve_pair_begin`, `serve_consent_accept`, `serve_token_revoke`,
/// `POST /pair` из app/gui.py и app/http/server.py.
///
/// Право читается до запроса (GET /whoami через access.dart): цели карточки
/// требуют `server_config`, без права вызов не отправляется и назван текстом
/// бэкенда (i18n http.scope). `serve_pair_begin` и `serve_consent_accept` -
/// цели «только у сервера» (app/http/scopes.py: WINDOW_ONLY): значение кода
/// и согласие решает человек у сервера - процесс сервера или HTTP с loopback
/// этой машины с `server_config` (зеркало server_side(): kLoopbackHosts +
/// serverSideUi). С чужого адреса цели не отправляются вовсе, отказ назван
/// текстом словаря (http.pair_code_local, http.expose_consent) - молчания и
/// выдуманного кода нет.
///
/// Снимок показывает метки ключей и скоупы (Token.public), ни значений
/// токенов, ни значений кодов: значение кода приходит только в ответе
/// `serve_pair_begin` и показывается здесь, на экране сервера (§5).
///
/// Диалог согласия - механизм §3.8 (dialog_trap): галка «Согласие принято»
/// держает цель «Принять» неактивной до галки (тот же `legalDialog`
/// app.js:4781-4798: disabled до check), выход - «Отклонить» и Escape;
/// отказ отправляет `accept:false` - тот же канон consentDialog
/// (app.js:4614): на сервере согласие становится «не принято», слушатель
/// остаётся на этом компьютере.
///
/// Привязка клиента: поле кода + `POST /pair` без Bearer (тот же канон
/// `pairThisBrowser` app.js:4657 - тело `[{code}]`); ответ лежит как
/// `{status, body}` - причина называется текстом сервера (истёкший, битый,
/// использованный код, тормоз перебора с retry_in), клиент не выдумывает
/// форму (§5). Успех принимает выданный токен (adoptToken) и перечитывает
/// права и состояние.
library;

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'bulk_bar.dart' show kAcceptLabel, kDeclineLabel;
import 'dialog_trap.dart';
import 'i18n.dart';
import 'theme.dart';

/// Право целей карточки (app/http/scopes.py: SCOPE_OF serve_*).
const String kServeScope = 'server_config';

/// Подписи и тексты канона (значения i18n ru; сверка ведёт
/// tools/check_flutter_mirror.py - текст не выдумывается на клиенте).
const String kServeRefresh = 'Прочитать состояние доступа';
const String kServePending =
    'состояние доступа не прочитано - нажмите «Прочитать состояние»';
const String kPairBegin = 'Показать код привязки';
const String kPairSubmit = 'Привязать этот браузер';
const String kPairCodePh = 'код от человека у сервера…';
const String kPairCodeLabel = 'Код привязки (6 цифр или 4 слова)';
const String kPairNote =
    'Код показывает человек у сервера: локальное окно с правом server_config '
    'или консоль этой машины; права выдаёт сервер по пресету в настройках; '
    'код одноразовый и истёкший код не примется';
const String kPairRunning = 'слушатель поднят';
const String kPairDown = 'слушатель не поднят';
const String kPairAddress = 'слушает:';
const String kPairMode = 'режим:';
const String kPairConsentOn = 'согласие принято';
const String kPairConsentOff = 'согласия нет';
const String kPairAllowNone = 'allowlist пуст';
const String kPairKeys = 'Ключи доступа';
const String kPairKeysNone = 'ключей не выдано';
const String kPairRevoke = 'отозвать';
const String kPairCodeActive = 'код активен';
const String kPairCodeNone = 'код не показан';
const String kPairCodeExpires = 'истекает через';
const String kPairCodeDigits = '6 цифр';
const String kPairCodeWords = '4 слова';
const String kPairAttempts = 'неверных попыток привязки:';
const String kAccessGranted = 'права ключа:';
const String kPairPairing = 'ключ принят - права:';
const String kPairEmpty = 'код привязки не введён';
const String kTokensRevoked = 'ключ отозван';
const String kExposeTitle = 'Что уходит наружу';
const String kExposeText =
    'Слушатель за пределами этого компьютера отдаёт: подписи строк '
    'библиотеки, обложки, длительности, размеры, счётчики состояния (poll) и '
    'байты медиа по запросу клиента; журнал обращений пишется на сервере. '
    'Пути дисков наружу не уходят: байты раздаются по id строки и id файла. '
    'Доступ решают скоупы на ключе, который выдал привязка; перебор кода '
    'затормозен; число ключей ограничено.';
const String kExposeDpi =
    'Порт в зоне перехвата DPI (1024-65535, а также 80/443): трафик может '
    'замедляться или искажаться. Держите порт вне зоны (рекомендуем '
    '444-1023, по умолчанию 1001); выключать DPI-утилиту не нужно.';
const String kExposeCheck = 'Согласие «что уходит наружу» принято';
const String kExposeDenied =
    'Согласие не принято - доступ наружу не включается';
/// Отказ окна-цели для чужого адреса (§5, §7) - значения i18n ru.
const String kPairCodeLocal =
    'значение кода привязки показывает человек у сервера: вызов из процесса '
    'сервера или HTTP с loopback этой машины и правом server_config; с '
    'чужого адреса по HTTP отказан';
const String kExposeConsentRemote =
    'согласие «что уходит наружу» принимает человек у сервера: вызов из '
    'процесса сервера или HTTP с loopback этой машины и правом '
    'server_config; с чужого адреса по HTTP не принимается';
/// Права ещё не прочитаны (GET /whoami не ответил): цель не отправляется
/// молча, а названа тем же текстом словаря, что печатает канон
/// (i18n access.unknown, app.js:706) - своих слов клиент не добавляет.
const String kRightsPending = 'права ключа не прочитаны';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get httpPairing => AppI18n.text((l10n) => l10n.httpPairing, kUnpairedText);
  static String get bulkBarAcceptLabel => AppI18n.text((l10n) => l10n.uiBulkBarAcceptLabel, kAcceptLabel);
  static String get bulkBarDeclineLabel => AppI18n.text((l10n) => l10n.uiBulkBarDeclineLabel, kDeclineLabel);
}

/// Сколько минут живёт active-код - тот же `minutesLeft` app.js:4445:
/// Math.max(1, round) по остающемуся времени, истёкший - 0.
int minutesLeft(Object? epochSeconds) {
  final double left = (epochSeconds is num ? epochSeconds.toDouble() : 0.0) -
      DateTime.now().millisecondsSinceEpoch / 1000.0;
  if (left <= 0) return 0;
  return (left / 60.0).round() < 1 ? 1 : (left / 60.0).round();
}

/// Подпись состояния - тот же `serveCaption` (app.js:4494), части через « · ».
/// Текст берётся из словаря окна (AppI18n: в тесте без локализации - русская
/// константа), поэтому подпись переводится вместе с карточкой.
String serveCaption(Map<String, Object?> state) {
  String text(String Function(AppLocalizations l10n) pick, String fallback) =>
      AppI18n.text(pick, fallback);
  final parts = <String>[
    state['running'] == true
        ? text((l10n) => l10n.pairRunning, kPairRunning)
        : text((l10n) => l10n.pairDown, kPairDown),
  ];
  final Object? url = state['url'];
  if (url is String && url.isNotEmpty) {
    parts.add('${text((l10n) => l10n.pairAddress, kPairAddress)} $url');
  }
  parts.add('${text((l10n) => l10n.pairMode, kPairMode)} '
      '${state['mode'] ?? 'loopback'}');
  parts.add(state['consent'] == true
      ? text((l10n) => l10n.pairConsentOn, kPairConsentOn)
      : text((l10n) => l10n.pairConsentOff, kPairConsentOff));
  if (state['mode'] == 'wildcard') {
    final Object? allow = state['allowlist'];
    if (allow is! String || allow.isEmpty) {
      parts.add(text((l10n) => l10n.pairAllowNone, kPairAllowNone));
    }
  }
  for (final Object? extra
      in <Object?>[state['note'], state['problem'], state['error']]) {
    if (extra is String && extra.isNotEmpty) parts.add(extra);
  }
  parts.add('${text((l10n) => l10n.pairKeys, kPairKeys)}: '
      '${state['count'] ?? 0}');
  final pairing = state['pairing'] is Map
      ? Map<String, Object?>.from(state['pairing'] as Map)
      : <String, Object?>{};
  final Object? pairingError = pairing['error'];
  if (pairingError is String && pairingError.isNotEmpty) parts.add(pairingError);
  final Object? active = pairing['active'];
  if (active is num && active > 0) {
    parts.add('${text((l10n) => l10n.pairCodeActive, kPairCodeActive)} · '
        '${text((l10n) => l10n.pairCodeExpires, kPairCodeExpires)} '
        '${minutesLeft(pairing['expires_at'])} мин');
  } else {
    parts.add(text((l10n) => l10n.pairCodeNone, kPairCodeNone));
  }
  final Object? attempts = pairing['wrong_attempts'];
  if (attempts is num && attempts > 0) {
    parts.add('${text((l10n) => l10n.pairAttempts, kPairAttempts)} $attempts');
  }
  return parts.join(' · ');
}

class ServeAccessCard extends StatefulWidget {
  const ServeAccessCard({
    super.key,
    required this.facade,
    this.onReload,
  });

  final Facade facade;

  /// Перечитать `get_initial` после записи согласия: `settings_rev` на
  /// сервере меняется (app/gui.py serve_consent_accept).
  final VoidCallback? onReload;

  @override
  State<ServeAccessCard> createState() => _ServeAccessCardState();
}

class _ServeAccessCardState extends State<ServeAccessCard> {
  Access? _access;
  Map<String, Object?>? _snap;
  Map<String, Object?>? _pairShown;
  String _notice = '';
  bool _consentChecked = false;
  final TextEditingController _code = TextEditingController();

  @override
  void initState() {
    super.initState();
    widget.facade.access().then((Access access) {
      if (mounted) setState(() => _access = access);
    });
  }

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  void _notify(String text) => setState(() => _notice = text);

  /// Чтение состояния: право подписано до запроса; отказ внутри 200 назван
  /// текстом сервера (пустого «ноль ключей и не поднят» из молчания нет -
  /// тот же приём `readServeState` app.js:4579).
  Future<void> _readState() async {
    final Access? access = _access;
    if (access == null) {
      _notify(t(context, (l10n) => l10n.accessUnknown, kRightsPending));
      return;
    }
    if (!access.has(kServeScope)) {
      _notify(access.denial(kServeScope));
      return;
    }
    try {
      final Map<String, Object?> res =
          await widget.facade.call('serve_state', null);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() {
          _snap = null;
          _notice = refusal;
        });
        return;
      }
      setState(() {
        _snap = res;
        _notice = '';
      });
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  /// Код привязки (§5): показывает только человек у сервера; с чужого
  /// адреса цель не отправляется, отказ назван текстом словаря.
  Future<void> _beginCode() async {
    final Access? access = _access;
    if (access == null) {
      _notify(t(context, (l10n) => l10n.accessUnknown, kRightsPending));
      return;
    }
    if (!access.has(kServeScope)) {
      _notify(access.denial(kServeScope));
      return;
    }
    if (!widget.facade.serverSideUi(access)) {
      // Значение кода - право одного клиента, которое показывает человек у
      // сервера; удалённая рука с server_config не получает его (§5).
      _notify(t(context, (l10n) => l10n.httpPairCodeLocal, kPairCodeLocal));
      return;
    }
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'serve_pair_begin', <String, Object?>{'format': 'digits'});
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        // Причина названа: «слушатель не поднят», «реестр не открыт», битый
        // пресет - а не пустой код и не молчание (app.js:4636).
        setState(() {
          _pairShown = null;
          _notice = refusal;
        });
        return;
      }
      setState(() {
        _pairShown = res;
        _notice = '${t(context, (l10n) => l10n.pairCodeLabel, kPairCodeLabel)}: '
            '${res['code']}';
      });
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  /// Согласие «что уходит наружу» (§7): диалог по §3.8 с галкой; отказ
  /// отправляет `accept:false` - тот же канон consentDialog (app.js:4614).
  Future<void> _consent() async {
    final Access? access = _access;
    if (access == null) {
      _notify(t(context, (l10n) => l10n.accessUnknown, kRightsPending));
      return;
    }
    if (!access.has(kServeScope)) {
      _notify(access.denial(kServeScope));
      return;
    }
    if (!widget.facade.serverSideUi(access)) {
      _notify(t(context, (l10n) => l10n.httpExposeConsent,
          kExposeConsentRemote));
      return;
    }
    bool? accepted;
    // Диалог живёт в отдельном route: setState карточки его не перестроит,
    // поэтому галка и «Принять» держат своё состояние (StatefulBuilder) -
    // тот же канон legalDialog, где `accept.disabled` меняется по `check.onchange`.
    accepted = await showDialog<bool>(
      context: context,
      builder: (BuildContext dialogContext) => StatefulBuilder(
        builder: (BuildContext context, StateSetter setDialogState) {
          final bool checked = _consentChecked;
          return DialogScaffold(
            title: t(context, (l10n) => l10n.exposeTitle, kExposeTitle),
            exitName: 'decline',
            showExitIcon: false,
            body: (BuildContext context, DialogTrap trap) => <Widget>[
              Text(t(context, (l10n) => l10n.exposeText, kExposeText),
                  style: Theme.of(context).textTheme.bodyMedium),
              dialogHint(context,
                  t(context, (l10n) => l10n.exposeDpi, kExposeDpi)),
              CheckboxListTile(
                // Тот же `legal-check` канона: галка человека; без неё
                // «Принять» неактивна (legalDialog app.js:4781-4798).
                controlAffinity: ListTileControlAffinity.leading,
                focusNode: trap.node('check'),
                value: checked,
                onChanged: (bool? value) =>
                    setDialogState(() => _consentChecked = value == true),
                title: Text(t(context, (l10n) => l10n.exposeCheck,
                    kExposeCheck)),
              ),
            ],
            actions: (BuildContext context, DialogTrap trap) => <Widget>[
              FilledButton(
                focusNode: trap.node('accept'),
                // disabled до галки - тот же канон legal-accept index.html:624.
                onPressed: checked
                    ? () => Navigator.pop(context, true)
                    : null,
                child: Text(_L10n.bulkBarAcceptLabel),
              ),
              OutlinedButton(
                focusNode: trap.node('decline'),
                onPressed: () => Navigator.pop(context, false),
                child: Text(_L10n.bulkBarDeclineLabel),
              ),
            ],
          );
        },
      ),
    );
    _consentChecked = false;
    final bool accept = accepted == true;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'serve_consent_accept', <String, Object?>{'accept': accept});
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _notify(refusal);
        return;
      }
      final Object? problem = res['problem'];
      setState(() {
        if (res['serve'] is Map) {
          _snap = Map<String, Object?>.from(res['serve'] as Map);
        }
        _notice = accept
            ? t(context, (l10n) => l10n.exposeCheck, kExposeCheck)
            : t(context, (l10n) => l10n.exposeDenied, kExposeDenied);
        if (problem is String && problem.isNotEmpty) _notice += ' · $problem';
      });
      widget.onReload?.call();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  /// Отзыв ключа по метке-id (не по значению токена): право подписано до
  /// запроса, «не найден» - отказ подписью, не тихий успех (тот же приём
  /// обработчика keys app.js:4761; после отзыва состояние перечитывается,
  /// список перестроен - делегирование канона).
  Future<void> _revoke(String id) async {
    final String revokedText =
        t(context, (l10n) => l10n.httpTokensRevoked, kTokensRevoked);
    final Access? access = _access;
    if (access == null) {
      _notify(t(context, (l10n) => l10n.accessUnknown, kRightsPending));
      return;
    }
    if (!access.has(kServeScope)) {
      _notify(access.denial(kServeScope));
      return;
    }
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'serve_token_revoke', <String, Object?>{'id': id});
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _notify(refusal);
        return;
      }
      final Object? revoked = res['revoked'];
      // Состояние перечитывается первым, сводка отзыва остаётся подписью после:
      // «отозван» без перечитывания завис бы на старом списке, а перечитывание
      // без сводки выглядел молчанием (канон app.js:4765-4771: цель, подпись, чтение).
      await _readState();
      _notify('$revokedText ($revoked)');
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  /// Привязка по коду: POST /pair без ключа (§5); причина - текст сервера;
  /// успех принимает выданный токен и перечитывает права и состояние
  /// (тот же порядок pairThisBrowser app.js:711-725).
  Future<void> _submitPair() async {
    final String pairingText =
        t(context, (l10n) => l10n.pairPairing, kPairPairing);
    final String unpairedText =
        _L10n.httpPairing;
    final String code = _code.text.trim();
    if (code.isEmpty) {
      _notify(t(context, (l10n) => l10n.httpPairEmpty, kPairEmpty));
      return;
    }
    try {
      final Map<String, Object?> res = await widget.facade.pair(code);
      final Object? status = res['status'];
      final Object? bodyRaw = res['body'];
      final Map<String, Object?> body = bodyRaw is Map
          ? Map<String, Object?>.from(bodyRaw)
          : <String, Object?>{};
      final Object? token = body['token'];
      if (status == 200 && token is String && token.isNotEmpty) {
        widget.facade.adoptToken(token);
        final Object? scopes = body['scopes'];
        final String summary = '$pairingText '
            '${(scopes as List? ?? const <Object?>[]).join(' · ')}';
        // Права перечитаны (GET /whoami), состояние перечитано, сводка
        // привязки остаётся подписью: до привязки карточка была отказана
        // (§8), тихий успех без названных прав был бы враньём.
        final Access access = await widget.facade.access();
        setState(() => _access = access);
        await _readState();
        _notify(summary);
        widget.onReload?.call();
        return;
      }
      final Object? refusal = body['error'];
      _notify(refusal is String && refusal.isNotEmpty ? refusal : unpairedText);
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  Widget _noticeLine(BuildContext context, String text) {
    final ThemeData theme = Theme.of(context);
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s3),
      child: Semantics(
        // Эквивалент тоста канона с aria-live: отказ и сводка читаются AT
        // без фокуса.
        liveRegion: true,
        label: text,
        child: Text(text, style: theme.textTheme.bodySmall),
      ),
    );
  }

  Widget _codeLine(BuildContext context) {
    final Map<String, Object?> shown = _pairShown!;
    final String fmt = shown['format'] == 'words'
        ? t(context, (l10n) => l10n.pairCodeWords, kPairCodeWords)
        : t(context, (l10n) => l10n.pairCodeDigits, kPairCodeDigits);
    final Object? scopes = shown['scopes'];
    final String text = '${shown['code']} · $fmt · '
        '${t(context, (l10n) => l10n.pairCodeExpires, kPairCodeExpires)} '
        '${minutesLeft(shown['expires_at'])} мин · '
        '${t(context, (l10n) => l10n.accessGranted, kAccessGranted)} '
        '${(scopes as List? ?? const <Object?>[]).join(' · ')}';
    final ThemeData theme = Theme.of(context);
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s3),
      child: Semantics(
        liveRegion: true,
        label: text,
        child: Text(text, style: theme.textTheme.bodyMedium),
      ),
    );
  }

  Widget _keysList(BuildContext context) {
    final Object? tokensRaw = _snap?['tokens'];
    final List<Object?> tokens = tokensRaw is List ? tokensRaw : const <Object?>[];
    final ThemeData theme = Theme.of(context);
    if (tokens.isEmpty) {
      return Padding(
        padding: EdgeInsets.only(top: kMetrics.s3),
        child: Text(t(context, (l10n) => l10n.pairKeysNone, kPairKeysNone),
            style: theme.textTheme.bodySmall),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        for (final Object? item in tokens)
          if (item is Map) _keyRow(context, Map<String, Object?>.from(item)),
      ],
    );
  }

  Widget _keyRow(BuildContext context, Map<String, Object?> token) {
    final ThemeData theme = Theme.of(context);
    final Object? scopes = token['scopes'];
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s2),
      child: Row(
        children: <Widget>[
          Expanded(
            child: Text(
              '${token['label'] ?? token['id']} · '
              '${(scopes as List? ?? const <Object?>[]).join(' · ')} · '
              '${token['created_at'] ?? ''}',
              style: theme.textTheme.bodySmall,
            ),
          ),
          // Метка и скоупы - Token.public (app/http/tokens.py: public());
          // значение токена не светится нигде (§8).
          TextButton(onPressed: () => _revoke('${token['id']}'),
              child: Text(t(context, (l10n) => l10n.pairRevoke, kPairRevoke))),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final Access? access = _access;
    final bool serverSide = access != null && widget.facade.serverSideUi(access);
    final String caption = _snap == null
        ? (_notice.isNotEmpty
            ? _notice
            : t(context, (l10n) => l10n.servePending, kServePending))
        : serveCaption(_snap!);
    final rows = <Widget>[
      Semantics(
        liveRegion: true,
        label: caption,
        child: Text(caption, style: Theme.of(context).textTheme.bodyMedium),
      ),
      dialogHint(context, t(context, (l10n) => l10n.pairNote, kPairNote)),
      Wrap(
        spacing: kMetrics.gapCta,
        runSpacing: kMetrics.s2,
        alignment: WrapAlignment.start,
        children: <Widget>[
          OutlinedButton(
              onPressed: _readState,
              child: Text(
                  t(context, (l10n) => l10n.serveRefresh, kServeRefresh))),
          // Поле кода живёт у http-клиента (§5): код вводит человек со
          // стороны сервера; mock-окно его не показывает (канон serveWidget).
          if (widget.facade.httpMode)
            ConstrainedBox(
              constraints: BoxConstraints(minWidth: kMetrics.target * 6),
              child: TextField(
                controller: _code,
                onSubmitted: (String text) => _submitPair(),
                decoration: InputDecoration(
                  hintText:
                      t(context, (l10n) => l10n.pairCodePh, kPairCodePh),
                  labelText: t(
                      context, (l10n) => l10n.pairCodeLabel, kPairCodeLabel),
                ),
              ),
            ),
          if (widget.facade.httpMode)
            FilledButton(
                onPressed: _submitPair,
                child:
                    Text(t(context, (l10n) => l10n.pairSubmit, kPairSubmit))),
          // Окно-цели (§5, §7): показаны у человека у сервера (или в
          // mock-ветке канона без http); с чужого http-адреса целей нет -
          // их отказ называется текстом в _beginCode/_consent, если
          // подмена называет serverSide=false.
          if (!widget.facade.httpMode || serverSide)
            OutlinedButton(
                onPressed: _beginCode,
                child: Text(t(context, (l10n) => l10n.pairBegin, kPairBegin))),
          if (!widget.facade.httpMode || serverSide)
            OutlinedButton(
                onPressed: _consent,
                child: Text(t(context, (l10n) => l10n.exposeTitle, kExposeTitle))),
        ],
      ),
      if (_notice.isNotEmpty && _snap != null) _noticeLine(context, _notice),
      if (_pairShown != null) _codeLine(context),
      _keysList(context),
    ];
    return Padding(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s3),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: rows),
    );
  }
}
