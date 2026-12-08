/// Карточка «Участники» (W3c, шаг 1): тот же канон, что оверлей
/// `openPeerOverlay`/`renderPeerBody` из ui_src/app.js и заголовок
/// «Участники» из ui_src/index.html. Панель правит сеть: все цели
/// (`peer_profile`, `nick_search`, `nick_probe`, `trust_op`,
/// `device_doctor`) под правом `mesh` (app/http/scopes.py), право
/// подписывается до запроса (§4); запись ника идёт целью `save_setting`
/// под `server_config`. Никаких окон нет (§2): подтверждение сверки,
/// отзыва и забытия - диалог с канонным телом, вход ведётся на
/// «Отклонить» (§3.8: решение человека, не Enter). Молчания нет (§8):
/// пустые списки, отказ бэкенка и фазы поиска названы текстом канона.
///
/// Каталоги участников (W3c шаг 3) построены по канону
/// `catalogSectionHtml`/`catalogRowsHtml` (app.js:1970-2020) и обработчикам
/// `catalog-refresh`/`catalog-list`/`catalog-restore`/`catalog-friend`
/// (app.js:7518-7568): «Обновить каталоги» зовёт `catalog_refresh`, поиск -
/// `catalog_list {query}`, строка восстанавливается `catalog_restore`
/// (только своя), чужая забирается `catalog_restore_friend` - формы тел
/// читаются в app/api/mesh_catalog.py. SAS-сверка (шаг 2) построена:
/// формат выбирается рядом с устройством, показ и подтверждение живут в
/// панели `SasPanel` (без вложенного диалога - форма отличается от
/// каннонного `confirm()`, названо в отчёте шага).
/// Секция, которая ещё не построена, названа с волной, а не промолчана:
/// разовая передача wormhole (W3c шаг 4) - её цели в этой карточке не
/// проводятся.
/// Подписи кнопок подтверждений канон ведёт через `window.confirm`: тело
/// диалога канонное, кнопки рисует браузер - Dart держит «ОК»/«Отмена»,
/// это названо расхождением (страж сверяет тело и вход §3.8).
library;

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'sas_panel.dart';
import 'theme.dart';

/// Право панели участников (app/http/scopes.py: peer_profile, nick_search,
/// nick_probe, trust_op, device_doctor).
const String kPeerScope = 'mesh';

/// Право записи ника (цель save_setting - app/http/scopes.py: server_config).
const String kPeerSaveScope = 'server_config';

/// Заголовок оверлея и выход (ui_src/index.html:604-605).
const String kPeerOverlayTitle = 'Участники';
const String kPeerClose = 'Закрыть';

/// Подписи канона оверлея (ui_src/app.js: renderPeerBody, deviceRowsHtml,
/// peerStatusText, обработчики peer-body app.js:7385-7475).
const String kPeerLoading = 'Читаю профиль…';
const String kPeerProfileError = 'Не удалось прочитать профиль';
const String kPeerNickLabel = 'Мой никнейм';
const String kPeerNickHint =
    'Объявляется в каталоге имён DHT: другие участники, знающие ник, '
    'найдут ваш адрес и ключ (списка ваших видео в записи нет). Регистр '
    'не важен; старое имя живёт до суток.';
const String kPeerNickPlaceholder = 'например Иван Петров';
const String kPeerNickSave = 'Сохранить и объявить';
const String kPeerParticipationDht = ' · участие включено, DHT поднимается…';
const String kPeerParticipationOff =
    ' · участие выключено: ник сохранится, но не объявится';
const String kPeerNickToast = 'Ник сохранён';
const String kPeerNickToastAnnounced = ' и объявлен в каталоге';
const String kPeerFpLabel = 'Мой отпечаток ключа';
const String kPeerFpHint =
    'Ник НЕ доказывает личность - её доказывает отпечаток: сверьте его '
    'друг с другом при личном общении.';
const String kPeerTrustLabel = 'Доверенные устройства';
const String kPeerTrustHint =
    'Устройство = его ключ. «Подтвердить» - вы сверили отпечаток лично '
    '(или по видеосвязи) и ставите отметку сами; отзыв отсекает манифесты '
    'и файлы этого устройства при восстановлении. Без отметки ключ - '
    'просто запомненный контакт (TOFU).';
const String kPeerDevicesEmpty =
    'Пока никого: устройства появятся после первого контакта (поиск, '
    'проверка адреса, восстановление) или переноса уже запомненных адресов.';
const String kPeerBadgeVerified = 'подтверждено';
const String kPeerBadgeRevoked = 'отозвано - манифесты и файлы не принимаем';
const String kPeerBadgeTofu = 'запомнено автоматически (TOFU)';
const String kPeerHealthAlive = ' · жив';
const String kPeerHealthDead = ' · молчит (проба)';
const String kPeerDot = ' · ';
const String kPeerNoName = 'без имени';
const String kPeerDash = '—';
const String kPeerLabelButton = 'Имя';
const String kPeerLabelPlaceholder = 'имя устройства';
const String kPeerVerifyButton = 'Отпечаток…';
const String kPeerRevokeButton = 'Отозвать доверие…';
const String kPeerRestoreButton = 'Вернуть доверие';
const String kPeerDoctorButton = 'Диагностика…';
const String kPeerForgetButton = 'Забыть';
const String kPeerVerifyQuestion =
    'Вы сверили отпечаток этого устройства лично (или по видеосвязи)?\n\n'
    'Подтверждение - ваше решение: программа сама личность доказать не '
    'может, она только запомнит отметку.';
const String kPeerRevokeQuestion =
    'Отозвать доверие устройству?\n\nЕго манифесты и файлы перестанут '
    'приниматься при восстановлении (включая будущие).';
const String kPeerForgetQuestion =
    'Забыть устройство совсем?\n\nПри новом контакте оно вернётся как '
    'запомненное автоматически (TOFU).';
const String kPeerDoneToast = 'Готово';
const String kPeerReportEmpty = 'Отчёт пуст';
const String kPeerOk = 'ОК';
const String kPeerCancel = 'Отмена';
const String kPeerFindLabel = 'Найти участника по нику';
/// Хинт поиска канона несёт ник внутри `<code>`: карточка печатает тот же
/// ник между канонных частей текста (страж сверяет части, app.js:2083-2086).
const String kPeerSearchPrefix =
    'Поиск точный (DHT не ищет по части ника): собеседник набирает ваш '
    'ник ровно - как он сохранён здесь: ';
const String kPeerSearchSuffix =
    '. Один ник у разных ключей покажет всех - выбирайте по отпечатку.';
const String kPeerQueryPlaceholder = 'ник участника';
const String kPeerFindButton = 'Найти';
const String kPeerFindBusyButton = 'Ищу…';
const String kPeerSearchError = 'Поиск не удался';
const String kPeerSearchNetError = 'Поиск не удался (сеть)';
const String kPeerFoundNoChannelPrefix = 'DHT нашла адресов: ';
const String kPeerFoundNoChannelSuffix =
    ' - но ни один не прошёл проверку канала (TLS). На машине собеседника '
    'проверьте: приложение ЗАПУЩЕНО, версия b0.1.10, порт входящий открыт '
    '(строка «Брандмауэр» в журнале), участие включено.';
const String kPeerNoAddresses =
    'Адресов в сети нет: собеседник, вероятно, не запущен (LAN-адрес '
    'живёт в памяти работающего приложения) либо ник не объявлен - у него '
    'в этом же диалоге строка «объявлен ник … (приняли N)». Поиск точный: '
    'наберите столь же, сколько он сохранил (регистр не важен).';
const String kPeerProbeButton = 'Проверить адрес';
const String kPeerProbePrefix = 'канал открыт, ключ ';
const String kPeerProbeFirstPin = ' (первый контакт - запомнен)';
const String kPeerProbeVerified = ' · подтверждён';
const String kPeerProbeRevoked = ' · ДОВЕРИЕ ОТОЗВАНО';
const String kPeerPinned = ' · ключ запомнен';
const String kPeerNoResponse = 'нет ответа';
const String kPeerProbeFooter =
    '«Проверить адрес» открывает шифрованный канал и сверяет ключ '
    'участника - никаких запросов о видео. После проверки адрес работает '
    'и в восстановлении файлов.';

/// Строка диагностики по канону (app.js: peerStatusText) - ветки, склеенные
/// « · »; каждая названа, молчания нет (§8).
const String kPeerStatusNodes = 'узлов в DHT: ';
const String kPeerStatusExternal = 'внешний IP: ';
const String kPeerStatusIpUnknown = 'внешний IP: ещё не выучен';
const String kPeerStatusUpnp = 'UPnP: ';
const String kPeerStatusNickDeclared = 'объявлен ник «';
const String kPeerStatusNickClose = '»';
const String kPeerStatusAccepted = ' (приняли ';
const String kPeerStatusAcceptedClose = ')';
const String kPeerStatusNotAccepted = ' (пока не приняли)';
const String kPeerStatusNickNever = 'ник ещё не объявлялся';
const String kPeerStatusHello = 'LAN-приветствий получено: ';
const String kPeerStatusHelloNone = ' (соседи по сети не видны)';
const String kPeerStatusStrictOn = 'strict: вкл - только подтверждённые устройства';
const String kPeerStatusStrictOff = 'strict: выкл';
const String kPeerStatusMdnsSearch = 'mDNS: ищем, найдено ';
const String kPeerStatusMdnsOff = 'mDNS: выключен';
const String kPeerStatusMdnsMissing =
    'mDNS: zeroconf не установлена (pip install zeroconf)';

/// Каталоги участников (канон `catalogSectionHtml`/`catalogRowsHtml`
/// app.js:1970-2020 и обработчики `catalog-*` app.js:7518-7568): зеркало
/// подписанных снапшотов, восстановление по СВОЕЙ строке и забор чужой у
/// друга. Подписи - строки канона, отказы и пустота названы текстом (§8).
const String kPeerCatalogLabel = 'Каталоги участников';
const String kPeerCatalogHint =
    'Что лежит сейчас у участников (их подписанные снапшоты, зеркало с '
    'версиями строк). Восстановление идёт по вашей строке - чужие '
    'метаданные не принимаются. ';
const String kPeerCatalogOriginsPrefix = 'Зеркала: ';
const String kPeerCatalogOriginsEmpty = 'Пока пусто.';
const String kPeerCatalogEntriesSuffix = ' строк';
const String kPeerCatalogRefreshButton = 'Обновить каталоги';
const String kPeerCatalogQueryPlaceholder = 'поиск по названию/id';
const String kPeerCatalogSearchButton = 'Искать';
const String kPeerCatalogRestoreButton = 'Восстановить…';
const String kPeerCatalogFriendButton = 'Забрать у друга…';
const String kPeerCatalogEmptyRows =
    'В зеркалах ничего не найдено (обновите каталоги или измените запрос).';
const String kPeerCatalogSyncedPrefix = ' · синк ';
const String kPeerCatalogNotMine = ' · нет в моём индексе';
const String kPeerCatalogRefreshToast = 'Каталогов обновлено: ';
const String kPeerCatalogRefreshNetError =
    'Обновление каталогов не удалось (сеть)';
const String kPeerCatalogRestoreQuestion =
    'Восстановить файл у участника?\n\nПуть привычный: манифесты -> '
    'стоп-лист -> перенос -> sha256 -> структура.';
const String kPeerCatalogFriendQuestion =
    'Забрать файл у друга по ЕГО строке?\n\nЭто чужая строка: в ваш '
    'индекс она НЕ заводится, файл ляжет с пометкой происхождения '
    '(origin=friend). Хеш берётся из подписанного манифеста друга и '
    'сверяется по sha256 после переноса.';
const String kPeerCatalogRestoreToast = 'Запрос у участника запущен: ';
const String kPeerCatalogFriendToast = 'Забор у друга запущен: ';

/// Названные остаточки карточки (страж требует «волна W\d» и сверяет, что
/// канонные секции живят в app.js, а цели этих шагов карточка не проводит):
/// молча «диалог полный» выглядел бы обманом (§8).
const Map<String, String> kPeerBlocksNotBuilt = <String, String>{
  'wormhole':
      'Разовая передача по коду не построена: волна W3c шаг 4. Должны '
      'войти wormhole_status, wormhole_setup, wormhole_send и '
      'wormhole_receive; установка качает пакеты по явном согласии '
      'человека (§3.7).',
};

/// Цели шага W3c 4, которые эта карточка не проводит (§8: остаток назван,
/// а не молча вызван).
const List<String> kPeerNotBuiltTargets = <String>[
  'wormhole_status', 'wormhole_setup', 'wormhole_send', 'wormhole_receive',
];

/// Отпечаток по канону `meshFp` (app.js:1899-1906): первые 16 hex-символов
/// ключа, группы по 4; короткий ключ назван «—», а не молча.
String peerFpOf(Object? pubkey) {
  final String key = pubkey is String ? pubkey : '';
  if (key.length < 16) return kPeerDash;
  final String head = key.substring(0, 16).toLowerCase();
  return '${head.substring(0, 4)} ${head.substring(4, 8)} '
      '${head.substring(8, 12)} ${head.substring(12, 16)}';
}

/// Подпись устройства по канону (app.js:1914-1931): статус, здоровье, путь;
/// дата подтверждения - первые 10 символов канона (slice(0,10)).
String peerDeviceBadge(Map<String, Object?> device) {
  final Object? status = device['status'];
  String badge;
  if (status == 'verified') {
    final Object? verifiedAt = device['verified_at'];
    final String date = verifiedAt is String ? verifiedAt : '';
    badge = kPeerBadgeVerified +
        (date.isNotEmpty ? ' ${date.length > 10 ? date.substring(0, 10) : date}' : '');
  } else if (status == 'revoked') {
    badge = kPeerBadgeRevoked;
  } else {
    badge = kPeerBadgeTofu;
  }
  final Object? health = device['health'];
  if (health == 'alive') {
    badge += kPeerHealthAlive;
  } else if (health == 'dead') {
    badge += kPeerHealthDead;
  }
  final Object? path = device['path'];
  if (path is String && path.isNotEmpty) badge += '$kPeerDot$path';
  return badge;
}

/// Строка диагностики профиля по канону (app.js: peerStatusText): ветки по
/// снимку, « · » канона; каждая болезнь названа своей подписью (§8).
String peerStatusText(Map<String, Object?> profile) {
  final Object? statusRaw = profile['status'];
  final Map<String, Object?> s =
      statusRaw is Map ? Map<String, Object?>.from(statusRaw) : <String, Object?>{};
  final List<String> parts = <String>[
    '$kPeerStatusNodes${s['nodes'] ?? 0}',
  ];
  final Object? externalIp = s['external_ip'];
  if (externalIp is String && externalIp.isNotEmpty) {
    parts.add('$kPeerStatusExternal$externalIp');
  } else if (s['dht'] == true || s['dht'] == 1) {
    parts.add(kPeerStatusIpUnknown);
  }
  parts.add('$kPeerStatusUpnp${s['upnp'] ?? kPeerDash}');
  final Object? nickLast = s['nick_last'];
  if (nickLast is Map && (nickLast['nick'] as String? ?? '').isNotEmpty) {
    final String nick = '${nickLast['nick']}';
    final Object? accepted = nickLast['accepted'];
    final int count = accepted is num ? accepted.toInt() : 0;
    parts.add('$kPeerStatusNickDeclared$nick$kPeerStatusNickClose'
        '${count > 0 ? '$kPeerStatusAccepted$count$kPeerStatusAcceptedClose' : kPeerStatusNotAccepted}');
  } else {
    parts.add(kPeerStatusNickNever);
  }
  final Object helloRaw = s['hello_rx'] ?? 0;
  final int hello = helloRaw is num ? helloRaw.toInt() : 0;
  parts.add('$kPeerStatusHello$hello${hello > 0 ? '' : kPeerStatusHelloNone}');
  parts.add(profile['strict'] == true || profile['strict'] == 1
      ? kPeerStatusStrictOn
      : kPeerStatusStrictOff);
  final Object? mdnsRaw = s['mdns'];
  if (mdnsRaw is Map) {
    final Map<String, Object?> mdns = Map<String, Object?>.from(mdnsRaw);
    if (mdns['available'] != true && mdns['available'] != 1) {
      parts.add(kPeerStatusMdnsMissing);
    } else if (mdns['running'] == true || mdns['running'] == 1) {
      parts.add('$kPeerStatusMdnsSearch${mdns['found'] ?? 0}');
    } else {
      parts.add(kPeerStatusMdnsOff);
    }
  }
  return parts.join(kPeerDot);
}

/// Подпись результата проверки адреса по канону (app.js:2122-2129): отказ
/// печатается текстом бэкенка как есть, молчания нет (§8).
String peerProbeLine(Map<String, Object?> probe) {
  final Object? error = probe['error'];
  if (error is String && error.isNotEmpty) return error;
  String line = '$kPeerProbePrefix${probe['fingerprint'] ?? ''}';
  if (probe['new_pin'] == true || probe['new_pin'] == 1) {
    line += kPeerProbeFirstPin;
  }
  if (probe['trust'] == 'verified') line += kPeerProbeVerified;
  if (probe['revoked'] == true || probe['revoked'] == 1) {
    line += kPeerProbeRevoked;
  }
  return line;
}

class PeersCard extends StatefulWidget {
  const PeersCard({
    super.key,
    required this.facade,
    required this.actionLabel,
  });

  final Facade facade;

  /// Подпись кнопки из схемы (`action_label` поля `_peers`) - карточка
  /// печатает её, а не придумывает имя действия.
  final String actionLabel;

  @override
  State<PeersCard> createState() => _PeersCardState();
}

class _PeersCardState extends State<PeersCard> {
  Access? _access;
  String _notice = '';

  /// Состояние диалога: карточка живёт в отдельном route, поэтому правится
  /// полями через setDialogState (тот же приём, что аккаунты и согласие).
  Map<String, Object?>? _profile;
  String _dialogNotice = '';
  bool _busy = false;
  List<Object?> _results = const <Object?>[];
  int _found = 0;
  /// Поиск был проведён: пустой список назван канонной подписью «Адресов в
  /// сети нет…», а не молча (канон отличает это от «не искали» - app.js:2096).
  bool _searched = false;
  Map<String, Object?> _probes = <String, Object?>{};
  /// SAS (шаг 2): выбранный формат на устройство, показ и решения.
  final Map<String, String> _sasMethods = <String, String>{};
  Map<String, Object?>? _sasResult;
  String _sasError = '';
  String _sasNotice = '';
  bool _sasBusy = false;
  /// Каталоги (шаг 3): строки зеркала из `catalog_list` (null - ещё не
  /// искали: канон `peerState.catalogRows` рисует пустоту только после
  /// поиска) и ход обновления (канон гасит кнопку на время запроса).
  List<Object?>? _catalogRows;
  bool _catalogBusy = false;
  StateSetter? _setDialog;
  TextEditingController? _nickField;
  TextEditingController? _queryField;
  TextEditingController? _catalogQueryField;
  final Map<String, TextEditingController> _labelFields =
      <String, TextEditingController>{};

  @override
  void dispose() {
    for (final TextEditingController c in _labelFields.values) {
      c.dispose();
    }
    _labelFields.clear();
    _nickField?.dispose();
    _nickField = null;
    _queryField?.dispose();
    _queryField = null;
    _catalogQueryField?.dispose();
    _catalogQueryField = null;
    super.dispose();
  }

  /// Право подписано до запроса (§4): панель правит сеть, ник правит файл
  /// настроек сервера.
  Future<bool> _gate(String scope) async {
    final Access access = _access ?? await widget.facade.access();
    if (!access.has(scope)) {
      _notify(access.denial(scope));
      return false;
    }
    return true;
  }

  void _notify(String text) => setState(() => _notice = text);

  /// Правка состояния диалога: через setDialogState route (перестроение
  /// карточки из-под диалога бросило бы «dirty widget in the wrong
  /// build scope» - факт шага W3b).
  void _updateDialog(VoidCallback fn) {
    final StateSetter? setter = _setDialog;
    if (setter != null) {
      setter(fn);
    } else {
      setState(fn);
    }
  }

  /// Чтение профиля по канону `openPeerOverlay`: до ответа сервера тело
  /// называет «Читаю профиль…», отказ - канонную подпись (§8).
  Future<void> _loadProfile() async {
    try {
      final Map<String, Object?> res = await widget.facade.call('peer_profile', null);
      final Object? refusal = res['error'];
      _updateDialog(() {
        if (refusal is String && refusal.isNotEmpty) {
          _profile = null;
          _dialogNotice = refusal;
        } else {
          _profile = res;
          _nickField?.text = '${res['nick'] ?? ''}';
        }
      });
    } on ApiFailure catch (failure) {
      _updateDialog(() => _dialogNotice = '$kPeerProfileError · ${failure.reason}');
    }
  }

  Future<void> _openOverlay() async {
    if (!await _gate(kPeerScope)) return;
    // Прошлый диалог закрыт: его контроллеры гасим здесь, а не в момент
    // выхода (факт шага W3b: анимация route перестроит TextField позже).
    for (final TextEditingController c in _labelFields.values) {
      c.dispose();
    }
    _labelFields.clear();
    _nickField?.dispose();
    _queryField?.dispose();
    _profile = null;
    _dialogNotice = '';
    _busy = false;
    _results = const <Object?>[];
    _found = 0;
    _searched = false;
    _probes = <String, Object?>{};
    _sasMethods.clear();
    _sasResult = null;
    _sasError = '';
    _sasNotice = '';
    _sasBusy = false;
    _catalogRows = null;
    _catalogBusy = false;
    _catalogQueryField?.dispose();
    _nickField = TextEditingController();
    _queryField = TextEditingController();
    _catalogQueryField = TextEditingController();
    if (!mounted) return;
    // Тот же канон: оверлей открывается сразу, профиль читается асинхронно -
    // до ответа сервера тело называет «Читаю профиль…» (app.js:2053-2054).
    _loadProfile();
    await showDialog<void>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => StatefulBuilder(
        builder: (BuildContext context, StateSetter setDialogState) {
          _setDialog = setDialogState;
          final Map<String, Object?>? p = _profile;
          final List<Widget> body = <Widget>[];
          if (p == null) {
            if (_dialogNotice.isEmpty) {
              body.add(Semantics(liveRegion: true, label: kPeerLoading,
                  child: Text(kPeerLoading,
                      style: Theme.of(context).textTheme.bodySmall)));
            }
          } else {
            final String nickText = '${p['nick'] ?? ''}';
            body.add(Text(kPeerNickLabel,
                style: Theme.of(context).textTheme.titleSmall));
            body.add(dialogHint(context, kPeerNickHint));
            body.add(Row(
              children: <Widget>[
                Expanded(child: TextField(
                  key: const ValueKey<String>('peer-nick'),
                  controller: _nickField,
                  maxLength: 32,
                  decoration: InputDecoration(
                    hintText: kPeerNickPlaceholder,
                    border: const OutlineInputBorder(),
                  ),
                )),
                SizedBox(width: kMetrics.s2),
                OutlinedButton(onPressed: () => _saveNick(),
                    child: const Text(kPeerNickSave)),
              ],
            ));
            final bool enabled = p['enabled'] == true || p['enabled'] == 1;
            final bool dht = p['dht'] == true || p['dht'] == 1;
            final String participation =
                enabled ? (dht ? '' : kPeerParticipationDht) : kPeerParticipationOff;
            if (participation.isNotEmpty) {
              body.add(Semantics(liveRegion: true, label: participation,
                  child: Text(participation,
                      style: Theme.of(context).textTheme.bodySmall)));
            }
            final String status = peerStatusText(p);
            body.add(Semantics(liveRegion: true, label: status,
                child: Text(status, style: Theme.of(context).textTheme.bodySmall)));
            body.add(Text(kPeerFpLabel,
                style: Theme.of(context).textTheme.titleSmall));
            body.add(dialogHint(context, kPeerFpHint));
            body.add(Text('${p['fingerprint'] ?? kPeerDash}',
                style: Theme.of(context).textTheme.bodyMedium));
            body.add(Text(kPeerTrustLabel,
                style: Theme.of(context).textTheme.titleSmall));
            body.add(dialogHint(context, kPeerTrustHint));
            final List<Object?> devices =
                p['devices'] as List? ?? const <Object?>[];
            if (devices.isEmpty) {
              body.add(Semantics(liveRegion: true, label: kPeerDevicesEmpty,
                  child: Text(kPeerDevicesEmpty,
                      style: Theme.of(context).textTheme.bodySmall)));
            } else {
              for (final Object? device in devices) {
                if (device is Map) {
                  body.add(_deviceRow(context, Map<String, Object?>.from(device)));
                }
              }
            }
            // Каталоги участников (шаг 3): канон catalogSectionHtml -
            // секция после устройств, до поиска (app.js:2001-2020).
            body.add(_catalogSection(context));
            // SAS-панель: показ и два решения человека (шаг 2). Живёт здесь
            // же, без вложенного диалога - фокусная ловушка одна (§3.8).
            if (_sasResult != null || _sasError.isNotEmpty ||
                _sasNotice.isNotEmpty) {
              body.add(SasPanel(
                result: _sasResult,
                error: _sasError,
                notice: _sasNotice,
                busy: _sasBusy,
                onConfirm: _sasConfirm,
                onCancel: _sasCancel,
              ));
            }
            // Остаточки названы с волной (§8), а не молча: цели шага 4
            // здесь не проводятся (страж сверяет это отказом).
            for (final String caption in kPeerBlocksNotBuilt.values) {
              body.add(Semantics(liveRegion: true, label: caption,
                  child: Text(caption,
                      style: Theme.of(context).textTheme.bodySmall)));
            }
            body.add(Text(kPeerFindLabel,
                style: Theme.of(context).textTheme.titleSmall));
            body.add(dialogHint(context,
                '$kPeerSearchPrefix${nickText.isEmpty ? kPeerDash : nickText}$kPeerSearchSuffix'));
            body.add(Row(
              children: <Widget>[
                Expanded(child: TextField(
                  key: const ValueKey<String>('peer-query'),
                  controller: _queryField,
                  maxLength: 32,
                  decoration: InputDecoration(
                    hintText: kPeerQueryPlaceholder,
                    border: const OutlineInputBorder(),
                  ),
                )),
                SizedBox(width: kMetrics.s2),
                // Тот же канон: во время поиска кнопка гаснет и зовётся «Ищу…».
                OutlinedButton(
                  onPressed: _busy ? null : () => _search(_queryField?.text ?? ''),
                  child: Text(_busy ? kPeerFindBusyButton : kPeerFindButton),
                ),
              ],
            ));
          }
          if (_dialogNotice.isNotEmpty) {
            body.add(Semantics(liveRegion: true, label: _dialogNotice,
                child: Text(_dialogNotice,
                    style: Theme.of(context).textTheme.bodySmall)));
          }
          if (_searched) {
            body.add(_searchResults(context));
          }
          return DialogScaffold(
            title: kPeerOverlayTitle,
            exitName: 'close',
            showExitIcon: true,
            body: (BuildContext context, DialogTrap trap) => body,
            actions: (BuildContext context, DialogTrap trap) => <Widget>[
              OutlinedButton(focusNode: trap.node('close'),
                  onPressed: () => Navigator.pop(context),
                  child: const Text(kPeerClose)),
            ],
          );
        },
      ),
    );
    _setDialog = null;
    // Контроллеры диалога остаются живыми до следующего открытия (или
    // dispose карточки): анимация выхода перестроит TextField на последнем
    // кадре, мёртвый controller бросил бы assertion (факт шага W3b - куки).
    _profile = null;
  }

  Widget _deviceRow(BuildContext context, Map<String, Object?> device) {
    final String pubkey = '${device['pubkey'] ?? ''}';
    final String label = '${device['label'] ?? ''}';
    final TextEditingController field = _labelFields.putIfAbsent(
        pubkey, () => TextEditingController(text: label));
    final Object? lastAddr = device['last_addr'];
    final Object? path = device['path'];
    final List<Widget> children = <Widget>[
      Text(peerDeviceBadge(device),
          style: Theme.of(context).textTheme.bodyMedium),
      Text(label.isEmpty ? kPeerNoName : label,
          style: Theme.of(context).textTheme.bodySmall),
      Text(peerFpOf(device['pubkey']),
          style: Theme.of(context).textTheme.bodySmall),
      if (lastAddr is String && lastAddr.isNotEmpty)
        Text('$lastAddr${path is String && path.isNotEmpty ? '$kPeerDot$path' : ''}',
            style: Theme.of(context).textTheme.bodySmall),
      Row(
        children: <Widget>[
          Expanded(child: TextField(
            key: ValueKey<String>('peer-label-$pubkey'),
            controller: field,
            maxLength: 32,
            decoration: InputDecoration(
              hintText: kPeerLabelPlaceholder,
              border: const OutlineInputBorder(),
            ),
          )),
          SizedBox(width: kMetrics.s2),
          OutlinedButton(onPressed: () => _trustOp('label', pubkey, field.text),
              child: const Text(kPeerLabelButton)),
        ],
      ),
      Wrap(
        spacing: kMetrics.s2,
        runSpacing: kMetrics.s2,
        children: <Widget>[
          if (device['status'] == 'tofu')
            OutlinedButton(onPressed: () => _confirmQuestion(
                kPeerVerifyButton, kPeerVerifyQuestion, 'verify', pubkey),
                child: const Text(kPeerVerifyButton)),
          if (device['status'] == 'verified')
            OutlinedButton(onPressed: () => _confirmQuestion(
                kPeerRevokeButton, kPeerRevokeQuestion, 'revoke', pubkey),
                child: const Text(kPeerRevokeButton)),
          if (device['status'] == 'revoked')
            OutlinedButton(onPressed: () => _trustOp('restore', pubkey, null),
                child: const Text(kPeerRestoreButton)),
          OutlinedButton(onPressed: () => _doctor(pubkey),
              child: const Text(kPeerDoctorButton)),
          OutlinedButton(onPressed: () => _confirmQuestion(
              kPeerForgetButton, kPeerForgetQuestion, 'forget', pubkey),
              child: const Text(kPeerForgetButton)),
        ],
      ),
      // SAS (шаг 2): формат выбирает инициатор, кнопка зовёт trust_sas_begin.
      // Без адреса устройства сверка не начинается - это сказано текстом,
      // а не молчанием (канон app.js:7478-7481).
      Row(
        children: <Widget>[
          DropdownButton<String>(
            key: ValueKey<String>('sas-method-$pubkey'),
            value: _sasMethods[pubkey] ?? kSasMethods.first,
            items: <DropdownMenuItem<String>>[
              for (final String method in kSasMethods)
                DropdownMenuItem<String>(
                    value: method, child: Text(kSasMethodLabels[method]!)),
            ],
            onChanged: (String? value) {
              if (value != null) {
                _updateDialog(() => _sasMethods[pubkey] = value);
              }
            },
          ),
          SizedBox(width: kMetrics.s2),
          OutlinedButton(
              key: ValueKey<String>('sas-begin-$pubkey'),
              onPressed: _sasBusy
                  ? null
                  : () => _sasBegin(
                      lastAddr is String ? lastAddr : '', pubkey),
              child: Text(_sasBusy ? kSasBusy : kSasStartButton)),
        ],
      ),
    ];
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s2),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children),
    );
  }

  /// Секция каталогов по канону `catalogSectionHtml` (app.js:2001-2020):
  /// зеркала из профиля (`catalogs`), обновление, поиск и строки. Пустой
  /// список зеркал назван «Пока пусто.», а не молча (§8).
  Widget _catalogSection(BuildContext context) {
    final Map<String, Object?>? profile = _profile;
    final List<Object?> origins =
        profile?['catalogs'] as List? ?? const <Object?>[];
    final String originsText = origins.isEmpty
        ? kPeerCatalogOriginsEmpty
        : kPeerCatalogOriginsPrefix +
            origins.whereType<Map>().map((Map origin) {
              final Map<String, Object?> o = Map<String, Object?>.from(origin);
              final String label = '${o['label'] ?? ''}';
              final String who = label.isNotEmpty ? label : peerFpOf(o['origin']);
              return '$who$kPeerDot${o['entries'] ?? 0}$kPeerCatalogEntriesSuffix';
            }).join(kPeerDot);
    final List<Widget> children = <Widget>[
      Text(kPeerCatalogLabel, style: Theme.of(context).textTheme.titleSmall),
      dialogHint(context, '$kPeerCatalogHint$originsText'),
      Row(
        children: <Widget>[
          OutlinedButton(
            onPressed: _catalogBusy ? null : _catalogRefresh,
            child: const Text(kPeerCatalogRefreshButton),
          ),
          SizedBox(width: kMetrics.s2),
          Expanded(child: TextField(
            key: const ValueKey<String>('catalog-query'),
            controller: _catalogQueryField,
            maxLength: 80,
            decoration: InputDecoration(
              hintText: kPeerCatalogQueryPlaceholder,
              border: const OutlineInputBorder(),
            ),
          )),
          SizedBox(width: kMetrics.s2),
          OutlinedButton(
            onPressed: _catalogList,
            child: const Text(kPeerCatalogSearchButton),
          ),
        ],
      ),
    ];
    final List<Object?>? rows = _catalogRows;
    if (rows != null) {
      if (rows.isEmpty) {
        children.add(Semantics(liveRegion: true, label: kPeerCatalogEmptyRows,
            child: Text(kPeerCatalogEmptyRows,
                style: Theme.of(context).textTheme.bodySmall)));
      } else {
        // Канон рисует первые 60 строк (app.js:1977 slice(0, 60)): список
        // не раздувает диалог, остаток достижим поиском.
        for (final Object? row in rows.take(60)) {
          if (row is Map) {
            children.add(
                _catalogRow(context, Map<String, Object?>.from(row)));
          }
        }
      }
    }
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s2),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children),
    );
  }

  /// Строка зеркала по канону `catalogRowsHtml` (app.js:1970-1999): автор
  /// (метка устройства или отпечаток), дата синка, «нет в моём индексе»;
  /// своя строка восстанавливается, чужая забирается у друга.
  Widget _catalogRow(BuildContext context, Map<String, Object?> row) {
    final String title = '${row['title'] ?? row['remote_id'] ?? ''}';
    final String label = '${row['label'] ?? ''}';
    final String who = label.isNotEmpty ? label : peerFpOf(row['origin']);
    final Object? synced = row['synced_at'];
    final String syncedText = synced is String && synced.isNotEmpty
        ? kPeerCatalogSyncedPrefix +
            (synced.length > 10 ? synced.substring(0, 10) : synced)
        : '';
    final bool own = row['own_id'] != null;
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s2),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: <Widget>[
        Text(title, style: Theme.of(context).textTheme.bodyMedium),
        Text('$who$syncedText${own ? '' : kPeerCatalogNotMine}',
            style: Theme.of(context).textTheme.bodySmall),
        OutlinedButton(
          onPressed: own ? () => _catalogRestore(row) : () => _catalogFriend(row),
          child: Text(own ? kPeerCatalogRestoreButton : kPeerCatalogFriendButton),
        ),
      ]),
    );
  }

  Widget _searchResults(BuildContext context) {
    final List<Widget> parts = <Widget>[];
    if (_results.isEmpty) {
      // Две РАЗНЫЕ болезни не должны выглядеть одинаково (тот же канон
      // app.js:2097-2112): адреса дали, но канал не прошёл / адресов нет.
      parts.add(_found > 0
          ? Text('$kPeerFoundNoChannelPrefix$_found$kPeerFoundNoChannelSuffix',
              style: Theme.of(context).textTheme.bodySmall)
          : Text(kPeerNoAddresses,
              style: Theme.of(context).textTheme.bodySmall));
    } else {
      for (final Object? item in _results) {
        if (item is Map) {
          parts.add(_resultRow(context, Map<String, Object?>.from(item)));
        }
      }
      parts.add(Text(kPeerProbeFooter,
          style: Theme.of(context).textTheme.bodySmall));
    }
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s2),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: parts),
    );
  }

  Widget _resultRow(BuildContext context, Map<String, Object?> result) {
    final String addr = '${result['addr'] ?? ''}';
    final Object? probeRaw = _probes[addr];
    final String fp = '${result['fingerprint'] ?? ''}';
    final List<Widget> children = <Widget>[
      Text('${result['nick'] ?? ''}',
          style: Theme.of(context).textTheme.bodyMedium),
      Text('$fp${result['pinned'] == true || result['pinned'] == 1 ? kPeerPinned : ''}',
          style: Theme.of(context).textTheme.bodySmall),
      Text(addr, style: Theme.of(context).textTheme.bodySmall),
      TextButton(onPressed: () => _probe(addr, '${result['pubkey'] ?? ''}'),
          child: const Text(kPeerProbeButton)),
      if (probeRaw is Map)
        Semantics(liveRegion: true, label: peerProbeLine(Map<String, Object?>.from(probeRaw)),
            child: Text(peerProbeLine(Map<String, Object?>.from(probeRaw)),
                style: Theme.of(context).textTheme.bodySmall)),
    ];
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s2),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children),
    );
  }

  /// Запись ника: `save_setting` под server_config (§4); сводка канона
  /// называет объявление только когда участие включено (app.js:7395-7396).
  Future<void> _saveNick() async {
    if (!await _gate(kPeerSaveScope)) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'save_setting', <String, Object?>{
        'key': 'mesh_nick', 'value': _nickField?.text ?? '',
      });
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _updateDialog(() => _dialogNotice = refusal);
        return;
      }
      final bool enabled = _profile?['enabled'] == true ||
          _profile?['enabled'] == 1;
      _updateDialog(() => _dialogNotice = kPeerNickToast +
          (enabled ? kPeerNickToastAnnounced : ''));
      await _reloadProfile();
    } on ApiFailure catch (failure) {
      _updateDialog(() => _dialogNotice = failure.reason);
    }
  }

  /// Перечитать профиль после записи (тот же канон: openPeerOverlay после
  /// trust_op и nick-save) - сводка остаётся видимой на свежем снимке.
  Future<void> _reloadProfile() async {
    if (!await _gate(kPeerScope)) return;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('peer_profile', null);
      _updateDialog(() {
        _profile = res;
        _nickField?.text = '${res['nick'] ?? ''}';
      });
    } on ApiFailure catch (failure) {
      _updateDialog(() => _dialogNotice = failure.reason);
    }
  }

  Future<void> _search(String query) async {
    if (!await _gate(kPeerScope)) return;
    _updateDialog(() {
      _busy = true;
      _dialogNotice = '';
    });
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'nick_search', <String, Object?>{'query': query});
      final Object? refusal = res['error'];
      _updateDialog(() {
        _busy = false;
        if (refusal is String && refusal.isNotEmpty) {
          _dialogNotice = refusal;
          _results = const <Object?>[];
          _found = 0;
        } else if (res.isEmpty) {
          // Пустой ответ без отказа - канон называет «Поиск не удался»
          // (app.js:7408-7409), а не молча пустым списком (§8).
          _dialogNotice = kPeerSearchError;
          _results = const <Object?>[];
          _found = 0;
        } else {
          _results = res['results'] as List? ?? const <Object?>[];
          _found = (res['found'] as num? ?? 0).toInt();
          _searched = true;
        }
      });
    } on ApiFailure catch (failure) {
      _updateDialog(() {
        _busy = false;
        _dialogNotice = '$kPeerSearchNetError · ${failure.reason}';
      });
    }
  }

  /// «Проверить адрес» - тот же канон (app.js:7423-7431): канал открывает
  /// бэкенк, подпись результата печатается текстом ответа; пустой ответ
  /// назван канонным «нет ответа», молчания нет (§8).
  Future<void> _probe(String addr, String pubkey) async {
    if (!await _gate(kPeerScope)) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'nick_probe', <String, Object?>{'addr': addr, 'pubkey': pubkey});
      final Object? refusal = res['error'];
      _updateDialog(() {
        _probes[addr] = refusal is String && refusal.isNotEmpty
            ? <String, Object?>{'error': refusal}
            : (res.isEmpty ? <String, Object?>{'error': kPeerNoResponse} : res);
      });
    } on ApiFailure catch (failure) {
      _updateDialog(() =>
          _probes[addr] = <String, Object?>{'error': failure.reason});
    }
  }

  /// «Обновить каталоги» по канону app.js:7518-7531: право mesh до запроса,
  /// кнопка гаснет на время хода; отказ назван текстом бэкенка, успех -
  /// сводкой «Каталогов обновлено: N» и перечитыванием профиля (канон
  /// openPeerOverlay), сбой сети - канонной подписью с причиной (§8).
  Future<void> _catalogRefresh() async {
    if (!await _gate(kPeerScope)) return;
    _updateDialog(() {
      _catalogBusy = true;
      _dialogNotice = '';
    });
    try {
      final Map<String, Object?> res =
          await widget.facade.call('catalog_refresh', null);
      final Object? refusal = res['error'];
      _updateDialog(() {
        _catalogBusy = false;
        if (refusal is String && refusal.isNotEmpty) {
          _dialogNotice = refusal;
        } else {
          final List<Object?> fetched =
              res['fetched'] as List? ?? const <Object?>[];
          _dialogNotice = '$kPeerCatalogRefreshToast${fetched.length}';
        }
      });
      if (refusal == null) await _reloadProfile();
    } on ApiFailure catch (failure) {
      _updateDialog(() {
        _catalogBusy = false;
        _dialogNotice = '$kPeerCatalogRefreshNetError · ${failure.reason}';
      });
    }
  }

  /// Поиск по зеркалам по канону app.js:7533-7541: тело {query}; пустой
  /// ответ и пустой список названы подписью «В зеркалах ничего не найдено…»
  /// (§8), отказ - текстом бэкенка.
  Future<void> _catalogList() async {
    if (!await _gate(kPeerScope)) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'catalog_list',
          <String, Object?>{'query': _catalogQueryField?.text ?? ''});
      final Object? refusal = res['error'];
      _updateDialog(() {
        if (refusal is String && refusal.isNotEmpty) {
          _dialogNotice = refusal;
          _catalogRows = const <Object?>[];
        } else {
          _catalogRows = res['rows'] as List? ?? const <Object?>[];
        }
      });
    } on ApiFailure catch (failure) {
      _updateDialog(() => _dialogNotice = failure.reason);
    }
  }

  /// Восстановление СВОЕЙ строки по канону app.js:7558-7568: вопрос канона,
  /// право mesh до запроса, тело {remote_id, origin, addr} (форма
  /// app/api/mesh_catalog.py: catalog_restore), успех назван сводкой.
  Future<void> _catalogRestore(Map<String, Object?> row) async {
    if (!await _ask(kPeerCatalogRestoreButton, kPeerCatalogRestoreQuestion)) {
      return;
    }
    if (!await _gate(kPeerScope)) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'catalog_restore', <String, Object?>{
        'remote_id': '${row['remote_id'] ?? ''}',
        'origin': '${row['origin'] ?? ''}',
        'addr': '${row['addr'] ?? ''}',
      });
      final Object? refusal = res['error'];
      _updateDialog(() => _dialogNotice = refusal is String && refusal.isNotEmpty
          ? refusal
          : '$kPeerCatalogRestoreToast${res['title'] ?? ''}');
    } on ApiFailure catch (failure) {
      _updateDialog(() => _dialogNotice = failure.reason);
    }
  }

  /// Забор ЧУЖОЙ строки у друга по канону app.js:7542-7556: тело
  /// {remote_id, origin, addr, title} (форма app/api/mesh_catalog.py:
  /// catalog_restore_friend), вопрос канона предупреждает, что строка в
  /// индекс не заводится.
  Future<void> _catalogFriend(Map<String, Object?> row) async {
    if (!await _ask(kPeerCatalogFriendButton, kPeerCatalogFriendQuestion)) {
      return;
    }
    if (!await _gate(kPeerScope)) return;
    final String title = '${row['title'] ?? row['remote_id'] ?? ''}';
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'catalog_restore_friend', <String, Object?>{
        'remote_id': '${row['remote_id'] ?? ''}',
        'origin': '${row['origin'] ?? ''}',
        'addr': '${row['addr'] ?? ''}',
        'title': title,
      });
      final Object? refusal = res['error'];
      _updateDialog(() => _dialogNotice = refusal is String && refusal.isNotEmpty
          ? refusal
          : '$kPeerCatalogFriendToast${res['title'] ?? ''}');
    } on ApiFailure catch (failure) {
      _updateDialog(() => _dialogNotice = failure.reason);
    }
  }

  Future<void> _trustOp(String op, String pubkey, String? label) async {
    if (!await _gate(kPeerScope)) return;
    final Map<String, Object?> request = <String, Object?>{
      'op': op,
      'pubkey': pubkey,
      'label': ?label,
    };
    try {
      final Map<String, Object?> res = await widget.facade.call('trust_op', request);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _updateDialog(() => _dialogNotice = refusal);
        return;
      }
      if (op != 'label') _updateDialog(() => _dialogNotice = kPeerDoneToast);
      await _reloadProfile();
    } on ApiFailure catch (failure) {
      _updateDialog(() => _dialogNotice = failure.reason);
    }
  }

  /// SAS (шаг 2): начать сверку с устройством. Пин адреса не пишется -
  /// устройство подтверждается только решением человека (`_sasConfirm`).
  /// Формат выбирает инициатор; показ рендерится `SasShow`.
  Future<void> _sasBegin(String addr, String pubkey) async {
    if (addr.isEmpty) {
      _updateDialog(() => _sasNotice = kSasNoAddr);
      return;
    }
    if (!await _gate(kPeerScope)) return;
    final String method = _sasMethods[pubkey] ?? kSasMethods.first;
    _updateDialog(() {
      _sasBusy = true;
      _sasError = '';
      _sasNotice = '';
      _sasResult = null;
    });
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'trust_sas_begin',
          <String, Object?>{'addr': addr, 'method': method});
      final Object? refusal = res['error'];
      _updateDialog(() {
        _sasBusy = false;
        if (refusal is String && refusal.isNotEmpty) {
          _sasError = refusal;
        } else {
          _sasResult = res;
        }
      });
    } on ApiFailure catch (failure) {
      _updateDialog(() {
        _sasBusy = false;
        _sasError = failure.reason;
      });
    }
  }

  /// Человек сверил показ голосом и подтвердил: только теперь truststore.
  Future<void> _sasConfirm() async {
    final String pubkey = '${_sasResult?['pubkey'] ?? ''}';
    if (pubkey.isEmpty) return;
    _updateDialog(() => _sasBusy = true);
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'trust_sas_confirm', <String, Object?>{'pubkey': pubkey});
      final Object? refusal = res['error'];
      _updateDialog(() {
        _sasBusy = false;
        if (refusal is String && refusal.isNotEmpty) {
          _sasError = refusal;
          return;
        }
        _sasResult = null;
        _sasError = '';
        _sasNotice = kSasConfirmed;
      });
      if (refusal == null) await _reloadProfile();
    } on ApiFailure catch (failure) {
      _updateDialog(() {
        _sasBusy = false;
        _sasError = failure.reason;
      });
    }
  }

  /// «Не совпало»: цель trust_sas_confirm НЕ вызывается - устройство
  /// остаётся неподтверждённым, и это сказано текстом.
  void _sasCancel() {
    _updateDialog(() {
      _sasResult = null;
      _sasError = '';
      _sasNotice = kSasCancelled;
    });
  }

  /// Вопрос канона общим диалогом §3.8: тело - канонный вопрос, вход
  /// диалога - «Отклонить» (разрушительное решение не по Enter). Возвращает
  /// решение человека; отмена и выход дают false.
  Future<bool> _ask(String title, String question) async {
    final bool? accepted = await showDialog<bool>(
      context: context,
      builder: (BuildContext dialogContext) => DialogScaffold(
        title: title,
        exitName: 'decline',
        showExitIcon: false,
        body: (BuildContext context, DialogTrap trap) => <Widget>[
          Text(question, style: Theme.of(context).textTheme.bodyMedium),
        ],
        actions: (BuildContext context, DialogTrap trap) => <Widget>[
          FilledButton(focusNode: trap.node('accept'),
              onPressed: () => Navigator.pop(context, true),
              child: const Text(kPeerOk)),
          OutlinedButton(focusNode: trap.node('decline'),
              onPressed: () => Navigator.pop(context, false),
              child: const Text(kPeerCancel)),
        ],
      ),
    );
    return accepted == true;
  }

  /// Подтверждение по канону `window.confirm`: тело - канонный вопрос,
  /// вход диалога - «Отклонить» (§3.8: разрушительное решение не по Enter).
  Future<void> _confirmQuestion(String title, String question,
      String op, String pubkey) async {
    if (await _ask(title, question)) await _trustOp(op, pubkey, null);
  }

  /// Отчёт диагностики: канон ведёт его тем же confirm; текст отчёта
  /// приходит от бэкенка, пустой ответ назван канонной подписью (§8).
  Future<void> _doctor(String pubkey) async {
    if (!await _gate(kPeerScope)) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'device_doctor', <String, Object?>{'pubkey': pubkey});
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _updateDialog(() => _dialogNotice = refusal);
        return;
      }
      final Object? report = res['report'];
      if (!mounted) return;
      await showDialog<void>(
        context: context,
        builder: (BuildContext dialogContext) => DialogScaffold(
          title: kPeerDoctorButton,
          exitName: 'ok',
          showExitIcon: false,
          body: (BuildContext context, DialogTrap trap) => <Widget>[
            Text(report is String && report.isNotEmpty ? report : kPeerReportEmpty,
                style: Theme.of(context).textTheme.bodyMedium),
          ],
          actions: (BuildContext context, DialogTrap trap) => <Widget>[
            FilledButton(focusNode: trap.node('ok'),
                onPressed: () => Navigator.pop(context),
                child: const Text(kPeerOk)),
          ],
        ),
      );
    } on ApiFailure catch (failure) {
      _updateDialog(() => _dialogNotice = failure.reason);
    }
  }

  @override
  Widget build(BuildContext context) {
    final List<Widget> children = <Widget>[
      OutlinedButton(onPressed: _openOverlay, child: Text(widget.actionLabel)),
      if (_notice.isNotEmpty)
        Semantics(liveRegion: true, label: _notice,
            child: Text(_notice, style: Theme.of(context).textTheme.bodySmall)),
    ];
    return Padding(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s3),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children),
    );
  }
}
