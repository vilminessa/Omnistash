/// Каталог площадки (W6, Ш1.7): карточки `site_catalog`, ход прогона и
/// добавление карточки в библиотеку.
///
/// Канон - `ui_src/app.js:6186-6692` (cat*) и `ui_src/index.html:459-482`;
/// источник состояния - цели `app/api/catalog.py`: `site_catalog` (прогон
/// воркера), `site_catalog_status` (ход: items/progress/stage/pages/
/// error/kind), `site_catalog_channels` (чипсы каналов), `site_catalog_cancel`
/// (отмена сохраняет пришедшие карточки) и `tags_popular` (чипсы площадки в
/// библиотеке панели). Добавление карточки - `add_start {url, auto,
/// storage_id}` (канон catStart), ход добавления читается из poll полем
/// `add_flow` (app/api/core.py).
///
/// Виды отказа не смазываются в один: kind сервера (`blocked`, `empty`,
/// `unsupported` - app/catalog.py: CatalogError; `cancelled` - отмена
/// app/api/catalog.py) называется как есть, неизвестный - тоже (не выдаётся
/// за empty). Текст отказа - серверный; клиент добавляет только подсказку
/// канона для blocked. Непрочитанное не выдаётся за пустое: ответ статуса без
/// items/progress оставляет прежний список и называет поле, а не рисует
/// «карточек нет».
///
/// Права подписываются до запроса (§4): чтение (`site_catalog*`,
/// `tags_popular`, `storages_list`, `poll`) - read; добавление (`add_start`)
/// и подтверждение 18+ (`legal_accept`) - queue (app/http/scopes.py). Отказ
/// сервера показывается его текстом (§8), клиент причин не выдумывает.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'grid_cells.dart' show bigCountOf;
import 'library_view.dart'
    show kPollIntervalMs, kFiltersCollapseGlyph, kFiltersExpandGlyph;
import 'theme.dart';
import 'i18n.dart';
import 'video_card.dart'
    show activeStorages, defaultStorageId, humanDurationOf, shortDateOf;

// -- права и цели (app/http/scopes.py) ---------------------------------------

const String kCatalogReadScope = 'read';
const String kCatalogAddScope = 'queue';

const String kSiteCatalogTarget = 'site_catalog';
const String kSiteCatalogStatusTarget = 'site_catalog_status';
const String kSiteCatalogChannelsTarget = 'site_catalog_channels';
const String kSiteCatalogCancelTarget = 'site_catalog_cancel';
const String kCatalogTagsTarget = 'tags_popular';
const String kCatalogAddTarget = 'add_start';
const String kCatalogStoragesTarget = 'storages_list';
const String kCatalogPollTarget = 'poll';

/// Цели чтения каталога: все под правом read (SCOPE_OF).
const List<String> kCatalogReadTargets = <String>[
  kSiteCatalogTarget,
  kSiteCatalogStatusTarget,
  kSiteCatalogChannelsTarget,
  kSiteCatalogCancelTarget,
  kCatalogTagsTarget,
  kCatalogStoragesTarget,
  kCatalogPollTarget,
];

/// Цели записи каталога: добавление карточки - queue.
const List<String> kCatalogQueueTargets = <String>[
  kCatalogAddTarget,
];

// -- числа канона (сверяет tools/check_flutter_mirror.py) ---------------------

/// Предел страниц прогона - `CAT_MAX_PAGES` (ui_src/app.js:5875).
const int kCatalogMaxPages = 8;

/// Период опроса хода - `setTimeout(..., 300)` в catPoll (app.js:6446).
const int kCatalogPollMs = 300;

/// Задержка поиска - `setTimeout(..., 300)` в bindPh/cat-search
/// (app.js:6892-6895, 6981-6986): ввод не шлёт запрос на каждую букву.
const int kCatalogSearchDebounceMs = 300;

/// Лимит чипсов тегов площадки - `{limit: 40}` phTags (app.js:6095).
const int kCatalogTagsLimit = 40;

// -- режимы и подписи канона -------------------------------------------------

const String kCatalogModeChannels = 'channels';
const String kCatalogModeTrending = 'trending';
const String kCatalogModeSearch = 'search';
const String kCatalogModeTag = 'tag';
const String kCatalogModeChannel = 'channel';

/// Имена режимов - словарь `names` в catCaption (app.js:6311-6312).
const Map<String, String> kCatalogModeNames = <String, String>{
  'channels': 'новое от каналов',
  'trending': 'тренды',
  'search': 'поиск',
  'tag': 'тег',
  'channel': 'загрузки канала',
};

/// Значения селекта режима - `cat-mode` index.html:378-381.
const String kCatalogModeChannelsLabel = 'Новое от каналов';
const String kCatalogModeTrendingLabel = 'Тренды';

/// Сортировка каталога - `cat-sort` index.html:382-386; подписи - словарь
/// `sortNames` catCaption (app.js:6325-6326).
const List<String> kCatalogSorts = <String>[
  'date:desc', 'views:desc', 'title:asc',
];
const Map<String, String> kCatalogSortNames = <String, String>{
  'date': 'по дате', 'views': 'по просмотрам', 'title': 'по названию',
};

// -- виды отказа: канон различает их, а не смазывает в empty ----------------

const String kCatalogKindBlocked = 'blocked';
const String kCatalogKindEmpty = 'empty';
const String kCatalogKindUnsupported = 'unsupported';
const String kCatalogKindCancelled = 'cancelled';

/// Виды, которые называет бэкенд (app/catalog.py: CatalogError и отмена
/// app/api/catalog.py). Неизвестный вид печатается как есть.
const List<String> kCatalogKinds = <String>[
  kCatalogKindBlocked,
  kCatalogKindEmpty,
  kCatalogKindUnsupported,
  kCatalogKindCancelled,
];

const String kCatalogKindUnknownPrefix = 'вид отказа не назван: ';

// -- тексты состояния -------------------------------------------------------

const String kCatalogNotLoaded = 'Каталог не загружен';
const String kCatalogCardsEmpty = 'Карточек на этой странице нет';
const String kCatalogCancelled = 'Загрузка остановлена';

/// Подсказка канона к kind=blocked (catNotice, app.js:6227-6229): сеть не
/// пускает площадку - VPN/прокси или запрос файла у участников сети.
const String kCatalogBlockedHint =
    'Площадка недоступна из вашей сети: поможет VPN/прокси. Если ссылка '
    'известна — вставьте её в «+ Добавить» и запросите файл у участников '
    'сети Omnistash.';

const String kCatalogRetry = 'Повторить';
const String kCatalogSearchButton = 'Поиск по запросу';

/// Непрочитанное названо источником, а не пустотой (§8).
const String kCatalogRightsPending =
    'права не прочитаны - жду ответ /whoami';
const String kCatalogStatusPending =
    'ход каталога не прочитан - жду ответ сервера (site_catalog_status)';
const String kCatalogNoFieldPrefix = 'ответ сервера без поля ';
const String kCatalogItemsNoField =
    'ответ каталога без поля items - список не прочитан';
const String kCatalogProgressNoField =
    'ответ каталога без поля progress - ход не прочитан';

/// Подписи полосы хода (catBar, app.js:6361-6363 и 6430).
const String kCatalogLoading = 'Загрузка каталога…';
const String kCatalogLoadingMore = 'Догружаю страницы…';
const String kCatalogLoadingSort = 'Дозагружаю для сортировки…';
const String kCatalogStageFallback = 'Загрузка…';
const String kCatalogProgressAria = 'Прогресс загрузки карточек каталога';
const String kCatalogProgressOf = ' из ';
const String kCatalogCardsPrefix = ' · карточек ';
const String kCatalogTotalUnknown = 'итог неизвестен';

/// Подпись прогона (catCaption, app.js:6307-6337).
const String kCatalogCaptionDot = ' · ';
const String kCatalogChannelsSuffix = ' каналов';
const String kCatalogCardsSuffix = ' карточек';
const String kCatalogPagesPrefix = 'страниц ';
const String kCatalogPagesOf = ' из ';
const String kCatalogSortPrefix = 'сортировка ';
const String kCatalogSortAll = ' по списку целиком';
const String kCatalogSortLoaded = ' по загруженным';
const String kCatalogPartialChannels = 'не все каналы прочитаны';
const String kCatalogPartialPages = 'лист остановлен';

/// Карточка (catRender, app.js:6616-6655): честные метки вместо выдуманных
/// дат и просмотров.
const String kCatalogDateMissing = 'дата не получена';
const String kCatalogViewsMissing = 'просмотры не получены';
const String kCatalogViewsSuffix = ' просмотров';
const String kCatalogPeoplePrefix = 'исполнители: ';
const String kCatalogMetaDot = ' · ';
const String kCatalogInLibrary = 'В библиотеке';
const String kCatalogUnavailable = 'недоступно на площадке';
const String kCatalogAdding = 'Добавляю…';
const String kCatalogCommitting = 'Записываю…';
const String kCatalogAddLabel = '+ Добавить';

/// Догрузка листа (catRender, app.js:6660-6667).
const String kCatalogMoreBroken = 'Догрузить остановленный лист';
const String kCatalogMoreChannelsBroken = 'Перечитать каналы';
const String kCatalogMoreCapped = 'Загрузить оставшиеся страницы';
const String kCatalogMoreChannels = 'Перечитать каналы заново';

/// Чипсы (catTagsRender/catChannelsRender, app.js:6476-6558).
const String kCatalogChipAll = 'все';
const String kCatalogChipCountOpen = ' (';
const String kCatalogChipCountClose = ')';
const String kCatalogAllChannels = 'все каналы';
const String kCatalogChannelsPending =
    'каналы не прочитаны - жду ответ site_catalog_channels';

/// Заголовки сворачиваемых секций чипсов (M4, аудит UX) и подпись селекта
/// сортировки: канон рисует чипсы полосами подряд, здесь они секции с
/// бейджем числа. Подписи - навигация окна, не тексты состояния сервера.
const String kCatalogChannelsTitle = 'Каналы';
const String kCatalogTagsTitle = 'Теги';
const String kCatalogSortTitle = 'Сортировка';

/// Добавление (catAddItem/catFlowDone/catStart, app.js:6109-6219).
const String kCatalogNoUrl = 'У карточки нет ссылки';
const String kCatalogFailedToast =
    'Это видео недоступно на площадке (удалено, приватное или '
    'geo-ограничение): повтор не поможет';
const String kCatalogAlready = 'Уже в библиотеке';
const String kCatalogAddBusy = 'Добавление уже идёт - дождитесь ответа';
const String kCatalogAddedQueuedPrefix = 'Добавлено, в очереди загрузки ';
const String kCatalogAddedQueuedStoragePrefix = ' → «';
const String kCatalogAddedQueuedStorageSuffix = '»';
const String kCatalogAddedManual =
    'Добавлено: метаданные записаны, качаем по кнопке (режим «Ручная» в '
    'настройках)';
const String kCatalogAddFailed = 'Не получилось';
const String kCatalogAddErrorPrefix = 'Не удалось добавить: ';

/// Взрослый каталог: гейт 18+ остаётся у взрослой вкладки - каталог не
/// принимает согласие молча (§3.7, §3.8).
const String kCatalogAdultNeedsTab =
    'Подтверждение 18+ принимается в диалоге взрослой вкладки';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get catalogViewCardsPrefix => AppI18n.text((l10n) => l10n.uiCatalogViewCardsPrefix, kCatalogCardsPrefix);
  static String get catalogViewProgressOf => AppI18n.text((l10n) => l10n.uiCatalogViewProgressOf, kCatalogProgressOf);
  static String get catalogViewTotalUnknown => AppI18n.text((l10n) => l10n.uiCatalogViewTotalUnknown, kCatalogTotalUnknown);
  static String get catalogViewChannelsSuffix => AppI18n.text((l10n) => l10n.uiCatalogViewChannelsSuffix, kCatalogChannelsSuffix);
  static String get catalogViewCardsSuffix => AppI18n.text((l10n) => l10n.uiCatalogViewCardsSuffix, kCatalogCardsSuffix);
  static String get catalogViewPagesPrefix => AppI18n.text((l10n) => l10n.uiCatalogViewPagesPrefix, kCatalogPagesPrefix);
  static String get catalogViewPagesOf => AppI18n.text((l10n) => l10n.uiCatalogViewPagesOf, kCatalogPagesOf);
  static String get catalogViewSortPrefix => AppI18n.text((l10n) => l10n.uiCatalogViewSortPrefix, kCatalogSortPrefix);
  static String get catalogViewViewsSuffix => AppI18n.text((l10n) => l10n.uiCatalogViewViewsSuffix, kCatalogViewsSuffix);
  static String get catalogViewPeoplePrefix => AppI18n.text((l10n) => l10n.uiCatalogViewPeoplePrefix, kCatalogPeoplePrefix);
  static String get catalogViewAlready => AppI18n.text((l10n) => l10n.uiCatalogViewAlready, kCatalogAlready);
  static String get catalogViewAddedQueuedPrefix => AppI18n.text((l10n) => l10n.uiCatalogViewAddedQueuedPrefix, kCatalogAddedQueuedPrefix);
  static String get catalogViewNoFieldPrefix => AppI18n.text((l10n) => l10n.uiCatalogViewNoFieldPrefix, kCatalogNoFieldPrefix);
  static String get catalogViewAddErrorPrefix => AppI18n.text((l10n) => l10n.uiCatalogViewAddErrorPrefix, kCatalogAddErrorPrefix);
  static String get catalogViewKindUnknownPrefix => AppI18n.text((l10n) => l10n.uiCatalogViewKindUnknownPrefix, kCatalogKindUnknownPrefix);
  static String get catalogViewModeChannelsLabel => AppI18n.text((l10n) => l10n.uiCatalogViewModeChannelsLabel, kCatalogModeChannelsLabel);
  static String get catalogViewModeTrendingLabel => AppI18n.text((l10n) => l10n.uiCatalogViewModeTrendingLabel, kCatalogModeTrendingLabel);
  static String get catalogViewNotLoaded => AppI18n.text((l10n) => l10n.uiCatalogViewNotLoaded, kCatalogNotLoaded);
  static String get catalogViewCardsEmpty => AppI18n.text((l10n) => l10n.uiCatalogViewCardsEmpty, kCatalogCardsEmpty);
  static String get catalogViewCancelled => AppI18n.text((l10n) => l10n.uiCatalogViewCancelled, kCatalogCancelled);
  static String get catalogViewBlockedHint => AppI18n.text((l10n) => l10n.uiCatalogViewBlockedHint, kCatalogBlockedHint);
  static String get catalogViewRetry => AppI18n.text((l10n) => l10n.uiCatalogViewRetry, kCatalogRetry);
  static String get catalogViewSearchButton => AppI18n.text((l10n) => l10n.uiCatalogViewSearchButton, kCatalogSearchButton);
  static String get catalogViewRightsPending => AppI18n.text((l10n) => l10n.uiCatalogViewRightsPending, kCatalogRightsPending);
  static String get catalogViewStatusPending => AppI18n.text((l10n) => l10n.uiCatalogViewStatusPending, kCatalogStatusPending);
  static String get catalogViewItemsNoField => AppI18n.text((l10n) => l10n.uiCatalogViewItemsNoField, kCatalogItemsNoField);
  static String get catalogViewLoading => AppI18n.text((l10n) => l10n.uiCatalogViewLoading, kCatalogLoading);
  static String get catalogViewLoadingMore => AppI18n.text((l10n) => l10n.uiCatalogViewLoadingMore, kCatalogLoadingMore);
  static String get catalogViewLoadingSort => AppI18n.text((l10n) => l10n.uiCatalogViewLoadingSort, kCatalogLoadingSort);
  static String get catalogViewProgressAria => AppI18n.text((l10n) => l10n.uiCatalogViewProgressAria, kCatalogProgressAria);
  static String get catalogViewPartialChannels => AppI18n.text((l10n) => l10n.uiCatalogViewPartialChannels, kCatalogPartialChannels);
  static String get catalogViewPartialPages => AppI18n.text((l10n) => l10n.uiCatalogViewPartialPages, kCatalogPartialPages);
  static String get catalogViewDateMissing => AppI18n.text((l10n) => l10n.uiCatalogViewDateMissing, kCatalogDateMissing);
  static String get catalogViewViewsMissing => AppI18n.text((l10n) => l10n.uiCatalogViewViewsMissing, kCatalogViewsMissing);
  static String get catalogViewInLibrary => AppI18n.text((l10n) => l10n.uiCatalogViewInLibrary, kCatalogInLibrary);
  static String get catalogViewUnavailable => AppI18n.text((l10n) => l10n.uiCatalogViewUnavailable, kCatalogUnavailable);
  static String get catalogViewAdding => AppI18n.text((l10n) => l10n.uiCatalogViewAdding, kCatalogAdding);
  static String get catalogViewCommitting => AppI18n.text((l10n) => l10n.uiCatalogViewCommitting, kCatalogCommitting);
  static String get catalogViewAddLabel => AppI18n.text((l10n) => l10n.uiCatalogViewAddLabel, kCatalogAddLabel);
  static String get catalogViewMoreBroken => AppI18n.text((l10n) => l10n.uiCatalogViewMoreBroken, kCatalogMoreBroken);
  static String get catalogViewMoreChannelsBroken => AppI18n.text((l10n) => l10n.uiCatalogViewMoreChannelsBroken, kCatalogMoreChannelsBroken);
  static String get catalogViewMoreCapped => AppI18n.text((l10n) => l10n.uiCatalogViewMoreCapped, kCatalogMoreCapped);
  static String get catalogViewMoreChannels => AppI18n.text((l10n) => l10n.uiCatalogViewMoreChannels, kCatalogMoreChannels);
  static String get catalogViewChipAll => AppI18n.text((l10n) => l10n.uiCatalogViewChipAll, kCatalogChipAll);
  static String get catalogViewAllChannels => AppI18n.text((l10n) => l10n.uiCatalogViewAllChannels, kCatalogAllChannels);
  static String get catalogViewChannelsPending => AppI18n.text((l10n) => l10n.uiCatalogViewChannelsPending, kCatalogChannelsPending);
  static String get catalogViewChannelsTitle => AppI18n.text((l10n) => l10n.uiCatalogViewChannelsTitle, kCatalogChannelsTitle);
  static String get catalogViewTagsTitle => AppI18n.text((l10n) => l10n.uiCatalogViewTagsTitle, kCatalogTagsTitle);
  static String get catalogViewSortTitle => AppI18n.text((l10n) => l10n.uiCatalogViewSortTitle, kCatalogSortTitle);
  static String get catalogViewNoUrl => AppI18n.text((l10n) => l10n.uiCatalogViewNoUrl, kCatalogNoUrl);
  static String get catalogViewFailedToast => AppI18n.text((l10n) => l10n.uiCatalogViewFailedToast, kCatalogFailedToast);
  static String get catalogViewAddBusy => AppI18n.text((l10n) => l10n.uiCatalogViewAddBusy, kCatalogAddBusy);
  static String get catalogViewAddedManual => AppI18n.text((l10n) => l10n.uiCatalogViewAddedManual, kCatalogAddedManual);
  static String get catalogViewAdultNeedsTab => AppI18n.text((l10n) => l10n.uiCatalogViewAdultNeedsTab, kCatalogAdultNeedsTab);
  static String get catalogViewSortAll => AppI18n.text((l10n) => l10n.uiCatalogViewSortAll, kCatalogSortAll);
  static String get catalogViewSortLoaded => AppI18n.text((l10n) => l10n.uiCatalogViewSortLoaded, kCatalogSortLoaded);
  static String get catalogViewAddFailed => AppI18n.text((l10n) => l10n.uiCatalogViewAddFailed, kCatalogAddFailed);
}

/// Ответ сервера без нужного поля - непрочитанный, а не пустой (§8).
String? _refusalOf(Map<String, Object?> res) {
  final Object? error = res['error'];
  return error is String && error.isNotEmpty ? error : null;
}

/// Строки ответа: не-объекты пропускаются, а не роняют панель.
List<Map<String, Object?>> _rowsOf(Object? raw) => <Map<String, Object?>>[
      if (raw is List)
        for (final Object? item in raw)
          if (item is Map) Map<String, Object?>.from(item),
    ];

/// Режим запроса каталога - канон catRequest (app.js:6258-6264): тег и
/// канал важнее поиска, поиск важнее выбранного режима.
String catalogModeOf({
  required String mode,
  String query = '',
  String tag = '',
  String channel = '',
}) =>
    tag.isNotEmpty
        ? kCatalogModeTag
        : channel.isNotEmpty
            ? kCatalogModeChannel
            : query.isNotEmpty
                ? kCatalogModeSearch
                : mode;

/// Значение `query` цели site_catalog - канон
/// `catalogState.tag || catalogState.channel || catalogState.query`.
String catalogQueryOf({
  String query = '',
  String tag = '',
  String channel = '',
}) =>
    tag.isNotEmpty ? tag : (channel.isNotEmpty ? channel : query);

/// Ключ прогона - канон catKey (app.js:6266-6269): площадка|режим|запрос.
/// Ответ чужого прогона не подмешивается в новый список.
String catalogKeyOf(String platform, String mode, String query) =>
    '$platform|$mode|$query';

/// Подпись полосы хода - канон catBar (app.js:6287-6288, 6302):
/// детерминированная полоса называет «done из total», недетерминированная -
/// только счётчик карточек и «итог неизвестен».
String catalogProgressText(Map<String, Object?> progress,
    {String label = ''}) {
  final Object? done = progress['done'];
  final Object? total = progress['total'];
  final Object? cards = progress['cards'];
  final bool known = total is num && total > 0;
  final String cardsText =
      cards is num && cards > 0 ? '${_L10n.catalogViewCardsPrefix}$cards' : '';
  // Канон: label + (known ? " · " + done + " из " + total : "") + cards.
  final String count =
      known ? '$kCatalogCaptionDot${done is num ? done : 0}${_L10n.catalogViewProgressOf}$total' : '';
  return '$label$count$cardsText';
}

/// Значение прогрессбара для AT - канон aria-valuetext (app.js:6297-6302):
/// детерминированная полоса называет «получено X из Y», недетерминированная -
/// счётчик карточек и честное «итог неизвестен».
String catalogProgressValue(Map<String, Object?> progress,
    {String label = ''}) {
  final Object? done = progress['done'];
  final Object? total = progress['total'];
  final Object? cards = progress['cards'];
  final bool known = total is num && total > 0;
  final String cardsText =
      cards is num && cards > 0 ? '${_L10n.catalogViewCardsPrefix}$cards' : '';
  return known
      ? '$label$kCatalogCaptionDotполучено ${done is num ? done : 0}'
          '${_L10n.catalogViewProgressOf}$total$cardsText'
      : '$label$cardsText$kCatalogCaptionDot${_L10n.catalogViewTotalUnknown}';
}

/// Сводка прогона - канон catCaption (app.js:6307-6337): режим, каналы,
/// карточки, страницы, сортировка и честная пометка частичного листа.
String catalogCaption({
  required String mode,
  required int items,
  int? channels,
  int pages = 0,
  int maxPages = kCatalogMaxPages,
  String sort = 'date:desc',
  bool ended = false,
  bool partial = false,
}) {
  final List<String> bits = <String>[kCatalogModeNames[mode] ?? mode];
  if (mode == kCatalogModeChannels) {
    bits.add('${channels ?? 0}${_L10n.catalogViewChannelsSuffix}');
  }
  bits.add('$items${_L10n.catalogViewCardsSuffix}');
  if (pages > 0 && mode != kCatalogModeChannels) {
    bits.add('${_L10n.catalogViewPagesPrefix}$pages'
        '${ended ? '' : '${_L10n.catalogViewPagesOf}$maxPages'}');
  }
  final String col = sort.split(':').first;
  bits.add('${_L10n.catalogViewSortPrefix}${kCatalogSortNames[col] ?? col}'
      '${ended && !partial ? _L10n.catalogViewSortAll : _L10n.catalogViewSortLoaded}');
  if (partial) {
    bits.add(mode == kCatalogModeChannels
        ? _L10n.catalogViewPartialChannels
        : _L10n.catalogViewPartialPages);
  }
  return bits.join(kCatalogCaptionDot);
}

/// Метка карточки - канон catRender meta (app.js:6618-6628): дата и просмотры
/// либо честное «не получена», автор и исполнители.
String catalogCardMeta(Map<String, Object?> item) {
  final Object? uploaded = item['uploaded_at'];
  final String date = uploaded is String && uploaded.isNotEmpty
      ? shortDateOf(uploaded)
      : _L10n.catalogViewDateMissing;
  final Object? views = item['views'];
  final String viewsText =
      views == null ? _L10n.catalogViewViewsMissing : '${bigCountOf(views)}${_L10n.catalogViewViewsSuffix}';
  final String author = '${item['author'] ?? ''}';
  final List<String> people = <String>[
    for (final Object? person in (item['people'] as List? ?? const <Object?>[]))
      if (person != null && '$person'.isNotEmpty) '$person',
  ];
  final String peopleText =
      people.isEmpty ? '' : '${_L10n.catalogViewPeoplePrefix}${people.take(2).join(', ')}';
  return <String>[date, viewsText, author, peopleText]
      .where((String part) => part.isNotEmpty)
      .join(kCatalogMetaDot);
}

/// Итог добавления - канон catFlowDone (app.js:6199-6211): уже было,
/// поставлено в очередь с числом и хранилищем, иначе ручной режим.
String catalogAddResultText({
  required bool already,
  required String title,
  Object? queued,
  String storageLabel = '',
}) {
  if (already) return '${_L10n.catalogViewAlready}: $title';
  final int count = queued is num ? queued.toInt() : 0;
  if (count > 0) {
    return '${_L10n.catalogViewAddedQueuedPrefix}$count'
        '${storageLabel.isEmpty ? '' : '$kCatalogAddedQueuedStoragePrefix'
            '$storageLabel$kCatalogAddedQueuedStorageSuffix'}';
  }
  return _L10n.catalogViewAddedManual;
}

/// Чипсы одной карты счётчиков: имя -> сколько, популярные первыми, не более
/// `limit`. Порядок равных счётчиков - как у первого появления (канон
/// сортирует ключи объекта стабильной сортировкой, app.js:6490-6493).
List<({String name, int n})> catalogTopChips(Map<String, int> counts,
    {int limit = 18}) {
  final List<String> keys = counts.keys.toList();
  final List<String> order = List<String>.from(keys);
  order.sort((String a, String b) {
    final int byCount = (counts[b] ?? 0).compareTo(counts[a] ?? 0);
    return byCount != 0 ? byCount : keys.indexOf(a).compareTo(keys.indexOf(b));
  });
  return <({String name, int n})>[
    for (final String name in order.take(limit))
      (name: name, n: counts[name] ?? 0),
  ];
}

/// Счётчики исполнителей и тегов из карточек - канон catTagsRender.
({List<({String name, int n})> people, List<({String name, int n})> tags})
    catalogChipsOf(List<Map<String, Object?>> items) {
  final Map<String, int> people = <String, int>{};
  final Map<String, int> tags = <String, int>{};
  for (final Map<String, Object?> item in items) {
    for (final Object? person in (item['people'] as List? ?? const <Object?>[])) {
      if (person == null) continue;
      people['$person'] = (people['$person'] ?? 0) + 1;
    }
    for (final Object? tag in (item['tags'] as List? ?? const <Object?>[])) {
      if (tag == null) continue;
      tags['$tag'] = (tags['$tag'] ?? 0) + 1;
    }
  }
  return (people: catalogTopChips(people), tags: catalogTopChips(tags));
}

/// Сортировка уже загруженных карточек - канон catSortApply
/// (app.js:6520-6534): просмотры и название по направлению, дата без даты -
/// в конец. `localeCompare(..., "ru")` канона здесь `compareTo` (код-юниты):
/// расхождение формы названо, порядок для латиницы и цифр тот же.
List<Map<String, Object?>> catalogSorted(
    List<Map<String, Object?>> items, String sort) {
  final List<String> parts = sort.split(':');
  final String col = parts.first;
  final int dir = parts.length > 1 && parts[1] == 'asc' ? 1 : -1;
  final List<Map<String, Object?>> out = List<Map<String, Object?>>.from(items);
  out.sort((Map<String, Object?> a, Map<String, Object?> b) {
    if (col == 'views') {
      final num av = a['views'] is num ? a['views'] as num : 0;
      final num bv = b['views'] is num ? b['views'] as num : 0;
      return dir * av.compareTo(bv);
    }
    if (col == 'title') {
      return dir * '${a['title'] ?? ''}'.compareTo('${b['title'] ?? ''}');
    }
    final String ad = '${a['uploaded_at'] ?? ''}';
    final String bd = '${b['uploaded_at'] ?? ''}';
    if (ad.isEmpty || bd.isEmpty) return ad.isNotEmpty ? -1 : (bd.isNotEmpty ? 1 : 0);
    return dir * ad.compareTo(bd);
  });
  return out;
}

/// Полоса хода каталога: известный итог - проценты, неизвестный - бегущая
/// полоса со счётчиком карточек (канон catBar, app.js:6280-6303).
class CatalogProgressBar extends StatelessWidget {
  const CatalogProgressBar({
    super.key,
    required this.progress,
    this.label = '',
  });

  final Map<String, Object?> progress;
  final String label;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final Object? done = progress['done'];
    final Object? total = progress['total'];
    final bool known = total is num && total > 0;
    final double? value = known
        ? ((done is num ? done : 0) / total).clamp(0.0, 1.0).toDouble()
        : null;
    final String text = catalogProgressText(progress, label: label);
    return Padding(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s2),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          LinearProgressIndicator(
            value: value,
            semanticsLabel: _L10n.catalogViewProgressAria,
            // semanticsValue у полосы - числовое значение (aria-valuenow),
            // а не свободный текст: полный ход называет подпись ниже
            // (aria-valuetext канона передан текстом, форма названа).
            semanticsValue: known ? '${done is num ? done : 0}' : null,
          ),
          SizedBox(height: kMetrics.s1),
          Semantics(
            // AT читает канонный aria-valuetext («получено X из Y» или
            // «итог неизвестен · карточек N») и не разбирает подпись дважды.
            label: catalogProgressValue(progress, label: label),
            excludeSemantics: true,
            child: Text(text, style: theme.textTheme.bodySmall),
          ),
        ],
      ),
    );
  }
}

/// Каталог площадки: поиск, режим, сортировка, чипсы каналов/тегов, ход
/// прогона, карточки и «+ Добавить» (см. шапку файла).
class CatalogView extends StatefulWidget {
  const CatalogView({
    super.key,
    required this.facade,
    required this.platform,
    required this.platformLabel,
    this.hasChannels = false,
  });

  final Facade facade;
  final String platform;

  /// Подпись площадки для подсказки поиска (канон openPlatform).
  final String platformLabel;

  /// Есть ли у площадки «новое от каналов» (platforms_list: channels).
  final bool hasChannels;

  @override
  State<CatalogView> createState() => _CatalogViewState();
}

class _CatalogViewState extends State<CatalogView> {
  Access? _access;
  final TextEditingController _search = TextEditingController();
  final FocusNode _searchFocus = FocusNode();
  Timer? _debounce;
  Timer? _pollTimer;
  Timer? _addPoll;

  String _mode = kCatalogModeTrending;
  String _sort = 'date:desc';
  String _query = '';
  String _tag = '';
  String _channel = '';

  List<Map<String, Object?>>? _items;
  int _pages = 0;
  int _nextPage = 1;
  int _maxPages = kCatalogMaxPages;
  bool _ended = false;
  bool _partial = false;
  bool _loading = false;
  Map<String, Object?> _progress = const <String, Object?>{};
  String _stage = '';
  String _key = '';
  int _seq = 0;

  String _error = '';
  String _kind = '';
  String _notice = '';

  List<Map<String, Object?>>? _channels;
  String _channelsError = '';

  /// Секции чипсов свёрнуты/раскрыты (M4): по умолчанию свёрнуты, выбор
  /// канала/тега держит свою секцию раскрытой.
  bool _channelsOpen = false;
  bool _chipsOpen = false;

  String _storageId = '';
  String _storagesError = '';

  String _addingUrl = '';
  String _addPhase = '';

  @override
  void initState() {
    super.initState();
    // Канон openPlatform (app.js:5907-5910): «новое от каналов» только там,
    // где есть ленты RSS; на остальных площадках режим начинается с трендов.
    _mode = widget.hasChannels ? kCatalogModeChannels : kCatalogModeTrending;
    _boot();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _pollTimer?.cancel();
    _addPoll?.cancel();
    _search.dispose();
    _searchFocus.dispose();
    super.dispose();
  }

  /// Права читаются один раз: список целей без права не подписывается
  /// (молчаливый вызов запрещён, §4).
  Future<void> _boot() async {
    Access access;
    try {
      access = await widget.facade.access();
    } catch (error) {
      access = Access(refusal: 'права не прочитаны: $error');
    }
    if (!mounted) return;
    setState(() => _access = access);
    final String? denial = _denial(kCatalogReadScope);
    if (denial != null) {
      setState(() {
        _error = denial;
        _storagesError = denial;
      });
      return;
    }
    await _loadStorages();
    if (!mounted) return;
    if (widget.hasChannels) await _loadChannels();
    if (!mounted) return;
    await _load(reset: true);
  }

  /// Отказ цели по праву: null - право есть; иначе текст сервера (или
  /// честное «права не прочитаны», пока /whoami не ответил).
  String? _denial(String scope) {
    final Access? access = _access;
    if (access == null) return _L10n.catalogViewRightsPending;
    return access.has(scope) ? null : access.denial(scope);
  }

  Future<void> _loadStorages() async {
    try {
      final Map<String, Object?> res =
          await widget.facade.call(kCatalogStoragesTarget, null);
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        if (mounted) setState(() => _storagesError = refusal);
        return;
      }
      if (res['storages'] is! List) {
        if (mounted) {
          setState(() => _storagesError = '${_L10n.catalogViewNoFieldPrefix} storages');
        }
        return;
      }
      final List<Map<String, Object?>> active = activeStorages(res);
      if (mounted) {
        setState(() {
          _storageId = defaultStorageId(res, active);
          _storagesError = '';
        });
      }
    } catch (error) {
      if (mounted) setState(() => _storagesError = '$error');
    }
  }

  Future<void> _loadChannels() async {
    final String? denial = _denial(kCatalogReadScope);
    if (denial != null) {
      if (mounted) setState(() => _channelsError = denial);
      return;
    }
    try {
      final Map<String, Object?> res = await widget.facade.call(
          kSiteCatalogChannelsTarget, <String, Object?>{'platform': widget.platform});
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        if (mounted) setState(() => _channelsError = refusal);
        return;
      }
      final Object? raw = res['channels'];
      if (raw is! List) {
        if (mounted) {
          setState(() => _channelsError = '${_L10n.catalogViewNoFieldPrefix} channels');
        }
        return;
      }
      final List<Map<String, Object?>> list = _rowsOf(raw);
      if (mounted) {
        setState(() {
          _channels = list;
          _channelsError = '';
          // Нечего собирать по каналам - показываем тренды площадки (канон
          // catChannelsLoad, app.js:6564-6568).
          if (list.isEmpty && _mode == kCatalogModeChannels) {
            _mode = kCatalogModeTrending;
          }
        });
      }
    } catch (error) {
      if (mounted) setState(() => _channelsError = '$error');
    }
  }

  /// Загрузка прогона - канон catLoad (app.js:6339-6374): ключ прогона
  /// отсекает чужой ответ, restart перехватывает идущую загрузку.
  Future<void> _load({bool reset = false, bool force = false, bool forSort = false}) async {
    final String? denial = _denial(kCatalogReadScope);
    if (denial != null) {
      if (mounted) setState(() => _error = denial);
      return;
    }
    final String mode =
        catalogModeOf(mode: _mode, query: _query, tag: _tag, channel: _channel);
    final String query =
        catalogQueryOf(query: _query, tag: _tag, channel: _channel);
    final int seq = ++_seq;
    _key = catalogKeyOf(widget.platform, mode, query);
    setState(() {
      if (reset) {
        _items = const <Map<String, Object?>>[];
        _pages = 0;
        _nextPage = 1;
        _ended = false;
        _partial = false;
      }
      _loading = true;
      _error = '';
      _kind = '';
      _notice = '';
      _stage = forSort
          ? _L10n.catalogViewLoadingSort
          : (reset ? _L10n.catalogViewLoading : _L10n.catalogViewLoadingMore);
    });
    try {
      final Map<String, Object?> res =
          await widget.facade.call(kSiteCatalogTarget, <String, Object?>{
        'platform': widget.platform,
        'mode': mode,
        'query': query,
        'page': reset ? 1 : _nextPage,
        'force': force,
        'restart': true,
      });
      if (!mounted || seq != _seq) return;
      _started(res, seq);
    } on ApiFailure catch (failure) {
      if (!mounted || seq != _seq) return;
      _fail(failure.reason, '', null, seq);
    } catch (error) {
      if (!mounted || seq != _seq) return;
      _fail('$error', '', null, seq);
    }
  }

  void _started(Map<String, Object?> res, int seq) {
    if (res['need_adult'] == true) {
      final String text = '${res['error'] ?? ''}'.trim();
      setState(() {
        _loading = false;
        _error = text.isEmpty ? _L10n.catalogViewNotLoaded : text;
        _kind = '';
        _notice = _L10n.catalogViewAdultNeedsTab;
      });
      return;
    }
    if (res['done'] == true) {
      _apply(res, seq);
      return;
    }
    if (res['running'] == true) {
      _poll(seq);
      return;
    }
    final String message = '${res['error'] ?? ''}'.trim();
    _fail(message.isEmpty ? _L10n.catalogViewNotLoaded : message,
        '${res['kind'] ?? ''}', null, seq);
  }

  /// Опрос хода - канон catPoll (app.js:6396-6447): свой прогон по ключу,
  /// карточки приходят частями, итог не теряет уже показанное.
  void _poll(int seq) {
    _pollTimer?.cancel();
    _pollTimer = Timer(Duration(milliseconds: kCatalogPollMs), () async {
      if (!mounted || seq != _seq) return;
      Map<String, Object?> res;
      try {
        res = await widget.facade.call(kSiteCatalogStatusTarget, null);
      } catch (error) {
        if (!mounted || seq != _seq) return;
        // Канал не ответил: список не выдаётся пустым, прежние карточки
        // остаются, причина названа.
        setState(() {
          _loading = false;
          _stage = _L10n.catalogViewStatusPending;
        });
        return;
      }
      if (!mounted || seq != _seq) return;
      final String stateKey = catalogKeyOf('${res['platform'] ?? ''}',
          '${res['mode'] ?? ''}', '${res['query'] ?? ''}');
      if (stateKey != _key) {
        // Перехват: ждём, пока стартует свой прогон (канон 6412-6416).
        _poll(seq);
        return;
      }
      setState(() {
        final Object? progress = res['progress'];
        if (progress is Map) _progress = Map<String, Object?>.from(progress);
        final Object? stage = res['stage'];
        if (stage is String && stage.isNotEmpty) _stage = stage;
        final Object? pages = res['pages'];
        if (pages is num) _pages = pages.toInt();
        final Object? items = res['items'];
        if (items is List && items.isNotEmpty) _items = _rowsOf(items);
      });
      if (res['running'] == true) {
        _poll(seq);
        return;
      }
      final String error = '${res['error'] ?? ''}'.trim();
      if (error.isNotEmpty) {
        final String kind = '${res['kind'] ?? ''}';
        final List<Map<String, Object?>>? items =
            res['items'] is List ? _rowsOf(res['items']) : null;
        _fail(kind == kCatalogKindCancelled ? _L10n.catalogViewCancelled : error,
            kind, items, seq);
        return;
      }
      _apply(res, seq);
    });
  }

  /// Итог прогона - канон catApply (app.js:6574-6589).
  void _apply(Map<String, Object?> res, int seq) {
    if (seq != _seq) return;
    final Object? items = res['items'];
    if (items is! List) {
      _fail(_L10n.catalogViewItemsNoField, '', null, seq);
      return;
    }
    final Object? pages = res['pages'];
    final Object? next = res['next_page'];
    final Object? max = res['max_pages'];
    final Object? progress = res['progress'];
    setState(() {
      _items = _rowsOf(items);
      if (pages is num) _pages = pages.toInt();
      _nextPage = next is num ? next.toInt() : _pages + 1;
      if (max is num) _maxPages = max.toInt();
      _ended = res['end'] == true || res['has_more'] == false;
      _partial = res['partial'] == true;
      if (progress is Map) _progress = Map<String, Object?>.from(progress);
      _loading = false;
      _stage = '';
      _error = '';
      _kind = '';
    });
  }

  /// Отказ - канон catFail (app.js:6449-6474): пришедшие карточки остаются
  /// и лист назван частичным; пустота не рисуется, если ответ не прочитан.
  void _fail(String message, String kind,
      List<Map<String, Object?>>? items, int seq) {
    if (seq != _seq) return;
    setState(() {
      _loading = false;
      _stage = '';
      _error = message;
      _kind = kind;
      if (items != null) _items = items;
      if (items != null && items.isNotEmpty) _partial = true;
      _ended = true;
    });
  }

  void _notify(String text) {
    if (!mounted) return;
    setState(() => _notice = text);
  }

  List<Map<String, Object?>> get _sortedItems =>
      catalogSorted(_items ?? const <Map<String, Object?>>[], _sort);

  bool get _moreVisible => !_loading && (_partial || !_ended);

  String get _moreText => _partial
      ? (widget.hasChannels && _mode == kCatalogModeChannels
          ? _L10n.catalogViewMoreChannelsBroken
          : _L10n.catalogViewMoreBroken)
      : (widget.hasChannels && _mode == kCatalogModeChannels
          ? _L10n.catalogViewMoreChannels
          : _L10n.catalogViewMoreCapped);

  void _searchChanged(String raw) {
    _debounce?.cancel();
    _debounce = Timer(
        Duration(milliseconds: kCatalogSearchDebounceMs), () {
      _query = raw.trim();
      _tag = '';
      _channel = '';
      _load(reset: true);
    });
  }

  void _setMode(String? value) {
    if (value == null) return;
    setState(() {
      _mode = value;
      _tag = '';
      _channel = '';
    });
    _load(reset: true);
  }

  void _setSort(String? value) {
    if (value == null) return;
    setState(() => _sort = value);
    // Полный список сортируется локально, неполный дозагружается (канон
    // app.js:7038-7050): «по просмотрам» не должна сортировать первую страницу.
    if (_ended && !_partial) return;
    _load(reset: true, forSort: true);
  }

  void _pickTag(String tag) {
    setState(() {
      _tag = tag;
      _channel = '';
      _query = '';
      _search.text = '';
    });
    _load(reset: true);
  }

  void _pickPerson(String person) {
    setState(() {
      _query = person;
      _tag = '';
      _channel = '';
      _search.text = person;
    });
    _load(reset: true);
  }

  void _pickChannel(String channel) {
    setState(() {
      _channel = channel;
      _tag = '';
      _query = '';
      _search.text = '';
    });
    _load(reset: true);
  }

  void _clearChips() {
    setState(() {
      _query = '';
      _tag = '';
      _search.text = '';
    });
    _load(reset: true);
  }

  /// Догрузка/повтор - канон cat-more (app.js:6992-7000): оборванный лист
  /// перезапускается без кэша, предел страниц догружается со следующей.
  void _more() {
    if (_partial || _ended) {
      _load(reset: true, force: true);
    } else {
      _load();
    }
  }

  /// Отмена - канон cat-cancel (app.js:7051-7055): собранное остаётся.
  Future<void> _cancel() async {
    final String? denial = _denial(kCatalogReadScope);
    if (denial != null) {
      _notify(denial);
      return;
    }
    try {
      await widget.facade.call(kSiteCatalogCancelTarget, null);
      if (mounted) setState(() => _stage = _L10n.catalogViewCancelled);
    } catch (error) {
      _notify('$error');
    }
  }

  /// «+ Добавить» - канон catStart (app.js:6137-6184): одиночное видео
  /// пишется сразу (auto: true) в хранилище по умолчанию; ход читается из
  /// poll add_flow. Взрослый гейт не принимается молча: отказ сервера
  /// называется, согласие даёт взрослая вкладка.
  Future<void> _add(Map<String, Object?> item) async {
    final String url = '${item['url'] ?? ''}';
    if (url.isEmpty) {
      _notify(_L10n.catalogViewNoUrl);
      return;
    }
    if (item['failed'] == true) {
      _notify(_L10n.catalogViewFailedToast);
      return;
    }
    if (item['added'] == true) {
      _notify(_L10n.catalogViewAlready);
      return;
    }
    if (_addingUrl.isNotEmpty) {
      _notify(_L10n.catalogViewAddBusy);
      return;
    }
    final String? denial = _denial(kCatalogAddScope);
    if (denial != null) {
      _notify(denial);
      return;
    }
    if (_storagesError.isNotEmpty) {
      _notify(_storagesError);
      return;
    }
    setState(() {
      _addingUrl = url;
      _addPhase = 'fetching';
      _notice = '';
    });
    try {
      final Map<String, Object?> res = await widget.facade.call(
          kCatalogAddTarget,
          <String, Object?>{
            'url': url,
            'auto': true,
            'storage_id': _storageId,
          });
      if (!mounted) return;
      final String? refusal = _refusalOf(res);
      if (res['adult_confirm'] == true || res['need_adult'] == true) {
        _finishAdd(
            <String>[?refusal, _L10n.catalogViewAdultNeedsTab].join(' · '));
        return;
      }
      if (refusal != null) {
        _finishAdd(refusal);
        return;
      }
      _startAddPoll();
    } catch (error) {
      if (mounted) _finishAdd('${_L10n.catalogViewAddErrorPrefix}$error');
    }
  }

  void _startAddPoll() {
    _addPoll?.cancel();
    _addPoll = Timer.periodic(Duration(milliseconds: kPollIntervalMs), (_) {
      _pollAdd();
    });
  }

  /// Ход добавления - poll поле add_flow (app/api/core.py). Чужое добавление
  /// (диалог источника) не приписывается карточке; непрочитанное поле ждёт
  /// следующего тика, а не считается «готово».
  Future<void> _pollAdd() async {
    if (_addingUrl.isEmpty) {
      _addPoll?.cancel();
      return;
    }
    Map<String, Object?> res;
    try {
      res = await widget.facade.call(
          kCatalogPollTarget, <String, Object?>{'since': 0});
    } catch (_) {
      // Канал не ответил: ход не выдумывается, следующий тик повторит.
      return;
    }
    if (!mounted || _addingUrl.isEmpty) return;
    final Object? raw = res['add_flow'];
    if (raw is! Map) return;
    final Map<String, Object?> flow = Map<String, Object?>.from(raw);
    if ('${flow['url'] ?? ''}' != _addingUrl) return;
    final String phase = '${flow['phase'] ?? ''}';
    if (phase == 'done') {
      final Object? resultRaw = flow['result'];
      final Map<String, Object?> result = resultRaw is Map
          ? Map<String, Object?>.from(resultRaw)
          : const <String, Object?>{};
      _finishAdd(
        catalogAddResultText(
          already: result['already'] == true,
          title: '${result['title'] ?? _addingUrl}',
          queued: result['queued'],
          storageLabel: '${result['storage_label'] ?? ''}',
        ),
        added: result['already'] == true || result['queued'] != null,
      );
    } else if (phase == 'error') {
      _finishAdd('${flow['error'] ?? _L10n.catalogViewAddFailed}');
    } else {
      setState(() => _addPhase = phase);
    }
  }

  void _finishAdd(String text, {bool added = false}) {
    _addPoll?.cancel();
    _addPoll = null;
    final String url = _addingUrl;
    setState(() {
      _addingUrl = '';
      _addPhase = '';
      _notice = text;
      if (added) {
        _items = <Map<String, Object?>>[
          for (final Map<String, Object?> item
              in _items ?? const <Map<String, Object?>>[])
            item['url'] == url ? <String, Object?>{...item, 'added': true} : item,
        ];
      }
    });
  }

  Widget _muted(BuildContext context, String text) {
    final ThemeData theme = Theme.of(context);
    return Text(text,
        style: theme.textTheme.bodySmall
            ?.copyWith(color: theme.colorScheme.onSurfaceVariant));
  }

  Widget _errorText(BuildContext context, String text) {
    final ThemeData theme = Theme.of(context);
    return Text(text, style: theme.textTheme.bodySmall
        ?.copyWith(color: theme.colorScheme.error));
  }

  /// Живой регион подписи: AT читает ход и отказ без фокуса.
  Widget _live(BuildContext context, Widget child) => Semantics(
        liveRegion: true,
        container: true,
        child: child,
      );

  Widget _noticeCard(BuildContext context) {
    final bool known = kCatalogKinds.contains(_kind);
    return Card(
      margin: EdgeInsets.all(kMetrics.s2),
      child: Padding(
        padding: EdgeInsets.all(kMetrics.s3),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            _errorText(context, _error),
            if (!known && _kind.isNotEmpty) ...<Widget>[
              SizedBox(height: kMetrics.s1),
              _muted(context, '${_L10n.catalogViewKindUnknownPrefix}$_kind'),
            ],
            if (_kind == kCatalogKindBlocked) ...<Widget>[
              SizedBox(height: kMetrics.s1),
              _muted(context, _L10n.catalogViewBlockedHint),
            ],
            if (_kind != kCatalogKindUnsupported) ...<Widget>[
              SizedBox(height: kMetrics.s2),
              OutlinedButton(
                onPressed: () => _load(reset: true, force: true),
                child: Text(_L10n.catalogViewRetry),
              ),
            ],
            if (_kind == kCatalogKindEmpty ||
                _kind == kCatalogKindUnsupported) ...<Widget>[
              SizedBox(height: kMetrics.s1),
              OutlinedButton(
                onPressed: () => _searchFocus.requestFocus(),
                child: Text(_L10n.catalogViewSearchButton),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _chipsRow(BuildContext context, List<Widget> chips) {
    return Padding(
      padding: EdgeInsets.symmetric(horizontal: kMetrics.s2),
      child: Wrap(
        spacing: kMetrics.s2,
        runSpacing: kMetrics.s2,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: chips,
      ),
    );
  }

  /// Сворачиваемая секция чипсов (M4): заголовок-кнопка с бейджем числа
  /// чипсов, содержимое - под ним. Бейдж называет, сколько внутри, а не
  /// обещает: непрочитанный список в секцию не заворачивается (его строка
  /// видна всегда).
  Widget _chipSection(
    BuildContext context, {
    required String id,
    required String title,
    required int count,
    required bool open,
    required VoidCallback onToggle,
    required Widget child,
  }) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Padding(
          padding: EdgeInsets.symmetric(horizontal: kMetrics.s2),
          child: TextButton(
            key: ValueKey<String>('$id-toggle'),
            onPressed: onToggle,
            child: Text('$title ($count) '
                '${open ? kFiltersCollapseGlyph : kFiltersExpandGlyph}'),
          ),
        ),
        if (open) child,
      ],
    );
  }

  Widget _catalogChips(BuildContext context) {
    final ({List<({String name, int n})> people, List<({String name, int n})> tags})
        chips = catalogChipsOf(_sortedItems);
    final bool empty = chips.people.isEmpty &&
        chips.tags.isEmpty &&
        _query.isEmpty &&
        _tag.isEmpty;
    if (empty) return const SizedBox.shrink();
    final bool open = _chipsOpen || _query.isNotEmpty || _tag.isNotEmpty;
    return _chipSection(
      context,
      id: 'catalog-chips',
      title: _L10n.catalogViewTagsTitle,
      count: chips.people.length + chips.tags.length,
      open: open,
      onToggle: () => setState(() => _chipsOpen = !_chipsOpen),
      child: _chipsRow(context, <Widget>[
        ChoiceChip(
          label: Text(_L10n.catalogViewChipAll),
          selected: _query.isEmpty && _tag.isEmpty,
          onSelected: (_) => _clearChips(),
        ),
        for (final ({String name, int n}) person in chips.people)
          ChoiceChip(
            label: Text('${person.name}'
                '$kCatalogChipCountOpen${person.n}$kCatalogChipCountClose'),
            selected: _query == person.name,
            onSelected: (_) => _pickPerson(person.name),
          ),
        for (final ({String name, int n}) tag in chips.tags)
          ChoiceChip(
            label: Text('${tag.name}'
                '$kCatalogChipCountOpen${tag.n}$kCatalogChipCountClose'),
            selected: _tag == tag.name,
            onSelected: (_) => _pickTag(tag.name),
          ),
      ]),
    );
  }

  Widget _channelChips(BuildContext context) {
    final List<Map<String, Object?>>? channels = _channels;
    if (channels == null) {
      // Непрочитанное и отказ видны всегда: это состояние, а не чипсы -
      // свёрнутая секция спрятала бы причину.
      return Padding(
        padding: EdgeInsets.symmetric(horizontal: kMetrics.s2),
        child: _channelsError.isNotEmpty
            ? _errorText(context, _channelsError)
            : _muted(context, _L10n.catalogViewChannelsPending),
      );
    }
    if (channels.isEmpty) return const SizedBox.shrink();
    final List<Widget> chips = <Widget>[
      ChoiceChip(
        label: Text(_L10n.catalogViewAllChannels),
        selected: _channel.isEmpty,
        onSelected: (_) => _pickChannel(''),
      ),
    ];
    for (final Map<String, Object?> channel in channels) {
      final String key = '${channel['url'] ?? channel['remote_id'] ?? ''}';
      final String title = '${channel['title'] ?? channel['remote_id'] ?? key}';
      final Object? n = channel['n'];
      chips.add(ChoiceChip(
        label: Text('$title'
            '${n is num ? '$kCatalogChipCountOpen${n.toInt()}$kCatalogChipCountClose' : ''}'),
        selected: _channel == key,
        onSelected: (_) => _pickChannel(key),
      ));
    }
    final bool open = _channelsOpen || _channel.isNotEmpty;
    return _chipSection(
      context,
      id: 'catalog-channels',
      title: _L10n.catalogViewChannelsTitle,
      count: channels.length,
      open: open,
      onToggle: () => setState(() => _channelsOpen = !_channelsOpen),
      child: _chipsRow(context, chips),
    );
  }

  Widget _card(BuildContext context, Map<String, Object?> item) {
    final ThemeData theme = Theme.of(context);
    final Object? duration = item['duration_s'];
    final String durationText =
        duration is num && duration > 0 ? humanDurationOf(duration) : '';
    final bool pending = _addingUrl.isNotEmpty && _addingUrl == '${item['url']}';
    final Widget action = item['failed'] == true
        ? _muted(context, _L10n.catalogViewUnavailable)
        : item['added'] == true
            ? _muted(context, _L10n.catalogViewInLibrary)
            : pending
                ? _muted(context,
                    _addPhase == 'committing' ? _L10n.catalogViewCommitting : _L10n.catalogViewAdding)
                : OutlinedButton(
                    onPressed: () => _add(item),
                    child: Text(_L10n.catalogViewAddLabel),
                  );
    return Card(
      margin: EdgeInsets.symmetric(
          horizontal: kMetrics.s2, vertical: kMetrics.s1),
      child: Padding(
        padding: EdgeInsets.all(kMetrics.s3),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Expanded(
                  child: Text('${item['title'] ?? item['video_id'] ?? ''}',
                      style: theme.textTheme.titleMedium),
                ),
                if (durationText.isNotEmpty)
                  Text(durationText, style: theme.textTheme.bodySmall),
              ],
            ),
            SizedBox(height: kMetrics.s1),
            Text(catalogCardMeta(item), style: theme.textTheme.bodySmall),
            SizedBox(height: kMetrics.s2),
            action,
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final List<Map<String, Object?>> items = _sortedItems;
    final int? channelsCount = _channels?.length;
    final String caption = catalogCaption(
      mode: catalogModeOf(
          mode: _mode, query: _query, tag: _tag, channel: _channel),
      items: _items?.length ?? 0,
      channels: channelsCount,
      pages: _pages,
      maxPages: _maxPages,
      sort: _sort,
      ended: _ended,
      partial: _partial,
    );
    // Одна прокручиваемая поверхность: шапка каталога (поиск, фильтры,
    // чипсы, ход) идёт в том же списке, что карточки. Колонка с Expanded
    // переполнялась, когда шапка с крупным текстом выше окна (факт
    // adaptive_layout_test: 600x500 при масштабе 2.0 - 287 px снизу), а
    // длинный список остаётся достижимым и в маленьком окне.
    return ListView(
      children: <Widget>[
        if (_notice.isNotEmpty)
          Padding(
            padding: EdgeInsets.symmetric(
                horizontal: kMetrics.s2, vertical: kMetrics.s1),
            child: _live(context, Text(_notice, style: theme.textTheme.bodySmall)),
          ),
        Padding(
          padding: EdgeInsets.symmetric(
              horizontal: kMetrics.s2, vertical: kMetrics.s1),
          child: Row(
            children: <Widget>[
              Expanded(
                child: TextField(
                  controller: _search,
                  focusNode: _searchFocus,
                  decoration: InputDecoration(
                    hintText: 'Поиск по ${widget.platformLabel}…',
                    isDense: true,
                  ),
                  onChanged: _searchChanged,
                  onSubmitted: (String value) {
                    _debounce?.cancel();
                    _query = value.trim();
                    _tag = '';
                    _channel = '';
                    _load(reset: true);
                  },
                ),
              ),
              SizedBox(width: kMetrics.s2),
              // Сортировка рядом с поиском (M4): одна строка, а не полоса
              // селектов под ней.
              Semantics(
                label: _L10n.catalogViewSortTitle,
                child: DropdownButton<String>(
                  value: _sort,
                  isDense: true,
                  items: <DropdownMenuItem<String>>[
                    for (final String value in kCatalogSorts)
                      DropdownMenuItem<String>(
                          value: value,
                          child: Text(
                              kCatalogSortNames[value.split(':').first] ??
                                  value)),
                  ],
                  onChanged: _setSort,
                ),
              ),
            ],
          ),
        ),
        Padding(
          padding: EdgeInsets.symmetric(horizontal: kMetrics.s2),
          child: Wrap(
            spacing: kMetrics.s2,
            runSpacing: kMetrics.s2,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              if (widget.hasChannels)
                DropdownButton<String>(
                  value: _mode == kCatalogModeChannels
                      ? kCatalogModeChannels
                      : kCatalogModeTrending,
                  items: <DropdownMenuItem<String>>[
                    DropdownMenuItem<String>(
                        value: kCatalogModeChannels,
                        child: Text(_L10n.catalogViewModeChannelsLabel)),
                    DropdownMenuItem<String>(
                        value: kCatalogModeTrending,
                        child: Text(_L10n.catalogViewModeTrendingLabel)),
                  ],
                  onChanged: _setMode,
                ),
              TextButton(
                onPressed: () => _load(reset: true, force: true),
                child: const Text('↻ Обновить'),
              ),
              if (_loading)
                TextButton(
                  onPressed: _cancel,
                  child: const Text('Отменить загрузку'),
                ),
            ],
          ),
        ),
        if (widget.hasChannels) _channelChips(context),
        _catalogChips(context),
        if (_storagesError.isNotEmpty)
          Padding(
            padding: EdgeInsets.symmetric(horizontal: kMetrics.s2),
            child: _errorText(context, _storagesError),
          ),
        if (_loading)
          Padding(
            padding: EdgeInsets.symmetric(horizontal: kMetrics.s2),
            child: CatalogProgressBar(
              progress: _progress,
              label: _stage.isEmpty ? _L10n.catalogViewLoading : _stage,
            ),
          ),
        Padding(
          padding: EdgeInsets.symmetric(
              horizontal: kMetrics.s2, vertical: kMetrics.s1),
          // Подпись режима одной строкой (M4): полный текст - в подсказке и
          // семантике, строка не раздувает шапку.
          child: Tooltip(
            message: caption,
            child: Text(caption,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: theme.textTheme.bodySmall),
          ),
        ),
        if (_error.isNotEmpty) _noticeCard(context),
        if (_items == null)
          Padding(
            padding: EdgeInsets.all(kMetrics.s3),
            child: _muted(context, _L10n.catalogViewStatusPending),
          )
        else ...<Widget>[
          if (items.isEmpty && !_loading && _error.isEmpty)
            Padding(
              padding: EdgeInsets.all(kMetrics.s3),
              child: _muted(context, _L10n.catalogViewCardsEmpty),
            ),
          for (final Map<String, Object?> item in items)
            _card(context, item),
          if (_moreVisible)
            Padding(
              padding: EdgeInsets.all(kMetrics.s2),
              child: Center(
                child: OutlinedButton(
                  onPressed: _more,
                  child: Text(_moreText),
                ),
              ),
            ),
        ],
      ],
    );
  }
}
