/// Подмена фасада для тестов экрана: та же форма ответа, что app/repo.py
/// list_videos (`{"total","rows"}`), app/gui.py get_initial (`settings`),
/// save_setting, get_video (`video_detail`), storages_list, enqueue и GET
/// /whoami (`{"ok","paired","label","scopes"}`). Записывает проводку: аргумент
/// `order` каждого вызова list_videos, ключ/значение каждого save_setting и
/// аргумент каждого enqueue - тест сверяет запросы клиента с канонной формой,
/// а не «по ощущению».
///
/// Шаг 4 добавляет массовые цели в той же форме ответа бэкенда
/// (app/gui.py: bulk_download/bulk_tags/bulk_rating/bulk_collection/
/// bulk_remove_rows/save_fields/collections_list): сводки `total`/`queued`/
/// `skipped`/`reasons`/`updated`/`gone`/`added`/`removed`/`collection_name`,
/// отказ без `confirm` («Нужно явное подтверждение удаления» - app/gui.py:932)
/// и отказ с `adult_confirm` (текст _bulk_adult app/gui.py:772-775). Каждый
/// bulk-вызов пишется в `bulkRequests` именем и телом: тест сверяет тела
/// проводок, а не «по ощущению».
///
/// Шаг 4б добавляет обложки плиток в той же форме ответа бэкенда
/// (app/gui.py:3196-3241): `get_thumbs` -> `{"thumbs": {id: data-URI}}` с
/// лимитом 100 ид (отказ текстом бэка) и `get_thumb` ->
/// `{"ok":true,"data":...}` / `{"ok":false,"reason":...}`; вызовы `get_thumbs`
/// пишутся в `thumbRequests` списком id - тест сверяет батч и коалесинг.
///
/// Шаг W3c 3 добавляет каталоги участников в той же форме ответа бэкенда
/// (app/api/mesh_catalog.py): `catalog_refresh` -> `{"ok":true,"fetched":
/// [...]}` (отказ - текст в поле `error`), `catalog_list {query}` ->
/// `{"ok":true,"rows":[...],"origins":[...]}` (строки фильтруются подстрокой
/// без регистра, как repo.catalog_list), `catalog_restore {remote_id, origin,
/// addr}` -> `{"ok":true,"title":...}` и `catalog_restore_friend {remote_id,
/// origin, addr, title}` -> `{"ok":true,"title":...}`. Профиль `peer_profile`
/// отдаёт `catalogs` из `catalogOrigins`, как app/gui.py. Каждый вызов
/// пишется в `peerRequests` именем и телом - тест сверяет проводку.

library;

import 'dart:async';
import 'dart:convert';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/api_client.dart';
import 'package:omnistash_ui/library_view.dart';
import 'package:omnistash_ui/media_access.dart';
import 'package:omnistash_ui/native.dart';
import 'package:omnistash_ui/player.dart';

/// Права ключа по умолчанию: read+watch+queue - карточка может и смотреть, и
/// ставить в очередь; тесты отказа выставляют `accessRefusal` или пустой
/// список явно.
const List<String> kFakeScopes = <String>['read', 'watch', 'queue'];

/// Права для тестов панели выделения: плюс `mark` и `sources` (цели
/// «Пометить…», папка и удаление строк под ними - тот же SCOPE_OF бэка).
const List<String> kFakeBulkScopes =
    <String>['read', 'watch', 'queue', 'mark', 'sources'];

/// Хранилище по умолчанию подмены: оверлей первого запуска («Где хранить
/// видео?») не спрашивает там, где тест не про него; тесты оверлея
/// передают пустой список явно.
const List<Map<String, Object?>> kFakeStorages = <Map<String, Object?>>[
  <String, Object?>{
    'id': 'main', 'label': 'Основное', 'status': 'active', 'enabled': 1,
    'available': 1, 'path': r'D:\Видео', 'free_bytes': 1073741824,
  },
];

/// Площадки редактора медиатеки (`platforms_list` -> app/api/catalog.py:
/// id/label/adult/count/hidden/catalog/channels).
const List<Map<String, Object?>> kFakePlatforms = <Map<String, Object?>>[
  <String, Object?>{
    'id': 'youtube', 'label': 'YouTube', 'adult': false, 'count': 5,
    'hidden': false, 'catalog': true, 'channels': true,
  },
  <String, Object?>{
    'id': 'vk', 'label': 'VK', 'adult': false, 'count': 2,
    'hidden': false, 'catalog': false, 'channels': false,
  },
];

/// Теги площадки (`tags_popular` -> repo.tags_popular: slug/name/platform/n).
const List<Map<String, Object?>> kFakeTags = <Map<String, Object?>>[
  <String, Object?>{
    'slug': 'lofi', 'name': 'lofi', 'platform': 'youtube', 'n': 4,
  },
  <String, Object?>{
    'slug': 'live', 'name': 'live', 'platform': 'youtube', 'n': 2,
  },
];

/// Расписание простоев (app/schedule.py: интервал 0 - задача выключена):
/// строка расписания называет обе задачи выключенными, а не молчит.
const Map<String, Object?> kIdleSchedule = <String, Object?>{
  'scan': <String, Object?>{'interval': 0, 'next_in': null, 'last': null},
  'sync': <String, Object?>{'interval': 0, 'next_in': null, 'last': null},
};

/// Снимок repo.stats той же формы, что отдаёт сервер (app/repo.py: stats):
/// счётчики шапки и бейджа очереди, статусы фильтра. Поля, которых тест не
/// назвал, - нули: сервер отдаёт их все одним проходом.
Map<String, Object?> statsFixture({
  int total = 3,
  Map<String, Object?> byStatus = const <String, Object?>{'known': 3},
  int downloaded = 0,
  int queued = 0,
  int playlists = 0,
  int channels = 0,
  int bytes = 0,
}) =>
    <String, Object?>{
      'total': total,
      'by_status': byStatus,
      'downloaded': downloaded,
      'queued': queued,
      'playlists': playlists,
      'channels': channels,
      'files': downloaded,
      'bytes': bytes,
    };

/// Отказ гейта 18+ - тот же текст и поле, что app/gui.py: _bulk_adult
/// (772-775): бэкенд отказывает, окно (браузер) спрашивает и повторяет.
const String kAdultGateText =
    'Группа содержит строки взрослой площадки: подтвердите, что вам есть 18 '
    'лет и вы несёте ответственность за скачиваемое';

/// Отказ гейта 18+ добавления источника - текст app/api/add.py:79-81
/// (add_start возвращает `adult_confirm`, окно спрашивает и повторяет).
const String kAddAdultGateText =
    'Возрастной контент: подтвердите, что вам есть 18 лет и вы несёте '
    'ответственность за скачиваемое';

/// Отказ гейта 18+ кропов лиц - тот же текст, что app/api/faces.py:
/// _face_adult_gate (кропы взрослого человека до подтверждения не отдаются).
const String kFaceAdultGateText =
    'Лица человека со взрослой площадки: подтвердите, что вам есть 18 лет';

/// Отказ бэка на удаление без явной галки - тот же текст app/gui.py:932.
const String kConfirmRefusalText = 'Нужно явное подтверждение удаления';

class FakeFacade implements Facade, MediaAccess {
  FakeFacade({
    this.theme = 'coolors',
    this.fontSize = 13.0,
    this.total = 0,
    this.pages = const <List<Map<String, Object?>>>[],
    this.listNoRows = false,
    this.refusal,
    this.logs = const <String>['мок: запись журнала'],
    this.sortCol = '',
    this.sortDir = 'desc',
    this.settingsExtra = const <String, Object?>{},
    this.persistError,
    this.persistThrow = false,
    this.scopes = kFakeScopes,
    this.accessRefusal,
    this.video,
    this.videoRefusal,
    this.videoAbsent = false,
    this.storages = kFakeStorages,
    this.defaultStorage = '',
    this.storagesRefusal,
    this.storagesUnread = false,
    this.previewCounts,
    this.detachCounts,
    this.addHint = '',
    this.addStorage,
    this.storageWriteRefusal,
    this.storageAddPending = false,
    this.checkBusy = false,
    this.queued = 1,
    this.enqueueRefusal,
    this.queueRows = const <Map<String, Object?>>[],
    this.queueUnread = false,
    this.dlState,
    this.queueRetried,
    this.queueRefusal,
    this.sourceRows = const <Map<String, Object?>>[],
    this.runRows = const <Map<String, Object?>>[],
    this.syncState,
    this.scheduleState,
    this.syncUnread = false,
    this.syncRefusal,
    this.bulkQueued,
    this.bulkSkipped = 0,
    this.bulkReasons = const <String, Object>{},
    this.bulkUpdated,
    this.bulkGone = 0,
    this.bulkAdded,
    this.bulkRemoved,
    this.bulkRemovedRows,
    this.bulkCollectionName = 'Папка мок',
    this.bulkRefusal,
    this.adultConfirm = false,
    List<Map<String, Object?>> collections = const <Map<String, Object?>>[],
    this.collectionsRefusal,
    List<Map<String, Object?>>? libraries,
    this.librariesRefusal,
    this.librariesUnread = false,
    this.previewTotal = 3,
    this.previewRefusal,
    this.libraryRefusal,
    this.platformRows = kFakePlatforms,
    this.platformsRefusal,
    this.platformsUnread = false,
    this.tagRows = kFakeTags,
    this.tagsRefusal,
    this.catalogItems = const <Map<String, Object?>>[],
    this.catalogRunning = false,
    this.catalogSiteRefusal,
    this.catalogSiteKind,
    this.catalogNeedAdult = false,
    List<Map<String, Object?>> catalogStatuses = const <Map<String, Object?>>[],
    this.catalogChannels = const <Map<String, Object?>>[],
    this.catalogChannelsRefusal,
    this.catalogCancelRefusal,
    this.tree,
    this.treeUnread = false,
    this.addFlowState,
    this.scanState,
    this.addFlowUnread = false,
    this.scanUnread = false,
    this.stats,
    this.statsUnread = false,
    this.statsRefusal,
    this.addStartRefusal,
    this.addConfirmRefusal,
    this.scanRefusal,
    this.collectionRefusal,
    this.groupIds,
    this.thumbUris = const <String, String>{},
    this.thumbsRefusal,
    this.thumbReason,
    this.thumbPending = false,
    this.channelAvatars = const <String, String>{},
    this.channelAvatarRefusal,
    this.channelAvatarReason,
    this.avatarHistory = const <String, List<Map<String, Object?>>>{},
    this.avatarHistoryRefusal,
    this.avatarHistoryReason,
    bool httpMode = false,
    this.serverSide = true,
    this.ffmpegState,
    this.ffmpegNext,
    this.ffmpegBusy = false,
    this.ffmpegRefusal,
    this.accountState,
    this.accountRefusal,
    this.oauthConfigured = true,
    this.oauthBusy = false,
    this.oauthRefusal,
    this.oauthNext,
    this.oauthDone,
    this.refreshState,
    this.refreshNext,
    this.refreshBusy = false,
    this.refreshSyncBusy = false,
    this.refreshNoRows = false,
    this.refreshTotal = 5,
    this.peerProfile,
    this.peerProfileRefusal,
    this.peerPending = false,
    this.trustRefusal,
    this.nickResults,
    this.nickFound = 0,
    this.nickSearchRefusal,
    this.probeResult,
    this.probeError,
    this.doctorReport,
    this.doctorRefusal,
    this.sasBegin,
    this.sasBeginRefusal,
    this.sasConfirmRefusal,
    this.catalogRows = const <Map<String, Object?>>[],
    this.catalogOrigins = const <Map<String, Object?>>[],
    this.catalogRefreshFetched = 1,
    this.catalogRefusal,
    this.wormholeInstalled = false,
    this.wormholeBusy = false,
    this.wormholeStatusRefusal,
    this.wormholeSetupRefusal,
    this.wormholeSendRefusal,
    this.wormholeReceiveRefusal,
    this.firstSendAccepted = false,
    this.aupAcceptedAt = '2026-12-01T10:00:00',
    this.facesEnabled = false,
    this.facesConsentAt = '',
    this.facesModelPresent = true,
    this.facesFfmpeg = true,
    this.facesCounts = const <String, Object?>{
      'persons': 0, 'faces': 0, 'unassigned': 0, 'videos': 0,
    },
    this.facesStatusRefusal,
    this.facesEnableRefusal,
    this.facesDisableRefusal,
    List<Map<String, Object?>> people = const <Map<String, Object?>>[],
    Map<int, List<Map<String, Object?>>> personFaces =
        const <int, List<Map<String, Object?>>>{},
    this.faceThumbUris = const <String, String>{},
    this.peopleRefusal,
    this.personRefusal,
    this.faceThumbsRefusal,
    this.facesReclusterRefusal,
    this.personWriteRefusal,
    this.serveState,
    this.serveStateRefusal,
    this.pairBegin,
    this.pairBeginRefusal,
    this.consentResult,
    this.consentRefusal,
    this.revokeResult,
    this.revokeRefusal,
    this.pairStatus = 200,
    this.pairBody = const <String, Object?>{
      'ok': true, 'paired': true, 'token': 'мок-выданный-ключ',
      'scopes': <String>['read', 'watch'],
    },
    this.repackPreview,
    this.migratePreview,
    this.repackState,
    this.migrateState,
    this.verifyState,
    this.duplicatesState,
    this.repackRefusal,
    this.migrateRefusal,
    this.verifyRefusal,
    this.repairRefusal,
    this.dedupeRefusal,
    this.repackPreviewRefusal,
    this.migratePreviewRefusal,
    this.duplicatesRefusal,
    this.repairQueued = 1,
    this.dedupeKept = 'D:/Видео/Клип 0.mp4',
    this.repackTotal = 2,
    this.migrateTotal = 2,
    this.host = 'fake.test',
    this.port = 443,
    this.token = 'мок-ключ',
    this.certSha256,
  }) : _http = httpMode, _state = serveState,
       _people = <Map<String, Object?>>[
         for (final Map<String, Object?> row in people)
           Map<String, Object?>.from(row),
       ],
       _personFaces = <int, List<Map<String, Object?>>>{
         for (final MapEntry<int, List<Map<String, Object?>>> entry
             in personFaces.entries)
           entry.key: <Map<String, Object?>>[
             for (final Map<String, Object?> face in entry.value)
               Map<String, Object?>.from(face),
           ],
       },
       _collections = _initialCollections(collections, tree),
       _libraries = _initialLibraries(libraries, tree),
       _ffmpeg = ffmpegState == null
           ? null
           : Map<String, Object?>.from(ffmpegState),
       _rows = <Map<String, Object?>>[
         for (final Map<String, Object?> row in storages)
           Map<String, Object?>.from(row),
       ],
       _default = defaultStorage,
       _accounts = <Map<String, Object?>>[
         for (final Object? item in
             (accountState?['accounts'] as List? ?? const <Object?>[]))
           if (item is Map) Map<String, Object?>.from(item),
       ],
       _accountNote = '${accountState?['note'] ?? ''}',
       _accountWarning = '${accountState?['browser_warning'] ?? ''}',
       _oauth = <String, Object?>{'phase': 'idle', 'url': '',
         'error': null, 'reason': ''},
       _refresh = refreshState == null
           ? null
           : Map<String, Object?>.from(refreshState),
       _dl = dlState == null
           ? null
           : Map<String, Object?>.from(dlState),
       _sync = syncState == null
           ? null
           : Map<String, Object?>.from(syncState),
       _devices = <Map<String, Object?>>[
         for (final Object? item in
             (peerProfile?['devices'] as List? ?? const <Object?>[]))
           if (item is Map) Map<String, Object?>.from(item),
       ],
       _catalogStatuses =
           List<Map<String, Object?>>.from(catalogStatuses);

  final String theme;
  final double fontSize;
  final int total;
  final List<List<Map<String, Object?>>> pages;

  /// Ответ list_videos без полей rows/total: непрочитанное не выдаётся пустым
  /// списком (§8).
  final bool listNoRows;
  final String? refusal;
  final List<String> logs;
  final String sortCol;
  final String sortDir;
  final Map<String, Object?> settingsExtra;

  /// Отказ save_setting внутри 200 (поле `error`) и отказ транспортом
  /// (403 по скоупу) - оба названы, разные формы приходит сервер.
  final String? persistError;
  final bool persistThrow;

  /// Скоупы ключа (GET /whoami) и причина, по которой они не прочитаны.
  final List<String> scopes;
  final String? accessRefusal;

  /// Карточка видео (`get_video` -> `repo.video_detail`), отказ внутри 200 и
  /// отсутствие строки (`videoAbsent` - сервер отвечает null).
  Map<String, Object?>? video;
  final String? videoRefusal;
  final bool videoAbsent;

  /// Хранилища (`storages_list`) и выбранное по умолчанию; отказ - текст.
  /// `storagesUnread` оставляет поле `storages` непрочитанным, как ответ без
  /// него: пустой список не выдумывается (§8).
  final List<Map<String, Object?>> storages;
  final String defaultStorage;
  final String? storagesRefusal;
  final bool storagesUnread;

  /// Ответ `enqueue`: сколько строк поставлено и отказ (например хранилище
  /// отвязано - app/gui.py: «Хранилище не найдено или отвязано»).
  final int queued;
  final String? enqueueRefusal;

  /// Вкладка «Очередь» (W6): снимок poll `queue` (строки repo.queue_rows) и
  /// `dl` (снимок DownloadWorker.state). Живой `_dl` правят queue_* так же,
  /// как app/gui.py: start ставит running, stop снимает, retry возвращает
  /// упавшие и называет attempt_chain. `queueRetried` подменяет число
  /// возвращённых строк, `queueRefusal` - текст отказа цели.
  final List<Map<String, Object?>> queueRows;
  /// poll без поля `queue` (ответ ещё не назвал строки): панель обязана
  /// назвать очередь непрочитанной, а не пустой (§8).
  final bool queueUnread;
  final Map<String, Object?>? dlState;
  final int? queueRetried;
  final String? queueRefusal;
  Map<String, Object?>? _dl;
  /// Проводка целей очереди: имя + тело каждого вызова (attempt_chain флага
  /// «другая дорога» виден в теле) - тест сверяет запросы клиента с каноном.
  final List<Map<String, Object?>> queueRequests = <Map<String, Object?>>[];

  /// Вкладка «Синхронизация» (W6): снимки poll `sources` (repo.sources),
  /// `runs` (repo.runs), `sync` (ход актуализации) и `schedule` (сроки
  /// автоскана/автосинка); `syncUnread` оставляет их непрочитанными, как
  /// ответ без полей. Живой `_sync` правят sync_start/sync_stop, как
  /// app/api/queue_sync.py: старт ставит running, остановка снимает.
  final List<Map<String, Object?>> sourceRows;
  final List<Map<String, Object?>> runRows;
  final Map<String, Object?>? syncState;
  final Map<String, Object?>? scheduleState;
  final bool syncUnread;
  final String? syncRefusal;
  Map<String, Object?>? _sync;
  /// Проводка целей синка: имя + тело (source_id одного источника).
  final List<Map<String, Object?>> syncRequests = <Map<String, Object?>>[];

  /// Операции с диском (W6): превью переупаковки/переноса в форме
  /// app/api/transfer.py; живые снимки poll `repack`/`migrate`/`verify`, как
  /// словари app/gui.py:206-223 (старт ставит running, остановка снимает);
  /// список `duplicates` в форме repo.find_duplicates и отказы целей -
  /// текстом бэкенда, не выдуманным клиентом.
  final Map<String, Object?>? repackPreview;
  final Map<String, Object?>? migratePreview;
  Map<String, Object?>? repackState;
  Map<String, Object?>? migrateState;
  Map<String, Object?>? verifyState;
  final Map<String, Object?>? duplicatesState;
  final String? repackRefusal;
  final String? migrateRefusal;
  final String? verifyRefusal;
  final String? repairRefusal;
  final String? dedupeRefusal;
  final String? repackPreviewRefusal;
  final String? migratePreviewRefusal;
  final String? duplicatesRefusal;
  final int repairQueued;
  final String dedupeKept;
  final int repackTotal;
  final int migrateTotal;
  /// Проводка целей: имя + тело каждого вызова - тест сверяет запросы
  /// клиента с каноном, а не «по ощущению».
  final List<Map<String, Object?>> diskRequests = <Map<String, Object?>>[];

  /// Сводки массовых целей (ключи ответов app/gui.py: _bulk_apply):
  /// выкачка queued/skipped/reasons, пометки updated/gone, папка
  /// added/removed/gone с collection_name, удаление removed/gone.
  /// `bulkQueued`/`bulkUpdated`/`bulkAdded`/`bulkRemoved`/`bulkRemovedRows`
  /// null - серверная форма по умолчанию: ids минус skip / все ids.
  final int? bulkQueued;
  final int bulkSkipped;
  final Map<String, Object> bulkReasons;
  final int? bulkUpdated;
  final int bulkGone;
  final int? bulkAdded;
  final int? bulkRemoved;
  final int? bulkRemovedRows;
  final String bulkCollectionName;

  /// Отказ внутри 200 для любой bulk-цели (`error`) и общий гейт 18+:
  /// `adultConfirm` ставит отказ с `adult_confirm` (тот же _bulk_adult).
  final String? bulkRefusal;
  final bool adultConfirm;

  /// Папки (`collections_list` -> repo.collection_list: id, name,
  /// created_at, total) и отказ чтения. Список ЖИВОЙ: collection_* правят
  /// его, как реестр бэкенда, и poll.tree отдаёт его же узлом `collections`
  /// (иначе дерево зависло бы на старом снимке после создания папки).
  final List<Map<String, Object?>> _collections;
  final String? collectionsRefusal;

  /// Медиатеки (`libraries_list` -> repo.libraries_list: id, name, preset,
  /// filter, total) и отказ чтения; `librariesUnread` оставляет поле
  /// непрочитанным, как ответ без него (§8). Без явного списка - узлы
  /// переданного дерева (счётчик `count` -> `total`): дерево и полоса
  /// чипсов называют одни медиатеки.
  final List<Map<String, Object?>> _libraries;
  final String? librariesRefusal;
  final bool librariesUnread;

  /// Редактор медиатеки (Б6c): счётчик ответа `library_preview` (null -
  /// ответ без `total`, §8), отказ превью и общий отказ CRUD-целей текстом
  /// в поле `error`; площадки и теги - строки `platforms_list`/
  /// `tags_popular`, их отказ тоже назван.
  final int? previewTotal;
  final String? previewRefusal;
  final String? libraryRefusal;
  final List<Map<String, Object?>> platformRows;
  final String? platformsRefusal;
  /// Ответ без поля `platforms`: непрочитанное не выдаётся пустым списком (§8).
  final bool platformsUnread;
  final List<Map<String, Object?>> tagRows;
  final String? tagsRefusal;

  /// Каталог площадки (W6, форма app/api/catalog.py): карточки готового листа,
  /// идущий прогон (ответ site_catalog - running), вид отказа и взрослый гейт.
  /// `catalogStatuses` - очередь ответов site_catalog_status (последний
  /// повторяется): тест ведёт ход от «идёт» к итогу, а непрочитанное поле
  /// оставляет отсутствующим. Списки каналов и отказы целей - текстом бэка.
  final List<Map<String, Object?>> catalogItems;
  final bool catalogRunning;
  final String? catalogSiteRefusal;
  /// Вид отказа site_catalog (app/catalog.py: blocked/empty/unsupported):
  /// клиент обязан назвать его как есть, а не смазать в empty.
  final String? catalogSiteKind;
  final bool catalogNeedAdult;
  final List<Map<String, Object?>> _catalogStatuses;
  final List<Map<String, Object?>> catalogChannels;
  final String? catalogChannelsRefusal;
  final String? catalogCancelRefusal;

  /// Проводка площадок: полное тело каждого list_videos, аргумент каждого
  /// tags_popular и имя+тело каждой цели каталога - тест сверяет запросы
  /// клиента с каноном, а не «по ощущению».
  final List<Map<String, Object?>> listRequests = <Map<String, Object?>>[];
  final List<Object?> tagsRequests = <Object?>[];
  final List<Map<String, Object?>> catalogRequests = <Map<String, Object?>>[];
  int catalogCancelCalls = 0;

  /// Проводка редактора: тело каждого `library_preview` и имя+тело каждой
  /// CRUD-цели - тест сверяет запросы клиента, а не «по ощущению».
  final List<Map<String, Object?>> previewRequests = <Map<String, Object?>>[];
  final List<Map<String, Object?>> libraryRequests = <Map<String, Object?>>[];

  /// Снимок дерева в poll (app/api/core.py: poll -> tree) - тот же, что
  /// отдаёт repo.tree; collections в нём подменяются живым списком.
  /// `treeUnread` оставляет поле непрочитанным, как ответ без него (§8).
  final Map<String, Object?>? tree;
  final bool treeUnread;

  /// Флоу добавления источника (W6): снимок poll `add_flow` в форме
  /// app/api/add.py. add_start/add_confirm/add_close правят его, как сервер;
  /// тест двигает фазы, присваивая новое значение между кадрами. `adultOk`
  /// гейтит 18+ (пусто - add_start отвечает adult_confirm), `addFlowUnread`
  /// оставляет поле непрочитанным (§8).
  Map<String, Object?>? addFlowState;

  /// Снимок poll `scan` (app/api/scan.py): start_scan/stop_scan правят его,
  /// тест подставляет ход (running, done, total, path, summary).
  /// `scanUnread` оставляет поле непрочитанным.
  Map<String, Object?>? scanState;
  bool addFlowUnread;
  bool scanUnread;

  /// Снимок poll `stats` (app/api/core.py: poll -> repo.stats): счётчики
  /// шапки и бейджа очереди, статусов фильтра. `statsUnread` оставляет поле
  /// непрочитанным, как ответ без него; `statsRefusal` - отказ снимка
  /// текстом сервера (poll отвечает полем error, как транспорт канона).
  final Map<String, Object?>? stats;
  final bool statsUnread;
  final String? statsRefusal;
  final String? addStartRefusal;
  final String? addConfirmRefusal;
  final String? scanRefusal;

  /// Проводка целей добавления и скана: имя + тело каждого вызова - тест
  /// сверяет запросы клиента с каноном, а не «по ощущению»; scanRequests -
  /// имена start_scan/stop_scan.
  final List<Map<String, Object?>> addRequests = <Map<String, Object?>>[];
  final List<String> scanRequests = <String>[];
  /// Отказ целей папки (collection_create/rename/delete/edit) текстом в
  /// поле `error` - клиент обязан показать его текст, а не выдумать причину.
  final String? collectionRefusal;
  /// Проводка целей папки: имя цели + тело запроса - тест сверяет форму.
  final List<Map<String, Object?>> collectionRequests = <Map<String, Object?>>[];

  /// Серверный резолв группы (collection_edit add_group): id строк, которые
  /// «нашёл сервер». null - мок сам сверяет строки страниц по artist/album.
  /// Это ровно то, чего не знает загруженная страница: тест даёт больше
  /// строк, чем загружено, и сверяет, что окно не угадывает по видимому.
  final List<int>? groupIds;

  /// Обложки (`get_thumbs`/`get_thumb` -> app/gui.py:3196-3241): id ->
  /// data-URI локального файла обложки. Чего нет в этом наборе, бэкенд
  /// молча не кладёт в ответ (битый или пропавший файл), и плитка показывает
  /// заглушку; для одной обложки отказ называется текстом бэка
  /// (`thumbReason` - «обложка не скачана» app/gui.py:3207).
  final Map<String, String> thumbUris;
  final String? thumbsRefusal;
  final String? thumbReason;

  /// Батч обложек, который не отвечает (мок «ответ ещё не пришёл»): плитка
  /// остаётся в состоянии ожидания - пустая подложка `--surface-2` без
  /// подписи, как канон `img` без src (app.js:3003-3010, 3053-3060).
  final bool thumbPending;

  /// Аватары каналов (`get_channel_avatar` -> app/gui.py): id канала ->
  /// data-URI профиля. Ответ той же формы, что у `get_thumb`:
  /// `{ok: true, data}` либо `{ok: false, reason}` (`channelAvatarReason`).
  /// `channelAvatarRefusal` - отказ транспорта (ApiFailure), который окно
  /// обязано проглотить и оставить глиф.
  final Map<String, String> channelAvatars;
  final String? channelAvatarRefusal;
  final String? channelAvatarReason;

  /// История аватарок (`get_avatar_history`): ключ `<kind>:<id>` -> снимки
  /// `[{captured_at, source_url, data}]`, новые первыми - та же форма, что у
  /// бэкенда. `avatarHistoryRefusal` - отказ транспорта (ApiFailure),
  /// `avatarHistoryReason` - отказ в теле `{ok: false, reason}`.
  final Map<String, List<Map<String, Object?>>> avatarHistory;
  final String? avatarHistoryRefusal;
  final String? avatarHistoryReason;

  /// Карточка доступа по HTTPS (W3b): режим фасада (`_http` - http-клиент
  /// или mock-окно), человек у сервера (§5, §7) и ответы целей `serve_*` /
  /// `/pair` в тех же формах, что app/gui.py и app/http/server.py
  /// (serve_state: running/url/mode/consent/allowlist/note/problem/count/
  /// tokens/pairing; pair_begin: ok/code/format/scopes/preset_label/
  /// expires_at/minutes; consent: ok/consent/serve/problem/settings_rev;
  /// revoke: ok/revoked/tokens/count; /pair: 200 token+scopes, 401/409/429
  /// с текстом и retry_in). Отказ любой цели - текст внутри 200 в поле
  /// `error` - тот же канон фасада.
  final bool _http;
  final bool serverSide;
  /// Снимок ffmpeg из poll (found, path, running, phase, pct, error,
  /// encoders, degraded) - тот же источник, что у канона (app.js:1117).
  /// start и stop правят живое `_ffmpeg`, как app/gui.py: `_ffmpeg_worker`.
  final Map<String, Object?>? ffmpegState;
  /// Состояние, которое poll возвращает со второго снимка (имитация хода
  /// установки: карточка перечитывает poll по тому же интервалу, что канон).
  final Map<String, Object?>? ffmpegNext;
  final bool ffmpegBusy;
  final String? ffmpegRefusal;
  Map<String, Object?>? _ffmpeg;
  int _pollCount = 0;
  /// Проводка целей установки: тело каждого вызова `ffmpeg_*` (у канона
  /// аргумента нет - `{}`) и каждый снимок poll.
  final List<String> ffmpegCalls = <String>[];

  /// Карточка аккаунтов Google и OAuth (W3b шаг 5). Снимок `account` из poll
  /// (accounts/note/browser_warning - реестр меток без секретов, app/gui.py:
  /// 536-544) правится живым `_accounts`: import и forget меняют список, как
  /// бэкенк (google_auth.create_account_from_text / remove_account), иначе
  /// карточка зависла бы на старом реестре после «забыть» или «добавить».
  /// OAuth-цикл живёт в `_oauth` с фазой (idle/waiting/exchanging/done) -
  /// `oauth_start` ставит waiting, `oauth_next` перечитывает фазу через
  /// `oauth_status` (тот же путь app/gui.py: _oauth_worker → oauth.run_flow).
  /// Отказ любой цели - текст внутри 200 в поле `error` (client_id не задан,
  /// «вход уже идёт», куки не переданы) - тот же канон фасада.
  final Map<String, Object?>? accountState;
  final String? accountRefusal;
  /// Задан ли OAuth client_id (app/gui.py:4613-4619): пусто - oauth_start
  /// отказывает текстом бэкенка, карточка не выдумывает причину.
  final bool oauthConfigured;
  /// Вход уже идёт (waiting/exchanging): oauth_start отказывает текстом
  /// «Вход уже идёт» (app/gui.py:4621-4623), вторая цель не начинается.
  final bool oauthBusy;
  final String? oauthRefusal;
  /// Фаза OAuth, которую перечитывание `oauth_status` называет со второго
  /// чтения после `oauth_start` (имитация хода цикла в потоке сервера:
  /// app/gui.py: _oauth_worker → oauth.run_flow правит тот же state).
  final Map<String, Object?>? oauthNext;
  /// Фаза, которую называет третье и дальше перечитывание (done: refresh
  /// сохранён - тот же конец цикла, что у канона).
  final Map<String, Object?>? oauthDone;
  List<Map<String, Object?>> _accounts;
  String _accountNote;
  final String _accountWarning;
  Map<String, Object?> _oauth;
  /// Счётчик перечитываний `oauth_status`: первое чтение (при открытии
  /// оверлея) называет idle, второе и дальше - фазы хода цикла.
  int _oauthStatus = 0;
  /// Проводка целей аккаунтов: имя цели + тело запроса (account_import:
  /// text; account_forget: id; oauth_*: без тела) и каждое чтение poll -
  /// тест сверяет проводку с канонной формой app/gui.py, а не «по ощущению».
  final List<Map<String, Object?>> accountRequests = <Map<String, Object?>>[];

  /// Карточка метаданных с площадки (W3b шаг 6): снимок `refresh` из poll
  /// (running, done, total, current, errors, summary - app/gui.py:224-227
  /// и 521). start и stop правят живой `_refresh`, как бэкенк: `_refresh_worker`
  /// и `refresh_meta_stop`; `refreshNext` - ход, который poll называет со
  /// второго снимка (имитация обхода в потоке сервера). Отказ цели - текст
  /// бэкенка внутри 200 (busy, синк, «нечего обновлять») - тот же канон.
  final Map<String, Object?>? refreshState;
  /// Состояние, которое poll возвращает со второго снимка (обход идёт:
  /// done и current меняются тем же опросом, что журнал).
  final Map<String, Object?>? refreshNext;
  /// Обход уже идёт (app/gui.py:3324-3325) и идёт синхронизация
  /// (3326-3328): обе отказывают текстом бэкенка, вторая цель не начинается.
  final bool refreshBusy;
  final bool refreshSyncBusy;
  /// Площадочных видео нет (app/gui.py:3333-3334): отказ текстом бэкенка.
  final bool refreshNoRows;
  final int refreshTotal;
  Map<String, Object?>? _refresh;
  /// Проводка целей обхода: у канона аргумента нет - `{}`.
  final List<String> refreshCalls = <String>[];

  /// Карточка участников (W3c шаг 1): профиль из `peer_profile` (nick,
  /// enabled, dht, strict, fingerprint, devices, status - app/gui.py
  /// peer_profile), список устройств живой `_devices`: `trust_op` правит
  /// отметку, имя, статус и снимает устройство, как бэкенк (app/mesh/trust),
  /// иначе карточка зависла бы на старом списке после «Отпечаток…».
  /// Поиск `nick_search` называет found/results, проба `nick_probe` -
  /// канал и ключ, `device_doctor` - отчёт; отказ любой цели - текст
  /// внутри 200 в поле `error` (busy, сеть, «нет адреса») - тот же канон.
  final Map<String, Object?>? peerProfile;
  final String? peerProfileRefusal;
  /// Профиль, который не отвечает (мок «ответ ещё не пришёл»): тело диалога
  /// остаётся в канонной подписи «Читаю профиль…» - пустота не читается
  /// профилем (§8). Тест завершает `peerPendingCompleter`.
  final bool peerPending;
  Completer<Map<String, Object?>>? peerPendingCompleter;
  final String? trustRefusal;
  final List<Map<String, Object?>>? nickResults;
  /// Число найденных адресов: две разные болезни канон называет отдельно
  /// (адреса даны, но канал не прошёл / адресов нет - app.js:2097-2112).
  final int nickFound;
  final String? nickSearchRefusal;
  final Map<String, Object?>? probeResult;
  final String? probeError;
  final String? doctorReport;
  final String? doctorRefusal;
  /// SAS (W3c шаг 2): готовый ответ trust_sas_begin (иначе строится по
  /// формату запроса), отказ begin и отказ confirm - текстом бэкенка.
  final Map<String, Object?>? sasBegin;
  final String? sasBeginRefusal;
  final String? sasConfirmRefusal;
  /// Каталоги участников (W3c шаг 3): строки зеркала формы repo.catalog_list
  /// (origin, remote_id, title, synced_at, addr, label, own_id/own_status...),
  /// зеркала профиля (`catalogs` - origin/entries/label...), число
  /// обновлённых зеркал в ответе catalog_refresh и отказ любой catalog-цели
  /// текстом в поле error (тот же канон фасада).
  final List<Map<String, Object?>> catalogRows;
  final List<Map<String, Object?>> catalogOrigins;
  final int catalogRefreshFetched;
  final String? catalogRefusal;
  /// Wormhole (W3c шаг 4): снимок `wormhole_status` (installed/busy - форма
  /// app/api/wormhole.py: status() + busy), отказ каждой из четырёх целей
  /// текстом в поле error (тот же канон фасада) и принято ли уже
  /// предупреждение LEG-3 о передаче файла другому лицу: `wormhole_send` до
  /// него отвечает `need_confirm`, `legal_accept {first_send}` его ставит
  /// (app/api/wormhole.py:60-78). installed/busy живые: setup и передача
  /// выставляют busy, как фоновый поток сервера.
  bool wormholeInstalled;
  bool wormholeBusy;
  final String? wormholeStatusRefusal;
  final String? wormholeSetupRefusal;
  final String? wormholeSendRefusal;
  final String? wormholeReceiveRefusal;
  bool firstSendAccepted;
  /// Юр-согласия: дата принятия AUP в legal_state ('' = не приняты) и
  /// проводка legal_accept - тест сверяет флаги, а не «по ощущению».
  final String aupAcceptedAt;
  final List<Map<String, Object?>> legalRequests =
      <Map<String, Object?>>[];

  /// Распознавание лиц (Ф8): состояние живое, как app/legal.py - включение
  /// пишет дату согласия один раз и не откатывает её, выключение гасит
  /// переключатель, не стирая дату. Отказы целей - текстом в поле error.
  bool facesEnabled;
  String facesConsentAt;
  final bool facesModelPresent;
  final bool facesFfmpeg;
  final Map<String, Object?> facesCounts;
  final String? facesStatusRefusal;
  final String? facesEnableRefusal;
  final String? facesDisableRefusal;
  /// Проводка целей карточки: имя + тело запроса (faces_enable читает
  /// явный флаг согласия) - тест сверяет форму, а не «по ощущению».
  final List<Map<String, Object?>> facesRequests = <Map<String, Object?>>[];

  /// Экран «Люди» (L2.4): люди и лица живые, как строки в app/api/faces.py -
  /// правки меняют те же списки, что читает следующий people_list/person_get.
  /// Ключ 0 в [_personFaces] - неразобранные лица (person_id NULL): их не
  /// возвращает ни один человек, а faces_recluster mode 'cluster' собирает
  /// из них нового безымянного.
  final List<Map<String, Object?>> _people;
  final Map<int, List<Map<String, Object?>>> _personFaces;
  final Map<String, String> faceThumbUris;
  final String? peopleRefusal;
  final String? personRefusal;
  final String? faceThumbsRefusal;
  final String? facesReclusterRefusal;
  final String? personWriteRefusal;

  /// Проводка правок людей: имя цели и тело запроса; пачки кропов - списком
  /// id, как thumbRequests у обложек.
  final List<Map<String, Object?>> faceRequests = <Map<String, Object?>>[];
  final List<List<int>> faceThumbRequests = <List<int>>[];

  /// Взрослая вкладка (M15): факт 18+ (дата, '' = нет) и флаг показа живые,
  /// как в app/legal.py и в настройке: legal_accept ставит дату (один раз,
  /// повтор не откатывает), adult_tab_show/hide правят флаг, legal_state
  /// читает оба. `adultRefusal` тест подставляет после создания - отказ
  /// сервера, который обязан быть назван текстом, а не молчанием.
  String adultOk = '';
  bool adultShown = false;
  String? adultRefusal;

  /// Mesh-запрос строки (W6): снимок poll->mesh (running/video_id/summary)
  /// и проводка целей запроса/остановки/отзыва; отказ каждой - текстом
  /// в поле error, как у канона фасада.
  Map<String, Object?>? meshState;
  final List<Map<String, Object?>> meshRequests = <Map<String, Object?>>[];
  String? meshRefusal;
  final List<Map<String, Object?>> _devices;
  /// Проводка целей панели: имя + тело (nick_search: query; nick_probe:
  /// addr/pubkey; trust_op: op/pubkey/label; device_doctor: pubkey).
  final List<Map<String, Object?>> peerRequests = <Map<String, Object?>>[];

  final Map<String, Object?>? serveState;
  final String? serveStateRefusal;
  final Map<String, Object?>? pairBegin;
  final String? pairBeginRefusal;
  final Map<String, Object?>? consentResult;
  final String? consentRefusal;
  final Map<String, Object?>? revokeResult;
  final String? revokeRefusal;
  final int pairStatus;
  final Map<String, Object?> pairBody;

  /// Байтовые маршруты (MediaAccess): тот же адрес и ключ, что у фасада -
  /// production `ApiClient` реализует и `Facade`, и `MediaAccess`. Пин по
  /// умолчанию не задан (доверие CA); тест пина передаёт hex.
  @override
  final String host;
  @override
  final int port;
  @override
  final String token;
  @override
  final String? certSha256;

  /// Живые хранилища мока: бэкенд меняет строки и перечитывает список
  /// (app/gui.py `_touch()`), поэтому мок правит `_rows`, а не возвращает
  /// один и тот же список навсегда - иначе карточка зависла бы на старом
  /// состоянии после «отвязать» или «включить».
  final List<Map<String, Object?>> _rows;
  String _default;
  /// Подсчёт отвязки (`storage_preview_detach`) и ответ `storage_detach` -
  /// числа бэкенка; отказ цели - текст `storageWriteRefusal` внутри 200.
  final Map<String, Object?>? previewCounts;
  final Map<String, Object?>? detachCounts;
  /// hint от `storage_add`: '', 'already', 'detached', 'known_root'.
  final String addHint;
  final Map<String, Object?>? addStorage;
  final String? storageWriteRefusal;
  final bool checkBusy;

  /// Добавление папки, которое не отвечает (мок «ответ ещё не пришёл»):
  /// оверлей обязан держать «Добавить папку» неактивной, пока busy.
  /// Тест завершает `storageAddCompleter` ответом сервера.
  final bool storageAddPending;
  Completer<Map<String, Object?>>? storageAddCompleter;

  /// Проводка целей хранилищ: тело каждого вызова `storage_*` (кроме
  /// чтения списка, которое видно по `calls`) - тест сверяет форму с
  /// каноном (app/gui.py), а не «по ощущению».
  final List<Map<String, Object?>> storageRequests = <Map<String, Object?>>[];

  /// Живое состояние доступа: бэкенд перечитывает его после согласия и отзыва
  /// (app/gui.py возвращает свежий снимок в `serve`, реестр ключей после
  /// отзыва пустеет), поэтому мок перечитывает `_state`, а не возвращает
  /// один и тот же снимок навсегда - иначе «ключей не выдано» после отзыва
  /// не появлялось бы, и тест проверял бы не перестроение списка.
  Map<String, Object?>? _state;

  /// Проводка целей доступа и привязки: тело каждого вызова `serve_*`,
  /// каждый код `/pair` и каждый принятый ключ - тест сверяет проводку с
  /// канонной формой, а не «по ощущению».
  final List<Map<String, Object?>> serveRequests = <Map<String, Object?>>[];
  final List<String> pairRequests = <String>[];
  final List<String> adoptedTokens = <String>[];

  /// Проводка батчей обложек: список id каждого вызова `get_thumbs` - тест
  /// сверяет размер батча и дробление очереди, а не «по ощущению».
  final List<List<int>> thumbRequests = <List<int>>[];

  /// Проводка аватаров: id канала каждого вызова `get_channel_avatar` -
  /// тест сверяет, что запрос ушёл только при `has_avatar` и один раз.
  final List<int> channelAvatarRequests = <int>[];

  /// Проводка истории аватарок: `{kind, id}` каждого вызова
  /// `get_avatar_history` - тест сверяет, что история не грузится заранее.
  final List<Map<String, Object?>> avatarHistoryRequests =
      <Map<String, Object?>>[];

  final List<String> calls = <String>[];
  final List<Map<String, Object?>?> sortRequests = <Map<String, Object?>?>[];
  /// Аргумент `scope` каждого list_videos: тест сверяет, что выбор области в
  /// дереве меняет запрос списка, а не только рисует активный узел.
  final List<Map<String, Object?>?> scopeRequests = <Map<String, Object?>?>[];

  /// Аргумент каждого poll (курсор журнала): тест сверяет, что следующий тик
  /// просит записи после курсора, как `state.since` канона (app.js:1038).
  final List<Object?> pollRequests = <Object?>[];
  final List<Map<String, Object?>> savedSettings = <Map<String, Object?>>[];
  final List<Map<String, Object?>> enqueueRequests = <Map<String, Object?>>[];
  final List<Object?> videoRequests = <Object?>[];

  /// Проводки bulk-целей: имя цели + тело запроса (ids/fields/storage_id/
  /// add/remove/rating/action/collection_id/confirm) - порядок записи равен
  /// порядку вызовов (цепочка «Применить»: bulk_tags, потом bulk_rating).
  final List<Map<String, Object?>> bulkRequests = <Map<String, Object?>>[];

  @override
  Future<Access> access() async {
    calls.add('whoami');
    if (accessRefusal != null) return Access(refusal: accessRefusal!);
    return Access(scopes: scopes);
  }

  /// Тот же путь страницы плеера, что у ApiClient: тест сверяет адрес,
  /// который клиент отправил открывателю.
  @override
  String watchUrl(int videoId) => 'https://fake.test/watch/$videoId';

  /// Байтовые маршруты - те же пути, что у сервера (media.py, hls.py).
  @override
  Uri mediaUrl(int fileId) => Uri.parse('https://$host:$port/media/$fileId');
  @override
  Uri hlsUrl(int videoId) =>
      Uri.parse('https://$host:$port/hls/$videoId/index.m3u8');
  @override
  Uri subsUrl(int fileId) => Uri.parse('https://$host:$port/subs/$fileId');
  @override
  Uri thumbUrl(int videoId) => Uri.parse('https://$host:$port/thumb/$videoId');

  /// Человек у сервера (§5, §7): подмена называет значение прямо - тест
  /// меряет обе ветки гейта (окно у сервера и чужий адрес).
  @override
  bool serverSideUi(Access access) => serverSide;

  /// Http-режим подмены: mock-окно - не http-клиент (канон else-ветки
  /// `serveWidget` app.js:4450), тестовый http-мок показывает поле кода.
  @override
  bool get httpMode => _http;

  @override
  void adoptToken(String value) => adoptedTokens.add(value);

  /// POST /pair: ответ лежит как `{status, body}` - тот же канон
  /// `pairThisBrowser` (app.js:4657); тест подменяет код и payload сервера.
  @override
  Future<Map<String, Object?>> pair(String code) async {
    calls.add('pair');
    pairRequests.add(code);
    return <String, Object?>{'status': pairStatus, 'body': pairBody};
  }

  /// Сколько ids в проводке группы (сервер считает total именно так -
  /// app/gui.py: len(ids)). Папка-цель шлёт collection_id без ids: сервер
  /// разворачивает её сам (app/api/bulk.py: _bulk_selection), мок берёт
  /// счётчик живого списка папок.
  int _groupSize(Map<String, Object?> request) {
    final Object? raw = request['ids'];
    if (raw is List) return raw.length;
    final Object? cid = request['collection_id'];
    if (cid is num) {
      final Map<String, Object?>? row = _collectionById(cid.toInt());
      return (row?['total'] as num?)?.toInt() ?? 0;
    }
    return 0;
  }

  /// Живой список папок: явный `collections` или узлы переданного дерева -
  /// один источник для collections_list, poll.tree и collection_*.
  static List<Map<String, Object?>> _initialCollections(
      List<Map<String, Object?>> given, Map<String, Object?>? tree) {
    final Object? nodes = given.isNotEmpty ? given : tree?['collections'];
    if (nodes is! List) return <Map<String, Object?>>[];
    return <Map<String, Object?>>[
      for (final Object? item in nodes)
        if (item is Map) Map<String, Object?>.from(item),
    ];
  }

  /// Живой список медиатек: явный `libraries` или узлы переданного дерева -
  /// один источник для libraries_list и chips. Дерево отдаёт только
  /// навигацию (id/name/preset): счётчик `total` называет libraries_list, и
  /// мок не выдумывает его из старого поля `count`.
  static List<Map<String, Object?>> _initialLibraries(
      List<Map<String, Object?>>? given, Map<String, Object?>? tree) {
    if (given != null) {
      return <Map<String, Object?>>[
        for (final Map<String, Object?> item in given)
          Map<String, Object?>.from(item),
      ];
    }
    final Object? nodes = tree?['libraries'];
    if (nodes is! List) return <Map<String, Object?>>[];
    return <Map<String, Object?>>[
      for (final Object? item in nodes)
        if (item is Map) Map<String, Object?>.from(item),
    ];
  }

  Map<String, Object?>? _collectionById(int id) {
    for (final Map<String, Object?> item in _collections) {
      if ((item['id'] as num?)?.toInt() == id) return item;
    }
    return null;
  }

  /// Строки группы по всем отданным страницам (app/repo.py: group_ids):
  /// метки нормализуются как groupTagOf окна (пробелы не часть имени,
  /// пусто - метки нет), уровень артиста альбом не смотрит.
  List<int> _resolveGroup(Map<Object?, Object?> group) {
    String? tag(Object? raw) {
      if (raw is! String) return null;
      final String text = raw.trim();
      return text.isEmpty ? null : text;
    }

    final String level = '${group['level'] ?? ''}';
    final String? artist = tag(group['artist']);
    final String? album = tag(group['album']);
    final List<int> ids = <int>[];
    for (final List<Map<String, Object?>> page in pages) {
      for (final Map<String, Object?> item in page) {
        if (tag(item['artist']) != artist) continue;
        if (level == 'album' && tag(item['album']) != album) continue;
        final Object? id = item['id'];
        if (id is num) ids.add(id.toInt());
      }
    }
    return ids;
  }

  int _nextCollectionId() {
    int max = 0;
    for (final Map<String, Object?> item in _collections) {
      final int id = (item['id'] as num?)?.toInt() ?? 0;
      if (id > max) max = id;
    }
    return max + 1;
  }

  int _nextLibraryId() {
    int max = 0;
    for (final Map<String, Object?> item in _libraries) {
      final int id = (item['id'] as num?)?.toInt() ?? 0;
      if (id > max) max = id;
    }
    return max + 1;
  }

  Map<String, Object?>? _bulkGate(String name, Map<String, Object?> request) {
    bulkRequests.add(<String, Object?>{'name': name, 'request': request});
    if (adultConfirm) {
      return <String, Object?>{'adult_confirm': true, 'error': kAdultGateText};
    }
    if (bulkRefusal != null) return <String, Object?>{'error': bulkRefusal!};
    return null;
  }

  /// Строка хранилища по метке: мок живёт в `_rows`, как реестр бэкенка.
  Map<String, Object?>? _storageById(Object? id) {
    for (final Map<String, Object?> row in _rows) {
      if (row['id'] == id) return row;
    }
    return null;
  }

  /// Снимок `account` из poll (app/gui.py:536-544: реестр меток без
  /// секретов). Если `accountState` не подменён в тесте - поле null:
  /// карточка называет список не прочитанным, а не «Аккаунтов нет» (§8).
  Map<String, Object?>? _accountSnapshot() {
    if (accountState == null) return null;
    return <String, Object?>{
      'accounts': _accounts,
      'note': _accountNote,
      'browser_warning': _accountWarning,
    };
  }

  /// Снимок `sync` из poll: живой `_sync` (его правят sync_start/stop) или
  /// покой формы app/api/queue_sync.py - все поля названы, пустых нет.
  Map<String, Object?> _syncSnapshot() {
    final Map<String, Object?>? live = _sync;
    if (live == null) {
      return <String, Object?>{
        'running': false, 'index': 0, 'total': 0, 'current': null,
        'fetch': null, 'stage': null,
        'results': <Map<String, Object?>>[],
        'new_total': 0, 'queued': 0, 'error': null,
        'meta_active': false, 'meta': null,
      };
    }
    return <String, Object?>{
      ...live,
      'results': <Map<String, Object?>>[
        for (final Object? item in (live['results'] as List? ?? const <Object?>[]))
          if (item is Map) Map<String, Object?>.from(item),
      ],
    };
  }

  bool _syncRunning() =>
      _sync?['running'] == true || _sync?['running'] == 1;

  Map<String, Object?>? _personById(int id) {
    for (final Map<String, Object?> person in _people) {
      if (person['id'] is num && (person['id']! as num).toInt() == id) {
        return person;
      }
    }
    return null;
  }

  Map<String, Object?>? _personOfFace(int faceId) {
    for (final MapEntry<int, List<Map<String, Object?>>> entry
        in _personFaces.entries) {
      for (final Map<String, Object?> face in entry.value) {
        if (face['id'] is num && (face['id']! as num).toInt() == faceId) {
          return _personById(entry.key);
        }
      }
    }
    return null;
  }

  Map<String, Object?>? _takeFace(int faceId) {
    for (final List<Map<String, Object?>> faces in _personFaces.values) {
      final int index = faces.indexWhere((Map<String, Object?> face) =>
          face['id'] is num && (face['id']! as num).toInt() == faceId);
      if (index >= 0) return faces.removeAt(index);
    }
    return null;
  }

  int _nextPersonId() {
    int next = 1;
    for (final Map<String, Object?> person in _people) {
      if (person['id'] is num && (person['id']! as num).toInt() >= next) {
        next = (person['id']! as num).toInt() + 1;
      }
    }
    return next;
  }

  @override
  Future<Map<String, Object?>> call(String name, Object? arg) async {
    calls.add(name);
    switch (name) {
      case 'get_initial':
        return <String, Object?>{
          'settings': <String, Object?>{
            'theme': theme,
            'font_size': fontSize,
            'sort_col': sortCol,
            'sort_dir': sortDir,
            ...settingsExtra,
          },
        };
      case 'list_videos':
        if (refusal != null) {
          return <String, Object?>{'error': refusal!};
        }
        final request = arg as Map<String, Object?>;
        listRequests.add(Map<String, Object?>.from(request));
        if (listNoRows) return <String, Object?>{'ok': true};
        final order = request['order'];
        sortRequests.add(order is Map<String, Object?> ? order : null);
        final scopeArg = request['scope'];
        scopeRequests.add(scopeArg is Map
            ? Map<String, Object?>.from(scopeArg) : null);
        final offset =
            request['offset'] is num ? (request['offset'] as num).toInt() : 0;
        // Страница считается по лимиту самого запроса: панель площадки
        // просит 100 строк (phLoad), библиотека - kPageLimit. Страницы -
        // последовательные окна ровно по лимиту (так их задают тесты).
        final limit = request['limit'] is num
            ? (request['limit'] as num).toInt()
            : kPageLimit;
        final index = limit > 0 ? offset ~/ limit : 0;
        final rows = index < pages.length
            ? pages[index]
            : const <Map<String, Object?>>[];
        return <String, Object?>{kTotalKey: total, kRowsKey: rows};
      case 'save_setting':
        if (persistThrow) {
          throw ApiFailure('save_setting',
              'сервер ответил 403: не выдан скоуп server_config');
        }
        if (persistError != null) {
          return <String, Object?>{'error': persistError!};
        }
        savedSettings.add(arg as Map<String, Object?>);
        return <String, Object?>{'ok': true};
      case 'poll':
        pollRequests.add(arg);
        if (statsRefusal != null) {
          // Отказ снимка - тот же канон tick (app.js:1052-1057): ответ несёт
          // только текст ошибки, пустых данных не выдумывает.
          return <String, Object?>{'error': statsRefusal!};
        }
        _pollCount += 1;
        final Map<String, Object?> ff =
            (_pollCount > 1 && ffmpegNext != null) ? ffmpegNext! : (_ffmpeg ?? <String, Object?>{});
        final Map<String, Object?>? refresh =
            (_pollCount > 1 && refreshNext != null && _refresh != null)
                ? <String, Object?>{..._refresh!, ...refreshNext!}
                : _refresh;
        return <String, Object?>{
          'logs': logs, 'rev': logs.length, 'log_cursor': logs.length,
          'ffmpeg': ff,
          'account': _accountSnapshot(),
          'refresh': refresh,
          // Вкладка «Очередь» (W6) читает те же поля канона: строки и снимок
          // воркера (app/api/core.py: poll -> heavy["queue"] и dl.state).
          // queueUnread мок оставляет поле непрочитанным, как ответ без него.
          'dl': _dl,
          if (!queueUnread) 'queue': queueRows,
          // Вкладка «Синхронизация» (W6) читает те же поля канона
          // (app/api/core.py: poll -> sources/runs/sync/schedule).
          // syncUnread оставляет их непрочитанными, как ответ без них.
          if (!syncUnread) 'sources': sourceRows,
          if (!syncUnread) 'runs': runRows,
          if (!syncUnread) 'sync': _syncSnapshot(),
          if (!syncUnread) 'schedule': scheduleState ?? kIdleSchedule,
          // Дерево библиотеки (W6): тот же снимок repo.tree, что отдаёт
          // app/api/core.py; папки - живой список (collection_* его правят).
          if (!treeUnread && tree != null)
            'tree': <String, Object?>{...tree!, 'collections': _collections},
          // Флоу добавления и скан (W6): те же поля poll, что у канона
          // (app/api/core.py: poll -> add_flow и scan). Непрочитанное поле
          // тест оставляет отсутствующим - клиент обязан его назвать (§8).
          if (!addFlowUnread)
            'add_flow': addFlowState ??
                <String, Object?>{
                  'phase': 'idle', 'mode': 'partial', 'url': '',
                  'fetch': null, 'plan': null, 'stages': <Object?>[],
                  'result': null, 'error': null, 'error_kind': null,
                },
          if (!scanUnread) 'scan': scanState,
          // Операции с диском (W6): те же поля poll, что у канона
          // (app/api/core.py: poll -> migrate/repack/verify). Непрочитанное
          // поле тест оставляет отсутствующим - клиент обязан его назвать (§8).
          if (repackState != null) 'repack': repackState,
          if (migrateState != null) 'migrate': migrateState,
          if (verifyState != null) 'verify': verifyState,
          // Mesh-запрос строки: карточка читает состояние из poll (канон
          // state.mesh) - отсутствие поля оставляет прежнее прочитанное.
          if (meshState != null) 'mesh': meshState,
          // Счётчики шапки (W6, паритет-1): тот же снимок repo.stats, что у
          // канона (app/api/core.py: poll -> heavy["stats"]). statsUnread
          // оставляет поле непрочитанным - клиент обязан это назвать (§8).
          if (!statsUnread && stats != null) 'stats': stats,
        };
      case 'ffmpeg_start': {
        ffmpegCalls.add('ffmpeg_start');
        if (ffmpegRefusal != null) {
          return <String, Object?>{'error': ffmpegRefusal!};
        }
        if (ffmpegBusy) {
          // Текст бэкенка (app/gui.py: ffmpeg_start уже идущую установку).
          return <String, Object?>{'error': 'Установка ffmpeg уже идёт'};
        }
        _ffmpeg = <String, Object?>{'running': 1, 'phase': 'start', 'pct': 0,
            'found': 0, 'error': '', 'encoders': <Object?>[], 'degraded': 0};
        return <String, Object?>{'ok': true};
      }
      case 'ffmpeg_stop': {
        ffmpegCalls.add('ffmpeg_stop');
        if (ffmpegRefusal != null) {
          return <String, Object?>{'error': ffmpegRefusal!};
        }
        _ffmpeg = <String, Object?>{'running': 0, 'phase': 'cancelled', 'pct': 0,
            'found': 0, 'error': '', 'encoders': <Object?>[], 'degraded': 0};
        return <String, Object?>{'ok': true};
      }
      case 'refresh_meta_start': {
        refreshCalls.add('refresh_meta_start');
        if (_refresh != null &&
            (_refresh!['running'] == true || _refresh!['running'] == 1)) {
          // Текст бэкенка (app/gui.py:3324-3325): второй обход не начинается.
          return <String, Object?>{'error': 'Обновление метаданных уже идёт'};
        }
        if (refreshSyncBusy) {
          // Текст бэкенка (app/gui.py:3326-3328): синк сама принесёт данные.
          return <String, Object?>{'error': 'Идёт синхронизация - дождитесь, '
              'она сама обновит метаданные источников'};
        }
        if (refreshNoRows) {
          // Текст бэкенка (app/gui.py:3333-3334): молча «нечего» не называют.
          return <String, Object?>{'error': 'Обновлять нечего: '
              'площадочных видео нет'};
        }
        _refresh = <String, Object?>{'running': 1, 'done': 0,
          'total': refreshTotal, 'current': '', 'errors': 0, 'summary': null};
        return <String, Object?>{'ok': true, 'total': refreshTotal};
      }
      case 'refresh_meta_stop': {
        refreshCalls.add('refresh_meta_stop');
        if (_refresh == null ||
            !(_refresh!['running'] == true || _refresh!['running'] == 1)) {
          // app/gui.py:3350-3357: остановка без обхода отвечает ok:false
          // без текста - карточка перечитывает состояние, молчания нет.
          return <String, Object?>{'ok': false};
        }
        final int done = (_refresh!['done'] as num? ?? 0).toInt();
        final int total = (_refresh!['total'] as num? ?? 0).toInt();
        final Object errors = _refresh!['errors'] ?? 0;
        _refresh = <String, Object?>{
          ..._refresh!, 'running': 0, 'current': '',
          'summary': 'Остановлено: Метаданные обновлены: $done из $total'
              ' · ошибок $errors',
        };
        return <String, Object?>{'ok': true};
      }
      case 'account_import': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        accountRequests.add(<String, Object?>{
          'name': 'account_import', 'request': request,
        });
        if (accountRefusal != null) {
          return <String, Object?>{'error': accountRefusal!};
        }
        final String text = '${request['text'] ?? ''}';
        if (text.trim().isEmpty) {
          // Тот же отказ бэкенка без содержимого (app/gui.py:4557-4562):
          // пустой текст назван причиной, выдуманного аккаунта нет.
          return <String, Object?>{'error': 'Куки не переданы: передайте '
              'содержимое cookies.txt (text) или путь файла на машине '
              'сервера (path)'};
        }
        final Map<String, Object?> created = <String, Object?>{
          'id': 'acc_cookies', 'label': 'куки@example.com',
          'since': '2026-11-16T12:00:00',
        };
        _accounts = <Map<String, Object?>>[..._accounts, created];
        _accountNote = 'Аккаунт добавлен: куки@example.com - '
            'привяжите его к источнику';
        return <String, Object?>{'ok': true, 'account': created};
      }
      case 'account_forget': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        accountRequests.add(<String, Object?>{
          'name': 'account_forget', 'request': request,
        });
        if (accountRefusal != null) {
          return <String, Object?>{'error': accountRefusal!};
        }
        final String id = '${request['id'] ?? ''}';
        if (id.isEmpty) {
          // Текст бэкенка (app/gui.py:4586-4588): «не указан» назван, не молчит.
          return <String, Object?>{'error': 'Не указан аккаунт'};
        }
        final int before = _accounts.length;
        _accounts.removeWhere((Map<String, Object?> item) => item['id'] == id);
        _accountNote = _accounts.length < before
            ? 'Аккаунт забыт' : 'Аккаунт забыт (копии и так не было)';
        return <String, Object?>{'ok': true,
          'removed': _accounts.length < before};
      }
      case 'oauth_start': {
        accountRequests.add(<String, Object?>{'name': 'oauth_start'});
        if (oauthRefusal != null) {
          return <String, Object?>{'error': oauthRefusal!};
        }
        if (!oauthConfigured) {
          // Тот же отказ бэкенка без client_id (app/gui.py:4616-4619).
          return <String, Object?>{'error': 'Не задано OAuth client_id: '
              'настройка «OAuth client_id» (публичный client_id '
              'desktop-приложения)'};
        }
        if (oauthBusy) {
          // Вход уже идёт (app/gui.py:4621-4623): вторая цель не начинается.
          return <String, Object?>{'error': 'Вход уже идёт: дождитесь '
              'окончания или «Забыть вход»'};
        }
        _oauth = <String, Object?>{'phase': 'waiting', 'url': '',
          'error': null, 'reason': 'Запуск OAuth-цикла'};
        return <String, Object?>{'ok': true};
      }
      case 'oauth_status': {
        accountRequests.add(<String, Object?>{'name': 'oauth_status'});
        _oauthStatus += 1;
        Map<String, Object?> state = _oauth;
        // Ход цикла в потоке сервера: первое чтение (открытие оверлея)
        // называет текущую фазу (idle до входа), второе - oauthNext
        // (exchanging), третье и дальше - oauthDone (refresh сохранён).
        if (_oauthStatus == 2 && oauthNext != null) {
          state = <String, Object?>{...state, ...oauthNext!};
        } else if (_oauthStatus >= 3 && oauthDone != null) {
          state = <String, Object?>{...state, ...oauthDone!};
        }
        return <String, Object?>{
          'phase': state['phase'], 'url': state['url'] ?? '',
          'reason': state['reason'] ?? '', 'error': state['error'],
          'configured': oauthConfigured, 'signed_in': state['phase'] == 'done',
        };
      }
      case 'legal_state': {
        // Форма app/gui.py legal_state: три факта согласий; adult_ok -
        // дата подтверждения 18+ ('' = нет), живая как app/legal.py.
        return <String, Object?>{
          'ok': true,
          'aup_accepted_at': aupAcceptedAt,
          'first_send_accepted': firstSendAccepted,
          'adult_ok': adultOk,
        };
      }
      case 'legal_accept': {
        // Форма app/gui.py legal_accept: флаги принятия; значения не
        // выдумываются - тест сверяет проводку. Дата 18+ пишется один раз
        // (app/legal.py: повтор не откатывает первый момент).
        final Map<String, Object?> request = arg as Map<String, Object?>;
        legalRequests.add(<String, Object?>{
          'name': 'legal_accept', 'request': request,
        });
        if (adultRefusal != null) {
          return <String, Object?>{'error': adultRefusal!};
        }
        // Предупреждение LEG-3 принято - следующая передача пройдёт без
        // need_confirm (app/api/wormhole.py:68 читает тот же факт).
        if (request['first_send'] == true) firstSendAccepted = true;
        if (request['adult'] == true && adultOk.isEmpty) {
          adultOk = '2026-12-08T12:00:00';
        }
        return <String, Object?>{
          'ok': true,
          'aup_accepted_at': '2026-12-08T12:00:00',
          'first_send_accepted': firstSendAccepted,
          'adult_ok': adultOk,
        };
      }
      case 'adult_tab_show': {
        // Форма app/api/legal.py: adult_tab_show - без факта 18+ отказ
        // («Нужно подтверждение 18+»), флаг гейт не обходит; с фактом -
        // флаг включается.
        legalRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (adultRefusal != null) {
          return <String, Object?>{'error': adultRefusal!};
        }
        if (adultOk.isEmpty) {
          return <String, Object?>{'ok': false,
            'error': 'Нужно подтверждение 18+',
            'confirmed': false, 'visible': false};
        }
        adultShown = true;
        return <String, Object?>{'ok': true, 'confirmed': true,
          'shown': true, 'visible': true, 'label': 'Взрослая площадка',
          'settings_rev': 1};
      }
      case 'adult_tab_hide': {
        // Форма app/api/legal.py: adult_tab_hide - флаг выключается,
        // подтверждение 18+ остаётся фактом.
        legalRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (adultRefusal != null) {
          return <String, Object?>{'error': adultRefusal!};
        }
        adultShown = false;
        return <String, Object?>{'ok': true,
          'confirmed': adultOk.isNotEmpty, 'shown': false, 'visible': false};
      }
      case 'faces_status': {
        // Форма app/api/faces.py faces_status: согласие и переключатель из
        // app/legal.py, модели/ffmpeg - поля, running честно false.
        if (facesStatusRefusal != null) {
          return <String, Object?>{'error': facesStatusRefusal!};
        }
        final bool consent = facesConsentAt.isNotEmpty;
        return <String, Object?>{
          'ok': true,
          'enabled': facesEnabled,
          'consent': consent,
          'consent_at': facesConsentAt,
          'consent_note': consent ? facesConsentAt : 'не настроено',
          'model_present': facesModelPresent,
          'ffmpeg': facesFfmpeg,
          'counts': facesCounts,
          'running': false,
          'reason': !consent
              ? 'нужно согласие на биометрию'
              : !facesEnabled ? 'распознавание лиц выключено' : '',
          'running_reason': 'не построено: воркер индексации лиц',
        };
      }
      case 'faces_enable': {
        final Map<String, Object?> request =
            arg is Map ? Map<String, Object?>.from(arg) : <String, Object?>{};
        facesRequests.add(<String, Object?>{'name': name, 'request': request});
        if (facesEnableRefusal != null) {
          return <String, Object?>{'error': facesEnableRefusal!};
        }
        final bool explicit = request['biometrics'] == true ||
            request['biometrics_ok'] == true || request['consent'] == true;
        if (facesConsentAt.isEmpty && !explicit) {
          return <String, Object?>{
            'ok': false, 'need_consent': true, 'consent': false,
            'error': 'Нужно явное согласие на биометрию: без него '
                'распознавание лиц не включается',
          };
        }
        if (facesConsentAt.isEmpty) facesConsentAt = '2026-12-09T09:00:00';
        facesEnabled = true;
        return <String, Object?>{'ok': true, 'enabled': true,
          'consent': true, 'consent_at': facesConsentAt};
      }
      case 'faces_disable': {
        facesRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (facesDisableRefusal != null) {
          return <String, Object?>{'error': facesDisableRefusal!};
        }
        facesEnabled = false;
        return <String, Object?>{'ok': true, 'enabled': false,
          'consent': facesConsentAt.isNotEmpty,
          'consent_at': facesConsentAt};
      }
      case 'people_list': {
        // Форма app/api/faces.py: people_list -> {ok, people: [{id, name,
        // hidden, faces, adult, cover_face_id}]}; hidden - полем, не
        // отсутствием строки (список решает окно).
        if (peopleRefusal != null) {
          return <String, Object?>{'error': peopleRefusal!};
        }
        return <String, Object?>{
          'ok': true,
          'people': <Map<String, Object?>>[
            for (final Map<String, Object?> person in _people)
              <String, Object?>{
                ...person,
                'faces': (_personFaces[person['id']] ?? const <Object?>[]).length,
              },
          ],
        };
      }
      case 'person_get': {
        // Форма app/api/faces.py: person_get {id} -> {ok, person, faces}:
        // лица без путей (has_crop - флаг), bbox списком чисел.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        faceRequests.add(<String, Object?>{'name': name, 'request': request});
        if (personRefusal != null) {
          return <String, Object?>{'error': personRefusal!};
        }
        final int id =
            request['id'] is num ? (request['id'] as num).toInt() : 0;
        final Map<String, Object?>? person = _personById(id);
        if (person == null) {
          return <String, Object?>{'ok': false, 'error': 'человека $id нет'};
        }
        final List<Map<String, Object?>> faces =
            _personFaces[id] ?? <Map<String, Object?>>[];
        return <String, Object?>{
          'ok': true,
          'person': <String, Object?>{...person, 'faces': faces.length},
          'faces': faces,
        };
      }
      case 'get_face_thumbs': {
        // Форма app/api/faces.py: пачка кропов {ids} -> {ok, thumbs}; гейт
        // 18+ - отказ с adult_confirm, лимит - текст бэкенда.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        final List<int> ids = (request['ids'] as List? ?? const <Object?>[])
            .map((Object? value) => value is num ? value.toInt() : 0)
            .toList();
        faceThumbRequests.add(ids);
        if (ids.length > 100) {
          return <String, Object?>{'error': 'слишком много id за раз: '
              '${ids.length} (максимум 100)'};
        }
        if (faceThumbsRefusal != null) {
          return <String, Object?>{'error': faceThumbsRefusal!};
        }
        for (final int id in ids) {
          final Map<String, Object?>? owner = _personOfFace(id);
          if (owner != null && owner['adult'] == true && adultOk.isEmpty) {
            return <String, Object?>{'ok': false, 'adult_confirm': true,
              'error': kFaceAdultGateText};
          }
        }
        final Map<String, Object?> thumbs = <String, Object?>{};
        for (final int id in ids) {
          final String? uri = faceThumbUris['$id'];
          if (uri != null) thumbs['$id'] = uri;
        }
        return <String, Object?>{'ok': true, 'thumbs': thumbs};
      }
      case 'person_rename': {
        // Форма app/api/faces.py: person_rename {id, name}; пустое имя снова
        // делает человека безымянным.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        faceRequests.add(<String, Object?>{'name': name, 'request': request});
        if (personWriteRefusal != null) {
          return <String, Object?>{'error': personWriteRefusal!};
        }
        final Map<String, Object?>? person = _personById(request['id'] is num
            ? (request['id'] as num).toInt() : 0);
        if (person == null) {
          return <String, Object?>{'ok': false,
            'error': 'человека ${request['id']} нет'};
        }
        person['name'] = '${request['name'] ?? ''}'.trim();
        return <String, Object?>{'ok': true, 'person': person};
      }
      case 'person_hide': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        faceRequests.add(<String, Object?>{'name': name, 'request': request});
        if (personWriteRefusal != null) {
          return <String, Object?>{'error': personWriteRefusal!};
        }
        final Map<String, Object?>? person = _personById(request['id'] is num
            ? (request['id'] as num).toInt() : 0);
        if (person == null) {
          return <String, Object?>{'ok': false,
            'error': 'человека ${request['id']} нет'};
        }
        person['hidden'] = request['hidden'] == true;
        return <String, Object?>{'ok': true, 'person': person};
      }
      case 'face_assign': {
        // Face_id -> person_id: лицо переезжает, ручная привязка помечена.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        faceRequests.add(<String, Object?>{'name': name, 'request': request});
        if (personWriteRefusal != null) {
          return <String, Object?>{'error': personWriteRefusal!};
        }
        final int faceId =
            request['face_id'] is num ? (request['face_id'] as num).toInt() : 0;
        final int personId = request['person_id'] is num
            ? (request['person_id'] as num).toInt() : 0;
        if (_personById(personId) == null) {
          return <String, Object?>{'ok': false,
            'error': 'человека $personId нет'};
        }
        final Map<String, Object?>? face = _takeFace(faceId);
        if (face == null) {
          return <String, Object?>{'ok': false, 'error': 'лица $faceId нет'};
        }
        face['person_id'] = personId;
        face['assigned_by'] = 'human';
        (_personFaces[personId] ??= <Map<String, Object?>>[]).add(face);
        return <String, Object?>{'ok': true, 'face_id': faceId,
          'person_id': personId};
      }
      case 'face_unassign': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        faceRequests.add(<String, Object?>{'name': name, 'request': request});
        if (personWriteRefusal != null) {
          return <String, Object?>{'error': personWriteRefusal!};
        }
        final int faceId =
            request['face_id'] is num ? (request['face_id'] as num).toInt() : 0;
        final Map<String, Object?>? face = _takeFace(faceId);
        if (face == null) {
          return <String, Object?>{'ok': false, 'error': 'лица $faceId нет'};
        }
        face['person_id'] = null;
        face['assigned_by'] = 'cluster';
        (_personFaces[0] ??= <Map<String, Object?>>[]).add(face);
        return <String, Object?>{'ok': true, 'face_id': faceId};
      }
      case 'person_merge': {
        // Source сливается в target: лица переезжают, source исчезает.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        faceRequests.add(<String, Object?>{'name': name, 'request': request});
        if (personWriteRefusal != null) {
          return <String, Object?>{'error': personWriteRefusal!};
        }
        final int source = request['source'] is num
            ? (request['source'] as num).toInt() : 0;
        final int target = request['target'] is num
            ? (request['target'] as num).toInt() : 0;
        final Map<String, Object?>? from = _personById(source);
        final Map<String, Object?>? to = _personById(target);
        if (from == null || to == null) {
          return <String, Object?>{'ok': false, 'error':
            'слияние: человека $source или $target нет'};
        }
        final List<Map<String, Object?>> moved =
            _personFaces.remove(source) ?? <Map<String, Object?>>[];
        for (final Map<String, Object?> face in moved) {
          face['person_id'] = target;
        }
        (_personFaces[target] ??= <Map<String, Object?>>[]).addAll(moved);
        _people.remove(from);
        return <String, Object?>{'ok': true, 'target': target,
          'moved': moved.length};
      }
      case 'person_split': {
        // Лица отделяются: в нового безымянного (target не задан) или в
        // указанного человека.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        faceRequests.add(<String, Object?>{'name': name, 'request': request});
        if (personWriteRefusal != null) {
          return <String, Object?>{'error': personWriteRefusal!};
        }
        final int id = request['id'] is num ? (request['id'] as num).toInt() : 0;
        final List<int> faceIds = [
          for (final Object? value
              in (request['face_ids'] as List? ?? const <Object?>[]))
            if (value is num) value.toInt(),
        ];
        int target = request['target_person_id'] is num
            ? (request['target_person_id'] as num).toInt() : 0;
        if (target == 0) {
          target = _nextPersonId();
          _people.add(<String, Object?>{
            'id': target, 'name': '', 'hidden': false, 'adult': false,
            'cover_face_id': faceIds.isEmpty ? null : faceIds.first,
          });
        }
        final List<Map<String, Object?>> faces =
            _personFaces[id] ?? <Map<String, Object?>>[];
        final List<Map<String, Object?>> moved = <Map<String, Object?>>[];
        for (final int faceId in faceIds) {
          final int index = faces.indexWhere((Map<String, Object?> face) =>
              face['id'] is num && (face['id']! as num).toInt() == faceId);
          if (index < 0) continue;
          final Map<String, Object?> face = faces.removeAt(index);
          face['person_id'] = target;
          moved.add(face);
        }
        (_personFaces[target] ??= <Map<String, Object?>>[]).addAll(moved);
        return <String, Object?>{'ok': true, 'person_id': target,
          'moved': moved.length};
      }
      case 'person_delete': {
        // Данные человека стираются, лица возвращаются в авто-пул.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        faceRequests.add(<String, Object?>{'name': name, 'request': request});
        if (personWriteRefusal != null) {
          return <String, Object?>{'error': personWriteRefusal!};
        }
        final int id = request['id'] is num ? (request['id'] as num).toInt() : 0;
        final Map<String, Object?>? person = _personById(id);
        if (person == null) {
          return <String, Object?>{'ok': false, 'error': 'человека $id нет'};
        }
        final List<Map<String, Object?>> faces =
            _personFaces.remove(id) ?? <Map<String, Object?>>[];
        for (final Map<String, Object?> face in faces) {
          face['person_id'] = null;
        }
        (_personFaces[0] ??= <Map<String, Object?>>[]).addAll(faces);
        _people.remove(person);
        return <String, Object?>{'ok': true, 'faces': faces.length};
      }
      case 'faces_recluster': {
        // Режим 'cluster' собирает неразобранные лица в нового безымянного;
        // 'rebuild' пересобирает группы (в моке ничего не двигает).
        final Map<String, Object?> request =
            arg is Map ? Map<String, Object?>.from(arg) : <String, Object?>{};
        faceRequests.add(<String, Object?>{'name': name, 'request': request});
        if (facesReclusterRefusal != null) {
          return <String, Object?>{'error': facesReclusterRefusal!};
        }
        final String mode = '${request['mode'] ?? 'rebuild'}';
        if (mode != 'cluster' && mode != 'rebuild') {
          return <String, Object?>{'error': 'неизвестный режим пересборки: $mode'};
        }
        int moved = 0;
        if (mode == 'cluster') {
          final List<Map<String, Object?>> loose =
              _personFaces.remove(0) ?? <Map<String, Object?>>[];
          if (loose.isNotEmpty) {
            final int id = _nextPersonId();
            for (final Map<String, Object?> face in loose) {
              face['person_id'] = id;
            }
            _people.add(<String, Object?>{
              'id': id, 'name': '', 'hidden': false, 'adult': false,
              'cover_face_id': loose.first['id'],
            });
            _personFaces[id] = loose;
            moved = loose.length;
          }
        }
        return <String, Object?>{'ok': true, 'mode': mode,
          'faces': moved, 'persons': moved > 0 ? 1 : 0};
      }
      case 'peer_profile': {
        peerRequests.add(<String, Object?>{'name': 'peer_profile'});
        if (peerPending) {
          peerPendingCompleter ??= Completer<Map<String, Object?>>();
          return peerPendingCompleter!.future;
        }
        if (peerProfileRefusal != null) {
          return <String, Object?>{'error': peerProfileRefusal!};
        }
        final Map<String, Object?> profile =
            Map<String, Object?>.from(peerProfile ?? peerFixture());
        profile['devices'] = _devices;
        profile['catalogs'] = catalogOrigins;
        return profile;
      }
      case 'trust_op': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        peerRequests.add(<String, Object?>{
          'name': 'trust_op', 'request': request,
        });
        if (trustRefusal != null) return <String, Object?>{'error': trustRefusal!};
        final String op = '${request['op'] ?? ''}';
        final String pubkey = '${request['pubkey'] ?? ''}';
        if (op != 'verify' && op != 'revoke' && op != 'restore' &&
            op != 'label' && op != 'forget') {
          // Текст бэкенка (app/gui.py:3827-3828): операция названа как есть.
          return <String, Object?>{'error': "Неизвестная операция: '$op'"};
        }
        int index = _devices.indexWhere(
            (Map<String, Object?> device) => device['pubkey'] == pubkey);
        if (op == 'restore') {
          if (index < 0) {
            // app/repo.py: truststore_restore требует существования строки:
            // бэкенк падает, транспорт называет причину (§8).
            throw ApiFailure('trust_op', 'сервер ответил 500: AssertionError');
          }
          _devices[index] = <String, Object?>{..._devices[index],
            'status': 'tofu', 'verified_at': null, 'revoked_at': null};
          return <String, Object?>{'ok': true, 'device': _devices[index]};
        }
        if (op == 'forget') {
          // app/repo.py: truststore_forget - строка уходит, при новом
          // контакте устройство вернётся как TOFU (текст канона вопроса).
          final bool forgotten = index >= 0;
          if (forgotten) _devices.removeAt(index);
          return <String, Object?>{'ok': true, 'forgotten': forgotten,
            'pins_dropped': forgotten ? 1 : 0};
        }
        if (index < 0) {
          // repo truststore_add для неизвестного ключа (1579-1581 и
          // 1597-1599): verify/revoke/label создают строку, а не отказывают.
          _devices.add(<String, Object?>{'pubkey': pubkey, 'status': 'tofu',
            'label': ''});
          index = _devices.length - 1;
        }
        switch (op) {
          case 'label':
            _devices[index] = <String, Object?>{..._devices[index],
              'label': '${request['label'] ?? ''}'};
          case 'verify':
            _devices[index] = <String, Object?>{..._devices[index],
              'status': 'verified', 'verified_at': '2026-11-18T10:00:00',
              'revoked_at': null};
          case 'revoke':
            _devices[index] = <String, Object?>{..._devices[index],
              'status': 'revoked', 'verified_at': null,
              'revoked_at': '2026-11-18T10:00:00'};
        }
        return <String, Object?>{'ok': true, 'device': _devices[index]};
      }
      case 'nick_search': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        peerRequests.add(<String, Object?>{
          'name': 'nick_search', 'request': request,
        });
        if (nickSearchRefusal != null) {
          return <String, Object?>{'error': nickSearchRefusal!};
        }
        return <String, Object?>{
          'ok': true, 'query': request['query'],
          'found': nickFound,
          'results': nickResults ?? const <Map<String, Object?>>[],
        };
      }
      case 'nick_probe': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        peerRequests.add(<String, Object?>{
          'name': 'nick_probe', 'request': request,
        });
        if (probeError != null) return <String, Object?>{'error': probeError!};
        return probeResult ?? <String, Object?>{
          'fingerprint': 'ab12 cd34 e567 890a', 'new_pin': true,
          'trust': 'tofu', 'revoked': false,
        };
      }
      case 'device_doctor': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        peerRequests.add(<String, Object?>{
          'name': 'device_doctor', 'request': request,
        });
        if (doctorRefusal != null) return <String, Object?>{'error': doctorRefusal!};
        return <String, Object?>{'report': doctorReport ?? ''};
      }
      case 'trust_sas_begin': {
        // Форма app/gui.py trust_sas_begin: addr + method на входе;
        // ответ - pubkey, fingerprint, method, shown (и shown_indexes
        // для иконок). Отказ - текст бэкенка в поле error.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        peerRequests.add(<String, Object?>{
          'name': 'trust_sas_begin', 'request': request,
        });
        if (sasBeginRefusal != null) {
          return <String, Object?>{'error': sasBeginRefusal!};
        }
        if (sasBegin != null) {
          return Map<String, Object?>.from(sasBegin!);
        }
        final String method = '${request['method'] ?? 'words'}';
        final String pubkey = _devices.isNotEmpty
            ? '${_devices.first['pubkey']}'
            : List<String>.filled(32, 'ab').join();
        return <String, Object?>{
          'ok': true,
          'addr': request['addr'],
          'pubkey': pubkey,
          'fingerprint': 'ab12 cd34 e567 890a',
          'method': method,
          'shown': switch (method) {
            'icons' => const <String>['<svg xmlns="http://www.w3.org/2000/svg"/>'],
            'digits' => '01234567',
            'emoji' => const <String>[
              '🍎', '🍌', '🍇', '🍉', '🍓', '🍍', '🥝', '🍑',
            ],
            _ => List<String>.generate(12, (int i) => 'слово${i + 1}'),
          },
          if (method == 'icons')
            'shown_indexes': <int>[0, 9, 18, 27, 36, 45, 54, 63],
        };
      }
      case 'trust_sas_confirm': {
        // Форма app/gui.py trust_sas_confirm: pubkey на входе, device на
        // выходе; отказ - текст бэкенка.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        peerRequests.add(<String, Object?>{
          'name': 'trust_sas_confirm', 'request': request,
        });
        if (sasConfirmRefusal != null) {
          return <String, Object?>{'error': sasConfirmRefusal!};
        }
        return <String, Object?>{
          'ok': true,
          'device': <String, Object?>{'pubkey': request['pubkey'],
                                     'status': 'verified'},
        };
      }
      case 'catalog_refresh': {
        // Форма app/api/mesh_catalog.py catalog_refresh: аргумента нет,
        // ответ {ok, fetched: [сводки зеркал]}; отказ - текст в error.
        peerRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (catalogRefusal != null) {
          return <String, Object?>{'error': catalogRefusal!};
        }
        return <String, Object?>{
          'ok': true,
          'fetched': <Map<String, Object?>>[
            for (int i = 0; i < catalogRefreshFetched; i++)
              <String, Object?>{'addr': '192.168.1.5:38574',
                'pubkey': 'ab12cd34e567890a',
                'fingerprint': 'ab12 cd34 e567 890a',
                'added': 1, 'updated': 0, 'unchanged': 0, 'removed': 0},
          ],
        };
      }
      case 'catalog_list': {
        // Форма app/api/mesh_catalog.py catalog_list: {query} на входе,
        // {ok, rows, origins} на выходе; поиск - подстрока без регистра, как
        // repo.catalog_list.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        peerRequests.add(<String, Object?>{
          'name': name, 'request': request,
        });
        if (catalogRefusal != null) {
          return <String, Object?>{'error': catalogRefusal!};
        }
        final String needle = '${request['query'] ?? ''}'.toLowerCase();
        final List<Map<String, Object?>> rows = <Map<String, Object?>>[
          for (final Map<String, Object?> row in catalogRows)
            if (needle.isEmpty ||
                '${row['title'] ?? ''}'.toLowerCase().contains(needle) ||
                '${row['remote_id'] ?? ''}'.toLowerCase().contains(needle))
              Map<String, Object?>.from(row),
        ];
        return <String, Object?>{
          'ok': true, 'rows': rows, 'origins': catalogOrigins,
        };
      }
      case 'catalog_restore': {
        // Форма app/api/mesh_catalog.py catalog_restore: {remote_id, origin,
        // addr}; строки нет в индексе - отказ бэкенка текстом.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        peerRequests.add(<String, Object?>{
          'name': name, 'request': request,
        });
        if (catalogRefusal != null) {
          return <String, Object?>{'error': catalogRefusal!};
        }
        final Map<String, Object?> row = catalogRows.firstWhere(
            (Map<String, Object?> item) =>
                item['remote_id'] == request['remote_id'],
            orElse: () => <String, Object?>{});
        if (row['own_id'] == null) {
          return <String, Object?>{'error': 'Такой строки нет в вашем '
              'индексе: сначала добавьте источник и синхронизируйте его'};
        }
        return <String, Object?>{
          'ok': true, 'title': row['title'] ?? request['remote_id'],
        };
      }
      case 'catalog_restore_friend': {
        // Форма app/api/mesh_catalog.py catalog_restore_friend: {remote_id,
        // origin, addr, title}; своя строка - отказ «пользуйтесь обычным
        // восстановлением».
        final Map<String, Object?> request = arg as Map<String, Object?>;
        peerRequests.add(<String, Object?>{
          'name': name, 'request': request,
        });
        if (catalogRefusal != null) {
          return <String, Object?>{'error': catalogRefusal!};
        }
        final bool own = catalogRows.any((Map<String, Object?> item) =>
            item['remote_id'] == request['remote_id'] && item['own_id'] != null);
        if (own) {
          return <String, Object?>{'error': 'Строка есть в вашем индексе - '
              'пользуйтесь обычным восстановлением'};
        }
        return <String, Object?>{'ok': true, 'title': request['title']};
      }
      case 'wormhole_status': {
        // Форма app/api/wormhole.py:wormhole_status: status() (installed,
        // venv, python) + busy.
        peerRequests.add(<String, Object?>{'name': name});
        if (wormholeStatusRefusal != null) {
          return <String, Object?>{'error': wormholeStatusRefusal!};
        }
        return <String, Object?>{
          'installed': wormholeInstalled,
          'venv': 'мок/wormhole-venv',
          'python': 'мок/wormhole-venv/Scripts/python.exe',
          'busy': wormholeBusy,
        };
      }
      case 'wormhole_setup': {
        // Форма app/api/wormhole.py:wormhole_setup: занято - отказ, уже
        // стоит - installed, иначе фоновый запуск и busy до ответа.
        peerRequests.add(<String, Object?>{'name': name});
        if (wormholeSetupRefusal != null) {
          return <String, Object?>{'error': wormholeSetupRefusal!};
        }
        if (wormholeBusy) {
          return <String, Object?>{'error': 'Передача или установка уже идёт'};
        }
        if (wormholeInstalled) {
          return <String, Object?>{'ok': true, 'installed': true};
        }
        wormholeBusy = true;
        return <String, Object?>{'ok': true, 'started': true};
      }
      case 'wormhole_send': {
        // Форма app/api/wormhole.py:wormhole_send: {path}; пустой путь -
        // отказ, первая передача без LEG-3 - need_confirm текстом сервера.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        peerRequests.add(<String, Object?>{'name': name, 'request': request});
        if (wormholeSendRefusal != null) {
          return <String, Object?>{'error': wormholeSendRefusal!};
        }
        if ('${request['path'] ?? ''}'.trim().isEmpty) {
          return <String, Object?>{'error': 'Укажите путь к файлу'};
        }
        if (!firstSendAccepted) {
          return <String, Object?>{
            'need_confirm': 'Вы передаёте файл ДРУГОМУ ЛИЦУ - убедитесь, что '
                'имеете права на этот файл. Продолжить?',
          };
        }
        wormholeBusy = true;
        return <String, Object?>{'ok': true, 'started': true};
      }
      case 'wormhole_receive': {
        // Форма app/api/wormhole.py:wormhole_receive: {code} (папка
        // назначения - серверное умолчание, канон её не шлёт).
        final Map<String, Object?> request = arg as Map<String, Object?>;
        peerRequests.add(<String, Object?>{'name': name, 'request': request});
        if (wormholeReceiveRefusal != null) {
          return <String, Object?>{'error': wormholeReceiveRefusal!};
        }
        if ('${request['code'] ?? ''}'.trim().isEmpty) {
          return <String, Object?>{'error': 'Код не указан'};
        }
        wormholeBusy = true;
        return <String, Object?>{'ok': true, 'started': true};
      }
      case 'oauth_forget': {
        accountRequests.add(<String, Object?>{'name': 'oauth_forget'});
        if (oauthRefusal != null) {
          return <String, Object?>{'error': oauthRefusal!};
        }
        _oauth = <String, Object?>{'phase': 'idle', 'url': '',
          'error': null, 'reason': 'Вход забыт'};
        return <String, Object?>{'ok': true, 'removed': true};
      }
      case 'get_video':
        videoRequests.add(arg);
        if (videoAbsent) {
          // app/gui.py: get_video -> repo.video_detail -> None: тело null.
          throw ApiFailure('get_video',
              'ответ null - данных нет (цель не вернула объект)');
        }
        if (videoRefusal != null) {
          return <String, Object?>{'error': videoRefusal!};
        }
        if (video == null) {
          return <String, Object?>{'error': 'цель не подменена в тесте: get_video'};
        }
        return video!;
      case 'storages_list':
        if (storagesRefusal != null) {
          return <String, Object?>{'error': storagesRefusal!};
        }
        if (storagesUnread) {
          // Ответ без поля storages: непрочитанное не выдумывается пустым.
          return <String, Object?>{'default_storage_id': _default};
        }
        return <String, Object?>{
          'storages': _rows,
          'default_storage_id': _default,
        };
      case 'storage_enable': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        storageRequests.add(request);
        if (storageWriteRefusal != null) {
          return <String, Object?>{'error': storageWriteRefusal!};
        }
        final Map<String, Object?>? row = _storageById(request['id']);
        if (row == null) return <String, Object?>{'error': 'Хранилище не найдено'};
        row['enabled'] = request['enabled'] == true ? 1 : 0;
        return <String, Object?>{'ok': true, 'storage': row};
      }
      case 'storage_set_default': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        storageRequests.add(request);
        if (storageWriteRefusal != null) {
          return <String, Object?>{'error': storageWriteRefusal!};
        }
        final Map<String, Object?>? row = _storageById(request['id']);
        if (row == null || row['status'] != 'active') {
          return <String, Object?>{'error': 'Хранилище не найдено или отвязано'};
        }
        _default = '${request['id']}';
        return <String, Object?>{'ok': true, 'default_storage_id': _default};
      }
      case 'storage_set_path': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        storageRequests.add(request);
        if (storageWriteRefusal != null) {
          return <String, Object?>{'error': storageWriteRefusal!};
        }
        final Map<String, Object?>? row = _storageById(request['id']);
        if (row == null) return <String, Object?>{'error': 'Хранилище не найдено'};
        final String path = '${request['path'] ?? ''}';
        final String old = '${row['path'] ?? ''}';
        row['path'] = path;
        return <String, Object?>{
          'ok': true, 'files': 3, 'present': 2, 'old_path': old, 'new_path': path,
        };
      }
      case 'storage_preview_detach': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        storageRequests.add(request);
        if (storageWriteRefusal != null) {
          return <String, Object?>{'error': storageWriteRefusal!};
        }
        final Map<String, Object?>? row = _storageById(request['id']);
        if (row == null) return <String, Object?>{'error': 'Хранилище не найдено'};
        return <String, Object?>{
          'label': row['label'], 'files': 5, 'detached': 2,
          'local_deleted': 3, 'kept_elsewhere': 2,
          ...?previewCounts,
        };
      }
      case 'storage_detach': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        storageRequests.add(request);
        if (storageWriteRefusal != null) {
          return <String, Object?>{'error': storageWriteRefusal!};
        }
        final Map<String, Object?>? row = _storageById(request['id']);
        if (row == null) return <String, Object?>{'error': 'Хранилище не найдено'};
        row['status'] = 'detached';
        row['available'] = 0;
        return <String, Object?>{
          'label': row['label'], 'files_removed': 5, 'local_deleted': 3,
          'detached': 2, 'kept_trace': request['keep_trace'] == true,
          ...?detachCounts,
        };
      }
      case 'storage_restore': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        storageRequests.add(request);
        if (storageWriteRefusal != null) {
          return <String, Object?>{'error': storageWriteRefusal!};
        }
        final Map<String, Object?>? row = _storageById(request['id']);
        if (row == null) return <String, Object?>{'error': 'Хранилище не найдено'};
        if (row['status'] != 'detached') {
          return <String, Object?>{'error': 'Хранилище не отвязано'};
        }
        row['status'] = 'active';
        row['enabled'] = 1;
        return <String, Object?>{'ok': true, 'storage': row};
      }
      case 'storage_forget': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        storageRequests.add(request);
        if (storageWriteRefusal != null) {
          return <String, Object?>{'error': storageWriteRefusal!};
        }
        final Map<String, Object?>? row = _storageById(request['id']);
        if (row == null) return <String, Object?>{'error': 'Хранилище не найдено'};
        if (row['status'] != 'detached') {
          return <String, Object?>{'error': 'Сначала отвяжите хранилище'};
        }
        _rows.removeWhere((Map<String, Object?> item) => item['id'] == request['id']);
        return <String, Object?>{'ok': true, 'label': row['label']};
      }
      case 'storage_add': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        storageRequests.add(request);
        if (storageAddPending) {
          storageAddCompleter ??= Completer<Map<String, Object?>>();
          return storageAddCompleter!.future;
        }
        if (storageWriteRefusal != null) {
          return <String, Object?>{'error': storageWriteRefusal!};
        }
        final String path = '${request['path'] ?? ''}'.trim();
        if (path.isEmpty) return <String, Object?>{'error': 'Не выбрана папка'};
        if (addHint.isNotEmpty) {
          return <String, Object?>{
            'hint': addHint,
            'storage': addStorage ??
                <String, Object?>{'id': 'st_old', 'label': 'Мок старое',
                  'path': path, 'status': 'detached', 'enabled': 0,
                  'available': 0, 'free_bytes': null},
          };
        }
        final Map<String, Object?> created = <String, Object?>{
          'id': 'st_new', 'label': path.split('\\').last, 'path': path,
          'status': 'active', 'enabled': 1, 'available': 1, 'free_bytes': 200000,
        };
        _rows.add(created);
        if (_default.isEmpty) _default = 'st_new';
        return <String, Object?>{'ok': true, 'storage': created,
            'default_storage_id': _default};
      }
      case 'storage_check': {
        storageRequests.add(<String, Object?>{});
        if (storageWriteRefusal != null) {
          return <String, Object?>{'error': storageWriteRefusal!};
        }
        return <String, Object?>{'ok': true, 'busy': checkBusy};
      }
      case 'enqueue':
        final request = arg as Map<String, Object?>;
        enqueueRequests.add(request);
        if (enqueueRefusal != null) {
          return <String, Object?>{'error': enqueueRefusal!};
        }
        return <String, Object?>{
          'queued': queued,
          'storage_id': request['storage_id'],
        };
      case 'add_start': {
        // Форма app/api/add.py:add_start: {url, mode, storage_id, account_id}
        // (auto - карточка каталога); гейт 18+ - adult_confirm, пока adultOk
        // пуст (текст сервера не переписывается).
        final Map<String, Object?> request =
            arg is Map<String, Object?> ? arg : <String, Object?>{};
        addRequests.add(<String, Object?>{'name': name, 'request': request});
        if (addStartRefusal != null) {
          return <String, Object?>{'error': addStartRefusal!};
        }
        if (adultConfirm && adultOk.isEmpty) {
          return <String, Object?>{
            'adult_confirm': true, 'error': kAddAdultGateText,
          };
        }
        final String url = '${request['url'] ?? ''}'.trim();
        if (url.isEmpty) {
          // Тот же текст сервера (app/api/add.py:41).
          return <String, Object?>{
            'error': 'Вставьте ссылку на плейлист, канал или видео',
          };
        }
        addFlowState = <String, Object?>{
          'phase': 'fetching',
          'mode': request['mode'] ?? 'partial',
          'storage_id': request['storage_id'],
          'account_id': request['account_id'],
          'url': url,
          'auto': request['auto'] == true,
          'fetch': <String, Object?>{'got': 0, 'total': 0},
          'plan': null,
          'stages': <Object?>[],
          'result': null,
          'error': null,
          'error_kind': null,
        };
        return <String, Object?>{'ok': true};
      }
      case 'add_confirm': {
        // Форма app/api/add.py:add_confirm: {mode, storage_id, account_id};
        // план не готов - отказ сервера.
        final Map<String, Object?> request =
            arg is Map<String, Object?> ? arg : <String, Object?>{};
        addRequests.add(<String, Object?>{'name': name, 'request': request});
        if (addConfirmRefusal != null) {
          return <String, Object?>{'error': addConfirmRefusal!};
        }
        if (addFlowState?['phase'] != 'confirm') {
          return <String, Object?>{
            'error': 'План не готов - нажмите «Индексировать»',
          };
        }
        addFlowState = <String, Object?>{
          ...?addFlowState,
          'phase': 'committing',
          'stages': <Map<String, Object?>>[
            for (final (String id, String title) in <(String, String)>[
              ('playlist', 'Плейлист'), ('channels', 'Авторы'),
              ('videos', 'Видео'), ('links', 'Связи'),
            ])
              <String, Object?>{
                'id': id, 'title': title, 'state': 'wait',
                'current': 0, 'total': 0,
              },
          ],
        };
        return <String, Object?>{'ok': true};
      }
      case 'add_close': {
        // Форма app/api/add.py:add_close: без аргумента; фаза возвращается,
        // а снимок сбрасывается в idle (running-фазы воркер заканчивает сам).
        addRequests.add(<String, Object?>{'name': name, 'request': arg});
        final Object? phase = addFlowState?['phase'];
        addFlowState = <String, Object?>{
          'phase': 'idle',
          'mode': addFlowState?['mode'] ?? 'partial',
          'url': '', 'fetch': null, 'plan': null, 'stages': <Object?>[],
          'result': null, 'error': null,
        };
        return <String, Object?>{
          'ok': true,
          'phase': phase == 'fetching' || phase == 'committing'
              ? phase
              : 'idle',
        };
      }
      case 'start_scan': {
        // Форма app/api/scan.py:start_scan: без аргумента, занято - отказ.
        scanRequests.add(name);
        if (scanRefusal != null) {
          return <String, Object?>{'error': scanRefusal!};
        }
        if (scanState?['running'] == true) {
          return <String, Object?>{'error': 'Переиндексация уже идёт'};
        }
        scanState = <String, Object?>{
          'running': true, 'done': 0, 'total': 0, 'path': '',
        };
        return <String, Object?>{'ok': true};
      }
      case 'stop_scan': {
        // Форма app/api/scan.py:stop_scan: без аргумента; работы нет -
        // {ok: false} без выдуманного текста.
        scanRequests.add(name);
        if (scanRefusal != null) {
          return <String, Object?>{'error': scanRefusal!};
        }
        final bool running = scanState?['running'] == true;
        if (running) {
          scanState = <String, Object?>{
            ...?scanState,
            'running': false,
            'summary': 'Остановлено: скан 0 файлов',
          };
        }
        return <String, Object?>{'ok': running};
      }
      // Операции с диском (W6): формы ответов app/api/transfer.py,
      // app/api/verify.py и app/gui.py:dedupe_resolve. Живые снимки правятся
      // стартом/остановкой, как воркеры сервера; каждое тело пишется в
      // diskRequests - тест сверяет проводку с каноном.
      case 'repack_preview': {
        diskRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (repackPreviewRefusal != null) {
          return <String, Object?>{'error': repackPreviewRefusal!};
        }
        return repackPreview ??
            <String, Object?>{
              'ok': true, 'template': '%(title)s.%(ext)s', 'selected': 1,
              'count': repackTotal,
              'rename': <Map<String, Object?>>[
                <String, Object?>{
                  'video_id': 0, 'title': 'Клип 0',
                  'from': r'D:\Видео\a.mp4', 'to': r'D:\Видео\Клип 0.mp4',
                },
              ],
              'rename_total': repackTotal, 'unchanged': 1,
              'conflicts': <Object?>[], 'conflict_total': 0,
              'no_meta': <Object?>[], 'no_meta_total': 0,
              'bytes': 1048576,
            };
      }
      case 'repack_start': {
        diskRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (repackRefusal != null) {
          return <String, Object?>{'error': repackRefusal!};
        }
        repackState = <String, Object?>{
          'running': 1, 'done': 0, 'total': repackTotal, 'current': '',
          'summary': null, 'error': null, 'errors': <Object?>[],
        };
        return <String, Object?>{'ok': true, 'count': repackTotal,
          'conflict_total': 0, 'no_meta_total': 0};
      }
      case 'repack_stop': {
        diskRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (repackRefusal != null) {
          return <String, Object?>{'error': repackRefusal!};
        }
        final bool running = repackState?['running'] == true ||
            repackState?['running'] == 1;
        if (running) {
          repackState = <String, Object?>{
            ...?repackState,
            'running': 0,
            'summary': 'Остановлено: переупаковка',
          };
        }
        return <String, Object?>{'ok': running};
      }
      case 'migrate_preview': {
        diskRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (migratePreviewRefusal != null) {
          return <String, Object?>{'error': migratePreviewRefusal!};
        }
        return migratePreview ??
            <String, Object?>{
              'ok': true, 'count': migrateTotal, 'bytes': 1048576,
              'conflicts': <Object?>[], 'conflict_total': 0, 'already': 0,
              'missing': <Object?>[], 'missing_total': 0, 'same_storage': 0,
              'target': <String, Object?>{
                'id': 'main', 'label': 'Основное', 'path': r'D:\Видео',
              },
            };
      }
      case 'migrate_start': {
        diskRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (migrateRefusal != null) {
          return <String, Object?>{'error': migrateRefusal!};
        }
        migrateState = <String, Object?>{
          'running': 1, 'done': 0, 'total': migrateTotal, 'bytes_done': 0,
          'bytes_total': 1048576, 'current': '', 'summary': null,
          'errors': <Object?>[],
        };
        return <String, Object?>{'ok': true, 'count': migrateTotal,
          'bytes': 1048576, 'conflict_total': 0};
      }
      case 'migrate_stop': {
        diskRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (migrateRefusal != null) {
          return <String, Object?>{'error': migrateRefusal!};
        }
        final bool running = migrateState?['running'] == true ||
            migrateState?['running'] == 1;
        if (running) {
          migrateState = <String, Object?>{
            ...?migrateState,
            'running': 0,
            'summary': 'Остановлено: перенос',
          };
        }
        return <String, Object?>{'ok': running};
      }
      case 'verify_start': {
        diskRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (verifyRefusal != null) {
          return <String, Object?>{'error': verifyRefusal!};
        }
        verifyState = <String, Object?>{
          'running': 1, 'done': 0, 'total': 3, 'current': '', 'checked': 0,
          'filled': 0, 'broken': <Object?>[], 'broken_total': 0,
          'missing': <Object?>[], 'missing_total': 0, 'summary': null,
          'error': null,
        };
        return <String, Object?>{'ok': true};
      }
      case 'verify_stop': {
        diskRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (verifyRefusal != null) {
          return <String, Object?>{'error': verifyRefusal!};
        }
        final bool running = verifyState?['running'] == true ||
            verifyState?['running'] == 1;
        if (running) {
          verifyState = <String, Object?>{
            ...?verifyState,
            'running': 0,
            'summary': 'Остановлено: Проверено 0 из 0 · битых 0 · '
                'без хеша 0 · нет файла 0',
          };
        }
        return <String, Object?>{'ok': running};
      }
      case 'repair_broken': {
        diskRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (repairRefusal != null) {
          return <String, Object?>{'error': repairRefusal!};
        }
        final int broken =
            (verifyState?['broken'] as List? ?? const <Object?>[]).length;
        if (broken == 0) {
          return <String, Object?>{'error': 'Ремонтировать нечего'};
        }
        return <String, Object?>{'queued': repairQueued};
      }
      case 'duplicates': {
        diskRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (duplicatesRefusal != null) {
          return <String, Object?>{'error': duplicatesRefusal!};
        }
        return duplicatesState ??
            <String, Object?>{
              'groups': <Object?>[], 'count': 0, 'files': 0,
            };
      }
      case 'dedupe_resolve': {
        diskRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (dedupeRefusal != null) {
          return <String, Object?>{'error': dedupeRefusal!};
        }
        final Map<String, Object?> request = arg is Map
            ? Map<String, Object?>.from(arg)
            : <String, Object?>{};
        final Object? keepPath = request['keep_path'];
        return <String, Object?>{
          'kept': keepPath is String ? keepPath : dedupeKept,
          'title': 'Клип',
          'removed': <Object?>[],
          'errors': <Object?>[],
        };
      }
      case 'queue_start': {
        // Форма app/api/queue_sync.py:queue_start -> DownloadWorker.start:
        // ok/queued (или error «Очередь пуста»); мок переводит снимок в
        // running, как воркер, - тест видит смену кнопок из poll.
        queueRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (queueRefusal != null) {
          return <String, Object?>{'error': queueRefusal!};
        }
        _dl = <String, Object?>{...?_dl, 'running': true};
        return <String, Object?>{
          'ok': true,
          'queued': queueRows
              .where((Map<String, Object?> row) => row['status'] == 'queued')
              .length,
        };
      }
      case 'queue_stop': {
        queueRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (queueRefusal != null) {
          return <String, Object?>{'error': queueRefusal!};
        }
        _dl = <String, Object?>{...?_dl, 'running': false, 'current': null};
        return <String, Object?>{'ok': true, 'stopping': false};
      }
      case 'queue_retry': {
        // Форма app/api/queue_sync.py:queue_retry: attempt_chain из тела
        // (bool), ответ {ok, retried, attempt_chain} - флаг возвращается
        // из того же запроса, как у бэкенда.
        final Map<String, Object?> request =
            arg is Map<String, Object?> ? arg : const <String, Object?>{};
        queueRequests.add(<String, Object?>{'name': name, 'request': request});
        if (queueRefusal != null) {
          return <String, Object?>{'error': queueRefusal!};
        }
        final int retried = queueRetried ??
            queueRows
                .where((Map<String, Object?> row) => row['status'] == 'failed')
                .length;
        return <String, Object?>{
          'ok': true, 'retried': retried,
          'attempt_chain': request['attempt_chain'] == true,
        };
      }
      case 'sync_start': {
        // Форма app/api/queue_sync.py:sync_start: без аргумента - все
        // источники и второй этап метаданных, {source_id} - один источник.
        syncRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (syncRefusal != null) {
          return <String, Object?>{'error': syncRefusal!};
        }
        final Map<String, Object?> request = arg is Map
            ? Map<String, Object?>.from(arg)
            : const <String, Object?>{};
        final Object? sourceId = request['source_id'];
        final List<Map<String, Object?>> list = sourceId == null
            ? sourceRows
            : sourceRows
                .where((Map<String, Object?> s) => s['id'] == sourceId)
                .toList();
        if (list.isEmpty) {
          return <String, Object?>{
            'error': sourceId == null
                ? 'Нет источников для синхронизации'
                : 'Источник не найден',
          };
        }
        if (_syncRunning()) {
          return <String, Object?>{'error': 'Синхронизация уже идёт'};
        }
        _sync = <String, Object?>{
          'running': true, 'index': 0, 'total': list.length, 'current': null,
          'fetch': null, 'stage': null,
          'results': <Map<String, Object?>>[],
          'new_total': 0, 'queued': 0, 'error': null,
          'meta_active': false, 'meta': null,
        };
        return <String, Object?>{
          'ok': true, 'sources': list.length, 'meta_after': sourceId == null,
        };
      }
      case 'sync_stop': {
        // Форма app/api/queue_sync.py:sync_stop: {ok: true} если шло,
        // {ok: false} в простое - без выдуманного текста.
        syncRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (syncRefusal != null) {
          return <String, Object?>{'error': syncRefusal!};
        }
        final bool running = _syncRunning();
        if (running) {
          _sync = <String, Object?>{...?_sync, 'running': false,
              'current': null};
        }
        return <String, Object?>{'ok': running};
      }
      case 'serve_state':
        serveRequests.add(<String, Object?>{});
        if (serveStateRefusal != null) {
          return <String, Object?>{'error': serveStateRefusal!};
        }
        final Map<String, Object?>? snapshot = _state;
        return snapshot ??
            <String, Object?>{'error': 'мок: serve_state не подменён в тесте'};
      case 'serve_pair_begin':
        serveRequests.add(arg as Map<String, Object?>);
        if (pairBeginRefusal != null) {
          return <String, Object?>{'error': pairBeginRefusal!};
        }
        return pairBegin ??
            <String, Object?>{'error': 'мок: serve_pair_begin не подменён в тесте'};
      case 'serve_consent_accept':
        serveRequests.add(arg as Map<String, Object?>);
        if (consentRefusal != null) {
          return <String, Object?>{'error': consentRefusal!};
        }
        final Map<String, Object?> consent = consentResult ??
            <String, Object?>{'error': 'мок: serve_consent_accept не подменён в тесте'};
        // app/gui.py возвращает свежий снимок в `serve`: он и есть состояние
        // после записи, и следующий serve_state читает те же поля.
        final Object? served = consent['serve'];
        if (served is Map<String, Object?>) _state = served;
        return consent;
      case 'serve_token_revoke':
        serveRequests.add(arg as Map<String, Object?>);
        if (revokeRefusal != null) {
          return <String, Object?>{'error': revokeRefusal!};
        }
        final Map<String, Object?> revoked = revokeResult ??
            <String, Object?>{'error': 'мок: serve_token_revoke не подменён в тесте'};
        // Реестр после отзыва пустеет (app/gui.py: {revoked, tokens, count});
        // перечитывание состояния обязано увидеть этот список, иначе карточка
        // зависла бы на отозванном ключе.
        final Object? tokens = revoked['tokens'];
        if (tokens is List) {
          _state = <String, Object?>{
            ...?_state,
            'tokens': tokens,
            'count': revoked['count'] ?? tokens.length,
          };
        }
        return revoked;
      case 'collections_list':
        if (collectionsRefusal != null) {
          return <String, Object?>{'error': collectionsRefusal!};
        }
        return <String, Object?>{'ok': true, 'collections': _collections};
      case 'libraries_list':
        // Форма app/api/libraries.py: {ok, libraries} (строки repo.libraries_list);
        // отказ - текст в error, librariesUnread - ответ без поля (§8).
        if (librariesRefusal != null) {
          return <String, Object?>{'error': librariesRefusal!};
        }
        if (librariesUnread) return <String, Object?>{'ok': true};
        return <String, Object?>{'ok': true, 'libraries': _libraries};
      case 'platforms_list':
        // Форма app/api/catalog.py: {ok, platforms} (реестр площадок);
        // отказ назван текстом, ответ без поля - непрочитанным (§8).
        if (platformsRefusal != null) {
          return <String, Object?>{'error': platformsRefusal!};
        }
        if (platformsUnread) return <String, Object?>{'ok': true};
        return <String, Object?>{'ok': true, 'platforms': platformRows};
      case 'tags_popular':
        // Форма app/api/library.py: {ok, tags} (repo.tags_popular:
        // slug/name/platform/n); аргумент пишется - тест сверяет platform и
        // limit. Отказ - текстом сервера.
        tagsRequests.add(arg);
        if (tagsRefusal != null) {
          return <String, Object?>{'error': tagsRefusal!};
        }
        final Map<String, Object?> request =
            arg is Map<String, Object?> ? arg : const <String, Object?>{};
        final Object? platform = request['platform'];
        final int limit = request['limit'] is num
            ? (request['limit'] as num).toInt()
            : 40;
        final List<Map<String, Object?>> filtered = <Map<String, Object?>>[
          for (final Map<String, Object?> tag in tagRows)
            if (platform is! String ||
                platform.isEmpty ||
                tag['platform'] == null ||
                tag['platform'] == platform)
              tag,
        ];
        return <String, Object?>{
          'ok': true,
          'tags': filtered.take(limit).toList(),
        };
      case 'site_catalog': {
        // Форма app/api/catalog.py:site_catalog: запрос пишется; отказ -
        // текстом в error (вид в kind), взрослый гейт - need_adult,
        // идущий прогон - running (ход читает site_catalog_status).
        final Map<String, Object?> request =
            arg is Map<String, Object?> ? arg : const <String, Object?>{};
        catalogRequests.add(<String, Object?>{'name': name, 'request': request});
        if (catalogSiteRefusal != null) {
          return <String, Object?>{
            'error': catalogSiteRefusal!,
            if (catalogSiteKind != null) 'kind': catalogSiteKind,
          };
        }
        if (catalogNeedAdult) {
          return <String, Object?>{
            'error': 'Нужно подтверждение 18+ (возрастной гейт)',
            'need_adult': true,
          };
        }
        if (catalogRunning) {
          return <String, Object?>{
            'ok': true, 'running': true,
            'platform': request['platform'], 'mode': request['mode'],
            'query': request['query'], 'page': request['page'],
          };
        }
        return <String, Object?>{
          'ok': true, 'done': true, 'items': catalogItems,
          'has_more': false, 'end': true, 'partial': false, 'pages': 1,
          'next_page': 1, 'max_pages': 8,
          'progress': <String, Object?>{
            'done': 1, 'total': 1, 'cards': catalogItems.length,
          },
        };
      }
      case 'site_catalog_status': {
        catalogRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (_catalogStatuses.isEmpty) {
          return <String, Object?>{
            'ok': true, 'running': false,
            'error': 'мок: каталог не подменён в тесте', 'kind': 'empty',
          };
        }
        // Последний ответ повторяется: «идёт» без завершения и финальный
        // снимок одинаково читаются из одного списка.
        return _catalogStatuses.length > 1
            ? _catalogStatuses.removeAt(0)
            : _catalogStatuses.first;
      }
      case 'site_catalog_channels':
        catalogRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (catalogChannelsRefusal != null) {
          return <String, Object?>{'error': catalogChannelsRefusal!};
        }
        return <String, Object?>{'ok': true, 'channels': catalogChannels};
      case 'site_catalog_cancel':
        catalogRequests.add(<String, Object?>{'name': name, 'request': arg});
        catalogCancelCalls += 1;
        if (catalogCancelRefusal != null) {
          return <String, Object?>{'error': catalogCancelRefusal!};
        }
        return <String, Object?>{'ok': true};
      case 'library_preview': {
        // Форма app/api/libraries.py: {ok, total, by_media_type, ...} или
        // {ok:false, error} компилятора. Тело запроса пишется целиком -
        // тест сверяет собранную спецификацию.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        previewRequests.add(request);
        if (previewRefusal != null) {
          return <String, Object?>{'ok': false, 'error': previewRefusal!};
        }
        // null у previewTotal - ответ без счётчика: клиент обязан назвать
        // его непрочитанным, а не показать ноль (§8).
        return <String, Object?>{
          'ok': true,
          if (previewTotal != null) 'total': previewTotal,
          'by_media_type': <String, Object?>{},
          'by_platform': <String, Object?>{},
          'by_status': <String, Object?>{},
          'samples': <Object?>[],
        };
      }
      case 'library_create': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        libraryRequests.add(<String, Object?>{'name': name, 'request': request});
        if (libraryRefusal != null) {
          return <String, Object?>{'error': libraryRefusal!};
        }
        final String title = '${request['name'] ?? ''}'.trim();
        if (title.isEmpty) {
          // Тот же отказ repo._library_name, что у сервера.
          return <String, Object?>{'error': 'медиатеке нужно имя'};
        }
        if (_libraries.any((Map<String, Object?> l) => l['name'] == title)) {
          return <String, Object?>{'error': 'медиатека «$title» уже есть'};
        }
        final int id = _nextLibraryId();
        _libraries.add(<String, Object?>{
          'id': id, 'name': title, 'preset': 'mixed',
          'filter': request['filter'], 'sort': null, 'position': id,
          'total': 0,
        });
        return <String, Object?>{'ok': true, 'id': id};
      }
      case 'library_edit': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        libraryRequests.add(<String, Object?>{'name': name, 'request': request});
        if (libraryRefusal != null) {
          return <String, Object?>{'error': libraryRefusal!};
        }
        final int id = request['id'] is num ? (request['id'] as num).toInt() : 0;
        Map<String, Object?>? row;
        for (final Map<String, Object?> item in _libraries) {
          if ((item['id'] as num?)?.toInt() == id) row = item;
        }
        if (row == null) {
          return <String, Object?>{'error': 'медиатека $id не найдена'};
        }
        final String title = '${request['name'] ?? ''}'.trim();
        if (title.isEmpty) {
          return <String, Object?>{'error': 'медиатеке нужно имя'};
        }
        row['name'] = title;
        if (request.containsKey('filter')) row['filter'] = request['filter'];
        return <String, Object?>{'ok': true};
      }
      case 'library_delete': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        libraryRequests.add(<String, Object?>{'name': name, 'request': request});
        if (libraryRefusal != null) {
          return <String, Object?>{'error': libraryRefusal!};
        }
        // Тот же отказ app/api/libraries.py без явной галки.
        if (request['confirm'] != true) {
          return <String, Object?>{
            'error': 'Нужно явное подтверждение удаления медиатеки'};
        }
        final int id = request['id'] is num ? (request['id'] as num).toInt() : 0;
        final int before = _libraries.length;
        _libraries.removeWhere(
            (Map<String, Object?> l) => (l['id'] as num?)?.toInt() == id);
        if (_libraries.length == before) {
          return <String, Object?>{'error': 'Медиатека не найдена'};
        }
        return <String, Object?>{'ok': true};
      }
      case 'collection_create': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        collectionRequests.add(
            <String, Object?>{'name': name, 'request': request});
        if (collectionRefusal != null) {
          return <String, Object?>{'error': collectionRefusal!};
        }
        final String title = '${request['name'] ?? ''}'.trim();
        if (title.isEmpty) {
          return <String, Object?>{'error': 'коллекции нужно имя'};
        }
        if (_collections.any((Map<String, Object?> c) => c['name'] == title)) {
          return <String, Object?>{'error': 'коллекция «$title» уже есть'};
        }
        final int id = _nextCollectionId();
        _collections.add(collection('$id', title, total: 0));
        return <String, Object?>{'ok': true, 'id': id};
      }
      case 'collection_rename': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        collectionRequests.add(
            <String, Object?>{'name': name, 'request': request});
        if (collectionRefusal != null) {
          return <String, Object?>{'error': collectionRefusal!};
        }
        final int id =
            request['id'] is num ? (request['id'] as num).toInt() : 0;
        final String title = '${request['name'] ?? ''}'.trim();
        if (title.isEmpty) {
          return <String, Object?>{'error': 'коллекции нужно имя'};
        }
        final Map<String, Object?>? row = _collectionById(id);
        if (row == null) return <String, Object?>{'error': 'Коллекция не найдена'};
        row['name'] = title;
        return <String, Object?>{'ok': true};
      }
      case 'collection_delete': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        collectionRequests.add(
            <String, Object?>{'name': name, 'request': request});
        if (collectionRefusal != null) {
          return <String, Object?>{'error': collectionRefusal!};
        }
        final int id =
            request['id'] is num ? (request['id'] as num).toInt() : 0;
        _collections.removeWhere(
            (Map<String, Object?> c) => (c['id'] as num?)?.toInt() == id);
        return <String, Object?>{'ok': true};
      }
      case 'collection_edit': {
        final Map<String, Object?> request = arg as Map<String, Object?>;
        collectionRequests.add(
            <String, Object?>{'name': name, 'request': request});
        if (collectionRefusal != null) {
          return <String, Object?>{'error': collectionRefusal!};
        }
        final int id =
            request['id'] is num ? (request['id'] as num).toInt() : 0;
        final Map<String, Object?>? row = _collectionById(id);
        if (row == null) return <String, Object?>{'error': 'Коллекция не найдена'};
        final Object? group = request['add_group'];
        int added;
        int? groupTotal;
        if (group is Map) {
          // add_group: id разрешает «сервер» - мок считает по всем страницам
          // или берёт названный groupIds (загруженная страница может быть
          // уже группы; окно её состав не угадывает).
          final List<int> resolved = groupIds ?? _resolveGroup(group);
          added = resolved.length;
          groupTotal = resolved.length;
        } else {
          added = (request['add'] as List? ?? const <Object?>[]).length;
        }
        final int removed =
            (request['remove'] as List? ?? const <Object?>[]).length;
        row['total'] = ((row['total'] as num?)?.toInt() ?? 0) + added - removed;
        return <String, Object?>{
          'ok': true, 'added': added, 'removed': removed,
          'group_total': ?groupTotal,
        };
      }
      case 'save_fields':
        // Ответ тот же, что app/gui.py:3169-3213: {"ok","updated"}.
        final request = arg as Map<String, Object?>;
        bulkRequests.add(<String, Object?>{'name': name, 'request': request});
        if (bulkRefusal != null) return <String, Object?>{'error': bulkRefusal!};
        final count = _groupSize(request);
        return <String, Object?>{
          'ok': true,
          'updated': bulkUpdated ?? count,
          'gone': bulkGone,
        };
      case 'bulk_download':
        // Форма ответа app/gui.py:825-826: ok/total + сводка queued/skipped/
        // reasons + storage_id.
        final request = arg as Map<String, Object?>;
        final gate = _bulkGate(name, request);
        if (gate != null) return gate;
        final count = _groupSize(request);
        return <String, Object?>{
          'ok': true,
          'total': count,
          'queued': bulkQueued ?? count - bulkSkipped,
          'skipped': bulkSkipped,
          'reasons': bulkReasons,
          'storage_id': request['storage_id'],
        };
      case 'bulk_tags':
        // app/gui.py:855: ok/total + updated/gone.
        final request = arg as Map<String, Object?>;
        final gate = _bulkGate(name, request);
        if (gate != null) return gate;
        final count = _groupSize(request);
        return <String, Object?>{
          'ok': true,
          'total': count,
          'updated': bulkUpdated ?? count,
          'gone': bulkGone,
        };
      case 'bulk_rating':
        // app/gui.py:884: ok/total/rating + updated/gone.
        final request = arg as Map<String, Object?>;
        final gate = _bulkGate(name, request);
        if (gate != null) return gate;
        final count = _groupSize(request);
        return <String, Object?>{
          'ok': true,
          'total': count,
          'rating': request['rating'],
          'updated': bulkUpdated ?? count,
          'gone': bulkGone,
        };
      case 'bulk_collection':
        // app/gui.py:898-906: отказ по действию, по отсутствующей и по
        // несуществующей папке - тексты сервера, клиент их не выдумывает.
        final request = arg as Map<String, Object?>;
        final gate = _bulkGate(name, request);
        if (gate != null) return gate;
        final action = request['action'];
        if (action != 'add' && action != 'remove') {
          return <String, Object?>{'error': 'Нужно действие: add или remove'};
        }
        final cid = request['collection_id'] is num
            ? (request['collection_id'] as num).toInt() : 0;
        if (cid == 0) return <String, Object?>{'error': 'Не указана коллекция'};
        if (!_collections.any((c) => (c['id'] as num).toInt() == cid)) {
          return <String, Object?>{'error': 'Коллекция не найдена'};
        }
        final count = _groupSize(request);
        return <String, Object?>{
          'ok': true,
          'total': count,
          'action': action,
          'collection_id': cid,
          'collection_name': bulkCollectionName,
          'added': bulkAdded ?? count,
          'removed': bulkRemoved ?? count,
          'gone': bulkGone,
        };
      case 'bulk_remove_rows':
        // Отказ бэка без явной галки - тот же путь app/gui.py:931-932:
        // UI без подтверждения не отправляет цель, но проводка записана и
        // отказ назван текстом сервера (клиент не угадывает причину).
        final request = arg as Map<String, Object?>;
        bulkRequests.add(<String, Object?>{'name': name, 'request': request});
        if (request['confirm'] != true) {
          return <String, Object?>{'error': kConfirmRefusalText};
        }
        if (adultConfirm) {
          return <String, Object?>{'adult_confirm': true, 'error': kAdultGateText};
        }
        if (bulkRefusal != null) return <String, Object?>{'error': bulkRefusal!};
        final count = _groupSize(request);
        return <String, Object?>{
          'ok': true,
          'total': count,
          'files_kept': true,
          'removed': bulkRemovedRows ?? count,
          'gone': bulkGone,
        };
      case 'get_thumbs':
        // Форма ответа app/gui.py:3214-3241: {"thumbs": {id: data-URI}};
        // сверх лимита бэкенд отказывает своим текстом (3232-3234), битые и
        // пропавшие файлы молча не попадают в ответ - заглушка называется
        // подписью канона, а не выдуманным текстом.
        final request = arg as Map<String, Object?>;
        final List<int> ids = (request['ids'] as List? ?? const <Object?>[])
            .map((Object? v) => v is num ? v.toInt() : 0).toList();
        thumbRequests.add(ids);
        if (ids.length > 100) {
          // Тот же текст лимита бэкенда (app/gui.py:3233-3234).
          return <String, Object?>{'error': 'слишком много id за раз: '
              '${ids.length} (максимум 100)'};
        }
        if (thumbsRefusal != null) return <String, Object?>{'error': thumbsRefusal!};
        if (thumbPending) {
          // Мок «ответ ещё не пришёл»: батч висит, плитка остаётся в
          // ожидании (канон img без src - пустая подложка без подписи).
          return Completer<Map<String, Object?>>().future;
        }
        final Map<String, Object?> thumbs = <String, Object?>{};
        for (final int id in ids) {
          final String? uri = thumbUris['$id'];
          if (uri != null) thumbs['$id'] = uri;
        }
        return <String, Object?>{'thumbs': thumbs};
      case 'get_thumb':
        // app/gui.py:3196-3212: {"ok":true,"data":uri} либо {"ok":false,
        // "reason":...} - текст бэкенда, клиент его не выдумывает.
        final request = arg as Map<String, Object?>;
        final int id = request['id'] is num ? (request['id'] as num).toInt() : 0;
        final String? uri = thumbUris['$id'];
        if (uri == null) {
          return <String, Object?>{'ok': false,
            'reason': thumbReason ?? 'обложка не скачана'};
        }
        return <String, Object?>{'ok': true, 'data': uri};
      case 'get_channel_avatar':
        // Контракт с бэкендом: {ok:true, data: data-URI} либо {ok:false,
        // reason} - та же форма, что у get_thumb; отказ транспорта бросается
        // ApiFailure, как у живого клиента.
        final request = arg as Map<String, Object?>;
        final int id = request['channel_id'] is num
            ? (request['channel_id'] as num).toInt() : 0;
        channelAvatarRequests.add(id);
        if (channelAvatarRefusal != null) {
          throw ApiFailure('get_channel_avatar', channelAvatarRefusal!);
        }
        final String? uri = channelAvatars['$id'];
        if (uri == null) {
          return <String, Object?>{'ok': false,
            'reason': channelAvatarReason ?? 'аватар не скачан'};
        }
        return <String, Object?>{'ok': true, 'data': uri};
      case 'get_avatar_history':
        // Контракт с бэкендом: {ok:true, items:[{captured_at, source_url,
        // data}]} (новые первыми) либо {ok:false, reason}; отказ транспорта
        // бросается ApiFailure, как у живого клиента.
        final request = arg as Map<String, Object?>;
        final String kind = request['kind'] is String
            ? request['kind'] as String : '';
        final int id =
            request['id'] is num ? (request['id'] as num).toInt() : 0;
        avatarHistoryRequests.add(<String, Object?>{'kind': kind, 'id': id});
        if (avatarHistoryRefusal != null) {
          throw ApiFailure('get_avatar_history', avatarHistoryRefusal!);
        }
        final List<Map<String, Object?>>? items =
            avatarHistory['$kind:$id'];
        if (items == null) {
          return <String, Object?>{'ok': false,
            'reason': avatarHistoryReason ?? 'история не найдена'};
        }
        return <String, Object?>{'ok': true, 'items': items};
      case 'mesh_fetch_video': {
        // app/api/peers.py:332-377: запрос файлу; ответ ok/title или error.
        final Map<String, Object?> request = arg as Map<String, Object?>;
        meshRequests.add(<String, Object?>{'name': name, 'request': request});
        if (meshRefusal != null) return <String, Object?>{'error': meshRefusal!};
        meshState = <String, Object?>{
          'running': true, 'video_id': request['id'], 'summary': null,
          'error': null,
        };
        return <String, Object?>{'ok': true, 'title': 'Клип 7'};
      }
      case 'mesh_fetch_stop': {
        // app/api/peers.py:379-386: ok:false, если запрос уже не идёт.
        meshRequests.add(<String, Object?>{'name': name, 'request': arg});
        if (meshRefusal != null) return <String, Object?>{'error': meshRefusal!};
        final bool running = meshState?['running'] == true;
        if (running) {
          meshState = <String, Object?>{
            ...?meshState, 'running': false, 'summary': 'Готово: 1 файл',
          };
        }
        return <String, Object?>{'ok': running};
      }
      case 'mesh_reject': {
        // app/api/peers.py:388+: отзыв негодной копии; removed - удалился ли
        // файл (false - хеш в стоп-листе, файл не удалён).
        final Map<String, Object?> request = arg as Map<String, Object?>;
        meshRequests.add(<String, Object?>{'name': name, 'request': request});
        if (meshRefusal != null) return <String, Object?>{'error': meshRefusal!};
        return <String, Object?>{'ok': true, 'removed': true};
      }
      default:
        return <String, Object?>{'error': 'цель не подменена в тесте: $name'};
    }
  }
}

/// Строка списка - форма `list_videos` (app/repo.py SELECT ...): ячейки
/// грида читают size (сумма целых дорожек video), счётчики площадки на
/// момент синка, даты iso, теги площадки и отметку «просмотрено».
Map<String, Object?> row(int id, {
  String status = 'known',
  String label = 'в индексе',
  Object? size = 1048576,
  Object? viewCount = 1234,
  Object? likeCount = 5,
  Object? commentCount = 2,
  String? uploadedAt = '2026-10-25T10:00:00+00:00',
  String? syncedAt = '2026-10-26T08:12:00',
  List<String> platformTags = const <String>['lofi', 'live'],
  Object userRating = 0,
  String? watchedAt,
  String mediaKind = 'video',
  String? mediaLabel,
  bool? hasThumb,
  String? artist,
  String? album,
  String? track,
}) =>
    <String, Object?>{
      'id': id,
      'title': 'Клип $id',
      'status': status,
      'status_label': label,
      'channel': 'Канал ${id % 3}',
      'duration_s': 125 + id,
      'media_kind': mediaKind,
      'media_label': mediaLabel ?? (mediaKind == 'audio' ? 'аудио' : 'видео'),
      'user_rating': userRating,
      // Отметка «обложка есть» - тот же источник, что app/repo.py:1453
      // (`row["has_thumb"] = row["id"] in thumbs`); по умолчанию чередование
      // из прежних фиктур шага 3 оставлено как есть.
      'has_thumb': hasThumb ?? (id % 2 == 0),
      'uploaded_at': uploadedAt,
      'size': size,
      'view_count': viewCount,
      'like_count': likeCount,
      'comment_count': commentCount,
      'synced_at': syncedAt,
      'platform_tags': platformTags,
      'watched_at': watchedAt,
      // Музыкальные метки строки - те же ключи, что app/repo.py:
      // AUDIO_TAG_KEYS из format_json основного файла (null - метки нет).
      'artist': artist,
      'album': album,
      'track': track,
    };

/// Папка из `collections_list` (app/repo.py: collection_list SELECT id, name,
/// created_at, COUNT(... ) AS total).
Map<String, Object?> collection(String id, String name, {int total = 7}) =>
    <String, Object?>{
      'id': int.parse(id),
      'name': name,
      'created_at': '2026-10-20T07:00:00',
      'total': total,
    };

/// Подмена открывателя: пишет точный адрес/путь, который собрал клиент, и
/// может назвать отказ (браузер, проводник или плеер не запустился) - тест
/// сверяет адрес и текст причины, а не «по ощущению».
class FakeOpener implements UrlOpener {
  FakeOpener({this.failure,
      this.logPath = r'C:\Users\A\AppData\Local\Omnistash\omnistash.log'});

  /// Текст отказа, который возвращает каждая цель (null - цель выполнена).
  final String? failure;

  /// Путь журнала, который называет open_log (канон ответа {ok, path}):
  /// null - подмена не знает пути, и успех не называет файл.
  final String? logPath;

  final List<String> opened = <String>[];
  final List<String> folders = <String>[];
  final List<String> files = <String>[];

  /// Сколько раз позвали open_log.
  int logOpens = 0;

  @override
  Future<String?> open(String url) async {
    opened.add(url);
    return failure;
  }

  @override
  Future<String?> openFolder(String path) async {
    folders.add(path);
    return failure;
  }

  @override
  Future<String?> openFile(String path) async {
    files.add(path);
    return failure;
  }

  @override
  Future<LogOpen> openLog() async {
    logOpens += 1;
    return (path: logPath, failure: failure);
  }
}

/// Строка хранилища из `storages_list` (app/gui.py: all_storages): id,
/// подпись, активность, включённость, доступность носителя.
Map<String, Object?> storage(String id, {
  String label = 'Основное',
  bool active = true,
  bool enabled = true,
  bool available = true,
}) =>
    <String, Object?>{
      'id': id,
      'label': label,
      'status': active ? 'active' : 'detached',
      'enabled': enabled,
      'available': available,
    };

/// Строка poll-поля `sources` - форма `repo.sources`: id, title, kind,
/// kind_label, sync_mode, remote_id, storage_label, account_label и счётчики.
Map<String, Object?> source(int id, {
  String title = 'Плейлист',
  String kind = 'uploads',
  String? kindLabel,
  String syncMode = 'partial',
  String remoteId = 'UC000',
  String storageLabel = '',
  String accountLabel = '',
  Object? total = 10,
  Object? downloaded = 4,
  Object? pending = 6,
  String? lastSyncedAt = '2026-12-01T10:00:00',
}) =>
    <String, Object?>{
      'id': id,
      'title': title,
      'kind': kind,
      'kind_label': kindLabel ?? (kind == 'uploads' ? 'Канал' : 'Плейлист'),
      'sync_mode': syncMode,
      'remote_id': remoteId,
      'storage_label': storageLabel,
      'account_label': accountLabel,
      'total': total,
      'downloaded': downloaded,
      'pending': pending,
      'last_synced_at': lastSyncedAt,
    };

/// Запись журнала запусков - форма `repo.runs`: kind, даты и разобранный
/// `stats` (json-колонка stats_json).
Map<String, Object?> run(int id, {
  String kind = 'sync',
  String? startedAt = '2026-12-01T10:00:00',
  String? finishedAt = '2026-12-01T10:02:00',
  Map<String, Object?> stats = const <String, Object?>{'new': 3},
}) =>
    <String, Object?>{
      'id': id,
      'kind': kind,
      'started_at': startedAt,
      'finished_at': finishedAt,
      'stats': stats,
    };

/// Запись реестра аккаунтов из poll-поля `account.accounts`
/// (app/gui.py:536-538 - google_auth.load_registry: id, label, since;
/// значений куков в снимке нет, метки не секреты).
Map<String, Object?> account(String id, {
  String label = 'куки@example.com',
  String since = '2026-11-16T12:00:00',
}) =>
    <String, Object?>{'id': id, 'label': label, 'since': since};

/// Снимок `refresh` из poll (app/gui.py:224-227 и 521): running, done,
/// total, current, errors, summary - сводка после обхода приходит текстом
/// бэкенка, тест не выдумывает её форму.
Map<String, Object?> refreshFixture({
  Object running = 0,
  Object done = 0,
  Object total = 0,
  Object current = '',
  Object errors = 0,
  String? summary,
}) =>
    <String, Object?>{
      'running': running,
      'done': done,
      'total': total,
      'current': current,
      'errors': errors,
      'summary': summary,
    };

/// Устройство реестра доверия для подмены (форма app/gui.py: peer_profile -
/// devices: pubkey, label, status (tofu/verified/revoked), health, path,
/// last_addr, verified_at; отпечаток карточка считает по канону meshFp).
Map<String, Object?> peerDevice(String pubkey, {
  String label = '',
  String status = 'tofu',
  String? health,
  String? path,
  String? lastAddr,
  String? verifiedAt,
}) =>
    <String, Object?>{
      'pubkey': pubkey,
      'label': label,
      'status': status,
      'health': health,
      'path': path,
      'last_addr': lastAddr,
      'verified_at': verifiedAt,
    };

/// Профиль участников для подмены (форма app/gui.py: peer_profile: pubkey,
/// fingerprint, nick, nick_valid, enabled, strict, dht, devices, catalogs,
/// status с ветками nodes/external_ip/hello_rx/nick_last/upnp/mdns).
Map<String, Object?> peerFixture({
  String nick = 'мок ник',
  bool enabled = true,
  bool dht = true,
  bool strict = false,
  List<Map<String, Object?>> devices = const <Map<String, Object?>>[],
  Object nodes = 5,
  Object helloRx = 0,
  Object? externalIp = '',
  Object upnp = 'не найден',
  Object accepted = 3,
  Map<String, Object?>? mdns,
}) =>
    <String, Object?>{
      'pubkey': 'ab12cd34e567890a',
      'fingerprint': 'ab12 cd34 e567 890a',
      'nick': nick,
      'nick_valid': true,
      'enabled': enabled,
      'strict': strict,
      'dht': dht,
      'devices': devices,
      'catalogs': const <Map<String, Object?>>[],
      'status': <String, Object?>{
        'dht': dht,
        'nodes': nodes,
        'external_ip': externalIp ?? '',
        'hello_rx': helloRx,
        'nick_last': <String, Object?>{'nick': nick, 'accepted': accepted},
        'upnp': upnp,
        'mdns': mdns ??
            <String, Object?>{'available': true, 'running': false, 'found': 0},
      },
    };

/// Карточка видео - форма `app/repo.py: video_detail`: колонки строки,
/// `files[]` (kind, path, missing, format_json строкой) и `playlists[]`.
Map<String, Object?> videoFixture(
  int id, {
  String status = 'downloaded',
  String label = 'скачано',
  String mediaKind = 'video',
  String? uploadedAt = '2026-10-25T10:00:00+00:00',
  Object? duration = 3720,
  Object? viewCount = 1234567,
  Object? likeCount = 42,
  Object? commentCount = 7,
  String? webpageUrl = 'https://www.youtube.com/watch?v=abc',
  String? origin = 'site',
  List<Map<String, Object?>> files = const <Map<String, Object?>>[],
  List<Map<String, Object?>> playlists = const <Map<String, Object?>>[],
}) =>
    <String, Object?>{
      'id': id,
      'key': 'youtube|UCaaaa|abc',
      'title': 'Клип $id',
      'status': status,
      'status_label': label,
      'media_kind': mediaKind,
      'channel': 'Канал $id',
      'uploaded_at': uploadedAt,
      'duration_s': duration,
      'view_count': viewCount,
      'like_count': likeCount,
      'comment_count': commentCount,
      'synced_at': '2026-10-26T08:12:00',
      'origin': origin,
      'webpage_url': webpageUrl,
      'first_seen_at': '2026-10-20T07:00:00',
      'downloaded_at': status == 'downloaded' ? '2026-10-25T12:00:00' : null,
      'updated_at': '2026-11-01T09:30:00',
      'files': files,
      'playlists': playlists,
      'raw': <String, Object?>{},
    };

/// Файл дорожки как его отдаёт `files` (format_json - строка JSON, не объект:
/// app/repo.py SELECT ... format_json).
Map<String, Object?> videoFile(String path, {
  bool missing = false,
  String? formatJson,
  String kind = 'video',
  int id = 1,
}) =>
    <String, Object?>{
      'id': id,
      'kind': kind,
      'path': path,
      'size': 1048576,
      'hash': 'abc123',
      'mtime': 1760000000,
      'missing': missing,
      'format_json': formatJson,
    };

/// Метки аудио-файла из ffprobe (ключи app/audio.py: meta["probe"], ...).
/// Текст - `jsonEncode`: рантайм бэкенда пишет format_json той же проводкой
/// (app/repo.py хранит строку JSON), тест не выдумывает свой сериализатор.
String audioFormatJson({
  String probe = 'ffprobe',
  Object? duration = 254.3,
  Object? bitrate = 320000,
  Object? sampleRate = 44100,
  Object? channels = 2,
  Object? codec = 'mp3',
  String? artist = 'Меломан',
  String? album = 'Ромашка',
  String? genre = 'Электронная',
  String? date = '2026',
  String? track = '3',
  String? tagsScheme = 'ID3v2',
  String? probeNote,
}) =>
    jsonEncode(<String, Object?>{
      'media': 'audio',
      'format': '.mp3',
      'probe': probe,
      'probe_note': probeNote,
      'duration_s': duration,
      'bitrate_bps': bitrate,
      'sample_rate_hz': sampleRate,
      'channels': channels,
      'codec': codec,
      'artist': artist,
      'album': album,
      'genre': genre,
      'date': date,
      'track': track,
      'tags_scheme': tagsScheme,
    });

/// Снимок add_flow фазы A (fetching) в форме app/api/add.py: адрес и ход
/// выборки got/total; тест подставляет его между кадрами.
Map<String, Object?> addFlowFetching({
  String url = 'https://youtube.com/playlist?list=PL1',
  int got = 3,
  int total = 10,
}) =>
    <String, Object?>{
      'phase': 'fetching', 'mode': 'partial', 'url': url,
      'fetch': <String, Object?>{'got': got, 'total': total},
      'plan': null, 'stages': <Object?>[], 'result': null,
      'error': null, 'error_kind': null,
    };

/// Снимок add_flow фазы B (confirm): план в форме, которую собирает
/// app/api/add.py:_finish_fetch (counts, is_mix, exists, шапка).
Map<String, Object?> addFlowConfirm({
  String title = 'Плейлист мок',
  String channel = 'Канал мок',
  bool exists = false,
  bool isMix = false,
  Map<String, Object?> counts = const <String, Object?>{
    'new_channels': 2, 'known_channels': 1, 'new_videos': 5,
    'known_videos': 3, 'links_to_create': 8, 'links_existing': 2,
    'skipped': 1, 'dupes': 1,
  },
  int itemCount = 10,
}) =>
    <String, Object?>{
      'phase': 'confirm', 'mode': 'partial',
      'url': 'https://youtube.com/playlist?list=PL1',
      'fetch': null,
      'plan': <String, Object?>{
        'counts': counts, 'is_mix': isMix, 'exists': exists,
        'sync_mode': 'partial',
        'url': 'https://youtube.com/playlist?list=PL1',
        'entries_total': itemCount, 'title': title, 'kind': 'playlist',
        'channel': channel, 'item_count': itemCount,
      },
      'stages': <Object?>[], 'result': null, 'error': null,
      'error_kind': null,
    };

/// Снимок add_flow фазы C (committing): стадии STAGES app/gui.py с ходом.
Map<String, Object?> addFlowCommitting({int current = 2, int total = 5}) =>
    <String, Object?>{
      'phase': 'committing', 'mode': 'partial',
      'url': 'https://youtube.com/playlist?list=PL1',
      'fetch': null, 'plan': null,
      'stages': <Map<String, Object?>>[
        <String, Object?>{'id': 'playlist', 'title': 'Плейлист',
          'state': 'done', 'current': 1, 'total': 1},
        <String, Object?>{'id': 'channels', 'title': 'Авторы',
          'state': 'active', 'current': current, 'total': total},
        <String, Object?>{'id': 'videos', 'title': 'Видео',
          'state': 'wait', 'current': 0, 'total': 0},
        <String, Object?>{'id': 'links', 'title': 'Связи',
          'state': 'wait', 'current': 0, 'total': 0},
      ],
      'result': null, 'error': null, 'error_kind': null,
    };

/// Снимок add_flow фазы D (done): итог записи и пикер частичного режима.
Map<String, Object?> addFlowDone({
  String mode = 'partial',
  Map<String, Object?> stats = const <String, Object?>{
    'new_videos': 5, 'known_videos': 3, 'links_to_create': 8, 'removed': 0,
  },
  int queued = 0,
  String storageLabel = '',
  String accountLabel = '',
  List<Map<String, Object?>> picker = const <Map<String, Object?>>[],
  int pickerTotal = 0,
}) =>
    <String, Object?>{
      'phase': 'done', 'mode': mode,
      'url': 'https://youtube.com/playlist?list=PL1', 'fetch': null,
      'plan': null, 'stages': <Object?>[],
      'error': null, 'error_kind': null,
      'result': <String, Object?>{
        'stats': stats, 'mode': mode, 'queued': queued,
        'picker': picker, 'picker_total': pickerTotal,
        'storage_id': null, 'storage_label': storageLabel,
        'account_id': null, 'account_label': accountLabel,
        'title': 'Плейлист мок',
        'url': 'https://youtube.com/playlist?list=PL1',
      },
    };

/// Снимок add_flow фазы отказа: текст сервера и причина (unavailable/
/// blocked/bot/network - app/api/add.py:_finish_fetch).
Map<String, Object?> addFlowError({
  String error = 'Площадка не отдала источник',
  String kind = 'network',
}) =>
    <String, Object?>{
      'phase': 'error', 'mode': 'partial',
      'url': 'https://youtube.com/playlist?list=PL1', 'fetch': null,
      'plan': null, 'stages': <Object?>[], 'result': null,
      'error': error, 'error_kind': kind,
    };

/// Строка пикера фазы D (app/api/add.py: playlist_pending - id/title/key/
/// duration_s).
Map<String, Object?> pickerRow(int id, {String? title, Object? duration = 125}) =>
    <String, Object?>{
      'id': id, 'title': title ?? 'Клип $id', 'key': 'k$id',
      'duration_s': duration,
    };

/// Снимок poll `scan` в форме app/api/scan.py: ход прогона (running) или
/// сводка после него.
Map<String, Object?> scanFixture({
  bool running = false,
  int done = 0,
  int total = 0,
  String path = '',
  String? summary,
}) =>
    <String, Object?>{
      'running': running, 'done': done, 'total': total, 'path': path,
      'summary': ?summary,
    };
