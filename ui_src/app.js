/* Omnistash - логика клиентской страницы (окно программы - Flutter).
 *
 * Работа с Python идёт через HTTP-клиент (тот же фасад Api) и опрос poll(since):
 * страница ничего не считает сама, она только рисует снимок состояния. Таблица
 * библиотеки виртуализирована - страницы по 120 строк подтягиваются по мере
 * прокрутки, поэтому 100 000 записей листаются так же, как 100.
 */
(function () {
  "use strict";

  var ROW_H = 34;          // высота строки (должна совпадать с --row-h)
  // M15 (шрифт): стек-семейства из app/themes.py (FONTS). Ничего не
  // скачивается: только то, что есть в системе. Значения стеков обязан
  // сверять тест - расхождение с themes.py дало бы не тот шрифт в окне.
  var FONT_STACKS = {
    system: '"Segoe UI", system-ui, -apple-system, sans-serif',
    sans: '"Helvetica Neue", Arial, system-ui, sans-serif',
    serif: 'Georgia, "Times New Roman", serif',
    mono: 'Consolas, "Cascadia Mono", "Segoe UI Mono", monospace'
  };
  var FONT_SIZE_DEFAULT = 13;   // совпадает с themes.FONT_SIZE_DEFAULT
  var FONT_SCALE_DEFAULT = 100; // множитель по умолчанию (проценты)
  var THEME_DEFAULT = "dark";   // битая настройка темы -> этот же дефолт
  var ADULT_LABEL_RU = "Взрослая площадка";  // нейтрально: без имени площадки
  // Плитка: ширина подсказка, а фактические колонки считает ширина окна.
  // row - высота ряда плиток (плитка + название + канал + воздух): виртуализация
  // считает по ней, поэтому точность важна - плитка выше ряда легла бы на следующий.
  var TILE = {
    small:  { w: 160, row: 168, gap: 8 },
    medium: { w: 240, row: 218, gap: 10 },
    large:  { w: 320, row: 262, gap: 12 }
  };
  var THUMB_CACHE_MAX = 400;   // сколько data-URI обложек держим в памяти
  var THUMB_BATCH = 100;       // id за один вызов get_thumbs (лимит бэкенда)
  var PAGE = 120;          // сколько строк тянем за один запрос
  var POLL_MS = 500;       // период опроса
  // Порядок статусов в фильтре - как движется видео: от «увидели» к «скачали».
  var STATUS_ORDER = ["known", "queued", "downloading", "downloaded",
                      "failed", "missing", "unavailable"];
  var $ = function (id) { return document.getElementById(id); };

  var state = {
    tab: "library",
    scope: { type: "pool" },
    status: "",
    ratingMin: "",
    media: "",            // E0: фильтр по типу дорожки ('audio'|'video'|'')
    query: "",
    stats: null,            // снимок stats из poll: честный признак «был отказ выкачки»
    pages: {},            // номер страницы -> строки
    total: 0,
    since: 0,
    scan: null,
    settings: {},
    schema: [],
    rev: -1,
    logLines: [],
    busy: false,
    selected: null,        // Set(id): мультивыбор в таблице
    storages: [],          // хранилища из poll (вместо старых корней)
    selStorage: "",        // явный выбор в панели выделения
    wizardDismissed: false, // «настроить позже» на первом запуске
    dedupeResolved: null,   // Set путей: разобранные «возможные переезды»
    ffmpeg: null,           // установка ffmpeg из poll (найден/качается/ошибка)
    ffmpegNoteDismissed: false, // «Скрыть» у заметки в очереди (до конца сессии)
    ffmpegOfferDismissed: false, // «Отмена» у стартового предложения (до перезапуска)
    viewMode: "list",       // «list»/«grid» - из настройки view_mode
    tileSize: "medium",     // «small»/«medium»/«large» - из tile_size
    sort: { col: "", dir: "desc" }, // сортировка списка (sort_col/sort_dir)
    tag: "",               // P3: фильтр по тегу площадки в библиотеке
    libTagsJson: "",       // дедуп рендера чипсов
    refresh: null,          // обновление метаданных с площадки (poll)
    mesh: null,             // запрос видео у участников (poll)
    detailId: null,         // открытая карточка (для обновления по mesh)
    account: null,          // состояние аккаунта Google из poll (без секретов)
    botNoteDismissed: false, // «Скрыть» у подсказки про аккаунт
    // M15: тема/шрифт/язык и доступ к вкладке взрослой площадки
    texts: {},               // подписи текущего языка из ui_texts
    lang: "ru",              // язык из бэка (document.lang + подписи)
    labels: {},              // перевод подписей полей карточки настроек
    sections: {},            // перевод названий разделов карточки
    themeIds: [],            // ids тем из theme_list (битая настройка -> дефолт)
    adultConfirmed: false,   // факт «мне есть 18» (legal.state().adult_ok)
    adultVisible: false,     // вкладка взрослой площадки доступна (оба условия)
    adultLabel: ADULT_LABEL_RU, // нейтральная подпись площадки (без имени)
    // Права предъявленного ключа (S5, §4): null - сервер ещё не ответил
    // «кому какие скоупы»; отказ не подписывается выдумкой.
    scopes: null,
    platformTab: "",         // активная вкладка площадки (tab-pf:<id>)
    tree: null               // дерево из poll: имена каналов/плейлистов/папок
  };
  state.selected = new Set();
  state.dedupeResolved = new Set();

  /* ------------------------------------------------------------------ *
   *  Тема, шрифт и язык окна (M15)
   * ------------------------------------------------------------------ */

  // Резерв списка тем, пока theme_list не ответил (превью до первого
  // ответа бэка). Совпадает с themes.ids() - сверяет тест.
  var THEME_IDS = ["dark", "light", "coolors", "contrast", "custom"];

  function t(key, fallback) {
    // Подпись текущего языка. Ключ, которого в словаре нет (или нет
    // перевод на второй язык) -> русская подпись из разметки/кода:
    // русские подписи не вырезаются и пустота не показывается.
    var value = state.texts && state.texts[key];
    return value || fallback;
  }

  function themeId(value) {
    // Настройка темы из файла могла быть битой (правка руками, старый
    // формат): окно возвращается на дефолтную тему, а не на «серую палитру».
    var ids = (state.themeIds && state.themeIds.length) ? state.themeIds : THEME_IDS;
    return ids.indexOf(value) >= 0 ? value : THEME_DEFAULT;
  }

  function clampInt(value, low, high, fallback) {
    var num = parseInt(value, 10);
    if (!isFinite(num)) return fallback;
    return Math.max(low, Math.min(high, num));
  }

  function fontPx(size, scale) {
    // Множитель (проценты) применяем к базовому размеру; битые значения
    // -> дефолты, как и на стороне бэка (themes.normalize_*).
    var base = clampInt(size, 10, 22, FONT_SIZE_DEFAULT);
    var factor = clampInt(scale, 100, 200, FONT_SCALE_DEFAULT);
    return Math.round(base * factor / 100);
  }

  /* ------------------------------------------------------------------ *
    *  Предпочтения клиента (тема, шрифт, язык) - localStorage (§4, §8).
    *  HTTP-клиент держит их у себя: иначе клиент менял бы чужие настройки и
    *  вид сервера. Значение, которого
    *  клиент ещё не выбирал, берётся из снимка сервера - стартовый вид тот же,
    *  и «пустой клиент» не выглядит как сломанная тема.
    * ------------------------------------------------------------------ */

  var PREF_PREFIX = "omnistash.pref.";
  var PREF_FIELDS = ["theme", "font_family", "font_size", "font_scale", "language"];
  var LANG_IDS = ["ru", "en"];   // зеркало i18n.language_ids() (битое -> ru)

  function prefRaw(key) {
    if (!httpMode()) return null;
    try {
      var raw = localStorage.getItem(PREF_PREFIX + key);
      return raw === null || raw === "" ? null : raw;
    } catch (err) {
      // localStorage недоступен (изолированный контекст): значение не читается,
      // и клиент берёт вид сервера - подписью об отказе хранения.
      return null;
    }
  }

  function prefStore(key, value) {
    try {
      localStorage.setItem(PREF_PREFIX + key, String(value));
      return true;
    } catch (err) {
      toast(t("prefs.local.denied",
              "localStorage недоступен - настройка клиента не сохранится"), true);
      return false;
    }
  }

  function chromeSetting(key, serverValue) {
    var local = prefRaw(key);
    return local === null ? serverValue : local;
  }

  function clientLanguage() {
    if (!httpMode()) return state.lang || "ru";
    var local = prefRaw("language");
    if (local === null) return state.lang || "ru";
    // Битое значение возвращает русский - тот же normalize, что app/i18n.py.
    return LANG_IDS.indexOf(local) >= 0 ? local : "ru";
  }

  function applyChrome() {
    var s = state.settings || {};
    document.body.dataset.theme = themeId(chromeSetting("theme", s.theme));
    var px = fontPx(chromeSetting("font_size", s.font_size),
                    chromeSetting("font_scale", s.font_scale));
    var root = document.documentElement.style;
    root.setProperty("--font-size", px + "px");
    root.setProperty("--font-family",
                    FONT_STACKS[chromeSetting("font_family", s.font_family)] ||
                    FONT_STACKS.system);
    // --row-h считает CSS по --font-size (растёт вместе с текстом), поэтому
    // сюда не дублируем: высота строк - один источник в app.css.
    rowHeight._px = 0;      // шрифт изменился - меряем --row-h заново
  }

  function rowHeight() {
    // Виртуализация считает по той же переменной, что и CSS: при larger
    // размере шрифта строки списка не должны лезть на следующий ряд.
    // getComputedStyle для custom property отдаёт подстановку var(), а не
    // вычисленный результат: --row-h это max(34px, calc(--font-size * 2.6)),
    // parseFloat здесь всегда дал бы NaN. Поэтому px меряем пробником с тем
    // же var() (border-box: пробник без границы = точный бокс строки).
    if (!rowHeight._px) {
      var probe = document.createElement("div");
      probe.style.height = "var(--row-h)";
      document.body.appendChild(probe);
      var px = probe.offsetHeight;
      probe.remove();
      rowHeight._px = px > 0 ? px : ROW_H;
    }
    return rowHeight._px;
  }

  /* Переключение языка: подписи из словаря заменяют русские строки
     разметки, непокрытые ключи остаются русскими (русские подписи не
     вырезаются из разметки - они и есть fallback). */
  function applyLanguage() {
    // Язык размеченной страницы: подписи разметки меняются словарём,
    // непокрытые ключи остаются русскими (русские подписи не вырезаются).
    var lang = state.lang || "ru";
    document.documentElement.lang = lang;
    Array.prototype.forEach.call(document.querySelectorAll("[data-l]"),
      function (el) {
        if (el.dataset.ru === undefined) el.dataset.ru = el.textContent;
        el.textContent = state.texts[el.dataset.l] || el.dataset.ru;
      });
    Array.prototype.forEach.call(document.querySelectorAll("[data-l-tip]"),
      function (el) {
        if (el.dataset.ruTip === undefined) el.dataset.ruTip = el.title;
        el.title = state.texts[el.dataset.lTip] || el.dataset.ruTip;
      });
    Array.prototype.forEach.call(document.querySelectorAll("[data-l-ph]"),
      function (el) {
        if (el.dataset.ruPh === undefined) el.dataset.ruPh = el.placeholder;
        el.placeholder = state.texts[el.dataset.lPh] || el.dataset.ruPh;
      });
  }

  /* -------------------------------------------------------------- *
   *  Синхронизация тема/язык/взрослая-вкладка с бэком (M15)
   * -------------------------------------------------------------- */

  function syncThemes() {
    // Список тем берём из бэка (app/themes.py), а не из списка CSS-блоков:
    // окно и карточка настроек показывают один и тот же набор тем.
    return call("theme_list").then(function (res) {
      if (!res || !res.ok) return;
      var ids = (res.themes || []).map(function (item) { return item.id; });
      if (ids.length) state.themeIds = ids;
      applyChrome();
    });
  }

  function syncLanguage() {
    // Подписи текущего языка + перевод подписей карточки настроек.
    // Словарь (app/i18n.py) покрывает не всё: непокрытые ключи UI
    // рисует русскими подписями из разметки/кода.
    // Клиент просит свой локальный язык (S5): ui_texts с language читает
    // подписи, НЕ меняя настройку сервера - окно остаётся на своём языке.
    var ask = httpMode() ? { language: clientLanguage() } : undefined;
    return call("ui_texts", ask).then(function (res) {
      if (!res || !res.ok) return;
      state.lang = res.language || "ru";
      state.texts = res.texts || {};
      state.labels = res.labels || {};
      state.sections = res.sections || {};
      if (res.adult_site) state.adultLabel = res.adult_site;
      applyLanguage();
      renderSettings();
      // Строка прав и подписи недоступных целей пересказываются на новом
      // языке: они строились словарём предыдущего языка (§8, §4).
      accessBand(httpProblem.shown);
      applyAccess();
    });
  }

  function syncAdultTab() {
    // Доступ к вкладке взрослой площадки: оба условия (подтверждение 18+
    // и флаг настройки). До подтверждения вкладка скрыта и в интерфейсе
    // нет ни ссылки на площадку, ни её карточек, ни фильтров.
    return call("adult_tab").then(function (res) {
      if (!res || !res.ok) return;
      var changed = res.confirmed !== state.adultConfirmed ||
        res.visible !== state.adultVisible || res.label !== state.adultLabel;
      state.adultConfirmed = !!res.confirmed;
      state.adultVisible = !!res.visible;
      if (res.label) state.adultLabel = res.label;
      if (changed && !state.adultVisible && platState.adult) {
        // Вкладка закрылась (флаг выключен или подтверждение отменено) -
        // окно возвращается на общий список, не висит на взрослой странице.
        switchTab("library");
        platState.platform = "";
        platState.adult = false;
        platState.rows = [];
        platState.total = 0;
      }
      renderPlatformTabs();
    });
  }

  /* ------------------------------------------------------------------ *
   *  Мост к Python: HTTP-клиент (сервер) → превью (mock)
   * ------------------------------------------------------------------ */

  var mock = null;
  var http = null;          // HTTP-клиент: страницу отдаёт сервер (--serve)
  var httpProblem = { unpaired: false, shown: "" };

  /* Что клиент говорит серверу по HTTP (docs/SERVER-CLIENT.md §4). Имена -
     тот же фасад Api из app/gui.py, поэтому клиент не изобретает целей:
     tests/test_ui_transport.py сверяет список с методом класса Api. Права
     решает СЕРВЕР по скоупам токена - здесь только то, что вообще имеет
     смысл по HTTP: остальные цели - нативные, локальные и внутренние. */
  var HTTP_METHODS = [
    // read: чтение библиотеки и diagnostics
    "adult_tab", "collections_list", "data_api_meta", "data_api_status",
    "duplicates", "faces_status", "get_avatar_history", "get_channel_avatar",
    "get_face_thumbs", "get_initial", "get_thumb", "get_thumbs", "get_video",
    "language_list", "legal_state", "libraries_list", "library_preview",
    "list_videos", "migrate_preview", "people_list", "person_get",
    "platforms_list", "poll", "repack_preview", "site_catalog",
    "site_catalog_cancel", "site_catalog_channels", "site_catalog_clear",
    "site_catalog_more", "site_catalog_status", "storage_preview_detach",
    "storages_list", "subtitles_status", "tags_popular", "theme_list",
    "ui_texts",
    // queue: добавление, очередь, закачка (включает подтверждение 18+)
    "add_close", "add_confirm", "add_start", "bulk_download", "enqueue",
    "legal_accept", "queue_retry", "queue_start", "queue_stop",
    "repair_broken", "sync_queue_new",
    // mark: пометки строк
    "bulk_rating", "bulk_tags", "face_assign", "face_unassign",
    "person_hide", "person_rename", "save_fields",
    // sources: хранилища, коллекции, скан, синк, перенос, целостность
    "bulk_collection", "bulk_remove_rows", "collection_create",
    "faces_disable", "faces_recluster", "faces_wipe_all", "person_delete",
    "person_merge", "person_split",
    "collection_delete", "collection_edit", "collection_rename",
    "dedupe_resolve", "library_create", "library_delete", "library_edit",
    "migrate_start", "migrate_stop", "rebind_file",
    "refresh_meta_start", "refresh_meta_stop", "repack_start", "repack_stop",
    "start_scan", "stop_scan", "storage_add", "storage_check",
    "storage_detach", "storage_enable", "storage_forget", "storage_restore",
    "storage_set_default", "storage_set_path", "subtitle_delete",
    "subtitle_generate_start", "subtitle_generate_stop",
    "subtitle_translate_start", "subtitle_translate_stop",
    "sync_start", "sync_stop",
    "verify_start", "verify_stop",
    // mesh: сеть участников, доверие, wormhole
    "catalog_forget", "catalog_list", "catalog_refresh", "catalog_restore",
    "catalog_restore_friend", "device_doctor", "mesh_fetch_stop",
    "mesh_fetch_video", "mesh_reject", "mesh_request_video", "nick_probe",
    "nick_search", "peer_profile", "relay_cancel", "relay_journal",
    "trust_op", "trust_sas_begin",
    "trust_sas_confirm", "wormhole_receive", "wormhole_send",
    "wormhole_status",
    // accounts: аккаунты и OAuth: вход идёт на машине сервера через
    // системный браузер (PKCE + loopback), куки приходят в запросе
    "account_forget", "account_import", "oauth_forget", "oauth_start",
    "oauth_status",
    // server_config: настройки программы и установка инструментов
    "adult_tab_hide", "adult_tab_show", "faces_enable", "faces_models_start",
    "faces_models_stop", "ffmpeg_start", "ffmpeg_stop", "rotate_log_file",
    "save_setting", "subtitle_models_start", "subtitle_models_stop",
    "wormhole_setup",
    // S6: состояние доступа, ключи и привязка. serve_pair_begin и
    // serve_consent_accept решает только человек у сервера (WINDOW_ONLY):
    // процесс сервера или HTTP с loopback этой машины и server_config;
    // чужий адрес называет цель подписью до запроса, сервер отказывает
    // второй раз той же подписью.
    "serve_state", "serve_pair_status", "serve_token_revoke",
    "serve_pair_begin", "serve_consent_accept"
  ];

  /* Цели нативного окна (диалог папки, проводник, системный браузер, окно
     площадки, вход в окне, закрытие приложения) удалены из бэка с
     переложением запуска (09.11.2026): окно программы - Flutter, окно
     сервера больше не поднимается. Зеркало app/http/scopes.py:NATIVE -
     список держится ради честного отказа устаревших клиентов: 403
     «доступно только на сервере» вместо молчаливого null и вместо
     «не найдено». Вход OAuth переехал на accounts (браузер машины сервера). */
  var HTTP_NATIVE = [
    "account_capture_now", "account_login_start", "account_login_stop",
    "account_visible", "browser_add_from_address", "browser_address",
    "browser_close", "browser_open", "browser_open_system_browser", "close",
    "open_file", "open_folder", "open_log", "open_path",
    "open_url", "pick_folder"
  ];

  /* Предпочтения клиента применяются локально (localStorage, шаг S5) и не
     уходят на сервер: иначе клиент менял бы вид окна сервера. */
  var HTTP_LOCAL = ["theme_set", "font_set", "language_set"];

  /* Внутренние методы транспорта: bind_window удалён вместе с окном
     (js_api больше не биндится). Пустой список держит проводку стражей
     как резервацию - зеркало app/http/scopes.py:INTERNAL. */
  var HTTP_INTERNAL = [];

  /* Скоуп цели: зеркало app/http/scopes.py (§4). Права решает СЕРВЕР -
     зеркало нужно, чтобы клиент подписывал «не выдан скоуп <имя>» до
     запроса, а не выглядело битой кнопкой, которая получает 403. Сверка
     зеркала с бэком - tests/test_ui_http_scopes.py (цель не может
     исчезнуть из одного места и остаться в другом). */
  var HTTP_SCOPE_OF = {
    // read
    "adult_tab": "read", "collections_list": "read", "data_api_meta": "read",
    "data_api_status": "read", "duplicates": "read", "faces_status": "read",
    "get_avatar_history": "read", "get_channel_avatar": "read",
    "get_face_thumbs": "read", "get_initial": "read",
    "get_thumb": "read", "get_thumbs": "read", "get_video": "read",
    "language_list": "read", "legal_state": "read", "libraries_list": "read",
    "library_preview": "read", "list_videos": "read",
    "people_list": "read", "person_get": "read",
    "migrate_preview": "read", "platforms_list": "read", "poll": "read",
    "repack_preview": "read", "site_catalog": "read",
    "site_catalog_cancel": "read", "site_catalog_channels": "read",
    "site_catalog_clear": "read", "site_catalog_more": "read",
    "site_catalog_status": "read", "storage_preview_detach": "read",
    "storages_list": "read", "subtitles_status": "read",
    "tags_popular": "read", "theme_list": "read", "ui_texts": "read",
    // queue
    "add_close": "queue", "add_confirm": "queue", "add_start": "queue",
    "bulk_download": "queue", "enqueue": "queue", "legal_accept": "queue",
    "queue_retry": "queue", "queue_start": "queue", "queue_stop": "queue",
    "repair_broken": "queue", "sync_queue_new": "queue",
    // mark
    "bulk_rating": "mark", "bulk_tags": "mark", "face_assign": "mark",
    "face_unassign": "mark", "person_hide": "mark", "person_rename": "mark",
    "save_fields": "mark",
    // sources
    "bulk_collection": "sources", "bulk_remove_rows": "sources",
    "collection_create": "sources", "collection_delete": "sources",
    "faces_disable": "sources", "faces_recluster": "sources",
    "faces_wipe_all": "sources",
    "person_delete": "sources", "person_merge": "sources",
    "person_split": "sources",
    "collection_edit": "sources", "collection_rename": "sources",
    "dedupe_resolve": "sources", "library_create": "sources",
    "library_delete": "sources", "library_edit": "sources",
    "migrate_start": "sources",
    "migrate_stop": "sources", "rebind_file": "sources",
    "refresh_meta_start": "sources", "refresh_meta_stop": "sources",
    "repack_start": "sources", "repack_stop": "sources", "start_scan": "sources",
    "stop_scan": "sources", "storage_add": "sources", "storage_check": "sources",
    "storage_detach": "sources", "storage_enable": "sources",
    "storage_forget": "sources", "storage_restore": "sources",
    "storage_set_default": "sources", "storage_set_path": "sources",
    "subtitle_delete": "sources", "subtitle_generate_start": "sources",
    "subtitle_generate_stop": "sources", "subtitle_translate_start": "sources",
    "subtitle_translate_stop": "sources",
    "sync_start": "sources", "sync_stop": "sources", "verify_start": "sources",
    "verify_stop": "sources",
    // mesh
    "catalog_forget": "mesh", "catalog_list": "mesh", "catalog_refresh": "mesh",
    "catalog_restore": "mesh", "catalog_restore_friend": "mesh",
    "device_doctor": "mesh", "mesh_fetch_stop": "mesh",
    "mesh_fetch_video": "mesh", "mesh_reject": "mesh",
    "mesh_request_video": "mesh", "nick_probe": "mesh", "nick_search": "mesh",
    "peer_profile": "mesh", "relay_cancel": "mesh",
    "relay_journal": "mesh", "trust_op": "mesh",
    "trust_sas_begin": "mesh",
    "trust_sas_confirm": "mesh", "wormhole_receive": "mesh",
    "wormhole_send": "mesh", "wormhole_status": "mesh",
    // accounts
    "account_forget": "accounts", "account_import": "accounts",
    "oauth_forget": "accounts", "oauth_start": "accounts",
    "oauth_status": "accounts",
    // server_config
    "adult_tab_hide": "server_config", "adult_tab_show": "server_config",
    "faces_enable": "server_config", "faces_models_start": "server_config",
    "faces_models_stop": "server_config", "ffmpeg_start": "server_config",
    "ffmpeg_stop": "server_config",
    "rotate_log_file": "server_config", "subtitle_models_start": "server_config",
    "subtitle_models_stop": "server_config",
    "save_setting": "server_config",
    "wormhole_setup": "server_config",
    "serve_state": "server_config", "serve_pair_status": "server_config",
    "serve_token_revoke": "server_config", "serve_pair_begin": "server_config",
    "serve_consent_accept": "server_config"
  };

  /* Цели, которые решает только человек у сервера (S6, §5, §7): значение
     одноразового кода привязки и согласие «что уходит наружу». Зеркало
     app/http/scopes.py:WINDOW_ONLY и WINDOW_REASON: «у сервера» - процесс
     сервера или HTTP с адреса loopback этой машины и правом server_config
     (app/http/context.py); чужий адрес называет причину до запроса той же
     подписью, что выдаёт сервер, - молчания нет ни там, ни там. */
  var HTTP_WINDOW_ONLY = ["serve_pair_begin", "serve_consent_accept"];
  var HTTP_WINDOW_KEYS = {
    serve_pair_begin: "http.pair_code_local",
    serve_consent_accept: "http.expose_consent"
  };
  /* Адреса этой машины (loopback). Зеркало app/http/context.py:LOOPBACK;
     скобки IPv6 - как их отдаёт location.hostname. */
  var LOOPBACK_HOSTS = ["127.0.0.1", "localhost", "::1", "[::1]"];

  /* Права байтовых маршрутов: зеркало app/http/server.py:route_scope.
     Обложка - read (она часть карточки), байты и HLS - watch. */
  var HTTP_ROUTE_SCOPE = { thumb: "read", media: "watch", subs: "watch",
                           hls: "watch" };

  /* Скоупы токена: зеркало SCOPES из scopes.py. `desktop` здесь нет:
     нативные цели по HTTP не выполняются вовсе, их подписывает
     http.desktop, а не «не выдан скоуп desktop». */
  var ACCESS_SCOPES = ["read", "watch", "queue", "mark", "sources", "mesh",
                       "accounts", "server_config"];

  function httpBaseUrl() {
    /* HTTP-клиент включается ТОЛЬКО по метке сервера (window.OMNISTASH_HTTP),
       которую ставит --serve: страница окна живёт строкой (about:), а превью
       может подаваться обычным статическим сервером (file:// или 127.0.0.1) -
       там выдуманные данные нужны, а «доступ к серверу» нет. Адрес берётся
       только из метки или своего origin: чужого хоста здесь быть не может. */
    var mark = window.OMNISTASH_HTTP;
    if (!mark) return null;
    return String(mark.base || location.origin).replace(/\/+$/, "");
  }

  function httpMode() {
    return !!httpBaseUrl();
  }

  function httpToken() {
    var mark = window.OMNISTASH_HTTP;
    if (mark && mark.token) return String(mark.token);
    try {
      return localStorage.getItem("omnistash.token") || "";
    } catch (err) {
      // localStorage недоступен (изолированный контекст) - ключ не читается,
      // и сервер ответит 401 с подписью про привязку.
      return "";
    }
  }

  function clientBadge(text) {
    var badge = $("client-badge");
    if (!badge) return;
    badge.textContent = text || "";
    badge.hidden = !text;
  }

  function httpProblemText(status, payload) {
    /* Сервер называет причину сам (app/http отдаёт {error, code}); если тела
       нет, подпись по коду ответа - честная, без выдуманных данных. */
    var message = payload && payload.error ? String(payload.error) : "";
    var code = (payload && payload.code) || "";
    if (!message) {
      if (status === 401) {
        message = t("http.pairing", "ключ доступа не принят - привязка не завершена");
        code = "pairing";
      } else if (status === 403) {
        message = t("http.scope", "право не выдано сервером");
        code = "scope";
      } else if (status === 404) {
        message = t("http.missing", "не найдено");
        code = "missing";
      } else if (status === 409) {
        message = t("http.busy", "на сервере уже выполняется другая операция");
        code = "busy";
      } else if (status === 413) {
        message = t("http.too_large", "слишком большой запрос для сервера");
        code = "too_large";
      } else if (status === 429) {
        message = t("http.rate", "сервер ограничил отдачу (лимит скорости или зрителей)");
        code = "rate";
      } else if (status >= 500) {
        message = t("http.server", "сервер ответил ошибкой");
        code = "server";
      } else {
        message = t("http.bad_answer", "неожиданный ответ сервера") +
                  " (" + status + ")";
        code = "http";
      }
    } else if (!code) {
      code = status >= 500 ? "server" : "http";
    }
    return { error: message, code: code, status: status };
  }

  function httpPost(name, arg) {
    if (httpProblem.unpaired) {
      // Без ключа запросы не отправляем: 120 пустых ответов на каждые 500 мс
      // не читаются как «данные пустые» - UI показывает причину привязки.
      return Promise.resolve({
        error: httpProblem.shown ||
               t("http.no_token", "ключ доступа не получен - привязка не завершена"),
        code: "pairing"
      });
    }
    var headers = { "Content-Type": "application/json" };
    var token = httpToken();
    if (token) headers.Authorization = "Bearer " + token;
    // Аргумент едет позиционным списком ([arg]) - сервер
    // вызывает тот же фасад Api тем же способом, что окно. Аргумента нет -
    // пустой объект, чтобы метод без параметров не получил лишний null.
    var body = (arg === undefined || arg === null) ? "{}" : JSON.stringify([arg]);
    var target = httpBaseUrl() + "/api/" + name;
    return fetch(target, {
      method: "POST", headers: headers, body: body, credentials: "same-origin"
    }).then(function (res) {
      return res.text().then(function (text) {
        var payload = null;
        if (text) {
          try {
            payload = JSON.parse(text);
          } catch (err) {
            payload = {
              error: t("http.bad_json", "сервер ответил не JSON") +
                     ": " + text.slice(0, 80),
              code: "bad_json"
            };
          }
        }
        if (res.status >= 200 && res.status < 300) {
          clientBadge("");            // привязка работает - баннер не нужен
          // Ключ принят, а права ещё не прочитаны (страница открыта раньше
          // привязки): спрашиваем один раз, не на каждый ответ.
          if (state.scopes === null) fetchAccess();
          return payload === null ? {} : payload;
        }
        var problem = httpProblemText(res.status, payload);
        if (res.status === 401) {
          httpProblem.unpaired = true;
          httpProblem.shown = problem.error;
          clientBadge(problem.error);
          // Ключ перестал читаться (отозван или не принят): строка прав и
          // поле кода обязаны назвать причину, а не оставить «права выданы»
          // из предыдущего чтения (§4, §5).
          state.scopes = null;
          accessBand(problem.error);
          applyAccess();
        }
        return problem;
      });
    }, function (err) {
      // Соединение не открылось (сервер не запущен, порт занят): причина
      // видна в подписи, молчаливого «пусто» нет.
      return {
        error: t("http.offline", "сервер не отвечает") +
               ": " + ((err && err.message) ? err.message : String(err)),
        code: "transport"
      };
    });
  }

  function httpApi() {
    var api = {};
    HTTP_METHODS.forEach(function (name) {
      api[name] = function (arg) { return httpPost(name, arg); };
    });
    // Цель есть в интерфейсе, но по HTTP не выполняется (окно сервера
    // удалено): ответ с причиной, а не молчание - вызывающий код уже
    // показывает res.error как тост.
    HTTP_NATIVE.forEach(function (name) {
      api[name] = function () {
        return Promise.resolve({
          error: t("http.desktop", "доступно только на сервере"),
          code: "desktop", target: name
        });
      };
    });
    HTTP_LOCAL.forEach(function (name) {
      api[name] = function () {
        return Promise.resolve({
          error: t("http.local", "это локальная настройка клиента, серверу не передаётся"),
          code: "local", target: name
        });
      };
    });
    return api;
  }

  /* ------------------------------------------------------------------ *
    *  Права ключа и недоступные цели (docs/SERVER-CLIENT.md §4, §8, шаг S5)
    * ------------------------------------------------------------------ */

  function scopeDenied(scope) {
    // Подпись та же, что выдаёт сервер в 403: имя скоупа не переводим.
    return t("http.scope_denied", "не выдан скоуп") + " " + scope;
  }

  function serverSideUi() {
    // Человек у сервера (§5, §7): HTTP с loopback этой машины и правом
    // server_config - тот же класс доверия, что вызов из процесса сервера
    // (зеркало app/http/context.py:server_side). Чужий адрес - не он.
    return httpMode() && !!state.scopes &&
      state.scopes.indexOf("server_config") >= 0 &&
      LOOPBACK_HOSTS.indexOf(location.hostname) >= 0;
  }

  function accessReason(name) {
    // Превью: прав нет - мост прямой. Клиент: решает токен.
    // Пока скоупы не прочитаны, отказа не объявляем (не выдумываем).
    if (!httpMode()) return "";
    if (HTTP_NATIVE.indexOf(name) >= 0) {
      return t("http.desktop", "доступно только на сервере");
    }
    var windowKey = HTTP_WINDOW_KEYS[name];
    if (windowKey) {
      // Цель решает только человек у сервера (§5, §7): процесс сервера или
      // loopback с server_config - вызов проходит; чужому адресу — подпись
      // та же, что выдаёт сервер (app/i18n.py).
      if (serverSideUi()) return "";
      if (windowKey === "http.pair_code_local") {
        return t("http.pair_code_local",
                 "значение кода привязки показывает человек у сервера: вызов из процесса сервера или HTTP с loopback этой машины и правом server_config; с чужого адреса по HTTP отказан");
      }
      return t("http.expose_consent",
               "согласие «что уходит наружу» принимает человек у сервера: вызов из процесса сервера или HTTP с loopback этой машины и правом server_config; с чужого адреса по HTTP не принимается");
    }
    var scope = HTTP_SCOPE_OF[name];
    if (!scope) return "";
    if (!state.scopes) return "";
    if (state.scopes.indexOf(scope) < 0) return scopeDenied(scope);
    return "";
  }

  function routeReason(route) {
    var scope = HTTP_ROUTE_SCOPE[route] || "";
    if (!httpMode() || !scope || !state.scopes) return "";
    return state.scopes.indexOf(scope) >= 0 ? "" : scopeDenied(scope);
  }

  function missingScopes() {
    if (!httpMode() || !state.scopes) return [];
    return ACCESS_SCOPES.filter(function (scope) {
      return state.scopes.indexOf(scope) < 0;
    });
  }

  function accessBand(problem) {
    var band = $("access-band");
    if (!band) return;
    if (!httpMode()) {
      band.hidden = true;
      band.textContent = "";
      syncPairBox();
      return;
    }
    var text = problem || "";
    if (!text && !state.scopes) {
      text = t("access.unknown", "права ключа не прочитаны");
    } else if (!text && !state.scopes.length) {
      text = t("access.none",
               "на ключе нет ни одного скоупа - доступ не выдан");
    } else if (!text) {
      var missing = missingScopes();
      text = t("access.granted", "права ключа:") + " " + state.scopes.join(" · ") +
        (missing.length
          ? " · " + t("access.missing", "не выдано:") + " " + missing.join(" · ")
          : "");
    }
    band.textContent = text;
    band.hidden = !text;
    syncPairBox();
  }

  /* Поле кода привязки вне карточки (§5): пока привязка не завершена,
     карточка настроек не читается (get_initial требует права), и клиенту
     негде было бы ввести код. Блок виден ровно когда ключа нет или он
     отозван/не принят; причину называет подпись, а не пустое поле. */
  function syncPairBox() {
    var box = $("pair-box");
    if (!box) return;
    var need = httpMode() && (httpProblem.unpaired || !httpToken());
    box.hidden = !need;
    var caption = $("pair-caption");
    if (caption) {
      caption.textContent = need
        ? (httpProblem.shown ||
           t("http.no_token", "ключ доступа не получен - привязка не завершена"))
        : "";
    }
    var field = $("pair-code-out");
    if (field && need) {
      field.setAttribute("aria-label",
        t("pair.code.label", "Код привязки (6 цифр или 4 слова)"));
    }
  }

  var ACCESS_CONTAINERS = ".toolbar, .storage-actions, .storage-toolbar, " +
    ".browser-line, .card-actions, .notice, .settings, .account-list, .field";

  function accessNote(box, scopes, native, windowText) {
    var parts = [];
    if (scopes.length) {
      parts.push(t("access.missing", "не выдано:") + " " + scopes.join(" · "));
    }
    if (native) {
      parts.push(t("access.native",
                   "часть целей доступна только на сервере: диалог папки, " +
                   "проводник, окно площадки, вход в аккаунт"));
    }
    if (windowText) parts.push(windowText);
    if (!parts.length) return;
    var note = document.createElement("span");
    note.className = "access-note";
    note.setAttribute("role", "note");
    note.textContent = parts.join(" · ");
    box.appendChild(note);
  }

  function clearAccess() {
    Array.prototype.forEach.call(document.querySelectorAll(".access-note"),
      function (note) { note.remove(); });
    Array.prototype.forEach.call(
      document.querySelectorAll("[data-need], [data-native], [data-window]"),
      function (el) {
        if (el.dataset.tip !== undefined) el.title = el.dataset.tip;
        el.classList.remove("no-access");
        el.removeAttribute("aria-disabled");
      });
    accessBand("");
  }

  /* Подписи недоступных целей. Один текст на контейнер, а не на каждую
     кнопку: ряд контролов остаёт читаемым, а причина - видна. Кнопка не
     гасится opacity и не становится серой: форма границы меняется вместе с
     подписью, состояние читается текстом (§8, SC 1.4.1). */
  function applyAccess() {
    if (!httpMode()) { clearAccess(); return; }
    Array.prototype.forEach.call(document.querySelectorAll(".access-note"),
      function (note) { note.remove(); });
    var boxes = new Map();   // контейнер -> {scopes: [], native, window: ""}
    Array.prototype.forEach.call(
      document.querySelectorAll("[data-need], [data-native], [data-window]"),
      function (el) {
        var scope = el.dataset.need || "";
        var native = el.dataset.native || "";
        var windowOnly = el.dataset.window || "";
        var reason = "";
        if (native) reason = t("http.desktop", "доступно только на сервере");
        else if (windowOnly) reason = accessReason(windowOnly);
        else if (scope && state.scopes && state.scopes.indexOf(scope) < 0) {
          reason = scopeDenied(scope);
        }
        if (el.dataset.tip === undefined) el.dataset.tip = el.title || "";
        el.title = reason ? (el.dataset.tip ? el.dataset.tip + " · " + reason : reason)
                          : el.dataset.tip;
        el.dataset.denied = reason;
        if (/^(BUTTON|INPUT|SELECT|A|LABEL)$/.test(el.tagName)) {
          el.classList.toggle("no-access", !!reason);
          el.setAttribute("aria-disabled", reason ? "true" : "false");
        }
        if (!reason) return;
        var box = el.closest(ACCESS_CONTAINERS) || el.parentElement;
        if (!box) return;
        var entry = boxes.get(box) || { scopes: [], native: false, window: "" };
        if (scope && entry.scopes.indexOf(scope) < 0) entry.scopes.push(scope);
        if (native) entry.native = true;
        if (windowOnly) entry.window = reason;
        boxes.set(box, entry);
      });
    boxes.forEach(function (entry, box) {
      accessNote(box, entry.scopes, entry.native, entry.window);
    });
  }

  // Denied target stays visible and clickable, but the click never reaches
  // the server: the reason is the message, not a silent null (§3 honesty).
  document.addEventListener("click", function (event) {
    if (!httpMode()) return;
    var el = event.target && event.target.closest
      ? event.target.closest("[data-need], [data-native], [data-window]") : null;
    if (!el || el.getAttribute("aria-disabled") !== "true") return;
    event.preventDefault();
    event.stopPropagation();
    event.stopImmediatePropagation();
    toast(el.dataset.denied || t("http.scope", "право не выдано сервером"), true);
  }, true);

  var accessPending = false;

  /* GET /whoami: сервер называет скоупы предъявленного ключа (§4). Без
     ключа - причина привязки, без тела - подпись по коду ответа: список
     прав не выдумывается и не становится «прав ноль». */
  function fetchAccess() {
    if (!httpMode() || httpProblem.unpaired || accessPending) {
      return Promise.resolve(null);
    }
    accessPending = true;
    var headers = {};
    var token = httpToken();
    if (token) headers.Authorization = "Bearer " + token;
    return fetch(httpBaseUrl() + "/whoami", {
      headers: headers, credentials: "same-origin"
    }).then(function (res) {
      return res.text().then(function (text) {
        accessPending = false;
        var payload = null;
        if (text) {
          try {
            payload = JSON.parse(text);
          } catch (err) {
            payload = {
              error: t("http.bad_json", "сервер ответил не JSON") +
                     ": " + text.slice(0, 80),
              code: "bad_json"
            };
          }
        }
        if (res.status >= 200 && res.status < 300) {
          state.scopes = (payload && payload.scopes) || [];
          accessBand("");
          applyAccess();
          return state.scopes;
        }
        var problem = httpProblemText(res.status, payload);
        if (res.status === 401) {
          httpProblem.unpaired = true;
          httpProblem.shown = problem.error;
          clientBadge(problem.error);
        }
        state.scopes = null;
        accessBand(problem.error);
        applyAccess();
        return null;
      });
    }, function (err) {
      accessPending = false;
      state.scopes = null;
      accessBand(t("http.offline", "сервер не отвечает") + ": " +
                 ((err && err.message) ? err.message : String(err)));
      applyAccess();
      return null;
    });
  }

  function bridge() {
    // Мост к Python: HTTP-клиент или превью-мок. Окно (pywebview js_api)
    // удалено с переложением запуска (09.11.2026): окно программы -
    // Flutter omnistash_ui.exe, эта страница больше не биндится к Python.
    return http || mock;
  }

  function call(name, arg) {
    // Цель, которой этому ключу не выдано (или которая возможна только на
    // сервере / только в окне сервера), не уходит по сети: ответ с причиной
    // тот же, что дал бы сервер, и UI показывает его как тост (§4, §8, §5).
    var blocked = accessReason(name);
    if (blocked) {
      var kind = HTTP_NATIVE.indexOf(name) >= 0 ? "desktop"
        : HTTP_WINDOW_KEYS[name] ? "window" : "scope";
      return Promise.resolve({ error: blocked, code: kind, target: name });
    }
    var api = bridge();
    if (!api || typeof api[name] !== "function") return Promise.resolve(null);
    try {
      // Важно: аргумент не передаём вовсе, если его нет: сервер вызывает
      // метод без позиционного аргумента. undefined превращается в None, и
      // метод вида get_initial() на лишний позиционный None отвечает TypeError.
      var out = (arg === undefined) ? api[name]() : api[name](arg);
      return out && typeof out.then === "function" ? out : Promise.resolve(out);
    } catch (err) {
      return Promise.reject(err);
    }
  }

  /* ------------------------------------------------------------------ *
   *  Утилиты
   * ------------------------------------------------------------------ */

  function humanSize(bytes) {
    var n = Number(bytes) || 0;
    var units = ["Б", "КиБ", "МиБ", "ГиБ", "ТиБ"];
    var i = 0;
    while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
    return i === 0 ? n + " " + units[0] : n.toFixed(1) + " " + units[i];
  }

  function humanDuration(sec) {
    if (sec === null || sec === undefined || isNaN(sec)) return "—";
    sec = Number(sec);
    if (sec < 0) return "—";
    // Дробные секунды (ffprobe отдаёт float, например 254.300000000000011)
    // округляются до целых: иначе строка выглядела как «4:14.300000000000011».
    var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60),
        s = Math.floor(sec % 60);
    var pad = function (v) { return (v < 10 ? "0" : "") + v; };
    return h ? h + ":" + pad(m) + ":" + pad(s) : m + ":" + pad(s);
  }

  /* Русская плюрализация: 1 запись / 2 записи / 5 записей. */
  function plural(n, forms) {
    n = Number(n) || 0;
    var mod100 = n % 100, mod10 = n % 10;
    if (mod100 >= 11 && mod100 <= 14) return forms[2];
    if (mod10 === 1) return forms[0];
    if (mod10 >= 2 && mod10 <= 4) return forms[1];
    return forms[2];
  }

  function esc(text) {
    return String(text === null || text === undefined ? "" : text)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function shortDate(iso) {
    return iso ? String(iso).slice(0, 10) : "—";
  }

  function shortTime(iso) {
    if (!iso) return "—";
    var text = String(iso).replace("T", " ").slice(0, 16);
    return text;
  }

  /* prefers-reduced-motion (§4.3): человек или ОС просили без движения -
     JS убирает тост сразу, не ждёт CSS-перехода (длительность обнулена,
     таймаут был бы лишней задержкой). */
  var reducedMotion = window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)");
  function motionReduced() { return !!(reducedMotion && reducedMotion.matches); }

  function toast(text, isError) {
    var el = $("toast");
    // Подпись записывается: без этой строки тост остаётся пустым пузырём, и
    // причина отказа (transport, скоуп, путь) не читается (§7, замена №17).
    el.textContent = text;
    clearTimeout(toast._t);
    clearTimeout(toast._hide);
    // §7 (замена №17): live-регион - сообщение читается AT; отказ - alert,
    // обычный тост - status (polite, не перебивает чтение).
    el.setAttribute("role", isError ? "alert" : "status");
    el.className = "toast" + (isError ? " err" : "");
    el.hidden = false;
    // §4.2: появление - opacity+translateY(-4px) за --dur-moderate-02.
    // enter ставит стартовое состояние без перехода, следующий кадр - переход.
    el.classList.add("enter");
    requestAnimationFrame(function () { el.classList.remove("enter"); });
    toast._t = setTimeout(function () {
      // §4.2: уход - только opacity за --dur-fast-02 (--ease-exit). hidden
      // гасит display, поэтому hidden ставим после перехода; при
      // reduced-motion перехода нет - убираем сразу.
      if (motionReduced()) { el.hidden = true; return; }
      el.classList.add("gone");
      toast._hide = setTimeout(function () {
        el.classList.remove("gone");
        el.hidden = true;
      }, 130);   // чуть больше --dur-fast-02 (110ms), чтобы переход доиграл
    }, 3800);
  }

  function debounce(fn, ms) {
    var timer = 0;
    return function () {
      var args = arguments, self = this;
      clearTimeout(timer);
      timer = setTimeout(function () { fn.apply(self, args); }, ms);
    };
  }

  /* ------------------------------------------------------------------ *
   *  Опрос состояния
   * ------------------------------------------------------------------ */

  var ticking = false;

  function tick() {
    if (ticking) return;
    ticking = true;
    call("poll", state.since).then(function (snap) {
      ticking = false;
      if (!snap) return;
      if (snap.error) {
        // Транспорт или права (HTTP-клиент): причину читает статус-строка.
        // Снимок не выдумывается и не перерисовывается пустыми данными.
        $("status").textContent = snap.error;
        if (snap.code === "pairing") clientBadge(snap.error);
        return;
      }
      state.since = snap.log_cursor;
      applySnapshot(snap);
    }).catch(function (err) {
      // Ошибку тика нельзя глотать молча: один упавший рендер останавливал
      // бы обновление UI до перезапуска, и причина оставалась бы не видна.
      ticking = false;
      console.error("tick:", err);
    });
  }

  function applySnapshot(snap) {
    state.busy = !!snap.busy;
    $("status").textContent = snap.status || "Готов.";
    // Рисуем только то, что реально изменилось: перестройка innerHTML на
    // каждом тике (2 раза в секунду) ломала бы открытые селекты и клики.
    if (changed("stats", snap.stats)) renderStats(snap.stats);
    if (changed("storages", snap.storages)) renderStorages(snap.storages);
    if (changed("scan", snap.scan)) renderScan(snap.scan);
    if (changed("tree", snap.tree)) renderTree(snap.tree);
    if (changed("sources", snap.sources)) renderSources(snap.sources);
    renderPlatformTabs();   // P2: вкладки-площадки (дедуп внутри)
    renderLibTags();        // P3: чипсы тегов библиотеки (дедуп внутри)
    if (changed("runs", snap.runs)) renderRuns(snap.runs);
    if (changed("queue", snap.queue)) renderQueue(snap.queue);
    if (changed("dl", snap.dl)) {
      renderDl(snap.dl);
      updateBotNote();
    }
    if (changed("sync", snap.sync)) renderSync(snap.sync);
    if (changed("add", snap.add_flow)) {
      var flow = snap.add_flow;
      // Карточка каталога, которая отказала как «недоступна на площадке»,
      // гасится до перезагрузки каталога: повторные попытки по той же
      // ссылке бессмысленны (видео удалено/приватное/geo).
      if (flow && flow.phase === "error" && flow.error_kind === "unavailable") {
        markCatalogUnavailable(flow.url);
      }
      // Мгновенное добавление с карточки: ход виден на карточке, а не в
      // диалоге. Если флоу сбросился (диалог отменил карточку) или занят
      // другим источником, карточка возвращается к кнопке - «Добавляю…»
      // не висит вечно.
      if (catAdd.url && flow) {
        if (flow.phase === "idle" || flow.url !== catAdd.url) {
          catDrop(catAdd.url, "Добавление с карточки остановлено");
        } else if (flow.phase === "done" || flow.phase === "error") {
          catFlowDone(flow);
        } else {
          catAdd.phase = flow.phase;      // fetching / committing
          catRender();
        }
      } else if (flow && !catAdd.url && catAdd.queue.length &&
                 (flow.phase === "done" || flow.phase === "error")) {
        // Диалог плейлиста/канала освободил флоу - очередь карточек продолжает.
        setTimeout(catRunAdd, 0);
      }
      // Адрес из окна площадки (этап D): ход и итог того же флоу в панели.
      if (browserPending.url && flow) {
        if (flow.phase === "idle" || flow.url !== browserPending.url) {
          browserDrop(browserPending.url, "Добавление по адресу остановлено");
        } else if (flow.phase === "done" || flow.phase === "error") {
          browserFlowDone(flow);
        } else {
          browserPending.phase = flow.phase;   // fetching / confirm / committing
          browserRender();
        }
      }
      renderAddFlow(flow);
    }
    if (changed("migrate", snap.migrate)) {
      state.migrate = snap.migrate;
      if (!$("migrate-overlay").hidden) renderMigrateBody();
    }
    if (changed("repack", snap.repack)) {
      state.repack = snap.repack;
      if (!$("repack-overlay").hidden) renderRepackBody();
    }
    if (changed("schedule", snap.schedule)) renderSchedule(snap.schedule);
    if (changed("verify", snap.verify)) renderVerify(snap.verify);
    if (changed("refresh", snap.refresh)) renderRefresh(snap.refresh);
    if (changed("mesh", snap.mesh)) renderMeshState(snap.mesh);
    if (changed("ffmpeg", snap.ffmpeg)) {
      state.ffmpeg = snap.ffmpeg;
      renderFfmpegState();
    }
    if (changed("account", snap.account)) {
      state.account = snap.account;
      renderAccountState();
      updateBotNote();
    }
    appendLogs(snap.logs);

    if (snap.settings_rev !== state.rev) {
      state.rev = snap.settings_rev;
      state.settings = snap.settings || state.settings;
      applyChrome();      // тема + шрифт (CSS-переменные) из настроек
      syncLanguage();     // язык мог измениться в карточке - подписи обновляем
      syncAdultTab();     // 18-подтверждение и флаг вкладки - вкладка может вернуться
      // Вид/размер плитки живут в настройках - при смене перерисовываем
      // без сброса: страницы загружены, выделение и скролл не трогаем.
      var viewChanged = syncViewFromSettings();
      // Сортировка и состав колонок - тоже настройки (sort_col/col_*).
      var sortChanged = syncSortAndCols();
      applyViewState();
      renderSettings();
      if (viewChanged) paintGrid();
      if (sortChanged) renderGrid(true);
    }
    $("stop-scan-btn").hidden = !(snap.scan && snap.scan.running);
    $("rescan-btn").disabled = !!(snap.scan && snap.scan.running);
    // Контролы перерисованы снимком: подписи прав применяются заново (§8).
    applyAccess();
  }

  var signatures = {};

  /* Дешёвая сигнатура снимка вместо JSON.stringify (ревью #10).

     stringify на каждый тик прогонял большие ключи (tree, runs, queue,
     storages - тысячи строк), хотя нужен только ответ «изменилось ли».
     Здесь те же поля, что сравниваются целиком: длинные строки хешуются
     вместо того, чтобы их копировать, структура обходится полностью -
     пропустить изменение значит оставить панель устаревшей, поэтому
     ничего не отбрасывается. Хеш двойной (djb2 + FNV): случайное
     совпадение двух разных значений стоит двух независимых коллизий.
     */
  function hashText(text) {
    var djb = 5381, fnv = 2166136611;
    for (var i = 0; i < text.length; i++) {
      var code = text.charCodeAt(i);
      djb = ((djb * 33) ^ code) >>> 0;
      fnv = ((fnv ^ code) * 16777619) >>> 0;
    }
    return djb.toString(16) + "." + fnv.toString(16);
  }

  function signature(value) {
    if (value === null || value === undefined) return "";
    var type = typeof value;
    if (type === "number" || type === "boolean") return String(value);
    if (type === "string") return value.length > 48 ? "#" + hashText(value) : value;
    if (Array.isArray(value)) {
      return value.length + "[" + value.map(signature).join(",") + "]";
    }
    var keys = Object.keys(value).sort();
    return "{" + keys.map(function (key) {
      return key + ":" + signature(value[key]);
    }).join(",") + "}";
  }

  function changed(key, data) {
    var sig = signature(data);
    if (signatures[key] === sig) return false;
    signatures[key] = sig;
    return true;
  }

  function renderStats(stats) {
    if (!stats) return;
    // §3.5 шаг 6: «Дополнительно» раскрывается по факту отказа выкачки,
    // а не выдумывается: failed считаем из того же снимка, что и счётчики.
    state.stats = stats;
    $("head-stats").innerHTML =
      "<span>Всего <b>" + stats.total.toLocaleString("ru-RU") + "</b></span>" +
      "<span>Скачано <b>" + stats.downloaded.toLocaleString("ru-RU") + "</b></span>" +
      "<span>В очереди <b>" + stats.queued.toLocaleString("ru-RU") + "</b></span>" +
      "<span>Плейлистов <b>" + stats.playlists + "</b></span>" +
      "<span>Каналов <b>" + stats.channels + "</b></span>" +
      "<span>Объём <b>" + humanSize(stats.bytes) + "</b></span>";
    var badge = $("queue-badge");
    badge.textContent = stats.queued;
    badge.hidden = !stats.queued;
    renderStatusFilter(stats.by_status);
  }

  function renderStatusFilter(byStatus) {
    var select = $("status-filter");
    var current = select.value;
    // Всегда все статусы, а не только встретившиеся: иначе «файл пропал»
    // не выбрать, пока библиотека чистая, а фильтр «скачано» с нулём
    // исчезнет ровно в тот момент, когда он нужен.
    var html = ['<option value="">все статусы</option>'];
    STATUS_ORDER.forEach(function (key) {
      var count = (byStatus && byStatus[key]) || 0;
      html.push('<option value="' + esc(key) + '">' +
        esc(statusLabel(key)) + " (" + count + ")</option>");
    });
    select.innerHTML = html.join("");
    select.value = current;
    if (select.selectedIndex < 0) select.value = "";
  }

  function statusLabel(status) {
    var known = {
      known: "в индексе", queued: "в очереди", downloading: "качается",
      downloaded: "скачано", failed: "ошибка", missing: "файл пропал",
      unavailable: "удалено на площадке"
    };
    return known[status] || status;
  }

  function renderScan(scan) {
    state.scan = scan || null;
    var bar = $("scan-bar");
    if (!scan) { bar.hidden = true; renderDedupeNote(null); return; }
    if (scan.running) {
      // Новый прогон - новая сверка: прошлые разборы больше неактуальны.
      state.dedupeResolved.clear();
      bar.hidden = false;
      renderDedupeNote(null);
      var percent = scan.total ? Math.round(scan.done * 100 / scan.total) : 0;
      $("scan-fill").style.width = percent + "%";
      $("scan-text").textContent =
        "Переиндексация " + scan.done + " / " + scan.total +
        (scan.path ? " · " + scan.path : "");
      return;
    }
    if (scan.summary) {
      bar.hidden = false;
      $("scan-fill").style.width = "100%";
      $("scan-text").textContent = scan.summary;
    } else {
      bar.hidden = true;
    }
    renderDedupeNote(scan);
  }

  function renderDedupeNote(scan) {
    // После скана стоит напомнить о том, что требует ручного решения:
    // ни копии, ни «возможный переезд» не разрешаются сами.
    var note = $("dedupe-note");
    if (!scan || scan.running) { note.hidden = true; return; }
    var parts = [];
    // Разобранные строки больше не напоминают о себе: вычтем их из счётчика.
    var moves = Math.max(0, (scan.move_count || 0) - state.dedupeResolved.size);
    if (moves) parts.push("похоже на переезд: " + moves);
    if (scan.dup_count) parts.push("копий найдено: " + scan.dup_count);
    if (!parts.length) { note.hidden = true; return; }
    note.hidden = false;
    $("dedupe-note-text").textContent =
      "Сверка нашла: " + parts.join(" · ") +
      ". Разберите - в индексе должно остаться по одной копии.";
  }

  function renderRefresh(refresh) {
    // Обновление метаданных с площадки: та же полоса, что у скана,
    // с кнопкой остановки - обход по одному запросу на видео долгий.
    state.refresh = refresh || null;
    var bar = $("refresh-bar");
    if (!refresh) { bar.hidden = true; return; }
    if (refresh.running) {
      bar.hidden = false;
      var pct = refresh.total
        ? Math.round(refresh.done * 100 / refresh.total) : 0;
      $("refresh-fill").style.width = pct + "%";
      $("refresh-text").textContent =
        "Метаданные " + refresh.done + " / " + refresh.total +
        (refresh.current ? " · " + refresh.current : "") +
        (refresh.errors ? " · ошибок " + refresh.errors : "");
      $("refresh-stop-btn").hidden = false;
    } else if (refresh.summary) {
      bar.hidden = false;
      $("refresh-fill").style.width = "100%";
      $("refresh-text").textContent = refresh.summary;
      $("refresh-stop-btn").hidden = true;
    } else {
      bar.hidden = true;
    }
    // Состояние рядом с кнопкой в настройках (поле action).
    var span = document.querySelector("#settings-body [data-refresh-state]");
    if (span) {
      span.textContent = refresh.running
        ? "идёт " + refresh.done + " / " + refresh.total
        : (refresh.summary || "");
    }
  }

  function renderMeshState(mesh) {
    // Запрос видео у участников: если открытая карточка - эта же строка,
    // обновляем её и встречаем результат тостом (сигнатура срабатывает
    // один раз на изменение - тост не задублируется).
    var wasRunning = !!(state.mesh && state.mesh.running);
    state.mesh = mesh || null;
    if (!mesh) return;
    var finished = wasRunning && !mesh.running && !!mesh.summary;
    var open = !$("detail-overlay").hidden;
    if (state.detailId != null && mesh.video_id === state.detailId) {
      if (open) openDetail(state.detailId);
      if (finished) toast(mesh.summary, !!mesh.error);
    }
  }

  /* ------------------------------------------------------------------ *
   *  Проверка целостности (сверка файлов с хешем)
   * ------------------------------------------------------------------ */

  function renderVerify(v) {
    var bar = $("verify-bar");
    var note = $("verify-note");
    if (!v) { bar.hidden = true; note.hidden = true; return; }

    var running = !!v.running;
    $("verify-btn").textContent = running ? "Остановить проверку"
                                          : "Целостность";
    if (running) {
      bar.hidden = false;
      var pct = v.total ? Math.round(v.done * 100 / v.total) : 0;
      $("verify-fill").style.width = pct + "%";
      $("verify-text").textContent = "Проверка " + v.done + " / " + v.total +
        (v.current ? " · " + v.current : "");
      note.hidden = true;
      return;
    }
    if (!v.summary) { bar.hidden = true; note.hidden = true; return; }
    bar.hidden = true;
    note.hidden = false;

    var html = esc(v.summary);
    if (v.broken && v.broken.length) {
      html += '<div class="migrate-list verify-list">' +
        v.broken.slice(0, 20).map(function (row) {
          return '<div class="migrate-item warn" title="' + esc(row.path) +
            '">' + esc(row.title || row.path) + " - хеш не совпал</div>";
        }).join("") + "</div>";
    }
    $("verify-note-text").innerHTML = html;
    var repair = $("verify-repair-btn");
    repair.hidden = !(v.broken_total > 0);
    repair.textContent = "Перекачать битые (" + v.broken_total + ")";
  }

  function runVerify() {
    if (state.verify && state.verify.running) { call("verify_stop"); return; }
    call("verify_start", repackRequest()).then(function (res) {
      if (!res) return;
      if (res.error) toast(res.error, true);
    });
  }

  function repairBroken() {
    call("repair_broken").then(function (res) {
      if (!res) return;
      if (res.error) { toast(res.error, true); return; }
      toast("В очередь поставлено: " + res.queued);
      switchTab("queue");
    });
  }

  /* ------------------------------------------------------------------ *
   *  Пометки группы (теги / рейтинг / просмотрено)
   * ------------------------------------------------------------------ */

  function openMark() {
    if (!state.selected.size) {
      toast("Сначала выберите строки", true);
      return;
    }
    $("mark-title").textContent = "Пометить: " + state.selected.size +
      (state.selected.size === 1 ? " строку" : " строк");
    $("mark-body").innerHTML =
      '<div class="mark-grid">' +
      '<div class="mark-row"><span class="field-label">Рейтинг</span>' +
      '<span class="stars" data-stars data-touched="" data-value="0">' +
      starButtons(0) + "</span>" +
      '<button class="link-btn" data-mark-clear="rating">сбросить</button></div>' +
      '<div class="mark-row"><span class="field-label">Теги</span>' +
      '<input type="text" id="mark-tags" placeholder="через запятую" ' +
      'style="flex:1 1 240px"></div>' +
      '<div class="mark-row"><span class="field-label">Заметка</span>' +
      '<textarea id="mark-notes" rows="2" style="flex:1 1 320px"></textarea></div>' +
      '<div class="mark-row"><label class="check">' +
      '<input type="checkbox" id="mark-watched"><span>просмотрено</span></label>' +
      '<button class="link-btn" data-mark-clear="watched">снять отметку</button></div>' +
      '<div class="muted">Пустые поля не меняются: отмечается только то, ' +
      "что вы заполнили. По тегу ищется поиском в строке поиска.</div>" +
      "</div>" +
      '<div class="card-actions">' +
      '<button class="btn" data-mark="close">Отмена</button>' +
      '<button class="btn primary" data-need="mark" data-mark="apply">Применить</button></div>';
    $("mark-overlay").hidden = false;
    bindMark();
    applyAccess();
  }

  function bindMark() {
    bindStars(document.querySelector("#mark-body [data-stars]"));
    Array.prototype.forEach.call(
      document.querySelectorAll("#mark-body [data-mark-clear]"),
      function (btn) {
        btn.addEventListener("click", function () {
          var what = btn.dataset.markClear;
          if (what === "rating") {
            var stars = document.querySelector("#mark-body [data-stars]");
            stars.dataset.value = "0";
            stars.dataset.touched = "1";
            Array.prototype.forEach.call(stars.querySelectorAll(".star"),
              function (star) { star.classList.remove("on"); });
          } else if (what === "watched") {
            var watched = document.getElementById("mark-watched");
            watched.checked = false;
            watched.dataset.touched = "1";
          }
        });
      });
    Array.prototype.forEach.call(
      document.querySelectorAll("#mark-body [data-mark]"), function (btn) {
        btn.addEventListener("click", function () {
          if (btn.dataset.mark === "close") {
            $("mark-overlay").hidden = true;
            return;
          }
          var fields = {};
          var stars = document.querySelector("#mark-body [data-stars]");
          if (stars && stars.dataset.touched) {
            fields.user_rating = Number(stars.dataset.value || 0);
          }
          var watched = document.getElementById("mark-watched");
          if (watched && watched.dataset.touched) fields.watched = watched.checked;
          var tags = document.getElementById("mark-tags");
          if (tags && tags.value.trim()) fields.user_tags = tags.value;
          var notes = document.getElementById("mark-notes");
          if (notes && notes.value.trim()) fields.notes = notes.value;
          if (!Object.keys(fields).length) {
            toast("Ничего не заполнено", true);
            return;
          }
          call("save_fields", { ids: Array.from(state.selected), fields: fields })
            .then(function (res) {
              if (!res || res.error) { toast(res && res.error, true); return; }
              toast("Помечено строк: " + (res.updated || 0));
              $("mark-overlay").hidden = true;
              renderGrid();
            });
        });
      });
  }

  /* ------------------------------------------------------------------ *
   *  Массовые операции (M17): выбранная группа ИЛИ папка-коллекция целиком
   * ------------------------------------------------------------------ */

  function collectionNode(id) {
    var list = (state.tree && state.tree.collections) || [];
    return list.filter(function (c) { return c.id === Number(id); })[0] || null;
  }

  function bulkTarget() {
    // Выделение сильнее контекста: отметили строки - работаем над ними;
    // иначе папка целиком (те же эндпоинты, но без мультивыбора).
    if (state.selected.size) return { ids: Array.from(state.selected) };
    var scope = state.scope || { type: "pool" };
    if (scope.type === "collection" && scope.id) return { collection_id: scope.id };
    return null;
  }

  function bulkLabel() {
    if (state.selected.size) {
      var n = state.selected.size;
      return n + " " + plural(n, ["строка", "строки", "строк"]);
    }
    var scope = state.scope || { type: "pool" };
    var col = collectionNode(scope.id);
    return "папка «" + ((col && col.name) || scope.id || "") + "»";
  }

  function askAdult() {
    // Гейт 18+ тот же, что при добавлении возрастной ссылки (PH5): явное
    // подтверждение человека; после него бэк пропускает повторный вызов.
    return legalDialog(
      t("dlg.adult.title", "Возрастной контент"),
      t("dlg.adult.text",
        "Группа содержит строки взрослой площадки. Подтвердите, что вам есть " +
        "18 лет, вы применяете эти материалы только для личного пользования и " +
        "несёте ответственность за скачиваемое (docs/ACCEPTABLE_USE.md)."),
      t("dlg.adult.check", "Мне есть 18 лет - подтверждаю")
    ).then(function (ok) {
      if (!ok) return false;
      return adultAccept({ adult: true });
    });
  }

  function adultAccept(payload) {
    // Зафиксировать подтверждение 18+ (факт пишется в app/legal.py, а не в
    // settings) и вернуть вкладку взрослой площадки (M15). adult_tab_show
    // включает флаг настройки ТОЛЬКО по факту подтверждения: бэк отказывает
    // без него, поэтому гейты 18+ (add_start, массовые операции, каталог
    // площадки) остаются в силе и этим вызовом не обходятся.
    return call("legal_accept", payload || { adult: true }).then(function (res) {
      if (res && res.error) return false;
      return call("adult_tab_show", {}).then(function (shown) {
        if (shown && shown.ok) {
          state.adultConfirmed = true;
          state.adultVisible = !!shown.visible;
          if (shown.label) state.adultLabel = shown.label;
        }
        renderPlatformTabs();
        return true;
      });
    });
  }

  function bulkCall(endpoint, payload) {
    var target = bulkTarget();
    if (!target) {
      toast("Сначала выберите строки или откройте папку", true);
      return Promise.resolve(null);
    }
    var request = Object.assign(target, payload || {});
    return call(endpoint, request).then(function (res) {
      if (!res) return null;
      if (res.adult_confirm) {
        return askAdult().then(function (ok) {
          if (!ok) return { error: "Подтверждение 18+ не получено" };
          return call(endpoint, request);   // повтор: согласие уже зафиксировано
        });
      }
      return res;
    });
  }

  function skipNote(res) {
    // Причины пропуска приходят из бэка (факт в индексе), а не угадываются UI.
    var reasons = res.reasons || {};
    var parts = Object.keys(reasons).map(function (key) {
      return key + ": " + reasons[key];
    });
    return parts.length ? " · пропущено: " + parts.join(", ") : "";
  }

  function goneNote(res) {
    // «Строки нет в индексе» - тоже сводка: группа могла устареть, пока
    // человек её отмечал (другое окно уже убранило строки).
    return res.gone ? " · строк в индексе нет: " + res.gone : "";
  }

  function pluralRows(n) {
    return n + " " + plural(n, ["строка", "строки", "строк"]);
  }

  function bulkStorage() {
    // Выделение - селект панели выделения; папка - селект её собственной панели.
    return state.selected.size ? $("sel-storage").value : $("col-storage").value;
  }

  function downloadSelection() {
    var storageId = bulkStorage();
    if (!storageId) {
      toast("Не выбрано хранилище - добавьте папку в настройках", true);
      switchTab("settings");
      return;
    }
    // ОДНО действие на всю группу: бэк ставит queued списком id и запускает
    // однопоточную очередь - параллельных запросов площадке не появляется.
    bulkCall("bulk_download", { storage_id: storageId }).then(function (res) {
      if (!res) return;
      if (res.error) { toast(res.error, true); return; }
      toast("В очередь: " + res.queued + " из " + res.total + skipNote(res));
      switchTab("queue");
      renderGrid(true);   // снятие выделения + новые статусы строк
    });
  }

  function bulkCollectionOptions(current) {
    var list = (state.tree && state.tree.collections) || [];
    if (!list.length) return '<option value="">папок пока нет</option>';
    return list.map(function (c) {
      return '<option value="' + c.id + '"' +
        (Number(current) === c.id ? " selected" : "") + ">" +
        esc(c.name) + " (" + (c.total || 0) + ")</option>";
    }).join("");
  }

  function openBulk() {
    if (!bulkTarget()) {
      toast("Сначала выберите строки или откройте папку", true);
      return;
    }
    var scope = state.scope || { type: "pool" };
    $("bulk-title").textContent = "Операции: " + bulkLabel();
    $("bulk-body").innerHTML =
      '<div class="bulk-grid">' +
      '<div class="bulk-row"><span class="field-label">Теги добавить</span>' +
      '<input type="text" id="bulk-tags-add" placeholder="через запятую, несколько"></div>' +
      '<div class="bulk-row"><span class="field-label">Теги убрать</span>' +
      '<input type="text" id="bulk-tags-remove" placeholder="теги, которые надо снять"></div>' +
      '<div class="bulk-row"><span class="field-label">Рейтинг</span>' +
      '<span class="stars" data-stars data-touched="" data-value="0">' +
      starButtons(0) + "</span>" +
      '<button class="link-btn" data-bulk-clear="rating">сбросить</button></div>' +
      '<div class="bulk-row"><span class="field-label">Папка</span>' +
      '<select id="bulk-collection">' +
      bulkCollectionOptions(scope.type === "collection" ? scope.id : "") + "</select>" +
      '<button class="btn" data-need="sources" data-bulk="collect-add">в папку</button>' +
      '<button class="btn" data-need="sources" data-bulk="collect-remove">из папки</button></div>' +
      '<div class="bulk-hint">Теги - ваши локальные метки (по ним ищется ' +
      "поиск), теги площадки не меняются. «Из папки» снимает связи: строки " +
      "видео остаются. «Скачать» не берёт строки, где файл уже на месте - " +
      "они считаются пропуском и видны в сводке с причиной. Группа ограничена " +
      "по размеру (страховка бэка: одна операция не должна переписывать всю " +
      "библиотеку), слишком большую он откажет - разбейте на части. " +
      "Кнопка удаления строк работает только после подтверждения диалога.</div>" +
      "</div>" +
      '<div class="card-actions">' +
      '<button class="btn danger" data-need="sources" data-bulk="remove-rows">' +
      "Убрать строки из индекса</button>" +
      '<span class="spacer"></span>' +
      '<button class="btn" data-bulk="close">Закрыть</button>' +
      '<button class="btn primary" data-bulk="apply">Применить</button></div>';
    $("bulk-overlay").hidden = false;
    bindBulk();
    applyAccess();   // цели диалога подписываются по правам mark/sources
  }

  function bulkApply() {
    var add = ($("bulk-tags-add").value || "").trim();
    var remove = ($("bulk-tags-remove").value || "").trim();
    var stars = document.querySelector("#bulk-body [data-stars]");
    var rating = stars && stars.dataset.touched
      ? Number(stars.dataset.value || 0) : null;
    var steps = [];
    if (add || remove) {
      steps.push({ endpoint: "bulk_tags", payload: { add: add, remove: remove } });
    }
    if (rating !== null) steps.push({ endpoint: "bulk_rating", payload: { rating: rating } });
    if (!steps.length) { toast("Ничего не заполнено", true); return; }
    // По очереди, а не параллельно: диалог 18+ должен быть один, а сводка
    // каждой операции - видна в тостах по порядку.
    var lines = [];
    var failed = false;
    var chain = Promise.resolve();
    steps.forEach(function (step) {
      chain = chain.then(function () {
        if (failed) return null;
        return bulkCall(step.endpoint, step.payload).then(function (res) {
          if (!res) return;
          if (res.error) { toast(res.error, true); failed = true; return; }
          lines.push(step.endpoint === "bulk_tags"
            ? "Теги: " + pluralRows(res.updated || 0) + goneNote(res)
            : "Рейтинг " + res.rating + ": " + pluralRows(res.updated || 0) +
              goneNote(res));
        });
      });
    });
    chain.then(function () {
      if (failed) return;
      if (lines.length) toast(lines.join(" · "));
      $("bulk-overlay").hidden = true;
      renderGrid();       // звёздочки и метки в строках перерисовываются
    });
  }

  function runCollect(action, cid) {
    var payload = { action: action };
    if (cid) payload.collection_id = cid;
    bulkCall("bulk_collection", payload).then(function (res) {
      if (!res) return;
      if (res.error) { toast(res.error, true); return; }
      var moved = action === "add" ? (res.added || 0) : (res.removed || 0);
      toast((action === "add" ? "В папку «" : "Из папки «") +
        (res.collection_name || "") + "»: " + moved + " из " + res.total +
        goneNote(res));
      renderGrid(action === "remove" ? true : false);
    });
  }

  function bulkCollect(action) {
    var cid = Number(($("bulk-collection") || {}).value || 0);
    if (!cid) {
      toast("Папка не выбрана - создайте её в дереве слева", true);
      return;
    }
    runCollect(action, cid);
  }

  function purgeCollection() {
    var scope = state.scope || { type: "pool" };
    if (scope.type !== "collection") return;
    // Тот же разрушительный диалог с N, что у «Удалить папку» (§3.7):
    // native confirm не называет сколько связей снимает.
    var col = collectionNode(scope.id);
    var n = (col && col.total) || 0;
    legalDialog(
      "Убрать все связи из папки «" + ((col && col.name) || scope.id) + "»?",
      "Снимаются связи папки целиком (" + pluralRows(n) + "): строки видео и " +
      "файлы на диске остаются. Связи можно вернуть - «Операции…» или\n" +
      "«В коллекцию…» для выбранных строк.",
      "Подтверждаю: убрать связи папки (строки и файлы остаются)"
    ).then(function (ok) {
      if (!ok) { toast("Операция отменена", true); return; }
      runCollect("remove", null);   // target = папка целиком, без мультивыбора
    });
  }

  function bulkRemoveRows() {
    // Явная галка человека (тот же механизм, что у правил и 18+): без
    // подтверждения бэк отказывается, а UI не отправляет confirm.
    legalDialog(
      "Убрать строки из индекса",
      "Строки (" + bulkLabel() + ") уйдут из индекса: название, метаданные, " +
      "пометки и связи с плейлистами/папками. ФАЙЛЫ НА ДИСКЕ НЕ удаляются - " +
      "они остаются в хранилище, и переиндексация найдёт их заново.\n\n" +
      "Отменить операцию можно только переиндексацией папок.",
      "Я понимаю и подтверждаю"
    ).then(function (ok) {
      if (!ok) { toast("Удаление отменено", true); return; }
      bulkCall("bulk_remove_rows", { confirm: true }).then(function (res) {
        if (!res) return;
        if (res.error) { toast(res.error, true); return; }
        toast("Убраны строки из индекса: " + res.removed + " из " + res.total +
              " (файлы на диске не тронуты)" + goneNote(res));
        $("bulk-overlay").hidden = true;
        renderGrid(true);
      });
    });
  }

  function bindBulk() {
    var stars = document.querySelector("#bulk-body [data-stars]");
    bindStars(stars);
    var clear = document.querySelector("#bulk-body [data-bulk-clear]");
    if (clear) {
      clear.addEventListener("click", function () {
        if (!stars) return;
        stars.dataset.value = "0";
        stars.dataset.touched = "1";
        Array.prototype.forEach.call(stars.querySelectorAll(".star"),
          function (star) { star.classList.remove("on"); });
      });
    }
    Array.prototype.forEach.call(
      document.querySelectorAll("#bulk-body [data-bulk]"), function (btn) {
        var action = btn.dataset.bulk;
        if (action === "close") {
          btn.addEventListener("click", function () {
            $("bulk-overlay").hidden = true;
          });
        } else if (action === "apply") {
          btn.addEventListener("click", bulkApply);
        } else if (action === "collect-add" || action === "collect-remove") {
          btn.addEventListener("click", function () { bulkCollect(action); });
        } else if (action === "remove-rows") {
          btn.addEventListener("click", bulkRemoveRows);
        }
      });
  }

  /* ------------------------------------------------------------------ *
   *  Установка ffmpeg (по кнопке: GPL не вшиваем)
   * ------------------------------------------------------------------ */

  function renderFfmpegState() {
    var ff = state.ffmpeg || {};
    if (ff.found) state.ffmpegNoteDismissed = false;
    var span = document.querySelector("#settings-body [data-ffmpeg-state]");
    if (span) {
      span.textContent = ff.found ? "найден: " + (ff.path || "")
        : (ff.running ? "скачивается " + (ff.pct || 0) + "%" : "не установлен");
    }
    refreshTranscodeField();
    var note = $("ffmpeg-note");
    if (note) {
      note.hidden = !(ff.degraded && !ff.found && !ff.running) ||
        !!state.ffmpegNoteDismissed;
    }
    if (!$("ffmpeg-overlay").hidden) {
      if (ff.found && ff.phase === "done") {
        // Установка завершилась - оверлей закрывается сам (как в Synfronia).
        $("ffmpeg-overlay").hidden = true;
        toast("FFmpeg установлен");
      } else {
        renderFfmpegBody();
      }
    }
    updateFfmpegOffer();
  }

  function refreshTranscodeField() {
    // Список кодировщиков живой: что реально есть в сборке ffmpeg - то и
    // выбираемостно, остальное гасим с пояснением (не молчаливый пропуск).
    var select = document.querySelector(
      '#settings-body select[data-key="transcode"]');
    if (!select) return;
    var ff = state.ffmpeg || {};
    Array.prototype.forEach.call(select.options, function (opt) {
      if (opt.dataset.label === undefined) opt.dataset.label = opt.textContent;
      var label = opt.dataset.label;
      if (opt.value === "none") {
        opt.disabled = false;
        opt.textContent = label;
        return;
      }
      var missing = !ff.found ||
        (ff.encoders && ff.encoders.indexOf(opt.value) < 0);
      opt.disabled = !!missing;
      opt.textContent = label + (missing
        ? (!ff.found ? " (нет ffmpeg)" : " (нет в сборке)") : "");
    });
    var note = document.querySelector(
      "#settings-body [data-transcode-note]");
    if (note) note.hidden = !!ff.found;
  }

  function openFfmpegOverlay() {
    $("ffmpeg-overlay").hidden = false;
    renderFfmpegBody();
  }

  /* --------------------- Участники (B1): профиль и поиск ------------- */

  var peerState = { profile: null, query: "", results: null, error: null,
                    busy: false, probes: {},
                    catalogRows: null, catalogQuery: "" };

  function openPeerOverlay() {
    $("peer-overlay").hidden = false;
    renderPeerBody();
    call("peer_profile").then(function (res) {
      peerState.profile = res || null;
      renderPeerBody();
    }).catch(function () {
      peerState.error = "Не удалось прочитать профиль";
      renderPeerBody();
    });
    call("wormhole_status").then(function (res) {
      peerState.wormhole = res || null;
      renderPeerBody();
    }).catch(function () {});
  }

  function peerStatusText(p) {
    // Строка диагностики: её и присылают вместо «не находит».
    var s = p.status || {};
    var parts = [];
    parts.push("узлов в DHT: " + (s.nodes || 0));
    if (s.external_ip) {
      parts.push("внешний IP: " + s.external_ip);
    } else if (s.dht) {
      parts.push("внешний IP: ещё не выучен");
    }
    parts.push("UPnP: " + (s.upnp || "—"));
    if (s.nick_last && s.nick_last.nick) {
      parts.push("объявлен ник «" + s.nick_last.nick + "»" +
        (s.nick_last.accepted > 0
          ? " (приняли " + s.nick_last.accepted + ")"
          : " (пока не приняли)"));
    } else {
      parts.push("ник ещё не объявлялся");
    }
    parts.push("LAN-приветствий получено: " + (s.hello_rx || 0) +
      (s.hello_rx > 0 ? "" : " (соседи по сети не видны)"));
    parts.push(p.strict
      ? "strict: вкл - только подтверждённые устройства"
      : "strict: выкл");
    if (s.mdns) {
      parts.push(s.mdns.available
        ? (s.mdns.running
            ? "mDNS: ищем, найдено " + (s.mdns.found || 0)
            : "mDNS: выключен")
        : "mDNS: zeroconf не установлена (pip install zeroconf)");
    }
    return parts.join(" · ");
  }

  function meshFp(pubkey) {
    // Отпечаток как в Python identity.fingerprint: первые 8 байт hex,
    // группы по 4. Считаем здесь, чтобы тащить из бэка только ключ.
    if (!pubkey || String(pubkey).length < 16) return "—";
    var head = String(pubkey).slice(0, 16).toLowerCase();
    return head.slice(0, 4) + " " + head.slice(4, 8) + " " +
      head.slice(8, 12) + " " + head.slice(12, 16);
  }

  function deviceRowsHtml(devices) {
    if (!devices.length) {
      return '<p class="muted">Пока никого: устройства появятся после первого ' +
        "контакта (поиск, проверка адреса, восстановление) или переноса " +
        "уже запомненных адресов.</p>";
    }
    return '<div class="peer-list">' + devices.map(function (d) {
      var badge;
      if (d.status === "verified") {
        badge = "<b>подтверждено</b>" + (d.verified_at
          ? " " + esc(String(d.verified_at).slice(0, 10)) : "");
      } else if (d.status === "revoked") {
        badge = "<b>отозвано</b> - манифесты и файлы не принимаем";
      } else {
        badge = "запомнено автоматически (TOFU)";
      }
      if (d.health === "alive") {
        badge += " · <b>жив</b>";
      } else if (d.health === "dead") {
        badge += " · молчит (проба)";
      }
      if (d.path) {
        badge += " · " + esc(d.path);
      }
      var row = '<div class="peer-row"><div>' + badge +
        '<div class="muted">' + esc(d.label || "без имени") + "</div>" +
        "<code>" + esc(meshFp(d.pubkey)) + "</code>" +
        (d.last_addr ? '<div class="muted">' + esc(d.last_addr) +
          (d.path ? " · " + esc(d.path) : "") + "</div>" : "") +
        "</div><div>" +
        '<input type="text" data-peer-label="' + esc(d.pubkey) +
        '" maxlength="32" placeholder="имя устройства" value="' +
        esc(d.label || "") + '" style="max-width:150px"> ' +
        '<button class="btn ghost" data-peer="trust-label" data-pub="' +
        esc(d.pubkey) + '">Имя</button><br>';
      if (d.status === "tofu") {
        row += '<button class="btn" data-peer="trust-verify" data-pub="' +
          esc(d.pubkey) + '">Отпечаток…</button> ';
        row += '<select data-peer-format style="max-width:110px">' +
          '<option value="words">12 слов</option>' +
          '<option value="emoji">эмодзи</option>' +
          '<option value="icons">иконки</option>' +
          '<option value="digits">цифры</option></select> ';
        row += '<button class="btn primary" data-peer="trust-sas" data-pub="' +
          esc(d.pubkey) + '" data-addr="' + esc(d.last_addr || "") + '"' +
          (d.last_addr ? "" : " disabled title=\"нет адреса устройства\"") +
          '>Сверить…</button>';
      } else if (d.status === "verified") {
        row += '<button class="btn" data-peer="trust-revoke" data-pub="' +
          esc(d.pubkey) + '">Отозвать доверие…</button>';
      } else {
        row += '<button class="btn" data-peer="trust-restore" data-pub="' +
          esc(d.pubkey) + '">Вернуть доверие</button>';
      }
      row += ' <button class="btn ghost" data-peer="doctor" data-pub="' +
        esc(d.pubkey) + '">Диагностика…</button>';
      row += ' <button class="btn ghost" data-peer="trust-forget" data-pub="' +
        esc(d.pubkey) + '">Забыть</button>';
      return row + "</div></div>";
    }).join("") + "</div>";
  }

  function catalogRowsHtml() {
    var rows = peerState.catalogRows;
    if (!rows) return "";
    if (!rows.length) {
      return '<p class="muted">В зеркалах ничего не найдено (обновите ' +
        "каталоги или измените запрос).</p>";
    }
    return '<div class="peer-list">' + rows.slice(0, 60).map(function (r) {
      var who = r.label || meshFp(r.origin);
      var line = '<div class="peer-row"><div><b>' +
        esc(r.title || r.remote_id) + "</b>" +
        '<div class="muted">' + esc(who) +
        (r.synced_at
          ? " · синк " + esc(String(r.synced_at).slice(0, 10)) : "") +
        (r.own_id ? "" : " · нет в моём индексе") + "</div></div><div>";
      if (r.own_id) {
        line += '<button class="btn" data-peer="catalog-restore" data-remote="' +
          esc(r.remote_id) + '" data-origin="' + esc(r.origin) +
          '" data-addr="' + esc(r.addr) + '">Восстановить…</button>';
      } else {
        line += '<button class="btn ghost" data-peer="catalog-friend"' +
          ' data-remote="' + esc(r.remote_id) +
          '" data-origin="' + esc(r.origin) +
          '" data-addr="' + esc(r.addr) +
          '" data-title="' + esc(r.title || r.remote_id) +
          '">Забрать у друга…</button>';
      }
      return line + "</div></div>";
    }).join("") + "</div>";
  }

  function catalogSectionHtml(p) {
    var origins = (p.catalogs || []).map(function (o) {
      var who = o.label || meshFp(o.origin);
      return '<span class="muted">' + esc(who) + " · " + (o.entries || 0) +
        " строк</span>";
    }).join(" · ");
    var html = '<hr><div class="field"><div class="field-label">' +
      "Каталоги участников</div>" +
      '<div class="field-hint">Что лежит сейчас у участников (их ' +
      "подписанные снапшоты, зеркало с версиями строк). Восстановление " +
      "идёт <b>по вашей строке</b> - чужие метаданные не принимаются. " +
      (origins ? "Зеркала: " + origins : "Пока пусто.") + "</div>" +
      '<button class="btn" data-peer="catalog-refresh"' +
      (peerState.busy ? " disabled" : "") + ">Обновить каталоги</button> " +
      '<input type="text" id="catalog-query" maxlength="80" ' +
      'placeholder="поиск по названию/id" value="' +
      esc(peerState.catalogQuery) + '" style="max-width:200px"> ' +
      '<button class="btn ghost" data-peer="catalog-list">Искать</button>';
    return html + catalogRowsHtml() + "</div>";
  }

  function wormholeSectionHtml() {
    var w = peerState.wormhole;
    if (!w) return "";
    var html = '<hr><div class="field"><div class="field-label">' +
      "Разовая передача по коду</div>" +
      '<div class="field-hint">magic-wormhole: файл уходит по короткому ' +
      "коду (например 7-кот-слово-дерево) - без адресов, портов и " +
      "брандмауэра; код сообщают собеседнику. Установка отдельная, в " +
      "изолированное окружение (в exe не вшивается). Ход и код - в " +
      "журнал. " + (w.installed ? "Установлен." : "Не установлен.") +
      "</div>";
    if (w.busy) {
      html += '<span class="muted">Идёт установка или передача - ждите ' +
        "сообщения в журнале…</span>";
    } else if (!w.installed) {
      html += '<button class="btn" data-peer="wh-setup">Установить…' +
        "</button>";
    } else {
      html += '<input type="text" id="wh-send-path" maxlength="500" ' +
        'placeholder="путь к файлу" style="max-width:280px"> ' +
        '<button class="btn" data-peer="wh-send">Отправить…</button><br>' +
        '<input type="text" id="wh-code" maxlength="60" ' +
        'placeholder="7-кот-слово-дерево" style="max-width:200px"> ' +
        '<button class="btn" data-peer="wh-receive">Принять…</button>';
    }
    return html + "</div>";
  }

  function renderPeerBody() {
    var p = peerState.profile;
    var html = "";
    if (!p) {
      html = '<p class="muted">Читаю профиль…</p>';
    } else {
      html += '<div class="field"><div class="field-label">Мой никнейм</div>' +
        '<div class="field-hint">Объявляется в каталоге имён DHT: другие ' +
        "участники, знающие ник, найдут ваш адрес и ключ (списка ваших " +
        "видео в записи нет). Регистр не важен; старое имя живёт до суток.</div>" +
        '<input type="text" id="peer-nick" maxlength="32" value="' +
        esc(p.nick || "") + '" placeholder="например Иван Петров"> ' +
        '<button class="btn primary" data-peer="nick-save">Сохранить и объявить</button>' +
        '<span class="muted">' + (p.enabled
          ? (p.dht ? "" : " · участие включено, DHT поднимается…")
          : " · участие выключено: ник сохранится, но не объявится") +
        "</span></div>";
      html += '<div class="muted" data-peer-status>' +
        esc(peerStatusText(p)) + "</div>";
      html += '<div class="field"><div class="field-label">Мой отпечаток ключа</div>' +
        '<div class="field-hint">Ник НЕ доказывает личность - её доказывает ' +
        "отпечаток: сверьте его друг с другом при личном общении.</div>" +
        "<code>" + esc(p.fingerprint || "—") + "</code></div>";
      html += '<hr><div class="field"><div class="field-label">Доверенные устройства</div>' +
        '<div class="field-hint">Устройство = его ключ. «Подтвердить» - ' +
        "вы сверили отпечаток лично (или по видеосвязи) и ставите отметку " +
        "сами; отзыв отсекает манифесты и файлы этого устройства при " +
        "восстановлении. Без отметки ключ - просто запомненный контакт " +
        "(TOFU).</div>" +
        deviceRowsHtml(p.devices || []) + "</div>";
      html += catalogSectionHtml(p);
      html += wormholeSectionHtml();
      html += '<hr><div class="field"><div class="field-label">Найти участника по нику</div>' +
        '<div class="field-hint">Поиск точный (DHT не ищет по части ника): ' +
        "собеседник набирает ваш ник <b>ровно</b> - как он сохранён здесь: " +
        "<code>" + esc(p.nick || "—") + "</code>. Один ник у разных ключей " +
        "покажет всех - выбирайте по отпечатку.</div>" +
        '<input type="text" id="peer-query" maxlength="32" placeholder="ник участника" value="' +
        esc(peerState.query) + '"> ' +
        '<button class="btn" data-peer="find"' +
        (peerState.busy ? " disabled" : "") + ">" +
        (peerState.busy ? "Ищу…" : "Найти") + "</button></div>";
    }
    if (peerState.error) {
      html += '<div class="field-hint warn">' + esc(peerState.error) + "</div>";
    }
    if (peerState.results) {
      if (!peerState.results.length) {
        if (peerState.found > 0) {
          // Две РАЗНЫЕ болезни не должны выглядеть одинаково:
          // адреса ДАЛИ, но ни один не прошёл проверку канала.
          html += '<p class="muted">DHT нашла адресов: ' +
            esc(String(peerState.found)) + " - но ни один не прошёл " +
            "проверку канала (TLS). На машине собеседника проверьте: " +
            "приложение ЗАПУЩЕНО, версия b0.1.10, порт входящий открыт " +
            "(строка «Брандмауэр» в журнале), участие включено.</p>";
        } else {
          html += '<p class="muted">Адресов в сети нет: собеседник, ' +
            "вероятно, не запущен (LAN-адрес живёт в памяти работающего " +
            "приложения) либо ник не объявлен - у него в этом же диалоге " +
            "строка «объявлен ник … (приняли N)». Поиск точный: наберите " +
            "столь же, сколько он сохранил (регистр не важен).</p>";
        }
      } else {
        html += '<div class="peer-list">' + peerState.results.map(function (r) {
          var probe = peerState.probes[r.addr];
          var row = '<div class="peer-row"><div><b>' + esc(r.nick) + "</b>" +
            '<div class="muted">' + esc(r.fingerprint) +
            (r.pinned ? " · ключ запомнен" : "") + "</div>" +
            '<div class="muted">' + esc(r.addr) + "</div></div><div>" +
            '<button class="btn ghost" data-peer="probe" data-addr="' +
            esc(r.addr) + '" data-pub="' + esc(r.pubkey) + '">Проверить адрес</button>';
          if (probe) {
            row += probe.error
              ? '<div class="field-hint warn">' + esc(probe.error) + "</div>"
              : '<div class="field-hint' + (probe.revoked ? " warn" : "") +
                '">' + "канал открыт, ключ " + esc(probe.fingerprint) +
                (probe.new_pin ? " (первый контакт - запомнен)" : "") +
                (probe.trust === "verified" ? " · подтверждён" : "") +
                (probe.revoked ? " · ДОВЕРИЕ ОТОЗВАНО" : "") + "</div>";
          }
          return row + "</div></div>";
        }).join("") + "</div>";
        html += '<p class="muted">«Проверить адрес» открывает шифрованный ' +
          "канал и сверяет ключ участника - никаких запросов о видео. " +
          "После проверки адрес работает и в восстановлении файлов.</p>";
      }
    }
    $("peer-body").innerHTML = html;
    applyAccess();   // панель участников: право mesh и установка wormhole подписаны
  }

  function updateFfmpegOffer() {
    // Предложение поставить ffmpeg (как в Synfronia): при каждом запуске,
    // пока его нет, - но сначала стартовый диалог «Где хранить видео?».
    // «Отмена» гасит предложение до перезапуска; сам отказ не мешает
    // работе: качаются готовые потоки, просто без склейки и метаданных.
    if (state.ffmpegOfferDismissed) return;
    var ff = state.ffmpeg;
    if (!ff || ff.found || ff.running) return;
    if (!$("storage-overlay").hidden) return;   // диалог хранилища важнее
    if (!$("ffmpeg-overlay").hidden) return;    // уже открыт (в т.ч. вручную)
    openFfmpegOverlay();
  }

  function renderFfmpegBody() {
    var ff = state.ffmpeg || {};
    var head =
      "<p>Склейка видео и аудио, метаданные, субтитры <b>внутрь файла</b> и " +
      "перекодировка требуют <b>ffmpeg</b> - внешнего инструмента под GPL.</p>" +
      '<p class="muted">Omnistash его не содержит и не распространяет: ' +
      "вы скачиваете его сами с gyan.dev (при недоступности - зеркало BtbN " +
      "на GitHub). Файлы встают в <code>%LOCALAPPDATA%\\Omnistash\\bin</code> " +
      "(порядка 100 МБ на диске), удаляются простым удалением этой папки. " +
      "Без ffmpeg всё остальное работает: качаются готовые потоки, просто " +
      "без склейки.</p>";
    var actions;
    var progress = "";
    if (ff.found) {
      actions = '<div class="card-actions">' +
        '<button class="btn" data-ffmpeg="close">Закрыть</button></div>';
      progress = '<div class="notice"><span>ffmpeg уже найден: ' +
        esc(ff.path || "") + "</span></div>";
    } else if (ff.running) {
      var pct = ff.pct || 0;
      var phases = { start: "начинаем", download: "скачиваем",
                     extract: "распаковываем", verify: "проверяем",
                     done: "готово" };
      progress = '<div class="scan-bar"><div class="scan-track">' +
        '<div class="scan-fill" style="width:' + pct + '%"></div></div>' +
        '<div class="scan-text">' + esc(phases[ff.phase] || ff.phase || "") +
        " · " + pct + "%</div></div>";
      actions = '<div class="card-actions">' +
        '<button class="btn" data-ffmpeg="stop">Остановить</button></div>';
    } else if (ff.error) {
      progress = '<div class="notice"><span>Не удалось: ' + esc(ff.error) +
        "</span></div>";
      actions = '<div class="card-actions">' +
        '<button class="btn" data-ffmpeg="install">Повторить</button>' +
        '<button class="btn" data-ffmpeg="close">Закрыть</button></div>';
    } else {
      actions = '<div class="card-actions">' +
        '<button class="btn" data-ffmpeg="close">Отмена</button>' +
        '<button class="btn primary" data-ffmpeg="install">' +
        "Скачать FFmpeg</button></div>";
    }
    $("ffmpeg-body").innerHTML = head + progress + actions;
    applyAccess();   // установка ffmpeg - server_config: подпись, если права нет
  }

  /* ------------------------------------------------------------------ *
   *  Аккаунт Google: куки для загрузки (см. app/google_auth)
   * ------------------------------------------------------------------ */

  function renderAccountState() {
    var acc = state.account || {};
    var box = document.querySelector("#settings-body [data-account-list]");
    if (box) {
      var accounts = acc.accounts || [];
      var rows = accounts.map(function (item) {
        return '<div class="account-row">' +
          '<span class="muted">' + esc(item.label || item.id) + "</span>" +
          '<span class="muted">· ' + esc(shortTime(item.since)) + "</span>" +
          '<span class="spacer"></span>' +
          '<button class="link-btn" data-need="accounts" data-account-forget="' +
            esc(item.id) + '">забыть</button></div>';
      }).join("");
      // logging_in/visible убраны из снимка (§2): окна входа нет, фаза
      // OAuth читается через oauth_status в карточке аккаунтов.
      if (acc.note) {
        rows += '<div class="muted">' + esc(acc.note) + "</div>";
      }
      if (acc.browser_warning) {
        // Честное предупреждение: браузеры с App-Bound Encryption.
        rows += '<div class="notice warn">' + esc(acc.browser_warning) +
          "</div>";
      }
      box.innerHTML = rows || '<div class="muted">Аккаунтов нет: куки ' +
        "применяются только у источников, к которым аккаунт привязан.</div>";
    }
    applyAccess();
  }

  function updateBotNote() {
    // Подсказка видна, когда площадка просила вход, а аккаунтов нет вовсе:
    // с привязкой разбираются в диалоге добавления источника.
    var acc = state.account || {};
    var dl = state.dl || {};
    var note = $("bot-note");
    if (note) {
      note.hidden = !dl.bot_hint || !!(acc.accounts || []).length ||
        state.botNoteDismissed;
    }
  }

  function openAccountOverlay() {
    $("account-overlay").hidden = false;
    renderAccountOverlayBody();
    refreshOAuth();   // фаза входа OAuth: сервер называет её, не молчит (§2)
  }

  function renderAccountOverlayBody() {
    var oauth = state.oauth || null;
    var oauthLine = "";
    if (oauth) {
      var phase = oauth.phase || "";
      if (phase === "waiting") {
        oauthLine = '<div class="notice">Вход ждёт подтверждения: откройте ' +
          "страницу в браузере на машине сервера" +
          (oauth.url ? ' - <span class="muted">' + esc(oauth.url) + "</span>" : "") +
          ".</div>";
      } else if (phase === "exchanging") {
        oauthLine = '<div class="notice">Обмен кода на ключ…</div>';
      } else if (phase === "done") {
        oauthLine = '<div class="notice">Вход выполнен: refresh-токен ' +
          "сохранён в профиле сервера.</div>";
      } else if (oauth.error) {
        oauthLine = '<div class="notice err">' + esc(oauth.error) + "</div>";
      } else if (oauth.reason) {
        oauthLine = '<div class="notice">' + esc(oauth.reason) + "</div>";
      }
    }
    $("account-body").innerHTML =
      "<p>Чтобы качать возрастной контент и не получать «подтвердите, что вы " +
      "не бот», качалке нужны куки вашей сессии YouTube.</p>" +
      '<p class="muted">Как это работает: отдельное окно входа больше не ' +
      "открывается - вход OAuth поднимает страницу подтверждения в системном " +
      "браузере на машине сервера (PKCE, client_secret нигде), подтверждённый " +
      "код возвращается на loopback этой машины и становится аккаунтом. " +
      "Второй путь: вставьте ниже содержимое cookies.txt (экспорт из Firefox; " +
      "из свежих Chrome/Edge экспорт сломан - шифрование v127+). Копии кук " +
      "хранятся <b>зашифрованными</b> (DPAPI - привязка к Windows-учётке " +
      "сервера, на другой машине файл бесполезен). Мы ничего не отправляем " +
      "наружу: и запросы, и хранение - только на этом компьютере. Войдя, вы " +
      "соглашаетесь с правилами площадки; аккаунт можно забыть в любой " +
      "момент.</p>" +
      oauthLine +
      '<textarea id="cookies-text" rows="6" ' +
      'placeholder="содержимое cookies.txt (Netscape-формат)…" ' +
      'aria-label="Содержимое cookies.txt"></textarea>' +
      '<div class="card-actions">' +
      '<button class="btn ghost" data-need="accounts" data-account-act="oauth">' +
      "Войти через браузер сервера (OAuth)</button>" +
      '<button class="btn ghost" data-need="accounts" ' +
      'data-account-act="oauth-status">Состояние входа</button>' +
      '<button class="btn ghost" data-need="accounts" ' +
      'data-account-act="oauth-forget">Забыть вход OAuth</button>' +
      '<button class="btn primary" data-need="accounts" data-account-act="import">' +
      "Добавить куки из вставленного текста</button>" +
      '<button class="btn" data-account-act="close">Закрыть</button>' +
      "</div>";
    applyAccess();   // вход OAuth и куки - цели accounts (§4); право решает сервер
  }

  function importCookies() {
    // Куки приходят в запросе (диалога файла больше нет, §2): содержимое
    // из карточки аккаунтов. Без содержимого бэк отказывает подписью
    // (app/gui.py account_import) - клиент ничего не выдумывает.
    var ta = document.querySelector("#cookies-text");
    var text = ta ? String(ta.value || "") : "";
    call("account_import", { text: text }).then(function (res) {
      if (!res) return;
      if (res.error) { toast(res.error, true); return; }
      toast("Аккаунт добавлен из переданных кук");
    });
  }

  function startOAuth() {
    // Вход installed-app (PKCE): сервер открывает страницу подтверждения в
    // системном браузере СВОЕЙ машины; цикл живёт в его потоке, фаза -
    // в oauth_status (§2). client_secret нигде, значения токенов молчат.
    call("oauth_start").then(function (res) {
      if (!res) return;
      if (res.error) { toast(res.error, true); return; }
      state.oauth = { phase: "waiting", url: "", error: null,
                      reason: "Запуск OAuth-цикла" };
      renderAccountOverlayBody();
      toast("Вход идёт: подтвердите его в браузере на машине сервера");
    });
  }

  function refreshOAuth() {
    call("oauth_status").then(function (res) {
      if (!res) return;
      if (res.code) { toast(res.error || "", true); return; }
      state.oauth = res;
      renderAccountOverlayBody();
    });
  }

  function forgetOAuth() {
    call("oauth_forget").then(function (res) {
      if (!res) return;
      if (res.error) { toast(res.error, true); return; }
      state.oauth = { phase: "idle", url: "", error: null, reason: "Вход забыт" };
      renderAccountOverlayBody();
      toast("Вход OAuth забыт: сохранённые токены удалены из профиля");
    });
  }


  /* ------------------------------------------------------------------ *
   *  Перенос между хранилищами
   * ------------------------------------------------------------------ */

  function openMigrate() {
    if (!state.selected.size) {
      toast("Сначала выберите строки", true);
      return;
    }
    state.migratePreview = null;
    state.migrateTarget = state.migrateTarget || defaultStorageId();
    $("migrate-overlay").hidden = false;
    renderMigrateBody();
    refreshMigratePreview();
  }

  function refreshMigratePreview() {
    if (!state.migrateTarget) { renderMigrateBody(); return; }
    call("migrate_preview", { video_ids: Array.from(state.selected),
                              target_storage_id: state.migrateTarget })
      .then(function (res) {
        state.migratePreview = res;
        renderMigrateBody();
      });
  }

  function migrateList(items, key, showTarget) {
    if (!items || !items.length) return "";
    return '<div class="migrate-list">' + items.map(function (item) {
      var text = showTarget
        ? item.path + "  →  " + (item.target || "")
        : (item[key] || item.path || "");
      return '<div class="migrate-item' + (showTarget ? " warn" : "") +
        '" title="' + esc(text) + '">' + esc(text) + "</div>";
    }).join("") + "</div>";
  }

  function renderSchedule(sched) {
    // Таймер живёт, пока открыто окно; для работы без окна есть
    // omnistash.py --sync под планировщик Windows.
    var line = $("schedule-line");
    if (!line) return;
    if (!sched) { line.textContent = ""; return; }
    var part = function (key, name) {
      var entry = sched[key] || {};
      if (!entry.interval) return name + ": <b>выключен</b>";
      var text = name + ": каждые <b>" + entry.interval + " мин</b>";
      if (entry.next_in !== null && entry.next_in !== undefined) {
        // «12:00» читается как время - показываем в минутах.
        var minutes = Math.max(1, Math.round(entry.next_in / 60));
        text += " · следующий через " + minutes + " мин";
      }
      if (entry.last) text += " · последний " + shortTime(entry.last);
      return text;
    };
    line.innerHTML = part("scan", "Автоскан") + " &nbsp;·&nbsp; " +
      part("sync", "Автосинк") +
      " <span class=\"muted\">(работает, пока открыто окно; без окна — " +
      "omnistash.py --sync)</span>";
  }

  function renderMigrateBody() {
    var mig = state.migrate;
    var body = $("migrate-body");
    if (!body) return;
    var html = "";

    if (mig && mig.running) {
      var pct = mig.bytes_total
        ? Math.round(mig.bytes_done * 100 / mig.bytes_total) : 0;
      html = '<div class="migrate-progress">' +
        '<div class="scan-track"><div class="scan-fill" style="width:' + pct +
        '%"></div></div>' +
        '<div class="scan-text">' + mig.done + " / " + mig.total +
        " файл(ов) · " + humanSize(mig.bytes_done) + " из " +
        humanSize(mig.bytes_total) + "</div>" +
        '<div class="migrate-item">' + esc(mig.current || "") + "</div>" +
        "</div>" +
        '<div class="card-actions"><button class="btn" data-migrate="stop">' +
        "Остановить</button></div>";
      body.innerHTML = html;
      bindMigrate();
      return;
    }

    if (mig && mig.summary) {
      html = '<div class="notice">' + esc(mig.summary) + "</div>" +
        '<div class="card-actions"><button class="btn primary" ' +
        'data-migrate="close">Закрыть</button></div>';
      body.innerHTML = html;
      bindMigrate();
      return;
    }

    var preview = state.migratePreview;
    html = '<div class="migrate-target"><span class="muted">Перенести в:</span>' +
      '<select id="migrate-storage">' +
      storageOptionsHtml(state.migrateTarget) + "</select></div>";
    if (!preview) {
      html += '<div class="muted">Считаю, что и сколько переедет…</div>';
    } else if (preview.error) {
      html += '<div class="notice err">' + esc(preview.error) + "</div>" +
        '<div class="card-actions"><button class="btn" data-migrate="close">' +
        "Закрыть</button></div>";
    } else {
      html += '<dl class="migrate-facts">' +
        "<dt>Файлов</dt><dd>" + preview.count + "</dd>" +
        "<dt>Объём</dt><dd>" + humanSize(preview.bytes) + "</dd>" +
        "<dt>Конфликтов имён</dt><dd>" + preview.conflict_total + "</dd>" +
        "<dt>Уже на месте</dt><dd>" + preview.already + "</dd>" +
        "<dt>Не найдено на диске</dt><dd>" + preview.missing_total + "</dd>" +
        "</dl>";
      if (preview.conflict_total) {
        html += '<div class="notice warn">Конфликты пропускаются: в цели ' +
          "уже лежит файл с тем же именем, но другим содержимым.</div>" +
          migrateList(preview.conflicts, "target", true);
      }
      if (preview.missing_total) {
        html += '<div class="notice err">Этих файлов больше нет: их ' +
          "перенести некуда, следующий скан отметит их как пропавшие.</div>" +
          migrateList(preview.missing, "path", false);
      }
      html += '<div class="muted">Копия проверяется контрольной суммой, ' +
        "оригинал удаляется последним - только после успешной проверки. " +
        "Остановку можно нажать в любой момент.</div>" +
        '<div class="card-actions">' +
        '<button class="btn" data-migrate="close">Отмена</button>' +
        '<button class="btn primary" data-migrate="start"' +
        (preview.count ? "" : " disabled") + ">Начать перенос (" +
        preview.count + ")</button></div>";
    }
    body.innerHTML = html;
    bindMigrate();
  }

  function bindMigrate() {
    var body = $("migrate-body");
    var select = document.getElementById("migrate-storage");
    if (select) {
      select.addEventListener("change", function () {
        state.migrateTarget = select.value;
        state.migratePreview = null;
        renderMigrateBody();
        refreshMigratePreview();
      });
    }
    Array.prototype.forEach.call(
      body.querySelectorAll("[data-migrate]"), function (btn) {
        btn.addEventListener("click", function () {
          var action = btn.dataset.migrate;
          if (action === "close") { $("migrate-overlay").hidden = true; return; }
          if (action === "stop") { call("migrate_stop"); return; }
          if (action === "start") {
            call("migrate_start", { video_ids: Array.from(state.selected),
                                    target_storage_id: state.migrateTarget })
              .then(function (res) {
                if (!res) return;
                if (res.error) { toast(res.error, true); return; }
                toast("Перенос начат: " + res.count + " файл(ов)");
                clearSelection();
                renderMigrateBody();
              });
          }
        });
      });
  }

  /* ------------------------------------------------------------------ *
   *  Переупаковка по шаблону
   * ------------------------------------------------------------------ */

  function openRepack() {
    state.repackPreview = null;
    $("repack-overlay").hidden = false;
    renderRepackBody();
    refreshRepackPreview();
  }

  function refreshRepackPreview() {
    call("repack_preview", repackRequest()).then(function (res) {
      state.repackPreview = res;
      renderRepackBody();
    });
  }

  function repackRequest() {
    // Выделение сильнее области: отметили строки - переупаковываем их.
    if (state.selected.size) return { ids: Array.from(state.selected) };
    return { scope: state.scope };
  }

  function repackTargetLabel() {
    if (state.selected.size) return "выделенные строки: " + state.selected.size;
    var scope = state.scope || { type: "pool" };
    if (scope.type === "channel") {
      var ch = ((state.tree && state.tree.channels) || [])
        .filter(function (c) { return c.id === scope.id; })[0];
      return "канал «" + ((ch && ch.title) || scope.id) + "»";
    }
    if (scope.type === "playlist") {
      var pl = ((state.tree && state.tree.playlists) || [])
        .filter(function (p) { return p.id === scope.id; })[0];
      return "плейлист «" + ((pl && pl.title) || scope.id) + "»";
    }
    return "весь Пул";
  }

  function renderRepackBody() {
    var state_ = state.repack;
    var body = $("repack-body");
    if (!body) return;
    var html = "";

    if (state_ && state_.running) {
      var pct = state_.total ? Math.round(state_.done * 100 / state_.total) : 0;
      html = '<div class="migrate-progress">' +
        '<div class="scan-track"><div class="scan-fill" style="width:' + pct +
        '%"></div></div>' +
        '<div class="scan-text">' + state_.done + " / " + state_.total +
        " файл(ов)</div>" +
        '<div class="migrate-item">' + esc(state_.current || "") + "</div>" +
        "</div>" +
        '<div class="card-actions"><button class="btn" data-repack="stop">' +
        "Остановить</button></div>";
      body.innerHTML = html;
      bindRepack();
      return;
    }

    if (state_ && state_.summary) {
      html = '<div class="notice">' + esc(state_.summary) + "</div>";
      if (state_.errors && state_.errors.length) {
        html += '<div class="notice err">' +
          state_.errors.slice(0, 5).map(esc).join("<br>") + "</div>";
      }
      html += '<div class="card-actions"><button class="btn primary" ' +
        'data-repack="close">Закрыть</button></div>';
      body.innerHTML = html;
      bindRepack();
      return;
    }

    var preview = state.repackPreview;
    html = '<div class="muted">Область: ' + esc(repackTargetLabel()) + "</div>" +
      '<div class="migrate-item" title="Шаблон из настроек">шаблон: ' +
      esc(preview && preview.template ? preview.template : "") + "</div>";
    if (!preview) {
      html += '<div class="muted">Считаю, что и как переименуется…</div>';
    } else if (preview.error) {
      html += '<div class="notice err">' + esc(preview.error) + "</div>" +
        '<div class="card-actions"><button class="btn" data-repack="close">' +
        "Закрыть</button></div>";
    } else {
      html += '<dl class="migrate-facts">' +
        "<dt>Будет переименовано</dt><dd>" + preview.count + "</dd>" +
        "<dt>Уже по шаблону</dt><dd>" + preview.unchanged + "</dd>" +
        "<dt>Конфликтов имён</dt><dd>" + preview.conflict_total + "</dd>" +
        "<dt>Без метаданных</dt><dd>" + preview.no_meta_total + "</dd>" +
        "<dt>Объём</dt><dd>" + humanSize(preview.bytes) + "</dd>" +
        "</dl>";

      if (preview.rename.length) {
        html += '<div class="migrate-list">' + preview.rename.map(function (row) {
          return '<div class="migrate-item renamed"><b>' + esc(row.title || "") +
            '</b><span class="arrow">→</span><span>' + esc(row.to) + "</span>" +
            '<div class="muted">' + esc(row.from) + "</div></div>";
        }).join("") + "</div>";
        if (preview.rename_total > preview.rename.length) {
          html += '<div class="muted">… и ещё ' +
            (preview.rename_total - preview.rename.length) + "</div>";
        }
      }
      if (preview.conflict_total) {
        html += '<div class="notice warn">Конфликты пропускаются: в целевой ' +
          "папке уже лежит чужой файл с таким именем.</div>" +
          '<div class="migrate-list">' + preview.conflicts.map(function (row) {
            return '<div class="migrate-item warn" title="' + esc(row.target) +
              '">' + esc(row.title || row.path) + "</div>";
          }).join("") + "</div>";
      }
      if (preview.no_meta_total) {
        html += '<div class="notice">Без метаданных: этих файлов касается ' +
          "шаблон, но построить путь не из чего - они остаются как есть.</div>" +
          '<div class="migrate-list">' + preview.no_meta.map(function (row) {
            return '<div class="migrate-item warn">' + esc(row.title || "?") +
              " — " + esc(row.reason) + "</div>";
          }).join("") + "</div>";
      }

      html += '<div class="muted">Переименование идёт внутри того же ' +
        "хранилища: сайдкар, субтитры и обложка меняют имя вместе с видео, " +
        "папки создаются сами, пустые убираются. Отмена безопасна. Чтобы " +
        "уехать на другой диск - «Перенести…».</div>" +
        '<div class="card-actions">' +
        '<button class="btn" data-repack="close">Отмена</button>' +
        '<button class="btn primary" data-repack="start"' +
        (preview.count ? "" : " disabled") + ">Начать (" + preview.count +
        ")</button></div>";
    }
    body.innerHTML = html;
    bindRepack();
  }

  function bindRepack() {
    Array.prototype.forEach.call(
      document.querySelectorAll("#repack-body [data-repack]"), function (btn) {
        btn.addEventListener("click", function () {
          var action = btn.dataset.repack;
          if (action === "close") { $("repack-overlay").hidden = true; return; }
          if (action === "stop") { call("repack_stop"); return; }
          if (action === "start") {
            call("repack_start", repackRequest()).then(function (res) {
              if (!res) return;
              if (res.error) { toast(res.error, true); return; }
              toast("Переименованию: " + res.count);
              renderRepackBody();
            });
          }
        });
      });
  }

  /* ------------------------------------------------------------------ *
   *  Сверка: возможные переезды и дубликаты
   * ------------------------------------------------------------------ */

  function openDedupe() {
    call("duplicates").then(function (data) {
      data = data || { groups: [], count: 0, files: 0 };
      // Разобранные строки показываем только до пересканирования.
      var moves = ((state.scan && state.scan.possible_moves) || [])
        .filter(function (move) {
          return !state.dedupeResolved.has(move.path);
        });
      $("dedupe-body").innerHTML = dedupeHtml(data, moves);
      $("dedupe-overlay").hidden = false;
      bindDedupe(data, moves);
      applyAccess();   // «Разобрать» требует sources: подпись до клика
      renderDedupeNote(state.scan);
    });
  }

  function dedupeHtml(data, moves) {
    var html = "";
    if (moves.length) {
      html += '<div class="field-label">Возможные переезды (' + moves.length + ")</div>" +
        '<div class="field-hint">Файл совпал по хешу с записью, которая ' +
        "указывает на недоступное хранилище: проверить нечем, поэтому я не " +
        "стал гадать. Скажите, что произошло.</div>" +
        '<div class="dedupe-group">' + moves.map(function (move, index) {
          return '<div class="dedupe-row gone">' +
            '<span class="dedupe-title">' + esc(move.title || move.path) + "</span>" +
            '<span class="dedupe-actions">' +
              '<button class="btn" data-move-keep="' + index + '">Переехал</button>' +
              '<button class="link-btn" data-move-copy="' + index + '">Это копия</button>' +
            "</span>" +
            '<span class="dedupe-meta"><span class="path">' + esc(move.path) +
            "</span><span>запись была в: " +
            esc(move.from || "неизвестном месте") + "</span></span>" +
            "</div>";
        }).join("") + "</div>";
    }

    if (data.count) {
      html += '<div class="field-label">Дубликаты (' + data.count +
        " групп, " + data.files + " файлов)</div>" +
        '<div class="field-hint">Оставьте одну копию - остальные будут ' +
        "удалены с диска вместе с их сайдкарами.</div>" +
        '<div class="dedupe-group">' + data.groups.map(function (group) {
          return '<div class="dedupe-row" data-group="' + group.video_id + '">' +
            '<span class="dedupe-title" title="' + esc(group.title) + '">' +
            esc(group.title || group.key) + "</span>" +
            '<span class="dedupe-actions">' +
              '<button class="btn" data-dedupe="' + group.video_id +
              '">Оставить выбранную</button></span>' +
            '<span class="dedupe-meta">' + group.files.map(function (file, index) {
              return "<label><input type=\"radio\" name=\"keep-" + group.video_id +
                "\" value=\"" + file.id + "\"" + (index === 0 ? " checked" : "") +
                '><span class="path">' + esc(file.path) + "</span><span>" +
                humanSize(file.size) +
                (file.storage ? " · " + esc(file.storage) : "") +
                "</span></label>";
            }).join("") + "</span></div>";
        }).join("") + "</div>";
    }

    if (!html) {
      html = '<div class="muted">Копий не найдено: у каждого видео на диске ' +
        "лежит одна копия.</div>";
    }
    return html;
  }

  function bindDedupe(data, moves) {
    var body = $("dedupe-body");

    Array.prototype.forEach.call(
      body.querySelectorAll("[data-move-keep]"), function (btn) {
        btn.addEventListener("click", function () {
          var move = moves[Number(btn.dataset.moveKeep)];
          if (!move) return;
          call("dedupe_resolve", { video_id: move.video_id, keep_path: move.path })
            .then(function (res) {
              if (!res || res.error) { toast(res && res.error, true); return; }
              state.dedupeResolved.add(move.path);
              toast("Оставлена копия: " + res.kept);
              openDedupe();
            });
        });
      });

    Array.prototype.forEach.call(
      body.querySelectorAll("[data-move-copy]"), function (btn) {
        btn.addEventListener("click", function () {
          var row = btn.closest(".dedupe-row");
          var index = Number(btn.dataset.moveCopy);
          var move = moves[index];
          if (move) state.dedupeResolved.add(move.path);
          if (row) row.remove();
          toast("Принято: пара остаётся в разделе «Дубликаты»");
          renderDedupeNote(state.scan);
        });
      });

    Array.prototype.forEach.call(
      body.querySelectorAll("[data-dedupe]"), function (btn) {
        btn.addEventListener("click", function () {
          var row = btn.closest(".dedupe-row");
          var keep = row ? row.querySelector("input:checked") : null;
          if (!keep) { toast("Выберите, какую копию оставить", true); return; }
          var label = keep.closest("label");
          var where = label ? label.querySelector(".path").textContent : "";
          if (!confirm("Удалить остальные копии с диска?\n\nОстанется:\n" + where)) {
            return;
          }
          call("dedupe_resolve", {
            video_id: Number(btn.dataset.dedupe),
            keep_file_id: Number(keep.value)
          }).then(function (res) {
            if (!res || res.error) { toast(res && res.error, true); return; }
            toast("Оставлена копия: " + res.kept +
              (res.errors && res.errors.length ? " (часть не удалилась)" : ""));
            openDedupe();
          });
        });
      });
  }

  function renderTree(tree) {
    if (!tree) return;
    state.tree = tree;   // названия каналов/плейлистов для диалогов
    var current = JSON.stringify(state.scope);
    var html = [];
    var pool = tree.pool || {};
    html.push(item({ type: "pool" }, "📥", "Пул", pool.total, current));

    html.push('<div class="tree-group">Каналы</div>');
    if (!(tree.channels || []).length) {
      html.push('<div class="tree-item muted"><span class="name">нет каналов</span></div>');
    }
    (tree.channels || []).forEach(function (ch) {
      html.push(item({ type: "channel", id: ch.id }, "▶", ch.title || "Без названия",
        ch.total, current, ch.downloaded));
    });

    html.push('<div class="tree-group">Плейлисты</div>');
    if (!(tree.playlists || []).length) {
      html.push('<div class="tree-item muted"><span class="name">нет плейлистов</span></div>');
    }
    (tree.playlists || []).forEach(function (pl) {
      html.push(item({ type: "playlist", id: pl.id }, "☰", pl.title || "Без названия",
        pl.total, current, pl.downloaded));
    });

    html.push('<div class="tree-group">Коллекции ' +
      '<button class="icon-btn" id="tree-collection-add" data-need="sources" ' +
      'title="Новая папка (можно из видео разных площадок)">+</button></div>');
    if (!(tree.collections || []).length) {
      html.push('<div class="tree-item muted"><span class="name">нет коллекций</span></div>');
    }
    (tree.collections || []).forEach(function (c) {
      html.push(item({ type: "collection", id: c.id }, "📁",
        c.name || "Без названия", c.total, current));
    });

    $("tree").innerHTML = html.join("");
    // Счётчики папки в её панели: дерево приходит из poll, поэтому и
    // заголовок col-bar обновляется вместе с ним.
    updateCollectionBar();
    whereIndicator();   // текущая область - второй индикатор «где я»
    applyAccess();      // «+» новой папки подписывается по праву sources

    Array.prototype.forEach.call($("tree").querySelectorAll(".tree-item[data-scope]"),
      function (node) {
        node.addEventListener("click", function () {
          state.scope = JSON.parse(node.dataset.scope);
          state.pages = {};
          updateCollectionBar();
          renderTree(tree);
          renderGrid(true);
          whereIndicator();   // «где я» называет новую область (§1 №25)
        });
      });
    var addBtn = $("tree-collection-add");
    if (addBtn) addBtn.addEventListener("click", function () {
      var name = prompt("Имя новой коллекции:", "");
      if (!name || !name.trim()) return;
      call("collection_create", { name: name.trim() }).then(function (res) {
        if (res && res.error) { toast(res.error, true); return; }
        state.scope = { type: "collection", id: res.id };
        updateCollectionBar();
        renderGrid(true);
      });
    });

    function item(scope, ico, name, total, current, done) {
      var active = JSON.stringify(scope) === current;
      var count = total === undefined || total === null ? "" :
        (done !== undefined && done !== null && done !== total
          ? done + "/" + total : String(total));
      // Текущая область библиотеки читается AT через aria-current
      // (замена №25: «где я» вне строки вкладок тоже).
      return '<div class="tree-item' + (active ? " active" : "") + '"' +
        (active ? ' aria-current="true"' : "") + ' data-scope=\'' +
        JSON.stringify(scope).replace(/'/g, "&apos;") + '\'>' +
        '<span class="ico">' + ico + "</span>" +
        '<span class="name" title="' + esc(name) + '">' + esc(name) + "</span>" +
        '<span class="count">' + count + "</span></div>";
    }
  }

  /* P4/M17: управление папкой - кнопки видны только в её контексте. */
  function updateCollectionBar() {
    var inCollection = state.scope && state.scope.type === "collection";
    ["sel-collect-remove", "sel-collect-rename",
     "sel-collect-delete"].forEach(function (id) {
      var node = $(id);
      if (node) node.hidden = !inCollection;
    });
    // M17: операции над папкой целиком (без мультивыбора) - своя панель.
    var bar = $("col-bar");
    if (bar) bar.hidden = !inCollection;
    if (inCollection) {
      var col = collectionNode(state.scope.id);
      $("col-title").textContent = "Папка «" +
        ((col && col.name) || state.scope.id) + "» · " +
        pluralRows((col && col.total) || 0);
    }
  }

  /* P4: «В коллекцию…» - список папок + создание новой одним диалогом. */
  function collectAdd() {
    var ids = Array.from(state.selected);
    if (!ids.length) { toast("Сначала выделите строки", true); return; }
    call("collections_list").then(function (res) {
      var list = (res && res.ok) ? (res.collections || []) : [];
      var lines = list.map(function (c, i) {
        return (i + 1) + ") " + c.name + " (" + c.total + ")";
      });
      var hint = lines.length
        ? "Существующие папки:\n" + lines.join("\n") +
          "\n\nВведите номер или новое имя:"
        : "Папок пока нет - введите имя новой:";
      var answer = prompt(hint, "");
      if (answer === null || !answer.trim()) return;
      answer = answer.trim();
      var target = null;
      var num = Number(answer);
      if (lines.length && /^[0-9]+$/.test(answer) &&
          num >= 1 && num <= list.length) {
        target = list[num - 1].id;
      }
      var finish = function (cid) {
        call("collection_edit", { id: cid, add: ids }).then(function (r2) {
          if (r2 && r2.error) { toast(r2.error, true); return; }
          toast("Добавлено в папку: " + (r2.added || 0));
          clearSelection();
        });
      };
      if (target) { finish(target); return; }
      call("collection_create", { name: answer }).then(function (r1) {
        if (r1 && r1.error) { toast(r1.error, true); return; }
        finish(r1.id);
      });
    });
  }

  function bindCollections() {
    $("sel-collect").addEventListener("click", collectAdd);
    $("sel-collect-remove").addEventListener("click", function () {
      var ids = Array.from(state.selected);
      if (!ids.length) return;
      call("collection_edit", { id: state.scope.id, remove: ids })
        .then(function (res) {
          if (res && res.error) { toast(res.error, true); return; }
          toast("Убрано из папки: " + (res.removed || 0));
          clearSelection();
        });
    });
    $("sel-collect-rename").addEventListener("click", function () {
      var name = prompt("Новое имя папки:", "");
      if (!name || !name.trim()) return;
      call("collection_rename", { id: state.scope.id, name: name.trim() })
        .then(function (res) {
          if (res && res.error) toast(res.error, true);
        });
    });
    $("sel-collect-delete").addEventListener("click", function () {
      // Разрушительное действие (§3.7): диалог называет N и дефолт - отказ
      // (галка accept), native confirm не показывает ни N, ни откат.
      var col = collectionNode(state.scope.id);
      var n = (col && col.total) || 0;
      legalDialog(
        "Удалить папку «" + ((col && col.name) || state.scope.id) + "»?",
        "Убираются только связи папки (" + pluralRows(n) + "): строки видео и " +
        "файлы на диске НЕ трогаются. Папку можно создать снова - «В коллекцию…»\n" +
        "или «Операции…» вернут связи выбранным строкам.",
        "Подтверждаю: убрать папку (строки и файлы остаются)"
      ).then(function (ok) {
        if (!ok) { toast("Удаление папки отменено", true); return; }
        call("collection_delete", { id: state.scope.id }).then(function () {
          state.scope = { type: "pool" };
          updateCollectionBar();
          renderGrid(true);
        });
      });
    });
  }

  /* ------------------------------------------------------------------ *
   *  Таблица библиотеки (виртуализация): список и плитка с превью
   * ------------------------------------------------------------------ */

  function tileConf() {
    return TILE[state.tileSize] || TILE.medium;
  }

  function tileCols() {
    // Колонок столько, сколько влезло: ширина окна решает, не настройка.
    var cfg = tileConf();
    var width = $("grid-body").clientWidth - 2;   // минус рамка контейнера
    return Math.max(1, Math.floor((width + cfg.gap) / (cfg.w + cfg.gap)));
  }

  function applyViewState() {
    // Кнопки вида/размера и служебные элементы - по текущим настройкам.
    var grid = state.viewMode === "grid";
    $("view-list-btn").classList.toggle("active", !grid);
    $("view-grid-btn").classList.toggle("active", grid);
    $("size-toggle").hidden = !grid;
    $("grid-head").hidden = grid;      // заголовки колонок списку нужны
    Array.prototype.forEach.call(
      document.querySelectorAll("#size-toggle .size-btn"), function (btn) {
        btn.classList.toggle("active", btn.dataset.size === state.tileSize);
      });
  }

  // -- превью: локальные обложки, грузятся по появлению на экране ---------

  var thumbCache = new Map();     // id -> dataURI ("" = нет/не читается)
  var thumbQueue = new Set();     // id, ждущие батча
  var thumbTimer = null;

  function rememberThumb(id, uri) {
    if (thumbCache.has(id)) thumbCache.delete(id);   // LRU: свежие в конец
    thumbCache.set(id, uri);
    if (thumbCache.size > THUMB_CACHE_MAX) {
      thumbCache.delete(thumbCache.keys().next().value);
    }
  }

  function paintCachedThumbs() {
    Array.prototype.forEach.call(
      document.querySelectorAll("#grid-rows img.tile-thumb[data-vid]"),
      function (img) {
        var cached = thumbCache.get(Number(img.dataset.vid));
        if (cached === undefined) return;             // ещё ждём ответа
        if (cached) img.src = cached;
        else img.replaceWith(noThumbNode());
        img.removeAttribute("data-vid");
      });
  }

  function noThumbNode() {
    var div = document.createElement("div");
    div.className = "tile-thumb tile-nothumb";
    div.innerHTML = "<span>нет обложки</span>";
    return div;
  }

  function scheduleThumbLoad() {
    if (thumbTimer) return;
    thumbTimer = setTimeout(function () {
      thumbTimer = null;
      var ids = Array.from(thumbQueue).slice(0, THUMB_BATCH);
      ids.forEach(function (id) { thumbQueue.delete(id); });
      if (!ids.length) return;
      call("get_thumbs", { ids: ids }).then(function (res) {
        var thumbs = (res && res.thumbs) || {};
        Object.keys(thumbs).forEach(function (key) {
          rememberThumb(Number(key), thumbs[key]);
        });
        // Чего не было в ответе (нет файла/битая) - кэшируем пустышкой,
        // чтобы не спрашивать одно и то же на каждом скролле.
        ids.forEach(function (id) {
          if (!(String(id) in thumbs)) rememberThumb(id, "");
        });
        paintCachedThumbs();
      }).catch(function () {
        ids.forEach(function (id) { thumbQueue.delete(id); });
      });
    }, 120);
  }

  function requestThumbsForWindow() {
    // Грузим обложки ровно для окна виртуализации: оно по определению
    // равно видимой области плюс один ряд запаса на быстрый скролл, то
    // есть «появилось на экране». IntersectionObserver здесь не берём:
    // он не отдаёт события в скрытых документах (проверено в превью), а
    // виртуализация и так не рисует невидимого.
    Array.prototype.forEach.call(
      document.querySelectorAll("#grid-rows img.tile-thumb[data-vid]"),
      function (img) {
        var id = Number(img.dataset.vid);
        var cached = thumbCache.get(id);
        if (cached !== undefined) {
          if (cached) img.src = cached;
          else img.replaceWith(noThumbNode());
          img.removeAttribute("data-vid");
          return;
        }
        thumbQueue.add(id);
      });
    if (thumbQueue.size) scheduleThumbLoad();
  }

  /* ------------------------------------------------------------------ *
   *  Хранилища, мультивыбор и стартовый диалог
   * ------------------------------------------------------------------ */

  function activeStorages() {
    return (state.storages || []).filter(function (storage) {
      return storage.status === "active" && storage.enabled;
    });
  }

  function defaultStorageId() {
    var active = activeStorages();
    if (!active.length) return "";
    var chosen = state.settings.default_storage_id;
    if (chosen && active.some(function (s) { return s.id === chosen; })) {
      return chosen;
    }
    // Одно хранилище - сомневаться не о чем; несколько - выбираем первое
    // видимым селектом, пользователь всегда может поменять.
    return active[0].id;
  }

  function storageOptionsHtml(selected) {
    var active = activeStorages();
    if (!active.length) {
      return '<option value="">нет хранилищ - добавьте в настройках</option>';
    }
    if (!selected) selected = defaultStorageId();
    return active.map(function (storage) {
      var label = storage.label + (storage.available ? "" : " (нет носителя)");
      return '<option value="' + storage.id + '"' +
        (storage.id === selected ? " selected" : "") + ">" +
        esc(label) + "</option>";
    }).join("");
  }

  function fillStorageSelects() {
    Array.prototype.forEach.call(
      document.querySelectorAll("[data-storage-select]"), function (el) {
        var preferred = el.id === "sel-storage"
          ? (state.selStorage || defaultStorageId())
          : (el.dataset.prefer || defaultStorageId());
        var current = el.value || preferred;
        el.innerHTML = storageOptionsHtml(current);
        if (current && !el.value) el.value = current;
      });
  }

  function renderStorages(list) {
    state.storages = list || [];
    fillStorageSelects();
    updateWizard();
    // Виджет в настройках рисуется из этого списка - перерисовываем,
    // если карточка открыта (иначе кнопки останутся на старых данных).
    if (state.tab === "settings") renderSettings();
  }

  function renderSelBar() {
    var count = state.selected.size;
    $("sel-bar").hidden = count === 0;
    $("sel-count").textContent = "Выбрано: " + count;
    fillStorageSelects();
  }

  function toggleSelected(id, on, node) {
    if (on) state.selected.add(id);
    else state.selected.delete(id);
    if (node) {
      node.classList.toggle("picked", on);
      // Состояние выбора читается AT: тон и полоса - для глаз, aria - для AT.
      node.setAttribute("aria-selected", on ? "true" : "false");
    }
    renderSelBar();
  }

  function clearSelection() {
    state.selected.clear();
    var all = $("sel-all");
    if (all) all.checked = false;
    renderSelBar();
    paintGrid();
  }

  function updateWizard() {
    // Первый запуск (и пока хранилищ нет): спрашиваем, где хранить.
    var need = (state.storages || []).length === 0 && !state.wizardDismissed;
    $("storage-overlay").hidden = !need;
    // Проводник папки - нативная цель сервера (§8): на клиенте вместо
    // «Выбрать папку…» поле пути и кнопка «Добавить папку».
    var pick = $("wizard-pick");
    if (pick) pick.hidden = httpMode();
    var clientRow = $("wizard-client");
    if (clientRow) clientRow.hidden = !httpMode();
    // Закрыли диалог хранилища - следом идёт предложение ffmpeg.
    updateFfmpegOffer();
    applyAccess();
  }

  /* ------------------------------------------------------------------ *
   *  Колонки списка: конфиг, скрытие, сортировка кликом по заголовку
   * ------------------------------------------------------------------ */

  // w: [широкий экран, узкий (<900px)]; sortable - ключ сортировки в бэке;
  // setting - настройка, выключающая колонку. У основных колонок (Статус,
  // Название, Канал, Время, Дата) её нет: их не скрыть.
  var LIST_COLS = [
    { key: "check", label: "", w: [26, 26] },
    { key: "status", label: "Статус", w: [116, 104], sortable: "status" },
    { key: "media", label: "Тип", w: [70, 58], sortable: "media_kind",
      setting: "col_media" },
    { key: "title", label: "Название",
      w: ["minmax(180px, 1fr)", "minmax(140px, 1fr)"], sortable: "title" },
    { key: "channel", label: "Канал", w: [190, 130], sortable: "channel" },
    { key: "duration", label: "Время", w: [72, 64], sortable: "duration" },
    { key: "date", label: "Дата", w: [100, 88], sortable: "date" },
    { key: "size", label: "Размер", w: [92, 78], sortable: "size",
      setting: "col_size" },
    { key: "views", label: "Просмотры", w: [86, 74],
      sortable: "views", setting: "col_views" },
    { key: "likes", label: "Лайки", w: [70, 62],
      sortable: "likes", setting: "col_likes" },
    { key: "comments", label: "Комменты", w: [74, 64],
      sortable: "comments", setting: "col_comments" },
    { key: "tags", label: "Теги", w: [160, 110],
      sortable: "tag", setting: "col_tags" },
    { key: "sync", label: "Синк", w: [92, 76],
      sortable: "sync", setting: "col_sync" }
  ];

  function colVisible(col) {
    return !col.setting || state.settings[col.setting] !== false;
  }

  function visibleCols() {
    return LIST_COLS.filter(colVisible);
  }

  function applyListColumns() {
    // Один источник правды для ширины колонок: скрытые (настройки col_*)
    // и узкий экран - одна CSS-переменная на панель, строки наследуют.
    // Числа обязаны получить единицу: «26» в grid-template-columns -
    // невалидная длина, и вся сетка целиком падает в none (одна колонка,
    // ячейки друг на друге).
    var narrow = window.matchMedia("(max-width: 900px)").matches;
    var cols = visibleCols();
    var total = 0;
    var spec = cols.map(function (col) {
      var w = col.w[narrow ? 1 : 0];
      if (typeof w === "number") {
        total += w;
        return w + "px";
      }
      var m = /minmax\((\d+)px/.exec(w);
      total += m ? Number(m[1]) : 180;
      return w;
    });
    var panel = document.getElementById("panel-library");
    if (!panel) return;
    panel.style.setProperty("--list-cols", spec.join(" "));
    // Ширина контейнера строк: сумма треков + gap + горизонтальный padding.
    // Без неё строки (position:absolute, right:0) жёстко равны ширине
    // вьюпорта, и колонки, не поместившиеся, обрезаются молча - вместо
    // честного горизонтального скролла.
    total += 8 * Math.max(0, cols.length - 1) + 16;
    panel.style.setProperty("--list-w", total + "px");
  }

  function renderGridHead() {
    var head = $("grid-head");
    if (!head) return;
    var sort = state.sort || { col: "", dir: "desc" };
    head.innerHTML = visibleCols().map(function (col) {
      if (col.key === "check") {
        return '<span class="c-check" role="columnheader"><input type="checkbox" id="sel-all" ' +
          'title="Выбрать всё на странице" aria-label="Выбрать всё"></span>';
      }
      var active = col.sortable && sort.col === col.sortable;
      var ind = active ? (sort.dir === "asc" ? " ▲" : " ▼") : "";
      // role="columnheader": aria-sort на самой ячейке-заголовке (§5.5),
      // не на вложенной кнопке - AT читает состояние сортировки колонки.
      return '<span class="c-' + col.key + '" role="columnheader"' +
        (col.sortable
          ? ' data-col="' + col.sortable + '" tabindex="0"' +
            (active ? ' aria-sort="' + (sort.dir === "asc" ? "ascending" : "descending") + '"' : "")
          : "") +
        ' title="' + esc(col.label) + '">' + esc(col.label) + ind + "</span>";
    }).join("");
    // Шапка пересобирается - чекбоксу «выбрать всё» нужна свежая связь
    // с флагом выделения (обработчик висит делегированием, см. bindMain).
    var all = $("sel-all");
    if (all) all.checked = false;
  }

  function toggleSort(col) {
    // Тогл: та же колонка - разворот направления, новая - по убыванию.
    var same = state.sort.col === col;
    var dir = (same && state.sort.dir === "desc") ? "asc" : "desc";
    state.sort = { col: col, dir: dir };
    renderGridHead();
    renderGrid(true);        // страницы под новым порядком не имеют смысла
    // Выбор живёт в настройках: переживает перезапуск.
    call("save_setting", { key: "sort_col", value: col });
    call("save_setting", { key: "sort_dir", value: dir }).then(function (res) {
      if (res && res.settings) {
        state.settings = res.settings;
        state.rev = res.settings_rev;
      }
    });
  }

  function syncSortAndCols() {
    // Настройки -> состояние списка: сортировка и состав колонок.
    var col = state.settings.sort_col || "";
    var dir = state.settings.sort_dir === "asc" ? "asc" : "desc";
    var sortChanged = (state.sort.col !== col) || (state.sort.dir !== dir);
    if (sortChanged) state.sort = { col: col, dir: dir };
    renderGridHead();
    applyListColumns();
    return sortChanged;
  }

  function renderGrid(reset) {
    if (reset) {
      state.pages = {};
      state.total = 0;
      $("grid-body").scrollTop = 0;
      $("grid-rows").style.transform = "translateY(0)";
      // Смена контекста (фильтр/канал/поиск) сбрасывает выделение:
      // id из другого набора в очереди ничего не значат.
      state.selected.clear();
      renderSelBar();
    }
    loadPage(0);
  }

  function ensureRange(from, to, done) {
    var first = Math.max(0, Math.floor(from / PAGE));
    var last = Math.floor(Math.max(0, to - 1) / PAGE);
    var missing = [];
    for (var i = first; i <= last; i++) if (!state.pages[i]) missing.push(i);
    if (!missing.length) { done(); return; }
    Promise.all(missing.map(function (page) {
      return call("list_videos", {
        scope: state.scope, status: state.status, query: state.query,
        rating_min: state.ratingMin || null,
        order: state.sort && state.sort.col
          ? { col: state.sort.col, dir: state.sort.dir } : null,
        tag: state.tag || "",
        exclude_adult: true,      // P2: взрослое - только на своей вкладке
        media_kind: state.media || "",   // E0: «только аудио/видео» из toolbar
        offset: page * PAGE, limit: PAGE
      }).then(function (res) {
        if (res) {
          state.pages[page] = res.rows || [];
          state.total = res.total || 0;
        }
        return res;
      });
    })).then(function () { done(); }).catch(function () { done(); });
  }

  function loadPage(page) {
    if (state.pages[page]) { paintGrid(); return; }
    ensureRange(page * PAGE, page * PAGE + PAGE, paintGrid);
  }

  function paintGrid() {
    var body = $("grid-body");
    var rows = $("grid-rows");
    var total = state.total;
    var grid = state.viewMode === "grid";
    var cfg = tileConf();
    var cols = grid ? tileCols() : 1;
    var rowH = grid ? cfg.row : rowHeight();
    var lineCount = grid ? Math.ceil(total / cols) : total;
    rows.classList.toggle("tiles", grid);
    $("grid-spacer").style.height = (lineCount * rowH) + "px";
    $("list-total").textContent = total
      ? total + " " + plural(total, ["запись", "записи", "записей"]) : "";

    var empty = $("grid-empty");
    if (!total) {
      empty.hidden = false;
      empty.innerHTML = hasLibrary()
        ? "Ничего не найдено.<br><span class=\"muted\">Измените фильтр или запрос.</span>"
        : "Библиотека пуста.<br><span class=\"muted\">Укажите папки в настройках и нажмите «Переиндексировать».</span>";
      rows.innerHTML = "";
      return;
    }
    empty.hidden = true;

    // Окно видимого с запасом: в списке - строки, в плитке - ряды плиток.
    var overscan = grid ? 1 : 4;
    var start = Math.max(0, Math.floor(body.scrollTop / rowH) - overscan);
    var end = Math.min(lineCount,
      Math.ceil((body.scrollTop + body.clientHeight) / rowH) + overscan);
    var firstItem = start * cols;
    var lastItem = Math.min(total, end * cols);
    ensureRange(firstItem, lastItem, function () {
      var html = [];
      var index;
      // Перерисовка окна заменяет ряды целиком: если фокус был на строке,
      // её индекс нужно вернуть после замены - иначе клавиатурный обход
      // (§5.3) обрывается на каждом скролле.
      var act = document.activeElement;
      var keep = act && rows.contains(act) && act.dataset.i !== undefined
        ? Number(act.dataset.i) : null;
      if (grid) {
        // Колонки фиксированной ширины из настройки (М/С/К), а не 1fr:
        // плитка должна быть ровно cfg.w, иначе смена размера ничего не
        // меняет визуально. minmax(0, Wpx) - на узком окне колонка
        // сжимается, не вылезая за край.
        rows.style.gridTemplateColumns = "repeat(" + cols + ", minmax(0, " +
          cfg.w + "px))";
        rows.style.gap = cfg.gap + "px";
        for (index = firstItem; index < lastItem; index++) {
          var tile = rowAt(index);
          if (tile) html.push(tileHtml(tile, index));
        }
      } else {
        for (index = start; index < end; index++) {
          var row = rowAt(index);
          if (row) html.push(rowHtml(row, index));
        }
      }
      rows.style.transform = "translateY(" + (start * rowH) + "px)";
      rows.innerHTML = html.join("");
      bindGridItems();
      applyAccess();   // плитка/строки перерисованы: право watch подписывается заново
      if (keep !== null) {
        var back = rows.querySelector('.row[data-i="' + keep + '"]');
        if (back) back.focus();   // фокус того же ряда переживает перерисовку
      }
      if (grid) requestThumbsForWindow();
    });
  }

  function bindGridItems() {
    // Один биндинг на список и плитку: одиночный клик - карточка, двойной -
    // воспроизведение. Задержка нужна, чтобы отличить одно нажатие от двух.
    Array.prototype.forEach.call(
      document.querySelectorAll("#grid-rows .row, #grid-rows .tile"),
      function (node) {
        var timer = null;
        node.addEventListener("click", function (event) {
          if (event.target.closest(".row-check, [data-play]")) return;
          if (timer) { clearTimeout(timer); timer = null; return; }  // ждём второго
          timer = setTimeout(function () {
            timer = null;
            openDetail(Number(node.dataset.id));
          }, 240);
        });
        node.addEventListener("dblclick", function (event) {
          if (event.target.closest(".row-check")) return;
          if (timer) { clearTimeout(timer); timer = null; }
          playVideo(Number(node.dataset.id));
        });
        // Чекбокс переключает выделение и НЕ открывает карточку.
        var box = node.querySelector(".row-check");
        if (box) {
          box.addEventListener("click", function (event) {
            event.stopPropagation();
            toggleSelected(Number(box.dataset.id), box.checked, node);
          });
        }
        var play = node.querySelector("[data-play]");
        if (play) {
          play.addEventListener("click", function (event) {
            event.stopPropagation();
            playVideo(Number(play.dataset.play));
          });
        }
      });
  }

  function playVideo(id) {
    if (httpMode()) {
      // Право на байты (`watch`) решает сервер: без него плеер получил бы
      // 403 на /media и /hls, поэтому цель подписывается до перехода
      // («не выдан скоуп watch»), а не молча открывается (§4, §8).
      var blocked = routeReason("media") || routeReason("hls");
      if (blocked) { toast(blocked, true); return; }
      // Клиент не имеет файлов на диске: воспроизведение - страница сервера
      // /watch/<id> (байты по HTTPS, плеер браузера, HLS при надобности).
      // Системный плеер (open_file) остаётся нативной целью окна.
      location.href = httpBaseUrl() + "/watch/" + id;
      return;
    }
    // Системный плеер по умолчанию: файл открывает Windows, не окно.
    call("open_file", { id: id }).then(function (res) {
      if (res && res.error) toast(res.error, true);
    });
  }

  function rowAt(index) {
    var page = Math.floor(index / PAGE);
    var list = state.pages[page];
    if (!list) return null;
    return list[index - page * PAGE] || null;
  }

  function rowHtml(row, index) {
    var picked = state.selected.has(row.id);
    // Рейтинг - значок рядом с названием: видно, что размечено, не открывая
    // карточку; полные пометки живут там же.
    var stars = starBadge(row);
    var watched = watchBadge(row);
    var cells = {
      check: '<span class="c-check" role="gridcell"><input type="checkbox" class="row-check" data-id="' +
        row.id + '"' + (picked ? " checked" : "") +
        ' aria-label="Выбрать строку"></span>',
      status: '<span class="cell status" role="gridcell" data-s="' + esc(row.status) + '">' +
        esc(row.status_label || statusLabel(row.status)) + "</span>",
      // E0: тип дорожки из строки выборки (media_label от бэка); фолбэк
      // для моков и старых выборок - по media_kind.
      media: '<span class="cell c-media" role="gridcell">' +
        esc(row.media_label || (row.media_kind === "audio" ? "аудио" : "видео")) +
        "</span>",
      title: '<span class="cell c-title" role="gridcell" title="' + esc(row.title) + '">' +
        esc(row.title || "—") + stars + watched + "</span>",
      channel: '<span class="cell c-channel" role="gridcell" title="' + esc(row.channel) + '">' +
        esc(row.channel || "—") + "</span>",
      duration: '<span class="cell c-dur" role="gridcell">' + humanDuration(row.duration_s) + "</span>",
      date: '<span class="cell c-date" role="gridcell">' + shortDate(row.uploaded_at) + "</span>",
      size: '<span class="cell c-size" role="gridcell">' +
        (row.size ? humanSize(row.size) : "—") + "</span>",
      // Счётчики площадки «на момент синка»: прочерк честнее пустого нуля.
      views: '<span class="cell c-views" role="gridcell">' + bigCount(row.view_count) + "</span>",
      likes: '<span class="cell c-likes" role="gridcell">' + bigCount(row.like_count) + "</span>",
      comments: '<span class="cell c-comments" role="gridcell">' + bigCount(row.comment_count) + "</span>",
      sync: '<span class="cell c-sync" role="gridcell">' + shortDate(row.synced_at) + "</span>",
      // Теги ПЛОЩАДКИ (PH4): жанры строки; локальные пометки - в карточке.
      tags: '<span class="cell c-tags" role="gridcell" title="' +
        esc((row.platform_tags || []).join(", ")) + '">' +
        esc((row.platform_tags || []).slice(0, 3).join(", ") ||
            ((row.platform_tags || []).length ? "…" : "—")) + "</span>"
    };
    // Состав строк должен совпадать со шапкой: скрытая колонка не
    // рисуется ни там, ни здесь, и сетка не рассыпается.
    // role="row" + tabindex="-1": строки обходятся стрелками (§5.3),
    // контейнер остаётся единственной точкой Tab; aria-posinset/setsize
    // держат размер списка даже при виртуализации (§5.5).
    return '<div class="row' + (picked ? " picked" : "") + '" data-id="' +
      row.id + '" data-i="' + index + '" role="row" tabindex="-1"' +
      ' aria-selected="' + (picked ? "true" : "false") + '"' +
      ' aria-posinset="' + (index + 1) + '" aria-setsize="' + state.total + '">' +
      visibleCols().map(function (col) { return cells[col.key] || ""; }).join("") +
      "</div>";
  }

  function bigCount(value) {
    if (value === null || value === undefined || value === "") return "—";
    return Number(value).toLocaleString("ru-RU");
  }

  function starBadge(row) {
    return row.user_rating
      ? '<span class="star-badge" title="рейтинг ' + row.user_rating +
        '">★' + row.user_rating + "</span>"
      : "";
  }

  function watchBadge(row) {
    return row.watched_at
      ? '<span class="star-badge" title="просмотрено" style="color:var(--ok)">✓</span>'
      : "";
  }

  function tileHtml(row, index) {
    // Плитка: обложка 16:9 (грузится лениво, см. observeThumbs), честная
    // заглушка, если обложки нет, и те же пометки, что в списке.
    var picked = state.selected.has(row.id);
    var thumb = row.has_thumb
      ? '<img class="tile-thumb" data-vid="' + row.id + '" alt="" ' +
        'draggable="false">'
      : '<div class="tile-thumb tile-nothumb"><span>нет обложки</span></div>';
    return '<div class="tile' + (picked ? " picked" : "") + '" data-id="' +
      row.id + '" data-i="' + index + '">' +
      '<span class="c-check tile-check-wrap"><input type="checkbox" ' +
        'class="row-check tile-check" data-id="' + row.id + '"' +
        (picked ? " checked" : "") + ' aria-label="Выбрать плитку"></span>' +
      thumb +
      '<button class="tile-play" data-play="' + row.id +
        '" data-need="watch" title="Открыть в плеере" aria-label="Открыть в плеере">▶</button>' +
      '<span class="tile-badges">' +
        '<span class="status status-dot" data-s="' + esc(row.status) +
        '" title="' + esc(row.status_label || statusLabel(row.status)) +
        '"></span>' + starBadge(row) + watchBadge(row) + "</span>" +
      '<div class="tile-title" title="' + esc(row.title) + '">' +
        esc(row.title || "—") + "</div>" +
      '<div class="tile-sub" title="' + esc(row.channel) + '">' +
        esc(row.channel || "") +
        (row.duration_s ? " · " + humanDuration(row.duration_s) : "") +
        // E0: метка типа для аудио-плитки (обложка из тега уже показана).
        (row.media_kind === "audio" ? " · аудио" : "") +
      "</div>" +
      "</div>";
  }

  function hasLibrary() {
    return !!(state.settings && state.settings.library_roots &&
              state.settings.library_roots.length);
  }

  /* ------------------------------------------------------------------ *
   *  Карточка видео
   * ------------------------------------------------------------------ */

  function openDetail(id) {
    call("get_video", id).then(function (data) {
      if (!data) return;
      state.detailId = data.id;
      $("detail-title").textContent = data.title || "Без названия";
      var kv = [];
      var add = function (label, value) {
        if (value === null || value === undefined || value === "") return;
        kv.push("<dt>" + esc(label) + "</dt><dd>" + esc(value) + "</dd>");
      };
      add("Статус", data.status_label || statusLabel(data.status));
      // E0: тип дорожки - из строки (media_kind миграции v12).
      add("Тип", data.media_kind === "audio" ? "аудио" : "видео");
      add("Ключ", data.key);
      add("Канал", data.channel);
      add("Опубликовано", shortDate(data.uploaded_at));
      add("Длительность", data.duration_s ? humanDuration(data.duration_s) : "");
      add("Просмотров", data.view_count === null ? "" : Number(data.view_count).toLocaleString("ru-RU"));
      add("Лайков", data.like_count === null || data.like_count === undefined
        ? "" : Number(data.like_count).toLocaleString("ru-RU"));
      add("Комментариев", data.comment_count === null || data.comment_count === undefined
        ? "" : Number(data.comment_count).toLocaleString("ru-RU"));
      add("Синк данных", shortTime(data.synced_at));
      // Mesh: состояние запроса для ЭТОЙ строки (если он идёт/был).
      if (state.mesh && state.mesh.video_id === data.id) {
        add("Mesh", state.mesh.running ? "идёт запрос к участникам…"
                                       : (state.mesh.summary || ""));
      }
      // Mesh-копия: провенанс из files[].format_json (подпись происхождения).
      // Ровно то, что видел человек, пока файл стоял: уровень приёма,
      // подтверждения, дата синка узла - и пометка о репутации носителя.
      var meshInfo = meshFileInfo(data);
      if (meshInfo) {
        var m = meshInfo.meta;
        var prov = m.level || "mesh-копия";
        if (m.consensus) prov += ", подтверждений " + m.consensus;
        if (m.peer_synced_at) prov += ", синк узла " + shortTime(m.peer_synced_at);
        if (m.peer_offenses) {
          prov += " ⚠ носитель уже приносил несовпадения: " + m.peer_offenses;
        }
        add("Провенанс mesh", prov);
      }
      // E0: метки АУДИО-файла из files.format_json (читаются из самого
      // файла, не площадки). Ничего не выдумываем: без ffprobe - честная
      // «не получена» с причиной; без обложки в теге - тоже «не получена».
      var audioInfo = audioFileInfo(data);
      if (audioInfo) {
        var a = audioInfo.meta;
        add("Длительность файла",
          a.duration_s ? humanDuration(a.duration_s) : "не получена");
        if (a.probe !== "ffprobe") {
          add("Метки файла", a.probe_note || "не получены");
        } else {
          if (a.bitrate_bps) {
            add("Битрейт", Math.round(a.bitrate_bps / 1000) + " кбит/с");
          }
          if (a.sample_rate_hz) {
            add("Частота", (Math.round(a.sample_rate_hz / 100) / 10) + " кГц");
          }
          if (a.channels) add("Каналы", String(a.channels));
          if (a.codec) add("Кодекс", a.codec);
        }
        if (a.artist) add("Исполнитель", a.artist);
        if (a.album) add("Альбом", a.album);
        if (a.genre) add("Жанр", a.genre);
        if (a.date) add("Дата релиза", a.date);
        if (a.track) add("Номер трека", a.track);
        if (a.tags_scheme) add("Тег читан из", a.tags_scheme);
        var coverFile = (data.files || []).filter(function (f) {
          return f.kind === "thumbnail" && !f.missing;
        })[0];
        add("Обложка", coverFile
          ? "из тега файла"
          : "не получена (в теге файла её нет)");
      }
      add("Происхождение", data.origin);
      add("URL", data.webpage_url);
      add("Первый раз замечено", shortTime(data.first_seen_at));
      add("Скачано", shortTime(data.downloaded_at));
      add("Обновлено", shortTime(data.updated_at));
      add("Плейлисты", (data.playlists || []).map(function (p) {
        return p.title + (p.removed_at ? " (убран)" : " #" + p.position);
      }).join(", "));
      add("Файлы", (data.files || []).map(function (f) {
        return f.kind + ": " + f.path + (f.missing ? " [пропал]" : "");
      }).join("\n"));

      var html = '<dl class="kv">' + kv.join("") + "</dl>";

      // Действия по статусу: качаем только то, чего нет; скачанное -
      // открываем там, где оно лежит.
      var actions = [];
      if (["known", "failed", "missing", "detached"].indexOf(data.status) >= 0) {
        // Выбор хранилища - здесь же: фоновая очередь спрашивать не может.
        actions.push('<select class="detail-storage" data-storage-select ' +
          'data-prefer="' + esc(defaultStorageId()) + '" aria-label="Хранилище">' +
          storageOptionsHtml(defaultStorageId()) + "</select>");
        actions.push('<button class="btn primary" data-need="queue" data-detail="download">Скачать</button>');
      }
      if (data.status === "queued" || data.status === "downloading") {
        actions.push('<button class="btn" data-need="queue" data-detail="queue">К очереди</button>');
      }
      // «Открыть» опирается на наличие файла, а не только на статус:
      // у архивного («удалено на площадке») локальная копия цела и её
      // можно смотреть.
      if (data.status === "downloaded" || data.status === "unavailable") {
        var localFile = (data.files || []).filter(function (f) {
          return f.kind === "video" && !f.missing;
        })[0];
        if (localFile) {
          // Плеер клиента требует право `watch` (байты /media и /hls),
          // проводник папки - нативная цель сервера (§8).
          actions.push('<button class="btn primary" data-need="watch" data-detail="play">' +
            "Открыть</button>");
          actions.push('<button class="btn" data-native="open_folder" data-detail="folder">Открыть папку</button>');
        }
      }
      // Mesh: запрос файлу у участников - путь восстановления, когда
      // площадка не отдаёт (удалено/приватное/без входа) или файл потерян.
      if (state.settings.mesh_enabled &&
          ["known", "failed", "missing", "detached",
           "unavailable"].indexOf(data.status) >= 0) {
        if (state.mesh && state.mesh.running) {
          actions.push('<button class="btn" data-need="mesh" data-detail="mesh-stop">' +
            "Остановить запрос</button>");
        } else {
          actions.push('<button class="btn" data-need="mesh" data-detail="mesh">' +
            "Запросить у участников</button>");
        }
      }
      // «Файл оказался не тем»: отзыв mesh-копии - стоп-лист + удаление.
      // Кнопка только у скачанной mesh-копии: у файла с площадки отзывать
      // нечего (там своя история).
      if (data.status === "downloaded" && meshInfo && !meshInfo.file.missing) {
        actions.push('<button class="btn ghost" data-need="mesh" data-detail="reject" ' +
          'title="Файл получен от участника и оказался не тем: хеш уйдёт ' +
          'в стоп-лист, файл удалится">Файл оказался не тем?</button>');
      }
      if (data.webpage_url) {
        actions.push('<button class="btn ghost" data-native="open_url" data-detail="source">Открыть на площадке</button>');
      }
      if (actions.length) {
        html = '<div class="card-actions detail-actions">' +
          actions.join("") + "</div>" + html;
      }

      var raw = data.raw && Object.keys(data.raw).length
        ? '<div class="muted">raw_json (полные метаданные площадки)</div>' +
          '<pre class="json">' + esc(JSON.stringify(data.raw, null, 1)) + "</pre>"
        : '<div class="muted">raw_json пока пуст: карточка заполнится после ' +
          "синхронизации или загрузки.</div>";
      $("detail-body").innerHTML = detailThumbHtml(data) + html +
        detailMarksHtml(data) + raw;
      $("detail-overlay").hidden = false;
      bindDetail(data);
      applyAccess();   // карточка открыта: недоступные цели подписаны сразу
    });
  }

  function detailThumbHtml(data) {
    return '<div class="detail-thumb" id="detail-thumb">' +
      '<div class="muted">обложка…</div></div>';
  }

  function meshFileInfo(data) {
    // Файл-копия из mesh: провенанс лежит в files[].format_json (строка).
    var found = null;
    (data.files || []).forEach(function (f) {
      if (found || f.kind !== "video" || !f.format_json) return;
      try {
        var meta = JSON.parse(f.format_json);
        if (meta && meta.source === "mesh") {
          found = { file: f, meta: meta };
        }
      } catch (e) { /* чужой формат - не наш случай */ }
    });
    return found;
  }

  function audioFileInfo(data) {
    // E0: метки аудио-файла в files[].format_json (media="audio" - ключ
    // модуля app.audio). Тот же путь, что meshFileInfo: формат читаем
    // только свой, чужой JSON молча пропускаем.
    var found = null;
    (data.files || []).forEach(function (f) {
      if (found || f.kind !== "video" || !f.format_json) return;
      try {
        var meta = JSON.parse(f.format_json);
        if (meta && meta.media === "audio") {
          found = { file: f, meta: meta };
        }
      } catch (e) { /* чужой формат - не наш случай */ }
    });
    return found;
  }

  function starButtons(value) {
    var html = "";
    for (var i = 1; i <= 5; i++) {
      html += '<button type="button" class="star' + (i <= value ? " on" : "") +
        '" data-star="' + i + '" title="' + i + '">★</button>';
    }
    return html;
  }

  function detailMarksHtml(data) {
    var rating = Number(data.user_rating || 0);
    return '<div class="detail-edit">' +
      '<div class="detail-tools"><span>Рейтинг</span>' +
      '<span class="stars" data-stars data-touched="" data-value="' + rating +
        '">' + starButtons(rating) + "</span>" +
      '<span class="muted">повторный клик по звезде снимает оценку</span></div>' +
      '<div class="detail-tools">' +
      '<label class="check"><input type="checkbox" id="detail-watched"' +
        (data.watched_at ? " checked" : "") +
        "><span>просмотрено</span></label></div>" +
      '<label>Теги (через запятую)<input type="text" id="detail-tags" ' +
        'value="' + esc(data.user_tags || "") +
        '" placeholder="живое, избранное"></label>' +
      '<label>Заметка<textarea id="detail-notes" rows="2">' +
        esc(data.notes || "") + "</textarea></label>" +
      '<div class="card-actions"><button class="btn primary" ' +
        'data-need="mark" data-detail="save-marks">Сохранить пометки</button></div>' +
      "</div>";
  }

  function bindStars(root, onPick) {
    if (!root) return;
    Array.prototype.forEach.call(root.querySelectorAll(".star"),
      function (btn) {
        btn.addEventListener("click", function () {
          var value = Number(root.dataset.value || 0);
          var picked = Number(btn.dataset.star);
          // Повторный клик по той же звезде снимает оценку.
          value = (value === picked) ? 0 : picked;
          root.dataset.value = value;
          root.dataset.touched = "1";
          Array.prototype.forEach.call(root.querySelectorAll(".star"),
            function (star) {
              star.classList.toggle("on", Number(star.dataset.star) <= value);
            });
          if (onPick) onPick(value);
        });
      });
  }

  function loadThumb() {
    // Обложка отдаётся data-URI из локального файла: так не летит ни один
    // сетевой запрос на площадку ради картинки.
    var box = document.getElementById("detail-thumb");
    if (!box) return;
    var id = box.dataset.vid;
    call("get_thumb", { id: Number(id) }).then(function (res) {
      if (res && res.ok) {
        box.innerHTML = '<img src="' + res.data + '" alt="обложка">';
      } else {
        box.innerHTML = '<div class="muted">' +
          esc((res && res.reason) || "обложки нет") + "</div>";
      }
    });
  }

  function detailFields() {
    var fields = {};
    var stars = document.querySelector("#detail-body [data-stars]");
    if (stars && stars.dataset.touched) {
      fields.user_rating = Number(stars.dataset.value || 0);
    }
    var watched = document.getElementById("detail-watched");
    if (watched && watched.dataset.touched) fields.watched = watched.checked;
    var tags = document.getElementById("detail-tags");
    if (tags && tags.value.trim()) fields.user_tags = tags.value;
    var notes = document.getElementById("detail-notes");
    if (notes && notes.value.trim()) fields.notes = notes.value;
    return fields;
  }

  function bindDetail(data) {
    var thumb = document.getElementById("detail-thumb");
    if (thumb) thumb.dataset.vid = data.id;
    bindStars(document.querySelector("#detail-body [data-stars]"));
    var watched = document.getElementById("detail-watched");
    if (watched) {
      watched.addEventListener("change", function () {
        watched.dataset.touched = "1";
      });
    }
    loadThumb();

    Array.prototype.forEach.call(
      document.querySelectorAll("#detail-body [data-detail]"), function (btn) {
        btn.addEventListener("click", function () {
          var action = btn.dataset.detail;
          if (action === "save-marks") {
            var fields = detailFields();
            if (!Object.keys(fields).length) {
              toast("Ничего не изменено", true);
              return;
            }
            call("save_fields", { ids: [data.id], fields: fields })
              .then(function (res) {
                if (!res || res.error) { toast(res && res.error, true); return; }
                toast("Пометки сохранены");
                openDetail(data.id);      // перечитать: строки в списке обновятся
                renderGrid();
              });
            return;
          }
          if (action === "download") {
            var pick = document.querySelector(
              "#detail-body [data-storage-select]");
            var storageId = pick ? pick.value : defaultStorageId();
            call("enqueue", { ids: [data.id], storage_id: storageId })
              .then(function (res) {
                if (res && res.error) { toast(res.error, true); return; }
                toast("В очередь поставлено: " + (res ? res.queued : 0));
                $("detail-overlay").hidden = true;
                switchTab("queue");
              });
          } else if (action === "queue") {
            $("detail-overlay").hidden = true;
            switchTab("queue");
          } else if (action === "folder") {
            // Проводник открывается с выделенным самим файлом - так видно,
            // что именно лежит на диске.
            call("open_folder", { id: data.id }).then(function (res) {
              if (res && res.error) toast(res.error, true);
            });
          } else if (action === "play") {
            playVideo(data.id);
          } else if (action === "mesh") {
            call("mesh_fetch_video", { id: data.id }).then(function (res) {
              if (!res) return;
              if (res.error) { toast(res.error, true); return; }
              toast("Запрос к участникам запущен");
              openDetail(data.id);      // кнопка сменится на «Остановить»
            });
          } else if (action === "mesh-stop") {
            call("mesh_fetch_stop");
          } else if (action === "reject") {
            var meshCopy = meshFileInfo(data);
            if (!meshCopy) {
              toast("Это не mesh-копия - отзывать нечего", true);
              return;
            }
            // Разрушительное действие карточки (§3.8, тот же механизм, что у
            // правил и 18+): диалог называет файл и дефолт - отказ. Native
            // confirm не показывает, какой именно файл сгинет с диска.
            legalDialog(
              "Отозвать mesh-копию?",
              "Отозвать этот файл?\n\n" +
              "• его хеш уйдёт в стоп-лист - манифесты с ним программа " +
              "больше не примет;\n" +
              "• сам файл удаляется с диска;\n" +
              "• строка станет «упавшей» - «Повторить» пойдёт с площадки.\n\n" +
              "Файл: " + ((meshCopy.file && meshCopy.file.path) || data.title || ""),
              "Подтверждаю: отозвать файл (хеш в стоп-лист, файл удалится с диска)"
            ).then(function (ok) {
              if (!ok) { toast("Отзыв файла отменён", true); return; }
              call("mesh_reject", { id: data.id }).then(function (res) {
                if (!res) return;
                if (res.error) { toast(res.error, true); return; }
                toast(res.removed
                  ? "Отозвано: хеш в стоп-листе, файл удалён"
                  : "Отозвано, но файл удалить не удалось (см. журнал)");
                openDetail(data.id);
                renderGrid();
              });
            });
          } else if (action === "source" && data.webpage_url) {
            call("open_url", data.webpage_url);
          }
        });
      });
  }

  /* ------------------------------------------------------------------ *
   *  Вкладки: синхронизация, очередь, настройки
   * ------------------------------------------------------------------ */

  function renderSources(list) {
    var body = $("sources-body");
    if (!list) return;
    $("sources-empty").hidden = list.length > 0;
    body.innerHTML = list.map(function (src) {
      return "<tr>" +
        "<td>" + esc(src.title || src.remote_id) + "</td>" +
        "<td>" + esc(src.kind_label) + "</td>" +
        "<td>" + modeLabel(src.sync_mode) + "</td>" +
        // Назначение источника: куда уйдут «Полная» и будущие синки; аккаунт -
        // чьи куки уходят в синк/загрузку этого источника.
        '<td class="muted">' + esc(src.storage_label || "по умолчанию") +
        (src.account_label
          ? '<div class="muted">аккаунт: ' + esc(src.account_label) + "</div>"
          : "") + "</td>" +
        '<td class="num">' + (src.total || 0) + "</td>" +
        '<td class="num">' + (src.downloaded || 0) + "</td>" +
        '<td class="num">' + (src.pending || 0) + "</td>" +
        "<td>" + shortTime(src.last_synced_at) +
        ' <button class="btn ghost" data-sync-src="' + src.id +
        '" title="Синхронизировать только этот источник">Синк</button></td>' +
        "</tr>";
    }).join("");
  }

  function modeLabel(mode) {
    return { full: "Полная", partial: "Частичная", manual: "Ручная" }[mode] || mode;
  }

  function renderRuns(list) {
    var body = $("runs-body");
    if (!list) return;
    $("runs-empty").hidden = list.length > 0;
    body.innerHTML = list.map(function (run) {
      var stats = run.stats || {};
      var summary = Object.keys(stats).map(function (k) {
        return k + ": " + stats[k];
      }).join(", ") || "—";
      return "<tr><td>" + esc(run.kind) + "</td><td>" + shortTime(run.started_at) +
        "</td><td>" + shortTime(run.finished_at) + "</td><td>" +
        esc(summary) + "</td></tr>";
    }).join("");
  }

  function renderQueue(list) {
    var body = $("queue-body");
    if (!list) return;
    $("queue-empty").hidden = list.length > 0;
    body.innerHTML = list.map(function (row) {
      // Причина падения живёт в строке: «ошибка» без объяснения вынуждает
      // лезть в журнал, а там её уже нет (конец очереди, другой запуск).
      var reason = row.last_error
        ? '<div class="row-reason" title="' + esc(row.last_error) + '">' +
          esc(row.last_error) + "</div>"
        : "";
      var retry = row.status === "failed"
        ? '<div class="row-retry"><button class="link-btn" data-retry="' +
          row.id + '">повторить эту</button></div>'
        : "";
      return "<tr><td><span class=\"status\" data-s=\"" + esc(row.status) + "\">" +
        esc(row.status_label) + "</span></td>" +
        "<td>" + esc(row.title || "—") + reason + "</td>" +
        '<td class="muted">' + esc(row.key) + retry + "</td></tr>";
    }).join("");
    Array.prototype.forEach.call(
      body.querySelectorAll("[data-retry]"), function (btn) {
        btn.addEventListener("click", function () {
          // Без storage_id: цель остаётся прежней (coalesce в enqueue).
          call("enqueue", { ids: [Number(btn.dataset.retry)] })
            .then(function (res) {
              if (!res) return;
              if (res.error) { toast(res.error, true); return; }
              toast(res.queued ? "В очередь снова: " + res.queued
                               : "Не удалось поставить в очередь");
            });
        });
      });
  }

  function humanSpeed(bytes) {
    return humanSize(bytes) + "/с";
  }

  var STAGE_TITLES = { playlist: "Плейлист", channels: "Авторы",
                       videos: "Видео", links: "Связи" };

  function renderSync(sync) {
    if (!sync) return;
    $("sync-all-btn").hidden = !!sync.running;
    $("sync-stop-btn").hidden = !sync.running;

    var results = sync.results || [];
    var bar = $("sync-bar");
    if (sync.running) {
      bar.hidden = false;
      if (sync.meta_active && sync.meta) {
        // Этап 2/2 - метаданные видео вне источников (счётчики шлёт
        // воркер синка; полоса та же, только надпись про этап).
        var m = sync.meta;
        var mpct = m.total ? Math.round(m.done * 100 / m.total) : 0;
        $("sync-fill").style.width = mpct + "%";
        $("sync-title").textContent = "Актуализация: метаданные";
        $("sync-sub").textContent = "этап 2/2 · " + m.done + " / " + m.total +
          (m.current ? " · " + m.current : "") +
          (m.errors ? " · ошибок " + m.errors : "");
        $("sync-counters").textContent = "";
        return;
      }
      var percent = 0;
      if (sync.fetch && sync.fetch.total) {
        percent = Math.round(sync.fetch.got * 100 / sync.fetch.total);
      } else if (sync.stage && sync.stage.total) {
        percent = Math.round(sync.stage.current * 100 / sync.stage.total);
      } else if (sync.total) {
        percent = Math.round(Math.max(0, (sync.index || 0) - 1) * 100 / sync.total);
      }
      $("sync-fill").style.width = percent + "%";
      $("sync-title").textContent = sync.current || "…";
      var sub = "этап 1/2 · источник " + Math.max(sync.index || 0, 1) +
        " / " + (sync.total || 1);
      if (sync.fetch && sync.fetch.total) {
        sub += " · записей " + sync.fetch.got + " / " + sync.fetch.total;
      }
      if (sync.stage && STAGE_TITLES[sync.stage.id]) {
        sub += " · " + STAGE_TITLES[sync.stage.id] +
          (sync.stage.total ? " " + sync.stage.current + " / " + sync.stage.total : "");
      }
      $("sync-sub").textContent = sub;
      $("sync-counters").textContent = results.length
        ? "новых " + sync.new_total : "";
    } else if (results.length) {
      bar.hidden = false;
      $("sync-fill").style.width = "100%";
      $("sync-title").textContent = sync.error ? "Синхронизация прервана" : "Синхронизация завершена";
      $("sync-sub").textContent = sync.error ? sync.error : "";
      $("sync-counters").textContent = "источников " + results.length +
        " / " + (sync.total || results.length) + " · новых " + (sync.new_total || 0);
    } else {
      bar.hidden = true;
    }

    // Итог: таблица по источникам + кнопка постановки новых в очередь.
    var wrap = $("sync-results-wrap");
    wrap.hidden = !results.length;
    if (!results.length) return;
    $("sync-results-body").innerHTML = results.map(function (row) {
      return "<tr><td>" + esc(row.title) + "</td>" +
        "<td>" + esc(modeLabel(row.mode)) + "</td>" +
        '<td class="num">' + (row.new || 0) + "</td>" +
        '<td class="num">' + (row.known || 0) + "</td>" +
        '<td class="num">' + (row.removed || 0) + "</td>" +
        '<td class="num">' + (row.queued || 0) + "</td>" +
        "<td class=\"muted\">" + esc(row.error || "") + "</td></tr>";
    }).join("");

    var pending = Math.max(0, (sync.new_total || 0) - (sync.queued || 0));
    var queueBtn = $("sync-queue-btn");
    queueBtn.hidden = !(pending > 0 && !sync.running);
    queueBtn.textContent = "Поставить в очередь (" + pending + ")";
  }

  function renderDl(dl) {
    if (!dl) return;
    state.dl = dl;   // снимок нужен подсказке про аккаунт (bot_hint)
    // Кнопки отражают состояние воркера: пока идёт - можно только стоп.
    $("queue-start-btn").hidden = !!dl.running;
    $("queue-stop-btn").hidden = !dl.running;
    var failed = dl.failed || 0;
    var retry = $("queue-retry-btn");
    retry.hidden = !failed;
    retry.textContent = t("queue.retry.label", "Повторить упавшие") +
      " (" + failed + ")";
    // Флаг «другая дорога» живёт вместе с кнопкой повтора: упавших строк
    // нет - решения не о чём спрашивать (M13).
    var chainWrap = $("queue-chain-wrap");
    if (chainWrap) chainWrap.hidden = !failed;

    var bar = $("dl-bar");
    if (!dl.running && !dl.current) {
      bar.hidden = true;
      return;
    }
    bar.hidden = false;
    var current = dl.current;
    $("dl-title").textContent = current ? current.title : "…";
    $("dl-stage").textContent = current ? (current.stage || "") : "";
    var percent = current ? Number(current.percent || 0) : 0;
    $("dl-fill").style.width = percent + "%";
    $("dl-speed").textContent = current
      ? percent + "%" + (current.speed ? " · " + humanSpeed(current.speed) : "") +
        (current.eta ? " · осталось " + humanDuration(current.eta) : "")
      : "";
    $("dl-counters").textContent =
      "скачано " + (dl.done || 0) + " · ошибок " + failed +
      (dl.attempted ? " · в этой сессии " + dl.attempted : "");
  }

  /* §3.5 (шаг 6): редкие поля — mesh и обход/PO-токены — под «Дополнительно».
     Progressive disclosure (NN/g): не показываем их до тех пор, пока человек
     не столкнулся с отказом площадки или сам не раскрыл секцию; <details>
     раскрывается по факту (failed в снимке), а native-механизм остаётся
     клавиатурным (Enter/Space на summary). Загрузка обычной библиотеки при
     этом не меняется: поля те же, просто в вторичном слое. */
  var EXTRA_KEYS = ["bypass_enabled", "bypass_max_attempts",
                    "bot_token_enabled", "bot_token", "impersonate"];
  var EXTRA_SECTION = "Mesh";   // подсказки сети участников — тоже вторичный слой
  var EXTRA_NAME = "Дополнительно";

  function isExtraField(field) {
    return field.section === EXTRA_SECTION || EXTRA_KEYS.indexOf(field.key) >= 0;
  }

  function renderSettings() {
    var body = $("settings-body");
    if (!state.schema.length) return;
    var sections = [];
    var bySection = {};
    var extraFields = [];
    state.schema.forEach(function (field) {
      // Скрытые поля backend в схему не присылает; мок обязан врать так же
      // честно, иначе превью показывает то, чего в окне нет.
      if (field.hidden) return;
      if (isExtraField(field)) { extraFields.push(field); return; }
      var name = field.section || "Прочее";
      if (!bySection[name]) { bySection[name] = []; sections.push(name); }
      bySection[name].push(field);
    });
    var html = sections.map(function (name) {
      // Название раздела на текущем языке; словар не покрывает - русское
      // имя из схемы остаётся (state.sections строит только покрытые ключи).
      return '<div class="set-section"><h3>' +
        esc(state.sections[name] || name) + "</h3>" +
        bySection[name].map(fieldHtml).join("") + "</div>";
    });
    if (extraFields.length) {
      // Раскрытие по факту отказа: by_status.failed из того же снимка poll.
      var failed = (state.stats && state.stats.by_status
        ? state.stats.by_status.failed : 0) || 0;
      html.push('<details class="set-section set-extra"' +
        (failed > 0 ? " open" : "") + "><summary>" +
        esc(state.sections[EXTRA_NAME] || EXTRA_NAME) + "</summary>" +
        extraFields.map(fieldHtml).join("") + "</details>");
    }
    body.innerHTML = html.join("");
    bindSettings();
    // Строки живут вне схемы: после перерисовки тела подтягиваем их
    // состояние заново (ffmpeg-строка и аккаунт Google).
    renderFfmpegState();
    renderAccountState();
    applyAccess();   // карточка перерисована: право server_config и проводник подписываются
  }

  function hintId(field) {
    // Id хинта поля: тот же текст подписи, что рисует поле (i18n поверх схемы).
    var tr = state.labels[field.key] || {};
    var hint = tr.hint || field.hint || "";
    return hint ? "hint-" + field.key : "";
  }

  function fieldHtml(field) {
    var value = state.settings[field.key];
    var control = "";
    if (field.type === "bool") {
      // §3.5 шаг 6: switch (APG Switch Pattern) - native checkbox остаётся
      // (значение читает bindSettings), но AT объявляет переключатель:
      // role="switch" + aria-checked синхронизируется в bindSettings.
      control = '<label class="switch"><input type="checkbox" role="switch"' +
        ' data-key="' + field.key + '" aria-checked="' + (value ? "true" : "false") +
        '"' + (value ? " checked" : "") + "><span>включено</span></label>";
    } else if (field.type === "choice") {
      control = '<select data-key="' + field.key + '" data-prev="' +
        esc(value) + '">' +
        field.choices.map(function (pair) {
          return '<option value="' + esc(pair[0]) + '"' +
            (value === pair[0] ? " selected" : "") + ">" + esc(pair[1]) + "</option>";
        }).join("") + "</select>";
      if (field.key === "serve_bind" && httpMode()) {
        // Клиент может выбрать режим наружу (право server_config), но
        // согласие принимает только человек у сервера (§7): с чужого адреса
        // цель подписана и не отправляется; без согласия сервер остаётся на
        // этом компьютере и называет причину в состоянии доступа.
        control += '<div class="field-hint">' + esc(t("http.expose_consent",
          "согласие «что уходит наружу» принимает человек у сервера: вызов из процесса сервера или HTTP с loopback этой машины и правом server_config; с чужого адреса по HTTP не принимается")) + "</div>";
      }
      if (field.key === "transcode") {
        // Живая пометка: без ffmpeg перекодировки нет вовсе; какие кодеки
        // есть в конкретной сборке - уточняет refreshTranscodeField().
        control += '<div class="field-hint warn" data-transcode-note' +
          (state.ffmpeg && state.ffmpeg.found ? " hidden" : "") +
          ">ffmpeg не найден - перекодировка недоступна. " +
          '<button class="link-btn" data-action="ffmpeg-install">' +
          "Установить ffmpeg</button></div>";
      }
    } else if (field.type === "int") {
      // §3.5 шаг 6: числовое поле читает хинт вслух (aria-describedby на
      // хинт раздела); хинт появляется в markup с id только когда он есть.
      control = '<input type="number" data-key="' + field.key + '" value="' +
        esc(value) + '"' +
        (field.min !== undefined ? ' min="' + field.min + '"' : "") +
        (field.max !== undefined ? ' max="' + field.max + '"' : "") +
        (hintId(field) ? ' aria-describedby="' + hintId(field) + '"' : "") + ">";
    } else if (field.type === "path") {
      // Проводник папки - нативная цель окна: сервер не может открыть диалог
      // на чужой машине, поэтому на клиенте остаётся поле пути, а кнопка
      // читается подписью «доступно только на сервере» (§8).
      control = '<input type="text" data-key="' + field.key + '" value="' +
        esc(value) + '"><button class="btn ghost" data-browse="' + field.key +
        '" data-native="pick_folder" title="Выбрать папку в проводнике сервера">…</button>';
    } else if (field.type === "serve") {
      // Виджет доступа по HTTPS (S6): состояние слушателя, согласие, код
      // привязки и список ключей. Значение кода отдаёт только окно сервера,
      // согласие принимает тоже только человек на сервере (§5, §7).
      control = serveWidget();
    } else if (field.type === "action") {
      // Поле-кнопка (transient): значение не читаем, действие - по data-action.
      // Спан состояния у каждого действия свой - их несколько в карточке.
      // Право цели подписывается по скоупу (§4): установка ffmpeg правит
      // сервер, участники - право mesh, обновление метаданных - sources.
      var need = field.action === "ffmpeg-install" ? "server_config"
        : field.action === "peer-dialog" ? "mesh"
        : field.action === "refresh-meta" ? "sources" : "";
      control = '<button class="btn ghost"' +
        (need ? ' data-need="' + need + '"' : "") + ' data-action="' +
        esc(field.action || "") + '">' +
        esc(field.action_label || "Выполнить") + "</button>" +
        '<span class="muted"' +
        (field.action === "refresh-meta" ? " data-refresh-state"
                                         : " data-ffmpeg-state") + "></span>";
    } else if (field.type === "account") {
      // Виджет аккаунтов: живой список (метка/дата/удаление) + карточка
      // добавления. Куки применяются там, где аккаунт привязан к источнику.
      // Окна входа нет (§2): вход - OAuth через браузер машины сервера,
      // куки - содержимое в запросе; обе цели под правом accounts (§4).
      control = '<div class="account-list" data-account-list></div>' +
        '<button class="btn ghost" data-need="accounts" ' +
        'data-act-account="login">' +
        "Аккаунты: вход и куки…</button>" +
        '<button class="btn ghost" data-need="accounts" data-act-account="import">' +
        "Импортировать cookies.txt…</button>";
    } else if (field.type === "storages") {
      control = storagesHtml();
    } else {
      // Секреты backend окну не отдаёт (app/settings.py: as_public): вместо
      // значения - признак «установлен». Показываем его честно, поле остаётся
      // для нового значения; пустое поле значит «не установлен».
      var setFlag = state.settings[field.key + "_set"];
      var secretNote = setFlag
        ? '<div class="field-hint">значение сохранено в профиле и скрыто от ' +
          'окна; впишите новое, чтобы заменить</div>'
        : "";
      control = secretNote + '<input type="text" data-key="' + field.key +
        '" value="' + esc(value) + '">';
    }
    // Подпись поля на текущем языке (app/i18n.py: settings.<key>.label/hint).
    // Поля, которых словарь не покрывает, остаются подписями из схемы.
    var tr = state.labels[field.key] || {};
    var label = tr.label || field.label;
    var hint = tr.hint || field.hint || "";
    var hid = hint ? hintId(field) : "";
    // Клиентские предпочтения (§8): поле применяется локально и серверу не
    // передаётся - окно сервера от него не меняется.
    var local = httpMode() && PREF_FIELDS.indexOf(field.key) >= 0;
    var localNote = local
      ? '<div class="field-hint">' + esc(t("prefs.local.note",
          "вид этого клиента: значение сохраняется у вас и не меняет окно " +
          "сервера")) + "</div>"
      : "";
    return '<div class="field"><div><div class="field-label">' +
      esc(label) + '</div><div class="field-hint"' +
      (hid ? ' id="' + hid + '"' : "") + '>' +
      esc(hint) + "</div></div>" +
      '<div class="field-control">' + control + localNote + "</div></div>";
  }

  /* Виджет хранилищ. На клиенте проводника нет (§8): путь пишется текстом,
     а «путь указан» и «папка доступна» решает сервер (storage_set_path и
     storage_check отвечают причиной). Все цели виджета - право `sources`. */
  function storagesHtml() {
    var client = httpMode();
    var pathLabel = t("storage.path.label", "Путь папки на сервере");
    var pathTip = t("storage.path.tip",
                    "диалог папки доступен только на сервере: путь пишется " +
                    "здесь, доступность проверяет сервер");
    var rows = (state.storages || []).map(function (storage) {
      var active = storage.status === "active";
      var dot = !active ? "off" : (storage.available ? "" : "bad");
      var cls = "storage-row" + (storage.enabled ? "" : " off") +
        (active ? "" : " detached");
      var free;
      if (!active) {
        free = "отвязано";
      } else if (!storage.available) {
        free = "нет носителя";
      } else if (storage.free_bytes) {
        free = humanSize(storage.free_bytes) + " свободно";
      } else {
        free = "—";
      }
      var actions = [];
      if (active) {
        actions.push('<label class="storage-default"><input type="radio" ' +
          'name="storage-default" data-need="sources" data-storage-default="' +
          storage.id + '"' +
          (state.settings.default_storage_id === storage.id ? " checked" : "") +
          "><span>по умолчанию</span></label>");
        actions.push('<button class="link-btn" data-need="sources" data-storage-toggle="' +
          storage.id + '">' + (storage.enabled ? "отключить" : "включить") +
          "</button>");
        if (client) {
          actions.push('<input type="text" class="storage-path-input" ' +
            'data-storage-path-input="' + storage.id + '" value="' +
            esc(storage.path) + '" aria-label="' + esc(pathLabel) +
            '" title="' + esc(pathTip) + '">' +
            '<button class="link-btn" data-need="sources" data-storage-path-apply="' +
            storage.id + '">' + esc(t("storage.path.apply", "Применить путь")) +
            "</button>");
        } else {
          actions.push('<button class="link-btn" data-native="pick_folder" data-storage-path="' +
            storage.id + '">путь…</button>');
        }
        actions.push('<button class="link-btn" data-need="sources" data-storage-detach="' +
          storage.id + '">отвязать</button>');
      } else {
        actions.push('<button class="link-btn" data-need="sources" data-storage-restore="' +
          storage.id + '">вернуть</button>');
        actions.push('<button class="link-btn" data-need="sources" data-storage-forget="' +
          storage.id + '">забыть навсегда</button>');
      }
      return '<div class="' + cls + '">' +
        '<span class="storage-dot ' + dot + '" title="' +
        (active ? (storage.available ? "доступно" : "недоступно") : "отвязано") +
        '"></span>' +
        '<span class="storage-name"><b>' + esc(storage.label) + "</b>" +
        '<span class="storage-path" title="' + esc(storage.path) + '">' +
        esc(storage.path) + "</span></span>" +
        '<span class="storage-free">' + esc(free) + "</span>" +
        '<span class="storage-actions">' + actions.join("") + "</span>" +
        "</div>";
    }).join("");
    if (!rows) {
      rows = '<div class="muted">Хранилищ нет. Добавьте папку, в которую ' +
        "будете скачивать и которую будем индексировать." +
        (client ? " " + esc(t("storage.client.note",
          "хранилища правит сервер: путь и доступность читает он, проводник " +
          "этого клиента отсутствует")) : "") + "</div>";
    }
    var newField = client
      ? '<input type="text" id="storage-path-new" placeholder="' +
        esc(pathLabel.toLowerCase()) + '" aria-label="' + esc(pathLabel) +
        '" title="' + esc(pathTip) + '">'
      : "";
    return '<div class="storages">' + rows +
      '<div class="storage-toolbar">' + newField +
      '<button class="btn ghost" id="storage-add" data-need="sources">' +
      esc(t("storage.add.label", "+ Добавить папку")) + "</button>" +
      '<button class="btn ghost" id="storage-check" data-need="sources">' +
      esc(t("storage.check.label", "Проверить доступность")) + "</button>" +
      "</div></div>";
  }

  /* ------------------------------------------------------------------ *
   *  Виджет доступа по HTTPS (docs/SERVER-CLIENT.md §5, §7, шаг S6)
   *
   *  Показывает, поднят ли слушатель, куда, принято ли согласие, активен ли
   *  код привязки и сколько ключей живёт. Значение кода отдаёт только человек
   *  у сервера (serve_pair_begin: процесс сервера или loopback с
   *  server_config), согласие принимает тоже он (serve_consent_accept);
   *  для чужого адреса ни значений токенов, ни значений кодов здесь нет.
   * ------------------------------------------------------------------ */

  var serveSnap = null;      // последний serve_state (null - не прочитан)
  var pairShown = null;      // показанный код: только человек у сервера (§5)

  function minutesLeft(epochSeconds) {
    var left = Number(epochSeconds || 0) - Date.now() / 1000;
    return left > 0 ? Math.max(1, Math.round(left / 60)) : 0;
  }

  function serveWidget() {
    var client = httpMode();
    var actions = '<button class="btn ghost" id="serve-refresh-btn" ' +
      'data-need="server_config">' +
      esc(t("serve.refresh", "Прочитать состояние доступа")) + "</button>";
    if (client) {
      // Удалённый клиент не имеет права показывать код (§5): он вводит код,
      // который показал человек у сервера, и получает ключ (POST /pair - без
      // ключа, это и есть получение права). Человек у сервера (loopback с
      // server_config) показывает код и принимает согласие здесь же (§5, §7).
      actions += ' <input type="text" id="pair-code" autocomplete="off" placeholder="' +
        esc(t("pair.code.ph", "код от человека у сервера…")) + '" aria-label="' +
        esc(t("pair.code.label", "Код привязки (6 цифр или 4 слова)")) + '">' +
        ' <button class="btn primary" id="pair-btn">' +
        esc(t("pair.submit", "Привязать этот браузер")) + "</button>";
      if (serverSideUi()) {
        actions += ' <button class="btn ghost" id="serve-code-btn" ' +
          'data-window="serve_pair_begin">' +
          esc(t("pair.begin", "Показать код привязки")) + "</button>";
        actions += ' <button class="btn ghost" id="serve-consent-btn">' +
          esc(t("expose.title", "Что уходит наружу")) + "</button>";
      }
    } else {
      actions += ' <button class="btn ghost" id="serve-code-btn" ' +
        'data-window="serve_pair_begin">' +
        esc(t("pair.begin", "Показать код привязки")) + "</button>";
      actions += ' <button class="btn ghost" id="serve-consent-btn">' +
        esc(t("expose.title", "Что уходит наружу")) + "</button>";
    }
    return '<div class="serve-box" data-serve-access>' +
      '<div class="notice" id="serve-state" role="status" aria-live="polite">' +
      esc(t("serve.pending", "состояние доступа не прочитано - нажмите «Прочитать состояние»")) +
      "</div>" +
      '<div class="field-hint">' + esc(t("pair.note",
        "Код показывает человек у сервера: локальное окно с правом server_config " +
        "или консоль этой машины; права выдаёт сервер по пресету в настройках; " +
        "код одноразовый и истёкший код не примется")) + "</div>" +
      '<div class="card-actions">' + actions + "</div>" +
      '<div class="serve-code" id="serve-code" role="status" aria-live="polite" hidden></div>' +
      '<div class="account-list" id="serve-keys"></div>' +
      "</div>";
  }


  function serveCaption(state) {
    var parts = [];
    parts.push(state.running ? t("pair.running", "слушатель поднят")
                             : t("pair.down", "слушатель не поднят"));
    if (state.url) parts.push(t("pair.address", "слушает:") + " " + state.url);
    parts.push(t("pair.mode", "режим:") + " " + (state.mode || "loopback"));
    parts.push(state.consent ? t("pair.consent_on", "согласие принято")
                             : t("pair.consent_off", "согласия нет"));
    if (state.mode === "wildcard" && !state.allowlist) {
      parts.push(t("pair.allow_none", "allowlist пуст"));
    }
    if (state.note) parts.push(state.note);
    if (state.problem) parts.push(state.problem);
    if (state.error) parts.push(state.error);
    parts.push(t("pair.keys", "Ключи доступа") + ": " +
      (state.count || 0));
    var pairing = state.pairing || {};
    if (pairing.error) parts.push(pairing.error);
    if (pairing.active) {
      parts.push(t("pair.code.active", "код активен") + " · " +
        t("pair.code.expires", "истекает через") + " " +
        minutesLeft(pairing.expires_at) + " мин");
    } else {
      parts.push(t("pair.code.none", "код не показан"));
    }
    if (pairing.wrong_attempts) {
      parts.push(t("pair.attempts", "неверных попыток привязки:") + " " +
        pairing.wrong_attempts);
    }
    return parts.join(" · ");
  }

  function renderServeKeys(tokens) {
    var box = $("serve-keys");
    if (!box) return;
    if (!tokens || !tokens.length) {
      box.innerHTML = '<div class="muted">' +
        esc(t("pair.keys_none", "ключей не выдано")) + "</div>";
      return;
    }
    box.innerHTML = tokens.map(function (item) {
      // Метка, скоупы и дата - публичные (Token.public); значения токена нет.
      return '<div class="account-row">' +
        '<span class="muted">' + esc(item.label || item.id) + "</span>" +
        '<span class="muted">' + esc((item.scopes || []).join(" · ")) + "</span>" +
        '<span class="muted">· ' + esc(item.created_at || "") + "</span>" +
        '<span class="spacer"></span>' +
        '<button class="link-btn" data-need="server_config" data-token-revoke="' +
        esc(item.id) + '">' + esc(t("pair.revoke", "отозвать")) + "</button></div>";
    }).join("");
  }

  function renderServeCode() {
    var box = $("serve-code");
    if (!box) return;
    if (!pairShown) {
      box.hidden = true;
      box.textContent = "";
      return;
    }
    var fmt = pairShown.format === "words"
      ? t("pair.code.words", "4 слова") : t("pair.code.digits", "6 цифр");
    box.hidden = false;
    box.textContent = pairShown.code + " · " + fmt + " · " +
      t("pair.code.expires", "истекает через") + " " +
      minutesLeft(pairShown.expires_at) + " мин · " +
      t("access.granted", "права ключа:") + " " +
      (pairShown.scopes || []).join(" · ");
  }

  function renderServeState(snap, problem) {
    var box = $("serve-state");
    if (!box) return;
    var text = problem || (snap && snap.error) || "";
    if (!snap && !text) {
      text = t("serve.pending",
               "состояние доступа не прочитано - нажмите «Прочитать состояние»");
    }
    serveSnap = text && !snap ? null : snap;
    box.textContent = snap ? serveCaption(snap) : text;
    renderServeKeys((snap && snap.tokens) || []);
    renderServeCode();
    applyAccess();
  }

  function readServeState() {
    return call("serve_state").then(function (res) {
      if (!res) return null;
      if (res.error) {
        // Отказ назван: пустого «ноль ключей» и «не поднят» из молчания нет.
        renderServeState(null, res.error);
        toast(res.error, true);
        return null;
      }
      renderServeState(res, "");
      return res;
    });
  }

  /* Текст и галка диалога согласия (§7): список того, что уходит наружу, и
     предупреждение про зону перехвата DPI. Возвращает Promise<boolean>. */
  function exposeDialog() {
    var text = t("expose.text",
      "Слушатель за пределами этого компьютера отдаёт: подписи строк " +
      "библиотеки, обложки, длительности, размеры, счётчики состояния " +
      "(poll) и байты медиа по запросу клиента; журнал обращений пишется " +
      "на сервере. Пути дисков наружу не уходят: байты раздаются по id " +
      "строки и id файла. Доступ решают скоупы на ключе, который выдал " +
      "привязка; перебор кода затормозен; число ключей ограничено.") +
      "\n\n" + t("expose.dpi",
      "Порт в зоне перехвата DPI (1024-65535, а также 80/443): трафик может " +
      "замедляться или искажаться. Держите порт вне зоны (рекомендуем " +
      "444-1023, по умолчанию 1001); выключать DPI-утилиту не нужно.");
    return legalDialog(t("expose.title", "Что уходит наружу"), text,
                       t("expose.check", "Согласие «что уходит наружу» принято"));
  }

   /* Согласие «что уходит наружу» (§7): принимает его только человек у
      сервера (процесс или loopback с server_config); с чужого адреса цель
      подписана и не отправляется. */
  function consentDialog() {
    exposeDialog().then(function (accepted) {
      call("serve_consent_accept", { accept: accepted }).then(function (res) {
        if (!res) return;
        if (res.error) { toast(res.error, true); return; }
        renderServeState(res.serve || null, res.problem || "");
        toast(accepted
          ? t("expose.check", "Согласие «что уходит наружу» принято")
          : t("expose.denied",
              "Согласие не принято - доступ наружу не включается"));
        if (res.problem) toast(res.problem, true);
        var select = document.querySelector(
          '#settings-body select[data-key="serve_bind"]');
        if (select) select.dataset.prev = select.value;
      });
    });
  }

   /* Одноразовый код привязки показывает человек у сервера (§5): процесс
      сервера или loopback с server_config. Значение кода с чужого адреса не
      уходит: удалённые руки с server_config не получают права, которое
      человек показывает одному клиенту. */
  function showPairCode() {
    call("serve_pair_begin", { format: "digits" }).then(function (res) {
      if (!res) return;
      if (res.error) {
        // Причина названа: «слушатель не поднят», «реестр не открыт», битый
        // пресет - а не пустой код и не молчание.
        toast(res.error, true);
        pairShown = null;
        renderServeCode();
        return;
      }
      pairShown = res;
      renderServeCode();
      toast(t("pair.code.label", "Код привязки (6 цифр или 4 слова)") +
            ": " + res.code);
    });
  }

  /* Привязка клиента (S6): POST /pair без ключа - сервер выдаёт токен со
     скоупами пресета. Клиент кладёт ключ в localStorage и перечитывает
     свои права (GET /whoami), а не выдумывает «доступ есть». */
  function pairThisBrowser(rawCode) {
    var code = String(rawCode || "").trim();
    if (!code) {
      toast(t("http.pair_empty", "код привязки не введён"), true);
      return;
    }
    var base = httpBaseUrl();
    if (!base) {
      toast(t("http.no_server", "страница открыта не сервером - привязка невозможна"), true);
      return;
    }
    fetch(base + "/pair", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify([{ code: code }]),
      credentials: "same-origin"
    }).then(function (res) {
      return res.text().then(function (text) {
        var payload = null;
        if (text) {
          try {
            payload = JSON.parse(text);
          } catch (err) {
            payload = { error: t("http.bad_json", "сервер ответил не JSON") +
                        ": " + text.slice(0, 80), code: "bad_json" };
          }
        }
        if (res.status >= 200 && res.status < 300 && payload && payload.token) {
          try {
            localStorage.setItem("omnistash.token", payload.token);
          } catch (err) {
            toast(t("prefs.local.denied",
                    "localStorage недоступен - настройка клиента не сохранится"), true);
            return;
          }
          httpProblem.unpaired = false;
          httpProblem.shown = "";
          clientBadge("");
          toast(t("pair.pairing", "ключ принят - права:") + " " +
                (payload.scopes || []).join(" · "));
          // Права перечитываются, карточка рисуется заново: до привязки
          // get_initial был отказан, и настроек не было видно (§8).
          fetchAccess().then(function () {
            loadInitial();
            return readServeState();
          });
          return;
        }
        var problem = httpProblemText(res.status, payload);
        if (res.status === 429) {
          // Перебор затормозен: названы и причина, и сколько ждать (§5).
          toast(problem.error + " · " + t("http.pair_throttle",
                                          "слишком много неверных попыток с этого адреса - подождите") +
                " (" + (payload && payload.retry_in ? payload.retry_in : 0) + " с)", true);
          return;
        }
        toast(problem.error, true);
      });
    }, function (err) {
      toast(t("http.offline", "сервер не отвечает") + ": " +
            ((err && err.message) ? err.message : String(err)), true);
    });
  }

  function bindPairBox() {
    // Поле кода живёт в разметке страницы (§5): привязка не требует права,
    // поэтому вход доступен до чтения схемы карточки.
    var btn = $("pair-btn-out");
    if (btn) {
      btn.addEventListener("click", function () {
        pairThisBrowser($("pair-code-out") ? $("pair-code-out").value : "");
      });
    }
    var field = $("pair-code-out");
    if (field) {
      field.setAttribute("aria-label",
        t("pair.code.label", "Код привязки (6 цифр или 4 слова)"));
      field.addEventListener("keydown", function (event) {
        if (event.key !== "Enter") return;
        event.preventDefault();
        pairThisBrowser(field.value);
      });
    }
    syncPairBox();
  }

  function bindServeActions() {
    var refresh = $("serve-refresh-btn");
    if (refresh) refresh.addEventListener("click", readServeState);
    var codeBtn = $("serve-code-btn");
    if (codeBtn) codeBtn.addEventListener("click", showPairCode);
    var consentBtn = $("serve-consent-btn");
    if (consentBtn) consentBtn.addEventListener("click", consentDialog);
    var pairBtn = $("pair-btn");
    if (pairBtn) {
      pairBtn.addEventListener("click", function () {
        pairThisBrowser($("pair-code") ? $("pair-code").value : "");
      });
    }
    var keys = $("serve-keys");
    if (keys) {
      // Delegated: список ключей перестроится после каждого чтения состояния,
      // и кнопки, связанные один раз, потеряли бы обработчик - отзыв
      // перестал бы работать после первого обновления.
      keys.addEventListener("click", function (event) {
        var btn = event.target && event.target.closest
          ? event.target.closest("[data-token-revoke]") : null;
        if (!btn) return;
        call("serve_token_revoke", { id: btn.dataset.tokenRevoke })
          .then(function (res) {
            if (!res) return;
            if (res.error) { toast(res.error, true); return; }
            // «Ключ не найден» - тоже отказ подписью, а не тихий успех.
            toast(t("http.tokens_revoked", "ключ отозван") + " (" + res.revoked + ")");
            readServeState();
          });
      });
    }

    renderServeState(serveSnap, "");
  }

  // Диалог согласия (LEG): явная галка человека - без неё «Принять»
  // неактивна. Возвращает Promise<boolean>.
  function legalDialog(title, text, checkLabel) {
    return new Promise(function (resolve) {
      var overlay = $("legal-overlay");
      $("legal-title").textContent = title;
      $("legal-text").textContent = text;
      $("legal-check-label").textContent = checkLabel ||
        "Правила использования приняты";
      var check = $("legal-check");
      var accept = $("legal-accept");
      var decline = $("legal-decline");
      check.checked = false;
      accept.disabled = true;
      function done(result) {
        overlay.hidden = true;
        check.onchange = accept.onclick = decline.onclick = null;
        resolve(result);
      }
      check.onchange = function () { accept.disabled = !check.checked; };
      accept.onclick = function () { done(true); };
      decline.onclick = function () { done(false); };
      overlay.hidden = false;
    });
  }

  /* ------------------------------------------------------------------ *
   *  Диалоги: ловушка фокуса, Escape и возврат фокуса (APG Dialog (Modal),
   *   §3.6, замена №6). Оверлеи открываются и закрываются атрибутом hidden
   *   (~20 мест в app.js), поэтому стек диалогов ведётся по MutationObserver
   *   на hidden, а не обходом всех мест: вложенный диалог (legalDialog поверх
   *   «Операций…») лежит верхним и Tab/Escape работают по верхнему. Имя
   *   диалога - aria-labelledby в разметке.
   * ------------------------------------------------------------------ */

  var dialogs = [];   // [{ overlay, opener }], нижний первым
  var dialogFocusables = "a[href], button:not([disabled]), select:not([disabled])," +
    " input:not([disabled]), textarea, [tabindex]:not([tabindex='-1'])";

  function dialogTargets(root) {
    // Скрытые контролы (hidden, disabled, display:none) не в обходе:
    // Tab не должен вести к цели, которой человек не видит.
    return Array.prototype.filter.call(
      root.querySelectorAll(dialogFocusables),
      function (el) { return el.offsetParent !== null; });
  }

  function dialogTop() {
    return dialogs.length ? dialogs[dialogs.length - 1] : null;
  }

  /* Выход диалога: сначала отказ («-decline»/«-later» - дефолт по §3.8),
     потом крестик. Кнопка сама решает, можно ли закрыть: перенос и
     переупаковка отказывают, пока процесс идёт. */
  function dialogExit(overlay) {
    return overlay.querySelector('[id$="-decline"], [id$="-later"]') ||
      overlay.querySelector('[id$="-close"]');
  }

  function dialogEnter(overlay) {
    var exit = dialogExit(overlay);
    var target = exit && exit.offsetParent !== null
      ? exit                      // отказ - безопасное значение по умолчанию
      : dialogTargets(overlay)[0];
    if (target) target.focus();
    // Иначе диалог остаётся без цели фокуса: кольца не видно, AT читает фон.
  }

  function dialogLeave(entry) {
    var opener = entry.opener;
    // Инициатор мог исчезнуть (перерисовка окна прокрутки, смена вкладки):
    // focus() по снятому узлу переносит фокус на body и обрывает обход.
    if (!opener || !document.body.contains(opener) || opener.offsetParent === null) return;
    opener.focus();
  }

  var dialogWatcher = new MutationObserver(function (records) {
    records.forEach(function (rec) {
      var overlay = rec.target;
      var pos = dialogs.findIndex(function (d) { return d.overlay === overlay; });
      if (overlay.hidden) {
        if (pos >= 0) dialogLeave(dialogs.splice(pos, 1)[0]);
        return;
      }
      if (pos < 0) {
        dialogs.push({ overlay: overlay, opener: document.activeElement });
        dialogEnter(overlay);
        // §4.2 (шаг 7): вход диалога - фон за --dur-slow-02, карточка за
        // --dur-slow-01 (expressive). Уход молча: hidden гасит display и
        // transition по скрытому узлу не играется; закрытие отвечает
        // мгновенно (Escape и «Снять выбор» не ждут 240msFade).
        overlay.classList.add("anim-in");
        requestAnimationFrame(function () { overlay.classList.remove("anim-in"); });
      }
    });
  });
  Array.prototype.forEach.call(document.querySelectorAll(".overlay"), function (overlay) {
    dialogWatcher.observe(overlay, { attributes: true, attributeFilter: ["hidden"] });
  });

  document.addEventListener("keydown", function (ev) {
    var top = dialogTop();
    if (!top) return;
    if (ev.key === "Escape") {
      var exit = dialogExit(top.overlay);
      if (!exit || exit.offsetParent === null || exit.disabled) return;  // выхода нет - Escape молчит
      ev.preventDefault();
      exit.click();   // обработчик кнопки решает, закрывать ли окно
      return;
    }
    if (ev.key !== "Tab") return;
    var list = dialogTargets(top.overlay);
    if (!list.length) { ev.preventDefault(); return; }
    var cur = document.activeElement;
    if (!top.overlay.contains(cur)) {   //innerHTML перерисован во время открытого диалога
      ev.preventDefault();
      list[0].focus();
      return;
    }
    var first = list[0];
    var last = list[list.length - 1];
    if (ev.shiftKey && cur === first) { ev.preventDefault(); last.focus(); }
    else if (!ev.shiftKey && cur === last) { ev.preventDefault(); first.focus(); }
  });

  function bindSettings() {
    // LEG-1: правила не принимались - спросить один раз при открытии
    // настроек (mesh и relay живут в этих же настройках).
    call("legal_state").then(function (legal) {
      if (!(legal && legal.ok) || legal.aup_accepted_at) return;
      legalDialog(
        "Правила использования",
        "Участие в mesh и функция relay работают в рамках документа\n" +
        "docs/ACCEPTABLE_USE.md (лежит рядом с программой): контент - " +
        "только ваши права, передача - другим лицам, relay - opt-in " +
        "с квотами.\n\nБез принятия правил функции mesh/relay не включаются.",
        "Правила использования приняты"
      ).then(function (accepted) {
        if (!accepted) {
          toast("Правила не приняты - mesh/relay остаются выключенными");
          return;
        }
        call("legal_accept", { aup: true, first_send: true }).then(
          function () { toast("Правила приняты - спасибо"); });
      });
    });
    Array.prototype.forEach.call(
      document.querySelectorAll("#settings-body [data-key]"), function (input) {
        // §3.5 шаг 6: aria-checked switch живёт вместе с checked - и на
        // включении, и на сбросе после отказа (иначе AT читает устаревшее).
        function syncSwitch(el) {
          if (el.type === "checkbox" && el.getAttribute("role") === "switch") {
            el.setAttribute("aria-checked", el.checked ? "true" : "false");
          }
        }
        input.addEventListener("change", function () {
          var key = input.dataset.key;
          var value = input.type === "checkbox" ? input.checked : input.value;
          syncSwitch(input);
          // Предпочтения клиента (тема, шрифт, язык) - локально (§8):
          // серверу не передаются, иначе клиент менял бы вид окна сервера.
          if (httpMode() && PREF_FIELDS.indexOf(key) >= 0) {
            prefStore(key, value);
            if (key === "language") syncLanguage();   // подписи этого клиента
            else applyChrome();                       // палитра и шрифт
            applyAccess();
            return;
          }
          // Экспозиция по HTTPS (S6, §7): выбор режима наружу требует согласия
          // человека на сервере. В окне спрашиваем диалог «Что уходит наружу»
          // ДО сохранения; отказ - значение остаётся прежним (select вернулся
          // на прежнее), причина читается подписью. Клиент согласие принять не
          // может (цель оконная): он меняет режим настройкой, а сервер остаётся
          // на этом компьютере и называет причину в состоянии доступа.
          if (key === "serve_bind" && value !== "loopback" && !httpMode()) {
            var previous = input.dataset.prev || "loopback";
            exposeDialog().then(function (accepted) {
              if (!accepted) {
                input.value = previous;
                toast(t("expose.denied",
                        "Согласие не принято - доступ наружу не включается"));
                return;
              }
              call("serve_consent_accept", { accept: true }).then(function (res) {
                if (!res) return;
                if (res.error) {
                  input.value = previous;
                  toast(res.error, true);
                  return;
                }
                saveSetting(key, value);
                input.dataset.prev = value;
                renderServeState(res.serve || null, res.problem || "");
                if (res.problem) toast(res.problem, true);
              });
            });
            return;
          }
          // Согласие на mesh: включение - явное действие с объяснением,
          // что уходит наружу (адрес и id запрашиваемых видео).
          if (key === "mesh_enabled" && value) {
            var proceed = function () {
              var ok = confirm(
                "Включить участие в mesh?\n\n" +
                "Наружу будут уходить: ваш адрес (когда поднят сервер) и id " +
                "запрашиваемых видео. Метаданные от участников НЕ принимаются " +
                "никогда - только файлы, и те проверяются (sha256, структура, " +
                "стоп-лист «несовпадений»).\n\n" +
                "С роутера также будет запрошен проброс порта (UPnP) - это " +
                "меняет настройки роутера; выключается настройкой «Проброс " +
                "порта через роутер» в этой же секции.\n\n" +
                "Программа один раз разрешит себя в брандмауэр Windows " +
                "(входящий порт) - без него к вам не смогут подключиться; " +
                "если понадобятся права администратора, журнал даст готовую " +
                "команду.\n\n" +
                "Вы отдаёте файлы только тем, кому они нужны, и только в " +
                "рамках ваших прав (docs/ACCEPTABLE_USE.md).\n\n" +
                "Продолжить?");
              if (!ok) {
                input.checked = false;
                syncSwitch(input);
                return;
              }
              saveSetting(key, value);
            };
            call("legal_state").then(function (legal) {
              if (legal && legal.aup_accepted_at) { proceed(); return; }
              legalDialog(
                "Правила использования",
                "Участие в mesh - это передача файлов ДРУГИМ ЛИЦАМ в " +
                "рамках ваших прав (docs/ACCEPTABLE_USE.md).",
                "Правила использования приняты"
              ).then(function (accepted) {
                if (!accepted) { input.checked = false; syncSwitch(input); return; }
                call("legal_accept", { aup: true, first_send: true }).then(
                  proceed);
              });
            });
            return;
          }
          saveSetting(key, value);
        });
      });

    // Поля-кнопки: действие опознаём по data-action.
    Array.prototype.forEach.call(
      document.querySelectorAll("#settings-body [data-action]"), function (btn) {
        btn.addEventListener("click", function () {
          if (btn.dataset.action === "ffmpeg-install") openFfmpegOverlay();
          if (btn.dataset.action === "peer-dialog") openPeerOverlay();
          if (btn.dataset.action === "refresh-meta") {
            call("refresh_meta_start").then(function (res) {
              if (!res) return;
              if (res.error) { toast(res.error, true); return; }
              toast("Обновление метаданных: " + res.total + " видео");
              switchTab("library");   // прогресс - в списке библиотеки
            });
          }
        });
      });

    // Виджет доступа по HTTPS (S6): состояние, согласие, код привязки, ключи.
    bindServeActions();

    /* Кнопка «…» у поля пути: проводник сервера. На клиенте эта цель
       нативная (сервер не открывает диалог на чужой машине): поле пути
       остаётся, а кнопка читается подписью «доступно только на сервере». */
    Array.prototype.forEach.call(
      document.querySelectorAll("#settings-body [data-browse]"), function (btn) {
        btn.addEventListener("click", function () {
          if (httpMode()) return;   // проводник этого клиента отсутствует
          var key = btn.dataset.browse;
          pickFolder().then(function (path) {
            if (!path) return;
            var input = document.querySelector(
              '#settings-body input[data-key="' + key + '"]');
            if (!input) return;
            input.value = path;
            saveSetting(key, path);
          });
        });
      });

    // Виджет аккаунтов Google: карточка входа/куков + удаление аккаунта.
    // Окна входа нет (§2): обе кнопки открывают карточку OAuth и кук.
    Array.prototype.forEach.call(
      document.querySelectorAll("#settings-body [data-act-account]"),
      function (btn) {
        btn.addEventListener("click", function () {
          var act = btn.dataset.actAccount;
          if (act === "login" || act === "import") openAccountOverlay();
        });
      });
    // Удаление аккаунта - делегированием: список перерисовывается целиком
    // (renderAccountState), прямые слушатели на кнопках «забыть» отвалились.
    var accountBox = document.querySelector(
      "#settings-body [data-account-list]");
    if (accountBox) {
      accountBox.addEventListener("click", function (event) {
        var btn = event.target && event.target.closest
          ? event.target.closest("[data-account-forget]") : null;
        if (!btn) return;
        call("account_forget", { id: btn.dataset.accountForget })
          .then(function (res) {
            toast(res && res.error ? res.error : "Аккаунт забыт");
          });
      });
    }

    bindStorageActions(document.getElementById("settings-body"));
  }

  function bindStorageActions(root) {
    if (!root) return;
    var on = function (selector, handler) {
      Array.prototype.forEach.call(root.querySelectorAll(selector), function (el) {
        el.addEventListener("click", handler);
      });
    };

    on("#storage-add, .storage-add", function () { pickAndAddStorage(); });
    on("#storage-check", function () {
      call("storage_check").then(function () { toast("Проверяем…"); });
    });
    // Клиент меняет путь текстом (§8): проводник сервера ему недоступен.
    on("[data-storage-path-apply]", function (ev) {
      var id = ev.currentTarget.dataset.storagePathApply;
      var row = ev.currentTarget.closest(".storage-row");
      var input = row && row.querySelector("[data-storage-path-input]");
      var path = ((input && input.value) || "").trim();
      if (!path) {
        toast(t("storage.path.none",
                "путь не указан - сервер ничего не проверяет"), true);
        return;
      }
      call("storage_set_path", { id: id, path: path }).then(function (res) {
        if (res && res.error) { toast(res.error, true); return; }
        toast("Переехало файлов: " + res.files + ", найдено на месте: " +
          res.present);
      });
    });
    on("[data-storage-default]", function (ev) {
      call("storage_set_default", { id: ev.currentTarget.dataset.storageDefault })
        .then(function (res) {
          if (res && res.error) toast(res.error, true);
        });
    });
    on("[data-storage-toggle]", function (ev) {
      var id = ev.currentTarget.dataset.storageToggle;
      var storage = findStorage(id);
      call("storage_enable", { id: id, enabled: !(storage && storage.enabled) });
    });
    on("[data-storage-path]", function (ev) {
      var id = ev.currentTarget.dataset.storagePath;
      pickFolder().then(function (path) {
        if (!path) return;
        call("storage_set_path", { id: id, path: path }).then(function (res) {
          if (res && res.error) { toast(res.error, true); return; }
          toast("Переехало файлов: " + res.files + ", найдено на месте: " +
            res.present);
        });
      });
    });
    on("[data-storage-detach]", function (ev) {
      var id = ev.currentTarget.dataset.storageDetach;
      call("storage_preview_detach", { id: id }).then(function (preview) {
        if (!preview || preview.error) {
          toast(preview && preview.error, true);
          return;
        }
        var text = "Отвязать «" + preview.label + "»?\n\n" +
          "Будет забыто файлов: " + preview.files + "\n" +
          "Видео останется без файла («откреплено»): " + preview.detached + "\n" +
          "Будут удалены как локальные (без площадочной личности): " +
          preview.local_deleted + "\n" +
          "Копия в другом хранилище не пострадает: " + preview.kept_elsewhere;
        // Шаг 1: согласие на отвязку (Отмена = ничего не делать).
        if (!confirm(text + "\n\nОтвязать?")) return;
        // Шаг 2: что оставить про саму папку - спрашиваем каждый раз.
        var keepTrace = confirm(
          "Оставить след папки?\n\n" +
          "ОК - оставить след: при следующем добавлении я узнаю папку и " +
          "предложю вернуть её без перекачки.\n" +
          "Отмена - забыть совсем: не останется ничего, восстановление " +
          "будет только обычной переиндексацией.");
        call("storage_detach", { id: id, keep_trace: keepTrace })
          .then(function (res) {
            if (res && res.error) { toast(res.error, true); return; }
            toast("Отвязано «" + res.label + "»: забыто файлов " +
              res.files_removed + (res.kept_trace ? ", след остался" : ""));
          });
      });
    });
    on("[data-storage-restore]", function (ev) {
      call("storage_restore", { id: ev.currentTarget.dataset.storageRestore })
        .then(function (res) {
          if (res && res.error) { toast(res.error, true); return; }
          toast("Возвращено - запустите переиндексацию, чтобы вернуть файлы");
        });
    });
    on("[data-storage-forget]", function (ev) {
      var id = ev.currentTarget.dataset.storageForget;
      if (!confirm("Удалить след папки совсем? Восстановить её после этого " +
                   "получится только обычной переиндексацией.")) return;
      call("storage_forget", { id: id }).then(function (res) {
        if (res && res.error) toast(res.error, true);
      });
    });
  }

  function findStorage(id) {
    return (state.storages || []).filter(function (s) { return s.id === id; })[0];
  }

  function pickFolder() {
    // Ответ - {path} | {cancelled} | {error}: ошибку показываем тостом,
    // отмену принимаем молча. Раньше всё это было «null», и сломанный
    // диалог выглядел как «нажал кнопку и ничего не произошло».
    return call("pick_folder").then(function (res) {
      if (res && res.error) { toast(res.error, true); return null; }
      return res && res.path ? res.path : null;
    });
  }

  function pickAndAddStorage() {
    // Клиент не имеет проводника (§8): путь пишется в поле, сервер решает
    // доступность. Пустое поле названо причиной, а не «тихий отказ».
    if (httpMode()) {
      var input = $("storage-path-new") || $("wizard-path");
      var typed = ((input && input.value) || "").trim();
      if (!typed) {
        toast(t("storage.path.none",
                "путь не указан - сервер ничего не проверяет"), true);
        return;
      }
      addStorageAtPath(typed);
      return;
    }
    pickFolder().then(function (path) {
      if (!path) return;
      addStorageAtPath(path);
    });
  }

  function addStorageAtPath(path) {
    call("storage_add", { path: path }).then(function (res) {
      if (!res) return;
      if (res.error) { toast(res.error, true); return; }
      if (res.hint === "already") {
        toast("Это хранилище уже добавлено");
        return;
      }
      // Папку раньше отвязали: спрашиваем, вернуть ли её. Это и есть
      // «переинициализация» - дальше файлы вернёт обычный скан.
      if (res.hint === "detached" || (res.hint === "known_root" &&
                                      res.storage.status !== "active")) {
        var label = res.storage.label;
        if (confirm("Папка уже была в библиотеке как «" + label + "».\n\n" +
                    "Вернуть её? Файлы восстановятся при переиндексации, " +
                    "без перекачки.")) {
          call("storage_restore", { id: res.storage.id }).then(function (r) {
            if (r && r.error) { toast(r.error, true); return; }
            toast("«" + label + "» возвращено - запустите переиндексацию");
          });
        }
        return;
      }
      // Маркер нашёлся у активного хранилища с другим путём: это переезд
      // (диск переименовали) - предлагаем указать новый путь.
      if (res.hint === "known_root" && res.storage.path !== path) {
        if (confirm("Это хранилище «" + res.storage.label + "», но раньше " +
                    "оно лежало по другому пути:\n" + res.storage.path +
                    "\n\nУказать новый путь? Файлы перепривяжу, ничего " +
                    "не перекачивая.")) {
          call("storage_set_path", { id: res.storage.id, path: path })
            .then(function (r) {
              if (r && r.error) { toast(r.error, true); return; }
              toast("Переехало файлов: " + r.files + ", найдено на месте: " +
                r.present);
            });
        }
        return;
      }
      toast("Хранилище добавлено: " + (res.storage ? res.storage.label : ""));
    });
  }

  function syncViewFromSettings() {
    // Вид/размер плитки - обычные настройки; возвращает true, если что-то
    // изменилось (тогда нужна перерисовка без сброса страниц и выделения).
    var newView = state.settings.view_mode === "grid" ? "grid" : "list";
    var newSize = state.settings.tile_size || "medium";
    var changed = (state.viewMode !== newView) || (state.tileSize !== newSize);
    state.viewMode = newView;
    state.tileSize = newSize;
    return changed;
  }

  function saveSetting(key, value) {
    call("save_setting", { key: key, value: value }).then(function (res) {
      if (!res) return;
      state.settings = res.settings || state.settings;
      state.rev = res.settings_rev;
      applyChrome();       // тема и шрифт применяются сразу (CSS-переменные)
      applyLanguage();     // подписи карточки могли смениться языком
      if (key === "theme") syncThemes();      // битая тема -> дефолт из бэка
      if (key === "language") syncLanguage(); // второй язык + подписи карточки
      if (key === "language" || key === "show_adult_tab") syncAdultTab();
      // Вид библиотеки - тоже настройка, применяем сразу: у следующего
      // опроса rev уже совпадёт, ветка в applySnapshot не сработает.
      var viewChanged = syncViewFromSettings();
      // Скрытие колонки (col_*) меняет шапку, строки и шаблон сетки.
      var colsChanged = /^col_/.test(key);
      // Смена шрифта меняет высоту строк списка (--row-h): виртуализация
      // считает по ней же, поэтому ряды перерисовываем заново.
      var fontChanged = /^font_/.test(key);
      applyViewState();
      renderSettings();
      if (viewChanged || fontChanged) paintGrid();
      if (colsChanged) { syncSortAndCols(); renderGrid(true); }
      toast(t("toast.saved", "Сохранено"));
    }).catch(function (err) { toast("Не удалось сохранить: " + err, true); });
  }

  /* ------------------------------------------------------------------ *
   *  Лог
   * ------------------------------------------------------------------ */

  function appendLogs(lines) {
    if (!lines || !lines.length) return;
    state.logLines = state.logLines.concat(lines);
    if (state.logLines.length > 2000) state.logLines = state.logLines.slice(-2000);
    if ($("log").hidden) return;
    $("log").textContent = state.logLines.join("\n");
    $("log").scrollTop = $("log").scrollHeight;
  }

  /* ------------------------------------------------------------------ *
   *  Добавление источника: A индексация -> B диалог -> C стадии -> D итог
   * ------------------------------------------------------------------ */

  var addOpen = false;       // окно открыл пользователь
  var lastAddFlow = null;
  var addForm = { url: "", mode: "partial", storageId: "", accountId: "",
                  picked: {} };

  var ADD_MODES = [
    ["partial", "Частичная", "Новые видео попадают в индекс, контент выбираете вручную"],
    ["full", "Полная", "Новые видео сразу встают в очередь загрузки"],
    ["manual", "Ручная", "Источник обновляется только по вашей кнопке"]
  ];

  function storageRowHtml() {
    // «Куда качать» видно и до индексации, и при подтверждении: выбор
    // запоминается у источника, его читают синк и режим «Полная».
    var preferred = addForm.storageId || defaultStorageId();
    return '<div class="field-label">Куда качать</div>' +
      '<select id="add-storage" data-storage-select data-prefer="' +
        esc(preferred) + '" ' +
        'aria-label="Хранилище для загрузок этого источника">' +
        storageOptionsHtml(preferred) + "</select>" +
      '<div class="muted">Выбор запоминается у источника: синхронизация ' +
      "и режим «Полная» будут качать именно сюда.</div>";
  }

  function accountRowHtml() {
    // Аккаунт привязывается к источнику: его куки используются при синке
    // этого источника и загрузке его видео. Глобального аккаунта нет.
    var acc = state.account || {};
    var accounts = acc.accounts || [];
    var preferred = addForm.accountId || "";
    var options = ['<option value="">без аккаунта</option>'].concat(
      accounts.map(function (item) {
        return '<option value="' + esc(item.id) + '"' +
          (item.id === preferred ? " selected" : "") + ">" +
          esc(item.label || item.id) + "</option>";
      }));
    return '<div class="field-label">Аккаунт Google</div>' +
      '<select id="add-account" aria-label="Аккаунт для входа на площадку">' +
      options.join("") + "</select>" +
      (accounts.length
        ? '<div class="muted">Куки аккаунта уходят в синк и загрузку ' +
          "только этого источника.</div>"
        : '<div class="muted">Аккаунтов нет: если площадка просит вход ' +
          "(«подтвердите, что вы не бот»), войдите в настройках.</div>");
  }

  function modeRadios(current, name) {
    return '<div class="mode-list">' + ADD_MODES.map(function (mode) {
      return '<label class="mode-item"><input type="radio" name="' + name +
        '" value="' + mode[0] + '"' + (current === mode[0] ? " checked" : "") +
        '><span><b>' + mode[1] + '</b><span class="muted">' + mode[2] +
        "</span></span></label>";
    }).join("") + "</div>";
  }

  function countRow(label, value, note) {
    if (!value && !note) return "";
    return "<tr><td>" + esc(label) + '</td><td class="num"><b>' + esc(value) +
      "</b></td><td class=\"muted\">" + esc(note || "") + "</td></tr>";
  }

  function renderAddFlow(flow) {
    lastAddFlow = flow || lastAddFlow;
    flow = flow || { phase: "idle" };
    var overlay = $("add-overlay");
    // Карточка каталога (auto) добавляется без диалога: её ход виден прямо
    // на карточке, экран «Добавить источник» для неё не открывается.
    overlay.hidden = !(addOpen || (flow.phase !== "idle" && !flow.auto));

    var title = $("add-title");
    var body = $("add-body");
    var html = "";

    if (flow.phase === "fetching") {
      title.textContent = "Индексация источника";
      var fetch = flow.fetch || { got: 0, total: 0 };
      var pct = fetch.total ? Math.round(fetch.got * 100 / fetch.total) : 6;
      html = '<div class="muted">' + esc(flow.url) + "</div>" +
        '<div class="scan-bar"><div class="scan-track">' +
        '<div class="scan-fill" style="width:' + pct + '%"></div></div>' +
        '<div class="scan-text">' +
        (fetch.total ? "Получаем записи " + fetch.got + " / " + fetch.total
                     : "Получаем записи " + fetch.got) +
        " · затем посчитаем, чего в библиотеке ещё нет</div></div>" +
        '<div class="card-actions"><button class="btn" data-act="close">Отмена</button></div>';

    } else if (flow.phase === "confirm") {
      title.textContent = "Точно добавить?";
      var plan = flow.plan || {};
      var counts = plan.counts || {};
      var rows = [
        countRow("Плейлист", 1, plan.exists ? "уже есть - обновится" : "новый"),
        countRow("Авторы", counts.new_channels,
                 counts.known_channels ? "новых, ещё " + counts.known_channels +
                   " уже в индексе" : "новых"),
        countRow("Видео", counts.new_videos,
                 counts.known_videos ? "новых, уже в библиотеке " +
                   counts.known_videos : "новых"),
        countRow("Связи", counts.links_to_create,
                 counts.links_existing ? "создать, уже связано " +
                   counts.links_existing : "создать"),
        countRow("Пропущено", counts.skipped,
                 counts.skipped ? "записей недоступно (приватно/удалено)" : ""),
        countRow("Повторы в списке", counts.dupes, counts.dupes ? "не будут добавлены" : "")
      ].join("");

      var warn = "";
      if (plan.is_mix) {
        warn += '<div class="notice warn">Это микс: YouTube пересобирает его ' +
          "состав почти каждый день.</div>";
      }
      if (counts.skipped) {
        warn += '<div class="notice">' + counts.skipped +
          " записей площадка не отдаёт - они останутся счётчиком, но не станут строками.</div>";
      }

      html = '<div class="add-head"><b>' + esc(plan.title || flow.url) + "</b>" +
        '<div class="muted">' + esc(plan.channel || "") +
        (plan.kind === "uploads" ? " · загрузки канала" : " · плейлист") +
        (plan.item_count ? " · " + plan.item_count + " записей" : "") + "</div></div>" +
        '<table class="table add-counts"><tbody>' + rows + "</tbody></table>" + warn +
        '<div class="field-label">Режим синхронизации</div>' +
        modeRadios(addForm.mode, "add-mode") +
        storageRowHtml() +
        accountRowHtml() +
        '<div class="card-actions">' +
        '<button class="btn" data-act="close">Отмена</button>' +
        '<button class="btn primary" data-act="confirm">Добавить</button></div>';

    } else if (flow.phase === "committing") {
      title.textContent = "Создание в базе";
      html = '<div class="muted">Одна транзакция: падение на любой стадии ' +
        "откатит всё, отмена тоже.</div><ul class=\"stages\">" +
        (flow.stages || []).map(function (stage) {
          var pct = stage.total ? Math.round(stage.current * 100 / stage.total)
            : (stage.state === "done" ? 100 : 0);
          var icon = stage.state === "done" ? "✓"
            : (stage.state === "active" ? "…" : "○");
          var count = stage.total
            ? stage.current + " / " + stage.total
            : (stage.state === "done" ? "готово" : "");
          return '<li class="stage ' + stage.state + '">' +
            '<span class="stage-ico">' + icon + "</span>" +
            '<span class="stage-name">' + esc(stage.title) + "</span>" +
            '<span class="stage-bar"><span class="stage-fill" style="width:' +
            pct + '%"></span></span>' +
            '<span class="stage-count">' + esc(count) + "</span></li>";
        }).join("") + "</ul>" +
        '<div class="card-actions"><button class="btn" data-act="close">Отмена</button></div>';

    } else if (flow.phase === "done") {
      title.textContent = "Готово";
      var result = flow.result || {};
      var stats = result.stats || {};
      var lines = [
        "Плейлист: " + (result.title || "—"),
        "Новых видео: " + (stats.new_videos || 0),
        "Уже было в библиотеке: " + (stats.known_videos || 0),
        "Связей создано: " + (stats.links_to_create || 0),
        "Куда качать: " + (result.storage_label || "по умолчанию"),
        "Аккаунт: " + (result.account_label || "не привязан"),
        (stats.removed ? "Убрано из плейлиста: " + stats.removed : "")
      ].filter(Boolean).map(function (line) {
        return "<li>" + esc(line) + "</li>";
      }).join("");

      html = '<ul class="kv-list">' + lines + "</ul>";

      if (result.mode === "full") {
        html += '<div class="notice ok">В очередь загрузки поставлено: <b>' +
          (result.queued || 0) + "</b>" +
          (result.storage_label ? " → " + esc(result.storage_label) : "") +
          "</div>" +
          '<div class="card-actions">' +
          '<button class="btn" data-act="close">Закрыть</button>' +
          '<button class="btn primary" data-act="queue">К очереди</button></div>';
      } else if (result.picker_total) {
        var shown = (result.picker || []).length;
        html += '<div class="field-label">Что скачать сейчас: <span id="pick-count">0</span>' +
          (result.picker_total > shown ? " (показаны первые " + shown + " из " +
            result.picker_total + ")" : "") + "</div>" +
          '<div class="picker">' + (result.picker || []).map(function (item) {
            return '<label class="pick-row"><input type="checkbox" data-pick="' +
              item.id + '">' +
              '<span class="pick-title">' + esc(item.title || item.key) + "</span>" +
              '<span class="muted">' + humanDuration(item.duration_s) + "</span></label>";
          }).join("") + "</div>" +
          '<div class="card-actions">' +
          '<button class="btn ghost" data-act="pick-all">Выбрать все</button>' +
          '<select data-storage-select data-prefer="' +
            esc(addForm.storageId || defaultStorageId()) +
            '" id="pick-storage" aria-label="Хранилище">' +
            storageOptionsHtml(addForm.storageId || defaultStorageId()) +
          "</select>" +
          '<button class="btn" data-act="close">Позже</button>' +
          '<button class="btn primary" data-act="download" id="pick-go" disabled>Загрузить выбранные</button>' +
          "</div>";
      } else {
        html += '<div class="card-actions">' +
          '<button class="btn primary" data-act="close">Закрыть</button></div>';
      }

    } else if (flow.phase === "error") {
      title.textContent = "Не получилось";
      html = '<div class="notice err">' + esc(flow.error || "Неизвестная ошибка") +
        "</div>";
      var actions = '<button class="btn" data-act="close">Закрыть</button>';
      // Подсказки по причине отказа (kind из gui): площадка сама сказала
      // «недоступно» - повтор не поможет, но файл может быть у участников
      // сети; сеть блокирует площадку - обход/VPN или тот же запрос у сети;
      // анти-бот - вход в аккаунт.
      var kind = flow.error_kind || "";
      if (kind === "unavailable" || kind === "blocked") {
        actions += '<button class="btn ghost" data-act="mesh">' +
          "Запросить у участников сети</button>";
        actions += '<button class="btn ghost" data-act="site">' +
          "Открыть на площадке</button>";
      }
      if (kind === "bot") {
        actions += '<button class="btn ghost" data-act="site">' +
          "Открыть на площадке</button>";
      }
      actions += '<button class="btn primary" data-act="retry">Попробовать снова</button>';
      html += '<div class="card-actions">' + actions + "</div>";

    } else {
      title.textContent = "Добавить источник";
      html = '<label class="field-label" for="add-url">Ссылка на плейлист, канал или видео</label>' +
        '<input type="text" id="add-url" autocomplete="off" spellcheck="false" ' +
        'placeholder="https://youtube.com/playlist?list=… или https://youtube.com/@channel" ' +
        'value="' + esc(addForm.url) + '">' +
        '<div class="muted">Поддерживаются ссылки на плейлист и на канал. ' +
        "Метаданные снимаются до записи в базу, поэтому «Отмена» ничего не стоит.</div>" +
        '<div class="field-label">Режим синхронизации</div>' +
        modeRadios(addForm.mode, "add-mode") +
        storageRowHtml() +
        accountRowHtml() +
        '<div class="card-actions">' +
        '<button class="btn" data-act="close">Отмена</button>' +
        '<button class="btn primary" data-act="run">Индексировать</button></div>';
    }

    body.innerHTML = html;
    bindAdd();
  }

  function bindAdd() {
    var body = $("add-body");
    var urlInput = document.getElementById("add-url");
    if (urlInput) {
      urlInput.addEventListener("input", function () { addForm.url = urlInput.value; });
      urlInput.addEventListener("keydown", function (event) {
        if (event.key === "Enter") runAdd();
      });
      if (addOpen && !addForm.url) setTimeout(function () { urlInput.focus(); }, 50);
    }

    Array.prototype.forEach.call(
      body.querySelectorAll('input[name="add-mode"]'),
      function (radio) {
        radio.addEventListener("change", function () { addForm.mode = radio.value; });
      });

    var addStorage = document.getElementById("add-storage");
    if (addStorage) {
      addStorage.addEventListener("change", function () {
        addForm.storageId = addStorage.value;
      });
    }
    var addAccount = document.getElementById("add-account");
    if (addAccount) {
      addAccount.addEventListener("change", function () {
        addForm.accountId = addAccount.value;
      });
    }

    Array.prototype.forEach.call(body.querySelectorAll("[data-act]"), function (btn) {
      btn.addEventListener("click", function () { addAction(btn.dataset.act); });
    });

    Array.prototype.forEach.call(body.querySelectorAll("[data-pick]"), function (box) {
      box.addEventListener("change", function () {
        if (box.checked) addForm.picked[box.dataset.pick] = true;
        else delete addForm.picked[box.dataset.pick];
        updatePickCount();
      });
    });
    updatePickCount();
  }

  function updatePickCount() {
    var count = Object.keys(addForm.picked).length;
    var label = document.getElementById("pick-count");
    if (label) label.textContent = count;
    var go = document.getElementById("pick-go");
    if (go) {
      go.disabled = !count;
      go.textContent = count ? "Загрузить выбранные (" + count + ")"
                             : "Загрузить выбранные";
    }
  }

  function currentAddStorage() {
    // Значение берём с экрана, а не из addForm: селект всегда показывает
    // конкретную папку, и «не трогал» не должен молча означать «по
    // умолчанию» - что видно, то и сохраняется.
    var sel = document.getElementById("add-storage");
    return sel ? sel.value : addForm.storageId;
  }

  function runAdd() {
    if (!addForm.url.trim()) { toast("Вставьте ссылку", true); return; }
    addForm.storageId = currentAddStorage();
    var payload = { url: addForm.url.trim(), mode: addForm.mode,
                    storage_id: addForm.storageId,
                    account_id: addForm.accountId };
    call("add_start", payload)
      .then(function (res) {
        // PH5: первая возрастная ссылка - явное подтверждение 18+.
        if (res && res.adult_confirm) {
          legalDialog(
            t("dlg.adult.title", "Возрастной контент"),
            t("dlg.add_adult.text",
              "Эта площадка содержит материалы для взрослых. Подтвердите, " +
              "что вам есть 18 лет, вы применяете эти материалы только для " +
              "личного пользования и несёте ответственность за скачиваемое " +
              "(docs/ACCEPTABLE_USE.md)."),
            t("dlg.adult.check", "Мне есть 18 лет - подтверждаю")
          ).then(function (ok) {
            if (!ok) {
              toast(t("toast.adult_denied", "Подтверждение 18+ не получено"), true);
              return;
            }
            adultAccept({ adult: true, aup: true }).then(runAdd);
          });
          return;
        }
        if (res && res.error) {
          // Асинхронный отказ площадки приходит позже - в фазе error
          // диалога, где есть кнопки «запросить у сети» и «открыть на
          // площадке» по причине отказа. Здесь только короткие отказ
          // сиюминутных проверок (ссылка, аккаунт, возраст, очередь).
          toast(res.error, true);
          return;
        }
        addOpen = true;
      });
  }

  function addAction(action) {
    if (action === "close" || action === "cancel") { closeAdd(); return; }
    if (action === "run") { runAdd(); return; }
    if (action === "confirm") {
      addForm.storageId = currentAddStorage();
      call("add_confirm", { mode: addForm.mode,
                            storage_id: addForm.storageId,
                            account_id: addForm.accountId }).then(function (res) {
        if (res && res.error) toast(res.error, true);
      });
      return;
    }
    if (action === "retry") { closeAdd(); setTimeout(openAdd, 60); return; }
    if (action === "mesh") {
      // Явный запрос файла у участников сети (DHT + каталоги участников):
      // файл мог сохраниться у кого-то раньше, даже когда площадка
      // недоступна или видео удалено.
      call("mesh_request_video", { url: addForm.url.trim() })
        .then(function (res) {
          if (res && res.error) toast(res.error, true);
          else toast("Запрос участникам запущен - ход в журнале");
        });
      return;
    }
    if (action === "site") {
      call("open_url", addForm.url.trim());
      return;
    }
    if (action === "queue") { closeAdd(); switchTab("queue"); return; }
    if (action === "pick-all") {
      Array.prototype.forEach.call(
        document.querySelectorAll("#add-body [data-pick]"), function (box) {
          box.checked = true;
          addForm.picked[box.dataset.pick] = true;
        });
      updatePickCount();
      return;
    }
    if (action === "download") {
      var ids = Object.keys(addForm.picked).map(Number);
      var pick = document.getElementById("pick-storage");
      call("enqueue", { ids: ids, storage_id: pick ? pick.value : "" })
        .then(function (res) {
        if (res && res.error) { toast(res.error, true); return; }
        toast("В очередь поставлено: " + (res ? res.queued : 0));
        addForm.picked = {};
        closeAdd();
        switchTab("queue");
      });
    }
  }

  function openAdd() {
    addOpen = true;
    // Результат карточки каталога (auto-флоу) не показывается в диалоге:
    // там своя ссылка, а не добавленное видео - чистим флоу и открываем форму.
    if (lastAddFlow && lastAddFlow.auto) {
      call("add_close").then(function () { renderAddFlow({ phase: "idle" }); });
      return;
    }
    renderAddFlow(lastAddFlow);
  }

  function closeAdd() {
    addOpen = false;
    $("add-overlay").hidden = true;
    call("add_close");
  }

  /* ------------------------------------------------------------------ *
   *  Действия
   * ------------------------------------------------------------------ */

  function startScan() {
    if (!(state.settings.library_roots || []).length) {
      toast("Сначала добавьте папки библиотеки в настройках", true);
      switchTab("settings");
      return;
    }
    call("start_scan").then(function (res) {
      if (res && res.error) toast(res.error, true);
    });
  }

  /* Вкладки: табовая семантика (§5.5, замена №5) - активная вкладка читает
     aria-selected + aria-current + фон/underline (№25), обход стрелками
     кольцевой (APG Tabs), roving tabindex: одна точка Tab на строку вкладок.
     Вкладки площадок динамические, поэтому состояния applies по data-tab. */
  function syncTabs(name) {
    var key = state.tab === "platform" ? state.platformTab : name;
    Array.prototype.forEach.call(document.querySelectorAll(".tab"),
      function (tab) {
        var on = tab.dataset.tab === key;
        tab.classList.toggle("active", on);
        tab.setAttribute("aria-selected", on ? "true" : "false");
        tab.setAttribute("aria-current", on ? "true" : "false");
        tab.tabIndex = on ? 0 : -1;   // roving tabindex (§5.3)
      });
  }

  var TAB_RU = { library: "Библиотека", sync: "Синхронизация",
                 queue: "Очередь", settings: "Настройки",
                 platform: "Площадка" };
  // Ключ подписи вкладки: имя строки, а не «tab.» + имя (словарь проверяется
  // по литеральным ключам, динамическая склейка читалась бы как несуществующий).
  var TAB_KEYS = { library: "tab.library", sync: "tab.sync",
                   queue: "tab.queue", settings: "tab.settings" };

  /* «Где я» (замена №25): текстовый индикатор текущего раздела и области
     библиотеки - виден там, где строка вкладок не помещается целиком. */
  function scopeCaption() {
    var scope = state.scope || { type: "pool" };
    if (scope.type === "pool") return t("ui.where.pool", "весь пул");
    var key = scope.type === "channel" ? "channels"
      : scope.type === "playlist" ? "playlists" : "collections";
    var node = ((state.tree || {})[key] || []).filter(function (item) {
      return item.id === scope.id;
    })[0];
    return (node && (node.name || node.title)) || String(scope.id || "");
  }

  function whereIndicator() {
    var el = $("where-am-i");
    if (!el) return;
    var label = state.tab === "platform"
      ? (platState.label || t("ui.where.platform", "площадка"))
      : t(TAB_KEYS[state.tab] || "", TAB_RU[state.tab] || state.tab);
    var extra = state.tab === "library" ? scopeCaption() : "";
    el.textContent = t("ui.where", "Где я:") + " " + label +
      (extra ? " · " + extra : "");
  }

  function switchTab(name, tabKey) {
    state.tab = name;
    if (name === "platform" && tabKey) state.platformTab = tabKey;
    syncTabs(name);
    ["library", "sync", "queue", "settings", "platform"].forEach(function (panel) {
      var node = $("panel-" + panel);
      if (!node) return;
      node.hidden = panel !== name;
      if (panel === "platform" && name === "platform") {
        // Панель называется активной вкладкой площадки: её id появляется
        // вместе с вкладкой, поэтому aria-labelledby ставит JS.
        var tab = document.getElementById(state.platformTab);
        if (tab) node.setAttribute("aria-labelledby", tab.id);
      }
    });
    whereIndicator();
    if (name === "library") paintGrid();
    // Карточка настроек рисуется из schema+storages: на вкладке её надо
    // перерисовать, иначе виджет хранилищ останется пустым (он рисовался
    // до того, как пришли данные).
    if (name === "settings") renderSettings();
    if (name === "platform") { phLoad(true); phTags(); }
    applyAccess();
  }

  function activateTab(tab) {
    var key = tab.dataset.tab || "";
    if (key.indexOf("pf:") === 0) {
      openPlatform(key.slice(3), tab.dataset.label, tab.dataset.adult === "1",
                   tab.dataset.catalog === "1", tab.dataset.channels === "1");
      return;
    }
    switchTab(key, key);
  }

  /* Кольцевой обход вкладок стрелками (APG Tabs, §5.5): ←→ между вкладками,
     Home/End - первая и последняя. Select на стрелке: табы переключают
     панели, а не открывают новую цель Tab. */
  function bindTabKeyboard() {
    var nav = $("tabs");
    if (!nav) return;
    nav.addEventListener("keydown", function (event) {
      var key = event.key;
      if (key !== "ArrowLeft" && key !== "ArrowRight" &&
          key !== "Home" && key !== "End") return;
      var tabs = Array.prototype.slice.call(nav.querySelectorAll(".tab"));
      if (!tabs.length) return;
      var at = tabs.indexOf(document.activeElement);
      if (at < 0) return;
      var next = key === "ArrowRight" ? at + 1
        : key === "ArrowLeft" ? at - 1
        : key === "Home" ? 0 : tabs.length - 1;
      if (next < 0) next = tabs.length - 1;
      if (next >= tabs.length) next = 0;
      event.preventDefault();
      tabs[next].focus();
      activateTab(tabs[next]);
    });
  }

  /* ------------------------------------------------------------------ *
   *  Вкладки-площадки (P2): одна панель, контекст = platform
   * ------------------------------------------------------------------ */

  var platState = { platform: "", label: "", adult: false, query: "",
                    tag: "", sort: "date:desc",
                    offset: 0, rows: [], total: 0, tags: [] };
  var platTabsJson = "";
  var CAT_MAX_PAGES = 8;    // страховка прогона: не листать бесконечно глубоко
  var catalogState = { platform: "", view: "library", query: "", tag: "",
                       channel: "", mode: "channels", sort: "date:desc",
                       items: [], loading: false, ended: false, partial: false,
                       loaded: false, pollTimer: null, channels: null,
                       pages: 0, nextPage: 1, maxPages: CAT_MAX_PAGES,
                       progress: { done: 0, total: 0, cards: 0 }, stage: "",
                       key: "" };

  function openPlatform(id, label, adult, hasCatalog, hasChannels) {
    platState.platform = id;
    state.platformTab = "pf:" + id;   // вкладка площадки - активная цель табов
    // M15: для взрослой площадки - нейтральная подпись («взрослая
    // площадка») без её имени и доменов; внутренние id не меняются.
    var shown = adult ? (state.adultLabel || ADULT_LABEL_RU) : (label || id);
    platState.label = shown;
    platState.adult = !!adult;
    $("pf-title").textContent = shown +
      (platState.adult ? " · 18+" : "");
    $("ph-search").placeholder = platState.adult
      ? t("ph.site", "Поиск на площадке…")
      : "Поиск на " + shown + "…";
    if ($("cat-search")) {
      $("cat-search").placeholder = platState.adult
        ? t("ph.site", "Поиск на площадке…")
        : "Поиск по " + shown + "…";
    }
    // Сброс каталога при смене площадки
    catalogState.platform = id;
    catalogState.query = "";
    catalogState.tag = "";
    catalogState.channel = "";
    // «Новое от каналов» только там, где есть ленты RSS (YouTube); на
    // остальных площадках режим начинается с трендов.
    catalogState.mode = hasChannels ? "channels" : "trending";
    catalogState.sort = "date:desc";
    catalogState.channels = null;
    var cs = $("cat-search");
    if (cs) cs.value = "";
    if ($("cat-mode")) {
      $("cat-mode").value = catalogState.mode;
      var chOption = $("cat-mode").querySelector('option[value="channels"]');
      if (chOption) chOption.hidden = !hasChannels;
    }
    if ($("cat-sort")) $("cat-sort").value = "date:desc";
    if ($("cat-tags")) { $("cat-tags").hidden = true; $("cat-tags").innerHTML = ""; }
    if ($("cat-channels")) { $("cat-channels").hidden = true; $("cat-channels").innerHTML = ""; }
    catalogState.pages = 0;
    catalogState.nextPage = 1;
    catalogState.items = [];
    catalogState.loaded = false;
    catalogState.ended = false;
    catalogState.partial = false;
    catalogState.progress = { done: 0, total: 0, cards: 0 };
    catalogState.stage = "";
    catalogState.key = "";
    clearTimeout(catalogState.pollTimer);
    catalogState.pollTimer = null;
    catalogState.loading = false;
    if ($("cat-cancel")) $("cat-cancel").hidden = true;
    catBar(null);
    if ($("cat-caption")) $("cat-caption").textContent = "";
    var pfv = $("pf-view");
    if (pfv) {
      // Площадка без каталога (не поддерживается) - переключатель скрыт,
      // вкладка остаётся библиотекой.
      pfv.hidden = !hasCatalog;
      // Сброс сегмента на «Библиотеку» вместе с aria-checked: радио-группа
      // без checked-цели AT не читает (§3.3).
      pfv.querySelectorAll(".seg-btn").forEach(function (x) {
        var on = x.dataset.view === "library";
        x.classList.toggle("active", on);
        x.setAttribute("aria-checked", on ? "true" : "false");
      });
    }
    catalogState.view = "library";
    $("ph-library-wrap").hidden = false;
    $("cat-wrap").hidden = true;
    $("ph-search").hidden = false;
    $("ph-sort").hidden = false;
    if ($("cat-search")) $("cat-search").hidden = true;
    if ($("cat-refresh")) $("cat-refresh").hidden = true;
    if ($("cat-mode")) $("cat-mode").hidden = true;
    if ($("cat-sort")) $("cat-sort").hidden = true;
    if ($("cat-channels")) $("cat-channels").hidden = true;
    switchTab("platform", "pf:" + id);
  }

  function renderPlatformTabs() {
    // Вкладки площадок + доступ к взрослой (M15). Вкладка взрослой
    // площадки НЕ появляется до подтверждения 18+: в интерфейсе нет ни
    // ссылки на площадку, ни её карточек, ни фильтров. Подтверждение -
    // тот же гейт, что в add_start и массовых операциях (app/legal.py).
    return Promise.all([call("platforms_list"), call("adult_tab")])
      .then(function (pair) {
        var res = pair[0];
        var adult = pair[1];
        if (!res || !res.ok) return;
        if (adult && adult.ok) {
          state.adultConfirmed = !!adult.confirmed;
          state.adultVisible = !!adult.visible;
          if (adult.label) state.adultLabel = adult.label;
        }
        var label = state.adultLabel || ADULT_LABEL_RU;
        var list = (res.platforms || []).filter(function (p) {
          // авто: только с контентом; взрослая - только после 18+ и флага
          return p.count > 0 && !p.hidden && (!p.adult || state.adultVisible);
        });
        var json = JSON.stringify({ items: list, adult: state.adultVisible,
                                    label: label });
        if (json === platTabsJson) return;   // перерисовка при изменении
        platTabsJson = json;
        var box = $("platform-tabs");
        box.innerHTML = list.map(function (p) {
          // Нейтральная подпись: без имени площадки и её доменов
          var name = p.adult ? label : p.label;
          return '<button class="tab" id="pf:' + esc(p.id) +
            '" role="tab" tabindex="-1" aria-selected="false"' +
            ' aria-controls="panel-platform" data-tab="pf:' + esc(p.id) +
            '" data-label="' + esc(name) + '" data-adult="' +
            (p.adult ? "1" : "") + '" data-catalog="' +
            (p.catalog ? "1" : "") + '" data-channels="' +
            (p.channels ? "1" : "") + '"' +
            (p.adult ? ' title="' +
              esc(t("adult.tab_note", "Возрастной контент")) + '"' : "") +
            ">" + esc(p.adult ? name + " 18+" : name) + "</button>";
        }).join("");
      Array.prototype.forEach.call(box.querySelectorAll(".tab"),
        function (tab) {
          tab.addEventListener("click", function () {
            openPlatform(tab.dataset.tab.slice(3), tab.dataset.label,
                         tab.dataset.adult === "1",
                         tab.dataset.catalog === "1",
                         tab.dataset.channels === "1");
          });
        });
      // Вкладки появились позже разметки: состояния активной вкладки
      // (aria-selected, roving tabindex) применяются по текущему выбору.
      syncTabs(state.tab);
      whereIndicator();
      applyAccess();
    });
  }

  /* P3: чипсы тегов ОБЩЕЙ библиотеки - межсервисный словарь тегов. */
  function renderLibTags() {
    call("tags_popular", { limit: 40 }).then(function (res) {
      var list = (res && res.ok) ? (res.tags || []) : [];
      if (!list.length) { $("lib-tags").hidden = true; return; }
      var json = JSON.stringify(list);
      if (json === state.libTagsJson) return;
      state.libTagsJson = json;
      var box = $("lib-tags");
      box.hidden = false;
      box.innerHTML = '<button class="btn ghost ph-tag' +
        (state.tag ? "" : " active") + '" data-slug="">все</button>' +
        list.map(function (t) {
          var active = state.tag === t.slug ? " active" : "";
          return '<button class="btn ghost ph-tag' + active +
            '" data-slug="' + esc(t.slug) + '">' + esc(t.name) +
            " (" + t.n + ")</button>";
        }).join("");
    });
  }

  function phLoad(reset) {
    if (reset) { platState.offset = 0; platState.rows = []; }
    var parts = platState.sort.split(":");
    call("list_videos", {
      platform: platState.platform,
      query: platState.query,
      tag: platState.tag,
      order: { col: parts[0], dir: parts[1] },
      offset: platState.offset,
      limit: 100
    }).then(function (res) {
      if (!res || res.error) { toast((res || {}).error || "Ошибка списка", true); return; }
      platState.rows = platState.rows.concat(res.rows || []);
      platState.total = res.total || 0;
      phRender();
    });
  }

  function phRender() {
    var body = $("ph-body");
    var rows = platState.rows.map(function (row) {
      var duration = row.duration_s ? humanDuration(row.duration_s) : "—";
      var date = row.uploaded_at ? String(row.uploaded_at).slice(0, 10) : "—";
      var views = row.view_count != null ? bigCount(row.view_count) : "—";
      return '<tr data-id="' + row.id + '" style="cursor:pointer">' +
        "<td>" + esc(row.title || row.key) + "</td>" +
        '<td class="muted">' + esc(row.channel || "—") + "</td>" +
        "<td>" + esc(duration) + "</td>" +
        "<td>" + esc(date) + "</td>" +
        "<td>" + esc(views) + "</td></tr>";
    }).join("");
    body.innerHTML = rows;
    $("ph-count").textContent = platState.total
      ? "найдено: " + platState.total : "";
    $("ph-empty").hidden = !!platState.rows.length;
    if (!platState.rows.length) {
      $("ph-empty").textContent = "Пока пусто: добавьте видео/канал/плейлист " +
        "ссылкой кнопкой «+ Добавить» — они появятся здесь.";
    }
    $("ph-more").hidden = platState.rows.length >= platState.total;
    phTagsRender();
  }

  function phTagsRender() {
    var box = $("ph-tags");
    var all = '<button class="btn ghost ph-tag' + (platState.tag ? "" : " active") +
      '" data-slug="">все</button>';
    box.innerHTML = all + platState.tags.map(function (t) {
      var active = platState.tag === t.slug ? " active" : "";
      return '<button class="btn ghost ph-tag' + active + '" data-slug="' +
        esc(t.slug) + '">' + esc(t.name) + " (" + t.n + ")</button>";
    }).join("");
  }

  function phTags() {
    call("tags_popular", { platform: platState.platform, limit: 40 })
      .then(function (res) {
        platState.tags = (res && res.ok) ? (res.tags || []) : [];
        phTagsRender();
      });
  }

  /* Мгновенное добавление карточки каталога (CAT-3): без диалога
     «Добавить источник». Gui пишет одиночное видео сразу (add_start с
     auto), ход и причина отказа приходят в add_flow по тике. Одна площадка
     за раз: диалог плейлиста/канала и карточки делят один флоу, поэтому
     очередь карточек ждёт, пока текущее добавление кончится. */
  var catAdd = { queue: [], url: "", phase: "" };

  function catAddItem(it) {
    if (!it || !it.url) { toast("У карточки нет ссылки", true); return; }
    if (it.failed) {
      toast("Это видео недоступно на площадке (удалено, приватное или "
            + "geo-ограничение): повтор не поможет", true);
      return;
    }
    if (it.added) { toast("Уже в библиотеке"); return; }
    if (catAdd.url !== it.url && catAdd.queue.indexOf(it.url) === -1) {
      catAdd.queue.push(it.url);
    }
    catRunAdd();
  }

  function catAddBusy() {
    var flow = lastAddFlow || {};
    return !!catAdd.url || flow.phase === "fetching" || flow.phase === "committing";
  }

  function catRunAdd() {
    if (!catAdd.queue.length || catAddBusy()) return;
    var url = catAdd.queue.shift();
    catAdd.url = url;
    catAdd.phase = "fetching";
    catRender();
    catStart(url);
  }

  function catStart(url) {
    call("add_start", { url: url, auto: true, storage_id: defaultStorageId() })
      .then(function (res) {
        if (res && res.adult_confirm) {
          // PH5: первая возрастная карточка - явное подтверждение 18+,
          // потом тот же url под подтверждением.
          legalDialog(
            t("dlg.adult.title", "Возрастной контент"),
            t("dlg.add_adult.text",
              "Эта площадка содержит материалы для взрослых. Подтвердите, " +
              "что вам есть 18 лет, вы применяете эти материалы только для " +
              "личного пользования и несёте ответственность за скачиваемое " +
              "(docs/ACCEPTABLE_USE.md)."),
            t("dlg.adult.check", "Мне есть 18 лет - подтверждаю")
          ).then(function (ok) {
            if (!ok) {
              catDrop(url, t("toast.adult_denied", "Подтверждение 18+ не получено"));
              return;
            }
            adultAccept({ adult: true, aup: true }).then(function (got) {
              if (!got) {
                catDrop(url, t("toast.adult_denied", "Подтверждение 18+ не получено"));
                return;
              }
              catStart(url);
            });
          });
          return;
        }
        if (res && res.error) {
          if (/уже идёт/.test(res.error)) {
            // Диалог плейлиста или другая карточка заняли флоу: ссылка
            // возвращается в начало очереди и добавится, когда освободится.
            catAdd.queue.unshift(url);
            catAdd.url = "";
            catAdd.phase = "";
            catRender();
            setTimeout(catRunAdd, 400);
            return;
          }
          catDrop(url, res.error);
          return;
        }
        // Запрос пошёл: fetching -> committing -> done/error приходит в
        // add_flow (applySnapshot), подсказки по причине отказа там же.
      })
      .catch(function (err) { catDrop(url, "Не удалось добавить: " + err); });
  }

  function catDrop(url, message) {
    // Отказ до запроса площадки (18+, кривая ссылка, занят): карточка
    // возвращается к кнопке, очередь идёт дальше.
    if (catAdd.url === url) { catAdd.url = ""; catAdd.phase = ""; }
    catAdd.queue = catAdd.queue.filter(function (u) { u !== url });
    toast(message, true);
    catRender();
    setTimeout(catRunAdd, 0);
  }

  function catFlowDone(flow) {
    var url = flow.url || "";
    var res = flow.result || {};
    if (flow.phase === "done") {
      catalogState.items.forEach(function (it) {
        if (it.url === url) it.added = true;
      });
      if (res.already) {
        toast("Уже в библиотеке: " + (res.title || url));
      } else if (res.queued) {
        toast("Добавлено, в очереди загрузки " + res.queued +
              (res.storage_label ? " → «" + res.storage_label + "»" : ""));
      } else {
        toast("Добавлено: метаданные записаны, качаем по кнопке "
              + "(режим «Ручная» в настройках)");
      }
    } else {
      // Причина отказа уже в тексте: sources.failure_message объясняет
      // обход/VPN, вход в аккаунт и запрос у участников сети по kind.
      toast(flow.error || "Не получилось", true);
    }
    if (catAdd.url === url) { catAdd.url = ""; catAdd.phase = ""; }
    catRender();
    setTimeout(catRunAdd, 0);
  }

  function catNotice(kind, message) {
    var empty = $("cat-empty");
    empty.hidden = false;
    var html = esc(message);
    if (kind === "blocked") {
      html += "<br>Площадка недоступна из вашей сети: поможет VPN/прокси. " +
        "Если ссылка известна — вставьте её в «+ Добавить» и запросите файл " +
        "у участников сети Omnistash.";
    }
    var buttons = "";
    if (kind !== "unsupported") {
      buttons += '<button class="btn ghost" data-cat="retry">Повторить</button>';
    }
    if (kind === "empty" || kind === "unsupported") {
      buttons += '<button class="btn ghost" data-cat="search">Поиск по запросу</button>';
    }
    if (buttons) html += "<br>" + buttons;
    empty.innerHTML = html;
    Array.prototype.forEach.call(empty.querySelectorAll("[data-cat]"),
      function (btn) {
        btn.addEventListener("click", function () {
          if (btn.dataset.cat === "search") {
            var input = $("cat-search");
            input.hidden = false;
            input.focus();
            return;
          }
          catLoad({ reset: true, force: true });
        });
      });
  }

  /* Прогон карточек (CAT-4): ключ запроса отличает свой список от чужого,
     смена режима перехватывает идущую загрузку (restart), карточки приходят
     частями, ход показан полосой. Без ключа результат старого прогона
     подмешивался в новый список - «тренды» и «каналы» выглядели перемешанными. */
  function catRequest() {
    var mode = catalogState.tag ? "tag"
      : catalogState.channel ? "channel"
      : catalogState.query ? "search" : catalogState.mode;
    return { mode: mode,
             query: catalogState.tag || catalogState.channel || catalogState.query };
  }

  function catKey() {
    var req = catRequest();
    return catalogState.platform + "|" + req.mode + "|" + req.query;
  }

  function catBar(label) {
    var bar = $("cat-progress");
    if (!bar) return;
    if (!label) { bar.hidden = true; return; }
    var p = catalogState.progress || { done: 0, total: 0, cards: 0 };
    var fill = $("cat-progress-fill");
    var text = $("cat-progress-text");
    var track = $("cat-progress-track");
    bar.hidden = false;
    // total > 0 - итог известен (каналы, кэш): проценты. total = 0 -
    // площадка итог не назвала: анимированная полоса + счётчик карточек.
    var known = p.total > 0;
    fill.className = "scan-fill" + (known ? "" : " indet");
    fill.style.width = known
      ? Math.max(6, Math.min(100, Math.round(p.done * 100 / p.total))) + "%"
      : "100%";
    var cards = p.cards ? " · карточек " + p.cards : "";
    text.textContent = label + (known ? " · " + p.done + " из " + p.total : "") + cards;
    if (track) {
      // AT читает полосу как progressbar: детерминированная - valuenow и
      // valuemax с подписью «получено X из Y»; недетерминированная без
      // valuenow (итог не назван), ход передаёт valuetext со счётчиком
      // карточек (§3.3, §4.4: честных процентов нет).
      if (known) {
        track.setAttribute("aria-valuemax", String(p.total));
        track.setAttribute("aria-valuenow", String(p.done));
        track.setAttribute("aria-valuetext",
          label + " · получено " + p.done + " из " + p.total + cards);
      } else {
        track.removeAttribute("aria-valuemax");
        track.removeAttribute("aria-valuenow");
        track.setAttribute("aria-valuetext", label + cards + " · итог неизвестен");
      }
    }
  }

  function catCaption() {
    var node = $("cat-caption");
    if (!node) return;
    var req = catRequest();
    var names = { channels: "новое от каналов", trending: "тренды",
                  search: "поиск", tag: "тег", channel: "загрузки канала" };
    var bits = [names[req.mode] || req.mode];
    if (req.mode === "channels") {
      bits.push((catalogState.channels || []).length + " каналов");
    }
    bits.push(catalogState.items.length + " карточек");
    if (catalogState.pages && req.mode !== "channels") {
      // Каналы - один проход (ленты), «страницы» там не считают: они
      // относятся к листу площадки (тренды/поиск/тег/загрузки канала).
      bits.push("страниц " + catalogState.pages +
                (catalogState.ended ? "" : " из " + catalogState.maxPages));
    }
    var col = String(catalogState.sort || "date:desc").split(":")[0];
    var sortNames = { date: "по дате", views: "по просмотрам",
                      title: "по названию" };
    bits.push("сортировка " + (sortNames[col] || col) +
              (catalogState.ended && !catalogState.partial
                ? " по списку целиком" : " по загруженным"));
    if (catalogState.partial) {
      // Частичный список: каналы - часть лент не ответила (или прогон
      // отменён), страницы площадки - лист оборван/остановлен.
      bits.push(req.mode === "channels"
        ? "не все каналы прочитаны" : "лист остановлен");
    }
    node.textContent = bits.join(" · ");
  }

  function catLoad(opts) {
    opts = opts || {};
    var req = catRequest();
    var key = catKey();
    catalogState.key = key;
    if (!opts.resume) {
      catalogState.items = [];
      catalogState.pages = 0;
      catalogState.nextPage = 1;
      catalogState.ended = false;
      catalogState.partial = false;
      catalogState.loaded = false;
    }
    catalogState.loading = true;
    // Ход по каналам известен заранее (сколько каналов в списке), поэтому
    // полоса детерминированная сразу, не «анимация до первого ответа».
    var known = req.mode === "channels" ? (catalogState.channels || []).length : 0;
    catalogState.progress = { done: opts.resume ? catalogState.pages : 0,
                              total: known, cards: catalogState.items.length };
    $("cat-empty").hidden = true;
    $("cat-more").hidden = true;
    $("cat-cancel").hidden = false;
    catBar(opts.forSort ? "Дозагружаю для сортировки…"
                        : (opts.resume ? "Догружаю страницы…"
                                       : "Загрузка каталога…"));
    catCaption();        // подпись текущая: режим и сортировка этого прогона
    catRender();
    call("site_catalog", {
      platform: catalogState.platform,
      mode: req.mode,
      query: req.query,
      page: opts.resume ? catalogState.nextPage : 1,
      force: !!opts.force,
      restart: true          // смена режима/поиска не ждёт старого прогона
    }).then(function (res) { catStarted(res, key); });
  }

  function catStarted(res, key) {
    if (!res) { catFail("Каталог не загружен", "empty", key, []); return; }
    if (res.need_adult) {
      catalogState.loading = false;
      $("cat-cancel").hidden = true;
      catBar(null);
      $("cat-grid").innerHTML = "";
      catAdultFlow();
      return;
    }
    if (res.done) {                 // полный кэш - воркер не нужен
      catalogState.loading = false;
      $("cat-cancel").hidden = true;
      catApply(res, key);
      return;
    }
    if (res.running) { catPoll(key); return; }
    catFail(res.error || "Каталог не загружен", res.kind || "empty", key, []);
  }

  function catPoll(key) {
    clearTimeout(catalogState.pollTimer);
    catalogState.pollTimer = setTimeout(function () {
      call("site_catalog_status").then(function (res) {
        if (!res) {
          catalogState.loading = false;
          catBar(null);
          return;
        }
        if (key !== catKey()) {     // режим сменился - этот опрос больше не наш
          catalogState.pollTimer = null;
          catalogState.loading = false;
          $("cat-cancel").hidden = true;
          catBar(null);
          return;
        }
        var stateKey = res.platform + "|" + res.mode + "|" + res.query;
        if (stateKey !== key) {     // перехват: ждём, пока стартует свой прогон
          catPoll(key);
          return;
        }
        catalogState.progress = res.progress || catalogState.progress;
        catalogState.stage = res.stage || "";
        catalogState.pages = res.pages || catalogState.pages;
        if (res.running) {
          if (res.items && res.items.length) {
            // Карточки приходят частями: собранное видно, пока остальное
            // читается (каналы/страницы). Gui уже убрал дубликаты из списка.
            catalogState.items = res.items;
            catalogState.loaded = true;
            catSortApply();
            catTagsRender();
            catRender();
          }
          catBar(catalogState.stage || "Загрузка…");
          catCaption();
          catPoll(key);
          return;
        }
        catalogState.loading = false;
        catalogState.pollTimer = null;
        $("cat-cancel").hidden = true;
        if (res.error) {
          catFail(res.kind === "cancelled" ? "Загрузка остановлена" : res.error,
                  res.kind === "cancelled" ? "cancelled" : (res.kind || "empty"),
                  key, res.items || []);
          return;
        }
        catApply(res, key);
      });
    }, 300);
  }

  function catFail(message, kind, key, items) {
    if (key !== catKey()) return;
    catalogState.loading = false;
    catalogState.pollTimer = null;
    $("cat-cancel").hidden = true;
    catBar(null);
    catalogState.ended = true;
    if (items && items.length) {
      // Отмена/обрыв: карточки, которые уже пришли, остаются в списке.
      catalogState.items = items;
      catalogState.partial = true;
      catalogState.loaded = true;
      catSortApply();
      catTagsRender();
      catRender();
      toast(message + " · показаны " + items.length +
            " карточек, которые уже пришли", true);
      catCaption();
      return;
    }
    catalogState.items = [];
    catalogState.loaded = true;
    $("cat-grid").innerHTML = "";
    catNotice(kind, message);
    catCaption();
  }

  function catTagsRender() {
    // Чипсы из самих карточек: исполнители (клик = поиск площадки по имени)
    // и теги, если площадка их отдаёт на списочной странице.
    var box = $("cat-tags");
    var people = {};
    var tags = {};
    catalogState.items.forEach(function (it) {
      (it.people || []).forEach(function (person) {
        people[person] = (people[person] || 0) + 1;
      });
      (it.tags || []).forEach(function (tag) {
        tags[tag] = (tags[tag] || 0) + 1;
      });
    });
    var top = function (counts) {
      return Object.keys(counts).sort(function (a, b) {
        return counts[b] - counts[a];
      }).slice(0, 18);
    };
    var plist = top(people);
    var tlist = top(tags);
    if (!plist.length && !tlist.length && !catalogState.query && !catalogState.tag) {
      box.hidden = true;
      box.innerHTML = "";
      return;
    }
    var chips = '<button class="btn ghost ph-tag' +
      (!catalogState.query && !catalogState.tag ? " active" : "") +
      '" data-clear="1">все</button>';
    plist.forEach(function (person) {
      var active = catalogState.query === person ? " active" : "";
      chips += '<button class="btn ghost ph-tag' + active +
        '" data-person="' + esc(person) + '">' + esc(person) +
        " (" + people[person] + ")</button>";
    });
    tlist.forEach(function (tag) {
      var active = catalogState.tag === tag ? " active" : "";
      chips += '<button class="btn ghost ph-tag' + active +
        '" data-tag="' + esc(tag) + '">' + esc(tag) + " (" + tags[tag] + ")</button>";
    });
    box.hidden = false;
    box.innerHTML = chips;
  }

  function catSortApply() {
    // Сортировка уже загруженных карточек (в месте, где они лежат).
    var parts = String(catalogState.sort || "date:desc").split(":");
    var col = parts[0];
    var dir = parts[1] === "asc" ? 1 : -1;
    catalogState.items.sort(function (a, b) {
      if (col === "views") return dir * ((a.views || 0) - (b.views || 0));
      if (col === "title") {
        return dir * String(a.title || "").localeCompare(String(b.title || ""), "ru");
      }
      var ad = a.uploaded_at || "", bd = b.uploaded_at || "";
      if (!ad || !bd) return ad ? -1 : (bd ? 1 : 0);  // без даты - в конец
      return dir * String(ad).localeCompare(String(bd));
    });
  }

  function catChannelsRender() {
    // Чипсы каналов человека: «все каналы» = RSS-новое от всех сразу,
    // отдельный канал = страница его загрузок (листается глубже).
    var box = $("cat-channels");
    var list = catalogState.channels || [];
    if (!list.length) {
      box.hidden = true;
      box.innerHTML = "";
      return;
    }
    var chips = '<button class="btn ghost ph-cat' +
      (!catalogState.channel ? " active" : "") + '" data-channel="">' +
      "все каналы</button>";
    list.forEach(function (channel) {
      var key = channel.url || channel.remote_id;
      var active = catalogState.channel === key ? " active" : "";
      chips += '<button class="btn ghost ph-cat' + active +
        '" data-channel="' + esc(key) + '">' +
        esc(channel.title || channel.remote_id) + " (" + channel.n + ")</button>";
    });
    box.hidden = false;
    box.innerHTML = chips;
  }

  function catChannelsLoad() {
    return call("site_catalog_channels", { platform: catalogState.platform })
      .then(function (res) {
        catalogState.channels = (res && res.ok) ? (res.channels || []) : [];
        if (!catalogState.channels.length && catalogState.mode === "channels") {
          // Нечего собирать по каналам - показываем тренды площадки.
          catalogState.mode = "trending";
          var sel = $("cat-mode");
          if (sel) sel.value = "trending";
        }
        catChannelsRender();
      });
  }

  function catApply(res, key) {
    if (key !== catKey()) return;      // режим сменился - чужой итог не нужен
    catalogState.items = res.items || [];
    catalogState.pages = res.pages || catalogState.pages;
    catalogState.nextPage = res.next_page || catalogState.pages + 1;
    catalogState.maxPages = res.max_pages || CAT_MAX_PAGES;
    catalogState.ended = !!res.end || !res.has_more;
    catalogState.partial = !!res.partial;
    catalogState.loaded = true;
    catalogState.progress = res.progress || catalogState.progress;
    catBar(null);
    catSortApply();
    catTagsRender();
    catRender();
    catCaption();
  }

  function markCatalogUnavailable(url) {
    if (!url || !catalogState.items.length) return;
    var hit = false;
    catalogState.items.forEach(function (it) {
      if (it.url === url || (it.video_id && url.indexOf(it.video_id) !== -1)) {
        it.failed = true;
        hit = true;
      }
    });
    if (hit && catalogState.view === "catalog") catRender();
  }

  function catRender() {
    var grid = $("cat-grid");
    var more = $("cat-more");
    if (!catalogState.items.length) {
      grid.innerHTML = "";
      more.hidden = true;
      // Пока прогон идёт, ход говорит полоса - «карточек нет» показывать
      // рано: список просто ещё не наполнен.
      if (catalogState.loading) { $("cat-empty").hidden = true; return; }
      catNotice("empty", "Карточек на этой странице нет");
      return;
    }
    $("cat-empty").hidden = true;
    grid.innerHTML = catalogState.items.map(function (it, i) {
      var dur = it.duration_s ? humanDuration(it.duration_s) : "";
      // Честные метки: карточка страницы без дат и просмотров говорит
      // об этом прямо - иначе сортировка «по просмотрам» выглядит как
      // перемешивание (пустые значения уходят в конец молча).
      var views = it.views != null ? bigCount(it.views) + " просмотров" : "";
      var date = it.uploaded_at ? String(it.uploaded_at).slice(0, 10) : "";
      var people = (it.people || []).slice(0, 2).join(", ");
      var meta = [date || "дата не получена",
                  views || "просмотры не получены",
                  it.author || "",
                  people ? "исполнители: " + people : ""]
        .filter(Boolean).join(" · ");
      var pending = catAdd.url === it.url;
      var action = it.failed
        ? '<span class="muted">недоступно на площадке</span>'
        : it.added
          ? '<span class="muted">В библиотеке</span>'
          : pending
            ? '<span class="muted">' +
              (catAdd.phase === "committing" ? "Записываю…" : "Добавляю…") +
              "</span>"
            : '<button class="btn small cat-add" data-i="' + i + '">+ Добавить</button>';
      // Карточка фокусируема целиком (§3.3): Enter - страница видео на
      // площадке, Space - добавление; обработчик ниже, вложенные контролы
      // не перехватывает.
      return '<div class="cat-card' + (it.added ? " added" : "") +
        (it.failed ? " failed" : "") + (pending ? " adding" : "") +
        '" data-i="' + i + '" tabindex="0">' +
        '<div class="cat-thumb" data-i="' + i + '"' +
        ' title="' + esc(it.title) + '">' +
        (it.thumb ? '<img src="' + esc(it.thumb) + '" loading="lazy" ' +
          'onerror="this.remove()">' : "") +
        (dur ? '<div class="cat-dur">' + esc(dur) + "</div>" : "") +
        "</div>" +
        '<div class="cat-body"><div class="cat-title" data-i="' + i + '">' +
          esc(it.title) + "</div>" +
          '<div class="cat-meta">' + esc(meta) + "</div></div>" +
        '<div class="cat-actions">' + action + "</div>" +
      "</div>";
    }).join("");
    // Прогон догружает страницы внутри воркера (fetch_all) и сортировка
    // работает по всему списку, поэтому авто-листание по прокрутке больше
    // не нужен: кнопка остаётся для оборванного листа и предела страниц.
    var broken = catalogState.partial;
    var capped = !catalogState.ended;
    more.hidden = !(broken || capped);
    var channelsMode = catRequest().mode === "channels";
    more.textContent = broken
      ? (channelsMode ? "Перечитать каналы" : "Догрузить остановленный лист")
      : (channelsMode ? "Перечитать каналы заново"
                      : "Загрузить оставшиеся страницы");
  }

  function catAdultFlow() {
    legalDialog(
      t("dlg.adult.title", "Возрастной контент"),
      t("dlg.catalog_adult.text",
        "Каталог этой площадки содержит материалы для взрослых. Подтвердите, " +
        "что вам есть 18 лет и использование — личное " +
        "(docs/ACCEPTABLE_USE.md)."),
      t("dlg.adult.check", "Мне есть 18 лет - подтверждаю")
    ).then(function (ok) {
      if (!ok) {
        toast(t("toast.adult_denied", "Подтверждение 18+ не получено"), true);
        return;
      }
      adultAccept({ adult: true, aup: true })
        .then(function (got) {
          if (!got) {
            toast(t("toast.adult_denied", "Подтверждение 18+ не получено"), true);
            return;
          }
          catLoad({ reset: true, force: true });
        });
    });
  }

  /* ------------------------------------------------------------------ *
   *  Площадка в отдельном окне (этап D): панель вместо встроенного iframe
   * ------------------------------------------------------------------ */

  /* Площадки отдают X-Frame-Options/CSP, поэтому встроенный <iframe> их
     страницу не загрузит: окно открывается нативным webview-окном рядом с
     приложением (app.browser), а панель показывает захваченный адрес и
     кнопки «Скачать это видео» и «Как источник». Бкенд не поднялся -
     фоллбэк в системный браузер, адрес вставляется руками. */
  var BROWSER_HINT = "Площадка открывается отдельным окном рядом с " +
    "приложением: её страницу встроенный <iframe> не пускает " +
    "(X-Frame-Options/CSP), поэтому Omnistash забирает адрес из окна и " +
    "качает по нему.";

  var browserState = { id: "", mode: "", url: "", label: "", address: "",
                       note: "", fallback: false, open: false, windows: [] };
  var browserPending = { url: "", kind: "", phase: "" };

  function browserTarget() {
    // Ссылка из поля приоритетнее вкладки площадки: человек мог вставить
    // произвольную ссылку или адрес из системного браузера.
    var typed = ($("browser-url").value || "").trim();
    return typed ? { url: typed } : { platform: platState.platform };
  }

  function browserAddressValue() {
    var typed = ($("browser-url").value || "").trim();
    return typed || browserState.address || "";
  }

  function browserRender() {
    var webviewOpen = browserState.open && browserState.mode === "webview";
    $("browser-pick-btn").hidden = !webviewOpen;
    $("browser-close-btn").hidden = !browserState.id;
    // Кнопка системного браузера появляется только когда нативное окно
    // не поднялось: иначе она лишняя (окно работает).
    $("browser-system-btn").hidden = !browserState.fallback;
    var address = browserState.address || "";
    var line = $("browser-address");
    line.hidden = !address && !browserState.note;
    line.textContent = address ? ("адрес: " + address) : (browserState.note || "");
    $("browser-hint").textContent = browserState.fallback
      ? ("webview-окно не поднялось: " + browserState.note + " " + BROWSER_HINT)
      : BROWSER_HINT;
    $("browser-actions").hidden = !browserAddressValue();
    var phases = {
      fetching: "Индексация адреса…",
      committing: "Записываю…",
      confirm: "План готов - подтвердите в диалоге"
    };
    $("browser-pending").textContent = browserPending.url
      ? (phases[browserPending.phase] || "") : "";
    $("browser-url").placeholder = browserState.mode === "system"
      ? "вставьте адрес из браузера…"
      : "ссылка площадки или адрес из окна…";
  }

  function browserApply(result) {
    if (!result || result.error) return;
    var windows = result.windows || [];
    browserState.windows = windows;
    var record = windows.filter(function (w) {
      return w.id === result.id;
    })[0] || (browserState.id ? windows.filter(function (w) {
      return w.id === browserState.id;
    })[0] : null) || windows[0] || null;
    browserState.id = (record || {}).id || browserState.id || "";
    browserState.mode = (record || {}).mode || result.mode || "";
    browserState.url = (record || {}).url || result.url || browserState.url;
    browserState.label = (record || {}).label || browserState.label;
    browserState.open = !!(record && record.open);
    browserState.fallback = !!result.fallback || browserState.mode === "system";
    browserState.note = (record || {}).note || result.note || "";
    if ((record || {}).address) browserState.address = record.address;
    if (result.address !== undefined) browserState.address = result.address;
    if (result.note !== undefined && !result.address) browserState.note = result.note;
    browserRender();
  }

  /* Общий ход для всех действий панели: adult_confirm (P1/PH5) - диалог
     18+, затем повтор того же запроса под подтверждением. */
  function browserStep(name, request) {
    return call(name, request).then(function (res) {
      if (!res) { toast("Omnistash не ответил", true); return null; }
      if (res.adult_confirm) {
        return legalDialog(
          "Возрастной контент",
          "Эта площадка содержит материалы для взрослых. Подтвердите, что вам " +
          "есть 18 лет, вы применяете материалы только для личного пользования " +
          "и несёте ответственность за скачиваемое (docs/ACCEPTABLE_USE.md).",
          "Мне есть 18 лет - подтверждаю"
        ).then(function (ok) {
          if (!ok) {
            toast("Не выполнено: подтверждение 18+ не получено", true);
            return null;
          }
          return call("legal_accept", { adult: true, aup: true })
            .then(function (r2) {
              if (r2 && r2.error) { toast(r2.error, true); return null; }
              return browserStep(name, request);
            });
        });
      }
      if (res.error) { toast(res.error, true); return res; }
      return res;
    });
  }

  function browserOpenWindow(systemMode) {
    var name = systemMode ? "browser_open_system_browser" : "browser_open";
    browserStep(name, browserTarget()).then(function (res) {
      if (!res || res.error) return;
      browserApply(res);
      toast(systemMode ? "Ссылка открыта в системном браузере"
                       : (res.mode === "system"
                          ? "Открыто в системном браузере: " + res.reason
                          : "Окно площадки открыто рядом с приложением"));
    });
  }

  function browserPickAddress() {
    browserStep("browser_address", { id: browserState.id }).then(function (res) {
      if (!res || res.error) return;
      browserApply(res);
      if (res.address) {
        $("browser-url").value = res.address;
        toast("Адрес взят из окна");
      } else {
        toast(res.note || "адрес не получен", true);
      }
    });
  }

  function browserCloseWindow() {
    browserStep("browser_close", { id: browserState.id }).then(function (res) {
      if (!res || res.error) return;
      browserApply(res);
      toast("Окно площадки закрыто: адрес остался");
    });
  }

  function browserAdd(kind) {
    var url = browserAddressValue();
    if (!url) {
      toast("Адрес не взят: нажмите «Забрать адрес» или вставьте адрес из браузера", true);
      return;
    }
    browserPending.url = url;
    browserPending.kind = kind;
    browserPending.phase = "fetching";
    browserRender();
    var request = kind === "video"
      ? { url: url, auto: true, mode: "full", storage_id: defaultStorageId() }
      : { url: url, auto: false };
    browserStep("browser_add_from_address", request).then(function (res) {
      if (!res) { browserDrop(url, "Не добавлено: окно не ответило"); return; }
      if (!res.ok) browserDrop(url, res.error || "Не добавлено");
    });
  }

  function browserDrop(url, message) {
    if (browserPending.url === url) {
      browserPending.url = "";
      browserPending.phase = "";
    }
    toast(message, true);
    browserRender();
  }

  function browserFlowDone(flow) {
    var url = browserPending.url;
    var result = flow.result || {};
    if (flow.phase === "done") {
      if (result.already) {
        toast("Уже в библиотеке: " + (result.title || url));
      } else if (result.queued) {
        toast("Добавлено, в очереди загрузки " + result.queued +
              (result.storage_label ? " → «" + result.storage_label + "»" : ""));
      } else {
        toast("Добавлено: метаданные записаны, качаем по кнопке");
      }
    } else {
      // Причина отказа уже в тексте: sources.failure_message объясняет
      // обход/VPN, вход в аккаунт и запрос у участников по kind.
      toast(flow.error || "Не получилось", true);
    }
    if (browserPending.url === url) {
      browserPending.url = "";
      browserPending.phase = "";
    }
    browserRender();
  }

  function bindPh() {
    var search = $("ph-search");
    var timer = null;
    search.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        platState.query = search.value.trim();
        phLoad(true);
      }, 300);
    });
    $("ph-sort").addEventListener("change", function (ev) {
      platState.sort = ev.target.value;
      phLoad(true);
    });
    $("ph-more").addEventListener("click", function () {
      platState.offset = platState.rows.length;
      phLoad(false);
    });
    $("ph-tags").addEventListener("click", function (ev) {
      var btn = ev.target.closest ? ev.target.closest(".ph-tag") : null;
      if (!btn) return;
      platState.tag = btn.dataset.slug || "";
      phLoad(true);
    });
    $("ph-body").addEventListener("click", function (ev) {
      var tr = ev.target.closest ? ev.target.closest("tr[data-id]") : null;
      if (tr) openDetail(Number(tr.dataset.id));
    });
    // P2: добавление ссылок прямо с вкладки площадки (та же воронка).
    $("pf-add").addEventListener("click", function () { openAdd(); });
    // Каталог
    var pfView = $("pf-view");
    if (pfView) {
      pfView.querySelectorAll(".seg-btn").forEach(function (b) {
        b.addEventListener("click", function () {
          pfView.querySelectorAll(".seg-btn").forEach(function (x) {
            x.classList.remove("active");
            x.setAttribute("aria-checked", "false");
          });
          b.classList.add("active");
          b.setAttribute("aria-checked", "true");
          var v = b.dataset.view;
          catalogState.view = v;
          $("ph-library-wrap").hidden = (v !== "library");
          $("cat-wrap").hidden = (v !== "catalog");
          $("ph-search").hidden = (v !== "library");
          $("ph-sort").hidden = (v !== "library");
          $("cat-search").hidden = (v !== "catalog");
          $("cat-refresh").hidden = (v !== "catalog");
          $("cat-tags").hidden = (v !== "catalog");
          $("cat-mode").hidden = (v !== "catalog");
          $("cat-sort").hidden = (v !== "catalog");
          $("cat-channels").hidden = (v !== "catalog");
          if (v !== "catalog") {
            // Уход из «Каталога»: опрос статуса останавливаем (загрузка
            // воркера безвредна, но её результат не нужен на другой вкладке).
            clearTimeout(catalogState.pollTimer);
            catalogState.pollTimer = null;
            catalogState.loading = false;
            $("cat-cancel").hidden = true;
          }
          if (v === "catalog") {
            // Список каналов решается до запроса: если каналов нет, режим
            // переключается на тренды, и запрос уйдёт именно на них.
            // Площадки без RSS (взрослая площадка, VK) список не спрашивают.
            var openList = catalogState.channels === null &&
              catalogState.mode === "channels"
              ? catChannelsLoad() : Promise.resolve(null);
            openList.then(function () {
              if (!catalogState.loaded) catLoad({ reset: true });
            });
          }
        });
      });
      // Радио-группа (APG radiogroup): стрелки перемещают и выбирают цель;
      // Enter/Space кнопка обрабатывает нативно - click выбирает сегмент.
      pfView.addEventListener("keydown", function (ev) {
        var dir = (ev.key === "ArrowRight" || ev.key === "ArrowDown") ? 1
          : (ev.key === "ArrowLeft" || ev.key === "ArrowUp") ? -1 : 0;
        if (!dir) return;
        var btns = Array.prototype.slice.call(pfView.querySelectorAll(".seg-btn"));
        var cur = btns.indexOf(document.activeElement);
        var next = btns[Math.max(0, Math.min(btns.length - 1, (cur < 0 ? 0 : cur) + dir))];
        if (!next || next === document.activeElement) return;
        next.focus();
        next.click();
        ev.preventDefault();
      });
    }
    var catSearch = $("cat-search");
    if (catSearch) {
      var ctimer = null;
      catSearch.addEventListener("input", function () {
        clearTimeout(ctimer);
        ctimer = setTimeout(function () {
          catalogState.query = catSearch.value.trim();
          catalogState.tag = "";      // поиск человека сбивает фильтр по тегу
          catalogState.channel = "";  // и выбор конкретного канала
          catLoad({ reset: true });
        }, 300);
      });
    }
    $("cat-refresh").addEventListener("click", function () {
      catLoad({ reset: true, force: true });
    });
    $("cat-more").addEventListener("click", function () {
      // Лист оборван (отмена) - прогон заново без кэша; упёрся в предел
      // страниц - догружается с следующей страницы, карточки сохраняются.
      if (catalogState.partial || catalogState.ended) {
        catLoad({ reset: true, force: true });
      } else {
        catLoad({ reset: false, resume: true });
      }
    });
    $("cat-tags").addEventListener("click", function (ev) {
      var btn = ev.target.closest ? ev.target.closest(".ph-tag") : null;
      if (!btn) return;
      if (btn.dataset.clear) {
        catalogState.query = "";
        catalogState.tag = "";
        $("cat-search").value = "";
      } else if (btn.dataset.person) {
        // Исполнитель: поиск площадки по имени (то же поле поиска).
        catalogState.query = btn.dataset.person;
        catalogState.tag = "";
        catalogState.channel = "";
        $("cat-search").value = btn.dataset.person;
      } else {
        catalogState.tag = btn.dataset.tag || "";
      }
      catLoad({ reset: true });
    });
    $("cat-channels").addEventListener("click", function (ev) {
      var btn = ev.target.closest ? ev.target.closest(".ph-cat") : null;
      if (!btn) return;
      // «все каналы» - RSS-новое от всех; конкретный канал - его страница
      // загрузок (листается глубже, но без дат).
      catalogState.channel = btn.dataset.channel || "";
      catalogState.tag = "";
      catalogState.query = "";
      $("cat-search").value = "";
      catLoad({ reset: true });
    });
    $("cat-mode").addEventListener("change", function (ev) {
      catalogState.mode = ev.target.value;
      catalogState.channel = "";
      catalogState.tag = "";
      // Перехват идущей загрузки (restart в gui): тренды и каналы не
      // попадают в один список, переключение не ждёт предыдущий прогон.
      catLoad({ reset: true });
    });
    $("cat-sort").addEventListener("change", function (ev) {
      catalogState.sort = ev.target.value;
      if (catalogState.ended && !catalogState.partial) {
        // Список полный: сортировка по нему мгновенна, без запроса.
        catSortApply();
        catRender();
        catCaption();
        return;
      }
      // Список неполный (обрыв или предел страниц): дозагружаем до конца,
      // чтобы «по просмотрам» сортировало весь список, а не первую страницу.
      catLoad({ reset: true, forSort: true });
    });
    $("cat-cancel").addEventListener("click", function () {
      // Отмена сохраняет карточки, которые уже пришли: gui отдаёт partial,
      // опрос статуса рисует собранное и объясняет, что лист остановлен.
      call("site_catalog_cancel");
    });
    // Каталог: отказ «недоступна на площадке» - одна подпись на клик,
    // клавиатуру и catAddItem (текст в одном месте).
    function catUnavailable(item) {
      if (!item || !item.failed) return false;
      toast("Это видео недоступно на площадке (удалено, приватное или "
            + "geo-ограничение): повтор не поможет", true);
      return true;
    }
    $("cat-grid").addEventListener("click", function (ev) {
      if (!ev.target.closest) return;
      var add = ev.target.closest(".cat-add");
      var open = ev.target.closest(".cat-thumb") || ev.target.closest(".cat-title");
      var node = add || open;
      if (!node) return;
      var item = catalogState.items[Number(node.dataset.i)];
      if (!item) return;
      if (catUnavailable(item)) return;
      if (add) { catAddItem(item); return; }   // + Добавить: видео пишется сразу
      // Обложка/название - как на сайте: страница видео на площадке.
      if (item.url) call("open_url", item.url);
    });
    // Клавиатура карточки (tabindex="0", §3.3): Enter - страница видео,
    // Space - «+ Добавить». Вложенные кнопки/инпуты не перехватываются -
    // для них Enter/Space нативные.
    $("cat-grid").addEventListener("keydown", function (ev) {
      if (ev.key !== "Enter" && ev.key !== " ") return;
      if (!ev.target.closest) return;
      if (ev.target.closest("button, input, select, a")) return;
      var card = ev.target.closest(".cat-card");
      if (!card) return;
      var item = catalogState.items[Number(card.dataset.i)];
      if (!item) return;
      ev.preventDefault();
      if (catUnavailable(item)) return;
      if (ev.key === "Enter") {
        if (item.url) call("open_url", item.url);
        return;
      }
      catAddItem(item);   // Space: added/failed внутри catAddItem
    });
    // P3: фильтр по тегу в общей библиотеке (чипсы перерисовывает poll).
    $("lib-tags").addEventListener("click", function (ev) {
      var btn = ev.target.closest ? ev.target.closest(".ph-tag") : null;
      if (!btn) return;
      state.tag = btn.dataset.slug || "";
      state.libTagsJson = "";         // перерисовать подсветку
      renderGrid(true);
      renderLibTags();
    });

    // Панель площадки (этап D): окно рядом с приложением и адрес из него.
    $("browser-open-btn").addEventListener("click", function () {
      browserOpenWindow(false);
    });
    $("browser-system-btn").addEventListener("click", function () {
      browserOpenWindow(true);
    });
    $("browser-pick-btn").addEventListener("click", browserPickAddress);
    $("browser-close-btn").addEventListener("click", browserCloseWindow);
    $("browser-download-btn").addEventListener("click", function () {
      browserAdd("video");           // одиночное видео: пишется и качается сразу
    });
    $("browser-source-btn").addEventListener("click", function () {
      browserAdd("source");          // плейлист/канал: план в диалоге
    });
    // Enter в поле = «открыть по этой ссылке» (в том числе адрес из браузера).
    $("browser-url").addEventListener("keydown", function (ev) {
      if (ev.key === "Enter") {
        ev.preventDefault();
        browserOpenWindow(false);
      }
    });
    browserRender();
  }

  /* ------------------------------------------------------------------ *
   *  Инициализация
   * ------------------------------------------------------------------ */

  function bind() {
    Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (tab) {
      tab.addEventListener("click", function () { activateTab(tab); });
    });
    // Табовая семантика строки вкладок (§5.5, замена №5): обход стрелками.
    bindTabKeyboard();
    bindPh();
    bindCollections();
    updateCollectionBar();

    // Ширины колонок зависят от ширины окна (≤900px - тесный набор):
    // пересчёт при ресайте, иначе развернутое/свернутое окно помнит бы
    // старый шаблон. Вызов прямой (дешёвый setProperty), без rAF.
    window.addEventListener("resize", function () {
      applyListColumns();
    });

    $("search").addEventListener("input", debounce(function () {
      state.query = $("search").value;
      renderGrid(true);
    }, 260));

    $("status-filter").addEventListener("change", function () {
      state.status = $("status-filter").value;
      renderGrid(true);
    });

    $("rating-filter").addEventListener("change", function () {
      state.ratingMin = $("rating-filter").value;
      renderGrid(true);
    });

    // E0: тип дорожки (аудио/видео) - фильтр toolbar-а; бэк ветит его с
    // настройкой «Показывать аудио» (явный выбор важнее настройки).
    $("media-filter").addEventListener("change", function () {
      state.media = $("media-filter").value;
      renderGrid(true);
    });

    $("grid-body").addEventListener("scroll", function () {
      // Шапка лежит ВНЕ скроллера тела: сдвигаем её вручную, иначе при
      // горизонтальной прокрутке заголовки разъезжаются с колонками.
      $("grid-head").scrollLeft = $("grid-body").scrollLeft;
      if (!paintGrid._raf) {
        paintGrid._raf = requestAnimationFrame(function () {
          paintGrid._raf = 0;
          paintGrid();
        });
      }
    });

    // Клавиатура строк списка (§5.3): строки tabindex="-1" - обходятся
    // стрелками, контейнер остаётся единственной точкой Tab. Enter -
    // карточка, Ctrl+Enter - плеер, Space - выбор (не прокрутка).
    // Home/End - края окна прокрутки: виртуализация рисует только окно.
    $("grid-body").addEventListener("keydown", function (event) {
      if (event.target && event.target.closest &&
          event.target.closest(".row-check, input")) return;  // чекбокс: Space/Enter нативные
      var rows = $("grid-rows");
      var list = Array.prototype.slice.call(rows.querySelectorAll(".row"));
      if (!list.length) return;
      var row = event.target && event.target.closest
        ? event.target.closest(".row") : null;
      var body = $("grid-body");

      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        var step = event.key === "ArrowDown" ? 1 : -1;
        if (row) {
          var next = rows.querySelector('.row[data-i="' +
            (Number(row.dataset.i) + step) + '"]');
          if (next) {
            next.focus();
            next.scrollIntoView({ block: "nearest" });
          } else {
            // Край окна: сдвигаем скролл, перерисовка добавит следующий ряд.
            body.scrollTop += step * rowHeight();
          }
        } else {
          var edge = event.key === "ArrowDown" ? list[0] : list[list.length - 1];
          edge.focus();
          edge.scrollIntoView({ block: "nearest" });
        }
        return;
      }
      if (event.key === "Home" || event.key === "End") {
        event.preventDefault();
        var side = event.key === "Home" ? list[0] : list[list.length - 1];
        side.focus();
        side.scrollIntoView({ block: "nearest" });
        return;
      }
      if (!row) return;
      var id = Number(row.dataset.id);
      if (event.key === "Enter") {
        event.preventDefault();
        if (event.ctrlKey || event.metaKey) playVideo(id);
        else openDetail(id);
      } else if (event.key === " ") {
        // Space по строке - выбор, прокрутка не идёт (preventDefault выше
        // не стоит: default для Space на не-фокусируемом контейнере - скролл).
        event.preventDefault();
        var on = !state.selected.has(id);
        toggleSelected(id, on, row);
        var box = row.querySelector(".row-check");
        if (box) box.checked = on;
      }
    });

    // Вид библиотеки: список/плитка и размер плитки - в настройках,
    // чтобы выбор пережил перезапуск окна.
    $("view-list-btn").addEventListener("click", function () {
      if (state.viewMode !== "list") saveSetting("view_mode", "list");
    });
    $("view-grid-btn").addEventListener("click", function () {
      if (state.viewMode !== "grid") saveSetting("view_mode", "grid");
    });
    Array.prototype.forEach.call(
      document.querySelectorAll("#size-toggle .size-btn"), function (btn) {
        btn.addEventListener("click", function () {
          if (state.tileSize !== btn.dataset.size) {
            saveSetting("tile_size", btn.dataset.size);
          }
        });
      });
    // Сколько колонок плитки поместилось - решает ширина окна, не настройка.
    if (window.ResizeObserver) {
      var lastCols = 0;
      new ResizeObserver(function () {
        if (state.viewMode !== "grid") return;
        var cols = tileCols();
        if (cols === lastCols) return;
        lastCols = cols;
        if (paintGrid._raf) return;
        paintGrid._raf = requestAnimationFrame(function () {
          paintGrid._raf = 0;
          paintGrid();
        });
      }).observe($("grid-body"));
    }

    $("rescan-btn").addEventListener("click", startScan);
    $("stop-scan-btn").addEventListener("click", function () { call("stop_scan"); });

    // Мультивыбор в таблице библиотеки.
    $("sel-clear").addEventListener("click", clearSelection);
    $("sel-download").addEventListener("click", downloadSelection);
    $("sel-bulk").addEventListener("click", openBulk);
    $("bulk-close").addEventListener("click", function () {
      $("bulk-overlay").hidden = true;
    });
    $("mark-close").addEventListener("click", function () {
      $("mark-overlay").hidden = true;
    });
    // M17: операции над папкой целиком - те же эндпоинты, без мультивыбора.
    $("col-download").addEventListener("click", downloadSelection);
    $("col-ops").addEventListener("click", openBulk);
    $("col-purge").addEventListener("click", purgeCollection);
    $("sel-move").addEventListener("click", openMigrate);
    $("migrate-close").addEventListener("click", function () {
      // Идёт перенос - закрыть окно нельзя: процесс должен быть виден.
      if (state.migrate && state.migrate.running) {
        toast("Перенос идёт - остановите его или дождитесь конца", true);
        return;
      }
      $("migrate-overlay").hidden = true;
    });
    $("sel-storage").addEventListener("change", function () {
      state.selStorage = $("sel-storage").value;
    });
    // Шапка списка пересобирается (сортировка, скрытие колонок), поэтому
    // и сортировка, и «выбрать всё» живут делегированием на контейнере.
    $("grid-head").addEventListener("click", function (event) {
      var head = event.target && event.target.closest
        ? event.target.closest("[data-col]") : null;
      if (head) toggleSort(head.dataset.col);
    });
    $("grid-head").addEventListener("keydown", function (event) {
      if (event.key !== "Enter" && event.key !== " ") return;
      var head = event.target && event.target.closest
        ? event.target.closest("[data-col]") : null;
      if (head) { event.preventDefault(); toggleSort(head.dataset.col); }
    });
    $("grid-head").addEventListener("change", function (event) {
      if (!event.target || event.target.id !== "sel-all") return;
      var on = event.target.checked;
      Array.prototype.forEach.call(
        document.querySelectorAll("#grid-rows .row-check"), function (box) {
          box.checked = on;
          toggleSelected(Number(box.dataset.id), on, box.closest(".row"));
        });
    });
    // Остановка обхода метаданных (прогресс-бар в этой же панели).
    $("refresh-stop-btn").addEventListener("click", function () {
      call("refresh_meta_stop");
    });

    // Стартовый выбор хранилища.
    $("wizard-pick").addEventListener("click", function () {
      pickAndAddStorage();
    });
    // Клиент: путь пишется текстом (§8), доступность решает сервер.
    $("wizard-path-btn").addEventListener("click", function () {
      pickAndAddStorage();
    });
    $("wizard-later").addEventListener("click", function () {
      state.wizardDismissed = true;
      updateWizard();
      switchTab("settings");
    });

    // Сверка: копии файлов и «похоже на переезд».
    $("dedupe-btn").addEventListener("click", openDedupe);
    $("dedupe-note-btn").addEventListener("click", openDedupe);
    $("dedupe-close").addEventListener("click", function () {
      $("dedupe-overlay").hidden = true;
    });

    // Переупаковка по шаблону (область = выделение или текущий фильтр).
    $("repack-btn").addEventListener("click", openRepack);
    $("repack-close").addEventListener("click", function () {
      if (state.repack && state.repack.running) {
        toast("Переупаковка идёт - остановите её или дождитесь конца", true);
        return;
      }
      $("repack-overlay").hidden = true;
    });

    // Журнал: в памяти окна и файлом на диске.
    $("log-open").addEventListener("click", function () {
      call("open_log").then(function (res) {
        if (!res) return;
        if (res.error) { toast(res.error, true); return; }
        toast("Журнал: " + res.path);
      });
    });

    // Проверка целостности: сверка файлов с хешем в индексе.
    $("verify-btn").addEventListener("click", runVerify);
    $("verify-repair-btn").addEventListener("click", repairBroken);
    $("verify-close-btn").addEventListener("click", function () {
      $("verify-note").hidden = true;
    });

    // Установка ffmpeg: overlay живёт по снимку, кнопки - делегированием.
    // Закрытие в любом виде (✕, «Отмена», «Закрыть») гасит стартовое
    // предложение до перезапуска - не навязываемся в одной сессии.
    function dismissFfmpegOffer() {
      state.ffmpegOfferDismissed = true;
      $("ffmpeg-overlay").hidden = true;
    }
    $("ffmpeg-close").addEventListener("click", dismissFfmpegOffer);
    // Участники (B1): кнопки диалога - делегированием (тело перерисовывается).
    $("peer-close").addEventListener("click", function () {
      $("peer-overlay").hidden = true;
    });
    $("peer-body").addEventListener("click", function (event) {
      var btn = event.target && event.target.closest
        ? event.target.closest("[data-peer]") : null;
      if (!btn) return;
      var action = btn.dataset.peer;
      if (action === "nick-save") {
        var nick = ($("peer-nick") || {}).value || "";
        call("save_setting", { key: "mesh_nick", value: nick })
          .then(function (res) {
            if (res && res.error) { toast(res.error, true); return; }
            toast("Ник сохранён" +
              (state.settings.mesh_enabled ? " и объявлен в каталоге" : ""));
            openPeerOverlay();       // перечитать профиль (мог измениться)
          });
        return;
      }
      if (action === "find") {
        peerState.query = ($("peer-query") || {}).value || "";
        peerState.busy = true;
        peerState.error = null;
        renderPeerBody();
        call("nick_search", { query: peerState.query }).then(function (res) {
          peerState.busy = false;
          if (!res || res.error) {
            peerState.error = res && res.error ? res.error : "Поиск не удался";
            peerState.results = null;
          } else {
            peerState.results = res.results || [];
            peerState.found = res.found || 0;
          }
          renderPeerBody();
        }).catch(function () {
          peerState.busy = false;
          peerState.error = "Поиск не удался (сеть)";
          renderPeerBody();
        });
        return;
      }
      if (action === "probe") {
        var addr = btn.dataset.addr;
        call("nick_probe", { addr: addr, pubkey: btn.dataset.pub })
          .then(function (res) {
            peerState.probes[addr] = (res && res.error)
              ? { error: res.error } : (res || { error: "нет ответа" });
            renderPeerBody();
          });
        return;
      }
      if (action === "trust-verify" || action === "trust-revoke" ||
          action === "trust-restore" || action === "trust-forget") {
        var trustOp = action.replace("trust-", "");
        var trustKey = btn.dataset.pub;
        if (trustOp === "verify" &&
            !confirm("Вы сверили отпечаток этого устройства лично (или по " +
              "видеосвязи)?\n\nПодтверждение - ваше решение: программа " +
              "сама личность доказать не может, она только запомнит " +
              "отметку.")) return;
        if (trustOp === "revoke" &&
            !confirm("Отозвать доверие устройству?\n\nЕго манифесты и " +
              "файлы перестанут приниматься при восстановлении (включая " +
              "будущие).")) return;
        if (trustOp === "forget" &&
            !confirm("Забыть устройство совсем?\n\nПри новом контакте оно " +
              "вернётся как запомненное автоматически (TOFU).")) return;
        call("trust_op", { op: trustOp, pubkey: trustKey })
          .then(function (res) {
            if (res && res.error) { toast(res.error, true); return; }
            toast("Готово");
            openPeerOverlay();       // перечитать список устройств
          });
        return;
      }
      if (action === "trust-label") {
        var labelRow = btn.closest(".peer-row");
        var labelInput = labelRow
          ? labelRow.querySelector("input[data-peer-label]") : null;
        call("trust_op", { op: "label", pubkey: btn.dataset.pub,
                           label: (labelInput || {}).value || "" })
          .then(function (res) {
            if (res && res.error) { toast(res.error, true); return; }
            openPeerOverlay();
          });
        return;
      }
      if (action === "doctor") {
        call("device_doctor", { pubkey: btn.dataset.pub }).then(function (res) {
          if (res && res.error) { toast(res.error, true); return; }
          confirm((res && res.report) || "Отчёт пуст");
        });
        return;
      }
      if (action === "trust-sas") {
        var sasAddr = btn.dataset.addr || "";
        if (!sasAddr) {
          toast("Нет адреса устройства - сначала проверьте адрес", true);
          return;
        }
        var sasRow = btn.closest(".peer-row");
        var fmtSel = sasRow
          ? sasRow.querySelector("[data-peer-format]") : null;
        var method = (fmtSel || {}).value || "words";
        call("trust_sas_begin", { addr: sasAddr, method: method })
          .then(function (res) {
            if (res && res.error) { toast(res.error, true); return; }
            var text;
            if (res.method === "icons" && res.shown_svg) {
              text = "8 иконок (рисунок в строке устройства)";
              var box = document.createElement("div");
              box.className = "field-hint";
              box.innerHTML = (res.shown_svg || []).map(function (svg) {
                return svg.replace('width="64"', 'width="28"')
                          .replace('height="64"', 'height="28"');
              }).join(" ");
              if (sasRow && sasRow.firstElementChild) {
                sasRow.firstElementChild.appendChild(box);
              }
            } else {
              text = (res.shown || []).join
                ? (res.shown || []).join(" ") : String(res.shown || "");
            }
            var ok = confirm("Ваша сверка «" + method + "» - сверьте " +
              "ГОЛОСОМ с собеседником (его сверка - на его устройстве):\n\n" +
              "    " + text + "\n\nСовпали?\nOK = подтвердить " +
              (res.fingerprint || ""));
            if (!ok) { toast("Сверка отменена - устройство не подтверждено"); return; }
            call("trust_sas_confirm", { pubkey: res.pubkey }).then(function (fin) {
              if (fin && fin.error) { toast(fin.error, true); return; }
              toast("Устройство подтверждено сверкой");
              openPeerOverlay();
            });
          });
        return;
      }
      if (action === "catalog-refresh") {
        peerState.busy = true;
        renderPeerBody();
        call("catalog_refresh").then(function (res) {
          peerState.busy = false;
          if (res && res.error) { toast(res.error, true); renderPeerBody(); return; }
          toast("Каталогов обновлено: " + ((res || {}).fetched || []).length);
          openPeerOverlay();
        }).catch(function () {
          peerState.busy = false;
          toast("Обновление каталогов не удалось (сеть)", true);
          renderPeerBody();
        });
        return;
      }
      if (action === "catalog-list") {
        peerState.catalogQuery = ($("catalog-query") || {}).value || "";
        call("catalog_list", { query: peerState.catalogQuery })
          .then(function (res) {
            peerState.catalogRows = (res && res.rows) || [];
            renderPeerBody();
          });
        return;
      }
      if (action === "catalog-friend") {
        if (!confirm("Забрать файл у друга по ЕГО строке?\n\n" +
              "Это чужая строка: в ваш индекс она НЕ заводится, файл " +
              "ляжет с пометкой происхождения (origin=friend). Хеш " +
              "берётся из подписанного манифеста друга и сверяется " +
              "по sha256 после переноса.")) return;
        call("catalog_restore_friend", { remote_id: btn.dataset.remote,
                                         origin: btn.dataset.origin,
                                         addr: btn.dataset.addr,
                                         title: btn.dataset.title })
          .then(function (res) {
            if (res && res.error) { toast(res.error, true); return; }
            toast("Забор у друга запущен: " + ((res || {}).title || ""));
          });
        return;
      }
      if (action === "catalog-restore") {
        if (!confirm("Восстановить файл у участника?\n\nПуть привычный: " +
              "манифесты -> стоп-лист -> перенос -> sha256 -> структура.")) return;
        call("catalog_restore", { remote_id: btn.dataset.remote,
                                  origin: btn.dataset.origin,
                                  addr: btn.dataset.addr })
          .then(function (res) {
            if (res && res.error) { toast(res.error, true); return; }
            toast("Запрос у участника запущен: " + ((res || {}).title || ""));
          });
        return;
      }
      if (action === "wh-setup") {
        if (!confirm("Поставить magic-wormhole в отдельное окружение?\n\n" +
              "Первый раз качает пакеты (минуты); ход - в журнал.")) return;
        call("wormhole_setup").then(function (res) {
          if (res && res.error) { toast(res.error, true); return; }
          toast("Установка запущена - смотрите журнал");
          setTimeout(function () { call("wormhole_status").then(
            function (st) { peerState.wormhole = st || null; renderPeerBody(); });
          }, 3000);
        });
        return;
      }
      if (action === "wh-send") {
        var whPath = ($("wh-send-path") || {}).value || "";
        if (!whPath) { toast("Укажите путь к файлу", true); return; }
        if (!confirm("Отправить файл по коду wormhole?\n\nКод появится в " +
              "журнале - передайте его собеседнику.")) return;
        var whDoSend = function () {
          call("wormhole_send", { path: whPath }).then(function (res) {
            if (res && res.error) { toast(res.error, true); return; }
            if (res && res.need_confirm) {
              // LEG-3: первая передача - предупреждение о правах.
              if (!confirm(res.need_confirm)) {
                toast("Отправка отменена");
                return;
              }
              call("legal_accept", { first_send: true }).then(whDoSend);
              return;
            }
            toast("Отправка запущена - код в журнале");
            openPeerOverlay();
          });
        };
        whDoSend();
        return;
      }
      if (action === "wh-receive") {
        var whCode = ($("wh-code") || {}).value || "";
        if (!whCode) { toast("Укажите код передачи", true); return; }
        call("wormhole_receive", { code: whCode }).then(function (res) {
          if (res && res.error) { toast(res.error, true); return; }
          toast("Приём запущен - итог в журнале");
          openPeerOverlay();
        });
      }
    });
    $("ffmpeg-body").addEventListener("click", function (event) {
      var btn = event.target && event.target.closest
        ? event.target.closest("[data-ffmpeg]") : null;
      if (!btn) return;
      var action = btn.dataset.ffmpeg;
      if (action === "close") { dismissFfmpegOffer(); return; }
      if (action === "install") {
        call("ffmpeg_start").then(function (res) {
          if (res && res.error) toast(res.error, true);
        });
        return;
      }
      if (action === "stop") call("ffmpeg_stop");
    });
    $("ffmpeg-note-btn").addEventListener("click", openFfmpegOverlay);
    $("ffmpeg-note-close").addEventListener("click", function () {
      state.ffmpegNoteDismissed = true;
      $("ffmpeg-note").hidden = true;
    });

    // Аккаунт Google: оверлей входа и подсказка в очереди.
    $("account-close").addEventListener("click", function () {
      $("account-overlay").hidden = true;
    });
    $("account-body").addEventListener("click", function (event) {
      var btn = event.target && event.target.closest
        ? event.target.closest("[data-account-act]") : null;
      if (!btn) return;
      var action = btn.dataset.accountAct;
      if (action === "close") { $("account-overlay").hidden = true; return; }
      if (action === "import") { importCookies(); return; }
      if (action === "oauth") { startOAuth(); return; }
      if (action === "oauth-status") { refreshOAuth(); return; }
      if (action === "oauth-forget") { forgetOAuth(); return; }
    });
    $("bot-note-btn").addEventListener("click", function () {
      switchTab("settings");
    });
    $("bot-note-close").addEventListener("click", function () {
      state.botNoteDismissed = true;
      $("bot-note").hidden = true;
    });

    $("queue-start-btn").addEventListener("click", function () {
      call("queue_start").then(function (res) {
        if (res && res.error) toast(res.error, true);
      });
    });
    $("queue-stop-btn").addEventListener("click", function () { call("queue_stop"); });
    $("queue-retry-btn").addEventListener("click", function () {
      // M13: attempt_chain=True - «попробовать другую дорогу» (цепочка дорог
      // выкачки проходит список заново); флаг читается как обычный checkbox.
      var chain = !!$("queue-chain").checked;
      call("queue_retry", { attempt_chain: chain }).then(function (res) {
        if (!res) return;
        if (res.error) { toast(res.error, true); return; }
        var retried = res.retried || 0;
        toast("В очередь возвращено: " + retried + " · " +
          (res.attempt_chain
            ? t("queue.chain.on", "другая дорога прогоняется заново")
            : t("queue.chain.off", "прежная выигравшая дорога площадки")));
      });
    });

    $("sync-all-btn").addEventListener("click", function () {
      call("sync_start").then(function (res) {
        if (res && res.error) toast(res.error, true);
        else switchTab("sync");
      });
    });
    $("sync-stop-btn").addEventListener("click", function () { call("sync_stop"); });
    // Синк одного источника: строки пересобираются, поэтому делегирование.
    $("sources-body").addEventListener("click", function (event) {
      var btn = event.target && event.target.closest
        ? event.target.closest("[data-sync-src]") : null;
      if (!btn) return;
      call("sync_start", { source_id: Number(btn.dataset.syncSrc) })
        .then(function (res) {
          if (!res) return;
          if (res.error) { toast(res.error, true); return; }
          toast("Синхронизация источника запущена");
        });
    });
    $("sync-queue-btn").addEventListener("click", function () {
      var pick = document.getElementById("sync-storage");
      call("sync_queue_new", { storage_id: pick ? pick.value : "" })
        .then(function (res) {
          if (res && res.error) { toast(res.error, true); return; }
          toast("В очередь поставлено: " + (res ? res.queued : 0));
          switchTab("queue");
        });
    });

    $("add-btn").addEventListener("click", function () {
      addOpen = true;
      renderAddFlow(lastAddFlow);
    });
    $("add-close").addEventListener("click", closeAdd);
    // Клик мимо карточки закрывает диалог - как в других оверлеях (плюс Esc).
    $("add-overlay").addEventListener("click", function (event) {
      if (event.target === $("add-overlay")) closeAdd();
    });

    $("detail-close").addEventListener("click", function () { $("detail-overlay").hidden = true; });
    $("detail-overlay").addEventListener("click", function (event) {
      if (event.target === $("detail-overlay")) $("detail-overlay").hidden = true;
    });

    $("log-toggle").addEventListener("click", function () {
      var log = $("log");
      log.hidden = !log.hidden;
      $("log-toggle").textContent = log.hidden ? "Журнал" : "Скрыть журнал";
      if (!log.hidden) {
        log.textContent = state.logLines.join("\n");
        log.scrollTop = log.scrollHeight;
      }
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        $("detail-overlay").hidden = true;
        closeAdd();
      }
      if (event.key === "F5" || (event.ctrlKey && event.key.toLowerCase() === "r")) {
        event.preventDefault();
        renderGrid(true);
      }
    });
  }

  /* Снимок карточки и вида: отдельно от boot, потому что после удачной
     привязки прав стало больше - карточка без get_initial не рисуется, и
     клиент, привязавшийся позже, остался бы с пустой карточкой
     («настроек нет») вместо схемы (§8). */
  function loadInitial() {
    return call("get_initial").then(function (data) {
      if (!data) return;
      state.settings = data.settings || {};
      state.schema = data.schema || [];
      state.rev = data.settings_rev;
      applyChrome();      // тема + шрифт до первого рисования страниц
      applyLanguage();    // русские подписи разметки до языка из бэка
      $("version").textContent = "Omnistash " + (data.version || "");
      renderSettings();
      // Вид и выбор вкладки - состояние страницы: табовые атрибуты и «где я»
      // применяются по текущему выбору (вкладки площадки ещё не пришли).
      syncTabs(state.tab);
      whereIndicator();
      // Шапка и шаблон сетки живут по настройкам (sort_col/col_*): до
      // первого тика rev уже выровнен, ветка в applySnapshot не сработает.
      syncViewFromSettings();
      syncSortAndCols();
      renderGrid(true);
      applyAccess();
      // M15: темы, второй язык и доступ к вкладке взрослой площадки
      // приходят отдельными запросами (schema и settings уже получены).
      syncThemes();
      syncLanguage();
      syncAdultTab();
    });
  }

  function boot() {
    bind();
    bindPairBox();      // поле кода привязки: доступно без права (§5)
    // Права ключа читаем до первого рисования: недоступные цели подписываются
    // сразу, а не после 403 на кнопке (§4, §8).
    fetchAccess();
    loadInitial();
    setInterval(tick, POLL_MS);
    tick();
  }

  /* ------------------------------------------------------------------ *
   *  Превью в браузере: если сервер не открыл страницу - рисуем выдуманными
   *  данными, чтобы разметку можно было смотреть без запуска приложения.
   * ------------------------------------------------------------------ */

  function installPreview() {
    if (mock || http) return;
    var fixtures = {
      total: 5, by_status: { known: 3, downloaded: 2, queued: 0 },
      downloaded: 2, queued: 0, playlists: 1, channels: 2, files: 2, bytes: 512000000
    };
    var rows = [
      { id: 1, key: "youtube:aaa111bbb22", title: "Ночной дождик", status: "downloaded",
        status_label: "скачано", duration_s: 3725, uploaded_at: "2025-01-14",
        channel: "Автор А", size: 240000000, user_rating: 5, has_thumb: true,
        view_count: 182000, like_count: 4310, comment_count: 152,
        synced_at: "2026-10-10T21:04:00",
        watched_at: "2026-01-02T10:00:00",
        media_kind: "video", media_label: "видео" },
      { id: 2, key: "youtube:ccc333ddd44", title: "Утренний туман", status: "known",
        status_label: "в индексе", duration_s: 130, uploaded_at: "2024-11-02",
        channel: "Автор Б", size: 0, user_rating: 0, watched_at: null,
        view_count: 9400, like_count: 210, comment_count: 7,
        synced_at: "2026-10-10T21:04:00", has_thumb: false,
        media_kind: "video", media_label: "видео" },
      { id: 3, key: "youtube:eee555fff66", title: "Долгая дорога", status: "downloaded",
        status_label: "скачано", duration_s: 540, uploaded_at: "2023-06-30",
        channel: "Автор А", size: 272000000, user_rating: 3, watched_at: null,
        view_count: 45000, like_count: 980, comment_count: 44,
        synced_at: "2026-09-30T08:12:00", has_thumb: true,
        media_kind: "video", media_label: "видео" },
      { id: 4, key: "local:abc", title: "Файл без личности", status: "downloaded",
        status_label: "скачано", duration_s: 61, uploaded_at: null,
        channel: null, size: 0, user_rating: 0, watched_at: null,
        view_count: null, like_count: null, comment_count: null,
        synced_at: null, has_thumb: false,
        media_kind: "video", media_label: "видео" },
      { id: 5, key: "youtube:ggg777hhh88", title: "Снятый клип", status: "missing",
        status_label: "файл пропал", duration_s: 200, uploaded_at: "2022-02-02",
        channel: "Автор В", size: 0, user_rating: 0, watched_at: null,
        view_count: 1500000, like_count: null, comment_count: 89,
        synced_at: null, has_thumb: false,
        media_kind: "video", media_label: "видео" },
      { id: 6, key: "youtube:hhh111iii22", title: "Архивное видео",
        status: "unavailable", status_label: "удалено на площадке",
        duration_s: 300, uploaded_at: "2021-05-05", channel: "Автор А",
        size: 99000000, user_rating: 0, watched_at: null,
        view_count: 42000, like_count: 900, comment_count: 55,
        synced_at: "2026-10-10T21:04:00", has_thumb: false,
        media_kind: "video", media_label: "видео" },
      // E0: аудио-строка (mp3 со стоящим на диске файлом): обложка из тега,
      // метки ffprobe получены; карточка показывает битрейт/частоту/каналы.
      { id: 7, key: "local:m4a-def", title: "Джазовый мик", status: "downloaded",
        status_label: "скачано", duration_s: 254, uploaded_at: null,
        channel: null, size: 8200000, user_rating: 0, watched_at: null,
        view_count: null, like_count: null, comment_count: null,
        synced_at: null, has_thumb: true,
        media_kind: "audio", media_label: "аудио" }
    ];
    // M17: коллекции-папки в превью (id строк из rows выше): панель папки и
    // массовые операции должны быть проверяемы без бэка.
    var mockCollections = [
      { id: 7, name: "Избранное", items: [1, 3, 5] },
      { id: 8, name: "На потом", items: [2] }
    ];
    var mockCollectionNext = 9;
    function mockCollection(id) {
      return mockCollections.filter(function (c) { return c.id === Number(id); })[0] || null;
    }
    function mockCollectionView(c) {
      return { id: c.id, name: c.name, total: c.items.length,
               created_at: "2026-10-06T12:00:00" };
    }
    function mockBulkIds(req) {
      // Группа: ids мультивыбора ИЛИ папка целиком - как в настоящем бэке.
      var ids = (req || {}).ids;
      if (ids) return ids.slice();
      var col = mockCollection((req || {}).collection_id);
      return col ? col.items.slice() : [];
    }
    var settings = {
      library_roots: [{ path: "D:\\видео\\библиотека", recursive: true, enabled: true }],
      default_storage_id: "st_preview1",
      default_sync_mode: "partial", sidecar_mode: "embed", compute_hash: true,
      sync_depth: "full",
      // Колонки списка: по умолчанию включены только основные, остальные -
      // по гейтам col_* (та же схема, что app/settings_schema.py).
      col_media: false, col_size: false, col_views: false, col_likes: false,
      col_comments: false, col_sync: false, col_tags: false,
      show_audio: true,          // E0: по умолчанию включена
      sort_col: "", sort_dir: "desc",
      tabs_hidden: "",
      mesh_enabled: false, mesh_peers: "", mesh_port: 1000, mesh_upnp: true,
      mesh_encrypt: false, mesh_mdns: true, mesh_strict: false, mesh_nick: "",
      mesh_max_mb: 10, mesh_rate_mbit: 10,
      relay_enabled: false, relay_daily_mb: 1024, relay_daily_files: 10,
      relay_monthly_mb: 20480,
      // SV-C S1: доступ по HTTPS - те же ключи и значения по умолчанию, что
      // в app/settings_schema.py (слушатель по умолчанию выключен).
      serve_enabled: false, serve_bind: "loopback", serve_port: 1001,
      serve_expose_consent: false, serve_allowlist: "",
      serve_pair_scope: "viewer", serve_pair_minutes: 3,
      serve_rate_mbit: 10, serve_watchers_max: 4, serve_hls_transcode: false,
      output_template: "%(channel)s/%(upload_date)s - %(title)s [%(id)s].%(ext)s",
      quality: "high", subtitles: "none", transcode: "none",
      view_mode: "list", tile_size: "medium",
      browser_cookies: "none", cookies_file: "", impersonate: "chrome",
      bypass_enabled: true, bypass_max_attempts: 4, save_thumb: true,
      delay_ms: 500, retries: 3, resume_queue: true,
      scan_interval_min: 0, sync_interval_min: 30,
      // M13/G2: ключи выкачки и метаданных API. Значения секретов окну не
      // показываются - только признаки «установлен» (as_public в app/settings.py).
      bot_token_enabled: true, bot_token: "", bot_token_set: false,
      oauth_client_id: "", data_api_key: "", data_api_key_set: false,
      data_api_enabled: false,
      theme: "dark", app_version: "",
      // M15: шрифт, язык и флаг взрослой вкладки - те же ключи и значения
      // по умолчанию, что в app/settings_schema.py (карточку правок в превью
      // проверяем без бэка).
      font_size: 13, font_scale: 100, font_family: "system",
      language: "ru", show_adult_tab: false,
      // Движки субтитров: те же ключи и дефолты, что в app/settings_schema.py.
      subtitle_asr_engine: "fake", subtitle_mt_engine: "fake",
      subtitle_prefer_lang: ""
    };
    var counter = 0;
    var settingsRev = 1;
    /* M15: зеркало app/i18n.py для превью - те же ключи и английские строки.
       Ключ, которого нет в этом словаре, остаётся русским (в настоящем UI
       русская подпись из разметки/кода и есть fallback). Для русского языка
       карта подписей пустая: русские строки разметки уже русские. */
    var MOCK_EN = {
      "tab.library": "Library", "tab.sync": "Sync", "tab.queue": "Queue",
      "tab.settings": "Settings",
      "btn.rescan": "Reindex",
      "btn.rescan.tip": "Scan library folders and refresh the index",
      "btn.stop": "Cancel", "btn.add": "Add",
      "btn.add.tip": "Add a playlist or a channel",
      "col.status": "Status", "col.title": "Title", "col.channel": "Channel",
      "col.dur": "Duration", "col.date": "Date", "col.size": "Size",
      "ph.search": "Search by title, description, tags…",
      "ph.site": "Search on the site…",
      "sec.library": "Library", "sec.download": "Downloads",
      "sec.mesh": "Mesh", "sec.schedule": "Schedule",
      "sec.account": "Google account", "sec.appearance": "Appearance",
      "sec.other": "Other",
      "dlg.adult.title": "Adult content",
      "dlg.adult.text": "The group contains rows from the adult site. Confirm " +
        "that you are 18 or older, that you use these materials for personal " +
        "use only, and that you are responsible for what you download " +
        "(docs/ACCEPTABLE_USE.md).",
      "dlg.adult.check": "I am 18 or older - I confirm",
      "dlg.catalog_adult.text": "The catalog of this site contains adult " +
        "materials. Confirm that you are 18 or older and that the use is " +
        "personal (docs/ACCEPTABLE_USE.md).",
      "dlg.add_adult.text": "This site contains adult materials. Confirm that " +
        "you are 18 or older, that you use these materials for personal use " +
        "only, and that you are responsible for what you download " +
        "(docs/ACCEPTABLE_USE.md).",
      "dlg.aup.title": "Usage rules",
      "dlg.aup.check": "Usage rules accepted",
      "toast.saved": "Saved",
      "toast.adult_denied": "18+ confirmation not received",
      "toast.adult_hidden": "The adult site tab is hidden: confirm 18+",
      "adult.site": "Adult site",
      "adult.tab_note": "Adult content",
      // Подписи HTTP-клиента - тот же текст, что в словаре app/i18n.py:
      // превью переключает язык тем же словарём (tests/test_i18n.py).
      "http.pairing": "access key not accepted - pairing not completed",
      "http.no_token": "access key not received - pairing not completed",
      "http.scope": "the server did not grant this right",
      "http.missing": "not found",
      "http.busy": "another operation is already running on the server",
      "http.too_large": "request is too large for the server",
      "http.rate": "the server limited delivery (rate or viewer limit)",
      "http.server": "the server answered with an error",
      "http.bad_answer": "unexpected answer from the server",
      "http.bad_json": "the server answered with non-JSON",
      "http.offline": "the server does not answer",
      "http.desktop": "available on the server only",
      "http.local": "this is a local client setting, not sent to the server",
      // Права ключа и подписи недоступных целей (S5): тот же текст, что
      // выдаёт сервер в 403 и что читает окно.
      "http.scope_denied": "scope not granted",
      "access.granted": "key rights:",
      "access.missing": "not granted:",
      "access.unknown": "key rights were not read",
      "access.none": "the key has no scopes - access is not granted",
      "access.native": "some targets are available on the server only: the " +
        "folder picker, the explorer, the site window, the account sign-in",
      "ui.where": "Where am I:",
      "ui.where.pool": "whole pool",
      "ui.where.platform": "site",
      // M13: повтор упавших и флаг «другой дороги».
      "queue.retry.label": "Retry failed",
      "queue.chain.label": "Try another road",
      "queue.chain.tip": "For failed rows: forget the road that won and walk " +
        "the download road chain again. The user's network is not changed - " +
        "the DPI bypass is not touched.",
      "queue.chain.on": "another road is walked again",
      "queue.chain.off": "the site road that won stays",
      // Локальные предпочтения клиента и поле пути вместо проводника (§8).
      "prefs.local.note": "this client's view: the value is saved for you and " +
        "does not change the server window",
      "prefs.local.denied": "localStorage is unavailable - the client setting " +
        "will not be saved",
      "storage.path.label": "Folder path on the server",
      "storage.path.apply": "Apply path",
      "storage.path.tip": "the folder picker is available on the server only: " +
        "the path is typed here, availability is checked by the server",
      "storage.path.none": "path not given - the server checks nothing",
      "storage.add.label": "+ Add folder",
      "storage.check.label": "Check availability",
      "storage.client.note": "storages are owned by the server: it reads the " +
        "path and availability, this client has no explorer",
      // Экспозиция и привязка (S6, §5, §7): тот же текст, что выдаёт сервер и
      // что читает окно - превью не рисует другой английский.
      "serve.refresh": "Read the access state",
      "serve.pending": "the access state was not read - press Read the access state",
      "http.no_server": "the page was not opened by the server - pairing is impossible",
      "http.pair_empty": "pairing code not entered",
      "http.pair_throttle": "too many wrong attempts from this address - wait",
      "http.pair_code_local": "the pairing code value is revealed only to a person at the server: a call in the server process or HTTP from loopback with server_config; remote HTTP is refused",
      "http.pair_listener_down": "the listener is not up - pairing is impossible (turn HTTPS access on)",
      "http.expose_consent": "consent about what leaves outward is accepted only by a person at the server: the server process or HTTP from loopback with server_config; remote HTTP is not accepted",
      "http.tokens_revoked": "key revoked",
      "http.tokens_absent": "key not found - nothing to revoke",
      "pair.store_none": "the key store is not open - pairing is impossible",
      "tokens.store_none": "the key store is not open - nothing to revoke",
      "pair.running": "listener is up",
      "pair.down": "listener is not up",
      "pair.mode": "mode:",
      "pair.address": "listens on:",
      "pair.consent_on": "consent accepted",
      "pair.consent_off": "no consent",
      "pair.attempts": "wrong pairing attempts:",
      "pair.code.active": "code is active",
      "pair.code.none": "no code shown",
      "pair.code.expires": "expires in",
      "pair.code.words": "4 words",
      "pair.code.digits": "6 digits",
      "pair.allow_none": "allowlist is empty",
      "pair.title": "Pairing with the server",
      "pair.code.label": "Pairing code (6 digits or 4 words)",
      "pair.code.ph": "the code shown by a person at the server…",
      "pair.begin": "Show the pairing code",
      "pair.submit": "Pair this browser",
      "pair.note": "The code is shown by a person at the server: the local " +
        "window with server_config or this machine's console; the server grants " +
        "rights by the preset in settings; the code is single-use and an expired " +
        "code will not be accepted",
      "pair.pairing": "key accepted - rights:",
      "pair.keys": "Access keys",
      "pair.keys_none": "no keys issued",
      "pair.revoke": "revoke",
      "expose.title": "What leaves outward",
      "expose.text": "A listener outside this computer serves: library row " +
        "captions, thumbnails, durations, sizes, state counters (poll) and " +
        "media bytes on request; the access journal is written on the server. " +
        "Disk paths never leave: bytes are served by row id and file id. " +
        "Rights come from scopes on the key that pairing issued; code brute " +
        "force is throttled; the number of keys is limited.",
      "expose.check": "Consent about what leaves outward is accepted",
      "expose.denied": "Consent not accepted - outward access is not turned on",
      "expose.accept": "Accept consent",
      "expose.decline": "Do not accept",
      "expose.dpi": "A port inside the DPI interception zone (1024-65535, plus " +
        "80/443) can be slowed or mangled. Keep the port outside that zone " +
        "(444-1023 recommended, 1001 by default); turning the DPI tool off is " +
        "not needed."
    };
    var MOCK_LABELS_EN = {
      theme: { label: "Theme",
        hint: "Window palette: dark, light, high contrast, or custom." },
      font_size: { label: "Font size, pixels",
        hint: "Base text size of the window. List rows grow with the text." },
      font_scale: { label: "Text size multiplier",
        hint: "Multiplies the base size (100 = as set)." },
      font_family: { label: "Font family",
        hint: "System font stacks: nothing is downloaded or embedded." },
      language: { label: "Interface language",
        hint: "Russian by default; English is the second language." },
      show_adult_tab: { label: "Show the adult site tab",
        hint: "Off by default: the adult site tab appears only after an " +
              "explicit 18+ confirmation. The flag does not bypass 18+ gates." },
      // SV-C S1: подписи новых полей доступа по HTTPS - те же английские
      // названия, что в app/i18n.py (подсказки в превью сокращены намеренно).
      serve_enabled: { label: "HTTPS access (--serve)",
        hint: "The same process opens an HTTPS listener next to the window; " +
              "the database and storages stay on the server. Off by default: " +
              "rights come from scopes on the access key." },
      serve_bind: { label: "Where to bind the listener",
        hint: "By default \"this computer only\" (127.0.0.1). LAN, Tailscale " +
              "and a plain port (0.0.0.0) need the explicit consent about " +
              "what leaves outward; without it the listener stays on this " +
              "machine. A plain port also needs an allowlist." },
      serve_allowlist: { label: "Allowlist of addresses (IP or CIDR)",
        hint: "Comma- or space-separated: 192.168.1.7, 10.0.0.0/24. Required " +
              "for a plain port; a broken entry is named. Loopback is always local." },
      serve_pair_scope: { label: "Rights issued by pairing",
        hint: "Reader and player (read+watch), reader + downloads + marks, or " +
              "operator: every scope except the native window." },
      serve_pair_minutes: { label: "Pairing code lifetime, minutes",
        hint: "Single-use code lives this long; after 5 wrong attempts from " +
              "one address the brute force is throttled." },
      serve_port: { label: "Client HTTP server port",
        hint: "TLS on this port; keep it outside the DPI interception zone " +
              "(1024-65535, 80/443) - 1001 by default, next to mesh 1000." },
      serve_rate_mbit: { label: "Client delivery limit, Mbit/s",
        hint: "Delivery to a client is no faster than this; 0 means no limit." },
      serve_watchers_max: { label: "Max concurrent viewers",
        hint: "How many clients may play at once; over the limit the server " +
              "says so honestly. 0 means no limit." },
      serve_hls_transcode: { label: "Transcode video for the browser",
        hint: "Re-encoding HEVC/VP9/AV1 burns CPU and quality: off by " +
              "default, the refusal names the codec." },
      // Виджет S6: состояние слушателя, согласие и ключи (подписи те же, что
      // в словаре окна; виджет рисует код, а не карточка схемы).
      _serve_access: { label: "State, consent and access keys",
        hint: "Whether the listener is up, where it listens, whether consent " +
              "is accepted, whether the pairing code is active; keys can be " +
              "revoked. No token or code values here." },
      // Движки субтитров: те же английские подписи, что в app/i18n.py.
      subtitle_asr_engine: { label: "Speech recognition (ASR)",
        hint: "\"Fake\" always works without models; faster-whisper is an " +
              "optional package (MIT) installed separately." },
      subtitle_mt_engine: { label: "Subtitle translation",
        hint: "\"Fake\" always works; OPUS-MT (CC-BY 4.0 weights) needs " +
              "CTranslate2 installed separately." },
      subtitle_prefer_lang: { label: "Player track language",
        hint: "Language code of the track shown by default (for example ru); " +
              "empty - the first track." }
    };
    var MOCK_SECTIONS_EN = {
      "Библиотека": "Library", "Загрузка": "Downloads", "Mesh": "Mesh",
      "Расписание": "Schedule", "Аккаунт Google": "Google account",
      "Метаданные API": "Metadata API",
      "Внешний вид": "Appearance", "Прочее": "Other",
      "Доступ по HTTPS": "HTTPS access", "Субтитры": "Subtitles",
      // Название вторичного слоя: его рисует превью, а schema его не присылает.
      "Дополнительно": "Advanced"
    };
    // Стеки шрифта и расчёт строк списка - те же значения, что app/themes.py.
    var MOCK_FONT_STACKS = FONT_STACKS;
    function mockLang() { return settings.language === "en" ? "en" : "ru"; }
    function mockAdultLabel() {
      // Нейтрально: без имени площадки и её доменов (M15)
      return mockLang() === "en" ? "Adult site" : "Взрослая площадка";
    }
    function mockClamp(value, low, high, fallback) {
      var num = parseInt(value, 10);
      if (!isFinite(num)) return fallback;
      return Math.max(low, Math.min(high, num));
    }
    function mockFontPx() {
      return Math.round(mockClamp(settings.font_size, 10, 22, 13) *
                        mockClamp(settings.font_scale, 100, 200, 100) / 100);
    }
    function mockRowH() {
      return Math.max(34, mockFontPx() * 2.6);   // тот же расчёт, что --row-h
    }
    // Симуляция качалки: в превью нет сети, но поведение панели очереди
    // (кнопки, полоса, счётчики) должно быть проверяемо.
    var mockDl = { running: false, done: 3, failed: 1, attempted: 4,
                   current: null, error: null };
    // Симуляция синхронизации: fetch растёт, затем падает в результат.
    var mockSync = { running: false, index: 0, total: 0, current: null,
                     fetch: null, stage: null, results: [], new_ids: [],
                     new_total: 0, queued: 0, error: null,
                     meta_active: false, meta: null };
    // Симуляция добавления источника: индексация -> подтверждение -> итог.
    // В превью нет сети, но экраны (селект «Куда качать», итог с меткой,
    // пикер) должны быть проверяемы.
    var mockAdd = { phase: "idle", mode: "partial", storage_id: null, url: "",
                    fetch: null, plan: null, stages: [], result: null,
                    error: null };
    var mockAddTimer = null;
    // Симуляция каталога (CAT-4): прогон карточек приходит частями, ход
    // показан полосой. Каналы - итог известен заранее (сколько каналов),
    // страницы площадки - итог не назван, поэтому полоса анимированная.
    var mockCat = { running: false, platform: "", mode: "", query: "",
                    pages: 0, items: [], has_more: false, end: false,
                    partial: false, next_page: 1, max_pages: 8,
                    progress: { done: 0, total: 0, cards: 0 }, stage: "",
                    error: null, kind: null, source: "", adultOk: false };
    var mockCatTimer = null;
    var mockCatChannels = [
      { remote_id: "UCpreview1", title: "Канал А", n: 12,
        url: "https://www.youtube.com/channel/UCpreview1" },
      { remote_id: "UCpreview2", title: "Канал Б", n: 7,
        url: "https://www.youtube.com/channel/UCpreview2" }
    ];
    function mockCatCards(platform, mode, query, step) {
      var out = [];
      for (var i = 0; i < 15; i++) {
        var n = step * 15 + i;
        var day = String(1 + (n % 27)).padStart(2, "0");
        out.push({
          platform: platform,
          video_id: "pv" + n,
          // Мок карточек взрослой площадки: домена и имени площадки нет
          // (M15: нейтральные публичные тексты), карточки в превью
          // появляются только после подтверждения 18+.
          url: platform === "pornhub"
            ? "https://adult-site.invalid/view_video.php?viewkey=pv" + n
            : "https://www.youtube.com/watch?v=pv" + n,
          title: "(превью) " + (query ? query + " · " : "") + "ролик " + n,
          thumb: "",
          duration_s: 45 + (n % 12) * 30,
          // Страница этой площадки (как в жизни) дат и просмотров не отдаёт:
          // карточка честно показывает «не получены», сортировка уводит её
          // в конец.
          views: platform === "pornhub" ? null : 900 * n + 500,
          uploaded_at: platform === "pornhub" || mode === "channel"
            ? null : "2026-09-" + day,
          author: mode === "channels"
            ? (mockCatChannels[n % mockCatChannels.length].title)
            : (platform === "pornhub" ? "" : "Автор А"),
          people: platform === "pornhub"
            ? ["Исполнительница " + (1 + (n % 4))] : [],
          tags: platform === "pornhub" ? ["тег " + (1 + (n % 5))] : [],
          added: false
        });
      }
      return out;
    }
    // Симуляция аккаунтов Google: реестр + вымышленный OAuth-цикл
    // (браузер машины сервера) + импорт кук из переданного содержимого (§2).
    var mockAccount = { accounts: [], labels: {}, note: "",
                        browser_warning: "" };
    var mockOauth = { phase: "", url: "", error: null, reason: "" };
    // Доступ по HTTPS (S6): в превью слушателя нет, ключей выдано не было,
    // код привязки не показывался - состояние называет причину, а не молчит.
    var mockServe = { tokens: [], code: null, expiresAt: 0, scopes: [],
                      attempts: 0, problem: "" };
    function mockStorageLabel(id) {
      var hit = mockStorages.filter(function (s) { return s.id === id; })[0];
      return hit ? hit.label : null;
    }
    // Хранилища в превью: одно активное, одно отвязанное - чтобы видеть
    // оба состояния списка в настройках.
    var mockStorages = [
      { id: "st_preview1", path: "D:\\видео\\библиотека", label: "библиотека",
        kind: "local", status: "active", enabled: 1, recursive: 1,
        available: 1, free_bytes: 412345678901, total_bytes: 999000000000,
        missing_since: null, detached_at: null, root_key: "rt_preview" },
      { id: "st_preview2", path: "E:\\Внешний 4ТБ", label: "Внешний 4ТБ",
        kind: "removable", status: "detached", enabled: 1, recursive: 1,
        available: 0, free_bytes: null, total_bytes: null,
        missing_since: null, detached_at: "2026-10-05T12:00:00",
        root_key: "rt_preview2" }
    ];
    // ?empty=1 - «первый запуск»: показать стартовый диалог выбора папки.
    if (location.search.indexOf("empty") >= 0) mockStorages.length = 0;
    // Симуляция скана: заканчивается с находками сверки, чтобы были
    // видны уведомление и раздел «Возможные переезды».
    var mockScan = { running: false, done: 0, total: 0, summary: null,
                     duplicates: [], possible_moves: [],
                     dup_count: 0, move_count: 0 };
    // Симуляция переноса: превью фиксированное, старт «переезжает» файлы.
    var mockMigrate = { running: false, done: 0, total: 0, bytes_done: 0,
                        bytes_total: 0, current: "", summary: null, errors: [] };
    var mockMigrateTimer = null;
    // Переупаковка: превью с готовыми «переименованиями», старт - имитация.
    var mockRepack = { running: false, done: 0, total: 0, current: "",
                       summary: null, error: null, errors: [] };
    var mockRepackTimer = null;
    // Проверка целостности: симулируем один битый файл.
    var mockVerify = { running: false, done: 0, total: 0, current: "",
                       checked: 0, filled: 0, broken: [], broken_total: 0,
                       missing: [], missing_total: 0, summary: null,
                       error: null };
    var mockVerifyTimer = null;
    // Обновление метаданных с площадки: обход по таймеру, как воркер.
    var mockRefresh = { running: false, done: 0, total: 0, current: "",
                        errors: 0, summary: null };
    var mockRefreshTimer = null;
    // Mesh: запрос у участников (карточка) - имитируем быстрый перенос.
    var mockMesh = { running: false, video_id: null, title: "",
                     error: null, summary: null };
    var mockMeshTimer = null;
    // Установка ffmpeg: в превью её имитируем, чтобы оверлей было видно.
    // По умолчанию «найден» - тогда превью не блокируется автопредложением
    // (как у пользователя с установленным ffmpeg). «?ff=1» показывает
    // машину без ffmpeg: стартовое предложение, заметку в очереди и
    // поле настроек «не установлен».
    var mockFfmpeg = { running: false, phase: "", pct: 0, error: null,
                       found: true,
                       path: "C:\\превью\\AppData\\Local\\Omnistash\\bin\\ffmpeg.exe",
                       degraded: false,
                       // в превью - сборка без QSV, чтобы была видна пометка
                       encoders: ["libx265", "nvenc", "amf"] };
    if (/[?&]ff=1\b/.test(location.search)) {
      mockFfmpeg.found = false;
      mockFfmpeg.path = null;
      mockFfmpeg.degraded = true;
    }
    // ?wizard=1 - «новая машина»: хранилищ нет, поэтому сначала стартовый
    // диалог «Где хранить видео?», и только после него предложение ffmpeg.
    if (/[?&]wizard=1/.test(location.search)) {
      mockStorages.length = 0;
    }
    var mockFfmpegTimer = null;
    // Data-URI «обложки» для превью: настоящая картинка моку не нужна.
    function mockThumbUri() {
      var svg = '<svg xmlns="http://www.w3.org/2000/svg" width="240" height="135">' +
        '<rect width="240" height="135" fill="#23444b"/>' +
        '<text x="120" y="72" fill="#dcdedd" text-anchor="middle" ' +
        'font-size="14">обложка (превью)</text></svg>';
      return "data:image/svg+xml;base64," +
        btoa(unescape(encodeURIComponent(svg)));
    }
    var mockDupes = [
      { video_id: 7, key: "youtube:dup00000001", title: "Два раза",
        copies: 2, bytes: 400000,
        files: [
          { id: 101, path: "D:\\видео\\библиотека\\Два раза [dup00000001].mp4",
            size: 200000, storage: "библиотека", available: 1 },
          { id: 102, path: "E:\\Внешний 4ТБ\\Два раза [dup00000001].mp4",
            size: 200000, storage: "Внешний 4ТБ", available: 0 }
        ] }
    ];
    // Схема нужна, чтобы в превью рисовалась карточка настроек.
    // Должна совпадать с app/settings_schema.py (ключи и типы полей).
    var schema = [
      { key: "_storages", type: "storages", section: "Библиотека",
        label: "Хранилища",
        hint: "Папки, которые индексируются и в которые можно качать.",
        transient: true, default: [] },
      { key: "default_storage_id", type: "str", section: "", label: "",
        hint: "", hidden: true, default: "" },
      { key: "default_sync_mode", type: "choice", section: "Библиотека",
        label: "Режим синхронизации по умолчанию",
        hint: "Что делать с новыми видео источника.",
        choices: [["partial", "Частичная"], ["full", "Полная"],
                  ["manual", "Ручная"]], default: "partial" },
      { key: "keep_sidecar", type: "bool", section: "Библиотека",
        label: "Сохранять post.json рядом с файлом",
        hint: "Служебный флаг режима «файлы рядом».",
        hidden: true, default: true },
      { key: "sidecar_mode", type: "choice", section: "Библиотека",
        label: "Метаданные рядом с видео",
        hint: "«Всё в видео»: обложка и метаданные вшиты в mp4, сведения " +
              "всех видео папки - в одном .omnistash.json. «Файлы рядом»: " +
              "как раньше - post.json и обложка отдельными файлами.",
        choices: [["embed", "Всё в видео (+ .omnistash.json на папку)"],
                  ["files", "Файлы рядом с видео (post.json, обложка)"]],
        default: "embed" },
      { key: "sync_depth", type: "choice", section: "Библиотека",
        label: "Глубина синка",
        hint: "«Полная» - лайки, комменты, даты (по запросу на видео); " +
              "«Быстрая» - только то, что есть в списке.",
        choices: [["full", "Полная (лайки, комменты, даты)"],
                  ["fast", "Быстрая (только список)"]],
        default: "full" },
      { key: "save_thumb", type: "bool", section: "Библиотека",
        label: "Сохранять обложку рядом с файлом",
        hint: "URL обложек площадок протухают со временем - локальная копия " +
              "остаётся вместе с библиотекой.",
        default: true },
      { key: "compute_hash", type: "bool", section: "Библиотека",
        label: "Считать хеш при скане",
        hint: "Нужен, чтобы находить перемещённые файлы и дубли. Выключите на " +
              "большой библиотеке - скан станет быстрее, но опознавание " +
              "перемещений отключится.",
        default: true },
      { key: "col_media", type: "bool", section: "Библиотека",
        label: "Колонка «Тип»",
        hint: "Тип дорожки строки: видео или аудио.",
        default: false },
      { key: "col_size", type: "bool", section: "Библиотека",
        label: "Колонка «Размер»",
        hint: "Размер файла строки на диске.",
        default: false },
      { key: "col_views", type: "bool", section: "Библиотека",
        label: "Колонка «Просмотры»",
        hint: "Видимость колонок списка; лишние можно выключить здесь.",
        default: false },
      { key: "col_likes", type: "bool", section: "Библиотека",
        label: "Колонка «Лайки»",
        hint: "Счётчик площадки на момент последнего синка.", default: false },
      { key: "col_comments", type: "bool", section: "Библиотека",
        label: "Колонка «Комменты»",
        hint: "Счётчик площадки на момент последнего синка.", default: false },
      { key: "col_sync", type: "bool", section: "Библиотека",
        label: "Колонка «Синк»",
        hint: "Когда данные в последний раз обновлялись с площадки.",
        default: false },
      { key: "col_tags", type: "bool", section: "Библиотека",
        label: "Колонка «Теги»",
        hint: "Жанры/теги площадки у строки (например, у видео взрослой " +
              "площадки); локальные пометки - в карточке видео.",
        default: false },
      { key: "show_audio", type: "bool", section: "Библиотека",
        label: "Показывать аудио",
        hint: "Аудио-файлы (mp3, m4a, aac, opus, ogg, flac, wav) в " +
              "библиотеке наравне с видео. Выключите - в общих списках " +
              "останутся только видео (фильтр «только аудио» работает и " +
              "при выключенной настройке). Очередь аудио не качает сама.",
        default: true },
      { key: "_refresh_meta", type: "action", section: "Библиотека",
        label: "Метаданные с площадки",
        hint: "Подтянуть лайки, комменты, даты и обложки по известным " +
              "видео - без перекачки файлов. Прогресс - в списке библиотеки.",
        action: "refresh-meta", action_label: "Обновить метаданные…",
        transient: true, default: [] },
      { key: "sort_col", type: "str", section: "", label: "",
        hint: "Последняя колонка сортировки.", hidden: true, default: "" },
      { key: "sort_dir", type: "str", section: "", label: "",
        hint: "Направление сортировки.", hidden: true, default: "desc" },
      { key: "mesh_enabled", type: "bool", section: "Mesh",
        label: "Помогать участникам (и получать от них)",
        hint: "Если площадка не отдаёт видео - запросить файл у участников. " +
              "Наружу уходят адрес и id запрашиваемых видео; соединение " +
              "шифруется (TLS). Файлы проверяются (sha256, структура, " +
              "стоп-лист).",
        default: false },
      { key: "mesh_strict", type: "bool", section: "Mesh",
        label: "Только подтверждённые устройства (strict)",
        hint: "Манифесты и файлы - только от устройств с подтверждённым " +
              "ключом (сверка отпечатка или 12 слов). Включается само при " +
              "первом подтверждённом устройстве.",
        default: false },
      { key: "mesh_peers", type: "str", section: "Mesh",
        label: "Адреса участников",
        hint: "Через запятую: ip:port.", default: "" },
      { key: "mesh_port", type: "int", section: "Mesh",
        label: "Порт своего mesh-сервера",
        hint: "Отдаёт только проверенные файлы; адрес стабилен между " +
              "перезапусками. Вне зоны перехвата DPI-утилит (zapret и " +
              "подобные: 1024-65535/80/443) - рекомендуется 444-1023, " +
              "по умолчанию 1000; выключать DPI-программу не нужно.",
        min: 100, max: 65535, default: 1000 },
      { key: "mesh_upnp", type: "bool", section: "Mesh",
        label: "Проброс порта через роутер (UPnP)",
        hint: "Роутер откроет ваш порт наружу (TCP и UDP) - это меняет " +
              "настройки роутера; внешний адрес берём у него же. Без " +
              "проброса участникам доступна только ваша сеть (LAN).",
        default: true },
      { key: "mesh_encrypt", type: "bool", section: "Mesh",
        label: "Шифровать перенос под свой ключ",
        hint: "Канал и так шифрован (TLS); опция шифрует и сам файл " +
              "блоками под ваш ключ - прочитать байты по пути сможет " +
              "только обладатель ключа. Дозапись начнётся заново.",
        default: false },
      { key: "mesh_mdns", type: "bool", section: "Mesh",
        label: "Искать участников в сети (mDNS)",
        hint: "Стандартное объявление в локальной сети (как принтеры). " +
              "Требует zeroconf (pip install zeroconf, LGPL); без неё " +
              "работают приветствие, DHT и ручные адреса.",
        default: true },
      { key: "mesh_nick", type: "str", section: "Mesh",
        label: "Ваш никнейм",
        hint: "Объявляется в каталоге имён DHT (ник, адрес, ключ - без " +
              "списка видео). Регистр не важен, 2-32 символа; старое " +
              "имя живёт до суток. Пусто = не объявляться.",
        default: "" },
      { key: "mesh_max_mb", type: "int", section: "Mesh",
        label: "Лимит размера файла, МиБ",
        hint: "Максимум отдачи/приёма через mesh одним файлом (по " +
              "умолчанию 10); отказ виден в журнале. 0 - без лимита. " +
              "Действует с обеих сторон независимо.",
        min: 0, max: 10240, default: 10 },
      { key: "mesh_rate_mbit", type: "int", section: "Mesh",
        label: "Ограничение скорости, Мбит/с",
        hint: "Отдача и приём не быстрее этого (по умолчанию 10); " +
              "0 - без ограничения. Каждая сторона сдерживает свою часть.",
        min: 0, max: 10000, default: 10 },
      { key: "relay_enabled", type: "bool", section: "Mesh",
        label: "Ретрансляция (relay) включена",
        hint: "Помогать друзьям без доступа к площадке по их подписанному " +
              "запросу. Только после принятия правил использования (AUP); " +
              "запрос можно отклонить, квоты ниже ограничивают расход.",
        default: false },
      { key: "relay_daily_mb", type: "int", section: "Mesh",
        label: "Relay: объём в сутки, МиБ",
        hint: "Максимум одному запросчику за UTC-сутки (по умолчанию " +
              "1024 = 1 ГиБ). 0 - закрыто.",
        min: 0, max: 102400, default: 1024 },
      { key: "relay_daily_files", type: "int", section: "Mesh",
        label: "Relay: файлов в сутки",
        hint: "Максимум файлов одному запросчику за UTC-сутки (по " +
              "умолчанию 10). 0 - закрыто.",
        min: 0, max: 1000, default: 10 },
      { key: "relay_monthly_mb", type: "int", section: "Mesh",
        label: "Relay: месячный потолок, МиБ",
        hint: "Необязательная страховка на месяц (по умолчанию 20480 = " +
              "20 ГиБ). 0 - без месячного потолка.",
        min: 0, max: 1048576, default: 20480 },
      { key: "_peers", type: "action", section: "Mesh",
        label: "Участники",
        hint: "Мой никнейм и отпечаток ключа, поиск участников по нику " +
              "(каталог в DHT) и проверка адреса.",
        action: "peer-dialog",
        action_label: "Профиль и поиск участников…",
        transient: true, default: [] },
      { key: "serve_enabled", type: "bool", section: "Доступ по HTTPS",
        label: "Доступ по HTTPS (--serve)",
        hint: "Тот же процесс поднимает HTTPS-слушатель рядом с окном; база " +
              "и хранилища остаются у сервера. По умолчанию выключено: " +
              "включение - согласие, права клиента задаются скоупами на " +
              "ключе, обращения пишутся в журнал аудита.",
        default: false },
      { key: "serve_bind", type: "choice", section: "Доступ по HTTPS",
        label: "Куда привязать слушатель",
        choices: [["loopback", "Только этот компьютер (127.0.0.1)"],
                  ["lan", "Сеть этого компьютера (LAN)"],
                  ["tailscale", "Адрес Tailscale"],
                  ["wildcard", "Обычный порт (0.0.0.0) + allowlist"]],
        hint: "По умолчанию «только этот компьютер»: наружу ничего не уходит. " +
              "LAN, Tailscale и обычный порт требуют согласия «что уходит " +
              "наружу» (диалог перечисляет, что отдаётся клиенту); без " +
              "согласия слушатель остаётся на этом компьютере. Обычный порт " +
              "кроме согласия требует allowlist, иначе слушатель не " +
              "поднимается.",
        default: "loopback" },
      // Согласие принимается диалогом на сервере: карточка не рисует флажок
      // (hidden у бэкенда и у превью одинаково), а прямая запись отказана.
      { key: "serve_expose_consent", type: "bool", section: "", label: "",
        hint: "Согласие «что уходит наружу» принимает только диалог в окне " +
              "сервера; прямая запись (в том числе по HTTP) отказана с причиной.",
        hidden: true, default: false },
      { key: "serve_allowlist", type: "str", section: "Доступ по HTTPS",
        label: "Allowlist адресов (IP или CIDR)",
        hint: "Через запятую или пробел: 192.168.1.7, 10.0.0.0/24. Для " +
              "обычного порта обязателен; битый элемент назван причиной. " +
              "Loopback-клиент всегда свой.",
        default: "" },
      { key: "serve_pair_scope", type: "choice", section: "Доступ по HTTPS",
        label: "Права, которые выдаёт привязка",
        choices: [["viewer", "Читатель и плеер (read+watch)"],
                  ["editor", "Читатель, закачка и пометки"],
                  ["operator", "Оператор: все скоупы, кроме нативного окна"]],
        hint: "Код привязки выдаёт ключ с пресетом прав; по умолчанию " +
              "читатель. Права решает сервер, клиент их только читает.",
        default: "viewer" },
      { key: "serve_pair_minutes", type: "int", section: "Доступ по HTTPS",
        label: "Срок кода привязки, минут",
        hint: "Код одноразовый и живёт это время; истёкший код отказан " +
              "подписью. После 5 неверных попыток с одного адреса перебор " +
              "затормозен.",
        min: 1, max: 120, default: 3 },
      { key: "serve_port", type: "int", section: "Доступ по HTTPS",
        label: "Порт HTTP-сервера клиента",
        hint: "TLS на этом порту; при занятости слушатель не поднимется " +
              "(причина в журнале). Вне зоны перехвата DPI-утилит " +
              "(zapret и подобные: 1024-65535/80/443) - рекомендуется " +
              "444-1023, по умолчанию 1001 рядом с mesh 1000.",
        min: 100, max: 65535, default: 1001 },
      { key: "serve_rate_mbit", type: "int", section: "Доступ по HTTPS",
        label: "Ограничение отдачи клиенту, Мбит/с",
        hint: "Отдача клиенту не быстрее этого (по умолчанию 10); " +
              "0 - без ограничения. Тот же ограничитель, что у mesh-сервера.",
        min: 0, max: 10000, default: 10 },
      { key: "serve_watchers_max", type: "int", section: "Доступ по HTTPS",
        label: "Одновременных зрителей, максимум",
        hint: "Сколько клиентов играют одновременно; сверх лимита - честный " +
              "«сервер ограничил отдачу». 0 - без лимита.",
        min: 0, max: 64, default: 4 },
      { key: "serve_hls_transcode", type: "bool", section: "Доступ по HTTPS",
        label: "Перекодировать видео для браузера",
        hint: "Ре-encode HEVC/VP9/AV1 жрёт CPU и качество: по умолчанию " +
              "выключено, отказ называет кодек.",
        default: false },
      { key: "_serve_access", type: "serve", section: "Доступ по HTTPS",
        label: "Состояние, согласие и ключи доступа",
        hint: "Показывает, поднят ли слушатель, куда, принято ли согласие, " +
              "активен ли код привязки; здесь же отзыв ключей. Значений " +
              "токенов и кодов здесь нет.",
        transient: true, default: [] },
      { key: "output_template", type: "str", section: "Загрузка",
        label: "Шаблон имени и пути",
        hint: "Синтаксис yt-dlp (%(title)s, %(id)s, ...). Часть [%(id)s] в " +
              "имени обязательна: по ID файлы потом узнаются в индексе.",
        default: "%(channel)s/%(upload_date)s - %(title)s [%(id)s].%(ext)s" },
      { key: "quality", type: "choice", section: "Загрузка", label: "Качество",
        choices: [["best", "Исходное"], ["high", "Высокое"],
                  ["mid", "Среднее"], ["low", "Низкое"]], default: "high" },
      { key: "subtitles", type: "choice", section: "Загрузка",
        label: "Субтитры",
        choices: [["none", "Не качать"], ["ru", "Русские"],
                  ["en", "Английские"], ["all", "Все"]], default: "none" },
      { key: "_ffmpeg", type: "action", section: "Загрузка", label: "FFmpeg",
        hint: "Склейка, метаданные, субтитры в файл и перекодировка требуют " +
              "ffmpeg. Мы его НЕ вшиваем (GPL) - ставите сами кнопкой.",
        action: "ffmpeg-install", action_label: "Скачать ffmpeg",
        transient: true, default: [] },
      { key: "transcode", type: "choice", section: "Загрузка",
        label: "Перекодировка",
        hint: "Перекодировать скачанное в HEVC (H.265): место меньше. " +
              "Недоступные в вашей сборке кодеки помечены в списке.",
        choices: [["none", "Не перекодировать"],
                  ["libx265", "HEVC (x265, программный)"],
                  ["nvenc", "HEVC NVIDIA NVENC"],
                  ["amf", "HEVC AMD AMF"],
                  ["qsv", "HEVC Intel QSV"]],
        default: "none" },
      { key: "delay_ms", type: "int", section: "Загрузка",
        label: "Пауза между запросами, мс",
        hint: "Меньше - быстрее, но площадка может начать резать поток.",
        min: 0, max: 60000, default: 500 },
      { key: "retries", type: "int", section: "Загрузка",
        label: "Повторов при сбое",
        min: 0, max: 20, default: 3 },
      { key: "resume_queue", type: "bool", section: "Загрузка",
        label: "Продолжать очередь при запуске",
        hint: "Открыт окно - и строки, которые стояли в очереди, поехали " +
              "дальше сами. Выключите, если хотите запускать загрузку только " +
              "вручную.",
        default: true },
      { key: "impersonate", type: "choice", section: "Загрузка",
        label: "Имитация браузера (TLS-отпечаток)",
        hint: "Анти-бот проверяет «какой это браузер» по отпечатку TLS. С " +
              "включённой имитацией площадки отвечают как браузер (лечит " +
              "403/410 бот-фильтрации). Требует библиотеки curl_cffi - если её " +
              "нет, будет предупреждение в журнале. «Выкл» - обычный отпечаток " +
              "Python.",
        choices: [["chrome", "Chrome"], ["firefox", "Firefox"],
                  ["edge", "Edge"], ["off", "Выкл"]],
        default: "chrome" },
      { key: "cookies_file", type: "str", section: "Загрузка",
        label: "Куки из файла (cookies.txt)",
        hint: "Путь к файлу кук в формате Netscape (экспорт из расширения " +
              "«Get cookies.txt»). Рабочий путь для браузеров с шифрованием " +
              "куки (Chrome 127+ ABE): откройте площадку в браузере, " +
              "экспортируйте куки, укажите путь здесь. Пусто - брать куки из " +
              "настройки «Куки из браузера».",
        default: "" },
      { key: "bypass_enabled", type: "bool", section: "Загрузка",
        label: "Дороги выкачки при отказе площадки",
        hint: "Площадка отказала (403/410/«подтвердите, что вы не бот») - " +
              "пробуем конечный набор дорог в фиксированном порядке: куки " +
              "браузера, куки из файла, имитация браузера, зеркало домена " +
              "площадки, подтверждение «не бот», HLS-вариант формата, качество " +
              "ниже. Каждая дорога и её итог видны в журнале; выигравшая " +
              "дорога запоминается для площадки на сутки и в следующий раз " +
              "пробуется раньше остальных. Это про запрос к площадке: обход DPI " +
              "и настройки вашей сети не включаются и не выключаются.",
        default: true },
      { key: "bypass_max_attempts", type: "int", section: "Загрузка",
        label: "Дорог при отказе, максимум",
        hint: "Страховка от бесконечных повторов: сколько дорог прогоняем на " +
              "один запрос (1 = только обычный запрос). Итог - первая вышедшая " +
              "дорога или последняя честная причина отказа.",
        min: 1, max: 12, default: 4 },
      // M13: те же ключи и подписи, что в app/settings_schema.py (дороги
      // выкачки и подтверждение «не бот»). Значение токена backend окну не
      // отдаёт: вместо него - признак «установлен» (см. fieldHtml).
      { key: "bot_token_enabled", type: "bool", section: "Загрузка",
        label: "Подтверждение «не бот» из профиля",
        hint: "Для площадок, где отказ «bot» означает «нужен токен или " +
              "подтверждение человека»: сохраняем visitor-info / токен " +
              "содержимого / подтверждающие cookie в профиле (шифрование " +
              "DPAPI - то же, что у куки аккаунта) и повторяем выкачку с ним. " +
              "Если подтверждение не помогло - подсказка «подтвердите, что вы " +
              "не бот» и варианты «открыть на площадке» / «запросить у " +
              "участников сети». Обход DPI не используется.",
        default: true },
      { key: "bot_token", type: "str", section: "Загрузка",
        label: "Токен подтверждения (если есть)",
        hint: "Значение, которое площадка принимает вместо «подтвердите, что " +
              "вы не бот»: строка «КЛИЕНТ.контекст+токен» (например " +
              "«web.gvs+…») или сам токен. Пусто - брать сохранённое в " +
              "профиле; вписанное значение сохраняется в профиле шифрованием " +
              "DPAPI и переживает перезапуск. Значение не уходит участникам " +
              "сети и не пишется в журнал.",
        default: "" },
      { key: "scan_interval_min", type: "int", section: "Расписание",
        label: "Автоскан каждые, мин",
        hint: "0 - выключено. Работает, пока открыто окно.",
        min: 0, max: 1440, default: 0 },
      { key: "sync_interval_min", type: "int", section: "Расписание",
        label: "Автосинк каждые, мин",
        hint: "0 - выключено. Новые видео в очередь - только в «Полной».",
        min: 0, max: 1440, default: 0 },
      { key: "view_mode", type: "choice", section: "Библиотека",
        label: "Вид библиотеки",
        hint: "Список - строки; плитка - обложки (превью берутся только из " +
              "локальных файлов и только когда попадают на экран).",
        choices: [["list", "Список"], ["grid", "Плитка с превью"]],
        default: "list" },
      { key: "tile_size", type: "choice", section: "Библиотека",
        label: "Размер плитки",
        hint: "Действует в режиме «Плитка»; колонок столько, сколько влезло.",
        choices: [["small", "Мелкая"], ["medium", "Средняя"],
                  ["large", "Крупная"]],
        default: "medium" },
      { key: "browser_cookies", type: "choice", section: "Аккаунт Google",
        label: "Куки из браузера (без копий)",
        hint: "yt-dlp читает куки вашего браузера напрямую - копий у нас не " +
              "появляется. Firefox работает; Chrome/Edge v127+ шифруют куки " +
              "(App-Bound Encryption) и прочитать их нельзя - для них " +
              "используйте импорт cookies.txt. Привязанный аккаунт имеет " +
              "приоритет над этим режимом.",
        choices: [["none", "Не использовать"], ["firefox", "Firefox"],
                  ["edge", "Edge (не работает в v127+)"],
                  ["chrome", "Chrome (не работает в v127+)"],
                  ["brave", "Brave (не работает в v127+)"]],
        default: "none" },
      { key: "_google_account", type: "account", section: "Аккаунт Google",
        label: "Вход в Google",
        hint: "Вход в окне приложения (куки снимаются сами) или импорт cookies.txt.",
        transient: true, default: [] },
      // G2: OAuth-вход installed-app (PKCE) и Data API - те же ключи и
      // подписи, что в app/settings_schema.py. Ключ Data API секретный:
      // backend отдаёт признак «установлен», значение окну не показывается.
      { key: "oauth_client_id", type: "str", section: "Аккаунт Google",
        label: "OAuth client_id (вход без куки-окна)",
        hint: "Публичный client_id desktop-приложения (installed app) из " +
              "OAuth-консоли. Подтверждение входа - PKCE: client_secret нигде " +
              "не хранится и в сборку не вшивается (защита desktop-цикла " +
              "строится на PKCE и loopback-возврате). В консоли должен быть " +
              "прописан redirect «http://127.0.0.1:порт/» (случайный порт " +
              "принимается). Значение не уходит участникам сети и не " +
              "пишется в журнал. Пусто - вход не настроен.",
        default: "" },
      { key: "data_api_key", type: "str", section: "Метаданные API",
        label: "Ключ Data API (необязателен)",
        hint: "API-ключ проекта для YouTube Data API v3: videos.list - 1 unit " +
              "квоты на запрос. С ключом метаданные одиночного видео приходят " +
              "из официального JSON вместо скрейпа страницы. Пусто - " +
              "использовать OAuth-вход или скрейп. Значение не уходит " +
              "участникам сети и не пишется в журнал.",
        default: "" },
      { key: "data_api_enabled", type: "bool", section: "Метаданные API",
        label: "Метаданные через Data API",
        hint: "Брать метаданные одиночного видео из YouTube Data API v3 " +
              "(videos.list) по ключу или OAuth-входу. Квота учитывается: при " +
              "исчерпании и отказе - честный откат на обычный скрейп " +
              "(«Data API не доступна, использован скрейп» в журнале). " +
              "RSS-ленты канала (основная опора списка канала) не затрагивает. " +
              "По умолчанию выключено: лишних запросов без настроенных " +
              "credentials не появляется.",
        default: false },
      { key: "theme", type: "choice", section: "Внешний вид", label: "Тема",
        hint: "Палитра окна через CSS-переменные: тёмная (по умолчанию), " +
              "светлая, контрастная, своя и бренд (палитра coolors: cream " +
              "подложка, navy подпись, red акцент, blue границы). Битое " +
              "значение возвращается дефолтной темой, читаемость каждой " +
              "темы проверяется по контрасту подписей и подложек.",
        choices: [["dark", "Тёмная"], ["light", "Светлая"],
                  ["coolors", "Бренд"], ["contrast", "Контрастная"],
                  ["custom", "Своя"]],
        default: "dark" },
      // M15: те же ключи/подписи/границы, что в app/settings_schema.py -
      // превью проверяет карточку «Внешний вид» без бэка.
      { key: "font_size", type: "int", section: "Внешний вид",
        label: "Размер шрифта, пикселов",
        hint: "Базовый размер текста окна; строки списка растут вместе с " +
              "текстом (--row-h), плитка остаётся фиксированной.",
        min: 10, max: 22, default: 13 },
      { key: "font_scale", type: "int", section: "Внешний вид",
        label: "Множитель размера текста",
        hint: "Умножает базовый размер в процентах (100 = как задан).",
        min: 100, max: 200, default: 100 },
      { key: "font_family", type: "choice", section: "Внешний вид",
        label: "Семейство шрифта",
        hint: "Системные стек-семейства: ничего не скачивается.",
        choices: [["system", "Системный (Segoe UI)"],
                  ["sans", "Гравитический (Arial)"],
                  ["serif", "Серабный (Georgia)"],
                  ["mono", "Моноширинный (Consolas)"]],
        default: "system" },
      { key: "language", type: "choice", section: "Внешний вид",
        label: "Язык интерфейса",
        hint: "Русский по умолчанию, английский - второй язык. " +
              "Непокрытые словарём подписи остаются русскими.",
        choices: [["ru", "Русский"], ["en", "English"]],
        default: "ru" },
      { key: "show_adult_tab", type: "bool", section: "Внешний вид",
        label: "Показывать вкладку взрослой площадки",
        hint: "По умолчанию выключено; вкладка появляется только после " +
              "подтверждения 18+. Флаг не обходит гейты 18+.",
        default: false },
      // Движки субтитров: те же ключи, списки и дефолты, что в
      // app/settings_schema.py (реальные движки - опциональные пакеты).
      { key: "subtitle_asr_engine", type: "choice", section: "Субтитры",
        label: "Распознавание речи (ASR)",
        hint: "«Фейковое» работает всегда (конвейер проверяется без моделей). " +
              "faster-whisper - опциональный пакет (MIT), ставится отдельно; " +
              "модель - папка CTranslate2 в subtitle-models.",
        choices: [["fake", "Фейковое (без модели)"],
                  ["faster-whisper", "faster-whisper"]],
        default: "fake" },
      { key: "subtitle_mt_engine", type: "choice", section: "Субтитры",
        label: "Перевод субтитров",
        hint: "«Фейковый» работает всегда. OPUS-MT - реальный перевод: веса " +
              "CC-BY 4.0 (Helsinki-NLP), нужен CTranslate2 (ставится отдельно).",
        choices: [["fake", "Фейковый (без модели)"], ["opus-mt", "OPUS-MT"]],
        default: "fake" },
      { key: "subtitle_prefer_lang", type: "str", section: "Субтитры",
        label: "Язык дорожки для плеера",
        hint: "Код языка дорожки для плеера (например ru); пусто - первая.",
        default: "" }
    ];
    mock = {
      get_initial: function () {
        return Promise.resolve({
          version: "0.1.1 (preview)", settings: settings,
          schema: schema, settings_rev: settingsRev
        });
      },
      legal_state: function () {
        // В превью согласия уже приняты - диалоги не мешают смотреть разметку.
        // 18+ отдельно: взрослая вкладка спрашивает подтверждение первым
        // запросом каталога (как в окне), ответ фиксируется здесь.
        return Promise.resolve({ ok: true,
          aup_accepted_at: "2026-01-01T00:00:00",
          first_send_accepted: true,
          adult_ok: mockCat.adultOk ? "2026-01-01T00:00:00" : "" });
      },
      legal_accept: function (req) {
        req = req || {};
        if (req.adult) mockCat.adultOk = true;
        return Promise.resolve({ ok: true, adult_ok: !!req.adult });
      },
      /* M15: темы/шрифт, второй язык и вкладка взрослой площадки. Значения,
         подписи и границы полей те же, что у настоящего бэка (app/themes.py,
         app/i18n.py, app/settings_schema.py). */
      theme_list: function () {
        var ids = ["dark", "light", "coolors", "contrast", "custom"];
        var current = ids.indexOf(settings.theme) >= 0 ? settings.theme : "dark";
        return Promise.resolve({
          ok: true,
          themes: [
            { id: "dark", label: "Тёмная", dark: true },
            { id: "light", label: "Светлая", dark: false },
            { id: "coolors", label: "Бренд", dark: false },
            { id: "contrast", label: "Контрастная", dark: true },
            { id: "custom", label: "Своя", dark: true }
          ],
          theme_ids: ids, current: current, dark: current !== "light",
          language: mockLang(),
          font_family: MOCK_FONT_STACKS[settings.font_family] ? settings.font_family : "system",
          font_stack: MOCK_FONT_STACKS[settings.font_family] || MOCK_FONT_STACKS.system,
          font_size: mockClamp(settings.font_size, 10, 22, 13),
          font_scale: mockClamp(settings.font_scale, 100, 200, 100),
          font_px: mockFontPx(), row_h: mockRowH()
        });
      },
      theme_set: function (req) {
        req = req || {};
        var ids = ["dark", "light", "contrast", "custom"];
        var value = typeof req === "string" ? req : req.theme;
        settings.theme = ids.indexOf(value) >= 0 ? value : "dark";
        settingsRev += 1;
        return Promise.resolve({ ok: true, theme: settings.theme,
                                 dark: settings.theme !== "light",
                                 settings: settings, settings_rev: settingsRev });
      },
      font_set: function (req) {
        req = req || {};
        if (req.font_size !== undefined) {
          settings.font_size = mockClamp(req.font_size, 10, 22, 13);
        }
        if (req.font_scale !== undefined) {
          settings.font_scale = mockClamp(req.font_scale, 100, 200, 100);
        }
        if (req.font_family !== undefined) {
          settings.font_family = MOCK_FONT_STACKS[req.font_family] ?
            req.font_family : "system";
        }
        settingsRev += 1;
        return Promise.resolve({ ok: true, font_size: settings.font_size,
                                 font_scale: settings.font_scale,
                                 font_family: settings.font_family,
                                 font_stack: MOCK_FONT_STACKS[settings.font_family] ||
                                   MOCK_FONT_STACKS.system,
                                 font_px: mockFontPx(), row_h: mockRowH(),
                                 settings: settings, settings_rev: settingsRev });
      },
      language_list: function () {
        return Promise.resolve({ ok: true,
          languages: [["ru", "Русский"], ["en", "English"]],
          language: mockLang() });
      },
      language_set: function (req) {
        var value = typeof req === "string" ? req : (req || {}).language;
        settings.language = value === "en" ? "en" : "ru";
        settingsRev += 1;
        return Promise.resolve({ ok: true, language: settings.language,
                                 settings: settings, settings_rev: settingsRev,
                                 texts: mockLang() === "en" ? MOCK_EN : {},
                                 labels: mockLang() === "en" ? MOCK_LABELS_EN : {},
                                 sections: mockLang() === "en" ? MOCK_SECTIONS_EN : {},
                                 adult_site: mockAdultLabel() });
      },
      ui_texts: function () {
        // Русский: карта пустая - русские подписи разметки/кода и есть fallback.
        return Promise.resolve({ ok: true, language: mockLang(),
                                 texts: mockLang() === "en" ? MOCK_EN : {},
                                 labels: mockLang() === "en" ? MOCK_LABELS_EN : {},
                                 sections: mockLang() === "en" ? MOCK_SECTIONS_EN : {},
                                 adult_site: mockAdultLabel() });
      },
      /* Взрослая вкладка (M15): видна только при подтверждении 18+ И
         включённом флаге; флаг сам по себе доступа не даёт, adult_tab_show
         отказывает без подтверждения (гейты 18+ не обходятся). */
      adult_tab: function () {
        return Promise.resolve({ ok: true, confirmed: !!mockCat.adultOk,
                                 shown: !!settings.show_adult_tab,
                                 visible: !!mockCat.adultOk && !!settings.show_adult_tab,
                                 label: mockAdultLabel() });
      },
      adult_tab_show: function () {
        if (!mockCat.adultOk) {
          return Promise.resolve({ ok: false, error: "Нужно подтверждение 18+",
                                   confirmed: false, visible: false });
        }
        settings.show_adult_tab = true;
        settingsRev += 1;
        return Promise.resolve({ ok: true, confirmed: true, shown: true,
                                 visible: true, label: mockAdultLabel(),
                                 settings: settings, settings_rev: settingsRev });
      },
      adult_tab_hide: function () {
        // Флаг выключается, подтверждение 18+ остаётся фактом (не снимается).
        settings.show_adult_tab = false;
        settingsRev += 1;
        return Promise.resolve({ ok: true, confirmed: !!mockCat.adultOk,
                                 shown: false, visible: false,
                                 settings: settings, settings_rev: settingsRev });
      },
      poll: function () {
        return Promise.resolve({
          log_cursor: ++counter, logs: counter === 1 ? ["превью: данные вымышленные"] : [],
          status: "Превью", busy: false, stats: fixtures,
          tree: {
            pool: fixtures,
            channels: [{ id: 1, title: "Автор А", total: 2, downloaded: 2 },
                       { id: 2, title: "Автор Б", total: 1, downloaded: 0 }],
            playlists: [{ id: 1, title: "Тестовый плейлист", kind: "remote",
                          total: 3, downloaded: 1, sync_mode: "partial",
                          last_synced_at: "2026-10-05T21:00:00" }],
            collections: mockCollections.map(mockCollectionView)
          },
          scan: JSON.parse(JSON.stringify(mockScan)),
          sources: [{ id: 1, title: "Тестовый плейлист", kind_label: "плейлист",
                      sync_mode: "partial", total: 3, downloaded: 1, pending: 2,
                      storage_label: "библиотека",
                      account_label: "привязанный@example.com",
                      last_synced_at: "2026-10-06T16:38:45" },
                    { id: 2, title: "Старый канал", kind_label: "загрузки канала",
                      sync_mode: "full", total: 9, downloaded: 0, pending: 9,
                      storage_label: null,
                      last_synced_at: null }],
          runs: [{ id: 1, kind: "add", started_at: "2026-10-06T16:38:45",
                   finished_at: "2026-10-06T16:38:46",
                   stats: { new_videos: 3, links_to_create: 3 } }],
          queue: [
            { id: 51, key: "youtube:aaa111bbb22", title: "Проблемное видео",
              status: "failed", status_label: "ошибка",
              updated_at: "2026-10-07T02:10:00",
              last_error: "нет хранилища: Внешний 4ТБ не подключён" },
            { id: 52, key: "youtube:ccc333ddd44", title: "Ждёт очереди",
              status: "queued", status_label: "в очереди",
              updated_at: "2026-10-07T02:11:00", last_error: null }
          ],
          dl: (function () {
            if (mockDl.running && mockDl.current) {
              mockDl.current.percent += 9;
              if (mockDl.current.percent >= 100) {
                mockDl.done += 1;
                mockDl.current.percent = 0;
              }
            }
            return { running: mockDl.running, done: mockDl.done,
                     failed: mockDl.failed, attempted: mockDl.attempted,
                     current: mockDl.current, error: null,
                     // площадка просила вход - подсказка видна в превью
                     bot_hint: true };
          })(),
          sync: (function () {
            if (mockSync.running && mockSync.meta_active) {
              // Этап 2/2 - метаданные видео вне источников (running держится
              // до конца, как у настоящего воркера).
              mockSync.meta.done = Math.min(mockSync.meta.total,
                                            (mockSync.meta.done || 0) + 1);
              mockSync.meta.current = "Ночной дождик";
              if (mockSync.meta.done >= mockSync.meta.total) {
                mockSync.meta_active = false;
                mockSync.meta = null;
                mockSync.running = false;
              }
            } else if (mockSync.running) {
              mockSync.fetch = mockSync.fetch || { got: 0, total: 3 };
              mockSync.fetch.got += 1;
              if (mockSync.fetch.got === 2) {
                mockSync.stage = { id: "videos", state: "active",
                                   current: 1, total: 3 };
              }
              if (mockSync.fetch.got >= mockSync.fetch.total) {
                mockSync.fetch = null;
                mockSync.stage = null;
                mockSync.results = [{ title: "Тестовый плейлист",
                                      kind: "плейлист", mode: "partial",
                                      new: 2, known: 1, removed: 0,
                                      queued: 0, error: null }];
                mockSync.new_total = 2;
                mockSync.new_ids = [11, 12];
                // Этап 1 готов - уходит этап 2 (метаданные).
                mockSync.meta_active = true;
                mockSync.meta = { done: 0, total: 3, current: "",
                                  errors: 0 };
              }
            }
            return JSON.parse(JSON.stringify(mockSync));
          })(),
          verify: JSON.parse(JSON.stringify(mockVerify)),
          refresh: JSON.parse(JSON.stringify(mockRefresh)),
          mesh: JSON.parse(JSON.stringify(mockMesh)),
          ffmpeg: JSON.parse(JSON.stringify(mockFfmpeg)),
          account: JSON.parse(JSON.stringify(mockAccount)),
          schedule: { scan: { interval: 0, next_in: null, last: null },
                      sync: { interval: 30, next_in: 720,
                              last: "2026-10-07T15:04:00" } },
          repack: JSON.parse(JSON.stringify(mockRepack)),
          migrate: JSON.parse(JSON.stringify(mockMigrate)),
          add_flow: JSON.parse(JSON.stringify(mockAdd)),
          storages: JSON.parse(JSON.stringify(mockStorages)),
          settings: settings, settings_rev: settingsRev
        });
      },
      list_videos: function (req) {
        req = req || {};
        var list = rows.filter(function (row) {
          // M17: папка-коллекция показывает только свои строки (как бэк).
          if (req.scope && req.scope.type === "collection") {
            var col = mockCollection(req.scope.id);
            if (!col || col.items.indexOf(row.id) < 0) return false;
          }
          if (req.status && row.status !== req.status) return false;
          if (req.rating_min && (row.user_rating || 0) < Number(req.rating_min)) return false;
          if (req.query && row.title.toLowerCase().indexOf(req.query.toLowerCase()) < 0) return false;
          // E0: явный фильтр типа и настройка «Показывать аудио» - как в бэке.
          var kind = req.media_kind || "";
          if (kind === "audio" || kind === "video") {
            if (row.media_kind !== kind) return false;
          } else if (req.exclude_audio && row.media_kind === "audio") {
            return false;
          }
          return true;
        });
        // Сортировка как в бэке: белый список колонок, пустые - последними.
        var order = req.order || null;
        var sortKey = order && order.col;
        var access = { title: "title", channel: "channel", duration: "duration_s",
                       date: "uploaded_at", size: "size", views: "view_count",
                       likes: "like_count", comments: "comment_count",
                       sync: "synced_at", status: "status",
                       media_kind: "media_kind" };
        if (sortKey && access[sortKey]) {
          var field = access[sortKey];
          var sign = order.dir === "asc" ? 1 : -1;
          list = list.slice().sort(function (a, b) {
            var av = a[field], bv = b[field];
            var an = av === null || av === undefined;
            var bn = bv === null || bv === undefined;
            if (an && bn) return 0;
            if (an) return 1;      // NULLS LAST в обе стороны
            if (bn) return -1;
            if (typeof av === "string" || typeof bv === "string") {
              return sign * String(av).localeCompare(String(bv), "ru");
            }
            return sign * (av - bv);
          });
        }
        return Promise.resolve({
          total: list.length,
          rows: list.slice(req.offset || 0, (req.offset || 0) + (req.limit || PAGE))
        });
      },
      get_video: function (id) {
        var row = rows.filter(function (r) { return r.id === id; })[0] || rows[0];
        // E0: карточка аудио-строки - метки файла из format_json (как
        // пишет app.audio), карточка показывает длительность/битрейт/частоту.
        if (row.media_kind === "audio") {
          return Promise.resolve(Object.assign({}, row, {
            origin: "scan",
            webpage_url: null,
            files: [
              { kind: "video", size: 8200000, missing: 0,
                path: "D:\\видео\\музыка\\Джазовый мик.mp3",
                format_json: JSON.stringify({
                  media: "audio", format: ".mp3", probe: "ffprobe",
                  duration_s: 254.3, bitrate_bps: 320000,
                  sample_rate_hz: 44100, channels: 2, codec: "mp3",
                  artist: "Исполнитель превью", album: "Альбом превью",
                  tags_scheme: "id3v2", obtained_at: "2026-10-28T12:00:00" }) },
              { kind: "thumbnail", size: 42000, missing: 0,
                path: "C:\\Users\\...\\audio-covers\\deadbeef.jpg" }
            ],
            raw: { preview: true, id: row.key }
          }));
        }
        return Promise.resolve(Object.assign({}, row, {
          origin: "preview",
          webpage_url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
          files: [{ kind: "video", size: 240000000, missing: 0,
                    path: "D:\\видео\\библиотека\\Ночной дождик [dQw4w9WgXcQ].mp4",
                    format_json: JSON.stringify({
                      source: "mesh", peer: "ab12cd34…",
                      level: "подтверждён 3 узлами", consensus: 3,
                      peer_offenses: 1,
                      peer_synced_at: "2026-10-10T21:04:00" }) }],
          raw: { preview: true, id: row.key }
        }));
      },
      mesh_reject: function () {
        return Promise.resolve({ ok: true, removed: true });
      },
      /* Вкладки-площадки и каталог (CAT-4) в превью: прогон карточек идёт
         частями с ходом по каналам/страницам, отмена сохраняет собранное. */
      platforms_list: function () {
        return Promise.resolve({ ok: true, platforms: [
          { id: "youtube", label: "YouTube", adult: false, count: 6,
            hidden: false, catalog: true, channels: true },
          // M15: нейтральная подпись взрослой площадки (без её имени и
          // доменов); внутренний id реестра остаётся тем же.
          { id: "pornhub", label: mockAdultLabel(), adult: true, count: 2,
            hidden: false, catalog: true, channels: false },
          { id: "vk", label: "VK", adult: false, count: 3,
            hidden: false, catalog: false, channels: false }
        ] });
      },
      tags_popular: function () {
        // Ключи ровно те же, что отдаёт repo.tags_popular (slug, name, n):
        // чипсы читают t.name и t.n, с другими ключами подпись чипса
        // становится «(undefined)» — превью показывает то, чего нет в окне.
        var tags = [];
        for (var i = 1; i <= 6; i++) {
          tags.push({ slug: "tag" + i, name: "тег " + i, platform: "", n: 7 - i });
        }
        return Promise.resolve({ ok: true, tags: tags });
      },
      site_catalog_channels: function (req) {
        req = req || {};
        // Ленты RSS есть только у YouTube: на других площадках «новое от
        // каналов» нечего собирать, UI переключается на тренды.
        if ((req.platform || "youtube") !== "youtube") {
          return Promise.resolve({ ok: true, channels: [] });
        }
        return Promise.resolve({ ok: true, channels: mockCatChannels });
      },
      site_catalog: function (req) {
        req = req || {};
        var platform = req.platform || "youtube";
        if (platform === "pornhub" && !mockCat.adultOk) {
          return Promise.resolve({
            error: "Нужно подтверждение 18+ (возрастной гейт)",
            need_adult: true });
        }
        if (mockCatTimer) { clearInterval(mockCatTimer); mockCatTimer = null; }
        var mode = req.mode || "trending";
        // Как в gui: «новое от каналов» есть только у YouTube (ленты RSS),
        // на остальных площадках режим сворачивается в тренды.
        if (mode === "channels" && platform !== "youtube") mode = "trending";
        var channelsMode = mode === "channels";
        var steps = channelsMode ? mockCatChannels.length : 3;
        mockCat.running = true;
        mockCat.platform = platform;
        mockCat.mode = mode;
        mockCat.query = req.query || "";
        mockCat.items = [];
        mockCat.pages = channelsMode ? 0 : Number(req.page || 1) - 1;
        mockCat.has_more = true;
        mockCat.end = false;
        mockCat.partial = false;
        mockCat.next_page = 1;
        mockCat.max_pages = 8;
        mockCat.error = null;
        mockCat.kind = null;
        mockCat.source = "site";
        mockCat.progress = { done: 0, total: channelsMode ? steps : 0, cards: 0 };
        mockCat.stage = channelsMode ? "чтение лент каналов" : "страницы площадки";
        var step = 0;
        // Интервал шага: каналы читаются «медленно» (чтобы отмена и ход
        // были видны в превью), страницы площадки - быстрее.
        var tick = channelsMode ? 700 : 240;
        mockCatTimer = setInterval(function () {
          step += 1;
          mockCat.items = mockCat.items.concat(
            mockCatCards(platform, mode, mockCat.query, step));
          mockCat.pages = channelsMode ? 1 : step;
          mockCat.progress = { done: step,
                               total: channelsMode ? steps : 0,
                               cards: mockCat.items.length };
          // Ход называет то, что прочитано сейчас (полоса сама добавляет
          // «N из M» и счётчик карточек) - без повторения чисел в тексте.
          mockCat.stage = channelsMode
            ? "канал " + ((mockCatChannels[step - 1] || {}).title || step)
            : "страница " + step;
          if (step < steps) return;
          clearInterval(mockCatTimer);
          mockCatTimer = null;
          mockCat.running = false;
          mockCat.end = true;
          mockCat.has_more = false;
          mockCat.next_page = steps + 1;
          mockCat.stage = "готово";
          mockCat.progress = { done: steps, total: steps,
                               cards: mockCat.items.length };
        }, tick);
        return Promise.resolve({ ok: true, running: true, platform: platform,
                                 mode: mode, query: mockCat.query,
                                 page: Number(req.page || 1) });
      },
      site_catalog_status: function () {
        return Promise.resolve({ ok: true, running: mockCat.running,
                                 platform: mockCat.platform,
                                 mode: mockCat.mode, query: mockCat.query,
                                 items: mockCat.items, has_more: mockCat.has_more,
                                 end: mockCat.end, partial: mockCat.partial,
                                 pages: mockCat.pages, next_page: mockCat.next_page,
                                 max_pages: mockCat.max_pages,
                                 progress: mockCat.progress, stage: mockCat.stage,
                                 error: mockCat.error, kind: mockCat.kind,
                                 source: mockCat.source });
      },
      site_catalog_cancel: function () {
        if (mockCatTimer) { clearInterval(mockCatTimer); mockCatTimer = null; }
        mockCat.running = false;
        mockCat.partial = true;
        mockCat.end = true;
        mockCat.has_more = false;
        mockCat.error = "Загрузка остановлена";
        mockCat.kind = "cancelled";
        mockCat.stage = "остановлено";
        return Promise.resolve({ ok: true });
      },
      peer_profile: function () {
        return Promise.resolve({
          pubkey: "ab12cd34ab12cd34ab12cd34ab12cd34ab12cd34ab12cd34ab12cd34ab12cd34",
          fingerprint: "ab12 cd34 ef56 1379",
          nick: "Иван Участников", nick_valid: true, enabled: true, dht: true,
          status: { dht: true, nodes: 54, external_ip: "203.0.113.10",
                    hello_rx: 3,
                    nick_last: { nick: "Иван Участников", accepted: 7 },
                    upnp: "проброс 38574 на 203.0.113.10" }
        });
      },
      nick_search: function (req) {
        var nick = ((req || {}).query || "Участник").slice(0, 32);
        return Promise.resolve({
          ok: true, query: nick, found: 4,
          results: [
            { nick: nick, addr: "192.168.1.5:38574",
              pubkey: "cd34cd34cd34cd34cd34cd34cd34cd34cd34cd34cd34cd34cd34cd34cd34cd34",
              fingerprint: "cd34 beef 1122 3344", pinned: false,
              announced: 1760000000 },
            // Второй кандидат - та же демонстрация коллизии ника.
            { nick: nick, addr: "203.0.113.7:38574",
              pubkey: "ef56ef56ef56ef56ef56ef56ef56ef56ef56ef56ef56ef56ef56ef56ef56ef56",
              fingerprint: "ef56 0000 dead beef", pinned: true,
              announced: 1760000100 }
          ]
        });
      },
      nick_probe: function (req) {
        var pinned = (req || {}).addr === "203.0.113.7:38574";
        return Promise.resolve({
          ok: true,
          identity: (req || {}).pubkey || "",
          fingerprint: pinned ? "ef56 0000 dead beef" : "cd34 beef 1122 3344",
          pinned: pinned, new_pin: !pinned
        });
      },
      enqueue: function (req) {
        return Promise.resolve({ queued: ((req || {}).ids || []).length });
      },
      /* M17: коллекции и массовые операции в превью - та же сводка, что
         отдаёт бэк (сделано / пропущено с причиной), чтобы панель и диалог
         были проверяемы без Python. */
      collections_list: function () {
        return Promise.resolve({ ok: true,
          collections: mockCollections.map(mockCollectionView) });
      },
      collection_create: function (req) {
        var name = ((req || {}).name || "").trim();
        if (!name) return Promise.resolve({ error: "коллекции нужно имя" });
        var id = mockCollectionNext++;
        mockCollections.push({ id: id, name: name, items: [] });
        return Promise.resolve({ ok: true, id: id });
      },
      collection_rename: function (req) {
        var col = mockCollection((req || {}).id);
        var name = ((req || {}).name || "").trim();
        if (!col) return Promise.resolve({ error: "коллекция не найдена" });
        if (!name) return Promise.resolve({ error: "коллекции нужно имя" });
        col.name = name;
        return Promise.resolve({ ok: true });
      },
      collection_delete: function (req) {
        mockCollections = mockCollections.filter(
          function (c) { return c.id !== Number((req || {}).id); });
        return Promise.resolve({ ok: true });
      },
      collection_edit: function (req) {
        var col = mockCollection((req || {}).id);
        if (!col) return Promise.resolve({ error: "коллекция не найдена" });
        var added = 0;
        ((req || {}).add || []).forEach(function (id) {
          if (col.items.indexOf(id) < 0) { col.items.push(id); added += 1; }
        });
        var removed = 0;
        var before = col.items.length;
        col.items = col.items.filter(function (id) {
          return ((req || {}).remove || []).indexOf(id) < 0;
        });
        removed = before - col.items.length;
        return Promise.resolve({ ok: true, added: added, removed: removed });
      },
      bulk_download: function (req) {
        var ids = mockBulkIds(req);
        var reasons = {};
        var queued = 0;
        ids.forEach(function (id) {
          var row = rows.filter(function (r) { return r.id === id; })[0];
          var reason = null;
          if (!row) reason = "нет строки в индексе";
          else if (row.status === "downloaded") reason = "уже скачано";
          else if (row.status === "downloading") reason = "качается сейчас";
          else if (row.status === "unavailable") reason = "удалено на площадке";
          if (reason) { reasons[reason] = (reasons[reason] || 0) + 1; return; }
          row.status = "queued";
          row.status_label = "в очереди";
          queued += 1;
        });
        var skipped = 0;
        Object.keys(reasons).forEach(function (key) { skipped += reasons[key]; });
        mockDl.running = queued > 0;   // однопоточная «очередь» превью
        return Promise.resolve({ ok: true, total: ids.length, queued: queued,
                                 skipped: skipped, reasons: reasons,
                                 storage_id: (req || {}).storage_id || null });
      },
      bulk_tags: function (req) {
        var ids = mockBulkIds(req);
        var names = function (value) {
          var parts = typeof value === "string"
            ? value.split(",") : (value || []).map(String);
          return parts.map(function (part) { return part.trim(); })
            .filter(function (part) { return part; });
        };
        var add = names((req || {}).add);
        var drop = names((req || {}).remove).map(function (tag) {
          return tag.toLowerCase();
        });
        if (!add.length && !drop.length) {
          return Promise.resolve({ error: "Нужны теги: «добавить» или «убрать»" });
        }
        var updated = 0;
        var gone = 0;
        ids.forEach(function (id) {
          var row = rows.filter(function (r) { return r.id === id; })[0];
          if (!row) { gone += 1; return; }
          var kept = (row.user_tags || "").split(",")
            .map(function (tag) { return tag.trim(); })
            .filter(function (tag) {
              return tag && drop.indexOf(tag.toLowerCase()) < 0;
            });
          add.forEach(function (tag) {
            if (kept.map(function (t) { return t.toLowerCase(); })
              .indexOf(tag.toLowerCase()) < 0) kept.push(tag);
          });
          row.user_tags = kept.join(", ");
          updated += 1;
        });
        return Promise.resolve({ ok: true, total: ids.length, updated: updated,
                                 unchanged: ids.length - updated - gone,
                                 gone: gone });
      },
      bulk_rating: function (req) {
        var ids = mockBulkIds(req);
        var rating = Number((req || {}).rating);
        if (!(rating >= 0 && rating <= 5)) {
          return Promise.resolve({ error: "Рейтинг - целое число от 1 до 5 (0: сбросить)" });
        }
        var updated = 0;
        var gone = 0;
        ids.forEach(function (id) {
          var row = rows.filter(function (r) { return r.id === id; })[0];
          if (!row) { gone += 1; return; }
          row.user_rating = rating;
          updated += 1;
        });
        return Promise.resolve({ ok: true, total: ids.length, rating: rating,
                                 updated: updated, unchanged: 0, gone: gone });
      },
      bulk_collection: function (req) {
        var action = (req || {}).action;
        var col = mockCollection((req || {}).collection_id);
        if (!col) return Promise.resolve({ error: "Коллекция не найдена" });
        if (action !== "add" && action !== "remove") {
          return Promise.resolve({ error: "Нужно действие: add или remove" });
        }
        var ids = mockBulkIds(req);
        var moved = 0;
        if (action === "add") {
          ids.forEach(function (id) {
            if (col.items.indexOf(id) < 0) { col.items.push(id); moved += 1; }
          });
        } else {
          var before = col.items.length;
          col.items = col.items.filter(function (id) {
            return ids.indexOf(id) < 0;
          });
          moved = before - col.items.length;
        }
        return Promise.resolve({
          ok: true, total: ids.length, action: action,
          collection_id: col.id, collection_name: col.name,
          added: action === "add" ? moved : 0,
          removed: action === "remove" ? moved : 0,
          unchanged: ids.length - moved
        });
      },
      bulk_remove_rows: function (req) {
        // Тот же гейт, что в бэке: без явного подтверждения - отказ.
        if (!(req || {}).confirm) {
          return Promise.resolve({ error: "Нужно явное подтверждение удаления" });
        }
        var ids = mockBulkIds(req);
        var removed = 0;
        rows = rows.filter(function (row) {
          if (ids.indexOf(row.id) < 0) return true;
          removed += 1;
          return false;
        });
        mockCollections.forEach(function (col) {
          col.items = col.items.filter(function (id) {
            return ids.indexOf(id) < 0;
          });
        });
        return Promise.resolve({ ok: true, total: ids.length,
                                 removed: removed, gone: ids.length - removed,
                                 files_kept: true });
      },
      open_path: function () { return Promise.resolve(null); },
      open_url: function () { return Promise.resolve(null); },
      save_setting: function (pair) {
        if (pair.key === "serve_expose_consent") {
          // Тот же отказ, что у бэкенда (§7): согласие принимает диалог человек
          // у сервера, прямая запись - «галка, которую никто не подтвердил».
          return Promise.resolve({
            error: t("http.expose_consent",
                     "согласие «что уходит наружу» принимает человек у сервера: вызов из процесса сервера или HTTP с loopback этой машины и правом server_config; с чужого адреса по HTTP не принимается")
          });
        }
        settings[pair.key] = pair.value;
        // rev растёт, как в настоящем окне: иначе после первого сохранения
        // ветка смены настроек в превью перестанет срабатывать.
        return Promise.resolve({ settings: settings,
                                 settings_rev: ++settingsRev });
      },
      /* Доступ по HTTPS (S6): превью не поднимает слушателя и не выдаёт
         ключи - состояние называет причину («это превью»), а не выдумывает
         «поднят» и «ключей ноль» из молчания. */
      serve_state: function () {
        return Promise.resolve({
          ok: true, enabled: !!settings.serve_enabled, running: false,
          url: "", bind: "127.0.0.1", port: settings.serve_port,
          mode: settings.serve_bind || "loopback",
          note: "", problem: "превью: слушатель не поднят (данные вымышленные)",
          consent: !!settings.serve_expose_consent,
          allowlist: settings.serve_allowlist || "",
          rate_mbit: settings.serve_rate_mbit, watchers_max: settings.serve_watchers_max,
          pair_scope: settings.serve_pair_scope || "viewer",
          pair_minutes: settings.serve_pair_minutes || 3,
          tokens: mockServe.tokens, count: mockServe.tokens.length, error: "",
          pairing: { active: mockServe.code ? 1 : 0,
                    expires_at: mockServe.expiresAt, scopes: mockServe.scopes,
                    wrong_attempts: mockServe.attempts }
        });
      },
      serve_pair_status: function () {
        return Promise.resolve({ ok: true, active: mockServe.code ? 1 : 0,
                                 expires_at: mockServe.expiresAt,
                                 scopes: mockServe.scopes,
                                 wrong_attempts: mockServe.attempts });
      },
      serve_pair_begin: function () {
        // В превью нет сервера и нет DPAPI-реестра: код показывать нечем,
        // и отказ назван причиной, а не пустым кодом.
        return Promise.resolve({
          error: t("http.pair_listener_down",
                   "слушатель не поднят - привязка невозможна (включите доступ по HTTPS)"),
          code: "pairing"
        });
      },
      serve_token_revoke: function (req) {
        var id = (req || {}).id || "";
        var found = mockServe.tokens.filter(function (item) { return item.id === id; });
        if (!found.length) {
          return Promise.resolve({
            error: t("http.tokens_absent", "ключ не найден - отзывать нечего"),
            code: "tokens"
          });
        }
        mockServe.tokens = mockServe.tokens.filter(function (item) {
          return item.id !== id;
        });
        return Promise.resolve({ ok: true, revoked: id,
                                 tokens: mockServe.tokens,
                                 count: mockServe.tokens.length });
      },
      serve_consent_accept: function (req) {
        var accept = !!(req || {}).accept;
        settings.serve_expose_consent = accept;
        settingsRev += 1;
        mockServe.problem = accept
          ? "превью: согласие принято, но слушателя здесь нет (данные вымышленные)"
          : "";
        return Promise.resolve({
          ok: true, consent: accept, problem: mockServe.problem,
          serve: { ok: true, enabled: !!settings.serve_enabled, running: false,
                  url: "", bind: "127.0.0.1", port: settings.serve_port,
                  mode: settings.serve_bind || "loopback", note: "",
                  problem: "превью: слушатель не поднят (данные вымышленные)",
                  consent: accept, allowlist: settings.serve_allowlist || "",
                  tokens: mockServe.tokens, count: mockServe.tokens.length,
                  error: "",
                  pairing: { active: 0, expires_at: 0, scopes: [], wrong_attempts: 0 } },
          settings: settings, settings_rev: settingsRev
        });
      },
      oauth_start: function () {
        // В превью нет браузера и нет Google: вымышленный цикл с честными
        // фазами и с той же подписью отказа, что у бэка (client_id не задан).
        if (!settings.oauth_client_id) {
          return Promise.resolve({ error: "Не задано OAuth client_id: настройка " +
                                          "«OAuth client_id» (публичный client_id " +
                                          "desktop-приложения)" });
        }
        if (mockOauth.phase === "waiting" || mockOauth.phase === "exchanging") {
          return Promise.resolve({ error: "Вход уже идёт: дождитесь окончания или " +
                                          "«Забыть вход»" });
        }
        mockOauth = { phase: "waiting", url: "", error: null,
                      reason: "Запуск OAuth-цикла" };
        setTimeout(function () {
          mockOauth.phase = "exchanging";
          mockOauth.reason = "Площадка выдала код (вымышленно)";
        }, 1400);
        setTimeout(function () {
          mockOauth = { phase: "done", url: "", error: null,
                        reason: "Вход выполнен" };
          mockAccount.accounts = mockAccount.accounts.concat([{
            id: "acc_oauth", label: "oauth@example.com",
            since: "2026-10-10T12:00:00"
          }]);
          mockAccount.note = "Аккаунт добавлен: oauth@example.com - " +
            "привяжите его к источнику";
        }, 2600);
        return Promise.resolve({ ok: true });
      },
      oauth_status: function () {
        return Promise.resolve({ phase: mockOauth.phase, url: mockOauth.url,
                                 reason: mockOauth.reason, error: mockOauth.error,
                                 configured: !!settings.oauth_client_id,
                                 signed_in: mockOauth.phase === "done" });
      },
      oauth_forget: function () {
        var signed = mockOauth.phase === "done";
        mockOauth = { phase: "idle", url: "", error: null, reason: "Вход забыт" };
        return Promise.resolve({ ok: true, removed: signed });
      },
      account_import: function (req) {
        // Диалога файла нет (§2): куки приходят содержимым в запросе;
        // без содержимого - подписанный отказ, как у бэка.
        var text = String((req || {}).text || "");
        if (!text.trim()) {
          return Promise.resolve({ error: "Куки не переданы: передайте содержимое " +
                                          "cookies.txt (text) или путь файла на машине " +
                                          "сервера (path)" });
        }
        mockAccount.accounts = mockAccount.accounts.concat([{
          id: "acc_file", label: "импорт cookies.txt",
          since: "2026-10-10T12:00:00"
        }]);
        mockAccount.note = "Аккаунт добавлен из переданных кук";
        return Promise.resolve({ ok: true });
      },
      account_forget: function (req) {
        var id = (req || {}).id;
        mockAccount.accounts = mockAccount.accounts.filter(function (a) {
          return a.id !== id;
        });
        mockAccount.note = "Аккаунт забыт";
        return Promise.resolve({ ok: true, removed: true });
      },
      ffmpeg_start: function () {
        if (mockFfmpeg.found) {
          return Promise.resolve({ ok: true, already: true,
                                   path: mockFfmpeg.path });
        }
        mockFfmpeg.running = true;
        mockFfmpeg.phase = "download";
        mockFfmpeg.pct = 0;
        mockFfmpeg.error = null;
        if (mockFfmpegTimer) clearInterval(mockFfmpegTimer);
        mockFfmpegTimer = setInterval(function () {
          mockFfmpeg.pct = Math.min(100, mockFfmpeg.pct + 20);
          if (mockFfmpeg.phase === "download" && mockFfmpeg.pct >= 60) {
            mockFfmpeg.phase = "extract";
          }
          if (mockFfmpeg.pct >= 100) {
            clearInterval(mockFfmpegTimer);
            mockFfmpegTimer = null;
            mockFfmpeg.running = false;
            mockFfmpeg.phase = "done";
            mockFfmpeg.found = true;
            mockFfmpeg.degraded = false;
            mockFfmpeg.path = "C:\\превью\\AppData\\Local\\Omnistash\\bin\\ffmpeg.exe";
          }
        }, 500);
        return Promise.resolve({ ok: true });
      },
      ffmpeg_stop: function () {
        if (mockFfmpegTimer) {
          clearInterval(mockFfmpegTimer);
          mockFfmpegTimer = null;
        }
        mockFfmpeg.running = false;
        mockFfmpeg.phase = "cancelled";
        mockFfmpeg.pct = 0;
        return Promise.resolve({ ok: true });
      },
      refresh_meta_start: function () {
        if (mockRefresh.running) {
          return Promise.resolve({ error: "Обновление метаданных уже идёт" });
        }
        mockRefresh = { running: true, done: 0, total: rows.length,
                        current: "", errors: 0, summary: null };
        var step = 0;
        mockRefreshTimer = setInterval(function () {
          step += 1;
          mockRefresh.done = step;
          mockRefresh.current = rows[step - 1] ? rows[step - 1].title : "";
          if (step >= rows.length) {
            clearInterval(mockRefreshTimer);
            mockRefreshTimer = null;
            mockRefresh.running = false;
            mockRefresh.summary = "Метаданные обновлены: " + rows.length +
              " из " + rows.length + " · ошибок 0";
          }
        }, 700);
        return Promise.resolve({ ok: true, total: rows.length });
      },
      refresh_meta_stop: function () {
        if (mockRefreshTimer) {
          clearInterval(mockRefreshTimer);
          mockRefreshTimer = null;
        }
        if (mockRefresh.running) {
          mockRefresh.running = false;
          mockRefresh.summary = "Остановлено: Метаданные обновлены: " +
            mockRefresh.done + " из " + mockRefresh.total +
            " · ошибок " + mockRefresh.errors;
        }
        return Promise.resolve({ ok: true });
      },
      mesh_fetch_video: function (req) {
        req = req || {};
        if (mockMesh.running) {
          return Promise.resolve({ error: "Запрос к участникам уже идёт" });
        }
        mockMesh = { running: true, video_id: Number(req.id),
                     title: "", error: null, summary: null };
        if (mockMeshTimer) clearTimeout(mockMeshTimer);
        mockMeshTimer = setTimeout(function () {
          mockMesh.running = false;
          mockMesh.summary = "Файл получен от участников";
        }, 2500);
        return Promise.resolve({ ok: true });
      },
      mesh_fetch_stop: function () {
        if (mockMeshTimer) clearTimeout(mockMeshTimer);
        mockMesh.running = false;
        mockMesh.summary = "Остановлено";
        return Promise.resolve({ ok: true });
      },
      verify_start: function () {
        mockVerify = { running: true, done: 0, total: 5,
                       current: "файл-1.mp4", checked: 0, filled: 0,
                       broken: [], broken_total: 0, missing: [],
                       missing_total: 0, summary: null, error: null };
        var step = 0;
        mockVerifyTimer = setInterval(function () {
          step += 1;
          mockVerify.done = step;
          mockVerify.checked = step;
          mockVerify.current = "файл-" + step + ".mp4";
          if (step >= 5) {
            clearInterval(mockVerifyTimer);
            mockVerify.running = false;
            mockVerify.broken_total = 1;
            mockVerify.broken = [{
              video_id: 4, file_id: 9, title: "Файл без личности",
              path: "D:\\видео\\библиотека\\битое.mp4",
              expected: "sha256:aa", actual: "sha256:bb"
            }];
            mockVerify.summary = "Проверено 5 из 5 · битых 1 · без хеша 0 · нет файла 0";
          }
        }, 600);
        return Promise.resolve({ ok: true });
      },
      verify_stop: function () {
        if (mockVerifyTimer) clearInterval(mockVerifyTimer);
        mockVerify.running = false;
        mockVerify.summary = "Остановлено: проверено " + mockVerify.checked +
          " из " + mockVerify.total + " · битых " + mockVerify.broken_total;
        return Promise.resolve({ ok: true });
      },
      repair_broken: function () {
        return Promise.resolve({ queued: mockVerify.broken_total });
      },
      save_fields: function (req) {
        return Promise.resolve({ ok: true,
                                 updated: ((req || {}).ids || []).length });
      },
      get_thumb: function () {
        return Promise.resolve({ ok: true, data: mockThumbUri() });
      },
      get_thumbs: function (req) {
        // В моке обложки есть у «нечётных» id - как has_thumb в фикстурах.
        var thumbs = {};
        (((req || {}).ids) || []).forEach(function (id) {
          if (id % 2 === 1) thumbs[String(id)] = mockThumbUri();
        });
        return Promise.resolve({ thumbs: thumbs });
      },
      open_file: function (req) {
        return Promise.resolve({ ok: true,
                                 path: "(превью) видео " + (req || {}).id + ".mp4" });
      },
      open_folder: function (req) {
        return Promise.resolve({ ok: true,
                                 path: "(превью) папка для " + (req || {}).id });
      },
      pick_folder: function () {
        // В превью «выбираем» новую папку - тот же контракт, что у окна.
        return Promise.resolve({ path: "D:\\видео\\подборки" });
      },
      open_log: function () {
        return Promise.resolve({ ok: true, path: "(превью) omnistash.log" });
      },
      start_scan: function () {
        mockScan = { running: true, done: 0, total: 120,
                     path: "D:\\видео\\библиотека", summary: null,
                     duplicates: [], possible_moves: [], dup_count: 0,
                     move_count: 0 };
        setTimeout(function () {
          mockScan = {
            running: false, done: 120, total: 120, path: "",
            summary: "Готово: скан 120 файлов, копий найдено 1, " +
                     "похоже на переезд 1",
            duplicates: [], dup_count: 1, move_count: 1,
            possible_moves: [
              { video_id: 7, title: "Переехавшее видео",
                path: "D:\\видео\\подборки\\Переехавшее [mov00000001].mp4",
                other: "E:\\Внешний 4ТБ\\Переехавшее [mov00000001].mp4",
                from: "Внешний 4ТБ" }
            ]
          };
        }, 1600);
        return Promise.resolve({ ok: true });
      },
      stop_scan: function () { return Promise.resolve({ ok: true }); },
      duplicates: function () {
        return Promise.resolve({ groups: JSON.parse(JSON.stringify(mockDupes)),
                                 count: mockDupes.length, files: 2 });
      },
      dedupe_resolve: function (req) {
        mockDupes = mockDupes.filter(function (g) {
          return g.video_id !== Number(req.video_id);
        });
        return Promise.resolve({ ok: true, removed: ["путь/к/файлу"],
                                 errors: [], kept: "путь/к/оставленному",
                                 title: "Два раза" });
      },
      migrate_preview: function (req) {
        var target = mockStorages.filter(function (s) {
          return s.id === (req || {}).target_storage_id && s.status === "active";
        })[0];
        return Promise.resolve({
          ok: true, count: 2, bytes: 1234567,
          conflicts: [{ path: "D:\\видео\\библиотека\\а.mp4",
                        target: (target ? target.path : "E:\\") + "\\а.mp4" }],
          conflict_total: 1, already: 1, missing: [], missing_total: 0,
          same_storage: 0,
          target: { id: target ? target.id : "", path: target ? target.path : "",
                    label: target ? target.label : "" }
        });
      },
      migrate_start: function () {
        mockMigrate = { running: true, done: 0, total: 2, bytes_done: 0,
                        bytes_total: 1234567, current: "первый.mp4",
                        summary: null, errors: [] };
        var step = 0;
        mockMigrateTimer = setInterval(function () {
          step += 1;
          mockMigrate.done = Math.min(step, 2);
          mockMigrate.bytes_done = Math.min(step * 620000, 1234567);
          mockMigrate.current = "файл-" + step + ".mp4";
          if (step >= 2) {
            clearInterval(mockMigrateTimer);
            mockMigrate.running = false;
            mockMigrate.summary = "Перенесено 2 из 2 (1.2 МиБ)";
          }
        }, 700);
        return Promise.resolve({ ok: true, count: 2, bytes: 1234567,
                                 conflict_total: 1 });
      },
      migrate_stop: function () {
        if (mockMigrateTimer) clearInterval(mockMigrateTimer);
        mockMigrate.running = false;
        mockMigrate.summary =
          "Перенос остановлен - уже перенесённое осталось в цели";
        return Promise.resolve({ ok: true });
      },
      repack_preview: function () {
        return Promise.resolve({
          ok: true,
          template: "%(channel)s/%(upload_date)s - %(title)s [%(id)s].%(ext)s",
          selected: 4, count: 2, rename_total: 2, unchanged: 1, bytes: 734003200,
          rename: [
            { video_id: 1, title: "Первый ролик",
              from: "D:\\видео\\библиотека\\Первый ролик [aaa111bbb22].mp4",
              to: "D:\\видео\\библиотека\\Автор\\20250101 - Первый ролик [aaa111bbb22].mp4" },
            { video_id: 2, title: "Второй ролик",
              from: "D:\\видео\\библиотека\\Второй ролик [ccc333ddd44].mp4",
              to: "D:\\видео\\библиотека\\Автор\\20250202 - Второй ролик [ccc333ddd44].mp4" }
          ],
          conflicts: [{ path: "x", target: "y", title: "Чужой файл" }],
          conflict_total: 1,
          no_meta: [{ title: "Без имени", reason: "нет метаданных площадки (локальный файл)" }],
          no_meta_total: 1
        });
      },
      repack_start: function () {
        mockRepack = { running: true, done: 0, total: 3, current: "первый.mp4",
                       summary: null, error: null, errors: [] };
        var step = 0;
        mockRepackTimer = setInterval(function () {
          step += 1;
          mockRepack.done = Math.min(step * 2, 3);
          mockRepack.current = "файл-" + step;
          if (step >= 2) {
            clearInterval(mockRepackTimer);
            mockRepack.running = false;
            mockRepack.summary = "Переименовано 2 из 2, удалено пустых папок 1";
          }
        }, 700);
        return Promise.resolve({ ok: true, count: 2, conflict_total: 1,
                                 no_meta_total: 1 });
      },
      repack_stop: function () {
        if (mockRepackTimer) clearInterval(mockRepackTimer);
        mockRepack.running = false;
        mockRepack.summary = "Переупаковка остановлена - уже переименованное осталось";
        return Promise.resolve({ ok: true });
      },
      storage_add: function (req) {
        if ((req || {}).path === "D:\\видео\\библиотека") {
          return Promise.resolve({ hint: "already" });
        }
        var created = { id: "st_" + Math.random().toString(16).slice(2, 10),
                        path: req.path, label: "подборки", kind: "local",
                        status: "active", enabled: 1, recursive: 1,
                        available: 1, free_bytes: 12345678901,
                        missing_since: null, detached_at: null };
        mockStorages.push(created);
        return Promise.resolve({ ok: true, storage: created,
                                 default_storage_id: settings.default_storage_id });
      },
      storage_check: function () { return Promise.resolve({ ok: true }); },
      storage_set_path: function (req) {
        var s = mockStorages.filter(function (x) { return x.id === req.id; })[0];
        if (s) s.path = req.path;
        return Promise.resolve({ ok: true, files: 12, present: 12,
                                 old_path: "старый", new_path: req.path });
      },
      storage_preview_detach: function (req) {
        var s = mockStorages.filter(function (x) { return x.id === req.id; })[0] || {};
        return Promise.resolve({ label: s.label || "?", path: s.path || "",
                                 files: 1240, detached: 1180,
                                 local_deleted: 60, kept_elsewhere: 0,
                                 status: s.status });
      },
      storage_detach: function (req) {
        var s = mockStorages.filter(function (x) { return x.id === req.id; })[0];
        if (s) s.status = "detached";
        return Promise.resolve({ ok: true, label: s ? s.label : "?",
                                 files_removed: 1240,
                                 kept_trace: !!req.keep_trace });
      },
      storage_restore: function (req) {
        var s = mockStorages.filter(function (x) { return x.id === req.id; })[0];
        if (s) s.status = "active";
        return Promise.resolve({ ok: true, storage: s });
      },
      storage_forget: function (req) {
        mockStorages = mockStorages.filter(function (x) { return x.id !== req.id; });
        return Promise.resolve({ ok: true, label: "забыто" });
      },
      storage_enable: function (req) {
        var s = mockStorages.filter(function (x) { return x.id === req.id; })[0];
        if (s) s.enabled = req.enabled ? 1 : 0;
        return Promise.resolve({ ok: true });
      },
      storage_set_default: function (req) {
        settings.default_storage_id = req.id;
        return Promise.resolve({ ok: true, default_storage_id: req.id });
      },
      queue_start: function () {
        mockDl.running = true;
        mockDl.attempted += 1;
        mockDl.current = { id: 1, title: "Ночной дождик [dQw4w9WgXcQ].mp4",
                           percent: 0, stage: "файл", speed: 1048576, eta: 7 };
        return Promise.resolve({ ok: true, queued: 3 });
      },
      queue_stop: function () {
        mockDl.running = false;
        mockDl.current = null;
        return Promise.resolve({ ok: true });
      },
      queue_retry: function (req) {
        var retried = mockDl.failed;
        mockDl.failed = 0;
        // attempt_chain - тот же результат, что у бэка: сводка называет,
        // какая дорога прогоняется (превью не выдумывает «цепочку»).
        return Promise.resolve({ ok: true, retried: retried,
                                 attempt_chain: !!(req && req.attempt_chain) });
      },
      sync_start: function () {
        mockSync.running = true;
        mockSync.index = 1;
        mockSync.total = 1;
        mockSync.current = "Тестовый плейлист";
        mockSync.results = [];
        mockSync.new_total = 0;
        mockSync.queued = 0;
        mockSync.fetch = { got: 0, total: 3 };
        return Promise.resolve({ ok: true, sources: 1 });
      },
      sync_stop: function () {
        mockSync.running = false;
        mockSync.meta_active = false;
        mockSync.meta = null;
        mockSync.fetch = null;
        mockSync.stage = null;
        return Promise.resolve({ ok: true });
      },
      sync_queue_new: function () {
        mockSync.queued = mockSync.new_total;
        return Promise.resolve({ queued: mockSync.new_total });
      },
      add_start: function (req) {
        req = req || {};
        if (!(req.url || "").trim()) {
          return Promise.resolve(
            { error: "Вставьте ссылку на плейлист, канал или видео" });
        }
        if (mockAddTimer) clearInterval(mockAddTimer);
        var auto = !!req.auto;   // карточка каталога: без экрана плана
        var total = auto ? 1 : 40;
        mockAdd = { phase: "fetching", mode: auto ? "full" : (req.mode || "partial"),
                    storage_id: req.storage_id || null,
                    account_id: req.account_id || null,
                    url: req.url, auto: auto,
                    fetch: { got: 0, total: total }, plan: null, stages: [],
                    result: null, error: null };
        var got = 0;
        mockAddTimer = setInterval(function () {
          got += 1;
          mockAdd.fetch.got = Math.min(got, total);
          if (got < total) return;
          clearInterval(mockAddTimer);
          mockAddTimer = null;
          if (auto) {
            // Одна запись: подтверждение не показывается, пишется сразу.
            mockAdd.phase = "committing";
            setTimeout(function () {
              mockAdd.phase = "done";
              mockAdd.result = {
                stats: { new_videos: 1, known_videos: 0, links_to_create: 1,
                         removed: 0 },
                mode: mockAdd.mode, queued: 1, picker: [], picker_total: 0,
                storage_id: mockAdd.storage_id,
                storage_label: mockStorageLabel(mockAdd.storage_id),
                account_id: mockAdd.account_id, account_label: "",
                title: "(превью) видео из каталога", url: mockAdd.url
              };
            }, 250);
            return;
          }
          mockAdd.phase = "confirm";
          mockAdd.plan = { title: "(превью) Плейлист", channel: "Автор А",
                           kind: "remote", item_count: 40, exists: false,
                           is_mix: false,
                           counts: { new_channels: 2, known_channels: 0,
                                     new_videos: 12, known_videos: 3,
                                     links_to_create: 12, links_existing: 0,
                                     skipped: 1, dupes: 0 } };
        }, 120);
        return Promise.resolve({ ok: true });
      },
      add_confirm: function (req) {
        req = req || {};
        if (req.storage_id !== undefined) {
          mockAdd.storage_id = req.storage_id || null;
        }
        if (req.account_id !== undefined) {
          mockAdd.account_id = req.account_id || null;
        }
        if (req.mode) mockAdd.mode = req.mode;
        mockAdd.phase = "committing";
        setTimeout(function () {
          var full = mockAdd.mode === "full";
          var account = (mockAccount.accounts || []).filter(function (a) {
            return a.id === mockAdd.account_id;
          })[0];
          mockAdd.phase = "done";
          mockAdd.result = {
            stats: { new_videos: 12, known_videos: 3, links_to_create: 12,
                     removed: 0 },
            mode: mockAdd.mode,
            queued: full ? 12 : 0,
            picker: full ? [] : [{ id: 71, title: "(превью) ролик 1",
                                   duration_s: 610 },
                                 { id: 72, title: "(превью) ролик 2",
                                   duration_s: 130 }],
            picker_total: full ? 0 : 12,
            storage_id: mockAdd.storage_id,
            storage_label: mockStorageLabel(mockAdd.storage_id),
            account_id: mockAdd.account_id,
            account_label: account ? account.label : "",
            title: mockAdd.plan ? mockAdd.plan.title : "(превью) Плейлист",
            url: mockAdd.url
          };
        }, 700);
        return Promise.resolve({ ok: true });
      },
      add_close: function () {
        if (mockAddTimer) { clearInterval(mockAddTimer); mockAddTimer = null; }
        mockAdd = { phase: "idle", mode: mockAdd.mode,
                    storage_id: mockAdd.storage_id, url: mockAdd.url,
                    fetch: null, plan: null, stages: [], result: null,
                    error: null };
        return Promise.resolve({ ok: true });
      }
    };
    $("preview-badge").hidden = false;
    bootOnce();
  }

  /* Старт: страницу отдаёт сервер (--serve) - HTTP-клиент ставим сразу,
     выдуманные данные не нужны и не появляются; статический файл превью
     становится моком через 2 с. Все пути сходятся в bootOnce, поэтому UI не
     инициализируется дважды. Мост окна (pywebviewready, js_api) удалён с
     переложением запуска (09.11.2026): окно программы - Flutter. */
  var booted = false;

  function bootOnce() {
    if (booted) return;
    booted = true;
    boot();
  }

  if (httpMode()) {
    http = httpApi();
    if (!httpToken()) {
      httpProblem.unpaired = true;
      httpProblem.shown = t("http.no_token",
                            "ключ доступа не получен - привязка не завершена");
      clientBadge(httpProblem.shown);
    }
    bootOnce();
  } else {
    setTimeout(function () {
      if (httpMode()) {
        // Сервер оказался доступен позже старта - превью не ставим.
        if (!http) http = httpApi();
        bootOnce();
        return;
      }
      installPreview();   // выставит mock, сам вызовет boot()
    }, 2000);
  }
})();
