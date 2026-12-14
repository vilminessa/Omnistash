/// Экран библиотеки (W2, шаг 1): список строк из живого фасада `--serve`.
///
/// Данные идут тем же контрактом, что браузерное окно: `POST /api/list_videos`
/// с телом `[аргумент]`, ответ - `{"total": N, "rows": [...]}`
/// (app/repo.py: list_videos -> {"total","rows"}; `tools/check_flutter_mirror.py`
/// сверяет, что Dart читает именно `rows`, а не выдуманный ключ). Цвета и
/// размеры читаются из токенов темы (theme.dart), литералов здесь нет; строка
/// списка растёт с размером текста формулой `rowHeight` - тот же расчёт, что
/// `--row-h` в CSS и `app/themes.py: row_height`.
///
/// Семантика строк - эквиваленты `aria` из docs/DESIGN-UI.md §3.1: строка
/// названа целиком (имя, статус, канал, длительность, рейтинг,
/// «просмотрено»), выбор передаётся как `selected`, строка доступна с
/// клавиатуры (собственный `Focus` строки: обход по ↑↓ ведёт default
/// traversal, Enter открывает карточку, Ctrl+Enter открывает плеер, Space
/// переключает выбор - тот же канон, что `bindGridItems` в
/// ui_src/app.js:3400-3435 и строка клавиатуры в docs/DESIGN-UI.md §733).
/// Home/End ведут на первую/последнюю строку окна прокрутки (канон
/// bindGridItems app.js:7231-7237), ↑↓ - default traversal. Roving tabindex и
/// грид-роли канона не перенесены: каждая строка - точка Tab, это названо
/// расхождением формы. Клик одинарный открывает карточку, двойной - плеер: Flutter
/// различает их жестом двойного нажатия (задержка по умолчанию 300 мс),
/// браузер держит 240 мс вручную (app.js:3410) - расхождение названо, а не
/// подменяется числом.
///
/// Активация карточки с AT (`Semantics(onTap:)`) повторяет одиночный клик:
/// карточка, не выбор; выбор - отдельное действие Space и чекбокс строки
/// (`row-check` канона гасит click строки - app.js:3408,3423).
///
/// Шаг 4: грид ячеек (`grid_cells.dart` - тот же состав колонок, что шапка:
/// `visibleCols`, гейты `col_*`, веса wide/narrow из канонных `LIST_COLS`),
/// мультивыбор (`Set<int>` - тот же `state.selected`, порядок вставки
/// канона `Array.from(Set)` в проводке bulk-целей), панель целей
/// (`SelectionBar` из `bulk_bar.dart`: «Выбрано: N» живой регион, селект
/// хранилища из `storages_list` под `read`, цели в канонном порядке),
/// диалоги «Пометить…» и «Операции…» (§3.8 через `dialog_trap.dart`: цели
/// `save_fields`/`bulk_*` под правами `mark`/`sources` подписываются до
/// вызова) и разрушительный диалог, называющий N (§3.7: галка подтверждения
/// до «Принять», вход - «Отклонить», отказ бэка без `confirm:true`
/// называется текстом сервера).
///
/// Шаг 4б: вид библиотеки (`view_mode` - список/плитка и `tile_size` -
/// мелкая/средняя/крупная из настроек, те же ключи и `save_setting` канона
/// `view-list-btn`/`view-grid-btn`/`.size-btn`, app.js:7210-7223) и плитки с
/// обложками (`tiles.dart`: `TILE` числа канона, `tileCols` формула,
/// ленивые превью `get_thumbs` батчем по появлению на экране с LRU-кэшем
/// канона; заглушка называется подписью канона «нет обложки»). Шапка колонок
/// в режиме плитки скрывается - тот же канон `$("grid-head").hidden = grid`
/// (app.js:2974-2985).
///
/// Сортировка колонок - `kSortableColumns` (шаг W2): порядок строк приходит
/// от сервера аргументом `order`, при пустой колонке сервер держит
/// `uploaded_at DESC`, как браузерный клиент с `order: null`. Табы -
/// `tabs.dart` (шаг 2). Карточка строки - `video_card.dart` (шаг 3), диалог
/// §3.8 с ловушкой Tab на границе focus-scope маршрута, Escape и возвратом
/// фокуса на инициатора.
///
/// UX-переработка (S2+S3): строка фильтров одна - поиск видим всегда, панель
/// статуса/рейтинга/типа/тегов раскрывается кнопкой «Фильтры (N)», вид и
/// размер плитки стоят рядом, активные фильтры названы чипсами с крестиком и
/// «Сбросить». Шесть счётчиков шапки переехали в подвал компактной строкой
/// «Всего · В очереди · Объём» из того же [kStatsCounters] (остальные числа
/// живут в дереве и очереди). Семь источников отказа/ответа сведены в один
/// канал статуса с уровнем и сворачиваемым журналом. Пустой пул ведёт к
/// добавлению источника, пустой фильтр - к сбросу.
///
/// UX-переработка M1: дерево - левый рейл [kTreeRailWidth] с кнопкой
/// сворачивания, уже [kLibraryNarrowWidth] - выезжающая панель по гамбургеру;
/// полоса чипсов медиатек убрана - «+ медиатека» и правка текущей живут в
/// заголовке группы дерева; заголовок области - хлебные крошки и «N из M»
/// без дублирующего «Библиотека»; панель выделения и панель папки сведены в
/// одну нижнюю панель ([LibraryActionBar]) с одним селектом хранилища;
/// toolbar - «Добавить» и меню «⋯», а ход скана - в строке статуса.

library;

import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';

import 'access.dart';
import 'add_flow.dart';
import 'api_client.dart';
import 'bulk_bar.dart';
import 'dedupe_dialog.dart';
import 'dialog_trap.dart';
import 'grid_cells.dart';
import 'group_headers.dart';
import 'library_filter.dart';
import 'library_tree.dart';
import 'media_access.dart';
import 'migrate_dialog.dart';
import 'motion.dart';
import 'native.dart';
import 'neumorphism.dart';
import 'people_view.dart';
import 'player.dart';
import 'player_screen.dart';
import 'repack_dialog.dart';
import 'shortcuts.dart';
import 'theme.dart';
import 'tiles.dart';
import 'video_card.dart';
import 'i18n.dart';

/// Форма ответа списка строк - один источник правды: app/repo.py: list_videos.
const String kRowsKey = 'rows';
const String kTotalKey = 'total';

/// Страница списка: сколько строк фасада берётся за один вызов - тот же
/// размер, что `PAGE` в ui_src/app.js:35 (сверку ведёт
/// tools/check_flutter_mirror.py).
const int kPageLimit = 120;

/// Период опроса состояния: тот же `POLL_MS` из ui_src/app.js:36 (500 мс),
/// сверяется tools/check_flutter_mirror.py - молча не «по памяти клиента».
const int kPollIntervalMs = 500;

/// Порог узкого окна канона (`max-width: 900px`, ui_src/app.css): уже него
/// дерево - выезжающая панель с гамбургером, шире - постоянный левый рейл.
const double kLibraryNarrowWidth = 900;

/// Хлебные крошки области (M1): корень, разделитель и кавычки папки. Имя
/// области читается из снимка дерева, а не выдумывается экраном.
const String kCrumbRoot = 'Библиотека';
const String kCrumbSeparator = ' / ';
const String kCrumbFolderOpen = 'Папка «';
const String kCrumbFolderClose = '»';

/// Подпись кнопки меню действий toolbar: иконка «⋯» без текста не остаётся
/// единственным носителем смысла - tooltip и имя для AT.
const String kMoreActionsLabel = 'Ещё действия';

/// Кнопка дерева в заголовке: на широком окне - свернуть/развернуть рейл, на
/// узком - показать/скрыть выезжающую панель. Подпись - и tooltip, и имя AT.
const String kTreeShowLabel = 'Показать дерево';
const String kTreeHideLabel = 'Скрыть дерево';
const String kTreeCollapseLabel = 'Свернуть дерево';
const String kTreeExpandLabel = 'Развернуть дерево';

// -- фильтры списка (W6, паритет-1): канон toolbar ----------------------------
// Канон - ряды `.toolbar` ui_src/index.html:94-136 и `ensureRange`
// ui_src/app.js:3341-3365: поиск, статус, рейтинг, тип дорожки и тег уходят
// ОДНИМ набором аргументов в каждый запрос страницы. Сверку текстов, задержки
// поиска и полей запроса ведёт tools/check_flutter_mirror.py.

/// Задержка поиска: тот же `debounce(..., 260)` поля `#search`
/// (ui_src/app.js:7168-7171) - список перезапрашивается после паузы ввода,
/// а не на каждое нажатие.
const int kSearchDebounceMs = 260;

/// Подписи панели фильтров - строки ui_src/index.html:95-108.
const String kSearchHint = 'Поиск по названию, описанию, тегам…';
const String kStatusFilterTitle = 'Фильтр по статусу';
const String kStatusFilterAny = 'все статусы';
const String kRatingFilterTitle = 'Фильтр по рейтингу';
const String kMediaFilterTitle = 'Фильтр по типу дорожки';

/// Ширина поля поиска: канон `flex: 1 1 220px` (ui_src/app.css:667-670);
/// в Wrap поле не растягивается, поэтому ширина фиксирована базой канона.
const double kSearchFieldWidth = 220;

/// Значения селектов - те же `option` канона: рейтинг 1/3/5 (сервер сравнивает
/// `>=`, поэтому подпись 5 у канона «= 5» - она сохранена как есть), тип
/// дорожки video/audio.
const Map<String, String> kRatingFilterLabels = <String, String>{
  '': 'рейтинг: любой',
  '1': 'рейтинг ≥ 1',
  '3': 'рейтинг ≥ 3',
  '5': 'рейтинг = 5',
};
const Map<String, String> kMediaFilterLabels = <String, String>{
  '': 'тип: любой',
  'video': 'только видео',
  'audio': 'только аудио',
};

/// Чипсы тегов общей библиотеки - тот же toolbar `#lib-tags` канона
/// (ui_src/index.html:136, `renderLibTags` ui_src/app.js:6035-6054): «все»
/// снимает фильтр, чипс тега ставит `tag` в запрос.
const String kLibTagsAria = 'Фильтр по тегам';
const String kLibTagsAll = 'все';
const String kLibTagsPending =
    'теги библиотеки не прочитаны - жду ответ tags_popular';

/// Фильтр по людям (этап L2.4): чип «Люди» с мультивыбором уходит в
/// `list_videos` полями `person_ids` и `person_mode` (app/api/library.py:39-40;
/// app/repo.py: 'all' требует КАЖДОГО человека, 'any' - хотя бы одного).
/// Список выбора - тот же `people_list` под правом read, что у экрана «Люди».
/// Подписи клиентские: их сверяет mirror-страж.
const String kPeopleFilterTitle = 'Люди';
const String kPeopleFilterAnyMode = 'любой из';
const String kPeopleFilterAllMode = 'все';
const String kPeopleFilterUnread = 'люди не прочитаны - фильтр недоступен';
const String kPeopleFilterApply = 'Применить';
const String kPeopleFilterClear = 'Очистить';
const String kFilterChipPeople = 'люди: ';

/// Пустой результат под фильтром - текст канона `paintGrid`
/// (ui_src/app.js:3386-3392), а не пустое место.
const String kLibraryNoMatches = 'Ничего не найдено.';
const String kLibraryNoMatchesHint = 'Измените фильтр или запрос.';

/// Сброс фильтров одной целью: у пустого результата кнопка возвращает
/// полный список, у чипсов активных фильтров - снимает их все разом.
const String kResetFiltersLabel = 'Сбросить фильтры';
const String kFiltersResetLabel = 'Сбросить';

/// Пустой пул: подпись и цель добавления источника (та же кнопка
/// «Добавить», что у шапки) - пустой экран не выглядит ответом.
const String kLibraryPoolEmpty =
    'Библиотека пуста. Добавьте источник или папку-хранилище';

/// Ответ списка без поля `rows`: молчание не читается пустой библиотекой
/// (§8) - пустое состояние показывается только по прочитанному ответу.
const String kRowsUnread =
    'список не прочитан - ответ сервера без поля rows';

/// Одна строка фильтров: поиск видим всегда, кнопка раскрывает панель со
/// статусом/рейтингом/типом/тегами, вид и размер - в той же строке.
const String kFiltersToggleLabel = 'Фильтры';
const String kFiltersExpandGlyph = '▾';
const String kFiltersCollapseGlyph = '▴';

/// Чипсы активных фильтров: «фильтр: значение» и снятие одним крестиком.
const String kFilterChipStatus = 'статус: ';
const String kFilterChipRating = 'рейтинг: ';
const String kFilterChipMedia = 'тип: ';
const String kFilterChipTag = 'тег: ';

/// Один канал статуса: кнопки журнала и разделитель сообщений.
const String kJournalMoreLabel = 'Подробнее';
const String kJournalLessLabel = 'Свернуть';
const String kStatusSeparator = ' · ';

/// Компактная строка подвала: три главных числа из [kStatsCounters].
/// Остальные числа не потеряны - они живут в дереве (плейлисты, каналы) и
/// очереди (скачано), а не дублируются шапкой.
const List<String> kFooterStatKeys = <String>['total', 'queued', 'bytes'];
const String kStatSeparator = '·';

// -- счётчики шапки (W6, паритет-1): канон renderStats -------------------------
// Канон - `renderStats` ui_src/app.js:1215-1231: шапка `#head-stats` из
// poll.stats (repo.stats). Сверку подписей, порядка и полей ведёт
// tools/check_flutter_mirror.py.

/// Счётчики шапки в порядке канона: подпись и поле снимка `repo.stats`.
const List<({String label, String key})> kStatsCounters =
    <({String label, String key})>[
  (label: 'Всего', key: 'total'),
  (label: 'Скачано', key: 'downloaded'),
  (label: 'В очереди', key: 'queued'),
  (label: 'Плейлистов', key: 'playlists'),
  (label: 'Каналов', key: 'channels'),
  (label: 'Объём', key: 'bytes'),
];

/// Непрочитанный снимок назван источником, а не нулями (§8): до первого
/// ответа poll шапка не выдаёт «0 файлов» за прочитанное.
const String kStatsUnread =
    'счётчики не прочитаны - жду ответ сервера (poll поле stats)';

/// Поле снимка отсутствует - подпись называет это, ноль не выдумывается.
const String kStatMissing = '?';

/// Разделитель групп разрядов ru-RU - неразрывный пробел: та же форма, что
/// `toLocaleString("ru-RU")` канона.
const String kGroupSeparator = '\u00A0';

/// Число счётчика в форме `toLocaleString("ru-RU")` канона: группы по три
/// разряда разделены неразрывным пробелом ([kGroupSeparator]).
String groupedCount(Object? value) {
  final int number = value is num ? value.toInt() : 0;
  final String digits = number.abs().toString();
  final StringBuffer out = StringBuffer(number < 0 ? '-' : '');
  for (int i = 0; i < digits.length; i++) {
    if (i > 0 && (digits.length - i) % 3 == 0) out.write(kGroupSeparator);
    out.write(digits[i]);
  }
  return out.toString();
}

// -- скан библиотеки и вход в добавление источника ------------------------------
// Канон - кнопки шапки ui_src/index.html:25-29 и полоса `renderScan`
// (ui_src/app.js:1243-1267); снимок - poll поле `scan` (app/api/scan.py),
// цели start_scan/stop_scan - право sources (app/http/scopes.py).

/// Право целей скана (app/http/scopes.py: start_scan и stop_scan - sources).
const String kScanScope = 'sources';
const String kRescanLabel = 'Переиндексировать';
const String kRescanTip = 'Пройти папки библиотеки и обновить индекс';
const String kScanCancelLabel = 'Отмена';
const String kAddSourceLabel = 'Добавить';
const String kAddSourceTip = 'Добавить плейлист или канал';

/// Полоса переиндексации: ход канона «Переиндексация done / total · path»
/// и сводка сервера после прогона (app.js:1252-1262).
const String kScanRunningPrefix = 'Переиндексация ';
const String kScanSlash = ' / ';
const String kScanPathPrefix = ' · ';

/// Ответ stop_scan без работы `{ok: false}` назван, а не проглочен: текст
/// клиентский (сервер причины не пишет), поэтому он в списке клиентских
/// подписей стража.
const String kScanNotRunning = 'переиндексация уже не идёт';

/// Подтверждение F5 (shortcuts.dart, §5.3), когда уже идёт скан или очередь:
/// горячая клавиша не запускает вторую работу поверх первой молча. Вход
/// диалога - «Отмена» (§3.8), «Переиндексировать» - та же цель _startScan,
/// что у кнопки меню.
const String kReindexConfirmTitle = 'Переиндексация';
const String kReindexConfirmScanText =
    'Переиндексация уже идёт - повторный запуск сервер отклонит. '
    'Всё равно запросить?';
const String kReindexConfirmQueueHead = 'В очереди ';
const String kReindexConfirmQueueTail =
    ': переиндексация может замедлить загрузку. Всё равно запустить?';

/// Отказ «Перенести…» без выделения - текст канона `openMigrate`
/// (ui_src/app.js:2362-2365: «Сначала выберите строки»).
const String kDiskNoSelection = 'Сначала выберите строки';

/// Пустая медиатека: подпись и сохранённый фильтр, а не пустой экран.
/// Редактор фильтра - следующий этап, поэтому фильтр назван сырой
/// спецификацией (поле оператор [значения], правила через «И»), а не
/// выдуманными человеческими подписями.
const String kLibraryEmptyText = 'ничего не подходит';
const String kLibraryFilterPrefix = 'фильтр: ';
const String kLibraryFilterNone = 'пустой - медиатека показывает все строки';
const String kLibraryFilterUnread = 'не прочитан: libraries_list не ответил';
/// Причина непрочитанного списка медиатек, когда ответ пришёл без поля.
const String kLibrariesNoField = 'ответ сервера без поля libraries';

/// Сортируемые колонки списка - тот же порядок, подписи, ключи и гейты,
/// что `LIST_COLS` в ui_src/app.js:3170 (колонка `check` без sortable в
/// сверке исключена - она не сортируется, это названо в страже). Запись:
/// подпись, ключ `ORDER_COLS` из app/repo.py (белый список сервера), имя
/// настройки-гейта или '' без гейта. Именованная форма записи `({...})` -
/// позиционная с именами полей в этом SDK не компилируется (названо прогоном
/// flutter analyze). Сверку порядка, ключей и гейтов ведёт
/// tools/check_flutter_mirror.py против ui_src/app.js и app/repo.py.
const List<({String label, String col, String gate})> kSortableColumns =
    <({String label, String col, String gate})>[
  (label: 'Статус', col: 'status', gate: ''),
  (label: 'Тип', col: 'media_kind', gate: 'col_media'),
  (label: 'Название', col: 'title', gate: ''),
  (label: 'Канал', col: 'channel', gate: ''),
  (label: 'Время', col: 'duration', gate: ''),
  (label: 'Дата', col: 'date', gate: ''),
  (label: 'Размер', col: 'size', gate: 'col_size'),
  (label: 'Просмотры', col: 'views', gate: 'col_views'),
  (label: 'Лайки', col: 'likes', gate: 'col_likes'),
  (label: 'Комменты', col: 'comments', gate: 'col_comments'),
  (label: 'Теги', col: 'tag', gate: 'col_tags'),
  (label: 'Синк', col: 'sync', gate: 'col_sync'),
];

// -- поповер «Колонки…» (UX-переработка L1) ------------------------------------
// 13 колонок списка = [kRowCells] (чекбокс выбора + 12 данных). Основные
// (Статус, Название, Канал, Время, Дата) и выбор строки не скрываются:
// строка без названия и выбора - не строка. Остальные семь - гейты `col_*`
// схемы настроек, по умолчанию выключенные; их значение пишется
// `save_setting` тем же ключом, что браузер (ui_src/app.js: `setting`).

/// Кнопка поповера и его подписи. «Основные / Полные / Свои» - пресеты
/// набора: первые два применяются, «Свои» только помечает набор, который не
/// совпал ни с одним пресетом.
const String kColumnsButtonLabel = 'Колонки…';
const String kColumnsMenuAria = 'Колонки списка';
const String kColumnsPresetMain = 'Основные';
const String kColumnsPresetFull = 'Полные';
const String kColumnsPresetCustom = 'Свои';
const String kColumnsSelectionLabel = 'Выбор строк';
const String kColumnsLockedHint = 'не скрывается';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get groupHeadersSelectedPrefix => AppI18n.text((l10n) => l10n.uiGroupHeadersSelectedPrefix, kGroupSelectedPrefix);
  static String get groupHeadersRowsSuffix => AppI18n.text((l10n) => l10n.uiGroupHeadersRowsSuffix, kGroupRowsSuffix);
  static String get groupHeadersToggleLabel => AppI18n.text((l10n) => l10n.uiGroupHeadersToggleLabel, kGroupToggleLabel);
  static String get peopleViewPeopleUnnamed => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleUnnamed, kPeopleUnnamed);
  static String get peopleViewPersonSearch => AppI18n.text((l10n) => l10n.uiPeopleViewPersonSearch, kPersonSearch);
  static String get peopleViewPeopleRightsPending => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleRightsPending, kPeopleRightsPending);
  static String get dedupeDialogDedupeToolbarLabel => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeToolbarLabel, kDedupeToolbarLabel);
  static String get dedupeDialogVerifyButton => AppI18n.text((l10n) => l10n.uiDedupeDialogVerifyButton, kVerifyButton);
  static String get migrateDialogMigrateToolbarLabel => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateToolbarLabel, kMigrateToolbarLabel);
  static String get repackDialogToolbarLabel => AppI18n.text((l10n) => l10n.uiRepackDialogToolbarLabel, kRepackToolbarLabel);
  static String get libraryFilterNoFieldPrefix => AppI18n.text((l10n) => l10n.uiLibraryFilterNoFieldPrefix, kFilterNoFieldPrefix);
  static String get libraryFilterSavedPrefix => AppI18n.text((l10n) => l10n.uiLibraryFilterSavedPrefix, kFilterSavedPrefix);
  static String get libraryFilterDeleted => AppI18n.text((l10n) => l10n.uiLibraryFilterDeleted, kFilterDeleted);
  static String get libraryTreeTreePoolLabel => AppI18n.text((l10n) => l10n.uiLibraryTreeTreePoolLabel, kTreePoolLabel);
  static String get libraryTreeCollectionTitlePrefix => AppI18n.text((l10n) => l10n.uiLibraryTreeCollectionTitlePrefix, kCollectionTitlePrefix);
  static String get libraryTreeCollectionCreatedPrefix => AppI18n.text((l10n) => l10n.uiLibraryTreeCollectionCreatedPrefix, kCollectionCreatedPrefix);
  static String get libraryTreeCollectionRenamedPrefix => AppI18n.text((l10n) => l10n.uiLibraryTreeCollectionRenamedPrefix, kCollectionRenamedPrefix);
  static String get libraryTreeCollectionAddedPrefix => AppI18n.text((l10n) => l10n.uiLibraryTreeCollectionAddedPrefix, kCollectionAddedPrefix);
  static String get bulkBarFromPrefix => AppI18n.text((l10n) => l10n.uiBulkBarFromPrefix, kFromPrefix);
  static String get bulkBarNoStorageText => AppI18n.text((l10n) => l10n.uiBulkBarNoStorageText, kNoStorageText);
  static String get bulkBarNoSettingsJump => AppI18n.text((l10n) => l10n.uiBulkBarNoSettingsJump, kNoSettingsJump);
  static String get bulkBarQueuedPrefix => AppI18n.text((l10n) => l10n.uiBulkBarQueuedPrefix, kQueuedPrefix);
  static String get btnStop => AppI18n.text((l10n) => l10n.btnStop, kCancelLabel);
  static String get bulkBarRemoveSuccessPrefix => AppI18n.text((l10n) => l10n.uiBulkBarRemoveSuccessPrefix, kRemoveSuccessPrefix);
  static String get bulkBarNoSelectionText => AppI18n.text((l10n) => l10n.uiBulkBarNoSelectionText, kNoSelectionText);
  static String get libraryTreeTreeUnnamed => AppI18n.text((l10n) => l10n.uiLibraryTreeTreeUnnamed, kTreeUnnamed);
  static String get libraryTreeCollectionCountPending => AppI18n.text((l10n) => l10n.uiLibraryTreeCollectionCountPending, kCollectionCountPending);
  static String get libraryTreeCollectionCreatePrompt => AppI18n.text((l10n) => l10n.uiLibraryTreeCollectionCreatePrompt, kCollectionCreatePrompt);
  static String get libraryTreeCollectionRenamePrompt => AppI18n.text((l10n) => l10n.uiLibraryTreeCollectionRenamePrompt, kCollectionRenamePrompt);
  static String get libraryTreeCollectionCreateAccept => AppI18n.text((l10n) => l10n.uiLibraryTreeCollectionCreateAccept, kCollectionCreateAccept);
  static String get libraryTreeCollectionRenameAccept => AppI18n.text((l10n) => l10n.uiLibraryTreeCollectionRenameAccept, kCollectionRenameAccept);
  static String get libraryTreeCollectionDeleted => AppI18n.text((l10n) => l10n.uiLibraryTreeCollectionDeleted, kCollectionDeleted);
  static String get libraryTreeCollectionDeleteCancelled => AppI18n.text((l10n) => l10n.uiLibraryTreeCollectionDeleteCancelled, kCollectionDeleteCancelled);
  static String get libraryTreeCollectionNoSelection => AppI18n.text((l10n) => l10n.uiLibraryTreeCollectionNoSelection, kCollectionNoSelection);
  static String get tabLibrary => AppI18n.text((l10n) => l10n.tabLibrary, kCrumbRoot);
  static String get libraryViewCrumbFolderOpen => AppI18n.text((l10n) => l10n.uiLibraryViewCrumbFolderOpen, kCrumbFolderOpen);
  static String get libraryViewFiltersToggleLabel => AppI18n.text((l10n) => l10n.uiLibraryViewFiltersToggleLabel, kFiltersToggleLabel);
  static String get libraryViewPeopleFilterTitle => AppI18n.text((l10n) => l10n.uiLibraryViewPeopleFilterTitle, kPeopleFilterTitle);
  static String get libraryViewFilterChipStatus => AppI18n.text((l10n) => l10n.uiLibraryViewFilterChipStatus, kFilterChipStatus);
  static String get libraryViewFilterChipRating => AppI18n.text((l10n) => l10n.uiLibraryViewFilterChipRating, kFilterChipRating);
  static String get libraryViewFilterChipMedia => AppI18n.text((l10n) => l10n.uiLibraryViewFilterChipMedia, kFilterChipMedia);
  static String get libraryViewFilterChipTag => AppI18n.text((l10n) => l10n.uiLibraryViewFilterChipTag, kFilterChipTag);
  static String get libraryViewFilterChipPeople => AppI18n.text((l10n) => l10n.uiLibraryViewFilterChipPeople, kFilterChipPeople);
  static String get libraryViewLibraryFilterPrefix => AppI18n.text((l10n) => l10n.uiLibraryViewLibraryFilterPrefix, kLibraryFilterPrefix);
  static String get libraryViewReindexConfirmQueueHead => AppI18n.text((l10n) => l10n.uiLibraryViewReindexConfirmQueueHead, kReindexConfirmQueueHead);
  static String get libraryViewReindexConfirmQueueTail => AppI18n.text((l10n) => l10n.uiLibraryViewReindexConfirmQueueTail, kReindexConfirmQueueTail);
  static String get libraryViewScanRunningPrefix => AppI18n.text((l10n) => l10n.uiLibraryViewScanRunningPrefix, kScanRunningPrefix);
  static String get libraryViewMoreActionsLabel => AppI18n.text((l10n) => l10n.uiLibraryViewMoreActionsLabel, kMoreActionsLabel);
  static String get libraryViewTreeShowLabel => AppI18n.text((l10n) => l10n.uiLibraryViewTreeShowLabel, kTreeShowLabel);
  static String get libraryViewTreeHideLabel => AppI18n.text((l10n) => l10n.uiLibraryViewTreeHideLabel, kTreeHideLabel);
  static String get libraryViewTreeCollapseLabel => AppI18n.text((l10n) => l10n.uiLibraryViewTreeCollapseLabel, kTreeCollapseLabel);
  static String get libraryViewTreeExpandLabel => AppI18n.text((l10n) => l10n.uiLibraryViewTreeExpandLabel, kTreeExpandLabel);
  static String get phSearch => AppI18n.text((l10n) => l10n.phSearch, kSearchHint);
  static String get libraryViewStatusFilterTitle => AppI18n.text((l10n) => l10n.uiLibraryViewStatusFilterTitle, kStatusFilterTitle);
  static String get libraryViewStatusFilterAny => AppI18n.text((l10n) => l10n.uiLibraryViewStatusFilterAny, kStatusFilterAny);
  static String get libraryViewRatingFilterTitle => AppI18n.text((l10n) => l10n.uiLibraryViewRatingFilterTitle, kRatingFilterTitle);
  static String get libraryViewMediaFilterTitle => AppI18n.text((l10n) => l10n.uiLibraryViewMediaFilterTitle, kMediaFilterTitle);
  static String get libraryViewLibTagsAria => AppI18n.text((l10n) => l10n.uiLibraryViewLibTagsAria, kLibTagsAria);
  static String get libraryViewLibTagsAll => AppI18n.text((l10n) => l10n.uiLibraryViewLibTagsAll, kLibTagsAll);
  static String get libraryViewLibTagsPending => AppI18n.text((l10n) => l10n.uiLibraryViewLibTagsPending, kLibTagsPending);
  static String get libraryViewPeopleFilterAnyMode => AppI18n.text((l10n) => l10n.uiLibraryViewPeopleFilterAnyMode, kPeopleFilterAnyMode);
  static String get libraryViewPeopleFilterAllMode => AppI18n.text((l10n) => l10n.uiLibraryViewPeopleFilterAllMode, kPeopleFilterAllMode);
  static String get libraryViewPeopleFilterUnread => AppI18n.text((l10n) => l10n.uiLibraryViewPeopleFilterUnread, kPeopleFilterUnread);
  static String get libraryViewPeopleFilterApply => AppI18n.text((l10n) => l10n.uiLibraryViewPeopleFilterApply, kPeopleFilterApply);
  static String get libraryViewPeopleFilterClear => AppI18n.text((l10n) => l10n.uiLibraryViewPeopleFilterClear, kPeopleFilterClear);
  static String get libraryViewLibraryNoMatches => AppI18n.text((l10n) => l10n.uiLibraryViewLibraryNoMatches, kLibraryNoMatches);
  static String get libraryViewLibraryNoMatchesHint => AppI18n.text((l10n) => l10n.uiLibraryViewLibraryNoMatchesHint, kLibraryNoMatchesHint);
  static String get libraryViewResetFiltersLabel => AppI18n.text((l10n) => l10n.uiLibraryViewResetFiltersLabel, kResetFiltersLabel);
  static String get libraryViewFiltersResetLabel => AppI18n.text((l10n) => l10n.uiLibraryViewFiltersResetLabel, kFiltersResetLabel);
  static String get libraryViewLibraryPoolEmpty => AppI18n.text((l10n) => l10n.uiLibraryViewLibraryPoolEmpty, kLibraryPoolEmpty);
  static String get libraryViewRowsUnread => AppI18n.text((l10n) => l10n.uiLibraryViewRowsUnread, kRowsUnread);
  static String get libraryViewJournalMoreLabel => AppI18n.text((l10n) => l10n.uiLibraryViewJournalMoreLabel, kJournalMoreLabel);
  static String get libraryViewJournalLessLabel => AppI18n.text((l10n) => l10n.uiLibraryViewJournalLessLabel, kJournalLessLabel);
  static String get libraryViewStatsUnread => AppI18n.text((l10n) => l10n.uiLibraryViewStatsUnread, kStatsUnread);
  static String get btnRescan => AppI18n.text((l10n) => l10n.btnRescan, kRescanLabel);
  static String get btnAdd => AppI18n.text((l10n) => l10n.btnAdd, kAddSourceLabel);
  static String get btnAddTip => AppI18n.text((l10n) => l10n.btnAddTip, kAddSourceTip);
  static String get libraryViewScanNotRunning => AppI18n.text((l10n) => l10n.uiLibraryViewScanNotRunning, kScanNotRunning);
  static String get libraryViewReindexConfirmTitle => AppI18n.text((l10n) => l10n.uiLibraryViewReindexConfirmTitle, kReindexConfirmTitle);
  static String get libraryViewReindexConfirmScanText => AppI18n.text((l10n) => l10n.uiLibraryViewReindexConfirmScanText, kReindexConfirmScanText);
  static String get libraryViewDiskNoSelection => AppI18n.text((l10n) => l10n.uiLibraryViewDiskNoSelection, kDiskNoSelection);
  static String get libraryViewLibraryEmptyText => AppI18n.text((l10n) => l10n.uiLibraryViewLibraryEmptyText, kLibraryEmptyText);
  static String get libraryViewLibraryFilterNone => AppI18n.text((l10n) => l10n.uiLibraryViewLibraryFilterNone, kLibraryFilterNone);
  static String get libraryViewLibraryFilterUnread => AppI18n.text((l10n) => l10n.uiLibraryViewLibraryFilterUnread, kLibraryFilterUnread);
  static String get libraryViewLibrariesNoField => AppI18n.text((l10n) => l10n.uiLibraryViewLibrariesNoField, kLibrariesNoField);
  static String get libraryViewColumnsButtonLabel => AppI18n.text((l10n) => l10n.uiLibraryViewColumnsButtonLabel, kColumnsButtonLabel);
  static String get libraryViewColumnsMenuAria => AppI18n.text((l10n) => l10n.uiLibraryViewColumnsMenuAria, kColumnsMenuAria);
  static String get libraryViewColumnsPresetMain => AppI18n.text((l10n) => l10n.uiLibraryViewColumnsPresetMain, kColumnsPresetMain);
  static String get libraryViewColumnsPresetFull => AppI18n.text((l10n) => l10n.uiLibraryViewColumnsPresetFull, kColumnsPresetFull);
  static String get libraryViewColumnsPresetCustom => AppI18n.text((l10n) => l10n.uiLibraryViewColumnsPresetCustom, kColumnsPresetCustom);
  static String get libraryViewColumnsSelectionLabel => AppI18n.text((l10n) => l10n.uiLibraryViewColumnsSelectionLabel, kColumnsSelectionLabel);
  static String get libraryViewColumnsLockedHint => AppI18n.text((l10n) => l10n.uiLibraryViewColumnsLockedHint, kColumnsLockedHint);
  static String get libraryTreeCollectionRemovedPrefix => AppI18n.text((l10n) => l10n.uiLibraryTreeCollectionRemovedPrefix, kCollectionRemovedPrefix);
}

/// Гейты необязательных колонок в порядке строки: пресеты и сохранение ходят
/// по ним, а не по выдуманному списку.
List<String> columnGates() => <String>[
      for (final cell in kRowCells)
        if (cell.gate.isNotEmpty) cell.gate,
    ];

/// Длительность в минуты:секунды - та же форма, что колонка списка окна.
String durationOf(Object? seconds) {
  final total = seconds is num ? seconds.toInt() : 0;
  if (total <= 0) return '—';
  final minutes = total ~/ 60;
  final rest = total % 60;
  return '$minutes:${rest.toString().padLeft(2, '0')}';
}

/// Глубокое равенство снимка poll: сервер собирает новый Map на каждый тик,
/// и сравнение по ссылке перестраивало бы экран впустую. Вложенные Map/List
/// сравниваются по содержимому, прочие значения - `==`. Одна реализация на
/// тик библиотеки (дерево, скан, stats) и тик счётчиков шапки (tabs.dart).
bool sameSnapshot(Object? a, Object? b) {
  if (identical(a, b)) return true;
  if (a is Map && b is Map) {
    if (a.length != b.length) return false;
    for (final Object? key in a.keys) {
      if (!b.containsKey(key) || !sameSnapshot(a[key], b[key])) return false;
    }
    return true;
  }
  if (a is List && b is List) {
    if (a.length != b.length) return false;
    for (int i = 0; i < a.length; i++) {
      if (!sameSnapshot(a[i], b[i])) return false;
    }
    return true;
  }
  return a == b;
}

/// Уровень сообщения канала статуса: цвет и значок строки.
enum _StatusLevel { info, warning, error }

/// Сообщение канала: источник (для журнала «Подробнее»), текст и уровень.
typedef _StatusEntry = ({String source, String text, _StatusLevel level});

/// Экран библиотеки: строки из живого фасада, дерево областей, полоса
/// медиатек, строка фильтров и один канал статуса с раскрываемым журналом.
class LibraryHome extends StatefulWidget {
  const LibraryHome({
    super.key,
    required this.facade,
    this.settings = const <String, Object?>{},
    this.opener,
    this.media,
    this.engineFactory,
    this.onOpenQueue,
  });

  final Facade facade;

  /// Снимок настроек из `get_initial`: гейты колонок (`col_*` - колонка
  /// скрыта только при значении `false`, как `colVisible` в ui_src/app.js)
  /// и сохранённый порядок (`sort_col`, `sort_dir`).
  final Map<String, Object?> settings;

  /// Открыватель адресов и нативных целей окна (W6): страница плеера
  /// `/watch/<id>` и адрес площадки - системный браузер; папка, файл и
  /// журнал - нативные цели (native.dart). По умолчанию - `BrowserOpener`
  /// (он же `NativeOpener`); тест подменяет его и сверяет точный URL/путь.
  final UrlOpener? opener;

  /// Байтовые маршруты сервера для экрана плеера (медиа, субтитры, обложки,
  /// HLS), ключ и пин. `null` - плеер назовёт отказ, а не откроет пустоту.
  final MediaAccess? media;

  /// Фабрика движка плеера; `null` - нативный mpv. Тест подменяет её фейком.
  final PlayerEngineFactory? engineFactory;

  /// Переход на вкладку «Очередь» (канон `switchTab("queue")` после постановки
  /// в очередь и цель «К очереди» карточки): вкладки окна живут выше
  /// библиотеки, поэтому действие передаётся колбэком; `null` - переход
  /// назвать нечем, и сводка остаётся на месте.
  final VoidCallback? onOpenQueue;

  @override
  State<LibraryHome> createState() => _LibraryHomeState();
}

class _LibraryHomeState extends State<LibraryHome> {
  List<Map<String, Object?>> _rows = const <Map<String, Object?>>[];
  int _total = 0;
  /// Ответ списка назвал строки (поле `rows` или `total`): только тогда
  /// пустой список - прочитанная пустота. Ответ без них не выдаётся пустой
  /// библиотекой (§8) - подпись [kRowsUnread].
  bool _rowsRead = false;
  /// Мультивыбор строк - тот же `state.selected` канона (`Set`, порядок
  /// вставки совпадает с `Array.from(state.selected)` в проводке целей -
  /// app.js:1467). Space на строке, чекбокс строки и галка «выбрать всё»
  /// ведут его вместе; выбор переживает перезагрузку страниц.
  final Set<int> _selected = <int>{};
  String? _error;
  String? _persistError;

  /// Журнал - отдельный лист: poll тикает каждые kPollIntervalMs, и строка
  /// журнала не должна перестраивать дерево и список (раньше каждый тик
  /// делал setState всего экрана). Пустой журнал не называется - строки
  /// «журнал пуст» нет (§8: заглушка не выдаётся за запись).
  final ValueNotifier<String> _journalLine = ValueNotifier<String>('');
  String? _notice;
  bool _loading = true;
  Timer? _poll;

  /// Панель фильтров и журнал свёрнуты по умолчанию: одна строка фильтров и
  /// один канал статуса остаются видимыми без панелей (§3 UX-аудита).
  bool _filtersOpen = false;
  bool _journalOpen = false;

  /// Курсор журнала из ответа poll (канон `state.since = snap.log_cursor`,
  /// app.js:1038): следующий тик просит только новые записи, а не весь
  /// журнал (до 2000 строк) каждые 500 мс. Тот же приём, что в sync_view.
  int _since = 0;

  /// Тик в полёте (канон `ticking`, app.js:1025-1027): медленный poll не
  /// наслаивается сам на себя.
  bool _pollReading = false;

  // -- фильтры списка (W6, паритет-1) -----------------------------------------

  /// Поле поиска и его коалесинг: текст уходит в `query` через
  /// [kSearchDebounceMs], как `debounce(..., 260)` канона.
  final TextEditingController _searchText = TextEditingController();

  /// Узлы фокуса командного слоя (§5.3, shortcuts.dart): `/` и Ctrl+F ведут
  /// в поле поиска, Ctrl+L - в область списка. Живут в состоянии, чтобы
  /// команда не создавала новый узел на каждое нажатие.
  final FocusNode _searchNode = FocusNode();
  final FocusNode _listNode = FocusNode();

  /// Контроллеры открытых меню toolbar и колонок: Esc закрывает сначала их
  /// (§5.3 «меню закрывается своим Esc»), а не панель под меню. Меню самой
  /// клавишу ловит, только когда фокус внутри него; фокус на кнопке-якоре
  /// ведёт закрытие этим контроллером.
  final MenuController _actionsController = MenuController();
  final MenuController _columnsController = MenuController();
  Timer? _searchDebounce;
  String _query = '';
  String _status = '';
  String _ratingMin = '';
  String _mediaKind = '';
  String _tag = '';

  /// Фильтр по людям: выбранные id и режим 'any' (хотя бы один) / 'all'
  /// (каждый). Уходят в каждый запрос страницы полями person_ids/person_mode.
  List<int> _personIds = <int>[];
  String _personMode = 'any';

  /// Люди для выбора в чипсе - ответ `people_list` под read; null - ещё не
  /// прочитан, отказ назван в [_peopleError] текстом сервера.
  List<Map<String, Object?>>? _peopleRows;
  String? _peopleError;

  /// Чипсы тегов библиотеки - ответ `tags_popular {limit: 40}`
  /// (app/api/library.py). null - ещё не прочитан (§8); отказ назван
  /// в [_tagsError] текстом сервера.
  List<Map<String, Object?>>? _tags;
  String? _tagsError;

  /// Снимок `poll.stats` (app/api/core.py: poll -> repo.stats): счётчики
  /// статусов у селекта и подписи шапки. Отсутствие поля оставляет прежний
  /// снимок - прочитанное не превращается в пустое (§8).
  Map<String, Object?>? _stats;

  /// Причина непрочитанной шапки: текст сервера или транспорта.
  String? _statsError;

  /// Текущая область списка - тот же `state.scope` канона (ui_src/app.js:44):
  /// `{"type": "pool"|"channel"|"playlist"|"collection"|"library", "id": int}`.
  /// Дерево ([LibraryTree]) меняет её выбором узла, `list_videos` получает её
  /// аргументом `scope` (app/repo.py: list_videos).
  Map<String, Object?> _scope = <String, Object?>{'type': 'pool'};

  /// Снимок дерева из poll (app/api/core.py: poll -> tree). null - ещё не
  /// прочитан: дерево называет это текстом, а не пустыми группами (§8).
  /// Отдельный слушатель: меняется только дерево (и заголовок папки), а не
  /// вся страница.
  final ValueNotifier<Map<String, Object?>?> _treeSnapshot =
      ValueNotifier<Map<String, Object?>?>(null);

  /// Снимок скана из poll (app/api/core.py: poll -> scan, app/api/scan.py):
  /// running/done/total/path во время прогона, summary после. null - сервер
  /// ещё не начинал скан (канон renderScan прячет полосу); пропавшее поле
  /// оставляет прежний снимок - прочитанное не превращается в пустое (§8).
  Map<String, Object?>? _scan;

  /// Медиатеки полосы чипсов и подписи пустой медиатеки - ответ
  /// `libraries_list` (app/api/libraries.py). null - ещё не прочитан (§8);
  /// отказ назван в [_librariesError] текстом сервера.
  List<Map<String, Object?>>? _libraries;
  String? _librariesError;

  /// Подпись снимка медиатек: состав `tree.libraries` (id/name/preset) и
  /// статусы пула. Изменилась (создание, удаление, скан, загрузка) - полоса
  /// перечитывает libraries_list: дерево счётчиков не отдаёт (навигация без
  /// COUNT), и чипсы не должны отставать от данных.
  String _librariesStamp = '';

  /// Права ключа (GET /whoami): плееру нужен `read` (путь файла читает
  /// `get_video`), отсутствие права называется текстом до вызова, а не
  /// молча уходит в 403.
  Access? _access;

  /// Хранилища для панели выделения: тот же `storages_list` под `read`,
  /// что карточка (app/gui.py); выбранное по умолчанию - тот же
  /// `defaultStorageId` канона (дефолт из ответа, иначе первое активное).
  List<Map<String, Object?>> _storages = const <Map<String, Object?>>[];
  String _storageId = '';

  /// Левое дерево (M1): на широком окне - постоянный рейл, свёрнутый кнопкой;
  /// на узком - выезжающая панель, открытая гамбургером. Два флага, потому
  /// что свёрнутый рейл широкого окна не должен открывать панель узкого.
  bool _railOpen = true;
  bool _drawerOpen = false;

  /// Узлы фокуса целей панели выделения: возврат фокуса на инициатор
  /// диалога после pop (§3.8, dialogLeave в ui_src/app.js:4810).
  final Map<String, FocusNode> _barNodes = <String, FocusNode>{};

  // Стек диалогов карточек: каждая карточка - свой маршрут, закрытие
  // возвращает к предыдущей (канон ведёт стек оверлеев по hidden,
  // ui_src/app.js:4825-4831). Счётчик, а не флаг: N вложенных карточек
  // не схлопываются в одну.
  int _cardOpen = 0;

  /// Строки, чьи карточки сейчас в стеке: их узлы фокуса не снимаются, пока
  /// диалог жив (инициатор обязан дожить до закрытия, §3.8).
  final List<int> _openRowIds = <int>[];

  /// Снимок mesh из poll (app/api/core.py: poll -> mesh): состояние запроса
  /// для строки карточки. Отсутствие поля оставляет прежний снимок (§8).
  Map<String, Object?>? _mesh;

  /// Узлы фокуса строк: возврат фокуса на инициатора после закрытия
  /// карточки (§3.8, `dialogLeave` в ui_src/app.js). Узлы принадлежат
  /// состоянию и переживают перерисовку строки; узел исчезнувшей из окна
  /// прокрутки строки не получает фокус - это названо текстом.
  final Map<int, FocusNode> _rowNodes = <int, FocusNode>{};
  int? _hoverId;
  int? _focusedId;

  /// Порядок сортировки: тот же тогл, что `toggleSort` в ui_src/app.js:3256 -
  /// та же колонка разворачивает направление, новая колонка начинает с
  /// `desc`; при пустой колонке сервер держит default order (uploaded_at
  /// DESC) - как браузерный клиент с `order: null`.
  String _sortCol = '';
  String _sortDir = 'desc';

  /// Вид библиотеки и размер плитки - те же `state.viewMode`/`state.tileSize`
  /// канона (app.js:67-68), приходят из снимка настроек `get_initial`
  /// (`view_mode`, `tile_size`; схемы и choices сверяет mirror-страж) и
  /// переживают перезапуск окна, как браузер.
  String _viewMode = 'list';
  String _tileSize = 'medium';

  /// Группировка музыкальной медиатеки (L1.1, упрощённо): заголовки
  /// «Артист → Альбом» строятся по ЗАГРУЖЕННЫМ строкам (group_headers.dart),
  /// свёрнутые группы держатся ключами. Настройкой не сохраняется - ключа в
  /// схеме нет, это презентация текущего списка, а не вид окна.
  bool _grouped = false;
  final Set<String> _collapsedGroups = <String>{};

  /// Локальные переключения колонок из поповера «Колонки…»: запись уходит на
  /// сервер, но снимок `get_initial` окно не перечитывает (onReload живёт у
  /// карточки настроек), поэтому шапка и строки читают снимок с наложенными
  /// переключениями и реагируют сразу. Внешнее изменение того же гейта
  /// (карточка настроек перечитала снимок) снимает наложение в
  /// [didUpdateWidget] - свежее значение сервера важнее прежнего локального.
  final Map<String, Object?> _columnOverrides = <String, Object?>{};

  /// Снимок настроек с переключениями колонок - один на кадр: строки, шапка и
  /// минимальная ширина читают его, а не собирают копию на каждую строку.
  late Map<String, Object?> _columns;

  /// Кэш и очередь обложек - тот же канон `thumbCache`/`thumbQueue`/
  /// `thumbTimer` (app.js:2989-3042): обложка спрашивается, только когда
  /// плитка появляется на экране (здесь - когда её строит `GridView.builder`,
  /// который рисует видимые ячейки), батчем до `kThumbBatchMax` ид и с
  /// коалесингом `kThumbDebounceMs`. Отсутствие в ответе кэшируется
  /// пустышкой, чтобы не спрашивать одно и то же на каждой прокрутке.
  final ThumbCache _thumbs = ThumbCache();
  final Set<int> _thumbQueue = <int>{};
  Timer? _thumbTimer;

  /// Id батчей, ответ которых ещё не пришёл (`await` идёт): повторная
  /// перерисовка не ставит тот же id в очередь повторно - канон снимает ids
  /// из `thumbQueue` до вызова (app.js:3024-3025), и пока ответ не пришёл
  /// `img` остаётся без src, а `data-vid` не возвращается в очередь до
  /// следующего появления на экране.
  final Set<int> _thumbInFlight = <int>{};

  /// Причина отказа обложек: канон `.catch` снимает ids из очереди молча
  /// (app.js:3038-3040) - здесь отказ назван текстом, молчания нет
  /// (расхождение формы названо).
  String? _thumbError;

  /// Узлы фокуса play-кнопок плиток: канон обходит чекбокс и play-кнопку
  /// плитки (`tabindex` у `.tile` нет), а цели переключателей вида строит
  /// `SegmentedButton` сам - именованный список их не покрывает (тот же факт
  /// шага 4 для ряда рейтинга).
  final Map<int, FocusNode> _playNodes = <int, FocusNode>{};

  /// Прокрутка списка строк: Home/End канона (bindGridItems app.js:7231-7237)
  /// ведут на первую/последнюю строку окна, и край нужно сначала показать -
  /// виртуализированный ListView строит только видимые строки.
  final ScrollController _listScroll = ScrollController();

  /// Горизонтальная прокрутка списка: канон держит минимальную ширину
  /// `--list-w` (applyListColumns app.js:3245-3251) и скроллит панель, а не
  /// сжимает колонки до нечитаемых. Шапка и строки живут в одном
  /// прокручиваемом полотне - колонки не расходятся.
  final ScrollController _hScroll = ScrollController();

  /// Обход Tab этого экрана: цель показывается ведущим краем (alignment 0),
  /// а не хвостовым (умолчание WidgetOrderTraversalPolicy - alignment 1).
  /// Строка списка шире окна (канонный минимум колонок со скроллом), и
  /// хвостовое выравнивание уводило горизонтальное полотно к правому краю,
  /// пряча название (подтверждено зондом адаптивности: смещение 594 из 594
  /// после первого же Tab). Для узкой цели шапки разница - только минимум
  /// прокрутки, нужный, чтобы её показать.
  final FocusTraversalPolicy _traversalPolicy = _LibraryTraversalPolicy();

  @override
  void initState() {
    super.initState();
    _refreshColumns();
    final col = widget.settings['sort_col'];
    _sortCol = col is String ? col : '';
    _sortDir = widget.settings['sort_dir'] == 'asc' ? 'asc' : 'desc';
    _viewMode = widget.settings['view_mode'] == 'grid' ? 'grid' : 'list';
    _tileSize = kTileSizes.containsKey(widget.settings['tile_size'])
        ? widget.settings['tile_size'] as String
        : 'medium';
    _loadFirst();
    _loadAccess();
    _loadStorages();
    _loadLibraries();
    _loadTags();
    _poll = Timer.periodic(Duration(milliseconds: kPollIntervalMs), (_) => _pollJournal());
  }

  @override
  void dispose() {
    _poll?.cancel();
    _searchDebounce?.cancel();
    _searchText.dispose();
    _searchNode.dispose();
    _listNode.dispose();
    _thumbTimer?.cancel();
    _journalLine.dispose();
    _treeSnapshot.dispose();
    _listScroll.dispose();
    _hScroll.dispose();
    for (final FocusNode node in _rowNodes.values) {
      node.dispose();
    }
    _rowNodes.clear();
    for (final FocusNode node in _barNodes.values) {
      node.dispose();
    }
    _barNodes.clear();
    for (final FocusNode node in _playNodes.values) {
      node.dispose();
    }
    _playNodes.clear();
    super.dispose();
  }

  /// Права ключа: отказ читается текстом и остаётся в `refusal` - молчания
  /// нет, как в `fetchAccess` браузера (401 называет привязку).
  Future<void> _loadAccess() async {
    try {
      final Access access = await widget.facade.access();
      setState(() => _access = access);
    } catch (error) {
      setState(() => _access = Access(refusal: 'права не прочитаны: $error'));
    }
  }

  /// Хранилища панели «Скачать»: цель `storages_list` под `read` (та же,
  /// что карточка шага 3); отказ называется текстом и select остаётся с
  /// честной подписью канона («нет хранилищ - добавьте в настройках»).
  Future<void> _loadStorages() async {
    try {
      final Map<String, Object?> res = await widget.facade.call('storages_list', null);
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        setState(() => _notice = 'хранилища не прочитаны: $refusal');
        return;
      }
      final List<Map<String, Object?>> active = activeStorages(res);
      setState(() {
        _storages = active;
        _storageId = defaultStorageId(res, active);
      });
    } on ApiFailure catch (failure) {
      setState(() => _notice = 'хранилища не прочитаны: ${failure.reason}');
    } catch (error) {
      setState(() => _notice = 'хранилища не прочитаны: $error');
    }
  }

  /// Медиатеки полосы чипсов и подписи пустой медиатеки: `libraries_list`
  /// домена app/api/libraries.py под правом read. Отказ называется текстом
  /// сервера, отсутствие поля - непрочитанным, а не пустым списком (§8).
  Future<void> _loadLibraries() async {
    try {
      final Map<String, Object?> res =
          await widget.facade.call('libraries_list', null);
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        if (mounted) setState(() => _librariesError = refusal);
        return;
      }
      final Object? raw = res['libraries'];
      if (raw is! List) {
        if (mounted) setState(() => _librariesError = _L10n.libraryViewLibrariesNoField);
        return;
      }
      final List<Map<String, Object?>> items = <Map<String, Object?>>[
        for (final Object? item in raw)
          if (item is Map) Map<String, Object?>.from(item),
      ];
      if (mounted) {
        setState(() {
          _libraries = items;
          _librariesError = null;
        });
      }
    } catch (error) {
      if (mounted) setState(() => _librariesError = '$error');
    }
  }

  /// Чипсы тегов общей библиотеки: `tags_popular {limit: 40}` - тот же вызов
  /// и лимит, что `renderLibTags` (ui_src/app.js:6037). Отказ сервера
  /// называется его текстом, ответ без поля `tags` - непрочитанным, а не
  /// пустой полосой (§8).
  Future<void> _loadTags() async {
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'tags_popular', <String, Object?>{'limit': kTagsPopularLimit});
      if (!mounted) return;
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        setState(() => _tagsError = refusal);
        return;
      }
      final Object? raw = res['tags'];
      if (raw is! List) {
        setState(() => _tagsError = '${_L10n.libraryFilterNoFieldPrefix} tags');
        return;
      }
      setState(() {
        _tags = <Map<String, Object?>>[
          for (final Object? item in raw)
            if (item is Map) Map<String, Object?>.from(item),
        ];
        _tagsError = null;
      });
    } catch (error) {
      if (mounted) setState(() => _tagsError = '$error');
    }
  }

  /// Люди для фильтра: `people_list` под правом read (app/api/faces.py).
  /// Отказ сервера называется его текстом, ответ без поля people -
  /// непрочитанным, а не пустым списком (§8).
  Future<void> _loadPeople() async {
    if (_peopleRows != null) return;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('people_list', null);
      if (!mounted) return;
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        setState(() => _peopleError = refusal);
        return;
      }
      final Object? raw = res['people'];
      if (raw is! List) {
        setState(() => _peopleError = '${_L10n.libraryFilterNoFieldPrefix} people');
        return;
      }
      setState(() {
        _peopleRows = <Map<String, Object?>>[
          for (final Object? item in raw)
            if (item is Map) Map<String, Object?>.from(item),
        ];
        _peopleError = null;
      });
    } catch (error) {
      if (mounted) setState(() => _peopleError = '$error');
    }
  }

  /// Подпись человека в фильтре: имя или «Без имени» (тот же текст, что у
  /// экрана людей), для непрочитанного списка - id.
  String _personLabel(int id) {
    for (final Map<String, Object?> person
        in _peopleRows ?? const <Map<String, Object?>>[]) {
      if (person['id'] is num && (person['id']! as num).toInt() == id) {
        final String name = '${person['name'] ?? ''}'.trim();
        return name.isEmpty ? _L10n.peopleViewPeopleUnnamed : name;
      }
    }
    return '$id';
  }

  /// Чип «Люди»: мультивыбор и режим any/all; «Применить» отправляет оба поля
  /// в list_videos, «Очистить» снимает фильтр. Право read подписано до
  /// запроса people_list; отказ бэкенка называется текстом.
  Future<void> _pickPeople() async {
    final Access access = _access ?? Access(
        refusal: _L10n.peopleViewPeopleRightsPending);
    if (!access.has(kPeopleReadScope)) {
      setState(() => _peopleError = access.denial(kPeopleReadScope));
      return;
    }
    await _loadPeople();
    if (!mounted) return;
    final Set<int> selected = _personIds.toSet();
    String mode = _personMode;
    String query = '';
    final bool? applied = await showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => StatefulBuilder(
        builder: (BuildContext context, StateSetter setDialogState) {
          final String needle = query.trim().toLowerCase();
          final List<Map<String, Object?>> filtered =
              <Map<String, Object?>>[
            for (final Map<String, Object?> person
                in _peopleRows ?? const <Map<String, Object?>>[])
              if (needle.isEmpty ||
                  _personLabel(person['id'] is num
                          ? (person['id']! as num).toInt()
                          : 0)
                      .toLowerCase()
                      .contains(needle))
                person,
          ];
          return DialogScaffold(
            title: _L10n.libraryViewPeopleFilterTitle,
            exitName: 'close',
            body: (BuildContext context, DialogTrap trap) => <Widget>[
              if (_peopleRows == null)
                Text(_peopleError ?? _L10n.libraryViewPeopleFilterUnread,
                    style: Theme.of(context).textTheme.bodySmall)
              else ...<Widget>[
                TextField(
                  key: ValueKey<String>('people-picker-search'),
                  onChanged: (String value) =>
                      setDialogState(() => query = value),
                  decoration: InputDecoration(hintText: _L10n.peopleViewPersonSearch),
                ),
                SizedBox(height: kMetrics.s2),
                SegmentedButton<String>(
                  segments: <ButtonSegment<String>>[
                    ButtonSegment<String>(
                        value: 'any', label: Text(_L10n.libraryViewPeopleFilterAnyMode)),
                    ButtonSegment<String>(
                        value: 'all', label: Text(_L10n.libraryViewPeopleFilterAllMode)),
                  ],
                  selected: <String>{mode},
                  showSelectedIcon: false,
                  onSelectionChanged: (Set<String> next) =>
                      setDialogState(() => mode = next.first),
                ),
                for (final Map<String, Object?> person in filtered)
                  CheckboxListTile(
                    key: ValueKey<String>('people-picker-${person['id']}'),
                    value: selected.contains(person['id'] is num
                        ? (person['id']! as num).toInt()
                        : 0),
                    controlAffinity: ListTileControlAffinity.leading,
                    contentPadding: EdgeInsets.zero,
                    onChanged: (bool? value) => setDialogState(() {
                      final int id = person['id'] is num
                          ? (person['id']! as num).toInt()
                          : 0;
                      if (value == true) {
                        selected.add(id);
                      } else {
                        selected.remove(id);
                      }
                    }),
                    title: Text(_personLabel(person['id'] is num
                        ? (person['id']! as num).toInt()
                        : 0)),
                  ),
              ],
            ],
            actions: (BuildContext context, DialogTrap trap) =>
                <Widget>[
              FilledButton(
                key: const ValueKey<String>('people-picker-apply'),
                onPressed: _peopleRows == null
                    ? null
                    : () => Navigator.of(dialogContext).pop(true),
                child: Text(_L10n.libraryViewPeopleFilterApply),
              ),
              TextButton(
                key: const ValueKey<String>('people-picker-clear'),
                onPressed: () {
                  selected.clear();
                  Navigator.of(dialogContext).pop(true);
                },
                child: Text(_L10n.libraryViewPeopleFilterClear),
              ),
            ],
          );
        },
      ),
    );
    if (applied != true || !mounted) return;
    setState(() {
      _personIds = selected.toList()..sort();
      _personMode = mode;
    });
    _applyFilters();
  }

  /// Печать снимка медиатек изменилась - перечитать `libraries_list`:
  /// дерево отдаёт только узлы навигации (id/name/preset), а счётчики и
  /// ошибки фильтра живут в libraries_list (единственный источник COUNT).
  /// Статусы пула входят в печать: скан добавляет строки, загрузка меняет их
  /// статус - COUNT фильтра медиатеки мог измениться, а tree.libraries того
  /// же состава. `total` отдельно не нужен: repo.stats считает его суммой
  /// by_status, и без статусов он не меняется.
  void _syncLibrariesFromTree(Map<String, Object?> tree) {
    final Object? raw = tree['libraries'];
    final StringBuffer stamp = StringBuffer(raw is List
        ? raw.map((Object? node) => node is Map
            ? '${node['id']}:${node['name']}:${node['preset']}'
            : '').join('|')
        : '');
    final Object? pool = tree['pool'];
    final Object? byStatus = pool is Map ? pool['by_status'] : null;
    if (byStatus is Map) {
      final List<String> keys =
          byStatus.keys.map((Object? key) => '$key').toList()..sort();
      for (final String key in keys) {
        stamp.write('|$key:${byStatus[key]}');
      }
    }
    final String value = stamp.toString();
    if (value == _librariesStamp) return;
    _librariesStamp = value;
    _loadLibraries();
  }

  /// Узел фокуса цели панели (создаётся один раз на подпись).
  FocusNode _barNode(String name) => _barNodes.putIfAbsent(name, () => FocusNode());

  /// Узел фокуса строки по её id (создаётся один раз на строку).
  FocusNode _rowNode(int id) => _rowNodes.putIfAbsent(id, () => FocusNode());

  /// Узлы строк, которых больше нет в списке: снимаются (кроме открытой
  /// карточки - её инициатор обязан дожить до закрытия).
  void _dropStaleNodes() {
    final live = _rows.map((row) => row['id'] is num
        ? (row['id'] as num).toInt()
        : null).toSet();
    for (final id in _rowNodes.keys.toList()) {
      if (live.contains(id) || _openRowIds.contains(id)) continue;
      _rowNodes.remove(id)?.dispose();
    }
    // Play-кнопки плиток живут теми же id: узел исчезнувшей строки снимается,
    // иначе фокус уходил бы в disposed узел (тот же факт прогона шага 3).
    for (final id in _playNodes.keys.toList()) {
      if (live.contains(id) || _openRowIds.contains(id)) continue;
      _playNodes.remove(id)?.dispose();
    }
  }

  /// Вход в список с клавиатуры: первая строка получает фокус, как roving
  /// tabindex в `renderGridRows` (ui_src/app.js держит tabindex="0" на одной
  /// строке). Различие формы названо: в CSS обход строк ведёт ↑↓ и roving
  /// tabindex (Tab уходит из грида), здесь каждая строка в обходе Tab, а ↑↓
  /// работают default traversal-ом; roving tabindex и грид-роли
  /// (`role="gridcell"`) не перенесены - Semantics Flutter читает строку одним
  /// узлом, форма названа расхождением.
  void _rovingFocus() {
    if (_cardOpen > 0 || _focusedId != null || _rows.isEmpty) return;
    // Фокус в поле поиска или другом контроле шапки: строку не перехватываем,
    // иначе перезагрузка после debounce уводила бы фокус из набираемого поля
    // (канон фокус на строки не переносит; roving здесь - вход в список).
    final FocusNode? current = FocusManager.instance.primaryFocus;
    if (current != null && current is! FocusScopeNode &&
        !_rowNodes.containsValue(current)) {
      return;
    }
    final first = _rows.first;
    if (first['id'] is! num) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      // Узел первой строки стоит в focus-дереве только когда строка смонтирована
      // (ListView виртуализирует): `parent != null` - публичный признак,
      // `attached` в этом SDK нет (найдено flutter analyze).
      final node = _rowNodes[first['id'] as int];
      if (node != null && node.parent != null) node.requestFocus();
    });
  }

  /// Настройки -> состояние списка, как `syncSortAndCols` в
  /// ui_src/app.js:3273: снимок из `get_initial` приходит асинхронно, и
  /// сохранённый порядок применяется к первому запросу перезагрузкой
  /// страниц (страницы под новым порядком не имеют смысла).
  @override
  void didUpdateWidget(LibraryHome oldWidget) {
    super.didUpdateWidget(oldWidget);
    // Новый фасад (тест подменяет транспорт; в production-окне фасад не
    // меняется): снимок настроек и права перечитываются - экран не должен
    // держать права и порядок от другого бэкенда.
    if (widget.facade != oldWidget.facade) {
      setState(() {
        _access = null;
        _notice = null;
        _selected.clear();
        _storages = const <Map<String, Object?>>[];
        _storageId = '';
        // Дерево и область принадлежат фасаду: снимок прежнего сервера не
        // имеет смысла (id папок другого бэкенда увели бы список в пустоту).
        _scope = <String, Object?>{'type': 'pool'};
        _treeSnapshot.value = null;
        // Строки прежнего сервера не прочитаны новым: пустота не выдумывается.
        _rowsRead = false;
        // Курсор журнала принадлежит прежнему серверу: с нуля читается его журнал.
        _since = 0;
        // Скан прежнего сервера не имеет смысла: ход чужого прогона остался бы.
        _scan = null;
        // Полоса медиатек принадлежит фасаду: чужие id открыли бы не ту область.
        _libraries = null;
        _librariesError = null;
        _librariesStamp = '';
        // Обложки принадлежат фасаду: кэш и очередь прежнего транспорта не
        // имеют смысла (битые id остались бы пустышками навсегда).
        _thumbs.clear();
        _thumbQueue.clear();
        _thumbInFlight.clear();
        _thumbError = null;
        // Фильтры и теги принадлежат фасаду: чужой запрос/тег отсекал бы
        // строки нового сервера, а чипсы называли бы чужие теги.
        _searchDebounce?.cancel();
        _searchText.text = '';
        _query = '';
        _status = '';
        _ratingMin = '';
        _mediaKind = '';
        _tag = '';
        _personIds = <int>[];
        _personMode = 'any';
        _tags = null;
        _tagsError = null;
        // Люди прежнего сервера тоже не имеют смысла: список перечитается.
        _peopleRows = null;
        _peopleError = null;
        // Счётчики прежнего сервера не имеют смысла.
        _stats = null;
        // Панели прежнего экрана не сохраняются: фильтры и журнал сброшены.
        _filtersOpen = false;
        _journalOpen = false;
        // Группировка принадлежит прежним строкам: ключи групп чужого набора
        // не имеют смысла.
        _grouped = false;
        _collapsedGroups.clear();
        // Переключения колонок принадлежат прежнему серверу: его значения
        // не имеют смысла, снимок нового читается как есть.
        _columnOverrides.clear();
        _refreshColumns();
      });
      _loadFirst();
      _loadAccess();
      _loadStorages();
      _loadLibraries();
      _loadTags();
      return;
    }
    final col = widget.settings['sort_col'];
    final newCol = col is String ? col : '';
    final newDir = widget.settings['sort_dir'] == 'asc' ? 'asc' : 'desc';
    if (newCol != _sortCol || newDir != _sortDir) {
      setState(() {
        _sortCol = newCol;
        _sortDir = newDir;
      });
      _loadFirst();
    }
    // Вид и размер плитки - `applyViewState` канона (app.js:2974-2985):
    // разметка меняется без перезагрузки строк (порядок запроса тот же), и
    // кэш обложек сохраняется - превью уже прочитаны с диска.
    final mode = widget.settings['view_mode'] == 'grid' ? 'grid' : 'list';
    final size = kTileSizes.containsKey(widget.settings['tile_size'])
        ? widget.settings['tile_size'] as String
        : 'medium';
    if (mode != _viewMode || size != _tileSize) {
      setState(() {
        _viewMode = mode;
        _tileSize = size;
      });
    }
    // Колонки: внешнее изменение гейта (карточка настроек перечитала
    // снимок) снимает локальное наложение - свежее значение сервера важнее
    // прежнего переключения поповера.
    bool columnsChanged = false;
    for (final String gate in columnGates()) {
      if (widget.settings[gate] == oldWidget.settings[gate]) continue;
      _columnOverrides.remove(gate);
      columnsChanged = true;
    }
    if (columnsChanged) setState(_refreshColumns);
  }

  /// Аргумент `order` для `list_videos` - та же форма, что `ensureRange` в
  /// ui_src/app.js:3308: ключ присутствует всегда, `null` при пустой
  /// колонке (сервер тогда держит `uploaded_at DESC NULLS LAST`).
  Map<String, Object?>? _orderArg() => _sortCol.isEmpty
      ? null
      : <String, Object?>{'col': _sortCol, 'dir': _sortDir};

  /// Фильтры списка - те же поля запроса `ensureRange`
  /// (ui_src/app.js:3348-3356): ключи присутствуют всегда, пустое значение
  /// сервер читает как «без фильтра» (app/api/library.py: `request.get(...)
  /// or ...`). `rating_min` - строка селекта канона (сервер приводит к int).
  Map<String, Object?> _filterArgs() {
    return <String, Object?>{
      'status': _status,
      'query': _query,
      'rating_min': _ratingMin.isEmpty ? null : _ratingMin,
      'tag': _tag,
      'media_kind': _mediaKind,
      // Люди: пустой список сервер читает как «без фильтра»
      // (app/api/library.py: person_ids=request.get(...) or None), режим -
      // 'any'/'all' (app/repo.py).
      'person_ids': _personIds,
      'person_mode': _personMode,
    };
  }

  Future<void> _loadFirst() async {
    setState(() => _loading = true);
    try {
      final res = await widget.facade.call('list_videos', <String, Object?>{
        'scope': _scope,
        // Взрослое - только на своей вкладке (P2, канон ensureRange
        // app.js:3349): общий список не зависит от вкладки 18+.
        'exclude_adult': true,
        ..._filterArgs(),
        'offset': 0, 'limit': kPageLimit, 'order': _orderArg(),
      });
      final refusal = _refusalOf(res);
      if (refusal != null) {
        setState(() {
          _error = refusal;
          _loading = false;
        });
        return;
      }
      setState(() {
        _rows = _rowsOf(res);
        _total = res[kTotalKey] is num ? (res[kTotalKey] as num).toInt() : _rows.length;
        _rowsRead = res[kRowsKey] is List;
        _error = null;
        _loading = false;
      });
      _dropStaleNodes();
      _rovingFocus();
    } catch (error) {
      setState(() {
        _error = 'список не загружен: $error';
        _loading = false;
      });
    }
  }

  Future<void> _loadMore() async {
    final offset = _rows.length;
    if (offset >= _total) return;
    try {
      final res = await widget.facade.call('list_videos', <String, Object?>{
        'scope': _scope,
        // Взрослое - только на своей вкладке (P2, канон app.js:3349).
        'exclude_adult': true,
        ..._filterArgs(),
        'offset': offset, 'limit': kPageLimit, 'order': _orderArg(),
      });
      final refusal = _refusalOf(res);
      if (refusal != null) {
        setState(() => _error = refusal);
        return;
      }
      setState(() {
        _rows = <Map<String, Object?>>[..._rows, ..._rowsOf(res)];
        _error = null;
      });
      _dropStaleNodes();
    } catch (error) {
      setState(() => _error = 'следующая страница не загружена: $error');
    }
  }

  /// Тогл сортировки - поведение `toggleSort` из ui_src/app.js:3256: та же
  /// колонка разворачивает направление, новая - начинает с `desc`. Страницы
  /// под новым порядком не имеют смысла, поэтому первая страница
  /// перезагружается; выбор живёт в настройках и переживает перезапуск -
  /// `save_setting` `sort_col`/`sort_dir` тем же ключом, что браузер.
  Future<void> _toggleSort(String col) async {
    final same = _sortCol == col;
    final dir = (same && _sortDir == 'desc') ? 'asc' : 'desc';
    setState(() {
      _sortCol = col;
      _sortDir = dir;
    });
    await _loadFirst();
    await _persistSort(col, dir);
  }

  /// Сохранение порядка. Читателю ключ `save_setting` сервер отказывает
  /// (403 «не выдан скоуп server_config» или отказ внутри 200): локальный
  /// порядок остаётся применённым к запросу, а отказ называется текстом -
  /// молчания нет.
  Future<void> _persistSort(String col, String dir) async {
    final refusals = <String>[];
    for (final entry in <Map<String, Object?>>[
      <String, Object?>{'key': 'sort_col', 'value': col},
      <String, Object?>{'key': 'sort_dir', 'value': dir},
    ]) {
      try {
        final res = await widget.facade.call('save_setting', entry);
        final refusal = _refusalOf(res);
        if (refusal != null) refusals.add(refusal);
      } catch (error) {
        refusals.add('$error');
      }
    }
    setState(() => _persistError = refusals.isEmpty
        ? null
        : 'порядок применён к списку, но не сохранён в настройках: '
            '${refusals.join('; ')}');
  }

  /// Узел фокуса play-кнопки плитки (тот же приём, что узлы строк: узел
  /// переживает перерисовку, узел исчезнувшей строки снимается).
  FocusNode _playNode(int id) {
    final FocusNode? existing = _playNodes[id];
    if (existing != null) return existing;
    final FocusNode created = FocusNode();
    _playNodes[id] = created;
    return created;
  }

  /// Переключение вида библиотеки - тот же канон (`view-list-btn`/
  /// `view-grid-btn`, app.js:7210-7215: `save_setting` пишется только при
  /// изменении, иначе вызова нет). Разметка меняется сразу, отказ записи
  /// называется текстом - вид остаётся применённым к списку.
  Future<void> _setViewMode(String mode) async {
    final String value = mode == 'grid' ? 'grid' : 'list';
    if (value == _viewMode) return;
    setState(() => _viewMode = value);
    await _persistSetting('view_mode', value, 'вид применён к списку, '
        'но не сохранён в настройках');
  }

  /// Размер плитки - тот же канон (`.size-btn`, app.js:7216-7223: пишется
  /// только при изменении; `tile_size` действует в режиме плитки, и колонок
  /// столько, сколько влезло - ширину окна решает `tileCols`, не настройка).
  Future<void> _setTileSize(String size) async {
    if (!kTileSizes.containsKey(size) || size == _tileSize) return;
    setState(() => _tileSize = size);
    // Кэш обложек не зависит от размера: прочитанные data-URI те же файлы,
    // только в другой ячейке (канон thumbCache держит по id, не по размеру).
    await _persistSetting('tile_size', size, 'размер плитки применён, '
        'но не сохранён в настройках');
  }

  /// Запись одной настройки (`save_setting` тем же ключом, что браузер:
  /// app.js `saveSetting`; читателю ключа сервер отказывает - отказ
  /// называется текстом, локальное значение остаётся применённым).
  Future<void> _persistSetting(String key, String value, String note) async {
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'save_setting', <String, Object?>{'key': key, 'value': value});
      final String? refusal = _refusalOf(res);
      setState(() => _persistError = refusal == null
          ? null
          : '$note: $refusal');
    } catch (error) {
      setState(() => _persistError = '$note: $error');
    }
  }

  // -- колонки списка (поповер «Колонки…») ------------------------------------

  /// Снимок настроек с локальными переключениями колонок.
  void _refreshColumns() {
    _columns = <String, Object?>{...widget.settings, ..._columnOverrides};
  }

  /// Колонка видима: тот же канон `colVisible` - скрыта только явным false.
  bool _columnOn(String gate) => _columns[gate] != false;

  /// Текущий пресет набора: «Полные» - все необязательные колонки включены,
  /// «Основные» - все выключены, иначе «Свои».
  String get _columnPreset {
    final List<String> gates = columnGates();
    if (gates.every(_columnOn)) return 'full';
    if (gates.every((String gate) => !_columnOn(gate))) return 'main';
    return 'custom';
  }

  /// Переключение одной колонки: список и шапка меняются сразу, гейт
  /// `col_*` пишется на сервер тем же ключом, что браузер.
  Future<void> _setColumn(String gate, bool on) async {
    if (_columnOn(gate) == on) return;
    setState(() {
      _columnOverrides[gate] = on;
      _refreshColumns();
    });
    await _persistColumns(<String, bool>{gate: on});
  }

  /// Пресет набора: «Основные» выключает необязательные колонки, «Полные»
  /// включает; «Свои» - метка набора, действия нет. Пишутся только
  /// изменённые гейты (одинаковое значение настройку не пишет, как app.js).
  Future<void> _applyColumnPreset(String preset) async {
    if (preset == 'custom') return;
    final bool on = preset == 'full';
    final Map<String, bool> changed = <String, bool>{};
    setState(() {
      for (final String gate in columnGates()) {
        if (_columnOn(gate) == on) continue;
        _columnOverrides[gate] = on;
        changed[gate] = on;
      }
      _refreshColumns();
    });
    if (changed.isEmpty) return;
    await _persistColumns(changed);
  }

  /// Запись гейтов колонок через `save_setting` (тот же ключ, что браузер).
  /// Читателю сервер отказывает - отказ называется текстом сервера, а
  /// переключение остаётся применённым к списку: молчания нет.
  Future<void> _persistColumns(Map<String, bool> values) async {
    final List<String> refusals = <String>[];
    for (final MapEntry<String, bool> entry in values.entries) {
      try {
        final Map<String, Object?> res = await widget.facade.call(
            'save_setting',
            <String, Object?>{'key': entry.key, 'value': entry.value});
        final String? refusal = _refusalOf(res);
        if (refusal != null) refusals.add('${entry.key}: $refusal');
      } catch (error) {
        refusals.add('${entry.key}: $error');
      }
    }
    if (!mounted) return;
    setState(() => _persistError = refusals.isEmpty
        ? null
        : 'колонки применены к списку, но не сохранены в настройках: '
            '${refusals.join('; ')}');
  }

  /// Обложка строки для плитки: кэш читается по id (тот же канон
  /// `paintCachedThumbs`), `has_thumb == false` - заглушка без запроса
  /// (`tileHtml` app.js:3535-3538: обложку рисует только когда файл есть),
  /// отсутствующая в кэше обложка ставится в очередь и спрашивается батчем.
  /// Возвращает `(bytes, awaiting)`.
  ({Uint8List? bytes, bool awaiting}) _thumbFor(Map<String, Object?> row) {
    final Object? rawId = row['id'];
    if (rawId is! num) return (bytes: null, awaiting: false);
    final int id = rawId.toInt();
    if (row['has_thumb'] != true) return (bytes: null, awaiting: false);
    if (_thumbs.has(id)) return (bytes: _thumbs.of(id), awaiting: false);
    if (_thumbInFlight.contains(id)) return (bytes: null, awaiting: true);
    _thumbQueue.add(id);
    // Тот же коалесинг канона (`scheduleThumbLoad` app.js:3020-3042):
    // плитки, появившиеся в одном кадре, спрашиваются одним вызовом;
    // timer ставится один раз на кадр.
    _thumbTimer ??= Timer(Duration(milliseconds: kThumbDebounceMs), () {
      _thumbTimer = null;
      _flushThumbBatch();
    });
    return (bytes: null, awaiting: true);
  }

  /// Батч обложек: ids снимаются из очереди до вызова (тот же канон
  /// app.js:3024-3025), не больше `kThumbBatchMax` за раз - сверх лимита
  /// бэкенд отказывает текстом (`app/gui.py:3232-3234`), и очередь дробится
  /// следующим батчем. Ответ `{thumbs: {id: data-URI}}` кладётся в LRU-кэш;
  /// чего в ответе нет - пустышка («нет обложки»), чтобы не спрашивать
  /// повторно. Отказ назван текстом (канон `.catch` снимает ids молча -
  /// расхождение формы названо).
  Future<void> _flushThumbBatch() async {
    if (_thumbQueue.isEmpty) return;
    final List<int> ids = _thumbQueue.take(kThumbBatchMax).toList();
    for (final int id in ids) {
      _thumbQueue.remove(id);
      _thumbInFlight.add(id);
    }
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'get_thumbs', <String, Object?>{'ids': ids});
      final String? refusal = _refusalOf(res);
      setState(() {
        for (final int id in ids) {
          _thumbInFlight.remove(id);
        }
        if (refusal != null) {
          // Отказ назван текстом (канон `.catch` снимает ids молча и держит
          // img без src - расхождение формы названо). Пустышка кэшируется,
          // чтобы отказ не спрашивался на каждой перерисовке кадра: плитка
          // называется заглушкой «нет обложки» вместе с текстом отказа.
          _thumbError = 'обложки не прочитаны: $refusal';
          for (final int id in ids) {
            _thumbs.remember(id, null);
          }
          return;
        }
        final Object? raw = res['thumbs'];
        final Map<Object?, Object?> thumbs =
            raw is Map ? raw : const <Object?, Object?>{};
        _thumbError = null;
        for (final int id in ids) {
          final Object? uri = thumbs['$id'] ?? thumbs[id];
          _thumbs.remember(id, decodeThumbDataUri(uri));
        }
      });
    } catch (error) {
      setState(() {
        for (final int id in ids) {
          _thumbInFlight.remove(id);
          _thumbs.remember(id, null);
        }
        _thumbError = 'обложки не прочитаны: $error';
      });
    }
  }

  /// Тик poll: журнал и дерево - свои слушатели, скан - setState только
  /// при изменении, mesh - без перестройки (его читает открытая карточка).
  Future<void> _pollJournal() async {
    if (_pollReading) return;
    _pollReading = true;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('poll', <String, Object?>{'since': _since});
      if (!mounted) return;
      final Object? cursor = res['log_cursor'];
      if (cursor is num) _since = cursor.toInt();
      // Отказ снимка (транспорт или права) называется его текстом, как
      // `$("status").textContent = snap.error` канона (app.js:1052-1057):
      // пустой снимок не выдумывается.
      final Object? failure = res['error'];
      if (failure is String && failure.isNotEmpty) {
        _journalLine.value = failure;
        if (mounted) setState(() => _statsError = failure);
        return;
      }
      final List<String> logs =
          (res['logs'] as List?)?.cast<String>() ?? const <String>[];
      // Курсор отдаёт только новые записи: пустая дельта не значит пустой
      // журнал - последняя прочитанная строка остаётся.
      if (logs.isNotEmpty) _journalLine.value = logs.last;
      final Object? tree = res[kTreeKey];
      final Map<String, Object?>? snapshot =
          tree is Map ? Map<String, Object?>.from(tree) : null;
      // Дерево приходит тем же снимком (app/api/core.py: poll -> tree);
      // отсутствие поля оставляет прежний снимок: прочитанное не
      // превращается в пустое (§8). Новый Map того же содержимого не
      // перестраивает дерево: сравнивается снимок, а не ссылка.
      if (snapshot != null &&
          !sameSnapshot(snapshot, _treeSnapshot.value)) {
        _treeSnapshot.value = snapshot;
        _syncLibrariesFromTree(snapshot);
      }
      // Скан - тот же снимок poll: null канона (прогона не было) гасит
      // полосу, а отсутствие поля оставляет прежний ход.
      final bool hasScan = res.containsKey('scan');
      if (hasScan) {
        final Object? scan = res['scan'];
        final Map<String, Object?>? next =
            scan is Map ? Map<String, Object?>.from(scan) : null;
        if (!sameSnapshot(next, _scan)) setState(() => _scan = next);
      }
      // Mesh-запрос строки (канон state.mesh): карточка читает его при
      // открытии; на экране его нет - перестройка не нужна.
      final Object? mesh = res['mesh'];
      if (mesh is Map) _mesh = Map<String, Object?>.from(mesh);
      // Счётчики шапки и фильтра статусов - тот же снимок stats (канон
      // renderStats/app.js:1215-1231). Отсутствие поля оставляет прежний
      // снимок: прочитанное не превращается в пустое (§8).
      final Object? stats = res['stats'];
      if (stats is Map) {
        final Map<String, Object?> snapshot = Map<String, Object?>.from(stats);
        if (!sameSnapshot(snapshot, _stats) || _statsError != null) {
          setState(() {
            _stats = snapshot;
            _statsError = null;
          });
        }
      }
    } catch (error) {
      if (mounted) _journalLine.value = 'журнал не прочитан: $error';
    } finally {
      _pollReading = false;
    }
  }

  /// Выбор области в дереве - тот же обработчик, что click по `.tree-item`
  /// канона (ui_src/app.js:2849-2859): страницы прежней области
  /// сбрасываются, список перечитывается с `scope`, выделение очищается
  /// (id другого набора в очереди ничего не значат).
  void _selectScope(Map<String, Object?> scope) {
    if (scopeKey(scope) == scopeKey(_scope)) return;
    _openScope(scope);
  }

  /// Открыть область: загруженные страницы прежней области не имеют смысла
  /// под новым фильтром (канон `state.pages = {}` app.js:2853) - список
  /// чистится и перечитывается первой страницей; отказ сервера покажется
  /// пустым списком с его текстом, а не чужими строками.
  void _openScope(Map<String, Object?> scope) {
    setState(() {
      _scope = Map<String, Object?>.from(scope);
      _selected.clear();
      _rows = const <Map<String, Object?>>[];
      _total = 0;
      // Выбор узла на узком окне закрывает выезжающую панель: список снова
      // виден целиком (на широком флаг и так false).
      _drawerOpen = false;
    });
    _loadFirst();
  }

  /// Имя узла текущей области из снимка дерева (канон `renderTree` берёт его
  /// из id/title/name); libraries_list - запасной источник для медиатеки.
  /// Неизвестное имя - id, а не пустая строка: крошка не притворяется
  /// прочитанной (§8).
  String _scopeName() {
    final String type = '${_scope['type'] ?? ''}';
    final Object? id = _scope['id'];
    final int? wanted = id is num ? id.toInt() : null;
    final (String? key, String field) = switch (type) {
      'channel' => ('channels', 'title'),
      'playlist' => ('playlists', 'title'),
      'collection' => ('collections', 'name'),
      'library' => ('libraries', 'name'),
      _ => (null, ''),
    };
    if (key != null && wanted != null) {
      final Object? raw = _treeSnapshot.value?[key];
      if (raw is List) {
        for (final Object? node in raw) {
          if (node is Map &&
              node['id'] is num &&
              (node['id'] as num).toInt() == wanted) {
            final Object? name = node[field];
            if (name is String && name.isNotEmpty) return name;
          }
        }
      }
    }
    if (type == 'library' && wanted != null) {
      for (final Map<String, Object?> row
          in _libraries ?? const <Map<String, Object?>>[]) {
        if (row['id'] is num && (row['id'] as num).toInt() == wanted) {
          final Object? name = row['name'];
          if (name is String && name.isNotEmpty) return name;
        }
      }
    }
    return wanted == null ? _L10n.libraryTreeTreeUnnamed : '$wanted';
  }

  /// Хлебная крошка области (M1): «Библиотека / Пул», «Библиотека / Папка
  /// «А»», «Библиотека / <медиатека>». Дублирующий заголовок «Библиотека»
  /// снят - корень крошки и есть название экрана.
  String _breadcrumb() {
    final String type = '${_scope['type'] ?? 'pool'}';
    if (type == 'pool') {
      return '${_L10n.tabLibrary}$kCrumbSeparator${_L10n.libraryTreeTreePoolLabel}';
    }
    if (type == 'collection') {
      return '${_L10n.tabLibrary}$kCrumbSeparator${_L10n.libraryViewCrumbFolderOpen}'
          '${_scopeName()}$kCrumbFolderClose';
    }
    return '${_L10n.tabLibrary}$kCrumbSeparator${_scopeName()}';
  }

  /// Смена фильтра - тот же сброс, что `renderGrid(true)` канона
  /// (ui_src/app.js:3327-3337): страницы прежнего набора не имеют смысла,
  /// выделение очищается (id другого набора в панели ничего не значат), край
  /// списка показывается заново.
  void _applyFilters() {
    setState(() {
      _selected.clear();
      _rows = const <Map<String, Object?>>[];
      _total = 0;
    });
    if (_listScroll.hasClients) _listScroll.jumpTo(0);
    _loadFirst();
  }

  /// Ввод в поиск: коалесинг [kSearchDebounceMs] - тот же debounce канона
  /// (ui_src/app.js:7168-7171): запрос уходит один раз после паузы.
  void _searchChanged(String raw) {
    _searchDebounce?.cancel();
    _searchDebounce = Timer(Duration(milliseconds: kSearchDebounceMs), () {
      if (!mounted) return;
      _query = raw;
      _applyFilters();
    });
  }

  void _setStatus(String? value) {
    setState(() => _status = value ?? '');
    _applyFilters();
  }

  void _setRating(String? value) {
    setState(() => _ratingMin = value ?? '');
    _applyFilters();
  }

  void _setMediaKind(String? value) {
    setState(() => _mediaKind = value ?? '');
    _applyFilters();
  }

  /// Чипс тега: тот же обработчик, что delegated click `#lib-tags` канона
  /// (ui_src/app.js:7112-7120) - выбранный slug уходит в `tag`, список
  /// перечитывается с первой страницы.
  void _pickTag(String slug) {
    setState(() => _tag = slug);
    _applyFilters();
  }

  /// Снятие фильтра по людям одним крестиком: оба поля возвращаются к
  /// пустому набору, список перечитывается.
  void _clearPeople() {
    setState(() {
      _personIds = <int>[];
      _personMode = 'any';
    });
    _applyFilters();
  }

  /// Число активных фильтров панели (поиск не считается - он всегда видим):
  /// это N кнопки «Фильтры (N)».
  int get _activeFilterCount =>
      (_status.isNotEmpty ? 1 : 0) +
      (_ratingMin.isNotEmpty ? 1 : 0) +
      (_mediaKind.isNotEmpty ? 1 : 0) +
      (_tag.isNotEmpty ? 1 : 0) +
      (_personIds.isNotEmpty ? 1 : 0);

  /// Сброс всех фильтров экрана - крестик чипса снимает один, «Сбросить» и
  /// «Сбросить фильтры» пустого результата - все вместе: поиск, статус,
  /// рейтинг, тип и тег. Список перечитывается той же первой страницей.
  void _resetFilters() {
    _searchDebounce?.cancel();
    setState(() {
      _searchText.text = '';
      _query = '';
      _status = '';
      _ratingMin = '';
      _mediaKind = '';
      _tag = '';
      _personIds = <int>[];
      _personMode = 'any';
    });
    _applyFilters();
  }

  /// Фильтр активен: подпись «Ничего не найдено» канона показывается только
  /// под фильтром, а не на пустой библиотеке (у неё своя подпись).
  bool get _filtersActive =>
      _query.isNotEmpty ||
      _status.isNotEmpty ||
      _ratingMin.isNotEmpty ||
      _mediaKind.isNotEmpty ||
      _tag.isNotEmpty ||
      _personIds.isNotEmpty;

  /// Счётчики статусов из снимка poll.stats.by_status (`renderStatusFilter`
  /// канона, app.js:1233-1248); null - снимок не прочитан: подписи статусов
  /// показываются без чисел, а не с нулями (§8).
  Map<String, Object?>? get _byStatus {
    final Object? raw = _stats?['by_status'];
    return raw is Map ? Map<String, Object?>.from(raw) : null;
  }

  /// Значения селекта статуса: все статусы канона всегда (не только
  /// встретившиеся - «файл пропал» выбирается и на чистой библиотеке),
  /// счётчик в скобках - только из прочитанного снимка stats.
  Map<String, String> _statusOptions() {
    final Map<String, Object?>? byStatus = _byStatus;
    return <String, String>{
      '': _L10n.libraryViewStatusFilterAny,
      for (final String status in kStatusOrder)
        status: byStatus == null
            ? (kStatusLabels[status] ?? status)
            : '${kStatusLabels[status] ?? status} '
                '(${(byStatus[status] as num?)?.toInt() ?? 0})',
    };
  }

  /// Компактная строка подвала: главные числа канона из poll.stats. Полный
  /// список подписей остаётся [kStatsCounters] (сверка с renderStats), а
  /// строка выбирает [kFooterStatKeys] - остальные числа живут в дереве и
  /// очереди. Непрочитанный снимок назван; отказ сервера называется каналом
  /// статуса, а не дублируется здесь. Поля считаются только из ответа, ноль
  /// не выдумывается (§8).
  Widget _statsBar(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final Map<String, Object?>? stats = _stats;
    final List<Widget> parts = <Widget>[];
    if (stats != null) {
      for (final ({String label, String key}) counter in kStatsCounters) {
        if (!kFooterStatKeys.contains(counter.key)) continue;
        if (parts.isNotEmpty) {
          parts.add(Text(kStatSeparator,
              style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant)));
        }
        parts.add(_statText(context, counter.label, counter.key, stats));
      }
    }
    return Padding(
      key: const ValueKey<String>('footer-stats'),
      padding: EdgeInsets.symmetric(
          horizontal: kMetrics.s4, vertical: kMetrics.s1),
      child: stats == null
          ? Text(_L10n.libraryViewStatsUnread,
              style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant))
          : Wrap(
              spacing: kMetrics.s3,
              runSpacing: kMetrics.s1,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: parts,
            ),
    );
  }

  /// Один счётчик: подпись и полужирное значение (канон `<span>Всего
  /// <b>N</b></span>`); объём - в единицах humanSize, остальные - с
  /// разделителем разрядов ru-RU.
  Widget _statText(BuildContext context, String label, String key,
      Map<String, Object?> stats) {
    final ThemeData theme = Theme.of(context);
    final Object? raw = stats[key];
    final String value = key == 'bytes'
        ? (raw == null ? kStatMissing : humanSizeOf(raw))
        : (raw is num ? groupedCount(raw) : kStatMissing);
    return Text.rich(
      TextSpan(children: <InlineSpan>[
        TextSpan(text: '$label '),
        TextSpan(
            text: value,
            style: TextStyle(
                fontWeight: FontWeight.w600,
                color: theme.colorScheme.onSurface)),
      ]),
      key: ValueKey<String>('stat-$key'),
      style: theme.textTheme.bodySmall?.copyWith(
          color: theme.colorScheme.onSurfaceVariant),
    );
  }

  /// Сообщения одного канала статуса: семь прежних источников сведены
  /// сюда, каждый со своим уровнем и источником для журнала. Порядок
  /// фиксирован (отказы, предупреждения, ответ действия) - строка не
  /// «прыгает» между тиками.
  List<_StatusEntry> _statusEntries() {
    final String? scanText = scanStatusText(_scan);
    return <_StatusEntry>[
      if (_error != null)
        (source: 'список', text: 'Отказ: $_error', level: _StatusLevel.error),
      if (_persistError != null)
        (source: 'настройки', text: _persistError!, level: _StatusLevel.warning),
      if (_thumbError != null)
        (source: 'обложки', text: _thumbError!, level: _StatusLevel.warning),
      if (_statsError != null)
        (source: 'счётчики', text: _statsError!, level: _StatusLevel.warning),
      if (_tagsError != null)
        (source: 'теги', text: _tagsError!, level: _StatusLevel.warning),
      if (_librariesError != null)
        (source: 'медиатеки', text: _librariesError!, level: _StatusLevel.warning),
      // Ход скана - в строке статуса, а не отдельной полосой (M1): тот же
      // снимок poll, что рисовала прежняя полоса скана.
      if (scanText != null)
        (source: 'скан', text: scanText, level: _StatusLevel.info),
      if (_notice != null)
        (source: 'действие', text: _notice!, level: _StatusLevel.info),
    ];
  }

  /// Уровень строки - самый строгий из сведённых сообщений.
  _StatusLevel _statusLevelOf(List<_StatusEntry> entries) {
    _StatusLevel level = _StatusLevel.info;
    for (final _StatusEntry entry in entries) {
      if (entry.level.index > level.index) level = entry.level;
    }
    return level;
  }

  /// Единственная строка статуса: все текущие сообщения одной строкой,
  /// уровень читается значком и цветом, пусто - строки нет (заглушка
  /// «действий пока не было» не показывается).
  Widget _statusChannel(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final List<_StatusEntry> entries = _statusEntries();
    if (entries.isEmpty) return const SizedBox.shrink();
    final String text =
        entries.map((_StatusEntry entry) => entry.text).join(kStatusSeparator);
    final _StatusLevel level = _statusLevelOf(entries);
    final (IconData icon, Color color) = switch (level) {
      _StatusLevel.error => (Icons.error_outline, theme.colorScheme.error),
      _StatusLevel.warning => (
          Icons.warning_amber_rounded,
          theme.colorScheme.tertiary
        ),
      _StatusLevel.info => (
          Icons.info_outline,
          theme.colorScheme.onSurfaceVariant
        ),
    };
    final double? scanProgress = scanProgressOf(_scan);
    return Semantics(
      liveRegion: true,
      container: true,
      label: 'состояние: $text',
      child: Semantics(
        excludeSemantics: true,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Icon(icon, size: kMetrics.s4, color: color),
                SizedBox(width: kMetrics.s1),
                Expanded(
                  child: Text(text,
                      key: const Key('status-text'),
                      style:
                          theme.textTheme.bodySmall?.copyWith(color: color)),
                ),
              ],
            ),
            // Ход скана - тонкой полосой в той же строке статуса (M1):
            // отдельная полоса над списком убрана, а процент не потерян.
            if (scanProgress != null) ...<Widget>[
              SizedBox(height: kMetrics.s1),
              NeumorphicProgress(
                key: const Key('scan-status-progress'),
                value: scanProgress,
                height: kMetrics.s2,
              ),
            ],
          ],
        ),
      ),
    );
  }

  /// Журнал «Подробнее»: все сообщения канала по источникам и последняя
  /// запись журнала сервера (курсор poll). Свёрнут по умолчанию - он
  /// раскрывается кнопкой, а не занимает место всегда.
  Widget _journalPanel(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final List<_StatusEntry> entries = _statusEntries();
    return Padding(
      padding: EdgeInsets.symmetric(
          horizontal: kMetrics.s4, vertical: kMetrics.s1),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          for (final _StatusEntry entry in entries)
            Text('${entry.source}: ${entry.text}',
                style: theme.textTheme.bodySmall),
          // Журнал - лист: новый тик меняет только эту строку, не перестраивая
          // список и дерево. Пустая строка не показывается: «журнал пуст»
          // заглушкой не выдаётся (§8).
          ValueListenableBuilder<String>(
            valueListenable: _journalLine,
            builder: (BuildContext context, String journal, Widget? _) =>
                journal.isEmpty
                    ? const SizedBox.shrink()
                    : Semantics(
                        liveRegion: true,
                        container: true,
                        label: 'журнал: $journal',
                        child: Semantics(
                          excludeSemantics: true,
                          child: Text(journal,
                              style: theme.textTheme.bodySmall),
                        ),
                      ),
          ),
        ],
      ),
    );
  }

  /// Полоса чипсов тегов (канон `#lib-tags`): ответ без поля и отказ названы,
  /// пустой список прячет полосу (канон `hidden = true`), иначе «все» и по
  /// чипсу на тег с числом строк.
  Widget _tagChips(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final List<Map<String, Object?>>? tags = _tags;
    if (tags == null) {
      // Отказ тегов называет канал статуса (одно место) - здесь только
      // ожидание; пустая полоса не притворяется ответом (§8).
      if (_tagsError != null) return const SizedBox.shrink();
      return Padding(
        padding: EdgeInsets.symmetric(
            horizontal: kMetrics.s4, vertical: kMetrics.s1),
        child: Text(_L10n.libraryViewLibTagsPending,
            style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant)),
      );
    }
    if (tags.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: EdgeInsets.symmetric(
          horizontal: kMetrics.s4, vertical: kMetrics.s1),
      child: Semantics(
        container: true,
        label: _L10n.libraryViewLibTagsAria,
        child: Wrap(
          spacing: kMetrics.s2,
          runSpacing: kMetrics.s2,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: <Widget>[
            ChoiceChip(
              label: Text(_L10n.libraryViewLibTagsAll),
              selected: _tag.isEmpty,
              visualDensity: VisualDensity.compact,
              onSelected: (_) => _pickTag(''),
            ),
            for (final Map<String, Object?> tag in tags)
              ChoiceChip(
                label: Text('${tag['name'] ?? tag['slug'] ?? ''}'
                    '${tag['n'] is num ? ' (${(tag['n'] as num).toInt()})' : ''}'),
                selected: _tag == '${tag['slug'] ?? ''}',
                visualDensity: VisualDensity.compact,
                onSelected: (_) => _pickTag('${tag['slug'] ?? ''}'),
              ),
          ],
        ),
      ),
    );
  }

  /// Одна строка фильтров (S2): поиск видим всегда, кнопка раскрывает
  /// панель со статусом/рейтингом/типом/тегами, вид и размер плитки - здесь
  /// же. Прежние постоянные полосы прячутся в [_filterPanel].
  Widget _filterRow(BuildContext context) {
    return Padding(
      padding: EdgeInsets.symmetric(horizontal: kMetrics.s4),
      child: Wrap(
        spacing: kMetrics.s3,
        runSpacing: kMetrics.s2,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: <Widget>[
          SizedBox(
            width: kSearchFieldWidth,
            child: TextField(
              key: const Key('library-search'),
              controller: _searchText,
              focusNode: _searchNode,
              onChanged: _searchChanged,
              decoration: InputDecoration(
                hintText: _L10n.phSearch,
                isDense: true,
                border: OutlineInputBorder(),
              ),
            ),
          ),
          TextButton(
            key: const Key('filters-toggle'),
            onPressed: () => setState(() => _filtersOpen = !_filtersOpen),
            child: Text('${_L10n.libraryViewFiltersToggleLabel} ($_activeFilterCount) '
                '${_filtersOpen ? kFiltersCollapseGlyph : kFiltersExpandGlyph}'),
          ),
          viewToggle(context, _viewMode, (String mode) => _setViewMode(mode)),
          sizeToggle(context, _tileSize, _viewMode == 'grid',
              (String size) => _setTileSize(size)),
          // Группировка - только у списка: заголовки групп вставляются в
          // список строк, у плитки своего ряда заголовков нет.
          if (_viewMode != 'grid')
            FilterChip(
              key: const Key('group-toggle'),
              label: Text(_L10n.groupHeadersToggleLabel),
              selected: _grouped,
              visualDensity: VisualDensity.compact,
              onSelected: (bool on) => setState(() {
                _grouped = on;
                _collapsedGroups.clear();
              }),
            ),
          // Колонки есть только у списка: в плитке шапки нет, и кнопка не
          // обещает настройку, которой некуда примениться.
          if (_viewMode != 'grid') _columnsMenu(),
        ],
      ),
    );
  }

  /// Поповер «Колонки…» (L1): 13 колонок списка чекбоксами и пресеты набора.
  /// Оверлей меню не входит в Tab-обход страницы, пока закрыт; Escape
  /// закрывает его, чекбоксы - обычные цели меню.
  Widget _columnsMenu() {
    return MenuAnchor(
      key: const Key('columns-menu'),
      controller: _columnsController,
      menuChildren: <Widget>[
        ConstrainedBox(
          // Ширина и высота меню: 13 строк с пресетами не помещаются в
          // экран целиком - меню прокручивается, а не обрезается.
          constraints: const BoxConstraints(maxWidth: 320, maxHeight: 420),
          child: SingleChildScrollView(
            // Меню не претендует на PrimaryScrollController страницы: иначе
            // Scrollbar списка видит две позиции и падает (факт прогона).
            primary: false,
            padding: EdgeInsets.all(kMetrics.s3),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                Semantics(
                  container: true,
                  label: _L10n.libraryViewColumnsMenuAria,
                  child: Wrap(
                    spacing: kMetrics.s2,
                    runSpacing: kMetrics.s2,
                    children: <Widget>[
                      for (final ({String id, String label}) preset
                          in <({String id, String label})>[
                        (id: 'main', label: _L10n.libraryViewColumnsPresetMain),
                        (id: 'full', label: _L10n.libraryViewColumnsPresetFull),
                        (id: 'custom', label: _L10n.libraryViewColumnsPresetCustom),
                      ])
                        ChoiceChip(
                          key: Key('column-preset-${preset.id}'),
                          label: Text(preset.label),
                          selected: _columnPreset == preset.id,
                          visualDensity: VisualDensity.compact,
                          // «Свои» - метка набора, а не действие: набор
                          // собирается чекбоксами ниже.
                          onSelected: preset.id == 'custom'
                              ? null
                              : (_) => _applyColumnPreset(preset.id),
                        ),
                    ],
                  ),
                ),
                SizedBox(height: kMetrics.s2),
                for (final cell in kRowCells) _columnCheck(cell),
              ],
            ),
          ),
        ),
      ],
      builder: (BuildContext context, MenuController controller, Widget? _) =>
          TextButton(
        key: const Key('columns-button'),
        onPressed: () =>
            controller.isOpen ? controller.close() : controller.open(),
        child: Text(_L10n.libraryViewColumnsButtonLabel),
      ),
    );
  }

  /// Строка поповера: чекбокс колонки. У основных колонок и выбора строки
  /// гейта нет - чекбокс стоит включённым и неактивным: скрыть их нельзя.
  Widget _columnCheck(
      ({String key, String label, String gate, double wide, double narrow}) cell) {
    final String label =
        cell.key == 'check'
            ? _L10n.libraryViewColumnsSelectionLabel
            : cellLabel(context, cell.label);
    if (cell.gate.isEmpty) {
      return Tooltip(
        message: _L10n.libraryViewColumnsLockedHint,
        child: MergeSemantics(
          child: Padding(
            padding: EdgeInsets.symmetric(vertical: kMetrics.s1),
            child: Row(
              children: <Widget>[
                Checkbox(
                  key: Key('column-toggle-${cell.key}'),
                  value: true,
                  onChanged: null,
                  visualDensity: VisualDensity.compact,
                  materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
                ),
                SizedBox(width: kMetrics.s2),
                Expanded(child: Text(label)),
              ],
            ),
          ),
        ),
      );
    }
    return CheckboxListTile(
      key: Key('column-toggle-${cell.key}'),
      dense: true,
      visualDensity: VisualDensity.compact,
      contentPadding: EdgeInsets.zero,
      controlAffinity: ListTileControlAffinity.leading,
      value: _columnOn(cell.gate),
      onChanged: (bool? on) => _setColumn(cell.gate, on == true),
      title: Text(label),
    );
  }

  /// Раскрытая панель фильтров: прежние постоянные полосы - селекты статуса,
  /// рейтинга и типа дорожки и чипсы тегов. Свёрнута, пока человек не
  /// раскрыл её кнопкой строки фильтров.
  Widget _filterPanel(BuildContext context) {
    return Padding(
      padding: EdgeInsets.symmetric(horizontal: kMetrics.s4),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Wrap(
            spacing: kMetrics.s3,
            runSpacing: kMetrics.s2,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Tooltip(
                message: _L10n.libraryViewStatusFilterTitle,
                child: DropdownButton<String>(
                  key: const Key('filter-status'),
                  value: _status,
                  isDense: true,
                  items: <DropdownMenuItem<String>>[
                    for (final MapEntry<String, String> option
                        in _statusOptions().entries)
                      DropdownMenuItem<String>(
                          value: option.key, child: Text(option.value)),
                  ],
                  onChanged: _setStatus,
                ),
              ),
              Tooltip(
                message: _L10n.libraryViewRatingFilterTitle,
                child: DropdownButton<String>(
                  key: const Key('filter-rating'),
                  value: _ratingMin,
                  isDense: true,
                  items: <DropdownMenuItem<String>>[
                    for (final MapEntry<String, String> option
                        in kRatingFilterLabels.entries)
                      DropdownMenuItem<String>(
                          value: option.key, child: Text(option.value)),
                  ],
                  onChanged: _setRating,
                ),
              ),
              Tooltip(
                message: _L10n.libraryViewMediaFilterTitle,
                child: DropdownButton<String>(
                  key: const Key('filter-media'),
                  value: _mediaKind,
                  isDense: true,
                  items: <DropdownMenuItem<String>>[
                    for (final MapEntry<String, String> option
                        in kMediaFilterLabels.entries)
                      DropdownMenuItem<String>(
                          value: option.key, child: Text(option.value)),
                  ],
                  onChanged: _setMediaKind,
                ),
              ),
            ],
          ),
          _tagChips(context),
          Padding(
            padding: EdgeInsets.only(top: kMetrics.s2),
            child: Wrap(
              spacing: kMetrics.s2,
              runSpacing: kMetrics.s2,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                ActionChip(
                  key: const Key('filter-people'),
                  avatar: Icon(Icons.people_outline, size: kMetrics.s5),
                  label: Text('${_L10n.libraryViewPeopleFilterTitle} (${_personIds.length})'),
                  visualDensity: VisualDensity.compact,
                  onPressed: _pickPeople,
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  /// Чипсы активных фильтров: «фильтр: значение» с крестиком снимает один,
  /// «Сбросить» - все. Поиск чипсом не дублируется: его поле уже видно.
  Widget _activeFilters(BuildContext context) {
    final List<(String, VoidCallback)> entries = <(String, VoidCallback)>[
      if (_status.isNotEmpty)
        ('${_L10n.libraryViewFilterChipStatus}${kStatusLabels[_status] ?? _status}',
            () => _setStatus('')),
      if (_ratingMin.isNotEmpty)
        ('${_L10n.libraryViewFilterChipRating}${kRatingFilterLabels[_ratingMin] ?? _ratingMin}',
            () => _setRating('')),
      if (_mediaKind.isNotEmpty)
        ('${_L10n.libraryViewFilterChipMedia}${kMediaFilterLabels[_mediaKind] ?? _mediaKind}',
            () => _setMediaKind('')),
      if (_tag.isNotEmpty) ('${_L10n.libraryViewFilterChipTag}$_tag', () => _pickTag('')),
      if (_personIds.isNotEmpty)
        ('${_L10n.libraryViewFilterChipPeople}${_personIds.map(_personLabel).join(', ')}'
            ' (${_personMode == 'all' ? _L10n.libraryViewPeopleFilterAllMode : _L10n.libraryViewPeopleFilterAnyMode})',
            _clearPeople),
    ];
    if (entries.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: EdgeInsets.symmetric(horizontal: kMetrics.s4),
      child: Wrap(
        spacing: kMetrics.s2,
        runSpacing: kMetrics.s2,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: <Widget>[
          for (final (String label, VoidCallback clear) in entries)
            InputChip(
              label: Text(label),
              onDeleted: clear,
              visualDensity: VisualDensity.compact,
            ),
          TextButton(
            key: const Key('clear-filters'),
            onPressed: _resetFilters,
            child: Text(_L10n.libraryViewFiltersResetLabel),
          ),
        ],
      ),
    );
  }

  /// Фильтр медиатеки из libraries_list по id (null - строка не прочитана).
  Object? _libraryFilterOf(int id) {
    for (final Map<String, Object?> item in
        _libraries ?? const <Map<String, Object?>>[]) {
      final Object? rawId = item['id'];
      if (rawId is num && rawId.toInt() == id) return item['filter'];
    }
    return null;
  }

  /// Подпись фильтра пустой медиатеки: сохранённая спецификация читается
  /// как есть (поле оператор [значения], правила через «И») - редактор
  /// фильтра с человеческими подписями следующий этап, и выдумывать их здесь
  /// нельзя. Пустой фильтр назван: медиатека показывает все строки, и
  /// пустой список значит пустую библиотеку, а не отсечённый фильтр.
  String _filterSummary(Object? filter) {
    if (filter is! Map) return _L10n.libraryViewLibraryFilterUnread;
    final Object? rules = filter['rules'];
    if (rules is! List || rules.isEmpty) return _L10n.libraryViewLibraryFilterNone;
    final List<String> parts = <String>[];
    for (final Object? rule in rules) {
      if (rule is! Map) {
        parts.add('?');
        continue;
      }
      final Object? values = rule['values'];
      final String value = values is List
          ? values.map((Object? item) => '$item').join(', ')
          : '${values ?? ''}';
      parts.add('${rule['not'] == true ? 'не ' : ''}${rule['field'] ?? '?'} '
          '${rule['op'] ?? '?'} [$value]');
    }
    return parts.join(' И ');
  }

  /// Редактор медиатеки (создание или правка) - диалог `library_filter.dart`.
  /// Права редактор подписывает у каждой цели сам (`read` для превью и
  /// списков, `sources` для записи); отказ по праву называет текст i18n.
  /// После сохранения полоса медиатек перечитывается (имя и счётчик), новая
  /// медиатека открывается, а правка текущей перечитывает список под новым
  /// фильтром. Удаление выбранной области возвращает пул, как удаление папки.
  Future<void> _openLibraryEditor({Map<String, Object?>? library}) async {
    final Access access = _access ?? Access(
        refusal: 'права не прочитаны - цель не подписана');
    final LibraryFilterOutcome? outcome = await showDialog<LibraryFilterOutcome>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'закрыть редактор медиатеки',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      routeSettings: const RouteSettings(name: 'library-filter'),
      builder: (BuildContext context) => LibraryFilterDialog(
        facade: widget.facade,
        access: access,
        library: library,
        storages: _storages,
      ),
    );
    if (!mounted || outcome == null) return;
    await _loadLibraries();
    if (!mounted) return;
    final Object? editedId = library?['id'];
    if (outcome.action == LibraryFilterAction.deleted) {
      setState(() => _notice = _L10n.libraryFilterDeleted);
      if (_scope['type'] == 'library' && _scope['id'] == outcome.id) {
        _openScope(<String, Object?>{'type': 'pool'});
      }
      return;
    }
    setState(() => _notice = '${_L10n.libraryFilterSavedPrefix}${outcome.name}');
    if (outcome.id == null) return;
    if (library == null) {
      // Новая медиатека открывается сразу - человек видит то, что создал.
      _openScope(<String, Object?>{'type': 'library', 'id': outcome.id});
    } else if (_scope['type'] == 'library' && _scope['id'] == editedId) {
      await _loadFirst();
    }
  }

  /// Пустой результат под фильтром - подпись канона `paintGrid`
  /// (ui_src/app.js:3386-3392): «Ничего не найдено.» и совет изменить фильтр.
  /// Кнопка сброса возвращает полный список (поиск и фильтры вместе), иначе
  /// пустой экран не имеет пути назад. Показывается только когда фильтр
  /// активен: у пустой библиотеки и пустой медиатеки свои подписи.
  Widget _noMatches(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Center(
      child: SingleChildScrollView(
        child: Padding(
          padding: EdgeInsets.all(kMetrics.s4),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              Text(_L10n.libraryViewLibraryNoMatches, style: theme.textTheme.bodyMedium),
              SizedBox(height: kMetrics.s1),
              Text(_L10n.libraryViewLibraryNoMatchesHint,
                  textAlign: TextAlign.center,
                  style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant)),
              SizedBox(height: kMetrics.s2),
              TextButton(
                key: const Key('reset-filters'),
                onPressed: _resetFilters,
                child: Text(_L10n.libraryViewResetFiltersLabel),
              ),
            ],
          ),
        ),
      ),
    );
  }

  /// Пустой пул: подпись и кнопка «Добавить» (тот же флоу, что у шапки) -
  /// пустой экран не выглядит ответом, а путь к первому источнику виден.
  Widget _emptyPool(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Center(
      child: SingleChildScrollView(
        child: Padding(
          padding: EdgeInsets.all(kMetrics.s4),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              Text(_L10n.libraryViewLibraryPoolEmpty,
                  textAlign: TextAlign.center,
                  style: theme.textTheme.bodyMedium),
              SizedBox(height: kMetrics.s2),
              FilledButton(
                key: const Key('empty-pool-add'),
                onPressed: _openAdd,
                child: Text(_L10n.btnAdd),
              ),
            ],
          ),
        ),
      ),
    );
  }

  /// Пустая медиатека: «ничего не подходит» и фильтр вместо пустого экрана.
  /// Отказ списка рисуется полосой ошибки выше - здесь только честный
  /// пустой результат.
  Widget _emptyLibrary(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final Object? id = _scope['id'];
    final int libraryId = id is num ? id.toInt() : 0;
    return Center(
      // Окно может ужать список до пола kLibraryListMinHeight: две строки
      // подписи в 28 px не влезают - прокрутка вместо RenderFlex overflow
      // (факт прогона: ряд целей toolbar вырос, и пустая медиатека
      // переполнила Column на 11 px).
      child: SingleChildScrollView(
        child: Padding(
          padding: EdgeInsets.all(kMetrics.s4),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              Text(_L10n.libraryViewLibraryEmptyText, style: theme.textTheme.bodyMedium),
              SizedBox(height: kMetrics.s1),
              Text(
                  '${_L10n.libraryViewLibraryFilterPrefix}'
                  '${_filterSummary(_libraryFilterOf(libraryId))}',
                  textAlign: TextAlign.center,
                  style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant)),
            ],
          ),
        ),
      ),
    );
  }

  /// Узел коллекции из снимка дерева (канон `collectionNode` app.js:1483).
  Map<String, Object?>? _collectionNode() {
    final Object? raw = _treeSnapshot.value?['collections'];
    if (raw is! List) return null;
    final Object? id = _scope['id'];
    for (final Object? item in raw) {
      if (item is Map && item['id'] == id) return Map<String, Object?>.from(item);
    }
    return null;
  }

  /// Заголовок панели папки - канон `updateCollectionBar` (app.js:2899-2904):
  /// «Папка «имя» · N строк»; без снимка N назван непрочитанным, а не нулём.
  String _collectionTitle() {
    final Map<String, Object?>? node = _collectionNode();
    final Object? id = _scope['id'];
    final Object? title = node?['name'];
    final String name = title is String && title.isNotEmpty ? title : '${id ?? ''}';
    final Object? total = node?['total'];
    final String count =
        total is num ? pluralRows(total.toInt()) : _L10n.libraryTreeCollectionCountPending;
    return '${_L10n.libraryTreeCollectionTitlePrefix}$name$kCollectionTitleSuffix$count';
  }

  /// Право операций папки подписано ДО запроса (§4): без `sources` отказ
  /// назван текстом, цель не уходит на сервер.
  Access? _signedForCollection() {
    final Access? access = _access;
    if (access == null) {
      setState(() => _notice = 'права не прочитаны - цель не подписана');
      return null;
    }
    if (!access.has(kCollectionScope)) {
      setState(() => _notice = access.denial(kCollectionScope));
      return null;
    }
    return access;
  }

  /// Вызов папки: гейт права и отказ сервера называются общим bulkCall
  /// (тот же договор, что у панели выделения): поле `error` - текст сервера.
  Future<Map<String, Object?>?> _collectionCall(
      Access access, String target, Map<String, Object?> request) {
    return bulkCall(widget.facade, access, target, request, kCollectionScope,
        (String text) => setState(() => _notice = text));
  }

  int _collectionId() => _scope['id'] is num ? (_scope['id'] as num).toInt() : 0;

  /// «+» дерева: создать папку (канон `tree-collection-add`, app.js:2860-2870)
  /// и открыть её. Имя спрашивается диалогом; пустое не шлётся.
  Future<void> _createCollection() async {
    final Access? access = _signedForCollection();
    if (access == null) return;
    final String? name = await _askCollectionName(
        _L10n.libraryTreeCollectionCreatePrompt, _L10n.libraryTreeCollectionCreateAccept, 'collection-create');
    if (name == null || !mounted) return;
    final Map<String, Object?>? res = await _collectionCall(
        access, 'collection_create', <String, Object?>{'name': name});
    if (res == null || !mounted) return;
    final Object? id = res['id'];
    setState(() => _notice = '${_L10n.libraryTreeCollectionCreatedPrefix}$name');
    if (id is num) {
      _openScope(<String, Object?>{'type': 'collection', 'id': id.toInt()});
    } else {
      await _loadFirst();
    }
    await _pollJournal();
  }

  /// Переименование папки - канон `sel-collect-rename` (app.js:2956-2963).
  Future<void> _renameCollection() async {
    final Access? access = _signedForCollection();
    if (access == null) return;
    final int id = _collectionId();
    final String? name = await _askCollectionName(
        _L10n.libraryTreeCollectionRenamePrompt, _L10n.libraryTreeCollectionRenameAccept, 'collection-rename');
    if (name == null || !mounted) return;
    final Map<String, Object?>? res = await _collectionCall(
        access, 'collection_rename', <String, Object?>{'id': id, 'name': name});
    if (res == null || !mounted) return;
    setState(() => _notice = '${_L10n.libraryTreeCollectionRenamedPrefix}$name');
    await _pollJournal();
  }

  /// Удаление папки - канон `sel-collect-delete` (app.js:2964-2983):
  /// разрушительный диалог называет имя и N (§3.7), затем папка удаляется и
  /// область возвращается в пул.
  Future<void> _deleteCollection() async {
    final Access? access = _signedForCollection();
    if (access == null) return;
    final int id = _collectionId();
    final Map<String, Object?>? node = _collectionNode();
    final Object? title = node?['name'];
    final Object? total = node?['total'];
    final bool? ok = await showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'закрыть диалог удаления папки',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      routeSettings: const RouteSettings(name: 'collection-delete'),
      builder: (BuildContext context) => CollectionDeleteDialog(
        name: title is String && title.isNotEmpty ? title : '$id',
        total: total is num ? total.toInt() : null,
      ),
    );
    if (ok != true) {
      if (mounted) setState(() => _notice = _L10n.libraryTreeCollectionDeleteCancelled);
      return;
    }
    final Map<String, Object?>? res = await _collectionCall(
        access, 'collection_delete', <String, Object?>{'id': id});
    if (res == null || !mounted) return;
    setState(() => _notice = _L10n.libraryTreeCollectionDeleted);
    _openScope(<String, Object?>{'type': 'pool'});
    await _pollJournal();
  }

  /// Добавить/убрать выбранные строки в открытую папку - `collection_edit`
  /// канона (app.js:2930-2934, 2949-2954). Без выбора канон молчит; здесь
  /// причина называется (правило §8).
  Future<void> _editCollection({required bool add}) async {
    final Access? access = _signedForCollection();
    if (access == null) return;
    if (_selected.isEmpty) {
      setState(() => _notice = _L10n.libraryTreeCollectionNoSelection);
      return;
    }
    final int id = _collectionId();
    final Map<String, Object?> request = add
        ? <String, Object?>{'id': id, 'add': _selected.toList()}
        : <String, Object?>{'id': id, 'remove': _selected.toList()};
    final Map<String, Object?>? res =
        await _collectionCall(access, 'collection_edit', request);
    if (res == null || !mounted) return;
    final Object? changed = add ? res['added'] : res['removed'];
    setState(() {
      _notice = '${add ? _L10n.libraryTreeCollectionAddedPrefix : _L10n.libraryTreeCollectionRemovedPrefix}'
          '${changed is num ? changed.toInt() : 0}';
      _selected.clear();
    });
    await _reloadLoadedPages();
    await _pollJournal();
  }

  /// Строки открытой папки для целей, которым нужен явный список id
  /// (`collection_edit`): сервер разворачивает `collection_id` только в
  /// `bulk_*` (app/api/bulk.py: _bulk_selection). Читается страницами того же
  /// `list_videos` (scope папки, без фильтров экрана и взрослых строк - как
  /// общий список), пока сервер называет `total`; отказ назван, список не
  /// отдан (цель не уйдёт с половиной строк).
  Future<List<int>?> _folderRowIds() async {
    if (_scope['type'] != 'collection') return null;
    final List<int> ids = <int>[];
    int offset = 0;
    while (true) {
      try {
        final Map<String, Object?> res =
            await widget.facade.call('list_videos', <String, Object?>{
          'scope': _scope,
          'exclude_adult': true,
          'offset': offset,
          'limit': kPageLimit,
          'order': null,
        });
        final String? refusal = _refusalOf(res);
        if (refusal != null) {
          if (mounted) setState(() => _notice = refusal);
          return null;
        }
        final List<Map<String, Object?>> page = _rowsOf(res);
        for (final Map<String, Object?> row in page) {
          final Object? id = row['id'];
          if (id is num) ids.add(id.toInt());
        }
        final Object? total = res[kTotalKey];
        offset += page.length;
        if (page.isEmpty) break;
        if (total is num && offset >= total.toInt()) break;
      } catch (error) {
        if (mounted) {
          setState(() => _notice = 'строки папки не прочитаны: $error');
        }
        return null;
      }
    }
    return ids;
  }

  /// «В коллекцию…» панели выделения: ids выбранных строк; без выделения
  /// причина названа текстом канона, а не молчанием.
  Future<void> _collectSelected() async {
    if (_selected.isEmpty) {
      setState(() => _notice = _L10n.libraryTreeCollectionNoSelection);
      return;
    }
    await _collectAdd(_selected.toList(), clearSelection: true);
  }

  /// «В коллекцию…» панели папки: строки открытой папки (все страницы).
  Future<void> _collectFolder() async {
    final List<int>? ids = await _folderRowIds();
    if (ids == null) return;
    await _collectAdd(ids);
  }

  /// Диалог выбора папки и добавление строк - тот же `collectAdd` канона
  /// (app.js:2908-2956): номер берёт существующую папку, иное имя создаёт
  /// новую одним диалогом, затем `collection_edit {id, add}`. Право sources
  /// подписано до запросов; список папок читается под read, непрочитанный
  /// назван в диалоге, а не выдан пустым (§8).
  Future<void> _collectAdd(List<int> ids, {bool clearSelection = false}) async {
    // Канон сначала называет пустой выбор (collectAdd app.js:2925-2926) - до
    // запроса списка папок и подписи права.
    if (ids.isEmpty) {
      setState(() => _notice = _L10n.libraryTreeCollectionNoSelection);
      return;
    }
    final Access? access = _signedForCollection();
    if (access == null) return;
    final ({int id, String name})? target = await _pickCollectionTarget(access);
    if (target == null || !mounted) return;
    final Map<String, Object?>? res = await _collectionCall(
        access, 'collection_edit', <String, Object?>{'id': target.id, 'add': ids});
    if (res == null || !mounted) return;
    final Object? added = res['added'];
    setState(() {
      _notice = '${_L10n.libraryTreeCollectionAddedPrefix}${added is num ? added.toInt() : 0}';
      if (clearSelection) _selected.clear();
    });
    await _reloadLoadedPages();
    await _pollJournal();
  }

  /// Выбор папки-цели для «В коллекцию…»: список `collections_list` под read,
  /// номер берёт существующую папку, иное имя создаёт новую (канон
  /// `collectAdd` app.js:2927-2956). Возвращает id и имя папки или null -
  /// причина уже названа в диалоге/уведомлении. Общий для выделения, папки и
  /// группы, чтобы три входа не расходились в поведении.
  Future<({int id, String name})?> _pickCollectionTarget(Access access) async {
    List<Map<String, Object?>>? list;
    String? unread;
    if (access.has('read')) {
      try {
        final Map<String, Object?> res =
            await widget.facade.call('collections_list', null);
        final String? refusal = _refusalOf(res);
        if (refusal != null) {
          unread = refusal;
        } else {
          final Object? raw = res['collections'];
          if (raw is List) {
            list = <Map<String, Object?>>[
              for (final Object? item in raw)
                if (item is Map) Map<String, Object?>.from(item),
            ];
          } else {
            unread = 'ответ сервера без поля collections';
          }
        }
      } on ApiFailure catch (failure) {
        unread = failure.reason;
      } catch (error) {
        unread = '$error';
      }
    } else {
      unread = access.denial('read');
    }
    if (!mounted) return null;
    final String? answer = await showDialog<String>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'закрыть диалог выбора папки',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      routeSettings: const RouteSettings(name: 'collection-pick'),
      builder: (BuildContext context) =>
          CollectionPickDialog(collections: list, unread: unread),
    );
    if (answer == null || !mounted) return null;
    int? target;
    String? name;
    final List<Map<String, Object?>>? rows = list;
    final int? number = int.tryParse(answer);
    if (rows != null && number != null && number >= 1 && number <= rows.length) {
      final Map<String, Object?> folder = rows[number - 1];
      final Object? id = folder['id'];
      if (id is num) {
        target = id.toInt();
        final Object? title = folder['name'];
        name = title is String && title.isNotEmpty ? title : '$target';
      }
    }
    if (target == null) {
      // Не номер (или список не прочитан) - канон создаёт папку этим именем.
      final Map<String, Object?>? created = await _collectionCall(
          access, 'collection_create', <String, Object?>{'name': answer});
      if (created == null || !mounted) return null;
      final Object? id = created['id'];
      if (id is! num) return null;
      target = id.toInt();
      name = answer;
    }
    return (id: target, name: name ?? '$target');
  }

  /// «выбрать группу»: все id группы в текущем списке. Загруженная страница
  /// может быть уже группы, поэтому страницы того же `list_videos` читаются
  /// до `total` и строки сверяются теми же метками ([rowInGroup]), что
  /// группировка - id не угадываются по видимому (тот же приём, что
  /// [_folderRowIds] для папки). Отказ назван, список не отдан.
  Future<void> _selectGroup(
      MusicGroupLevel level, String? artist, String? album) async {
    final List<int>? ids = await _groupRowIds(level, artist, album);
    if (ids == null || !mounted) return;
    setState(() {
      _selected.addAll(ids);
      _notice = '${_L10n.groupHeadersSelectedPrefix}${ids.length}';
    });
  }

  /// Строки группы со всех страниц текущего списка (scope и фильтры экрана,
  /// общий список без взрослых строк - тот же гейт, что у вида).
  Future<List<int>?> _groupRowIds(
      MusicGroupLevel level, String? artist, String? album) async {
    final List<int> ids = <int>[];
    int offset = 0;
    while (true) {
      try {
        final Map<String, Object?> res =
            await widget.facade.call('list_videos', <String, Object?>{
          'scope': _scope,
          'exclude_adult': true,
          ..._filterArgs(),
          'offset': offset,
          'limit': kPageLimit,
          'order': null,
        });
        final String? refusal = _refusalOf(res);
        if (refusal != null) {
          if (mounted) setState(() => _notice = refusal);
          return null;
        }
        final List<Map<String, Object?>> page = _rowsOf(res);
        for (final Map<String, Object?> row in page) {
          if (!rowInGroup(row, level, artist, album)) continue;
          final Object? id = row['id'];
          if (id is num) ids.add(id.toInt());
        }
        offset += page.length;
        final Object? total = res[kTotalKey];
        if (page.isEmpty || (total is num && offset >= total.toInt())) break;
      } catch (error) {
        if (mounted) {
          setState(() => _notice = 'группа не прочитана: $error');
        }
        return null;
      }
    }
    return ids;
  }

  /// «В коллекцию…» заголовка группы: id строк разрешает СЕРВЕР
  /// (`collection_edit add_group` и контекст списка `list`) - загруженная
  /// страница может быть уже группы, и окно её состав не угадывает. Право
  /// sources подписано до запроса, группа берётся из общего списка
  /// (exclude_adult - тот же гейт 18+, что у вида).
  Future<void> _collectGroup(
      MusicGroupLevel level, String? artist, String? album) async {
    final Access? access = _signedForCollection();
    if (access == null) return;
    final ({int id, String name})? target = await _pickCollectionTarget(access);
    if (target == null || !mounted) return;
    final Map<String, Object?>? res = await _collectionCall(
        access, 'collection_edit', <String, Object?>{
      'id': target.id,
      'add_group': MusicGroupRef(level, artist, album).toJson(),
      'list': <String, Object?>{
        'scope': _scope,
        'exclude_adult': true,
        ..._filterArgs(),
      },
    });
    if (res == null || !mounted) return;
    final Object? added = res['added'];
    final Object? groupTotal = res['group_total'];
    setState(() {
      _notice = '${_L10n.libraryTreeCollectionAddedPrefix}${added is num ? added.toInt() : 0}'
          '${groupTotal is num ? '${_L10n.bulkBarFromPrefix}${groupTotal.toInt()}${_L10n.groupHeadersRowsSuffix}' : ''}';
    });
    await _reloadLoadedPages();
    await _pollJournal();
  }

  /// «Скачать всё» панели папки - канон `col-download` -> downloadSelection с
  /// `bulkTarget` папки (app.js:1504-1511, 7306): ОДНО действие на всю папку,
  /// сервер сам разворачивает `collection_id` в строки (app/api/bulk.py).
  /// Сводка канона «В очередь: N из M · пропущено: причины».
  Future<void> _downloadFolder() async {
    if (_scope['type'] != 'collection') return;
    if (_storageId.isEmpty) {
      setState(() => _notice = '${_L10n.bulkBarNoStorageText} · ${_L10n.bulkBarNoSettingsJump}');
      return;
    }
    final Map<String, Object?>? res = await bulkCall(
        widget.facade,
        _access ?? Access(refusal: 'права не прочитаны - цель не подписана'),
        'bulk_download',
        <String, Object?>{
          'collection_id': _collectionId(),
          'storage_id': _storageId,
        },
        'queue',
        (String text) => setState(() => _notice = text));
    if (res == null) return;
    final Object? queued = res['queued'];
    setState(() => _notice = '${_L10n.bulkBarQueuedPrefix}${queued is num ? queued.toInt() : 0}'
        '${_L10n.bulkBarFromPrefix}${res['total'] ?? 0}${skipNoteOf(res)}');
    await _reloadLoadedPages();
  }

  /// «Операции…» панели папки - тот же [BulkDialog] с папкой-целью (канон
  /// `col-ops` -> openBulk, `bulkTarget` папки): цели уходят с
  /// `collection_id`, а связи - явным списком строк папки.
  Future<void> _openFolderBulk() async {
    final int id = _collectionId();
    final Map<String, Object?>? node = _collectionNode();
    final Object? title = node?['name'];
    final String? result = await showDialog<String>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'закрыть диалог операций',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      animationStyle: AnimationStyle(
        duration: durationExpand(),
        curve: kMetrics.easeExpressive,
        reverseCurve: kMetrics.easeExit,
      ),
      routeSettings: const RouteSettings(name: 'folder-bulk-dialog'),
      builder: (BuildContext context) => BulkDialog(
        facade: widget.facade,
        ids: const <int>[],
        access: _access ?? Access(refusal: 'права не прочитаны - цель не подписана'),
        onReload: _reloadLoadedPages,
        collectionId: id,
        collectionName: title is String && title.isNotEmpty ? title : '$id',
        folderIds: _folderRowIds,
      ),
    );
    // Удаление строк не зовёт onReload само (сводка - результат диалога):
    // после него список и выделение перечитываются, как в _openBulk.
    if (result != null && result.startsWith(_L10n.bulkBarRemoveSuccessPrefix)) {
      setState(() => _selected.clear());
      await _reloadLoadedPages();
    }
  }

  Future<String?> _askCollectionName(
      String title, String acceptLabel, String route) {
    return showDialog<String>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'закрыть диалог имени папки',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      routeSettings: RouteSettings(name: route),
      builder: (BuildContext context) =>
          CollectionNameDialog(title: title, acceptLabel: acceptLabel),
    );
  }

  /// Отказ фасада приходит внутри ответа 200 с полем `error` (гейт 18+,
  /// «ничего не выбрано», битый запрос): называем его текстом, а не молчим.
  String? _refusalOf(Map<String, Object?> res) {
    final error = res['error'];
    return error is String && error.isNotEmpty ? error : null;
  }

  List<Map<String, Object?>> _rowsOf(Map<String, Object?> res) {
    final rows = res[kRowsKey] as List?;
    return rows == null
        ? const <Map<String, Object?>>[]
        : rows.cast<Map<String, Object?>>();
  }

  String _rowSemantics(Map<String, Object?> row, int index) {
    final title = row['title'] is String ? row['title'] as String : 'строка $index';
    final channel = row['channel'] is String ? row['channel'] as String : 'без канала';
    final parts = <String>[
      title,
      statusLabelOf(row),
      channel,
      durationOf(row['duration_s']),
      if (row['media_label'] is String) row['media_label'] as String,
      if (row['user_rating'] is num && (row['user_rating'] as num) > 0)
        'рейтинг ${(row['user_rating'] as num).toInt()}',
      // «просмотрено» - тот же badge канона (`watchBadge` app.js:3525),
      // знак строки: ячейка «✓» рисует его визуально, AT читает строку
      // одним узлом с этой подписью (§3.1, grid_cells.dart).
      if (watchedOf(row)) 'просмотрено',
      if (row['has_thumb'] == true) 'обложка есть',
      if (row['has_thumb'] == false) 'нет обложки',
    ];
    return parts.join(', ');
  }

  /// Состояние Ctrl: в этом SDK у `KeyEvent` нет `isControlPressed` и
  /// `modifiers` (найдено flutter analyze), поэтому модификатор ведётся
  /// локально по down/up событийам контрольных клавиш - тот же приём, что
  /// тесты: sendKeyDownEvent(controlLeft) … sendKeyUpEvent(controlLeft).
  bool _controlDown = false;

  /// Клавиатура строки - канон `bindGridItems` и docs/DESIGN-UI.md §733:
  /// Enter - карточка, Ctrl+Enter - плеер, Space - выбор, Home/End - первая/
  /// последняя строка окна (app.js:7231-7237; край сначала прокручивается -
  /// ListView строит только видимое). Стрелки и Tab возвращаются `ignored` и
  /// ведёт их default traversal по строкам.
  KeyEventResult _handleRowKey(Map<String, Object?> row, int id, KeyEvent event) {
    final key = event.logicalKey;
    if (key == LogicalKeyboardKey.controlLeft || key == LogicalKeyboardKey.controlRight) {
      _controlDown = event is KeyDownEvent;
      return KeyEventResult.ignored;
    }
    if (event is! KeyDownEvent) return KeyEventResult.ignored;
    if (key == LogicalKeyboardKey.home || key == LogicalKeyboardKey.end) {
      _focusEdgeRow(toEnd: key == LogicalKeyboardKey.end);
      return KeyEventResult.handled;
    }
    if (key == LogicalKeyboardKey.space) {
      _toggleSelected(id);
      return KeyEventResult.handled;
    }
    if (key == LogicalKeyboardKey.enter || key == LogicalKeyboardKey.numpadEnter) {
      if (_controlDown) {
        _play(id);
      } else {
        _openCard(row, id, _rowNode(id));
      }
      return KeyEventResult.handled;
    }
    return KeyEventResult.ignored;
  }

  /// Команды окна (DESIGN-UI §5.3, shortcuts.dart): библиотека ведёт свои -
  /// поиск, Esc, выделение, список и переиндексацию; `?` не её - шпаргалку
  /// открывает оболочка окна (app.dart), поэтому здесь отказ (false).
  bool _command(AppCommand command) {
    switch (command) {
      case AppCommand.focusSearch:
        _searchNode.requestFocus();
        // Ввод продолжает прежний запрос: текст выделен, первое же нажатие
        // заменяет старый поиск, курсор - в конец.
        _searchText.selection = TextSelection(
            baseOffset: 0, extentOffset: _searchText.text.length);
        return true;
      case AppCommand.escape:
        return _escape();
      case AppCommand.clearSelection:
        if (_selected.isEmpty) return false;
        _clearSelection();
        return true;
      case AppCommand.focusList:
        _listNode.requestFocus();
        return true;
      case AppCommand.reindex:
        unawaited(_reindex());
        return true;
      case AppCommand.help:
        return false;
    }
  }

  /// Esc по контексту (§5.3): открытые меню toolbar/колонок, затем
  /// выезжающая панель дерева, затем панель фильтров, затем активный
  /// фильтр/поиск. Ничего не открыто - команда не обработана, и клавиша идёт
  /// дальше (диалоги закрывает своя ловушка §3.8).
  bool _escape() {
    if (_actionsController.isOpen) {
      _actionsController.close();
      return true;
    }
    if (_columnsController.isOpen) {
      _columnsController.close();
      return true;
    }
    if (_drawerOpen) {
      setState(() => _drawerOpen = false);
      return true;
    }
    if (_filtersOpen) {
      setState(() => _filtersOpen = false);
      return true;
    }
    if (_searchText.text.isNotEmpty || _filtersActive) {
      _resetFilters();
      return true;
    }
    return false;
  }

  /// F5 (§5.3): та же переиндексация, что цель меню «Переиндексировать»
  /// ([_startScan]: право sources подписано до запроса, отказ сервера - его
  /// текстом). Если уже идёт скан или очередь - сначала подтверждение
  /// (§3.8): горячая клавиша не запускает вторую работу поверх первой молча.
  Future<void> _reindex() async {
    final int queued = (_stats?['queued'] as num?)?.toInt() ?? 0;
    if (_scanRunning || queued > 0) {
      final bool? go = await _confirmReindex(queued: queued);
      if (go != true || !mounted) return;
    }
    await _startScan();
  }

  /// Подтверждение F5 при идущем скане/очереди: вход - «Отмена» (§3.8,
  /// не-разрушительный дефолт), «Переиндексировать» - та же цель скана.
  Future<bool?> _confirmReindex({required int queued}) {
    return showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      routeSettings: const RouteSettings(name: 'reindex-confirm'),
      builder: (BuildContext context) => DialogScaffold(
        title: _L10n.libraryViewReindexConfirmTitle,
        exitName: 'decline',
        showExitIcon: false,
        body: (BuildContext context, DialogTrap trap) => <Widget>[
          Text(
            _scanRunning
                ? _L10n.libraryViewReindexConfirmScanText
                : '${_L10n.libraryViewReindexConfirmQueueHead}${pluralRows(queued)}'
                    '${_L10n.libraryViewReindexConfirmQueueTail}',
            style: Theme.of(context).textTheme.bodyMedium,
          ),
        ],
        actions: (BuildContext context, DialogTrap trap) => <Widget>[
          FilledButton(
            focusNode: trap.node('accept'),
            onPressed: () => Navigator.pop(context, true),
            child: Text(_L10n.btnRescan),
          ),
          OutlinedButton(
            focusNode: trap.node('decline'),
            onPressed: () => Navigator.pop(context, false),
            child: Text(_L10n.btnStop),
          ),
        ],
      ),
    );
  }

  /// Home/End: край списка сначала показывается (jumpTo края), затем строка
  /// края получает фокус после кадра - ListView строит её только когда она в
  /// окне. Пустой список и нечисловой id края ничего не делают.
  void _focusEdgeRow({required bool toEnd}) {
    if (_rows.isEmpty) return;
    final Map<String, Object?> edge = toEnd ? _rows.last : _rows.first;
    final Object? rawId = edge['id'];
    if (rawId is! num) return;
    final int edgeId = rawId.toInt();
    if (_listScroll.hasClients) {
      _listScroll.jumpTo(
          toEnd ? _listScroll.position.maxScrollExtent : 0);
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final FocusNode? node = _rowNodes[edgeId];
      if (node != null && node.parent != null) node.requestFocus();
    });
  }

  /// Space/чекбокс: выбор строки, карточку не открывает (тот же
  /// `stopPropagation` на `.row-check` в ui_src/app.js:3423). Выбор - Set
  /// канона `state.selected`: строка добавляется и снимается по id.
  void _toggleSelected(int id) {
    setState(() {
      if (_selected.contains(id)) {
        _selected.remove(id);
      } else {
        _selected.add(id);
      }
    });
  }

  /// Снять выбор (канон `clearSelection` app.js:7141-7147: галка «выбрать
  /// всё» снимается вместе со списком).
  void _clearSelection() {
    setState(() => _selected.clear());
  }

  /// Галка «выбрать всё» канона (`#sel-all` change app.js:7282-7289 ведёт
  /// все отрисованные строки окна прокрутки). Здесь - все загруженные
  /// строки: виртуальное окно браузера отмечает отрисованные, форма
  /// названа расхождением (roving грид-ролей канона не перенесён).
  void _selectAll(bool on) {
    setState(() {
      // Все строки с числовым id; id 0 - честный id (фикстуры тестов и
      // первые строки), не «пустой»: прежний фильтр `where(id > 0)` терял
      // его (факт прогона: «выбрать всё» давало 2 из 3). Строки без
      // числового id пропускаются - их выбор не имеет смысла в проводке.
      final List<int> ids = <int>[];
      for (final Map<String, Object?> row in _rows) {
        if (row['id'] is num) ids.add((row['id'] as num).toInt());
      }
      if (on) {
        _selected.addAll(ids);
      } else {
        _selected.removeAll(ids);
      }
    });
  }

  bool get _allChecked => _rows.isNotEmpty && _rows.every(
      (Map<String, Object?> row) => row['id'] is num && _selected.contains((row['id'] as num).toInt()));

  /// Скан идёт: канон `snap.scan && snap.scan.running` (app.js:1150) -
  /// сервер отдаёт bool, мок мог бы отдать 1, обе формы читаются.
  bool get _scanRunning =>
      _scan != null && (_scan!['running'] == true || _scan!['running'] == 1);

  /// Перечитывание загруженных страниц после операций (канон `renderGrid`
  /// после сводки: статусы и пометки строк приходят от сервера заново).
  /// Порядок запроса тот же (`_orderArg`), `total` обновляется из первой
  /// страницы (после удаления строк счётчик честный, а не прежний).
  Future<void> _reloadLoadedPages() async {
    final int loaded = _rows.length;
    final List<Map<String, Object?>> fresh = <Map<String, Object?>>[];
    int offset = 0;
    while (offset < loaded) {
      try {
        final Map<String, Object?> res = await widget.facade.call('list_videos',
            <String, Object?>{'scope': _scope, 'exclude_adult': true,
              ..._filterArgs(),
              'offset': offset,
              'limit': kPageLimit, 'order': _orderArg()});
        final String? refusal = _refusalOf(res);
        if (refusal != null) {
          setState(() => _error = refusal);
          return;
        }
        if (res[kRowsKey] is! List) {
          setState(() => _error = _L10n.libraryViewRowsUnread);
          return;
        }
        final List<Map<String, Object?>> page = _rowsOf(res);
        if (page.isEmpty) break;
        fresh.addAll(page);
        if (offset == 0 && res[kTotalKey] is num) {
          _total = (res[kTotalKey] as num).toInt();
        }
        offset += page.length;
      } catch (error) {
        setState(() => _error = 'список не перечитан: $error');
        return;
      }
    }
    setState(() => _rows = fresh);
    _dropStaleNodes();
    // Теги библиотеки могли измениться операцией (пометки, папки, выкачка):
    // полоса чипсов перечитывается, как `renderLibTags` канона после
    // изменения списка. Один небольшой вызов на операцию, не на тик.
    await _loadTags();
  }

  /// «Скачать» панели: ОДНО действие на всю группу (канон
  /// `downloadSelection` app.js:1562-1577: бэкенд ставит queued списком id и
  /// запускает однопоточную очередь - параллельных запросов площадке не
  /// появляется). Хранилища нет - отказ текстом канона + названный переход
  /// к настройкам. Сводка канона «В очередь: N из M · пропущено: причины» -
  /// причины приходят из бэка (`reasons` app/gui.py), UI их не угадывает.
  /// Выделение после выкачки снимается (`renderGrid(true)` app.js:1576) и
  /// статусы перечитываются; переход на вкладку очереди - канон
  /// `switchTab("queue")` - оставлен карточке («К очереди»): панель
  /// библиотеки самостоятельна, и сводка выкачки остаётся на месте, а не
  /// теряется вместе с панелью при переключении.
  Future<void> _downloadSelected() async {
    if (_selected.isEmpty) {
      setState(() => _notice = _L10n.bulkBarNoSelectionText);
      return;
    }
    if (_storageId.isEmpty) {
      setState(() => _notice = '${_L10n.bulkBarNoStorageText} · ${_L10n.bulkBarNoSettingsJump}');
      return;
    }
    final Map<String, Object?>? res = await bulkCall(
        widget.facade,
        _access ?? Access(refusal: 'права не прочитаны - цель не подписана'),
        'bulk_download',
        <String, Object?>{'ids': _selected.toList(), 'storage_id': _storageId},
        'queue',
        (String text) => setState(() => _notice = text));
    if (res == null) return;
    final Object? queued = res['queued'];
    setState(() {
      _notice = '${_L10n.bulkBarQueuedPrefix}${queued is num ? queued.toInt() : 0}${_L10n.bulkBarFromPrefix}'
          '${res['total'] ?? 0}${skipNoteOf(res)}';
      _selected.clear();
    });
    await _reloadLoadedPages();
  }

  /// Диалоги группы (§3.8 через `DialogScaffold`): барьер - --veil темы из
  /// реестра, вход решает диалог сам (выход по dialogEnter), возврат
  /// фокуса на инициатор панели - post-frame после pop (тот же факт шага
  /// 3: немедленный requestFocus терялся при disposal маршрута). Сводка
  /// приходит текстом результата и показывается живым регионом экрана.
  Future<void> _openMark(FocusNode opener) async {
    final String? result = await showDialog<String>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'закрыть диалог пометок',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      animationStyle: AnimationStyle(
        duration: durationExpand(),
        curve: kMetrics.easeExpressive,
        reverseCurve: kMetrics.easeExit,
      ),
      routeSettings: const RouteSettings(name: 'mark-dialog'),
      builder: (BuildContext context) => MarkDialog(
        facade: widget.facade,
        ids: _selected.toList(),
        access: _access ?? Access(refusal: 'права не прочитаны - цель не подписана'),
      ),
    );
    _afterDialog(opener, result);
  }

  /// «Операции…» - диалог со смешанными правами (цели внутри подписываются
  /// отдельно - тот же канон); результат удаления строк снимает выделение
  /// и перечитывает список (renderGrid(true) после сводки app.js:1729).
  Future<void> _openBulk(FocusNode opener) async {
    final String? result = await showDialog<String>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'закрыть диалог операций',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      animationStyle: AnimationStyle(
        duration: durationExpand(),
        curve: kMetrics.easeExpressive,
        reverseCurve: kMetrics.easeExit,
      ),
      routeSettings: const RouteSettings(name: 'bulk-dialog'),
      builder: (BuildContext context) => BulkDialog(
        facade: widget.facade,
        ids: _selected.toList(),
        access: _access ?? Access(refusal: 'права не прочитаны - цель не подписана'),
        onReload: _reloadLoadedPages,
      ),
    );
    if (result != null && result.startsWith(_L10n.bulkBarRemoveSuccessPrefix)) {
      setState(() => _selected.clear());
      await _reloadLoadedPages();
    }
    _afterDialog(opener, result);
  }

  void _afterDialog(FocusNode opener, String? result) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final bool back = opener.parent != null;
      if (result != null) {
        // Сводка операции остаётся: отказ возвратить фокус (цель панели снята
        // с дерева после операции - выбор пуст или список перечитан) назван
        // appended-подписью, а не заменяет сводку (факт widget-теста шага 4:
        // сводка «Убраны строки из индекса» терялась).
        setState(() => _notice = result +
            (back ? '' : ' · фокус не возвратился на цель панели: '
                'выбор или список изменились'));
        if (back) opener.requestFocus();
      } else if (back) {
        opener.requestFocus();
      } else {
        setState(() => _notice = 'фокус не возвратился на цель панели: '
            'выбор или список изменились');
      }
      _dropStaleNodes();
    });
  }

  /// Сводка диалогов операций с диском: у них нет своего результата-строки
  /// (сводку печатает сам диалог живым регионом), поэтому возврат фокуса на
  /// инициатора делается здесь без подмены ответа экрана.
  Future<void> _openDiskDialog(Widget dialog, String opener) async {
    await showDialog<void>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'закрыть диалог операции с диском',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      animationStyle: AnimationStyle(
        duration: durationExpand(),
        curve: kMetrics.easeExpressive,
        reverseCurve: kMetrics.easeExit,
      ),
      builder: (BuildContext context) => dialog,
    );
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final FocusNode? node = _barNodes[opener];
      if (node != null && node.parent != null) node.requestFocus();
    });
  }

  Access get _dialogAccess =>
      _access ?? Access(refusal: 'права не прочитаны - цель не подписана');

  /// «Переупаковать…» (канон `repack-btn`, index.html:128-129): область -
  /// выделение или текущая область дерева, форма запроса - `repackRequest`.
  Future<void> _openRepack() async {
    await _openDiskDialog(
        RepackDialog(
          facade: widget.facade,
          access: _dialogAccess,
          selectedIds: _selected.toList(),
          scope: _scope,
          tree: _treeSnapshot.value,
        ),
        'menu');
  }

  /// «Перенести…» (канон `sel-move`, index.html:188-189): без выделения
  /// канон отвечает «Сначала выберите строки» - здесь тем же текстом.
  /// `opener` - узел фокуса инициатора (у цели sel-bar и у кнопки toolbar он
  /// свой): возврат фокуса после диалога ведёт обход на нажатый узел (§3.8).
  Future<void> _openMigrate(String opener) async {
    if (_selected.isEmpty) {
      setState(() => _notice = _L10n.libraryViewDiskNoSelection);
      return;
    }
    await _openDiskDialog(
        MigrateDialog(
          facade: widget.facade,
          access: _dialogAccess,
          selectedIds: _selected.toList(),
          storages: _storages,
          initialStorageId: _storageId,
        ),
        opener);
  }

  /// «Сверка и дубликаты» (канон `dedupe-btn`/`verify-btn`,
  /// index.html:126-131): кнопка «Целостность» открывает диалог сразу
  /// на проверке (канон `runVerify`), «Дубликаты» - на списке копий.
  Future<void> _openDedupe({bool autoVerify = false}) async {
    await _openDiskDialog(
        DedupeDialog(
          facade: widget.facade,
          access: _dialogAccess,
          selectedIds: _selected.toList(),
          scope: _scope,
          scan: _scan,
          autoVerify: autoVerify,
        ),
        'menu');
  }

  /// Одиночный клик/Enter: карточка строки (диалог §3.8). Карточки
  /// складываются стеком маршрутов: вложенная карточка лежит поверх, закрытие
  /// возвращает к предыдущей (канон ведёт стек оверлеев, app.js:4825-4831).
  /// Двойной жест - плеер, одинарный не открывается, пока жест не различён
  /// (задержка двойного нажатия по умолчанию 300 мс против 240 мс в
  /// ui_src/app.js:3410 - расхождение названо).
  Future<void> _openCard(Map<String, Object?> row, int id, FocusNode opener) async {
    setState(() {
      _cardOpen += 1;
      _openRowIds.add(id);
    });
    final VideoCardOutcome? outcome = await showDialog<VideoCardOutcome>(
      context: context,
      // Затемнение под карточкой - --veil темы из реестра; барьер гасит
      // список (эквивалент overlay + aria-modal в ui_src/index.html).
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'закрыть карточку',
      // Ловушка Tab: обход замыкается внутри маршрута диалога и не уходит в
      // затемнённый список (APG Dialog (Modal), §3.8). Публичного `FocusTrap`
      // в этом SDK нет - граница focus-scope маршрута.
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      // Вход карточки решает сама: фокус на выход (§3.8), не на первый
      // контрол маршрута.
      requestFocus: false,
      // Карточка входит за --dur-slow-01, фон за --dur-slow-02 (CSS);
      // AnimationStyle один: взят медленный вход карточки с кривой
      // expressive, обратный ход - easeExit. Асимметрия названа.
      animationStyle: AnimationStyle(
        duration: durationExpand(),
        curve: kMetrics.easeExpressive,
        reverseCurve: kMetrics.easeExit,
      ),
      routeSettings: const RouteSettings(name: 'video-card'),
      builder: (context) => VideoCardDialog(
        facade: widget.facade,
        videoId: id,
        access: _access ?? Access(refusal: 'права не прочитаны - цель не '
            'подписана'),
        opener: widget.opener ?? const BrowserOpener(),
        mesh: _mesh,
        meshEnabled: widget.settings['mesh_enabled'] == true,
        onOpenQueue: widget.onOpenQueue,
        onChanged: _reloadLoadedPages,
      ),
    );
    setState(() {
      _cardOpen -= 1;
      _openRowIds.remove(id);
    });
    if (outcome == VideoCardOutcome.play) {
      // Карточка закрыта (её pop случился выше), маршрут плеера - отдельный:
      // вкладывать его в диалог нельзя (§3.8).
      await _openPlayer(id);
      if (!mounted) return;
    }
    // Возврат фокуса на инициатора (ui_src/app.js: dialogLeave): в браузере
    // возврат происходит, когда оверлей скрыт (MutationObserver по hidden),
    // поэтому и здесь он после кадра, когда маршрут диалога снят - немедленный
    // requestFocus под ещё живым барьером терялся при disposal маршрута
    // (найдено фактом прогона теста: isFocused оставался none).
    // `opener.parent != null` - публичный признак «узел ещё в focus-дереве»
    // (`attached` в этом SDK нет - найдено flutter analyze).
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (opener.parent != null) {
        opener.requestFocus();
      } else {
        setState(() => _notice = 'фокус не возвратился на строку: строка '
            'исчезла из окна прокрутки');
      }
      _dropStaleNodes();
    });
  }

  /// Двойной клик/Ctrl+Enter и play плитки: встроенный плеер Choreia
  /// полноэкранным маршрутом (`player_screen.dart`). Право `read` подписано до
  /// чтения строки, `watch` плеер подписывает до байтов сам; страница сервера
  /// `/watch/<id>` остаётся запасным выходом внутри плеера («Открыть в
  /// браузере»).
  Future<void> _play(int id) async {
    final access = _access;
    if (access == null) {
      setState(() => _notice = 'права не прочитаны: плеер не открывается');
      return;
    }
    if (!access.has('read')) {
      setState(() => _notice = access.denial('read'));
      return;
    }
    await _openPlayer(id);
  }

  /// Полноэкранный маршрут плеера: список остаётся под ним, права и адреса
  /// байтов передаются снимком этого экрана. Карточка, попросившая плеер,
  /// уже закрыта ([VideoCardOutcome.play] возвращается после её pop).
  Future<void> _openPlayer(int id) async {
    final access = _access;
    final media = widget.media;
    if (access == null) {
      setState(() => _notice = 'права не прочитаны: плеер не открывается');
      return;
    }
    if (media == null) {
      setState(() => _notice = 'адрес медиа не назван: плеер не открывается '
          '(фасад не умеет отдавать /media)');
      return;
    }
    await Navigator.of(context).push<void>(MaterialPageRoute<void>(
      fullscreenDialog: true,
      settings: const RouteSettings(name: 'player'),
      builder: (BuildContext context) => PlayerScreen(
        videoId: id,
        facade: widget.facade,
        media: media,
        access: access,
        opener: widget.opener ?? const BrowserOpener(),
        engineFactory: widget.engineFactory,
      ),
    ));
  }

  /// «Файл журнала» - нативная цель `open_log` (канон `#log-open`,
  /// ui_src/index.html:499): окно само открывает omnistash.log ассоциацией
  /// Windows (native.dart). Успех называет путь - канон печатает
  /// `«Журнал: <path>»` из ответа цели (ui_src/app.js:7363); отказ (журнала
  /// нет, процесс не запустился) называется в полосе ответа, а не глотается.
  Future<void> _openLog() async {
    final LogOpen result =
        await (widget.opener ?? const BrowserOpener()).openLog();
    if (!mounted) return;
    setState(() => _notice =
        result.failure ?? 'Журнал: ${result.path ?? 'путь не назван'}');
  }

  /// «Переиндексировать» - `start_scan` (канон app.js:5748-5757): право
  /// sources подписано до запроса (§4), отказ сервера (нет хранилища, скан уже
  /// идёт) называется его текстом (§8), ход виден полосой из poll.
  Future<void> _startScan() async {
    final Access access =
        _access ?? Access(refusal: 'права не прочитаны - цель не подписана');
    if (!access.has(kScanScope)) {
      setState(() => _notice = access.denial(kScanScope));
      return;
    }
    try {
      final Map<String, Object?> res =
          await widget.facade.call('start_scan', null);
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        setState(() => _notice = refusal);
        return;
      }
      await _pollJournal();
    } on ApiFailure catch (failure) {
      setState(() => _notice = failure.reason);
    } catch (error) {
      setState(() => _notice = 'скан не запустился: $error');
    }
  }

  /// «Отмена» у идущего скана - `stop_scan`: скан заканчивает текущий файл и
  /// выходит, ход остаётся полосой poll. Право то же (sources).
  Future<void> _stopScan() async {
    final Access access =
        _access ?? Access(refusal: 'права не прочитаны - цель не подписана');
    if (!access.has(kScanScope)) {
      setState(() => _notice = access.denial(kScanScope));
      return;
    }
    try {
      final Map<String, Object?> res =
          await widget.facade.call('stop_scan', null);
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        setState(() => _notice = refusal);
        return;
      }
      if (res['ok'] != true) {
        setState(() => _notice = _L10n.libraryViewScanNotRunning);
      }
      await _pollJournal();
    } on ApiFailure catch (failure) {
      setState(() => _notice = failure.reason);
    } catch (error) {
      setState(() => _notice = 'скан не остановился: $error');
    }
  }

  /// «Добавить» - оверлей флоу добавления (канон `openAdd`, app.js:5727):
  /// диалог сам опрашивает add_flow и подписывает цели queue (add_flow.dart).
  /// Итог фазы D перечитывает список: добавленный источник уже в индексе.
  Future<void> _openAdd() async {
    final bool? added = await showAddSourceDialog(
      context,
      facade: widget.facade,
      access: _access ?? Access(refusal: 'права не прочитаны - цель не подписана'),
      opener: widget.opener,
      storages: _storages,
      storageId: _storageId,
    );
    if (!mounted || added != true) return;
    await _loadFirst();
    await _pollJournal();
  }

  Widget _buildRow(BuildContext context, int index, double availableWidth) {
    final theme = Theme.of(context);
    final themeId = themeIdOf(context);
    final row = _rows[index];
    final id = row['id'] is num ? (row['id'] as num).toInt() : index;
    final picked = _selected.contains(id);
    final node = _rowNode(id);
    final hovered = _hoverId == id;
    final focused = _focusedId == id;
    final ring = focusRing(themeId);
    final ColorScheme scheme = theme.colorScheme;
    // hover/selected - роли --hover и --selected из реестра (тот же порядок
    // различимости, что `.row:hover`/`.row.selected` в ui_src/app.css: выбор
    // виден и под курсором, поэтому выбор приоритетнее наведения). Покой
    // прозрачен: строка лежит на плоскости панели, а не на своём тоне.
    final Color background = picked
        ? roleColor(themeId, 'selected')
        : hovered
            ? roleColor(themeId, 'hover')
            : Colors.transparent;
    return Focus(
      // Стабильный ключ строки: после перезагрузки страницы/сортировки
      // элемент находит свою строку по id, а не по номеру в списке.
      key: ValueKey<String>('row-$id'),
      focusNode: node,
      // Строка доступна с клавиатуры: узел строки, а не internal focus
      // контролов (внутренний узел не дал бы различить Enter и Space).
      canRequestFocus: true,
      // Чекбокс строки не отдельная точка Tab: канон обходит input
      // (`.row-check` без tabindex-точки в roving-обходе грида), выбор ведётся
      // Space на строке и кликом чекбокса - названо решением шага 4 и
      // расхождением формы (roving tabindex канона не перенесён).
      descendantsAreFocusable: false,
      onKeyEvent: (FocusNode node, KeyEvent event) => _handleRowKey(row, id, event),
      onFocusChange: (bool hasFocus) => setState(() => _focusedId = hasFocus
          ? id
          : (_focusedId == id ? null : _focusedId)),
      child: MouseRegion(
        cursor: SystemMouseCursors.click,
        onEnter: (_) => setState(() => _hoverId = id),
        onExit: (_) => setState(() => _hoverId = _hoverId == id ? null : _hoverId),
        child: GestureDetector(
          onTap: () => _openCard(row, id, node),
          onDoubleTap: () => _play(id),
          child: Semantics(
            // Эквивалент aria из DESIGN-UI §3.1: строка названа целиком,
            // выбор передаётся отдельным свойством, активация - одиночный
            // клик (карточка), не выбор. Флаг `focused` кладётся явно:
            // Semantics-узел строки не получает состояние фокуса сам (Focus
            // не аннотирует семантику, это делают контролы Material), и без
            // него AT не объявил бы, на какой строке фокус.
            label: _rowSemantics(row, index),
            selected: picked,
            button: true,
            focused: focused,
            onTap: () => _openCard(row, id, node),
            child: Stack(
              children: <Widget>[
                // Плоский слой строки: подсветка hover/selected, разделитель
                // канона (`.row` border-bottom --line) и левая полоса выбора
                // (`.row.picked` inset 3px --accent; здесь --s-1 - ближайший
                // шаг kMetrics, расхождение в 1 px названо). Это заливка и
                // границы, а не пара теней: строки виртуализированы и длинны,
                // тень на каждой - paint-цена (DESIGN-NEOMORPHISM §1.3, §5.7).
                Positioned.fill(
                  child: DecoratedBox(
                    key: ValueKey<String>('row-surface-$id'),
                    decoration: BoxDecoration(
                      color: background,
                      border: Border(
                        bottom: BorderSide(color: scheme.outlineVariant),
                        left: picked
                            ? BorderSide(
                                color: scheme.primary, width: kMetrics.s1)
                            : BorderSide.none,
                      ),
                    ),
                  ),
                ),
                Container(
                  padding: EdgeInsets.symmetric(horizontal: kMetrics.s4),
                  child: Center(
                    // Ячейки канона `rowHtml` (grid_cells.dart): тот же
                    // состав видимых колонок, что шапка (гейты `col_*`), тот
                    // же порядок и веса wide/narrow по breakpoint канона.
                    child: rowCells(context, themeId, row, _columns,
                        index, picked, () => _toggleSelected(id), availableWidth),
                  ),
                ),
                if (focused)
                  // Кольцо фокуса рисуется поверх строки (Stack overlay), а не
                  // внутри её контейнера: границы внутри сдвигали содержимое
                  // строки за её slot, и клик попадал в соседнюю строку -
                  // найдено фактом прогона теста (hit test на «Клип 0» давал
                  // _RenderListTile соседней строки). В CSS это два box-shadow
                  // наружу (--focus-ring: 2px --bg, 4px --focus), здесь две
                  // границы поверх строки: форма названа расхождением, ширины и
                  // цвета читаются из токенов. IgnorePointer - кольцо не
                  // перехватывает клик по строке.
                  Positioned.fill(
                    child: IgnorePointer(
                      child: Container(
                        decoration: BoxDecoration(
                          border: Border.all(color: ring.ring, width: ring.ringWidth),
                        ),
                        child: Container(
                          decoration: BoxDecoration(
                            border: Border.all(color: ring.gap, width: ring.gapWidth),
                          ),
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  /// Свёрнутость группы по ключу: тап заголовка прячет/показывает содержимое.
  void _toggleGroup(String key) {
    setState(() {
      if (!_collapsedGroups.remove(key)) _collapsedGroups.add(key);
    });
  }

  /// Сгруппированный список «Артист → Альбом» (L1.1, упрощённо): заголовки
  /// групп и обычные строки одним плоским ListView. Строка берётся по
  /// исходному индексу - фокус, выбор, карточка и плеер не меняются.
  ///
  /// Подпись «показано X из Y» честна: группа считает только загруженные
  /// строки, а полный состав группы сервер не отдаёт (COUNT по меткам - не
  /// этот шаг); Y - total ответа списка.
  Widget _groupedRows(BuildContext context, double viewport) {
    final ThemeData theme = Theme.of(context);
    final List<MusicGroupEntry> entries =
        buildMusicGroups(_rows, collapsed: _collapsedGroups);
    final bool more = _rows.length < _total;
    final double rowExtent = rowHeight(
        MediaQuery.textScalerOf(context).scale(fontPxOf(context)));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Padding(
          padding: EdgeInsets.symmetric(
              horizontal: kMetrics.s4, vertical: kMetrics.s1),
          child: Text(
            groupLoadedLabel(_rows.length, _total),
            key: const Key('group-loaded'),
            style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant),
          ),
        ),
        Expanded(
          child: ListView.builder(
            controller: _listScroll,
            itemCount: entries.length + (more ? 1 : 0),
            itemBuilder: (BuildContext context, int item) {
              if (item >= entries.length) return _moreCell(context);
              final MusicGroupEntry entry = entries[item];
              return switch (entry) {
                MusicTrackEntry(:final int index) => SizedBox(
                    height: rowExtent,
                    child: _buildRow(context, index, viewport)),
                MusicArtistHeader(
                  :final String artist,
                  :final String? tag,
                  :final int count,
                  :final bool expanded
                ) =>
                  MusicGroupHeader(
                    key: ValueKey<String>(artistGroupKey(tag)),
                    level: MusicGroupLevel.artist,
                    label: artist,
                    count: count,
                    expanded: expanded,
                    partial: more,
                    onTap: () => _toggleGroup(artistGroupKey(tag)),
                    onSelect: () =>
                        _selectGroup(MusicGroupLevel.artist, tag, null),
                    onCollect: () =>
                        _collectGroup(MusicGroupLevel.artist, tag, null),
                  ),
                MusicAlbumHeader(
                  :final String? artistTag,
                  :final String album,
                  :final String? albumTag,
                  :final int count,
                  :final bool expanded
                ) =>
                  MusicGroupHeader(
                    key: ValueKey<String>(albumGroupKey(artistTag, albumTag)),
                    level: MusicGroupLevel.album,
                    label: album,
                    count: count,
                    expanded: expanded,
                    partial: more,
                    onTap: () => _toggleGroup(albumGroupKey(artistTag, albumTag)),
                    onSelect: () =>
                        _selectGroup(MusicGroupLevel.album, artistTag, albumTag),
                    onCollect: () =>
                        _collectGroup(MusicGroupLevel.album, artistTag, albumTag),
                  ),
              };
            },
          ),
        ),
      ],
    );
  }

  /// Ячейка «Ещё» - та же цель догрузки следующей страницы, что в списке
  /// (канон подгружает страницы по прокрутке `ensureRange`, app.js:3308;
  /// отдельная цель названа расхождением формы шага 1). В режиме плитки она
  /// занимает ту же ячейку сетки, чтобы ряд не рассыпался.
  Widget _moreCell(BuildContext context) {
    return Semantics(
      label: 'загрузить ещё строки: осталось $_total из ${_total - _rows.length}',
      child: FilledButton(
        onPressed: _loadMore,
        child: Text('Ещё (${_total - _rows.length})'),
      ),
    );
  }

  /// Режим плиток канона (`#grid-rows.tiles`, app.css:647-651 + `tileCols`
  /// app.js:2967-2972): колонок столько, сколько влезло по ширине контейнера,
  /// зазор - `gap` размерного ряда, высота ячейки - `row` канона (виртуализация
  /// считает по ней, поэтому `childAspectRatio` = w/row, а не по содержимому).
  /// `GridView.builder` строит только видимые ячейки - тот же признак
  /// «появилось на экране», что `requestThumbsForWindow` канона (app.js:3044-3055).
  Widget _buildTiles(BuildContext context, double width) {
    final ({double w, double row, double gap}) cfg =
        kTileSizes[_tileSize] ?? kTileSizes['medium']!;
    final int cols = tileColsFor(width, _tileSize);
    final int itemCount = _rows.length + (_rows.length < _total ? 1 : 0);
    return NeumorphicSurface(
      // Один колодец на всю сетку, а не пара теней на каждой плитке: глубина
      // региона, не 120 отдельных отрисовок (DESIGN-NEOMORPHISM §1.3, §5.7).
      // Плитки (tiles.dart) остаются плоскими карточками на этой подложке.
      depth: NeumorphicDepth.inset,
      radius: BorderRadius.circular(kMetrics.r3),
      color: Theme.of(context).colorScheme.surfaceContainerLowest,
      child: GridView.builder(
        padding: EdgeInsets.all(cfg.gap),
        itemCount: itemCount,
        gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
          crossAxisCount: cols,
          mainAxisSpacing: cfg.gap,
          crossAxisSpacing: cfg.gap,
          childAspectRatio: cfg.w / cfg.row,
        ),
        itemBuilder: (BuildContext ctx, int index) {
          if (index >= _rows.length) return _moreCell(ctx);
          return _buildTile(ctx, index);
        },
      ),
    );
  }

  /// Плитка строки: обложка лениво (`_thumbFor` ставит id в очередь при
  /// первом построении ячейки - тот же канон `requestThumbsForWindow`,
  /// вызываемый из `renderGridRows`), чекбокс «Выбрать плитку», play-кнопка,
  /// бейджи статуса/рейтинга/«просмотрено», название и подпись.
  Widget _buildTile(BuildContext context, int index) {
    final String themeId = themeIdOf(context);
    final Map<String, Object?> row = _rows[index];
    final int id = row['id'] is num ? (row['id'] as num).toInt() : index;
    final bool picked = _selected.contains(id);
    final ({Uint8List? bytes, bool awaiting}) thumb = _thumbFor(row);
    // Ширина ячейки в физических пикселях: декодер уменьшает кадр до неё, а не
    // держит полный 1280×720 на плитку 240×135 (число из TILE × dpr, не литерал).
    final ({double w, double row, double gap}) cfg =
        kTileSizes[_tileSize] ?? kTileSizes['medium']!;
    return KeyedSubtree(
      // Ключ плитки по id: смена порядка/страницы не пересоздаёт соседнюю
      // ячейку с чужим состоянием фокуса.
      key: ValueKey<String>('tile-$id'),
      child: tileCard(
        context, themeId, row,
        picked: picked,
        bytes: thumb.bytes,
        awaiting: thumb.awaiting,
        cacheWidth: (cfg.w * MediaQuery.devicePixelRatioOf(context)).round(),
        onToggle: () => _toggleSelected(id),
        onOpen: () => _openCard(row, id, _rowNode(id)),
        onPlay: () => _play(id),
        playNode: _playNode(id),
      ),
    );
  }

  /// Шапка колонок канона (`renderGridHead` из ui_src/app.js + `applyListColumns`):
  /// тот же состав видимых колонок и те же веса, что строки - `headerCells`
  /// из grid_cells.dart (скрытая гейтом `col_*` колонка не рисуется ни там,
  /// ни здесь). Сортируемые колонки - кнопки с направлением ▲/▼: отдельного
  /// флага `aria-sort` в семантике Flutter нет (`SemanticsSortKey` задаёт
  /// только порядок обхода), направление передаётся текстом подписи -
  /// названо расхождением. Форма канона - CSS grid с горизонтальным скроллом
  /// `--list-w`, здесь flex по доступной ширине с весами канонных px-ширин:
  /// расхождение названо, скролл и грид-роли канона не перенесены.
  Widget _buildHeader(BuildContext context, double availableWidth) {
    final ThemeData theme = Theme.of(context);
    // Шапка колонок - плоскость, не материал: тон --surface-2 отличает её
    // от панели, как sticky-шапку канона (`.grid-head`, app.css:871-884).
    // Тени нет: заголовки читаются текстом, а не глубиной.
    return DecoratedBox(
      key: const ValueKey<String>('library-head-plane'),
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainerLow,
        border:
            Border(bottom: BorderSide(color: theme.colorScheme.outlineVariant)),
      ),
      child: Padding(
        padding: EdgeInsets.symmetric(horizontal: kMetrics.s4),
        child: headerCells(context, _columns, _sortCol, _sortDir,
            availableWidth, _allChecked,
            // Галка канона: click из unchecked ставит checked -> все строки,
            // из checked снимает -> снять всех (тот же change-делелегат
            // app.js:7282-7289); mixed в каноне не arises - input обычный,
            // частичный выбор называет счётчик «Выбрано: N» (grid_cells.dart).
            (bool? on) => _selectAll(on == true), _toggleSort),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => ShortcutCommands(
      // Командный слой окна (§5.3): библиотека ведёт свои команды
      // (поиск, Esc, выделение, список, переиндексация), не её - идут выше
      // к оболочке окна (шпаргалка).
      onCommand: _command,
      child: FocusTraversalGroup(
        policy: _traversalPolicy,
        child: LayoutBuilder(
          builder: (BuildContext context, BoxConstraints constraints) {
            final bool narrow = constraints.maxWidth < kLibraryNarrowWidth;
            final Widget page = _buildBody(context, narrow: narrow);
            if (!narrow) {
              // Широкое окно: дерево - постоянный левый рейл, свёрнутый кнопкой
              // заголовка. Список получает остаток ширины.
              return Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  if (_railOpen)
                    SizedBox(width: kTreeRailWidth, child: _treeRail(context)),
                  Expanded(child: page),
                ],
              );
            }
            // Узкое окно: дерево выезжает поверх страницы по гамбургеру;
            // страница под ним не принимает ввод и не читается AT, пока панель
            // открыта (как за барьером диалога).
            return Stack(
              children: <Widget>[
                Positioned.fill(
                  child: IgnorePointer(
                    ignoring: _drawerOpen,
                    child: ExcludeSemantics(excluding: _drawerOpen, child: page),
                  ),
                ),
                if (_drawerOpen) ...<Widget>[
                  Positioned.fill(
                    child: GestureDetector(
                      key: const Key('tree-drawer-barrier'),
                      behavior: HitTestBehavior.opaque,
                      onTap: () => setState(() => _drawerOpen = false),
                      child: ColoredBox(color: veilColor(themeIdOf(context))),
                    ),
                  ),
                  Positioned(
                    left: 0,
                    top: 0,
                    bottom: 0,
                    width: math.min(kTreeRailWidth, constraints.maxWidth),
                    child: MotionSlide(
                      duration: MotionName.medium,
                      offset: const Offset(-kTreeRailWidth, 0),
                      child: _treeRail(context),
                    ),
                  ),
                ],
              ],
            );
          },
        ),
      ));

  /// Дерево областей одним узлом для рейла и выезжающей панели: снимок
  /// poll.tree слушается только здесь (тик с тем же снимком не перестраивает
  /// страницу), цели медиатек ведут в тот же редактор, что прежняя полоса.
  Widget _treeRail(BuildContext context) {
    return Padding(
      padding: EdgeInsets.all(kMetrics.s2),
      // Дерево стоит рядом с Scaffold, а не внутри его Material: InkWell
      // строк требует Material-предка - прозрачный Material возвращает
      // чернилам hover/pressed видимую плоскость.
      child: Material(
        type: MaterialType.transparency,
        child: ValueListenableBuilder<Map<String, Object?>?>(
          valueListenable: _treeSnapshot,
          builder:
              (BuildContext context, Map<String, Object?>? tree, Widget? _) =>
                  LibraryTree(
            tree: tree,
            scope: _scope,
            onScope: _selectScope,
            onCreate: _createCollection,
            onCreateLibrary: () => _openLibraryEditor(),
            onEditLibrary: (Map<String, Object?> library) =>
                _openLibraryEditor(library: library),
            facade: widget.facade,
            access: _access,
            // Счётчики и ошибки медиатек - из libraries_list (дерево отдаёт
            // только узлы навигации).
            libraries: _libraries,
            librariesUnread: _librariesError,
          ),
        ),
      ),
    );
  }

  /// Toolbar области (M1): первичное «Добавить» и меню «⋯» с операциями
  /// диска. Прежний ряд из пяти кнопок сжимался и уезжал за край - редкие
  /// цели спрятаны в меню, а не отняты: каждая открывает свой диалог, и цели
  /// внутри подписывают права сами (read для превью/списка, sources для
  /// правок, queue для ремонта битых - app/http/scopes.py).
  Widget _toolbar(BuildContext context) {
    return Padding(
      padding: EdgeInsets.symmetric(horizontal: kMetrics.s4),
      child: Wrap(
        spacing: kMetrics.s2,
        runSpacing: kMetrics.s2,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: <Widget>[
          Tooltip(
            message: _L10n.btnAddTip,
            child: FilledButton.icon(
              key: const Key('add-source'),
              onPressed: _openAdd,
              icon: Icon(Icons.add, size: kMetrics.s4),
              label: Text(_L10n.btnAdd),
            ),
          ),
          MenuAnchor(
            controller: _actionsController,
            menuChildren: <Widget>[
              MenuItemButton(
                key: const Key('menu-rescan'),
                onPressed: _scanRunning ? null : _startScan,
                child: Text(_L10n.btnRescan),
              ),
              if (_scanRunning)
                MenuItemButton(
                  key: const Key('menu-stop-scan'),
                  onPressed: _stopScan,
                  child: Text(_L10n.btnStop),
                ),
              MenuItemButton(
                key: const Key('menu-verify'),
                onPressed: () => _openDedupe(autoVerify: true),
                child: Text(_L10n.dedupeDialogVerifyButton),
              ),
              MenuItemButton(
                key: const Key('menu-repack'),
                onPressed: _openRepack,
                child: Text(_L10n.repackDialogToolbarLabel),
              ),
              MenuItemButton(
                key: const Key('menu-dedupe'),
                onPressed: _openDedupe,
                child: Text(_L10n.dedupeDialogDedupeToolbarLabel),
              ),
              MenuItemButton(
                key: const Key('menu-migrate'),
                // Цель остаётся доступной без выбора: канон отвечает
                // «Сначала выберите строки» - честный отказ, а не мёртвая
                // кнопка.
                onPressed: () => _openMigrate('menu'),
                child: Text(_L10n.migrateDialogMigrateToolbarLabel),
              ),
            ],
            builder:
                (BuildContext context, MenuController controller, Widget? _) =>
                    Tooltip(
              message: _L10n.libraryViewMoreActionsLabel,
              child: OutlinedButton(
                key: const Key('library-menu'),
                focusNode: _barNode('menu'),
                style: OutlinedButton.styleFrom(
                  minimumSize:
                      Size(kMetrics.targetMin, kMetrics.targetMin),
                  padding: EdgeInsets.zero,
                ),
                onPressed: () =>
                    controller.isOpen ? controller.close() : controller.open(),
                child: const Icon(Icons.more_horiz),
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// Одна нижняя панель действий (M1): панель выделения и панель папки
  /// сведены в [LibraryActionBar] с одним селектом хранилища. Появляется при
  /// выборе строк или в области папки; заголовок папки слушает снимок дерева
  /// (переименование в poll обновляет и его).
  Widget _actionPanel(BuildContext context) {
    final bool folder = _scope['type'] == 'collection';
    if (_selected.isEmpty && !folder) return const SizedBox.shrink();
    return Padding(
      padding:
          EdgeInsets.symmetric(horizontal: kMetrics.s4, vertical: kMetrics.s2),
      child: ValueListenableBuilder<Map<String, Object?>?>(
        valueListenable: _treeSnapshot,
        builder: (BuildContext context, Map<String, Object?>? _, Widget? _) =>
            MotionSlide(
          duration: MotionName.medium,
          // Вход снизу: панель стоит в подвале, и сдвиг вверх уводил бы её
          // цели под обрез прокрутки подвала.
          offset: Offset(0, kMetrics.s2),
          child: LibraryActionBar(
            key: const Key('library-action-bar'),
            selectedCount: _selected.length,
            folderTitle: folder ? _collectionTitle() : null,
            storages: _storages,
            storageId: _storageId,
            nodes: <String, FocusNode>{
              'storage': _barNode('storage'),
              'collect': _barNode('collect'),
              'mark': _barNode('mark'),
              'sel-migrate': _barNode('sel-migrate'),
              'bulk': _barNode('bulk'),
              'download': _barNode('download'),
              'clear': _barNode('clear'),
              'folder-download': _barNode('folder-download'),
              'folder-bulk': _barNode('folder-bulk'),
              'folder-collect': _barNode('folder-collect'),
              'folder-add': _barNode('folder-add'),
              'folder-remove': _barNode('folder-remove'),
              'folder-rename': _barNode('folder-rename'),
              'folder-delete': _barNode('folder-delete'),
            },
            onStorage: (String? id) =>
                setState(() => _storageId = id ?? _storageId),
            onCollectSelected: _collectSelected,
            onMark: () => _openMark(_barNode('mark')),
            onMove: () => _openMigrate('sel-migrate'),
            onBulkSelected: () => _openBulk(_barNode('bulk')),
            onDownloadSelected: _downloadSelected,
            onClearSelection: _clearSelection,
            onDownloadFolder: _downloadFolder,
            onBulkFolder: _openFolderBulk,
            onCollectFolder: _collectFolder,
            onAddSelected: () => _editCollection(add: true),
            onRemoveSelected: () => _editCollection(add: false),
            onRenameFolder: _renameCollection,
            onDeleteFolder: _deleteCollection,
          ),
        ),
      ),
    );
  }

  Widget _buildBody(BuildContext context, {required bool narrow}) {
    final theme = Theme.of(context);
    final more = _rows.length < _total;
    // Пустая медиатека: честный пустой результат (не отказ и не загрузка) -
    // подпись и фильтр вместо пустого экрана.
    final bool libraryEmpty = _scope['type'] == 'library' &&
        !_loading && _error == null && _rows.isEmpty;
    return Scaffold(
      backgroundColor: theme.colorScheme.surfaceContainerLowest,
      body: _LibraryBody(
        children: <Widget>[
          SingleChildScrollView(
            child: Column(
              children: <Widget>[
                // Заголовок области - хлебные крошки (M1): «Библиотека / Пул»,
                // «Библиотека / Папка «А»», «Библиотека / <медиатека>» плюс
                // «N из M». Дублирующий заголовок «Библиотека» снят: корень
                // крошки и есть название экрана. Кнопка слева - свернуть рейл
                // (широкое окно) или открыть/скрыть выезжающую панель (узкое).
                Padding(
                  padding: EdgeInsets.symmetric(
                      horizontal: kMetrics.s4, vertical: kMetrics.s3),
                  child: Row(
                    children: <Widget>[
                      Tooltip(
                        message: narrow
                            ? (_drawerOpen ? _L10n.libraryViewTreeHideLabel : _L10n.libraryViewTreeShowLabel)
                            : (_railOpen
                                ? _L10n.libraryViewTreeCollapseLabel
                                : _L10n.libraryViewTreeExpandLabel),
                        child: IconButton(
                          key: const Key('tree-toggle'),
                          onPressed: () => setState(() {
                            if (narrow) {
                              _drawerOpen = !_drawerOpen;
                            } else {
                              _railOpen = !_railOpen;
                            }
                          }),
                          icon: Icon(narrow
                              ? Icons.menu
                              : (_railOpen
                                  ? Icons.chevron_left
                                  : Icons.chevron_right)),
                        ),
                      ),
                      Expanded(
                        child: ValueListenableBuilder<Map<String, Object?>?>(
                          valueListenable: _treeSnapshot,
                          builder: (BuildContext context,
                                  Map<String, Object?>? _, Widget? _) =>
                              Semantics(
                            header: true,
                            child: Text(_breadcrumb(),
                                key: const Key('library-breadcrumb'),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: theme.textTheme.titleMedium),
                          ),
                        ),
                      ),
                      // Цифры табличные (эквивалент --nums из :root): счётчик
                      // не «пляшет» при смене порядка и при выборе строк.
                      // Непрочитанный список счётчик не рисует: «0 из 0»
                      // выдало бы молчание за пустую библиотеку (§8).
                      if (_rowsRead)
                        Semantics(
                          label: 'строк в индексе: $_total',
                          child: Text('${_rows.length} из $_total',
                              style: theme.textTheme.bodySmall?.copyWith(
                                  fontFeatures: const <FontFeature>[
                                    FontFeature.tabularFigures(),
                                  ])),
                        ),
                    ],
                  ),
                ),
                // Одна строка фильтров (S2): поиск видим всегда, панель
                // статуса/рейтинга/типа/тегов раскрывается кнопкой, вид и
                // размер плитки - в той же строке. Каждый фильтр уходит в
                // list_videos тем же аргументом (`_filterArgs`), как
                // `ensureRange` app.js:3348-3356.
                _filterRow(context),
                if (_filtersOpen) _filterPanel(context),
                _activeFilters(context),
              ],
            ),
          ),
          Column(
            children: <Widget>[
              _toolbar(context),
              Expanded(
                // Область списка - цель Ctrl+L (§5.3): узел в состоянии,
                // Tab-обход не получает лишней точки (skipTraversal).
                child: Focus(
                  key: const Key('library-list-focus'),
                  focusNode: _listNode,
                  skipTraversal: true,
                  child: LayoutBuilder(
                  builder: (BuildContext context, BoxConstraints constraints) {
                    final double viewport = constraints.maxWidth;
                    Widget rowsOrState() {
                      if (_loading) {
                        return Center(
                            child: Text('загрузка списка…',
                                style: theme.textTheme.bodySmall));
                      }
                      if (!_rowsRead && _error == null) {
                        return Center(
                            child: Text(_L10n.libraryViewRowsUnread,
                                style: theme.textTheme.bodySmall?.copyWith(
                                    color:
                                        theme.colorScheme.onSurfaceVariant)));
                      }
                      if (libraryEmpty) return _emptyLibrary(context);
                      if (_rows.isEmpty && _error == null) {
                        if (_filtersActive) return _noMatches(context);
                        if (_scope['type'] == 'pool') return _emptyPool(context);
                      }
                      // Группировка музыкальной медиатеки (L1.1, упрощённо):
                      // заголовки «Артист → Альбом» по загруженным строкам.
                      // В плитке режим не применяется - переключатель там
                      // скрыт, а состояние могло остаться от списка.
                      if (_grouped && _viewMode != 'grid') {
                        return _groupedRows(context, viewport);
                      }
                      return ListView.builder(
                        controller: _listScroll,
                        itemCount: _rows.length + (more ? 1 : 0),
                        // Высота ряда - та же формула токенов, что в
                        // каноне, но от масштабированного текста: окно
                        // с TextScaler 2.0 растит текст, и фиксированный
                        // ряд 34 обрезал бы подпись (зонд: 34 против
                        // природных 36).
                        itemExtent: rowHeight(MediaQuery.textScalerOf(context)
                            .scale(fontPxOf(context))),
                        itemBuilder: (BuildContext context, int index) {
                          if (index >= _rows.length) return _moreCell(context);
                          // Breakpoint узкого экрана канона
                          // (`max-width: 900px`) сверяется с шириной
                          // окна, а не с шириной полотна строки.
                          return _buildRow(context, index, viewport);
                        },
                      );
                    }
                    // Шапка колонок рисуется только в списке: тот же канон
                    // `$("grid-head").hidden = grid` (app.js:2974-2985) - в
                    // режиме плитки колонок нет, шапка не имеет смысла.
                    if (_viewMode != 'grid') {
                      // Канонный минимум ширины: колонки не сжимаются ниже
                      // px-ширин `LIST_COLS`, а панель прокручивается
                      // горизонтально (`--list-w`, app.js:3245-3251). Шапка и
                      // строки - в одном полотне, чтобы колонки не расходились.
                      final bool narrow = viewport <= kGridNarrowPx;
                      final double contentWidth =
                          math.max(viewport, listMinWidth(_columns, narrow));
                      // Шапка колонок не отнимает список силой: на сжатом
                      // окне (полоса гейта 18+, крупный текст) она получает
                      // не больше высоты области и прокручивается своей
                      // прокруткой, а список сохраняет Expanded. Без капа
                      // Column переполнялся, когда область списка сжималась
                      // до нескольких пикселей (факт прогона
                      // adaptive_layout_test: гейт 18+ при textScale 2.0).
                      final Widget body = Column(
                        children: <Widget>[
                          ConstrainedBox(
                            constraints:
                                BoxConstraints(maxHeight: constraints.maxHeight),
                            child: SingleChildScrollView(
                              child: _buildHeader(context, viewport),
                            ),
                          ),
                          Expanded(child: rowsOrState()),
                        ],
                      );
                      if (contentWidth <= viewport) return body;
                      return Scrollbar(
                        controller: _hScroll,
                        thumbVisibility: true,
                        child: SingleChildScrollView(
                          controller: _hScroll,
                          scrollDirection: Axis.horizontal,
                          child: SizedBox(width: contentWidth, child: body),
                        ),
                      );
                    }
                    return _loading ||
                            (!_rowsRead && _error == null) ||
                            libraryEmpty ||
                            (_rows.isEmpty && _filtersActive && _error == null) ||
                            (_rows.isEmpty &&
                                _error == null &&
                                _scope['type'] == 'pool')
                        ? rowsOrState()
                        : _buildTiles(context, viewport);
                  },
                  ),
                ),
              ),
            ],
          ),
          SingleChildScrollView(
            child: Column(
              children: <Widget>[
                // Одна нижняя панель (M1): папка + выделение, один селект
                // хранилища; пустая - не занимает места.
                _actionPanel(context),
                // Компактные счётчики канона переехали в подвал (S3):
                // «Всего · В очереди · Объём» из kStatsCounters, остальные
                // числа - в дереве и очереди.
                _statsBar(context),
                // Один канал статуса (S3): семь прежних источников одной
                // строкой с уровнем; «Подробнее» раскрывает журнал.
                Padding(
                  padding: EdgeInsets.symmetric(
                      horizontal: kMetrics.s4, vertical: kMetrics.s2),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Expanded(child: _statusChannel(context)),
                      TextButton(
                        key: const Key('journal-toggle'),
                        onPressed: () =>
                            setState(() => _journalOpen = !_journalOpen),
                        child: Text(_journalOpen
                            ? _L10n.libraryViewJournalLessLabel
                            : _L10n.libraryViewJournalMoreLabel),
                      ),
                      // Нативная цель open_log канона (#log-open, index.html:499):
                      // файл журнала открывает само окно (native.dart), отказ
                      // называется каналом статуса.
                      Tooltip(
                        message:
                            'Открыть omnistash.log в ассоциированной программе',
                        child: TextButton(
                          onPressed: _openLog,
                          child: const Text('Файл журнала'),
                        ),
                      ),
                    ],
                  ),
                ),
                if (_journalOpen) _journalPanel(context),
              ],
            ),
          ),
        ],
      ),
    );
  }
}


/// Минимальная высота списка строк: ниже неё список не сжимается - плитка
/// с галкой и play-кнопкой остаётся видимой, а прокручивается шапка.
const double kLibraryListMinHeight = 200;

/// Текст строки статуса для снимка `scan` - канон `renderScan`
/// (ui_src/app.js:1243-1267): во время прогона «Переиндексация done / total ·
/// path», после - сводку сервера. null - показывать нечего (прогона не было и
/// сводки нет, как `bar.hidden = true` канона).
String? scanStatusText(Map<String, Object?>? scan) {
  if (scan == null) return null;
  final bool running = scan['running'] == true || scan['running'] == 1;
  final Object? done = scan['done'];
  final Object? total = scan['total'];
  final int doneN = done is num ? done.toInt() : 0;
  final int totalN = total is num ? total.toInt() : 0;
  final Object? path = scan['path'];
  final Object? summary = scan['summary'];
  if (running) {
    return '${_L10n.libraryViewScanRunningPrefix}$doneN$kScanSlash$totalN'
        '${path is String && path.isNotEmpty ? '$kScanPathPrefix$path' : ''}';
  }
  if (summary is String && summary.isNotEmpty) return summary;
  return null;
}

/// Доля прогона 0..1 для тонкой полосы строки статуса (тот же процент, что
/// ширина `scan-fill` канона, app.js:1252); null - прогон не идёт, и сводка
/// после него полосы не рисует.
double? scanProgressOf(Map<String, Object?>? scan) {
  if (scan == null) return null;
  if (!(scan['running'] == true || scan['running'] == 1)) return null;
  final Object? done = scan['done'];
  final Object? total = scan['total'];
  final int doneN = done is num ? done.toInt() : 0;
  final int totalN = total is num ? total.toInt() : 0;
  return totalN > 0 ? doneN / totalN : 0;
}

/// Страница библиотеки точной раскладки: шапка, список, подвал.
///
/// Column с Expanded сжимал список в ноль, когда шапка вырастала (панель
/// целей, отказы) - факт прогона: список 9 px, семантика плитки помечалась
/// hidden, и `find.bySemanticsLabel` её терял. Здесь шапка и подвал получают
/// природную высоту, пока список держит [kLibraryListMinHeight]; когда окно
/// ниже, шапка и подвал прокручиваются внутри своих SingleChildScrollView,
/// а список сохраняет пол.
class _LibraryBody extends MultiChildRenderObjectWidget {
  const _LibraryBody({required super.children});

  @override
  _RenderLibraryBody createRenderObject(BuildContext context) =>
      _RenderLibraryBody();

  @override
  void updateRenderObject(
      BuildContext context, _RenderLibraryBody renderObject) {}
}

/// Раскладка _LibraryBody: дети идут сверху вниз, смещения - StackParentData
/// (RenderStack уже ведёт обход, paint и hit-test детей по смещению).
class _RenderLibraryBody extends RenderStack {
  @override
  void performLayout() {
    assert(constraints.hasBoundedWidth && constraints.hasBoundedHeight,
        'страница библиотеки живёт в ограниченном окне Scaffold');
    final double width = constraints.maxWidth;
    RenderBox? child = firstChild;
    final RenderBox chrome = child!;
    child = childAfter(chrome);
    final RenderBox list = child!;
    final RenderBox footer = childAfter(list)!;

    // Подвал - природной высотой, но не выше остатка окна после пола списка:
    // его собственный SingleChildScrollView прокрутит остаток, а список не
    // сожмётся ниже [kLibraryListMinHeight] (нижняя панель действий при
    // крупном тексте росла и отнимала у списка всё).
    final double footerCap =
        math.max(0.0, constraints.maxHeight - kLibraryListMinHeight);
    footer.layout(
      BoxConstraints(maxWidth: width, maxHeight: footerCap),
      parentUsesSize: true,
    );
    final double footerH = footer.size.height;

    // Шапка - сначала природной высотой: SingleChildScrollView без границы
    // высоты ужимается до содержимого.
    chrome.layout(BoxConstraints(maxWidth: width), parentUsesSize: true);
    double chromeH = chrome.size.height;

    final double available = math.max(0.0, constraints.maxHeight - footerH);
    if (available - chromeH < kLibraryListMinHeight) {
      // Окно не вмещает шапку и пол списка: шапка получает остаток и
      // прокручивается, список не теряет пол.
      chromeH = math.max(0.0, available - kLibraryListMinHeight);
      chrome.layout(BoxConstraints(maxWidth: width, maxHeight: chromeH),
          parentUsesSize: true);
      chromeH = chrome.size.height;
    }
    final double listH = math.max(0.0, available - chromeH);
    list.layout(BoxConstraints.tightFor(width: width, height: listH),
        parentUsesSize: true);

    (chrome.parentData! as StackParentData).offset = Offset.zero;
    (list.parentData! as StackParentData).offset = Offset(0, chromeH);
    (footer.parentData! as StackParentData).offset = Offset(0, chromeH + listH);
    size = constraints.biggest;
  }
}

/// Обход Tab библиотеки: цель шире окна (строка списка при канонном минимуме
/// колонок со скроллом) показывается ведущим краем, а не хвостовым - умолчание
/// WidgetOrderTraversalPolicy ведёт вперёд с `keepVisibleAtEnd`, и
/// горизонтальное полотно уезжало к правому краю, пряча название
/// (подтверждено зондом: смещение 594 из 594 после первого же Tab). Узкие
/// цели (кнопки шапки) идут прежним умолчанием: для них хвостовое
/// выравнивание и есть минимум прокрутки, чтобы показать цель.
class _LibraryTraversalPolicy extends WidgetOrderTraversalPolicy {
  _LibraryTraversalPolicy() : super(requestFocusCallback: _revealWideTarget);

  static void _revealWideTarget(
    FocusNode node, {
    ScrollPositionAlignmentPolicy? alignmentPolicy,
    double? alignment,
    Duration? duration,
    Curve? curve,
  }) {
    node.requestFocus();
    final BuildContext? context = node.context;
    if (context == null) return;
    final RenderObject? object = context.findRenderObject();
    final bool widerThanWindow = object is RenderBox &&
        object.hasSize &&
        object.size.width > MediaQuery.sizeOf(context).width;
    Scrollable.ensureVisible(
      context,
      alignment: widerThanWindow ? 0 : (alignment ?? 1),
      alignmentPolicy: widerThanWindow
          ? ScrollPositionAlignmentPolicy.explicit
          : (alignmentPolicy ?? ScrollPositionAlignmentPolicy.explicit),
      duration: duration ?? Duration.zero,
      curve: curve ?? Curves.ease,
    );
  }
}

/// Тема и размер текста текущего экрана приходят из настройки (get_initial),
/// а не из литералов; границы чтения - kFontBounds из app/themes.py.
