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
/// Разовая передача по коду (W3c шаг 4) построена по канону
/// `wormholeSectionHtml` (app.js:2023-2049) и обработчикам `wh-*`
/// (app.js:7571-7615): `wormhole_status` читается при открытии диалога
/// (app.js:1859-1862), установка идёт `wormhole_setup` только после явного
/// согласия человека (§3.7 - она качает пакеты), файл уходит
/// `wormhole_send {path}`, принимается `wormhole_receive {code}` - формы
/// тел читаются в app/api/wormhole.py. Право подписано до каждого запроса:
/// установка правит окружение сервера (`server_config`), передача и
/// статус - `mesh` (app/http/scopes.py). Остаточков у диалога больше нет:
/// [kPeerBlocksNotBuilt] и [kPeerNotBuiltTargets] пусты, и страж сверяет
/// эту пустоту, а не верит комментарию.
/// Подписи кнопок подтверждений канон ведёт через `window.confirm`: тело
/// диалога канонное, кнопки рисует браузер - Dart держит «ОК»/«Отмена»,
/// это названо расхождением (страж сверяет тело и вход §3.8).
library;

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'motion.dart';
import 'neumorphism.dart';
import 'sas_panel.dart';
import 'theme.dart';
import 'i18n.dart';

/// Право панели участников (app/http/scopes.py: peer_profile, nick_search,
/// nick_probe, trust_op, device_doctor).
const String kPeerScope = 'mesh';

/// Право записи ника (цель save_setting - app/http/scopes.py: server_config).
const String kPeerSaveScope = 'server_config';

/// Право установки wormhole (app/http/scopes.py: wormhole_setup -
/// server_config: установка создаёт venv и качает пакеты в профиль сервера).
const String kPeerSetupScope = 'server_config';

/// Право предупреждения о правах на передаваемый файл (app/http/scopes.py:
/// legal_accept - queue; LEG-3 фиксирует согласие человека, а не гейт).
const String kPeerLegalScope = 'queue';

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

/// Разовая передача по коду (канон `wormholeSectionHtml` app.js:2023-2049 и
/// обработчики `wh-*` app.js:7571-7615): magic-wormhole ставится в отдельное
/// окружение только по явному согласию человека (§3.7 - установка качает
/// пакеты), файл уходит и принимается по короткому коду. Код живёт только в
/// теле запроса: карточка не повторяет его в сводках (в журнал сервера тела
/// не пишутся, §8).
const String kPeerWormholeLabel = 'Разовая передача по коду';
const String kPeerWormholeHint =
    'magic-wormhole: файл уходит по короткому коду (например '
    '7-кот-слово-дерево) - без адресов, портов и брандмауэра; код сообщают '
    'собеседнику. Установка отдельная, в изолированное окружение (в exe не '
    'вшивается). Ход и код - в журнал. ';
const String kPeerWormholeInstalled = 'Установлен.';
const String kPeerWormholeNotInstalled = 'Не установлен.';
const String kPeerWormholeBusy =
    'Идёт установка или передача - ждите сообщения в журнале…';
const String kPeerWormholeSetupButton = 'Установить…';
const String kPeerWormholePathPlaceholder = 'путь к файлу';
const String kPeerWormholeSendButton = 'Отправить…';
const String kPeerWormholeCodePlaceholder = '7-кот-слово-дерево';
const String kPeerWormholeReceiveButton = 'Принять…';
const String kPeerWormholeSetupQuestion =
    'Поставить magic-wormhole в отдельное окружение?\n\n'
    'Первый раз качает пакеты (минуты); ход - в журнал.';
const String kPeerWormholeSetupStarted = 'Установка запущена - смотрите журнал';
const String kPeerWormholePathMissing = 'Укажите путь к файлу';
const String kPeerWormholeSendQuestion =
    'Отправить файл по коду wormhole?\n\n'
    'Код появится в журнале - передайте его собеседнику.';
const String kPeerWormholeSendStarted = 'Отправка запущена - код в журнале';
const String kPeerWormholeSendCancelled = 'Отправка отменена';
const String kPeerWormholeCodeMissing = 'Укажите код передачи';
const String kPeerWormholeReceiveStarted = 'Приём запущен - итог в журнале';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get sasPanelCancelled => AppI18n.text((l10n) => l10n.uiSasPanelCancelled, kSasCancelled);
  static String get sasPanelConfirmed => AppI18n.text((l10n) => l10n.uiSasPanelConfirmed, kSasConfirmed);
  static String get sasPanelNoAddr => AppI18n.text((l10n) => l10n.uiSasPanelNoAddr, kSasNoAddr);
  static String get sasPanelStartButton => AppI18n.text((l10n) => l10n.uiSasPanelStartButton, kSasStartButton);
  static String get sasPanelBusy => AppI18n.text((l10n) => l10n.uiSasPanelBusy, kSasBusy);
  static String get peersCardStatusNodes => AppI18n.text((l10n) => l10n.uiPeersCardStatusNodes, kPeerStatusNodes);
  static String get peersCardStatusExternal => AppI18n.text((l10n) => l10n.uiPeersCardStatusExternal, kPeerStatusExternal);
  static String get peersCardStatusNickDeclared => AppI18n.text((l10n) => l10n.uiPeersCardStatusNickDeclared, kPeerStatusNickDeclared);
  static String get peersCardStatusAccepted => AppI18n.text((l10n) => l10n.uiPeersCardStatusAccepted, kPeerStatusAccepted);
  static String get peersCardStatusHello => AppI18n.text((l10n) => l10n.uiPeersCardStatusHello, kPeerStatusHello);
  static String get peersCardStatusMdnsSearch => AppI18n.text((l10n) => l10n.uiPeersCardStatusMdnsSearch, kPeerStatusMdnsSearch);
  static String get peersCardProbePrefix => AppI18n.text((l10n) => l10n.uiPeersCardProbePrefix, kPeerProbePrefix);
  static String get peersCardProfileError => AppI18n.text((l10n) => l10n.uiPeersCardProfileError, kPeerProfileError);
  static String get peersCardSearchPrefix => AppI18n.text((l10n) => l10n.uiPeersCardSearchPrefix, kPeerSearchPrefix);
  static String get peersCardSearchSuffix => AppI18n.text((l10n) => l10n.uiPeersCardSearchSuffix, kPeerSearchSuffix);
  static String get peersCardCatalogEntriesSuffix => AppI18n.text((l10n) => l10n.uiPeersCardCatalogEntriesSuffix, kPeerCatalogEntriesSuffix);
  static String get peersCardCatalogHint => AppI18n.text((l10n) => l10n.uiPeersCardCatalogHint, kPeerCatalogHint);
  static String get peersCardWormholeHint => AppI18n.text((l10n) => l10n.uiPeersCardWormholeHint, kPeerWormholeHint);
  static String get peersCardFoundNoChannelPrefix => AppI18n.text((l10n) => l10n.uiPeersCardFoundNoChannelPrefix, kPeerFoundNoChannelPrefix);
  static String get peersCardFoundNoChannelSuffix => AppI18n.text((l10n) => l10n.uiPeersCardFoundNoChannelSuffix, kPeerFoundNoChannelSuffix);
  static String get peersCardSearchNetError => AppI18n.text((l10n) => l10n.uiPeersCardSearchNetError, kPeerSearchNetError);
  static String get peersCardCatalogRefreshToast => AppI18n.text((l10n) => l10n.uiPeersCardCatalogRefreshToast, kPeerCatalogRefreshToast);
  static String get peersCardCatalogRefreshNetError => AppI18n.text((l10n) => l10n.uiPeersCardCatalogRefreshNetError, kPeerCatalogRefreshNetError);
  static String get peersCardCatalogRestoreToast => AppI18n.text((l10n) => l10n.uiPeersCardCatalogRestoreToast, kPeerCatalogRestoreToast);
  static String get peersCardCatalogFriendToast => AppI18n.text((l10n) => l10n.uiPeersCardCatalogFriendToast, kPeerCatalogFriendToast);
  static String get peersCardOverlayTitle => AppI18n.text((l10n) => l10n.uiPeersCardOverlayTitle, kPeerOverlayTitle);
  static String get peersCardClose => AppI18n.text((l10n) => l10n.uiPeersCardClose, kPeerClose);
  static String get peersCardLoading => AppI18n.text((l10n) => l10n.uiPeersCardLoading, kPeerLoading);
  static String get peersCardNickLabel => AppI18n.text((l10n) => l10n.uiPeersCardNickLabel, kPeerNickLabel);
  static String get peersCardNickHint => AppI18n.text((l10n) => l10n.uiPeersCardNickHint, kPeerNickHint);
  static String get peersCardNickPlaceholder => AppI18n.text((l10n) => l10n.uiPeersCardNickPlaceholder, kPeerNickPlaceholder);
  static String get peersCardNickSave => AppI18n.text((l10n) => l10n.uiPeersCardNickSave, kPeerNickSave);
  static String get peersCardParticipationDht => AppI18n.text((l10n) => l10n.uiPeersCardParticipationDht, kPeerParticipationDht);
  static String get peersCardParticipationOff => AppI18n.text((l10n) => l10n.uiPeersCardParticipationOff, kPeerParticipationOff);
  static String get peersCardNickToast => AppI18n.text((l10n) => l10n.uiPeersCardNickToast, kPeerNickToast);
  static String get peersCardNickToastAnnounced => AppI18n.text((l10n) => l10n.uiPeersCardNickToastAnnounced, kPeerNickToastAnnounced);
  static String get peersCardFpLabel => AppI18n.text((l10n) => l10n.uiPeersCardFpLabel, kPeerFpLabel);
  static String get peersCardFpHint => AppI18n.text((l10n) => l10n.uiPeersCardFpHint, kPeerFpHint);
  static String get peersCardTrustLabel => AppI18n.text((l10n) => l10n.uiPeersCardTrustLabel, kPeerTrustLabel);
  static String get peersCardTrustHint => AppI18n.text((l10n) => l10n.uiPeersCardTrustHint, kPeerTrustHint);
  static String get peersCardDevicesEmpty => AppI18n.text((l10n) => l10n.uiPeersCardDevicesEmpty, kPeerDevicesEmpty);
  static String get peersCardBadgeVerified => AppI18n.text((l10n) => l10n.uiPeersCardBadgeVerified, kPeerBadgeVerified);
  static String get peersCardBadgeRevoked => AppI18n.text((l10n) => l10n.uiPeersCardBadgeRevoked, kPeerBadgeRevoked);
  static String get peersCardBadgeTofu => AppI18n.text((l10n) => l10n.uiPeersCardBadgeTofu, kPeerBadgeTofu);
  static String get peersCardHealthAlive => AppI18n.text((l10n) => l10n.uiPeersCardHealthAlive, kPeerHealthAlive);
  static String get peersCardHealthDead => AppI18n.text((l10n) => l10n.uiPeersCardHealthDead, kPeerHealthDead);
  static String get peersCardNoName => AppI18n.text((l10n) => l10n.uiPeersCardNoName, kPeerNoName);
  static String get peersCardLabelButton => AppI18n.text((l10n) => l10n.uiPeersCardLabelButton, kPeerLabelButton);
  static String get peersCardLabelPlaceholder => AppI18n.text((l10n) => l10n.uiPeersCardLabelPlaceholder, kPeerLabelPlaceholder);
  static String get peersCardVerifyButton => AppI18n.text((l10n) => l10n.uiPeersCardVerifyButton, kPeerVerifyButton);
  static String get peersCardRevokeButton => AppI18n.text((l10n) => l10n.uiPeersCardRevokeButton, kPeerRevokeButton);
  static String get peersCardRestoreButton => AppI18n.text((l10n) => l10n.uiPeersCardRestoreButton, kPeerRestoreButton);
  static String get peersCardDoctorButton => AppI18n.text((l10n) => l10n.uiPeersCardDoctorButton, kPeerDoctorButton);
  static String get peersCardForgetButton => AppI18n.text((l10n) => l10n.uiPeersCardForgetButton, kPeerForgetButton);
  static String get peersCardVerifyQuestion => AppI18n.text((l10n) => l10n.uiPeersCardVerifyQuestion, kPeerVerifyQuestion);
  static String get peersCardRevokeQuestion => AppI18n.text((l10n) => l10n.uiPeersCardRevokeQuestion, kPeerRevokeQuestion);
  static String get peersCardForgetQuestion => AppI18n.text((l10n) => l10n.uiPeersCardForgetQuestion, kPeerForgetQuestion);
  static String get peersCardDoneToast => AppI18n.text((l10n) => l10n.uiPeersCardDoneToast, kPeerDoneToast);
  static String get peersCardReportEmpty => AppI18n.text((l10n) => l10n.uiPeersCardReportEmpty, kPeerReportEmpty);
  static String get peersCardOk => AppI18n.text((l10n) => l10n.uiPeersCardOk, kPeerOk);
  static String get btnStop => AppI18n.text((l10n) => l10n.btnStop, kPeerCancel);
  static String get peersCardFindLabel => AppI18n.text((l10n) => l10n.uiPeersCardFindLabel, kPeerFindLabel);
  static String get peersCardQueryPlaceholder => AppI18n.text((l10n) => l10n.uiPeersCardQueryPlaceholder, kPeerQueryPlaceholder);
  static String get peersCardFindButton => AppI18n.text((l10n) => l10n.uiPeersCardFindButton, kPeerFindButton);
  static String get peersCardFindBusyButton => AppI18n.text((l10n) => l10n.uiPeersCardFindBusyButton, kPeerFindBusyButton);
  static String get peersCardSearchError => AppI18n.text((l10n) => l10n.uiPeersCardSearchError, kPeerSearchError);
  static String get peersCardNoAddresses => AppI18n.text((l10n) => l10n.uiPeersCardNoAddresses, kPeerNoAddresses);
  static String get peersCardProbeButton => AppI18n.text((l10n) => l10n.uiPeersCardProbeButton, kPeerProbeButton);
  static String get peersCardProbeFirstPin => AppI18n.text((l10n) => l10n.uiPeersCardProbeFirstPin, kPeerProbeFirstPin);
  static String get peersCardProbeVerified => AppI18n.text((l10n) => l10n.uiPeersCardProbeVerified, kPeerProbeVerified);
  static String get peersCardProbeRevoked => AppI18n.text((l10n) => l10n.uiPeersCardProbeRevoked, kPeerProbeRevoked);
  static String get peersCardNoResponse => AppI18n.text((l10n) => l10n.uiPeersCardNoResponse, kPeerNoResponse);
  static String get peersCardProbeFooter => AppI18n.text((l10n) => l10n.uiPeersCardProbeFooter, kPeerProbeFooter);
  static String get peersCardStatusIpUnknown => AppI18n.text((l10n) => l10n.uiPeersCardStatusIpUnknown, kPeerStatusIpUnknown);
  static String get peersCardStatusNickNever => AppI18n.text((l10n) => l10n.uiPeersCardStatusNickNever, kPeerStatusNickNever);
  static String get peersCardStatusStrictOn => AppI18n.text((l10n) => l10n.uiPeersCardStatusStrictOn, kPeerStatusStrictOn);
  static String get peersCardStatusStrictOff => AppI18n.text((l10n) => l10n.uiPeersCardStatusStrictOff, kPeerStatusStrictOff);
  static String get peersCardStatusMdnsOff => AppI18n.text((l10n) => l10n.uiPeersCardStatusMdnsOff, kPeerStatusMdnsOff);
  static String get peersCardStatusMdnsMissing => AppI18n.text((l10n) => l10n.uiPeersCardStatusMdnsMissing, kPeerStatusMdnsMissing);
  static String get peersCardCatalogLabel => AppI18n.text((l10n) => l10n.uiPeersCardCatalogLabel, kPeerCatalogLabel);
  static String get peersCardCatalogOriginsPrefix => AppI18n.text((l10n) => l10n.uiPeersCardCatalogOriginsPrefix, kPeerCatalogOriginsPrefix);
  static String get peersCardCatalogOriginsEmpty => AppI18n.text((l10n) => l10n.uiPeersCardCatalogOriginsEmpty, kPeerCatalogOriginsEmpty);
  static String get peersCardCatalogRefreshButton => AppI18n.text((l10n) => l10n.uiPeersCardCatalogRefreshButton, kPeerCatalogRefreshButton);
  static String get peersCardCatalogQueryPlaceholder => AppI18n.text((l10n) => l10n.uiPeersCardCatalogQueryPlaceholder, kPeerCatalogQueryPlaceholder);
  static String get peersCardCatalogSearchButton => AppI18n.text((l10n) => l10n.uiPeersCardCatalogSearchButton, kPeerCatalogSearchButton);
  static String get peersCardCatalogRestoreButton => AppI18n.text((l10n) => l10n.uiPeersCardCatalogRestoreButton, kPeerCatalogRestoreButton);
  static String get peersCardCatalogFriendButton => AppI18n.text((l10n) => l10n.uiPeersCardCatalogFriendButton, kPeerCatalogFriendButton);
  static String get peersCardCatalogEmptyRows => AppI18n.text((l10n) => l10n.uiPeersCardCatalogEmptyRows, kPeerCatalogEmptyRows);
  static String get peersCardCatalogSyncedPrefix => AppI18n.text((l10n) => l10n.uiPeersCardCatalogSyncedPrefix, kPeerCatalogSyncedPrefix);
  static String get peersCardCatalogRestoreQuestion => AppI18n.text((l10n) => l10n.uiPeersCardCatalogRestoreQuestion, kPeerCatalogRestoreQuestion);
  static String get peersCardCatalogFriendQuestion => AppI18n.text((l10n) => l10n.uiPeersCardCatalogFriendQuestion, kPeerCatalogFriendQuestion);
  static String get peersCardWormholeLabel => AppI18n.text((l10n) => l10n.uiPeersCardWormholeLabel, kPeerWormholeLabel);
  static String get peersCardWormholeBusy => AppI18n.text((l10n) => l10n.uiPeersCardWormholeBusy, kPeerWormholeBusy);
  static String get peersCardWormholeSetupButton => AppI18n.text((l10n) => l10n.uiPeersCardWormholeSetupButton, kPeerWormholeSetupButton);
  static String get peersCardWormholePathPlaceholder => AppI18n.text((l10n) => l10n.uiPeersCardWormholePathPlaceholder, kPeerWormholePathPlaceholder);
  static String get peersCardWormholeSendButton => AppI18n.text((l10n) => l10n.uiPeersCardWormholeSendButton, kPeerWormholeSendButton);
  static String get peersCardWormholeCodePlaceholder => AppI18n.text((l10n) => l10n.uiPeersCardWormholeCodePlaceholder, kPeerWormholeCodePlaceholder);
  static String get peersCardWormholeReceiveButton => AppI18n.text((l10n) => l10n.uiPeersCardWormholeReceiveButton, kPeerWormholeReceiveButton);
  static String get peersCardWormholeSetupQuestion => AppI18n.text((l10n) => l10n.uiPeersCardWormholeSetupQuestion, kPeerWormholeSetupQuestion);
  static String get peersCardWormholeSetupStarted => AppI18n.text((l10n) => l10n.uiPeersCardWormholeSetupStarted, kPeerWormholeSetupStarted);
  static String get peersCardWormholePathMissing => AppI18n.text((l10n) => l10n.uiPeersCardWormholePathMissing, kPeerWormholePathMissing);
  static String get peersCardWormholeSendQuestion => AppI18n.text((l10n) => l10n.uiPeersCardWormholeSendQuestion, kPeerWormholeSendQuestion);
  static String get peersCardWormholeSendStarted => AppI18n.text((l10n) => l10n.uiPeersCardWormholeSendStarted, kPeerWormholeSendStarted);
  static String get peersCardWormholeSendCancelled => AppI18n.text((l10n) => l10n.uiPeersCardWormholeSendCancelled, kPeerWormholeSendCancelled);
  static String get peersCardWormholeCodeMissing => AppI18n.text((l10n) => l10n.uiPeersCardWormholeCodeMissing, kPeerWormholeCodeMissing);
  static String get peersCardWormholeReceiveStarted => AppI18n.text((l10n) => l10n.uiPeersCardWormholeReceiveStarted, kPeerWormholeReceiveStarted);
  static String get peersCardPinned => AppI18n.text((l10n) => l10n.uiPeersCardPinned, kPeerPinned);
  static String get peersCardStatusNotAccepted => AppI18n.text((l10n) => l10n.uiPeersCardStatusNotAccepted, kPeerStatusNotAccepted);
  static String get peersCardStatusHelloNone => AppI18n.text((l10n) => l10n.uiPeersCardStatusHelloNone, kPeerStatusHelloNone);
  static String get peersCardCatalogNotMine => AppI18n.text((l10n) => l10n.uiPeersCardCatalogNotMine, kPeerCatalogNotMine);
  static String get peersCardWormholeInstalled => AppI18n.text((l10n) => l10n.uiPeersCardWormholeInstalled, kPeerWormholeInstalled);
  static String get peersCardWormholeNotInstalled => AppI18n.text((l10n) => l10n.uiPeersCardWormholeNotInstalled, kPeerWormholeNotInstalled);
}

/// Названные остаточки карточки: wormhole (W3c шаг 4) был последним, и этот
/// шаг его построил. Карта пустая ЧЕСТНО - её пустоту сверяет страж
/// (tools/check_flutter_mirror.py: peers_problems), а не комментарий:
/// вернувшийся остаток обязан назвать волну (§8).
const Map<String, String> kPeerBlocksNotBuilt = <String, String>{};

/// Цели шагов W3c, которые эта карточка не проводит: пусто - все цели
/// диалога проводятся. Пустоту сверяет тот же страж; построенная цель не
/// может числиться непостроенной, а новая - пропасть молча (§8).
const List<String> kPeerNotBuiltTargets = <String>[];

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
    badge = _L10n.peersCardBadgeVerified +
        (date.isNotEmpty ? ' ${date.length > 10 ? date.substring(0, 10) : date}' : '');
  } else if (status == 'revoked') {
    badge = _L10n.peersCardBadgeRevoked;
  } else {
    badge = _L10n.peersCardBadgeTofu;
  }
  final Object? health = device['health'];
  if (health == 'alive') {
    badge += _L10n.peersCardHealthAlive;
  } else if (health == 'dead') {
    badge += _L10n.peersCardHealthDead;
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
    '${_L10n.peersCardStatusNodes}${s['nodes'] ?? 0}',
  ];
  final Object? externalIp = s['external_ip'];
  if (externalIp is String && externalIp.isNotEmpty) {
    parts.add('${_L10n.peersCardStatusExternal}$externalIp');
  } else if (s['dht'] == true || s['dht'] == 1) {
    parts.add(_L10n.peersCardStatusIpUnknown);
  }
  parts.add('$kPeerStatusUpnp${s['upnp'] ?? kPeerDash}');
  final Object? nickLast = s['nick_last'];
  if (nickLast is Map && (nickLast['nick'] as String? ?? '').isNotEmpty) {
    final String nick = '${nickLast['nick']}';
    final Object? accepted = nickLast['accepted'];
    final int count = accepted is num ? accepted.toInt() : 0;
    parts.add('${_L10n.peersCardStatusNickDeclared}$nick$kPeerStatusNickClose'
        '${count > 0 ? '${_L10n.peersCardStatusAccepted}$count$kPeerStatusAcceptedClose' : _L10n.peersCardStatusNotAccepted}');
  } else {
    parts.add(_L10n.peersCardStatusNickNever);
  }
  final Object helloRaw = s['hello_rx'] ?? 0;
  final int hello = helloRaw is num ? helloRaw.toInt() : 0;
  parts.add('${_L10n.peersCardStatusHello}$hello${hello > 0 ? '' : _L10n.peersCardStatusHelloNone}');
  parts.add(profile['strict'] == true || profile['strict'] == 1
      ? _L10n.peersCardStatusStrictOn
      : _L10n.peersCardStatusStrictOff);
  final Object? mdnsRaw = s['mdns'];
  if (mdnsRaw is Map) {
    final Map<String, Object?> mdns = Map<String, Object?>.from(mdnsRaw);
    if (mdns['available'] != true && mdns['available'] != 1) {
      parts.add(_L10n.peersCardStatusMdnsMissing);
    } else if (mdns['running'] == true || mdns['running'] == 1) {
      parts.add('${_L10n.peersCardStatusMdnsSearch}${mdns['found'] ?? 0}');
    } else {
      parts.add(_L10n.peersCardStatusMdnsOff);
    }
  }
  return parts.join(kPeerDot);
}

/// Подпись результата проверки адреса по канону (app.js:2122-2129): отказ
/// печатается текстом бэкенка как есть, молчания нет (§8).
String peerProbeLine(Map<String, Object?> probe) {
  final Object? error = probe['error'];
  if (error is String && error.isNotEmpty) return error;
  String line = '${_L10n.peersCardProbePrefix}${probe['fingerprint'] ?? ''}';
  if (probe['new_pin'] == true || probe['new_pin'] == 1) {
    line += _L10n.peersCardProbeFirstPin;
  }
  if (probe['trust'] == 'verified') line += _L10n.peersCardProbeVerified;
  if (probe['revoked'] == true || probe['revoked'] == 1) {
    line += _L10n.peersCardProbeRevoked;
  }
  return line;
}

/// Контроллер с пределом длины канона: NeumorphicTextField не принимает
/// `maxLength`, а обрезка в onChanged теряла бы композицию IME. Предел живёт
/// в значении контроллера - как у TextField(maxLength), но без счётчика.
class _LimitedController extends TextEditingController {
  _LimitedController({required this.limit, super.text});

  final int limit;

  @override
  set value(TextEditingValue newValue) {
    if (newValue.text.length > limit) {
      final String text = newValue.text.substring(0, limit);
      newValue = TextEditingValue(
        text: text,
        selection: TextSelection.collapsed(offset: text.length),
        composing: TextRange.empty,
      );
    }
    super.value = newValue;
  }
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
  /// Wormhole (шаг 4): снимок `wormhole_status` (installed, busy) - канон
  /// читает его при открытии диалога (app.js:1859-1862) и после установки
  /// или передачи; null - ответа ещё нет, секция не рисуется (канон
  /// `wormholeSectionHtml` app.js:2024-2025).
  Map<String, Object?>? _wormhole;
  StateSetter? _setDialog;
  TextEditingController? _nickField;
  TextEditingController? _queryField;
  TextEditingController? _catalogQueryField;
  TextEditingController? _wormholePathField;
  TextEditingController? _wormholeCodeField;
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
    _wormholePathField?.dispose();
    _wormholePathField = null;
    _wormholeCodeField?.dispose();
    _wormholeCodeField = null;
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

  /// Неоморфная группа секции: одна поверхность на регион, строки внутри -
  /// плоские с разделителями (docs/DESIGN-NEOMORPHISM.md §1.1, §4.3).
  /// Высокий контраст выключает пару теней, граница и фокусное кольцо остаются
  /// (§5.6) - смысл секции не держится на тени.
  Widget _group(
    BuildContext context, {
    required Widget child,
    NeumorphicDepth depth = NeumorphicDepth.raised,
  }) {
    final ThemeData theme = Theme.of(context);
    final EdgeInsetsGeometry padding = EdgeInsets.all(kMetrics.s4);
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s3),
      child: MediaQuery.highContrastOf(context)
          ? Container(
              decoration: BoxDecoration(
                color: theme.colorScheme.surface,
                borderRadius: BorderRadius.circular(kMetrics.r3),
                border: Border.all(color: theme.colorScheme.outlineVariant),
              ),
              padding: padding,
              child: child,
            )
          : NeumorphicSurface(
              depth: depth,
              radius: BorderRadius.circular(kMetrics.r3),
              padding: padding,
              child: child,
            ),
    );
  }

  /// Короткое появление: только opacity, layout не едет
  /// (docs/DESIGN-MOTION.md §3.6); reduced motion даёт нулевую длительность.
  Widget _reveal(Widget child, {Key? key}) => MotionFade(
        key: key,
        duration: MotionName.fast,
        curve: MotionCurve.standard,
        child: child,
      );

  /// Появление блока со сдвигом на --s-1: короткий вход, а не «доезд».
  Widget _revealSlide(Widget child, {Key? key}) => MotionSlide(
        key: key,
        duration: MotionName.fast,
        curve: MotionCurve.standard,
        offset: Offset(0, kMetrics.s1),
        child: child,
      );

  /// Разделитель плоских строк внутри группы (DESIGN-NEOMORPHISM §1.3:
  /// строки таблицы остаются плоскими, тень несёт только контейнер).
  Widget _divider(BuildContext context) => Divider(
        height: kMetrics.s3,
        color: Theme.of(context).colorScheme.outlineVariant,
      );

  /// Ряд «поле + кнопка» держится строкой только при запасе ширины: на
  /// узком окне и при крупном тексте (1.5/2.0) подпись кнопки шире
  /// доступной ширины, и Row переполняется (факт adaptive_layout_test).
  /// Тогда ряд становится колонкой - поле и подпись остаются целыми.
  bool _stackedRow(BuildContext context, BoxConstraints constraints) {
    final double scale = MediaQuery.textScalerOf(context).scale(14) / 14;
    return constraints.maxWidth < 480 || scale > 1.2;
  }

  Widget _fieldWithButton({
    required Widget field,
    required Widget button,
  }) {
    return LayoutBuilder(
      builder: (BuildContext context, BoxConstraints constraints) {
        if (_stackedRow(context, constraints)) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[field, SizedBox(height: kMetrics.s2), button],
          );
        }
        return Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Expanded(child: field),
            SizedBox(width: kMetrics.s2),
            button,
          ],
        );
      },
    );
  }

  Widget _fieldWithButtons({
    required Widget field,
    required Widget leading,
    required Widget trailing,
  }) {
    return LayoutBuilder(
      builder: (BuildContext context, BoxConstraints constraints) {
        if (_stackedRow(context, constraints)) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              field,
              SizedBox(height: kMetrics.s2),
              Wrap(
                spacing: kMetrics.s2,
                runSpacing: kMetrics.s2,
                children: <Widget>[leading, trailing],
              ),
            ],
          );
        }
        return Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            leading,
            SizedBox(width: kMetrics.s2),
            Expanded(child: field),
            SizedBox(width: kMetrics.s2),
            trailing,
          ],
        );
      },
    );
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
      _updateDialog(() => _dialogNotice = '${_L10n.peersCardProfileError} · ${failure.reason}');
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
    _wormhole = null;
    _catalogQueryField?.dispose();
    _wormholePathField?.dispose();
    _wormholeCodeField?.dispose();
    _nickField = _LimitedController(limit: 32);
    _queryField = _LimitedController(limit: 32);
    _catalogQueryField = _LimitedController(limit: 80);
    _wormholePathField = _LimitedController(limit: 500);
    _wormholeCodeField = _LimitedController(limit: 60);
    if (!mounted) return;
    // Тот же канон: оверлей открывается сразу, профиль читается асинхронно -
    // до ответа сервера тело называет «Читаю профиль…» (app.js:2053-2054).
    _loadProfile();
    // Канон читает статус wormhole при открытии (app.js:1859-1862).
    _loadWormhole();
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
              body.add(_reveal(
                  Semantics(liveRegion: true, label: _L10n.peersCardLoading,
                      child: Text(_L10n.peersCardLoading,
                          style: Theme.of(context).textTheme.bodySmall)),
                  key: const ValueKey<String>('peer-loading')));
            }
          } else {
            body.add(_profileGroup(context, p));
            body.add(_devicesSection(context, p));
            // Каталоги участников (шаг 3): канон catalogSectionHtml -
            // секция после устройств, до поиска (app.js:2001-2020).
            body.add(_catalogSection(context));
            // Разовая передача по коду (шаг 4): канон wormholeSectionHtml -
            // после каталогов, до поиска (app.js:2023-2049, 2082).
            body.add(_wormholeSection(context));
            // SAS-панель: показ и два решения человека (шаг 2). Живёт здесь
            // же, без вложенного диалога - фокусная ловушка одна (§3.8).
            if (_sasResult != null || _sasError.isNotEmpty ||
                _sasNotice.isNotEmpty) {
              // SAS остаётся жёсткой: решение человека не прячется в мягкий
              // материал (§3.8, docs/DESIGN-MOTION.md §6).
              body.add(_reveal(
                  SasPanel(
                    result: _sasResult,
                    error: _sasError,
                    notice: _sasNotice,
                    busy: _sasBusy,
                    onConfirm: _sasConfirm,
                    onCancel: _sasCancel,
                  ),
                  key: ValueKey<String>(
                      'peer-sas-$_sasError-$_sasNotice')));
            }
            // Остаточков нет: kPeerBlocksNotBuilt пуст, и цикл по капшонам
            // снят - пустота честная, страж сверяет её (peers_problems).
            body.add(_searchSection(context, p));
          }
          if (_dialogNotice.isNotEmpty) {
            body.add(_reveal(
                Semantics(liveRegion: true, label: _dialogNotice,
                    child: Text(_dialogNotice,
                        style: Theme.of(context).textTheme.bodySmall)),
                key: ValueKey<String>('peer-notice-$_dialogNotice')));
          }
          if (_searched) {
            body.add(_searchResults(context));
          }
          return DialogScaffold(
            title: _L10n.peersCardOverlayTitle,
            exitName: 'close',
            showExitIcon: true,
            body: (BuildContext context, DialogTrap trap) => body,
            actions: (BuildContext context, DialogTrap trap) => <Widget>[
              OutlinedButton(focusNode: trap.node('close'),
                  onPressed: () => Navigator.pop(context),
                  child: Text(_L10n.peersCardClose)),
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

  /// Профиль: ник, участие, диагностика и отпечаток одной выпуклой группой.
  /// Статус и участие - живые регионы; они не прячутся за глубиной.
  Widget _profileGroup(BuildContext context, Map<String, Object?> p) {
    final ThemeData theme = Theme.of(context);
    final bool enabled = p['enabled'] == true || p['enabled'] == 1;
    final bool dht = p['dht'] == true || p['dht'] == 1;
    final String participation =
        enabled ? (dht ? '' : _L10n.peersCardParticipationDht) : _L10n.peersCardParticipationOff;
    final String status = peerStatusText(p);
    final List<Widget> children = <Widget>[
      Text(_L10n.peersCardNickLabel, style: theme.textTheme.titleSmall),
      dialogHint(context, _L10n.peersCardNickHint),
      _fieldWithButton(
        field: NeumorphicTextField(
          key: const ValueKey<String>('peer-nick'),
          controller: _nickField,
          semanticLabel: _L10n.peersCardNickLabel,
          hint: _L10n.peersCardNickPlaceholder,
        ),
        button: OutlinedButton(
            onPressed: () => _saveNick(),
            child: Text(_L10n.peersCardNickSave)),
      ),
    ];
    if (participation.isNotEmpty) {
      children.add(_reveal(
          Semantics(
              liveRegion: true,
              label: participation,
              child: Text(participation, style: theme.textTheme.bodySmall)),
          key: const ValueKey<String>('peer-participation')));
    }
    children.add(_reveal(
        Semantics(
            liveRegion: true,
            label: status,
            child: Text(status, style: theme.textTheme.bodySmall)),
        key: ValueKey<String>('peer-status-$status')));
    children.addAll(<Widget>[
      Text(_L10n.peersCardFpLabel, style: theme.textTheme.titleSmall),
      dialogHint(context, _L10n.peersCardFpHint),
      Text('${p['fingerprint'] ?? kPeerDash}',
          style: theme.textTheme.bodyMedium),
    ]);
    return _group(context,
        child: Column(
            crossAxisAlignment: CrossAxisAlignment.start, children: children));
  }

  /// Устройства: группа держит тень, строки внутри плоские и разделены
  /// линией - плотность и виртуализация не платят за пару на каждой (§5.7).
  Widget _devicesSection(BuildContext context, Map<String, Object?> p) {
    final ThemeData theme = Theme.of(context);
    final List<Object?> devices =
        p['devices'] as List? ?? const <Object?>[];
    final List<Widget> children = <Widget>[
      Text(_L10n.peersCardTrustLabel, style: theme.textTheme.titleSmall),
      dialogHint(context, _L10n.peersCardTrustHint),
    ];
    if (devices.isEmpty) {
      children.add(_reveal(
          Semantics(
              liveRegion: true,
              label: _L10n.peersCardDevicesEmpty,
              child: Text(_L10n.peersCardDevicesEmpty, style: theme.textTheme.bodySmall)),
          key: const ValueKey<String>('peer-devices-empty')));
    } else {
      bool first = true;
      for (final Object? device in devices) {
        if (device is! Map) continue;
        if (!first) children.add(_divider(context));
        first = false;
        children.add(
            _deviceRow(context, Map<String, Object?>.from(device)));
      }
    }
    return _group(context,
        child: Column(
            crossAxisAlignment: CrossAxisAlignment.start, children: children));
  }

  /// Поиск: подпись, точный ник канона и поле с кнопкой. Право проверяет
  /// [_search] до запроса - группа только материал.
  Widget _searchSection(BuildContext context, Map<String, Object?> p) {
    final ThemeData theme = Theme.of(context);
    final String nickText = '${p['nick'] ?? ''}';
    return _group(context,
        child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
          Text(_L10n.peersCardFindLabel, style: theme.textTheme.titleSmall),
          dialogHint(
              context,
              '${_L10n.peersCardSearchPrefix}'
              '${nickText.isEmpty ? kPeerDash : nickText}'
              '${_L10n.peersCardSearchSuffix}'),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Expanded(
                child: NeumorphicTextField(
                  key: const ValueKey<String>('peer-query'),
                  controller: _queryField,
                  semanticLabel: _L10n.peersCardFindLabel,
                  hint: _L10n.peersCardQueryPlaceholder,
                ),
              ),
              SizedBox(width: kMetrics.s2),
              // Тот же канон: во время поиска кнопка гаснет и зовётся «Ищу…».
              OutlinedButton(
                onPressed:
                    _busy ? null : () => _search(_queryField?.text ?? ''),
                child: Text(_busy ? _L10n.peersCardFindBusyButton : _L10n.peersCardFindButton),
              ),
            ],
          ),
        ]));
  }

  Widget _deviceRow(BuildContext context, Map<String, Object?> device) {
    final String pubkey = '${device['pubkey'] ?? ''}';
    final String label = '${device['label'] ?? ''}';
    final TextEditingController field = _labelFields.putIfAbsent(
        pubkey, () => _LimitedController(limit: 32, text: label));
    final Object? lastAddr = device['last_addr'];
    final Object? path = device['path'];
    final List<Widget> children = <Widget>[
      Text(peerDeviceBadge(device),
          style: Theme.of(context).textTheme.bodyMedium),
      Text(label.isEmpty ? _L10n.peersCardNoName : label,
          style: Theme.of(context).textTheme.bodySmall),
      Text(peerFpOf(device['pubkey']),
          style: Theme.of(context).textTheme.bodySmall),
      if (lastAddr is String && lastAddr.isNotEmpty)
        Text('$lastAddr${path is String && path.isNotEmpty ? '$kPeerDot$path' : ''}',
            style: Theme.of(context).textTheme.bodySmall),
      Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Expanded(
            child: NeumorphicTextField(
              key: ValueKey<String>('peer-label-$pubkey'),
              controller: field,
              semanticLabel: _L10n.peersCardLabelPlaceholder,
              hint: _L10n.peersCardLabelPlaceholder,
            ),
          ),
          SizedBox(width: kMetrics.s2),
          OutlinedButton(onPressed: () => _trustOp('label', pubkey, field.text),
              child: Text(_L10n.peersCardLabelButton)),
        ],
      ),
      Wrap(
        spacing: kMetrics.s2,
        runSpacing: kMetrics.s2,
        children: <Widget>[
          if (device['status'] == 'tofu')
            OutlinedButton(onPressed: () => _confirmQuestion(
                _L10n.peersCardVerifyButton, _L10n.peersCardVerifyQuestion, 'verify', pubkey),
                child: Text(_L10n.peersCardVerifyButton)),
          if (device['status'] == 'verified')
            OutlinedButton(onPressed: () => _confirmQuestion(
                _L10n.peersCardRevokeButton, _L10n.peersCardRevokeQuestion, 'revoke', pubkey),
                child: Text(_L10n.peersCardRevokeButton)),
          if (device['status'] == 'revoked')
            OutlinedButton(onPressed: () => _trustOp('restore', pubkey, null),
                child: Text(_L10n.peersCardRestoreButton)),
          OutlinedButton(onPressed: () => _doctor(pubkey),
              child: Text(_L10n.peersCardDoctorButton)),
          OutlinedButton(onPressed: () => _confirmQuestion(
              _L10n.peersCardForgetButton, _L10n.peersCardForgetQuestion, 'forget', pubkey),
              child: Text(_L10n.peersCardForgetButton)),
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
              child: Text(_sasBusy ? _L10n.sasPanelBusy : _L10n.sasPanelStartButton)),
        ],
      ),
    ];
    return Padding(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s2),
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
        ? _L10n.peersCardCatalogOriginsEmpty
        : _L10n.peersCardCatalogOriginsPrefix +
            origins.whereType<Map>().map((Map origin) {
              final Map<String, Object?> o = Map<String, Object?>.from(origin);
              final String label = '${o['label'] ?? ''}';
              final String who = label.isNotEmpty ? label : peerFpOf(o['origin']);
              return '$who$kPeerDot${o['entries'] ?? 0}${_L10n.peersCardCatalogEntriesSuffix}';
            }).join(kPeerDot);
    final List<Widget> children = <Widget>[
      Text(_L10n.peersCardCatalogLabel, style: Theme.of(context).textTheme.titleSmall),
      dialogHint(context, '${_L10n.peersCardCatalogHint}$originsText'),
      _fieldWithButtons(
        field: NeumorphicTextField(
          key: const ValueKey<String>('catalog-query'),
          controller: _catalogQueryField,
          semanticLabel: _L10n.peersCardCatalogLabel,
          hint: _L10n.peersCardCatalogQueryPlaceholder,
        ),
        leading: OutlinedButton(
          onPressed: _catalogBusy ? null : _catalogRefresh,
          child: Text(_L10n.peersCardCatalogRefreshButton),
        ),
        trailing: OutlinedButton(
          onPressed: _catalogList,
          child: Text(_L10n.peersCardCatalogSearchButton),
        ),
      ),
    ];
    final List<Object?>? rows = _catalogRows;
    if (rows != null) {
      final List<Widget> rowWidgets = <Widget>[];
      if (rows.isEmpty) {
        rowWidgets.add(Semantics(liveRegion: true, label: _L10n.peersCardCatalogEmptyRows,
            child: Text(_L10n.peersCardCatalogEmptyRows,
                style: Theme.of(context).textTheme.bodySmall)));
      } else {
        // Канон рисует первые 60 строк (app.js:1977 slice(0, 60)): список
        // не раздувает диалог, остаток достижим поиском. Строки плоские,
        // разделитель один на стык - тень несёт группа.
        bool first = true;
        for (final Object? row in rows.take(60)) {
          if (row is! Map) continue;
          if (!first) rowWidgets.add(_divider(context));
          first = false;
          rowWidgets.add(
              _catalogRow(context, Map<String, Object?>.from(row)));
        }
      }
      children.add(_reveal(
          Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: rowWidgets),
          key: ObjectKey(rows)));
    }
    return _group(context,
        child: Column(
            crossAxisAlignment: CrossAxisAlignment.start, children: children));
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
        ? _L10n.peersCardCatalogSyncedPrefix +
            (synced.length > 10 ? synced.substring(0, 10) : synced)
        : '';
    final bool own = row['own_id'] != null;
    return Padding(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s2),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: <Widget>[
        Text(title, style: Theme.of(context).textTheme.bodyMedium),
        Text('$who$syncedText${own ? '' : _L10n.peersCardCatalogNotMine}',
            style: Theme.of(context).textTheme.bodySmall),
        OutlinedButton(
          onPressed: own ? () => _catalogRestore(row) : () => _catalogFriend(row),
          child: Text(own ? _L10n.peersCardCatalogRestoreButton : _L10n.peersCardCatalogFriendButton),
        ),
      ]),
    );
  }

  /// Секция wormhole по канону `wormholeSectionHtml` (app.js:2023-2049):
  /// до ответа статуса секции нет (канон), занято - строка хода; не
  /// установлен - кнопка установки (согласие спрашивает [_wormholeSetup],
  /// §3.7); установлен - поля пути и кода с двумя целями. Подписи - строки
  /// канона, состояние названо текстом, а не молчанием (§8).
  Widget _wormholeSection(BuildContext context) {
    final Map<String, Object?>? w = _wormhole;
    if (w == null) return const SizedBox.shrink();
    final bool installed = w['installed'] == true || w['installed'] == 1;
    final bool busy = w['busy'] == true || w['busy'] == 1;
    final List<Widget> children = <Widget>[
      Text(_L10n.peersCardWormholeLabel, style: Theme.of(context).textTheme.titleSmall),
      dialogHint(
          context,
          '${_L10n.peersCardWormholeHint}'
          '${installed ? _L10n.peersCardWormholeInstalled : _L10n.peersCardWormholeNotInstalled}'),
    ];
    if (busy) {
      children.add(Semantics(liveRegion: true, label: _L10n.peersCardWormholeBusy,
          child: Text(_L10n.peersCardWormholeBusy,
              style: Theme.of(context).textTheme.bodySmall)));
    } else if (!installed) {
      children.add(OutlinedButton(
        key: const ValueKey<String>('wormhole-setup'),
        onPressed: _wormholeSetup,
        child: Text(_L10n.peersCardWormholeSetupButton),
      ));
    } else {
      // Лимиты длины - канон (maxlength 500 и 60), не выдуманы.
      children.add(Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Expanded(
            child: NeumorphicTextField(
              key: const ValueKey<String>('wormhole-path'),
              controller: _wormholePathField,
              semanticLabel: _L10n.peersCardWormholeSendButton,
              hint: _L10n.peersCardWormholePathPlaceholder,
            ),
          ),
          SizedBox(width: kMetrics.s2),
          OutlinedButton(
            key: const ValueKey<String>('wormhole-send'),
            onPressed: _wormholeSend,
            child: Text(_L10n.peersCardWormholeSendButton),
          ),
        ],
      ));
      children.add(Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Expanded(
            child: NeumorphicTextField(
              key: const ValueKey<String>('wormhole-code'),
              controller: _wormholeCodeField,
              semanticLabel: _L10n.peersCardWormholeReceiveButton,
              hint: _L10n.peersCardWormholeCodePlaceholder,
            ),
          ),
          SizedBox(width: kMetrics.s2),
          OutlinedButton(
            key: const ValueKey<String>('wormhole-receive'),
            onPressed: _wormholeReceive,
            child: Text(_L10n.peersCardWormholeReceiveButton),
          ),
        ],
      ));
    }
    return _revealSlide(
        _group(context,
            child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: children)),
        key: ValueKey<String>('peer-wormhole-$installed-$busy'));
  }

  Widget _searchResults(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final List<Widget> parts = <Widget>[];
    if (_results.isEmpty) {
      // Две РАЗНЫЕ болезни не должны выглядеть одинаково (тот же канон
      // app.js:2097-2112): адреса дали, но канал не прошёл / адресов нет.
      parts.add(_found > 0
          ? Text('${_L10n.peersCardFoundNoChannelPrefix}$_found${_L10n.peersCardFoundNoChannelSuffix}',
              style: theme.textTheme.bodySmall)
          : Text(_L10n.peersCardNoAddresses, style: theme.textTheme.bodySmall));
    } else {
      bool first = true;
      for (final Object? item in _results) {
        if (item is! Map) continue;
        if (!first) parts.add(_divider(context));
        first = false;
        parts.add(_resultRow(context, Map<String, Object?>.from(item)));
      }
      parts.add(_divider(context));
      parts.add(Text(_L10n.peersCardProbeFooter, style: theme.textTheme.bodySmall));
    }
    // Результаты - «колодец» данных: группа вдавлена, строки плоские.
    return _group(context,
        depth: NeumorphicDepth.inset,
        child: _reveal(
            Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: parts),
            key: ObjectKey(_results)));
  }

  Widget _resultRow(BuildContext context, Map<String, Object?> result) {
    final ThemeData theme = Theme.of(context);
    final String addr = '${result['addr'] ?? ''}';
    final Object? probeRaw = _probes[addr];
    final Map<String, Object?>? probe = probeRaw is Map
        ? Map<String, Object?>.from(probeRaw)
        : null;
    final String probeLine = probe == null ? '' : peerProbeLine(probe);
    final String fp = '${result['fingerprint'] ?? ''}';
    final List<Widget> children = <Widget>[
      Text('${result['nick'] ?? ''}', style: theme.textTheme.bodyMedium),
      Text('$fp${result['pinned'] == true || result['pinned'] == 1 ? _L10n.peersCardPinned : ''}',
          style: theme.textTheme.bodySmall),
      Text(addr, style: theme.textTheme.bodySmall),
      TextButton(onPressed: () => _probe(addr, '${result['pubkey'] ?? ''}'),
          child: Text(_L10n.peersCardProbeButton)),
      if (probe != null)
        _reveal(
            Semantics(
                liveRegion: true,
                label: probeLine,
                child: Text(probeLine, style: theme.textTheme.bodySmall)),
            key: ValueKey<String>('peer-probe-$addr-$probeLine')),
    ];
    return Padding(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s2),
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
      _updateDialog(() => _dialogNotice = _L10n.peersCardNickToast +
          (enabled ? _L10n.peersCardNickToastAnnounced : ''));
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
          _dialogNotice = _L10n.peersCardSearchError;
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
        _dialogNotice = '${_L10n.peersCardSearchNetError} · ${failure.reason}';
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
            : (res.isEmpty ? <String, Object?>{'error': _L10n.peersCardNoResponse} : res);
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
          _dialogNotice = '${_L10n.peersCardCatalogRefreshToast}${fetched.length}';
        }
      });
      if (refusal == null) await _reloadProfile();
    } on ApiFailure catch (failure) {
      _updateDialog(() {
        _catalogBusy = false;
        _dialogNotice = '${_L10n.peersCardCatalogRefreshNetError} · ${failure.reason}';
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
    if (!await _ask(_L10n.peersCardCatalogRestoreButton, _L10n.peersCardCatalogRestoreQuestion)) {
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
          : '${_L10n.peersCardCatalogRestoreToast}${res['title'] ?? ''}');
    } on ApiFailure catch (failure) {
      _updateDialog(() => _dialogNotice = failure.reason);
    }
  }

  /// Забор ЧУЖОЙ строки у друга по канону app.js:7542-7556: тело
  /// {remote_id, origin, addr, title} (форма app/api/mesh_catalog.py:
  /// catalog_restore_friend), вопрос канона предупреждает, что строка в
  /// индекс не заводится.
  Future<void> _catalogFriend(Map<String, Object?> row) async {
    if (!await _ask(_L10n.peersCardCatalogFriendButton, _L10n.peersCardCatalogFriendQuestion)) {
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
          : '${_L10n.peersCardCatalogFriendToast}${res['title'] ?? ''}');
    } on ApiFailure catch (failure) {
      _updateDialog(() => _dialogNotice = failure.reason);
    }
  }

  /// Статус wormhole по канону `openPeerOverlay` (app.js:1859-1862):
  /// читается при открытии диалога и после установки/передачи, право mesh
  /// подписано до запроса (§4). Отказ назван причиной: канон глотает его
  /// (`.catch(function () {})`), но §8 запрещает молчание.
  Future<void> _loadWormhole() async {
    if (!await _gate(kPeerScope)) return;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('wormhole_status', null);
      final Object? refusal = res['error'];
      _updateDialog(() {
        if (refusal is String && refusal.isNotEmpty) {
          _dialogNotice = refusal;
        } else {
          _wormhole = res;
        }
      });
    } on ApiFailure catch (failure) {
      _updateDialog(() => _dialogNotice = failure.reason);
    }
  }

  /// Установка wormhole по канону `wh-setup` (app.js:7571-7581): согласие
  /// человека обязательно (§3.7 - установка качает пакеты в отдельное
  /// окружение), право `server_config` подписано до запроса (§4). Успех
  /// назван сводкой канона, статус перечитывается - ход виден строкой
  /// «Идёт установка или передача…», а не молчанием.
  Future<void> _wormholeSetup() async {
    if (!await _gate(kPeerSetupScope)) return;
    if (!await _ask(_L10n.peersCardWormholeSetupButton, _L10n.peersCardWormholeSetupQuestion)) {
      return;
    }
    try {
      final Map<String, Object?> res =
          await widget.facade.call('wormhole_setup', null);
      final Object? refusal = res['error'];
      _updateDialog(() => _dialogNotice =
          refusal is String && refusal.isNotEmpty
              ? refusal
              : _L10n.peersCardWormholeSetupStarted);
      if (refusal == null) await _loadWormhole();
    } on ApiFailure catch (failure) {
      _updateDialog(() => _dialogNotice = failure.reason);
    }
  }

  /// Отправка файла по канону `wh-send` (app.js:7583-7606): пустой путь
  /// назван до запроса, вопрос канона - до цели; ответ `need_confirm`
  /// (LEG-3, первая передача файла другому лицу) показывается текстом
  /// сервера (app/api/wormhole.py) и после согласия ведёт
  /// `legal_accept {first_send}` под правом queue, затем цель повторяется.
  /// Код передачи карточка не печатает: он уходит только телом запроса.
  Future<void> _wormholeSend() async {
    final String path = _wormholePathField?.text ?? '';
    if (path.isEmpty) {
      _updateDialog(() => _dialogNotice = _L10n.peersCardWormholePathMissing);
      return;
    }
    if (!await _ask(_L10n.peersCardWormholeSendButton, _L10n.peersCardWormholeSendQuestion)) {
      return;
    }
    if (!await _gate(kPeerScope)) return;
    try {
      Map<String, Object?> res = await widget.facade.call(
          'wormhole_send', <String, Object?>{'path': path});
      final Object? needConfirm = res['need_confirm'];
      if (needConfirm is String && needConfirm.isNotEmpty) {
        if (!await _ask(_L10n.peersCardWormholeSendButton, needConfirm)) {
          _updateDialog(() => _dialogNotice = _L10n.peersCardWormholeSendCancelled);
          return;
        }
        if (!await _acceptFirstSend()) return;
        res = await widget.facade.call(
            'wormhole_send', <String, Object?>{'path': path});
      }
      final Object? refusal = res['error'];
      final Object? stillNeed = res['need_confirm'];
      if (refusal is String && refusal.isNotEmpty) {
        _updateDialog(() => _dialogNotice = refusal);
      } else if (stillNeed is String && stillNeed.isNotEmpty) {
        // Повтор после legal_accept снова просит подтверждение - это не
        // «запущено»: называется текст сервера, а не успех.
        _updateDialog(() => _dialogNotice = stillNeed);
      } else {
        _updateDialog(() => _dialogNotice = _L10n.peersCardWormholeSendStarted);
        await _reloadProfile();
        await _loadWormhole();
      }
    } on ApiFailure catch (failure) {
      _updateDialog(() => _dialogNotice = failure.reason);
    }
  }

  /// Согласие LEG-3 принято человеком: фиксируется `legal_accept
  /// {first_send}` под правом queue (app/http/scopes.py), затем передача
  /// повторяется (канон `whDoSend`). false - право не выдано, повтор не
  /// начинается.
  Future<bool> _acceptFirstSend() async {
    if (!await _gate(kPeerLegalScope)) return false;
    await widget.facade.call(
        'legal_accept', <String, Object?>{'first_send': true});
    return true;
  }

  /// Приём файла по канону `wh-receive` (app.js:7607-7615): пустой код
  /// назван до запроса; тело `{code}` - форма app/api/wormhole.py (папка
  /// назначения остаётся серверным умолчанием, канон её не шлёт). Введённый
  /// код в сводку не попадает - только телом запроса.
  Future<void> _wormholeReceive() async {
    final String code = _wormholeCodeField?.text ?? '';
    if (code.isEmpty) {
      _updateDialog(() => _dialogNotice = _L10n.peersCardWormholeCodeMissing);
      return;
    }
    if (!await _gate(kPeerScope)) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'wormhole_receive', <String, Object?>{'code': code});
      final Object? refusal = res['error'];
      _updateDialog(() => _dialogNotice = refusal is String && refusal.isNotEmpty
          ? refusal
          : _L10n.peersCardWormholeReceiveStarted);
      if (refusal == null) {
        await _reloadProfile();
        await _loadWormhole();
      }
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
      if (op != 'label') _updateDialog(() => _dialogNotice = _L10n.peersCardDoneToast);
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
      _updateDialog(() => _sasNotice = _L10n.sasPanelNoAddr);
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
        _sasNotice = _L10n.sasPanelConfirmed;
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
      _sasNotice = _L10n.sasPanelCancelled;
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
              child: Text(_L10n.peersCardOk)),
          OutlinedButton(focusNode: trap.node('decline'),
              onPressed: () => Navigator.pop(context, false),
              child: Text(_L10n.btnStop)),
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
          title: _L10n.peersCardDoctorButton,
          exitName: 'ok',
          showExitIcon: false,
          body: (BuildContext context, DialogTrap trap) => <Widget>[
            Text(report is String && report.isNotEmpty ? report : _L10n.peersCardReportEmpty,
                style: Theme.of(context).textTheme.bodyMedium),
          ],
          actions: (BuildContext context, DialogTrap trap) => <Widget>[
            FilledButton(focusNode: trap.node('ok'),
                onPressed: () => Navigator.pop(context),
                child: Text(_L10n.peersCardOk)),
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
