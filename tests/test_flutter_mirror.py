"""Mirror-страж токенов темы: Dart-ассет сверяется с реестром тем и с CSS.

Что проверяется (без Flutter SDK - ассет парсится как текст, поэтому страж
гоняется и на GitHub-раннере, где UI-тесты не запускаются):
  * ui_flutter/lib/theme_tokens.dart совпадает с генерацией
    tools/build_flutter_theme.py байт-в-байт (вывод детерминирован);
  * порядок id тем, дефолтный id, подписи и флаги dark совпадают с
    app/themes.py (themes.ids(), themes.labels(), темы реестра);
  * hex-роли каждой темы совпадают с themes.css_vars переменная-в-переменная,
    и в Dart нет ролей вне реестра;
  * пары контраста в Dart - те же имена и пороги, что themes.CONTRAST_PAIRS;
  * границы шрифта и формула высоты строки - те же числа, что константы
    app/themes.py (FONT_SIZE_*, FONT_SCALE_*, ROW_MIN, ROW_FACTOR);
  * метрики в Dart - те же числа, что блок :root в ui_src/app.css, включая
    тройки cubic-bezier (веяния DESIGN-UI §2.7);
  * theme.dart не держит hex-литералов, размеров и длительностей числом, и
    имена ролей, которые он читает, существуют в каждой теме реестра;
  * проводка вызовов фасада в Dart повторяет канонную форму тела
    (пустое тело `{}` когда аргумента нет, `[аргумент]` когда есть -
    ui_src/app.js:547);
  * экран библиотеки читает форму ответа фасада из app/repo.py (`rows`,
    `total`), размер страницы из `PAGE` и период опроса из `POLL_MS`
    ui_src/app.js - не изобретает свои числа;
  * карта цветов статусов строки совпадает с правилами `.status[data-s=...]`
    в ui_src/app.css (known и unavailable читаются базовой подписью muted);
  * сортируемые колонки Flutter (`kSortableColumns`) - тот же порядок и
    подписи, что `LIST_COLS` в ui_src/app.js, и те же ключи, что белый
    список сервера `ORDER_COLS` в app/repo.py; гейты колонок (`col_*`) и
    ключи сохранения порядка (`sort_col`, `sort_dir`) существуют в схеме
    настроек; колонка `check` без sortable исключена из сверки - названо;
     * табы Flutter (`kTabLabels`, `kTabStubs`, `kTabsBuilt`) - тот же порядок
       подписей, что
    `TAB_RU` в ui_src/app.js (динамические вкладки площадок `platform`
    исключены - названо); каждая не построенная вкладка называет волну, а
    построенная Библиотека (W2) заглушки не имеет;
  * карточка видео (шаг W2 3): подписи kv - порядок `add(...)` из `openDetail`,
    поля канона, которые не рисуются, названы волной; ряд действий - подписи
    из `data-detail`, построенные совпадают с каноном по порядку, права
    сверяются с `app/http/scopes.py` (SCOPE_OF и SCOPES), `watch` остаётся
    маршрутным правом (media.py), нативные цели (open_folder/open_file/open_url)
    не вызываются по HTTP; списки статусов по действиям - guard-ы канона и
    словарь статусов (CHECK videos и STATUS_LABELS); блоки карточки
    (detailThumbHtml, detailMarksHtml, raw_json) построены или названы волной;
    поля карточки читаются только из `repo.video_detail`, метки аудио - из
    `app/audio.py`;
  * `GET /whoami` и `GET /watch/<id>` - один путь на трёх сторонах (Dart,
    ui_src/app.js, app/http/server.py); тексты отказа - значения `app/i18n.py`;
  * грид и группа (шаг W2 4): ячейки строки - полный `LIST_COLS` (ключ,
    подпись, гейт, веса wide/narrow из канонных px), ключи сортировки против
    `sortable` и белого списка `ORDER_COLS`, breakpoint узкого экрана против
    `max-width: 900px`, единицы `humanSize`, плюрализация `plural`, aria-
    подписи чекбоксов; панель целей - порядок и `data-need` ряда `sel-bar` из
    ui_src/index.html, каждая не построенная цель обязана называть волну;
    тексты диалогов и сводок - строки канона (`openMark`/`openBulk`/`bulkApply`/
    `runCollect`/`bulkRemoveRows`), подсказки сверяются по цепочке конкатенации
    литералов app.js; проводки `bulk_*` - ключи, которые читает app/gui.py,
    whitelist пометок - `repo.save_fields`, `adult_confirm` читается из отказа
    сервера (текст не дублируется в клиенте), после отказа повтор не
    отправляется; механизм диалога §3.8 - выход `-decline`/`-close`, Enter и
    Escape ведут выход, disabled пропускаются, «Принять» включается только
    галкой; барьеры диалогов читают `veilColor` темы (не менее четырёх);
  * подложка диалога (`--veil` каждой темы) и ширины кольца фокуса
    (`--focus-ring`) перенесены числом и сверяются с реестром тем и с CSS;
    экраны обязаны читать `veilColor` и `focusRing`, а не писать литералы;
  * длинные тексты в Dart пишутся соседними литералами: страж соединяет их,
    иначе проверка «называет волну» видела бы огрызок;
  * choices поля theme в схеме настроек - тот же порядок, что список тем в
    Flutter, иначе настройка не применится к Flutter-окну;
  * расхождение называется: битый hex, переставленный порядок id, изменённая
    метрика, изменённый размер страницы, выдуманный ключ `rows`, переименованная
    или лишняя колонка, битый гейт, переставленные табы, заглушка без волны,
    поле или действие карточки без имени и без волны, выдуманные поля и метки,
    расхождение права цели, потерянный /whoami или /watch, сдвинутый veil и
    литерал в production-коде дают отказ с текстом, а не молчание; на шаге 4 -
    переименованная или переставленная ячейка грида, сдвинутый вес или
    breakpoint, выдуманный ключ сортировки, переставленная или неназванная
    цель панели, изменённый скоуп цели, изменённый текст сводки или подсказки,
    потерянный `confirm`, выдуманный ключ проводки, поле вне whitelist,
    выдуманный текст серверного отказа, потерянный `adult_confirm` и повтор
    цели после него, потерянная ловушка Escape и выход диалога; на шаге W3b -
    выдуманный текст карточки доступа, константа без ключа словаря, переставленная
    часть caption, снятый гейт «только у сервера», /pair с предъявленным ключом
    или с другим телом, сдвинутый список loopback-адресов, напечатанное значение
    токена, «Принять» без галки и построенный виджет под заглушкой дают отказ
    с текстом, а не молчание; на шаге W3b шаг 3 - выдуманный текст карточки
    хранилищ, сменённое право мутаций, обещание «Хранилищ нет» из молчания,
    отвязка без подсчёта потерь, пустой путь названный после запроса,
    вернувшийся проводник папки, диалог с дефолтом «принять» и форма тела
    `storage_enable` - каждый назван отказом; на шаге W3b шаг 4 - сменённая
    подпись состояния ffmpeg, выдуманный текст оверлея, сменённое право цели,
    скачивание при открытии диалога без нажатия человека (§3.7), потерянная
    фаза хода, лишняя цель остановки, ход из не того поля poll, интервал
    опроса числом и диалог с дефолтом «качать» - каждый назван отказом; на шаге
    W3b шаг 5 - сменённая подпись «забыть», выдуманный текст входа, сменённое
    право целей, вход при открытии оверлея, вернувшееся окно входа как цель
    NATIVE (§2), тело account_import не с {text}, потерянная цель
    account_forget, печать подсказки секретов из oauth_status (§8), заглушка
    «Аккаунтов нет» до ответа сервера и подпись без источника poll, диалог с
    дефолтом «Добавить куки», поле куков без канонной подписи, цель без
    _gate, потерянная встройка и вернувшаяся заглушка аккаунтов - каждый
    назван отказом; на шаге W3b шаг 6 - сменённая подпись «идёт », выдуманный
    текст прогона, дублированный отказ бэкенка текстом клиента (§8), сменённое
    право целей, «Остановить» вне ветки running, ход из не того поля poll,
    интервал числом, заглушка хода, обещающая «Метаданные обновлены», подпись
    без источника poll, потерянная цель остановки, потерянная встройка и
    вернувшаяся заглушка метаданных - каждый назван отказом.
  * операции с диском (W6): подписи переупаковки/переноса/сверки и дубликатов
    сверены со строками app.js/index.html, цели и права - с SCOPE_OF, формы
    тел - с app/api/transfer.py, verify.py и app/gui.py, поля poll - со
    снимками gui.py, разрушительные шаги - через подтверждение §3.8,
    непрочитанное названо источником; переименованный текст, выдуманная
    константа, сменённое право, потерянная цель или ключ тела, выдуманное
    поле poll, цель до гейта права, потерянное подтверждение, дублированный
    отказ бэка, обещающая итог подпись непрочитанного и потерянная встройка
    дают отказ с текстом.
  * вкладки площадок и каталог площадки (W6, Ш1.7): подписи панели сверены
    со строками app.js/index.html, фильтр вкладок - с renderPlatformTabs
    (контент, не скрыта, взрослая только при 18+ и флаге), страница и чипсы -
    с числами phLoad/phTags, сортировки - с селектами index.html, режимы и
    подписи каталога - с catCaption, виды отказа - с CatalogError и отменой
    API, поля карточек - с app/catalog.py, каналов - с repo.channels_recent,
    строки площадки - с repo.list_videos, progress - с _cat_progress, права
    целей - со SCOPE_OF; переименованный текст, смазанный kind, потерянная
    подсказка blocked, повтор при unsupported, выдуманное поле и
    непрочитанное, обещающее пустоту, дают отказ с текстом.
  * фильтры библиотеки, счётчики шапки и бейдж очереди (W6, паритет-1):
    поиск сверяется с debounce 260 мс поля #search, набор status/query/
    rating_min/tag/media_kind обязан стоять в каждом запросе страницы
    (первая, догрузка, перечитывание) вместе с exclude_adult: true; подписи
    селектов - option канона index.html, чипсы тегов - tags_popular
    {limit: 40} и подпись name (n); шесть подписей шапки - renderStats, их
    поля - ключи repo.stats; бейдж очереди читает stats.queued и скрыт при
    нуле; непрочитанные счётчики названы, а не выданы нулями; переименованная
    подпись, потерянный фильтр, снятый exclude_adult, чужой лимит тегов,
    разделитель разрядов не NBSP и подпись непрочитанного, обещающая пустоту,
    дают отказ с текстом.
  * переработка библиотеки (S2+S3 UX-аудита): одна строка фильтров (поиск
    всегда видим, панель статуса/рейтинга/типа/тегов раскрывается кнопкой,
    вид и размер в той же строке, чипсы активных фильтров и сброс), три
    главных счётчика компактной строкой подвала из kStatsCounters (остальные
    числа - в дереве и очереди), один канал статуса из семи источников с
    уровнем и сворачиваемым журналом без заглушек пустоты, пустые состояния
    пула (добавление) и фильтра (сброс); спрятанный поиск, постоянно
    раскрытая панель, потерянный чипс, сброс без очистки, урезанная строка
    подвала, потерянный источник статуса, вернувшаяся заглушка и пул без
    добавления названы отказом.
  * командный слой (L2 UX): таблица клавиш Flutter сверена с глобальной
    строкой DESIGN-UI §5.3 (`Esc`, `Ctrl+F`, `Ctrl+.`), каждая команда имеет
    ровно свою привязку и подпись шпаргалки, шпаргалка строится из той же
    таблицы и закрывается механизмом §3.8, в текстовом поле команды не
    перехватываются (кроме Esc), библиотека ведёт команды теми же целями, что
    кнопки, а F5 при идущей работе спрашивает подтверждение; потерянная или
    сдвинутая привязка, снятый Ctrl, скопированный руками список, чужой выход
    диалога, потерянное исключение Esc, F5 без подтверждения и не той целью,
    поле без узла фокуса и недостижимая шпаргалка дают отказ с текстом.
"""

import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

SRC = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SRC / "tools"))

from app import i18n, settings_schema, themes  # noqa: E402 - путь добавлен выше
from app.http import scopes  # noqa: E402 - путь добавлен выше
import build_flutter_theme as gen  # noqa: E402 - путь добавлен выше
import check_flutter_mirror as mirror  # noqa: E402 - путь добавлен выше


def _patch(text: str, old: str, new: str) -> str:
    """Замена канонного фрагмента кода для guard-теста: anchor проверяется,
    иначе тест называет потерянный код сверки вместо молчаливого совпадения."""
    assert old in text, f"нет фрагмента {old!r} - guard-тест потерял код сверки"
    return text.replace(old, new)


def _stub_back(settings: str, key: str, caption: str) -> str:
    """Возврат transient-виджета в заглушки: список заглушек схемы пуст
    (все виджеты построены на W3b и W3c шаг 1), поэтому тест вписывает
    названную заглушку под построенной карточкой и требует, чтобы страж
    назвал противоречие - заглушка пряжет реальную карточку (§8)."""
    return _patch(settings,
                  "const Map<String, String> kSettingsWidgetsNotBuilt = "
                  "<String, String>{};",
                  "const Map<String, String> kSettingsWidgetsNotBuilt = "
                  "<String, String>{\n"
                  f"  '{key}':\n      '{caption}',\n}};")


class FlutterMirrorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.parsed = mirror.parse(mirror.TOKENS.read_text(encoding="utf-8"))

    def test_tokens_match_generation(self):
        """Ассет либо совпадает с генерацией, либо его правил кто-то руками."""
        self.assertEqual(mirror.generation_problems(), [],
                         mirror.generation_problems())
        self.assertEqual(mirror.TOKENS.read_text(encoding="utf-8"), gen.render(),
                         "theme_tokens.dart не совпадает с генерацией")

    def test_ids_labels_and_default_match_registry(self):
        self.assertEqual(self.parsed["ids"], list(themes.ids()),
                         "порядок id тем в Flutter расходится с themes.ids()")
        self.assertEqual(self.parsed["default"], themes.DEFAULT_THEME,
                         "дефолтная тема в Flutter не themes.DEFAULT_THEME")
        self.assertEqual(self.parsed["labels"],
                         {item["id"]: item["label"] for item in themes.themes()},
                         "подписи тем расходятся с реестром")
        self.assertEqual(self.parsed["dark"],
                         {item["id"]: bool(item["dark"]) for item in themes.themes()},
                         "флаги dark расходятся с реестром")

    def test_roles_match_registry_variable_by_variable(self):
        for theme_id in themes.ids():
            registry = themes.css_vars(theme_id)
            dart_roles = self.parsed["colors"][theme_id]
            for name in themes.PALETTE_VARS:
                key = name.lstrip("-")
                self.assertEqual(dart_roles[key], int(registry[name][1:], 16),
                                 f"{theme_id} {key}: Dart не равен реестру "
                                 f"{registry[name]}")
            self.assertEqual(set(dart_roles),
                             {name.lstrip("-") for name in themes.PALETTE_VARS},
                             f"{theme_id}: набор ролей не равен реестру")

    def test_contrast_pairs_match_registry(self):
        expected = [(fg.lstrip("-"), bg.lstrip("-"), float(floor))
                    for fg, bg, floor in themes.CONTRAST_PAIRS]
        self.assertEqual(self.parsed["pairs"], expected,
                         "пары контраста в Flutter расходятся с реестром")
        self.assertEqual(len(self.parsed["pairs"]), len(themes.CONTRAST_PAIRS),
                         "часть контрастных пар потеряна: тема не сверяется")

    def test_font_bounds_and_row_formula_match_constants(self):
        fonts = {name: float(value) for name, value in self.parsed["fonts"].items()}
        self.assertEqual(fonts, {
            "sizeMin": float(themes.FONT_SIZE_MIN),
            "sizeMax": float(themes.FONT_SIZE_MAX),
            "sizeDefault": float(themes.FONT_SIZE_DEFAULT),
            "scaleMin": float(themes.FONT_SCALE_MIN),
            "scaleMax": float(themes.FONT_SCALE_MAX),
            "scaleDefault": float(themes.FONT_SCALE_DEFAULT),
            "rowMin": float(themes.ROW_MIN),
            "rowFactor": float(themes.ROW_FACTOR),
        }, "границы шрифта и множитель строки расходятся с app/themes.py")
        # Тот же расчёт, что themes.row_height: max(rowMin, size * factor).
        size = float(themes.FONT_SIZE_DEFAULT)
        self.assertGreaterEqual(fonts["rowMin"], size * fonts["rowFactor"] - 1.0,
                                "нижняя граница строки мельчает относительно текста")

    def test_metrics_match_css_root(self):
        expected = gen.metric_values()
        self.assertEqual(self.parsed["metrics"], expected,
                         "метрики Flutter расходятся с :root в ui_src/app.css")
        # Веяния: тройки cubic-bezier переносятся числом, а не «кривая по памяти».
        for name, value in expected.items():
            if value.startswith("Cubic("):
                self.assertTrue(self.parsed["metrics"][name].startswith("Cubic("),
                                f"{name}: кривая движения не перенесена из CSS")

    def test_production_code_has_no_literals(self):
        """production-код Flutter читает токены, а не пишет цвета и размеры числом."""
        self.assertEqual(mirror.literal_problems(), [], mirror.literal_problems())
        for name in mirror.PRODUCTION_FILES:
            text = (mirror.LIB / name).read_text(encoding="utf-8")
            names = set(mirror.ROLE_CALL.findall(text))
            self.assertTrue(
                names <= {key.lstrip("-") for key in themes.PALETTE_VARS},
                f"{name} читает роли вне реестра: {sorted(names)}")
        theme_text = (mirror.LIB / "theme.dart").read_text(encoding="utf-8")
        self.assertTrue(mirror.ROLE_CALL.findall(theme_text),
                        "theme.dart не читает ни одной роли темы - палитра "
                        "берётся не из токенов")

    def test_status_roles_match_css(self):
        """Карта цветов статусов строки - тот же источник, что app.css.

        На шаге 4 карта переехала в grid_cells.dart: статусный маркер рисуется
        ячейкой грида, подпись строки читает её импортом из library_view.dart -
        источник тот же, файл другой (названо в страже).
        """
        css = mirror.css_status_roles()
        cells = (mirror.LIB / "grid_cells.dart").read_text(encoding="utf-8")
        self.assertEqual(mirror.dart_status_roles(cells), css,
                         "карта статусов Flutter расходится с ui_src/app.css")
        self.assertEqual(mirror.status_roles_problems(), [],
                         mirror.status_roles_problems())
        # known и unavailable не имеют отдельного правила - базовая подпись.
        self.assertEqual(css["known"], "muted",
                         "статус known должен читаться ролью muted")
        self.assertEqual(css["unavailable"], "muted",
                         "статус unavailable должен читаться ролью muted")

    def test_page_and_poll_match_the_canonical_sources(self):
        """Размер страницы и период опроса взяты из ui_src/app.js, не из головы."""
        self.assertEqual(mirror.contract_source_problems(), [],
                         mirror.contract_source_problems())
        js = (SRC / "ui_src" / "app.js").read_text(encoding="utf-8")
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        self.assertRegex(js, r"var PAGE\s*=\s*120",
                         "источник PAGE не назван в ui_src/app.js")
        self.assertIn("const int kPageLimit = 120;", view,
                      "Flutter тянет не ту страницу: PAGE из app.js не применён")
        self.assertRegex(js, r"var POLL_MS\s*=\s*500",
                         "источник POLL_MS не назван в ui_src/app.js")
        self.assertIn("const int kPollIntervalMs = 500;", view,
                      "Flutter опрашивает с другой частотой: POLL_MS из app.js")

    def test_rows_key_matches_the_repo_source(self):
        """Форма ответа списка строк сверяется с app/repo.py: list_videos."""
        repo_src = (SRC / "app" / "repo.py").read_text(encoding="utf-8")
        self.assertIn('"rows": rows', repo_src,
                      "app/repo.py не возвращает rows - источник формы потерян")
        self.assertIn('"total":', repo_src,
                      "app/repo.py не возвращает total - счётчик строк потерян")
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        self.assertIn("const String kRowsKey = 'rows'", view,
                      "Flutter читает не rows: форма ответа выдумана клиентом")

    def test_broken_status_map_is_named(self):
        cells = (mirror.LIB / "grid_cells.dart").read_text(encoding="utf-8")
        broken = _patch(cells, "'downloaded': 'ok'", "'downloaded': 'info'")
        problems = mirror.status_roles_problems(broken)
        self.assertTrue(any("downloaded" in line for line in problems),
                        f"расхождение статуса не названо: {problems}")

    def test_changed_page_size_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = view.replace("const int kPageLimit = 120;",
                              "const int kPageLimit = 300;")
        problems = mirror.contract_source_problems(broken)
        self.assertTrue(any("kPageLimit" in line for line in problems),
                        f"расхождение страницы не названо: {problems}")

    def test_invented_rows_key_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = view.replace("const String kRowsKey = 'rows'",
                              "const String kRowsKey = 'videos'")
        problems = mirror.contract_source_problems(broken)
        self.assertTrue(any("rows" in line for line in problems),
                        f"выдуманный ключ не назван: {problems}")

    def test_sortable_columns_match_js_and_repo(self):
        """Колонки Flutter - тот же порядок и подписи, что LIST_COLS, и те же
        ключи, что белый список сервера ORDER_COLS."""
        js_cols = mirror.js_list_columns()
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        dart = mirror.dart_sortable_columns(view)
        self.assertEqual(dart, js_cols,
                         "колонки Flutter расходятся с LIST_COLS из ui_src/app.js")
        self.assertEqual(sorted(col for _label, col, _gate in dart),
                         sorted(mirror.repo_order_cols()),
                         "ключи сортировки Flutter != белый список ORDER_COLS")
        self.assertEqual(mirror.sortable_columns_problems(), [],
                         mirror.sortable_columns_problems())
        # Колонка check без sortable исключена из сверки - это названо в страже.
        self.assertNotIn("check", [col for _label, col, _gate in js_cols],
                         "колонка выбора не сортируется и не должна быть в списке")

    def test_column_gates_and_sort_keys_are_schema_keys(self):
        """Гейты колонок и ключи сохранения порядка существуют в схеме."""
        schema = {item["key"] for item in settings_schema.FIELDS}
        for _label, _col, gate in mirror.js_list_columns():
            if gate:
                self.assertIn(gate, schema, f"гейт {gate} не в схеме настроек")
        self.assertIn("sort_col", schema,
                      "схема не имеет sort_col - сохранение порядка пишет в никуда")
        self.assertIn("sort_dir", schema,
                      "схема не имеет sort_dir - сохранение порядка пишет в никуда")

    def test_column_toggle_defaults_off_in_mirror(self):
        """Необязательные колонки выключены по умолчанию: зеркало = схема."""
        settings_text = mirror.SETTINGS_FILE.read_text(encoding="utf-8")
        fields = {entry["key"]: entry
                  for entry in mirror.dart_settings_fields(settings_text)}
        for key in ("col_media", "col_size", "col_views", "col_likes",
                    "col_comments", "col_sync", "col_tags"):
            self.assertIs(fields[key].get("default"), False,
                          f"{key}: Dart-зеркало включило колонку")
            self.assertIs(settings_schema.field(key)["default"], False,
                          f"{key}: схема включила колонку")

    def test_main_columns_stay_ungated(self):
        """Пять основных колонок не скрываются: у них нет гейта col_*."""
        js = {key: gate for key, _label, gate, _sortable, _w, _n
              in mirror.js_all_list_cols()}
        for key in ("status", "title", "channel", "duration", "date"):
            self.assertEqual(js[key], "",
                             f"{key}: основная колонка получила гейт и пропадёт")

    def test_tabs_match_js_and_stubs_name_the_wave(self):
        """Порядок табов - TAB_RU; все вкладки построены, заглушек нет."""
        tabs_text = (mirror.LIB / "tabs.dart").read_text(encoding="utf-8")
        self.assertEqual(mirror.dart_tab_labels(tabs_text),
                         mirror.js_tab_labels(),
                         "порядок табов Flutter расходится с TAB_RU из app.js")
        self.assertEqual(mirror.tabs_problems(), [], mirror.tabs_problems())
        stubs = mirror.dart_tab_stubs(tabs_text)
        labels = mirror.dart_tab_labels(tabs_text)
        built = mirror.dart_tab_built(tabs_text)
        self.assertEqual(built, labels,
                         "не все вкладки названы построенными: Библиотека (W2), "
                         "Синхронизация и Очередь (W6), Настройки (W3 шаг 1)")
        self.assertEqual(stubs, {},
                         "заглушки остались под построенными вкладками")
        self.assertNotIn(labels[0], stubs,
                         "построенная Библиотека (W2) имеет заглушку - она прячет экран")

    # -- взрослая вкладка (W6-параллель) ----------------------------------------

    def test_adult_tab_matches_canon(self):
        """Вкладка 18+ сверена с i18n, SCOPE_OF и каноном гейта."""
        self.assertEqual(mirror.adult_problems(), [], mirror.adult_problems())
        self.assertEqual(mirror.adult_shell_problems(), [],
                         mirror.adult_shell_problems())
        tabs = mirror.TABS_FILE.read_text(encoding="utf-8")
        for name, key in mirror.ADULT_TEXT_KEYS.items():
            self.assertEqual(mirror.dart_text_constant(tabs, name, "tabs.dart"),
                             i18n.t(key, "ru"), f"{name} != i18n {key}")
        self.assertEqual(scopes.scope_for("legal_state"), "read",
                         "чтение факта 18+ не под read")
        self.assertEqual(scopes.scope_for("legal_accept"), "queue",
                         "подтверждение 18+ не под queue")
        for target in ("adult_tab_show", "adult_tab_hide"):
            self.assertEqual(scopes.scope_for(target), "server_config",
                             f"{target} не под server_config - флаг вкладки "
                             "менялся бы без права настройки")

    def test_adult_visibility_without_fact_is_named(self):
        """Флаг один (без adult_ok) в видимости вкладки - названный отказ S-E1."""
        app = mirror.APP_FILE.read_text(encoding="utf-8")
        broken = _patch(app, "_adultConfirmedAt.isNotEmpty && _adultShown",
                        "_adultShown")
        problems = mirror.adult_shell_problems(broken)
        self.assertTrue(any("adult_ok" in line for line in problems), problems)

    def test_adult_wrong_scope_is_named(self):
        tabs = mirror.TABS_FILE.read_text(encoding="utf-8")
        broken = _patch(tabs, "const String kAdultAcceptScope = 'queue';",
                        "const String kAdultAcceptScope = 'read';")
        problems = mirror.adult_problems(broken)
        self.assertTrue(any("legal_accept" in line and "queue" in line
                            for line in problems), problems)

    def test_adult_accept_without_aup_is_named(self):
        app = mirror.APP_FILE.read_text(encoding="utf-8")
        broken = _patch(app, "{'adult': true, 'aup': true}", "{'adult': true}")
        problems = mirror.adult_shell_problems(broken)
        self.assertTrue(any("aup" in line for line in problems), problems)

    def test_adult_lost_hide_is_named(self):
        app = mirror.APP_FILE.read_text(encoding="utf-8")
        broken = _patch(app, "await facade.call('adult_tab_hide', null);",
                        "await facade.call('adult_tab', null);")
        problems = mirror.adult_shell_problems(broken)
        self.assertTrue(any("adult_tab_hide" in line or "скрытие" in line
                            for line in problems), problems)

    def test_adult_unsigned_right_is_named(self):
        app = mirror.APP_FILE.read_text(encoding="utf-8")
        broken = _patch(app, "if (!access.has(kAdultConfigScope)) {", "if (false) {")
        problems = mirror.adult_shell_problems(broken)
        self.assertTrue(any("kAdultConfigScope" in line for line in problems),
                        problems)

    # -- вкладка «Очередь» (W6) -------------------------------------------------

    def test_queue_tab_matches_canon_and_scopes(self):
        """Очередь: тексты канона, три цели воркера и enqueue под queue."""
        self.assertEqual(mirror.queue_problems(), [], mirror.queue_problems())
        view = mirror.QUEUE_FILE.read_text(encoding="utf-8")
        for target in mirror.QUEUE_TARGETS:
            self.assertEqual(scopes.scope_for(target), "queue",
                             f"{target} не под queue - вкладка подписала бы "
                             "не то право")
        self.assertIn("access.has(kQueueScope)", view,
                      "право queue не подписано до запроса (§4)")
        self.assertIn("'attempt_chain': _chain", view,
                      "флаг «другая дорога» не идёт в queue_retry (M13)")

    def test_queue_scope_drift_is_named(self):
        view = mirror.QUEUE_FILE.read_text(encoding="utf-8")
        broken = _patch(view, "const String kQueueScope = 'queue';",
                        "const String kQueueScope = 'read';")
        problems = mirror.queue_problems(broken)
        self.assertTrue(any("queue_start" in line and "queue" in line
                            for line in problems), problems)

    def test_queue_attempt_chain_lost_is_named(self):
        view = mirror.QUEUE_FILE.read_text(encoding="utf-8")
        broken = _patch(view, "<String, Object?>{'attempt_chain': _chain}",
                        "<String, Object?>{}")
        problems = mirror.queue_problems(broken)
        self.assertTrue(any("attempt_chain" in line for line in problems), problems)

    def test_queue_invented_row_field_is_named(self):
        view = mirror.QUEUE_FILE.read_text(encoding="utf-8")
        broken = _patch(view, "row['last_error']", "row['reason']")
        problems = mirror.queue_problems(broken)
        self.assertTrue(any("reason" in line for line in problems), problems)

    def test_queue_pending_promise_is_named(self):
        view = mirror.QUEUE_FILE.read_text(encoding="utf-8")
        broken = _patch(view,
                        "'очередь не прочитана - жду ответ сервера (poll поле queue)'",
                        "'Очередь пуста.'")
        problems = mirror.queue_problems(broken)
        self.assertTrue(any("queue" in line or "не прочитано" in line
                            for line in problems), problems)

    def test_queue_tab_stub_is_named(self):
        tabs = mirror.TABS_FILE.read_text(encoding="utf-8")
        broken = _patch(tabs, "'Очередь' => QueueHome(", "'Очередь' => StubPanel(")
        problems = mirror.queue_problems(tabs_text=broken)
        self.assertTrue(any("QueueHome" in line for line in problems), problems)

    def test_queue_gate_lost_in_one_target_is_named(self):
        """Гейт проверяется в теле каждой queue-цели, не подстрокой файла."""
        view = mirror.QUEUE_FILE.read_text(encoding="utf-8")
        broken = _patch(view,
                        "  Future<void> _stop() async {\n"
                        "    if (!await _gate()) return;\n",
                        "  Future<void> _stop() async {\n")
        problems = mirror.queue_problems(broken)
        self.assertTrue(any("_stop" in line and "_gate" in line
                            for line in problems), problems)

    # -- нативные цели окна (W6) ---------------------------------------------

    def test_native_targets_are_native_and_never_http(self):
        """native.dart: путь журнала из app/paths.py, цели NATIVE, не по HTTP."""
        self.assertEqual(mirror.native_problems(), [], mirror.native_problems())
        native = mirror.NATIVE_FILE.read_text(encoding="utf-8")
        self.assertIn("Platform.pathSeparator", native,
                      "путь журнала склеен вручную - разделитель не платформенный")
        for target in mirror.NATIVE_TARGETS:
            self.assertIn(target, scopes.NATIVE,
                          f"{target} не нативная цель: окно выполнило бы её по HTTP")

    def test_native_log_path_drift_is_named(self):
        native = mirror.NATIVE_FILE.read_text(encoding="utf-8")
        broken = _patch(native, "omnistash.log", "window.log")
        problems = mirror.native_problems(native_text=broken)
        self.assertTrue(any("omnistash.log" in line for line in problems), problems)

    def test_native_http_call_is_named(self):
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="omnistash-native-"))
        (tmp / "bad_view.dart").write_text(
            "Future<void> f() =>\n"
            "    widget.facade.call('open_file', <String, Object?>{});\n",
            encoding="utf-8")
        problems = mirror.native_problems(lib=tmp)
        self.assertTrue(any("open_file" in line and "HTTP" in line
                            for line in problems), problems)

    def test_native_target_outside_native_set_is_named(self):
        shrunk = frozenset(set(scopes.NATIVE) - {"open_log"})
        with mock.patch.object(scopes, "NATIVE", shrunk):
            problems = mirror.native_problems()
        self.assertTrue(any("open_log" in line for line in problems), problems)

    # -- дерево библиотеки и панель папки (W6) ------------------------------

    def test_library_tree_matches_canon_and_scopes(self):
        """Дерево: области сервера, ключи repo.tree, цели папки под sources."""
        self.assertEqual(mirror.tree_problems(), [], mirror.tree_problems())
        tree = mirror.TREE_FILE.read_text(encoding="utf-8")
        self.assertEqual(
            mirror.dart_string_list(tree, "kScopeTypes", "library_tree.dart"),
            mirror.repo_scope_types(),
            "области Flutter != scope list_videos")
        self.assertEqual(
            sorted(mirror.dart_string_list(
                tree, "kCollectionTargets", "library_tree.dart")),
            sorted(mirror.TREE_TARGET_BODIES),
            "цели панели папки != методы app/api/library.py")
        for target in mirror.TREE_TARGET_BODIES:
            self.assertEqual(scopes.scope_for(target), "sources",
                             f"{target} не под sources")
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        for body in ("_loadFirst", "_loadMore", "_reloadLoadedPages"):
            self.assertIn("'scope': _scope",
                          mirror._dart_body(view, body, "library_view.dart"),
                          f"{body} не шлёт scope - дерево не влияет на список")

    def test_tree_scope_type_drift_is_named(self):
        tree = mirror.TREE_FILE.read_text(encoding="utf-8")
        broken = _patch(
            tree,
            "'pool', 'channel', 'playlist', 'collection', 'library',",
            "'pool', 'channel', 'playlist', 'library',")
        problems = mirror.tree_problems(broken)
        self.assertTrue(any("области Flutter" in line for line in problems),
                        problems)

    def test_tree_target_scope_drift_is_named(self):
        tree = mirror.TREE_FILE.read_text(encoding="utf-8")
        broken = _patch(tree, "const String kCollectionScope = 'sources';",
                        "const String kCollectionScope = 'read';")
        problems = mirror.tree_problems(broken)
        self.assertTrue(any("collection_create" in line and "sources" in line
                            for line in problems), problems)

    def test_tree_unread_pretending_empty_is_named(self):
        tree = mirror.TREE_FILE.read_text(encoding="utf-8")
        broken = _patch(
            tree,
            "const String kTreeUnread =\n    'дерево не прочитано - жду "
            "ответ сервера (poll поле tree)';",
            "const String kTreeUnread =\n    'нет каналов';")
        problems = mirror.tree_problems(broken)
        self.assertTrue(any("tree" in line or "пустым списком" in line
                            for line in problems), problems)

    def test_tree_invented_node_field_is_named(self):
        tree = mirror.TREE_FILE.read_text(encoding="utf-8")
        # Узел дерева: поле, которого нет в repo.tree.
        broken = _patch(tree, "lib['name']", "lib['reason']")
        problems = mirror.tree_problems(broken)
        self.assertTrue(any("reason" in line for line in problems), problems)
        # Строка libraries_list: поле, которого нет в libraries_list.
        broken = _patch(tree, "row?['total']", "row?['reason']")
        problems = mirror.tree_problems(broken)
        self.assertTrue(any("reason" in line for line in problems), problems)

    def test_tree_library_count_from_tree_is_named(self):
        """COUNT вернулся в узел дерева - источник раздвоился, страж назовёт."""
        tree = mirror.TREE_FILE.read_text(encoding="utf-8")
        broken = _patch(tree, "lib['name']", "lib['count']")
        problems = mirror.tree_problems(broken)
        self.assertTrue(any("count" in line for line in problems), problems)

    def test_tree_create_body_drift_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = _patch(view, "<String, Object?>{'name': name});",
                        "<String, Object?>{'title': name});")
        problems = mirror.tree_problems(view_text=broken)
        self.assertTrue(any("collection_create" in line and "name" in line
                            for line in problems), problems)

    def test_tree_lost_scope_in_list_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = _patch(view, "'scope': _scope,\n        // Взрослое - только на своей вкладке (P2, канон ensureRange",
                        "// Взрослое - только на своей вкладке (P2, канон ensureRange")
        problems = mirror.tree_problems(view_text=broken)
        self.assertTrue(any("_loadFirst" in line and "scope" in line
                            for line in problems), problems)

    def test_tree_edit_without_add_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = _patch(view, "'add': _selected.toList()",
                        "'ids': _selected.toList()")
        problems = mirror.tree_problems(view_text=broken)
        self.assertTrue(any("collection_edit" in line and "add" in line
                            for line in problems), problems)

    def test_tree_reload_scope_lost_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = _patch(view, "{'scope': _scope, 'exclude_adult': true,\n"
                              "              ..._filterArgs(),\n"
                              "              'offset': offset,",
                        "{'exclude_adult': true,\n"
                        "              ..._filterArgs(),\n"
                        "              'offset': offset,")
        problems = mirror.tree_problems(view_text=broken)
        self.assertTrue(any("_reloadLoadedPages" in line and "scope" in line
                            for line in problems), problems)

    def test_tree_library_actions_lost_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = _patch(view, "onCreateLibrary: () => _openLibraryEditor(),",
                        "onCreateLibrary: () {},")
        problems = mirror.tree_problems(view_text=broken)
        self.assertTrue(any("редактор" in line for line in problems),
                        problems)

    def test_tree_chips_unread_silenced_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = _patch(view, "librariesUnread: _librariesError,",
                        "librariesUnread: null,")
        problems = mirror.tree_problems(view_text=broken)
        self.assertTrue(any("непрочитанное" in line for line in problems),
                        problems)

    def test_tree_empty_library_unnamed_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = _patch(view, "Text(_L10n.libraryViewLibraryEmptyText,",
                        "Text('',")
        problems = mirror.tree_problems(view_text=broken)
        self.assertTrue(any("kLibraryEmptyText" in line for line in problems),
                        problems)

    def test_folder_collect_lost_is_named(self):
        """Цель «В коллекцию…» панели папки не встроена - мёртвая кнопка."""
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = _patch(view, "onCollectFolder: _collectFolder,",
                        "onCollectFolder: () {},")
        problems = mirror.tree_problems(view_text=broken)
        self.assertTrue(any("В коллекцию" in line for line in problems), problems)

    def test_folder_download_without_collection_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = _patch(view, "'collection_id': _collectionId(),",
                        "'ids': const <int>[],")
        problems = mirror.tree_problems(view_text=broken)
        self.assertTrue(any("Скачать всё" in line for line in problems), problems)

    def test_folder_collect_edit_without_add_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = _patch(view, "{'id': target.id, 'add': ids}",
                        "{'id': target.id, 'ids': ids}")
        problems = mirror.tree_problems(view_text=broken)
        self.assertTrue(any("_collectAdd" in line and "add" in line
                            for line in problems), problems)

    def test_collect_picker_unread_silenced_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = _patch(view, "unread: unread", "unread: null")
        problems = mirror.tree_problems(view_text=broken)
        self.assertTrue(any("непрочитанный список папок" in line
                            for line in problems), problems)

    # -- редактор фильтра медиатеки (Б6c) -----------------------------------

    def test_library_filter_editor_matches_spec_and_scopes(self):
        """Редактор: поля и операторы компилятора, цели под своими правами."""
        self.assertEqual(mirror.library_filter_problems(), [],
                         mirror.library_filter_problems())

    def test_library_filter_media_type_drift_is_named(self):
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = _patch(text, "'audio', 'image'", "'audio'")
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("типы медиа" in line for line in problems), problems)

    def test_library_filter_operator_drift_is_named(self):
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = _patch(text, "'rating_min': 'gte',", "'rating_min': 'in',")
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("rating_min" in line for line in problems), problems)

    def test_library_filter_write_scope_drift_is_named(self):
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = _patch(text, "const String kFilterWriteScope = 'sources';",
                        "const String kFilterWriteScope = 'read';")
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("kFilterWriteScope" in line for line in problems),
                        problems)

    def test_library_filter_preview_without_read_is_named(self):
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = _patch(text, "if (!widget.access.has(kFilterReadScope)) {",
                        "if (false) {")
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("_runPreview" in line and "kFilterReadScope" in line
                            for line in problems), problems)

    def test_library_filter_preview_without_debounce_is_named(self):
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = _patch(text, "Duration(milliseconds: kPreviewDebounceMs)",
                        "Duration.zero")
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("debounce" in line for line in problems), problems)

    def test_library_filter_missing_total_as_zero_is_named(self):
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = _patch(text,
                        "_previewError = _L10n.libraryFilterPreviewNoCount;",
                        "_previewTotal = 0;")
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("total" in line for line in problems), problems)

    def test_library_filter_delete_without_confirm_is_named(self):
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = _patch(text, "'confirm': true", "'confirm': false")
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("confirm" in line for line in problems), problems)

    def test_library_filter_delete_count_lost_is_named(self):
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = _patch(text, "pluralRows(widget.total!)", "'0'")
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("N или галка" in line for line in problems),
                        problems)

    def test_library_filter_saved_groups_unread_is_named(self):
        """Группа сохранённого фильтра не читается - сохранение её срежет."""
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = _patch(text, "raw['groups']", "raw['group']")
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("groups" in line and "читаются" in line
                            for line in problems), problems)

    def test_library_filter_groups_not_written_is_named(self):
        """toSpec не пишет groups - правила группы потерялись бы при сохранении."""
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = _patch(text, "'groups': groupSpecs,", "")
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("toSpec" in line and "groups" in line
                            for line in problems), problems)

    def test_library_filter_match_any_drift_is_named(self):
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = _patch(text, "const String kSpecMatchAny = 'any';",
                        "const String kSpecMatchAny = 'xor';")
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("kSpecMatchAny" in line for line in problems),
                        problems)

    def test_library_filter_group_add_lost_is_named(self):
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = _patch(
            text,
            "_changed(() => _filter.groups.add(LibraryFilterNode()))",
            "_changed(() {})")
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("добавить" in line for line in problems), problems)

    def test_library_filter_group_remove_lost_is_named(self):
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = _patch(text,
                        "_changed(() => _filter.groups.remove(group))",
                        "_changed(() {})")
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("удалить" in line for line in problems), problems)

    def test_library_filter_chips_wiring_lost_is_named(self):
        tree = mirror.TREE_FILE.read_text(encoding="utf-8")
        broken = _patch(tree, "onCreateLibrary", "onCreate")
        problems = mirror.library_filter_problems(tree_text=broken)
        self.assertTrue(any("onCreateLibrary" in line for line in problems),
                        problems)

    def test_library_filter_invented_label_is_named(self):
        text = mirror.FILTER_FILE.read_text(encoding="utf-8")
        broken = text + "\nconst String kFilterInvented = 'выдумано';\n"
        problems = mirror.library_filter_problems(filter_text=broken)
        self.assertTrue(any("kFilterInvented" in line for line in problems),
                        problems)

    def test_column_label_drift_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = view.replace("(label: 'Название', col: 'title', gate: '')",
                              "(label: 'Имя', col: 'title', gate: '')")
        problems = mirror.sortable_columns_problems(broken)
        self.assertTrue(any("Название" in line for line in problems),
                        f"переименованная колонка не названа: {problems}")

    def test_column_key_drift_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = _patch(view,
                        "(label: 'Тип', col: 'media_kind', gate: 'col_media')",
                        "(label: 'Тип', col: 'media', gate: 'col_media')")
        problems = mirror.sortable_columns_problems(broken)
        self.assertTrue(any("ORDER_COLS" in line for line in problems),
                        f"ключ вне белого списка сервера не назван: {problems}")

    def test_column_gate_typo_is_named(self):
        view = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        broken = view.replace("'col_views'", "'col_view'")
        problems = mirror.sortable_columns_problems(broken)
        self.assertTrue(any("col_view" in line and "схеме" in line for line in problems),
                        f"битый гейт колонки не назван: {problems}")

    def test_tab_order_drift_is_named(self):
        tabs_text = (mirror.LIB / "tabs.dart").read_text(encoding="utf-8")
        broken = tabs_text.replace("'Очередь', 'Настройки'",
                                   "'Настройки', 'Очередь'")
        problems = mirror.tabs_problems(broken)
        self.assertTrue(any("порядок табов" in line for line in problems),
                        f"переставленные табы не названы: {problems}")

    def test_stub_without_wave_is_named(self):
        tabs_text = (mirror.LIB / "tabs.dart").read_text(encoding="utf-8")
        broken = tabs_text.replace(
            "const Map<String, String> kTabStubs = <String, String>{};",
            "const Map<String, String> kTabStubs = <String, String>{\n"
            "  'Синхронизация': 'Экран синхронизации не построен: когда-нибудь',\n"
            "};")
        problems = mirror.tabs_problems(broken)
        self.assertTrue(any("не называет волну" in line for line in problems),
                        f"заглушка без волны не названа: {problems}")

    def test_built_tab_with_stub_is_named(self):
        tabs_text = (mirror.LIB / "tabs.dart").read_text(encoding="utf-8")
        broken = tabs_text.replace(
            "const Map<String, String> kTabStubs = <String, String>{};",
            "const Map<String, String> kTabStubs = <String, String>{\n"
            "  'Библиотека': 'Экран библиотеки не построен: волна W2',\n"
            "};")
        problems = mirror.tabs_problems(broken)
        self.assertTrue(any("Библиотека" in line and "заглушку" in line
                            for line in problems),
                        f"заглушка на построенной вкладке не названа: {problems}")

    def test_settings_mirror_matches_the_schema(self):
        """Dart-зеркало карточки (W3 шаг 1) - та же структура поля, что
        app/settings_schema.py: ключ, тип, секция, подпись, choices, min/max,
        default; порядок тот же; виджет-заглушки названы с волной."""
        self.assertEqual(mirror.settings_problems(), [], mirror.settings_problems())
        text = (mirror.LIB / "settings.dart").read_text(encoding="utf-8")
        fields = mirror.dart_settings_fields(text)
        self.assertEqual([f["key"] for f in fields],
                         [f["key"] for f in settings_schema.FIELDS],
                         "порядок или набор полей зеркала разошлись со схемой")
        self.assertEqual(len(fields), len(settings_schema.FIELDS))
        widgets = mirror.dart_settings_widgets(text)
        built = mirror.dart_settings_widgets_built(text)
        self.assertIsNotNone(built, "список построенных виджетов потерян: страж не "
                                    "различает построенное и названную заглушку")
        transient = {f["key"] for f in settings_schema.FIELDS if f.get("transient")}
        self.assertEqual(set(widgets) | set(built), transient,
                         "построенные виджеты и заглушки не покрывают transient-поля")
        self.assertEqual(set(widgets) & set(built), set(),
                         "построенный виджет имеет заглушку: она пряжет карточку")
        for key, stub in widgets.items():
            self.assertRegex(stub, r"волна W\d",
                             f"виджет {key} не называет волну")
        for key in built:
            self.assertIn(f"entry['key'] == '{key}'", text,
                          f"виджет {key} назван построенным, но не встроен")

    def test_settings_default_drift_is_named(self):
        text = (mirror.LIB / "settings.dart").read_text(encoding="utf-8")
        broken = text.replace("'default': 500", "'default': 600")
        problems = mirror.settings_problems(broken)
        self.assertTrue(any("delay_ms" in line and "дефолт" in line
                            for line in problems),
                         f"сменённый дефолт delay_ms не назван: {problems}")

    def test_settings_choice_drift_is_named(self):
        text = (mirror.LIB / "settings.dart").read_text(encoding="utf-8")
        broken = text.replace("['fast', 'Быстрая (только список)']",
                               "['fast', 'Быстрая']")
        problems = mirror.settings_problems(broken)
        self.assertTrue(any("sync_depth" in line and "значений" in line
                            for line in problems),
                         f"сменённая подпись choice не названа: {problems}")

    def test_subtitle_engine_choice_drift_is_named(self):
        """Движок субтитров, переименованный в зеркале, назван отказом."""
        text = (mirror.LIB / "settings.dart").read_text(encoding="utf-8")
        broken = text.replace("<String>['faster-whisper', 'faster-whisper']",
                               "<String>['faster-whisper', 'Whisper']")
        problems = mirror.settings_problems(broken)
        self.assertTrue(any("subtitle_asr_engine" in line and "значений" in line
                            for line in problems),
                         f"сменённый список движков не назван: {problems}")

    def test_settings_secret_flag_drift_is_named(self):
        text = (mirror.LIB / "settings.dart").read_text(encoding="utf-8")
        broken = text.replace("'secret': true, 'default': '',", "'default': '',")
        problems = mirror.settings_problems(broken)
        self.assertTrue(any("bot_token" in line and "secret" in line
                            for line in problems),
                         f"секретный ключ без флага не назван: {problems}")

    def test_settings_hidden_flag_drift_is_named(self):
        text = (mirror.LIB / "settings.dart").read_text(encoding="utf-8")
        broken = text.replace("'label': 'Сохранять post.json рядом с файлом', "
                               "'hidden': true,",
                               "'label': 'Сохранять post.json рядом с файлом',")
        problems = mirror.settings_problems(broken)
        self.assertTrue(any("keep_sidecar" in line and "hidden" in line
                            for line in problems),
                         f"hidden-флаг, снятый с поля, не назван: {problems}")

    def test_facade_contract_matches_the_canonical_body(self):
        """Dart шлет тело той же формы, что браузерный клиент и сервер."""
        self.assertEqual(mirror.contract_problems(), [], mirror.contract_problems())
        js = (SRC / "ui_src" / "app.js").read_text(encoding="utf-8")
        self.assertIn("(arg === undefined || arg === null) ? \"{}\"", js,
                      "канонная форма тела не найдена в ui_src/app.js - "
                      "сверка потеряла источник")
        field = next(item for item in settings_schema.FIELDS
                     if item["key"] == "theme")
        self.assertEqual([choice[0] for choice in field["choices"]],
                         self.parsed["ids"],
                         "choices поля theme не совпадают со списком тем Flutter")

    def test_all_mirrors_pass_together(self):
        self.assertEqual(mirror.problems(), [], mirror.problems())

    def test_broken_hex_is_named(self):
        """Расхождение называет тему, роль и оба значения - не молчит."""
        parsed = mirror.parse(mirror.TOKENS.read_text(encoding="utf-8"))
        theme_id = themes.ids()[0]
        parsed["colors"][theme_id]["bg"] = 0x123456
        problems = mirror.registry_problems(parsed)
        self.assertTrue(any(theme_id in line and "bg" in line for line in problems),
                        f"битый hex не назван: {problems}")

    def test_reordered_ids_is_named(self):
        parsed = mirror.parse(mirror.TOKENS.read_text(encoding="utf-8"))
        parsed["ids"] = list(reversed(parsed["ids"]))
        problems = mirror.registry_problems(parsed)
        self.assertTrue(any("порядок id" in line for line in problems),
                        f"переставленный порядок id не назван: {problems}")

    def test_changed_metric_is_named(self):
        parsed = mirror.parse(mirror.TOKENS.read_text(encoding="utf-8"))
        parsed["metrics"]["r3"] = "10.0"
        problems = mirror.metrics_problems(parsed)
        self.assertTrue(any("r3" in line for line in problems),
                        f"изменённая метрика не названа: {problems}")

    def test_literal_in_theme_code_is_named(self):
        """Color-литерал и размер числом в production-коде - названный отказ."""
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="omnistash-mirror-"))
        (tmp / "theme.dart").write_text(
            "const Color c = Color(0xff123456);\n"
            "const TextStyle t = TextStyle(fontSize: 13);\n", encoding="utf-8")
        (tmp / "library_view.dart").write_text(
            "const Map<String, String> kStatusRoles = <String, String>{\n"
            "  'downloaded': 'ok',\n};\n", encoding="utf-8")
        (tmp / "app.dart").write_text("void main() {}\n", encoding="utf-8")
        (tmp / "tabs.dart").write_text("void main() {}\n", encoding="utf-8")
        # Файлы шагов W2-3 и W2-4 под тем же guard-ом: пустые стабы, иначе
        # страж назвал бы их отсутствие как расхождение, а не литералы в
        # theme.dart (факт: grid_cells/bulk_bar/dialog_trap добавлены в
        # PRODUCTION_FILES на шаге 4, tiles.dart - на шаге 4б, settings.dart -
        # на шаге W3а, serve_card.dart - на шаге W3b шаг 2, storages_card.dart -
        # на шаге W3b шаг 3, ffmpeg_card.dart - на шаге W3b шаг 4,
        # на шаге W3b шаг 5 (`account_card.dart`), метаданные с площадки -
        # на шаге W3b шаг 6 (`refresh_card.dart`), участники - на шаге
        # W3c шаг 1 (`peers_card.dart`), операции с диском - на шаге W6
        # (`repack_dialog.dart`, `migrate_dialog.dart`, `dedupe_dialog.dart`).
        for name in ("video_card.dart", "access.dart", "player.dart",
                     "grid_cells.dart", "bulk_bar.dart", "dialog_trap.dart",
                     "tiles.dart", "settings.dart", "serve_card.dart",
                     "storages_card.dart", "ffmpeg_card.dart",
                     "account_card.dart", "refresh_card.dart",
                     "peers_card.dart", "sas_panel.dart", "queue_view.dart",
                     "sync_view.dart", "first_run.dart",
                     "native.dart", "media_access.dart", "player_screen.dart",
                     "library_tree.dart", "add_flow.dart",
                     "library_filter.dart", "repack_dialog.dart",
                     "migrate_dialog.dart", "dedupe_dialog.dart",
                     "platform_tabs.dart", "catalog_view.dart",
                     "faces_card.dart", "people_view.dart",
                     "person_detail.dart", "shortcuts.dart",
                     "group_headers.dart"):
            (tmp / name).write_text("void main() {}\n", encoding="utf-8")
        problems = mirror.literal_problems(tmp)
        self.assertEqual(len(problems), 2, f"литералы не названы: {problems}")
        self.assertTrue(any("hex-литерал" in line for line in problems), problems)
        self.assertTrue(any("размер написан числом" in line for line in problems),
                        problems)


    def test_card_labels_match_the_canonical_order(self):
        """Подписи kv карточки Flutter - тот же порядок, что `add(...)` в openDetail."""
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        self.assertEqual(mirror.dart_card_labels(card),
                         [label for label in mirror.js_card_labels()
                          if label not in mirror.dart_card_not_built(card)],
                         "подписи карточки Flutter расходятся с openDetail из app.js")
        self.assertEqual(mirror.card_problems(), [], mirror.card_problems())

    def test_card_not_built_fields_name_the_wave(self):
        """Поля канона, которые Flutter не рисует, названы и указывают волну."""
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        not_built = mirror.dart_card_not_built(card)
        js_labels = mirror.js_card_labels()
        self.assertEqual(sorted(not_built), sorted(set(js_labels) - set(
            mirror.dart_card_labels(card))),
                         "не построенные поля карточки не покрывают расхождение с JS")
        for label, text in not_built.items():
            self.assertRegex(text, r"волна W\d",
                             f"поле {label} не называет волну: молчание о составе карточки")

    def test_card_actions_match_js_and_scope_registry(self):
        """Построенные действия: подписи из канона, права из scopes.py.

        Право «Скачать» и цель `enqueue` сверяются с SCOPE_OF сервера: клиент
        подписывает то же, что требует сервер, иначе кнопка прошла бы с 403,
        который клиент не предсказал. «Открыть» требует маршрутное право watch
        (байты /media и /hls), которого в SCOPE_OF нет намеренно.
        """
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        built = mirror.dart_card_actions(card)
        js_labels = [label for _name, label in mirror.js_action_labels()]
        self.assertEqual([label for label, _scope, _target in built],
                         [label for label in js_labels if label in
                          {entry[0] for entry in built}],
                         "порядок построенных действий Flutter != канон openDetail")
        for label, scope, target in built:
            if not scope:
                continue  # адрес площадки: право не требуется, это локальный браузер
            self.assertIn(scope, scopes.SCOPES, f"право {scope} не в SCOPES")
            if target:
                self.assertEqual(scopes.scope_for(target), scope,
                                 f"{label}: сервер требует не то право, что подписывает Flutter")
        self.assertEqual(scopes.scope_for("get_video"), "read",
                         "get_video не под read: карточка читается правами чтения")
        self.assertEqual(scopes.scope_for("storages_list"), "read",
                         "storages_list не под read: выбор хранилища требует чтения")
        self.assertEqual(scopes.scope_for("enqueue"), "queue",
                         "enqueue не под queue: закачка чужим правом")
        self.assertIsNone(scopes.scope_for("watch"),
                          "право watch должно быть маршрутным (media.py), а не целью API")
        self.assertIn('scope="watch"', (SRC / "app" / "http" / "media.py").read_text(encoding="utf-8"),
                      "media.py не требует право watch - источник права потерян")
        for name in ("open_folder", "open_file", "open_url"):
            self.assertIn(name, scopes.NATIVE,
                          f"{name} перестал быть нативной целью - Flutter бы вызывал его по HTTP")

    def test_card_actions_not_built_name_the_wave_or_native_target(self):
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        not_built = mirror.dart_actions_not_built(card)
        js_labels = [label for _name, label in mirror.js_action_labels()]
        self.assertEqual(sorted(set(js_labels) - set(
            entry[0] for entry in mirror.dart_card_actions(card))),
                         sorted(not_built),
                         "действия канона не покрыены построенными и названными")
        for label, text in not_built.items():
            self.assertRegex(text, r"волна W\d|нативная цель",
                             f"действие {label} не называет волну или нативную цель")

    def test_card_blocks_are_built_or_name_the_wave(self):
        """Блоки карточки канона (обложка, пометки, raw_json) построены или названы волной."""
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        built = mirror.dart_string_list(card, "kCardBlocksBuilt", "video_card.dart")
        blocks = mirror._dart_map(card, "kCardBlocksNotBuilt")
        js_text = (SRC / "ui_src" / "app.js").read_text(encoding="utf-8")
        for name in ("detailThumbHtml", "detailMarksHtml", "raw_json"):
            self.assertIn(name, js_text, f"в app.js нет блока карточки {name}")
            self.assertIn(name, set(built) | set(blocks),
                          f"карточка Flutter не строит и не называет блок {name}")
        self.assertEqual(set(built) & set(blocks), set(),
                         "блок назван построенным и непостроенным одновременно")
        for name, text in blocks.items():
            self.assertRegex(text, r"волна W\d", f"блок {name} не называет волну")

    def test_card_status_lists_match_the_canonical_guards(self):
        """Списки статусов по действиям - те же, что guard-ы `openDetail`."""
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        dart = mirror.dart_status_lists(card)
        guards = mirror.js_status_guards()
        for name in ("download", "queue", "playable", "mesh"):
            self.assertEqual(dart[name], guards[name],
                             f"статусы {name} Flutter != канон app.js")
        vocabulary = mirror.status_vocabulary()
        for name, list_ in dart.items():
            self.assertTrue(set(list_) <= vocabulary,
                            f"статусы {name} вне словаря сервера (CHECK и STATUS_LABELS)")
        self.assertIn("detached", vocabulary,
                      "detached потерян из словаря: статус отвязанного хранилища")

    def test_card_reads_only_fields_the_backend_returns(self):
        """Карточка читает поля, которые отдаёт video_detail, и метки audio.py."""
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        data_keys, file_keys, audio_keys = mirror.dart_card_reads(card)
        allowed = mirror.repo_detail_fields()
        self.assertTrue(data_keys <= allowed,
                        f"карточка читает поля {sorted(data_keys - allowed)} вне video_detail")
        self.assertTrue(file_keys <= allowed,
                        f"карточка читает files с ключами {sorted(file_keys - allowed)}")
        self.assertTrue(audio_keys <= mirror.audio_meta_keys(),
                        f"карточка читает метки {sorted(audio_keys - mirror.audio_meta_keys())} "
                        f"вне app/audio.py")

    def test_whoami_and_watch_paths_match_server_and_browser(self):
        """GET /whoami и GET /watch/<id> - один путь на трёх сторонах."""
        client = (mirror.LIB / "api_client.dart").read_text(encoding="utf-8")
        js = (SRC / "ui_src" / "app.js").read_text(encoding="utf-8")
        server = (SRC / "app" / "http" / "server.py").read_text(encoding="utf-8")
        self.assertIn("https://$host:$port/whoami", client,
                      "Flutter не ходит на /whoami: права подписываются наугад")
        self.assertIn('httpBaseUrl() + "/whoami"', js,
                      "браузер не читает /whoami - источник сверки прав потерян")
        self.assertIn('path == "/whoami"', server,
                      "сервер не отвечает на /whoami - клиент ходит в несуществующий маршрут")
        self.assertIn("/watch/$videoId", client,
                      "Flutter не строит адрес /watch/<id> - карточка без пути к плееру")
        self.assertIn('httpBaseUrl() + "/watch/" + id', js,
                      "браузер не ходит на /watch/<id> - источник пути потерян")
        self.assertIn('path.startswith("/watch/")', server,
                      "сервер не принимает /watch/ - адрес карточки выдуман")
        self.assertEqual(mirror.route_problems(), [], mirror.route_problems())

    def test_access_texts_match_the_backend_dictionary(self):
        """Тексты отказа по праву и привязке - значения i18n ru, не слова клиента."""
        access = (mirror.LIB / "access.dart").read_text(encoding="utf-8")
        self.assertEqual(mirror.dart_text_constant(access, "kScopeDeniedText", "access.dart"),
                         i18n.t("http.scope", "ru"),
                         "отказ по праву назван текстом, которого нет в словаре сервера")
        self.assertEqual(mirror.dart_text_constant(access, "kUnpairedText", "access.dart"),
                         i18n.t("http.pairing", "ru"),
                         "401 подписан текстом, которого нет в словаре сервера")
        self.assertEqual(mirror.canon_texts_problems(), [], mirror.canon_texts_problems())

    def test_console_and_readme_name_the_flutter_steps(self):
        """Консоль debug.bat и README называют Flutter-пункты и ассет-сверки.

        Прежде консоль знала только Python-шаги, хотя ui_flutter, ассеты и паки
        уже в репозитории: без пунктов G-K человек не мог сверить токены,
        колонки и табы, собрать иконки или сверить бандл одной командой - и
        README не называл эти команды. Расхождение называется текстом, как
        прочие стражи этого модуля.
        """
        debug = (SRC / "debug.bat").read_text(encoding="utf-8", errors="replace")
        self.assertIn("python tools\\check_flutter_mirror.py", debug,
                      "консоль не сверяет Dart-ассет с источниками (пункт G)")
        self.assertIn("flutter analyze", debug,
                      "консоль не гоняет flutter analyze (пункт H)")
        self.assertIn("flutter test", debug,
                      "консоль не гоняет flutter test (пункт H)")
        self.assertIn("flutter build windows --release", debug,
                      "консоль не собирает release exe окна (пункт I)")
        self.assertIn("python tools\\make_icon.py", debug,
                      "консоль не собирает иконки .ico из темы Бренд (пункт J)")
        self.assertIn("python tools\\build_flutter_theme.py --check", debug,
                      "консоль не сверяет токены Flutter с генерацией (пункт J)")
        self.assertIn("python tools\\build_client.py --check", debug,
                      "консоль не сверяет бандл клиента (пункт K)")
        self.assertIn("python tools\\build_legal_pack.py --check", debug,
                      "консоль не сверяет юр-пак (пункт K)")
        readme = (SRC / "README.md").read_text(encoding="utf-8")
        for point in ("debug.bat G", "debug.bat H", "debug.bat I",
                      "debug.bat J", "debug.bat K"):
            self.assertIn(point, readme, f"README не называет пункт консоли {point}")


    def test_card_label_drift_is_named(self):
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        broken = card.replace("  'Статус',\n", "  'Состояние',\n", 1)
        problems = mirror.card_problems(broken)
        self.assertTrue(any("Состояние" in line for line in problems),
                        f"переименованная подпись карточки не названа: {problems}")

    def test_card_field_without_wave_and_without_name_is_named(self):
        """Поле канона, исчезнув молча, называется: заглушка обязана назвать волну."""
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        broken = _patch(card, "  'Провенанс mesh',\n", "")
        problems = mirror.card_problems(broken)
        self.assertTrue(any("не рисует и не называет" in line for line in problems),
                        f"исчезнувшее поле канона не названо: {problems}")
        # Текст без волны - молчание о том, когда блок появится.
        broken2 = _patch(
            card,
            "const Map<String, String> kCardBlocksNotBuilt = <String, String>{};",
            "const Map<String, String> kCardBlocksNotBuilt = <String, String>{\n"
            "  'raw_json': 'полные метаданные площадки показаны: когда-нибудь',\n"
            "};")
        problems2 = mirror.card_problems(broken2)
        self.assertTrue(any("не называет волну" in line for line in problems2),
                        f"блок без волны не назван: {problems2}")

    def test_card_action_scope_and_target_drift_are_named(self):
        """Право и цель действия: расхождение с SCOPE_OF называется текстом.

        Если Flutter подписывает `mark` для `enqueue`, сервер требует `queue` -
        кнопка прошла бы с 403, который клиент не предсказал; если цель
        отсутствует в SCOPE_OF, клиент шлёт цель, которой нет по HTTP.
        """
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        wrong_scope = card.replace("(label: 'Скачать', scope: 'queue', target: 'enqueue')",
                                   "(label: 'Скачать', scope: 'mark', target: 'enqueue')", 1)
        problems = mirror.card_problems(wrong_scope)
        self.assertTrue(any("Скачать" in line and "queue" in line for line in problems),
                        f"расхождение права скачивания не названо: {problems}")
        bad_target = card.replace("target: 'enqueue'", "target: 'enqueue_now'", 1)
        problems2 = mirror.card_problems(bad_target)
        self.assertTrue(any("enqueue_now" in line and "не экспортируется" in line
                            for line in problems2),
                        f"несуществующая цель не названа: {problems2}")
        invented_scope = card.replace("(label: 'Открыть', scope: 'watch', target: '')",
                                      "(label: 'Открыть', scope: 'watchme', target: '')", 1)
        problems3 = mirror.card_problems(invented_scope)
        self.assertTrue(any("watchme" in line and "SCOPES" in line for line in problems3),
                        f"выдуманный скоуп не назван: {problems3}")

    def test_card_action_removed_is_named(self):
        """Действие канона, исчезнувшее из карточки без имени, - названный отказ."""
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        broken = _patch(
            card,
            "  (label: 'Запросить у участников', scope: 'mesh', target: 'mesh_fetch_video'),\n",
            "")
        problems = mirror.card_problems(broken)
        self.assertTrue(any("не построены и не названы" in line for line in problems),
                        f"действие канона исчезло молча: {problems}")

    def test_card_block_without_wave_is_named(self):
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        broken = _patch(
            card,
            "const Map<String, String> kCardBlocksNotBuilt = <String, String>{};",
            "const Map<String, String> kCardBlocksNotBuilt = <String, String>{\n"
            "  'raw_json': 'полные метаданные площадки показаны',\n"
            "};")
        problems = mirror.card_problems(broken)
        self.assertTrue(any("блок raw_json не называет волну" in line for line in problems),
                        f"блок карточки без волны не назван: {problems}")

    def test_card_block_built_and_not_built_is_named(self):
        """Блок в обеих картах - противоречие: страж называет его, а не молчит."""
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        broken = _patch(
            card,
            "const Map<String, String> kCardBlocksNotBuilt = <String, String>{};",
            "const Map<String, String> kCardBlocksNotBuilt = <String, String>{\n"
            "  'raw_json': 'полные метаданные площадки показаны: волна W6',\n"
            "};")
        problems = mirror.card_problems(broken)
        self.assertTrue(any("raw_json" in line and "одновременно" in line
                            for line in problems),
                        f"противоречие карт блоков не названо: {problems}")

    def test_card_status_drift_and_invented_status_are_named(self):
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        broken = card.replace("const List<String> kDownloadStatuses =\n"
                              "    <String>['known', 'failed', 'missing', 'detached'];",
                              "const List<String> kDownloadStatuses =\n"
                              "    <String>['known', 'failed', 'missing'];", 1)
        problems = mirror.card_problems(broken)
        self.assertTrue(any("статусы download" in line for line in problems),
                        f"расхождение статусов скачивания не названо: {problems}")
        invented = card.replace(
            "const List<String> kPlayableStatuses = <String>['downloaded', 'unavailable'];",
            "const List<String> kPlayableStatuses = <String>['downloaded', 'detachedx'];", 1)
        # Подмена ведётся на списке плеера: `'unavailable',\n];` в kMeshStatuses
        # меняет не словарь, а порядок guard-а mesh - найдено фактом прогона.
        # Имя статусов в Dart маленькое: страж разбирает списки regex-ом
        # `'([a-z_]+)'`, 'detachedX' с большой буквой не попал бы в разбор.
        problems2 = mirror.card_problems(invented)
        self.assertTrue(any("словаре статусов" in line for line in problems2),
                        f"выдуманный статус не назван: {problems2}")

    def test_card_invented_field_read_is_named(self):
        """Поле, которого нет в video_detail, называется выдуманным клиентом."""
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        broken = card.replace("value: data['key'] is String",
                              "value: data['subtitle'] is String", 1)
        problems = mirror.card_problems(broken)
        self.assertTrue(any("subtitle" in line and "video_detail" in line for line in problems),
                        f"выдумано поле карточки, и это не названо: {problems}")
        audio_bad = card.replace("audio['codec']", "audio['video_codec']", 1)
        problems2 = mirror.card_problems(audio_bad)
        self.assertTrue(any("video_codec" in line and "audio.py" in line for line in problems2),
                        f"выдумана метка файла, и это не названо: {problems2}")

    def test_canon_text_drift_is_named(self):
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        broken = card.replace("const String kNoStoragesText = "
                              "'нет хранилищ - добавьте в настройках';",
                              "const String kNoStoragesText = 'хранилищ нет';")
        problems = mirror.canon_texts_problems(broken)
        self.assertTrue(any("kNoStoragesText" in line for line in problems),
                        f"расхождение текста канона не названо: {problems}")

    def test_whoami_or_watch_removed_is_named(self):
        client = (mirror.LIB / "api_client.dart").read_text(encoding="utf-8")
        broken = client.replace("https://$host:$port/whoami", "https://$host:$port/access")
        problems = mirror.route_problems(broken)
        self.assertTrue(any("/whoami" in line for line in problems),
                        f"маршрут прав не назван потерян: {problems}")
        broken2 = client.replace("/watch/$videoId", "/player/$videoId")
        problems2 = mirror.route_problems(broken2)
        self.assertTrue(any("/watch" in line for line in problems2),
                        f"путь плеера не назван расхождением: {problems2}")

    def test_access_text_drift_is_named(self):
        """Текст отказа в ассете совпадает со словарём, а подменный - нет.

        route_problems читает access.dart с диска и сравнивает константу с
        i18n: проверка на подменном тексте называет, что расхождение видно
        именно как расхождение (страж отказывает на изменённом тексте).
        """
        access = (mirror.LIB / "access.dart").read_text(encoding="utf-8")
        real = mirror.dart_text_constant(access, "kScopeDeniedText", "access.dart")
        self.assertEqual(real, i18n.t("http.scope", "ru"))
        broken = access.replace(real, "доступ запрещён")
        self.assertNotEqual(mirror.dart_text_constant(broken, "kScopeDeniedText",
                                                      "access.dart"),
                            i18n.t("http.scope", "ru"),
                            "подменный текст не должен совпадать со словарём сервера")

    def test_veil_drift_is_named(self):
        parsed = mirror.parse(mirror.TOKENS.read_text(encoding="utf-8"))
        theme_id = themes.ids()[0]
        parsed["veils"][theme_id] = 0x00000000
        problems = mirror.veil_problems(parsed)
        # Отказ называет тему и барьер карточки, а не слово «veil»: сверка
        # идёт по смыслу сообщения (тема + «красит не той палитрой»).
        self.assertTrue(any(theme_id in line and "барьер карточки" in line
                            for line in problems),
                        f"расхождение подложки диалога не названо: {problems}")
        parsed["veils"].pop(themes.ids()[1])
        problems2 = mirror.veil_problems(parsed)
        self.assertTrue(any("не выведен в Dart" in line for line in problems2),
                        f"тема без veil не названа: {problems2}")

    def test_token_usage_is_real_not_literal(self):
        """Барьер диалога и кольцо строки читают veilColor и focusRing."""
        self.assertEqual(mirror.token_usage_problems(), [], mirror.token_usage_problems())
        library = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        self.assertIn("veilColor(", library, "затемнение под карточкой не из --veil темы")
        self.assertIn("focusRing(", library, "кольцо фокуса не из --focus-ring")

    def test_multiline_dart_map_text_is_joined(self):
        """Длинный текст в Dart пишется соседними литералами: страж читает целиком.

        Без соединения литералов проверка «называет волну» видела бы первый
        фрагмент фразы и отказывала на целой карточке - найдено фактом прогона.
        """
        card = (mirror.LIB / "video_card.dart").read_text(encoding="utf-8")
        # Карты остатков пусты (все блоки и поля openDetail построены),
        # поэтому многострочный остаток вписывается в ассет той же формы,
        # что пишет карточка.
        multiline = _patch(
            card,
            "const Map<String, String> kCardBlocksNotBuilt = <String, String>{};",
            "const Map<String, String> kCardBlocksNotBuilt = <String, String>{\n"
            "  'detailThumbHtml': 'обложка строки не построена: волна W6 '\n"
            "      '(get_thumb и пропорция)',\n"
            "};")
        blocks = mirror._dart_map(multiline, "kCardBlocksNotBuilt")
        self.assertIn("get_thumb", blocks["detailThumbHtml"],
                      "второй литерал текста блока не присоединён - сверка читает огрызок")
        # Вторая половина - на сниппете: карта полей тоже пуста.
        snippet = ("const Map<String, String> kCardFieldsNotBuilt = "
                   "<String, String>{\n"
                   "  'Mesh': 'состояние mesh-запроса не построено: волна W3 '\n"
                   "      '(панель участников вместе с SAS)',\n"
                   "};\n")
        not_built = mirror._dart_map(snippet, "kCardFieldsNotBuilt",
                                    "snippet.dart")
        self.assertIn("SAS", not_built["Mesh"],
                      "второй литерал текста поля не присоединён - сверка читает огрызок")

    def test_new_production_files_are_policed(self):
        """production-код шага 3 и 4 под проверкой литералов: ни hex, ни размера числом."""
        for name in ("video_card.dart", "access.dart", "player.dart",
                     "grid_cells.dart", "bulk_bar.dart", "dialog_trap.dart",
                     "media_access.dart", "player_screen.dart"):
            self.assertIn(name, mirror.PRODUCTION_FILES,
                          f"{name} не под сверкой литералов - экран может писать "
                          "цвета и размеры числом")

    # -- грид ячеек строки (шаг 4) -----------------------------------------------

    def test_grid_cells_match_canon(self):
        """Ячейки грида - полный состав LIST_COLS: порядок, подписи, гейты, веса."""
        self.assertEqual(mirror.grid_problems(), [], mirror.grid_problems())
        grid = (mirror.LIB / "grid_cells.dart").read_text(encoding="utf-8")
        cells = mirror.dart_row_cells(grid)
        cols = mirror.js_all_list_cols()
        self.assertEqual(len(cells), len(cols),
                         f"ячеек {len(cells)} != колонок канона {len(cols)}")
        self.assertEqual([c[0] for c in cells], [c[0] for c in cols],
                         "ключи ячеек не в порядке LIST_COLS")
        self.assertEqual([(c[3], c[4]) for c in cells],
                         [(c[4], c[5]) for c in cols],
                         "весы wide/narrow не канонные px-ширины LIST_COLS")

    def test_grid_label_drift_is_named(self):
        grid = (mirror.LIB / "grid_cells.dart").read_text(encoding="utf-8")
        patched = _patch(grid, "(key: 'channel', label: 'Канал'",
                         "(key: 'channel', label: 'Каналы'")
        problems = mirror.grid_problems(grid_text=patched)
        self.assertTrue(any("LIST_COLS" in line for line in problems), problems)

    def test_grid_weight_drift_is_named(self):
        grid = (mirror.LIB / "grid_cells.dart").read_text(encoding="utf-8")
        patched = _patch(grid, "wide: 190, narrow: 130", "wide: 195, narrow: 130")
        problems = mirror.grid_problems(grid_text=patched)
        self.assertTrue(any("wide/narrow" in line for line in problems), problems)

    def test_grid_gate_typo_is_named(self):
        grid = (mirror.LIB / "grid_cells.dart").read_text(encoding="utf-8")
        patched = _patch(grid, "gate: 'col_views'", "gate: 'col_vieww'")
        problems = mirror.grid_problems(grid_text=patched)
        self.assertTrue(any("не в схеме настроек" in line for line in problems), problems)

    def test_grid_breakpoint_drift_is_named(self):
        grid = (mirror.LIB / "grid_cells.dart").read_text(encoding="utf-8")
        patched = _patch(grid, "const double kGridNarrowPx = 900;",
                         "const double kGridNarrowPx = 800;")
        problems = mirror.grid_problems(grid_text=patched)
        self.assertTrue(any("kGridNarrowPx" in line for line in problems), problems)

    def test_grid_sort_key_outside_order_cols_is_named(self):
        grid = (mirror.LIB / "grid_cells.dart").read_text(encoding="utf-8")
        patched = _patch(grid, "'comments': 'comments'", "'comments': 'kommenty'")
        problems = mirror.grid_problems(grid_text=patched)
        self.assertTrue(any("ORDER_COLS" in line for line in problems), problems)

    def test_grid_size_unit_drift_is_named(self):
        grid = (mirror.LIB / "grid_cells.dart").read_text(encoding="utf-8")
        patched = _patch(grid, "'МиБ'", "'МБ'")
        problems = mirror.grid_problems(grid_text=patched)
        self.assertTrue(any("единицы размера" in line for line in problems), problems)

    def test_grid_tag_slice_drift_is_named(self):
        grid = (mirror.LIB / "grid_cells.dart").read_text(encoding="utf-8")
        patched = _patch(grid, "list.take(3)", "list.take(4)")
        problems = mirror.grid_problems(grid_text=patched)
        self.assertTrue(any("первые три тега" in line for line in problems), problems)

    def test_grid_checkbox_aria_drift_is_named(self):
        grid = (mirror.LIB / "grid_cells.dart").read_text(encoding="utf-8")
        patched = _patch(grid, "const String kSelectAllTitle = 'Выбрать всё на странице';",
                         "const String kSelectAllTitle = 'Выбрать всё в странице';")
        problems = mirror.grid_problems(grid_text=patched)
        self.assertTrue(any("не повторает канонную подпись" in line for line in problems),
                        problems)

    # -- панель целей (шаг 4) -----------------------------------------------------

    def test_toolbar_targets_match_sel_bar(self):
        """Построенные цели - канонный порядок sel-bar и канонные права."""
        self.assertEqual(mirror.toolbar_problems(), [], mirror.toolbar_problems())
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        self.assertEqual(mirror._dart_named_list(bulk, "kToolbarBuilt", "bulk_bar.dart"),
                         ["В коллекцию…", "Пометить…", "Перенести…", "Операции…",
                          "Скачать", "Снять выбор"],
                         "цели панели не в канонном порядке sel-bar")
        scopes_map = mirror._dart_map(bulk, "kToolbarScopes", "bulk_bar.dart")
        self.assertEqual(scopes_map["Скачать"], "queue",
                         "«Скачать» подписывает не то право, что data-need канона")
        self.assertEqual(scopes_map["Перенести…"], "sources",
                         "«Перенести…» подписывает не то право, что data-need sel-move")
        self.assertEqual(scopes_map["В коллекцию…"], "sources",
                         "«В коллекцию…» подписывает не то право, что data-need sel-collect")

    def test_toolbar_order_drift_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(
            bulk,
            "<String>[kCollectLabel, kMarkLabel, kMoveLabel, kBulkLabel, "
            "kDownloadLabel, kClearLabel]",
            "<String>[kMarkLabel, kCollectLabel, kMoveLabel, kBulkLabel, "
            "kDownloadLabel, kClearLabel]")
        problems = mirror.toolbar_problems(bulk_text=patched)
        self.assertTrue(any("порядок построенных" in line for line in problems), problems)

    def test_toolbar_unnamed_target_is_named(self):
        """Снятая цель без причины: полоса выглядела бы полной молча."""
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(
            bulk,
            "<String>[kCollectLabel, kMarkLabel, kMoveLabel, kBulkLabel, "
            "kDownloadLabel, kClearLabel]",
            "<String>[kMarkLabel, kDownloadLabel]")
        problems = mirror.toolbar_problems(bulk_text=patched)
        self.assertTrue(any("не построены и не названы" in line for line in problems),
                        problems)

    def test_toolbar_not_built_without_wave_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(
            bulk,
            "const Map<String, String> kToolbarTargetsNotBuilt = <String, String>{};",
            "const Map<String, String> kToolbarTargetsNotBuilt = <String, String>{\n"
            "  'Переименовать…': 'переименование папки не построено',\n"
            "};")
        problems = mirror.toolbar_problems(bulk_text=patched)
        self.assertTrue(any("не называет волну" in line for line in problems), problems)

    def test_toolbar_collection_target_lost_is_named(self):
        """Папочная цель канона живёт в CollectionBar: пропавшая подпись - дыра."""
        tree = (mirror.LIB / "library_tree.dart").read_text(encoding="utf-8")
        patched = _patch(tree,
                         "const String kCollectionRenameLabel = 'Переименовать…';",
                         "const String kCollectionRenameLabel = 'Переименовать';")
        problems = mirror.toolbar_problems(tree_text=patched)
        self.assertTrue(any("Переименовать…" in line and "не построена" in line
                            for line in problems), problems)

    def test_toolbar_collection_target_not_wired_is_named(self):
        """Подпись объявлена, но CollectionBar её не строит - панель молчит."""
        tree = (mirror.LIB / "library_tree.dart").read_text(encoding="utf-8")
        patched = _patch(tree, "child: Text(_L10n.libraryTreeCollectionDeleteLabel),",
                         "child: const Text('Удалить'),")
        problems = mirror.toolbar_problems(tree_text=patched)
        self.assertTrue(any("CollectionBar её не строит" in line
                            for line in problems), problems)

    def test_toolbar_collection_scope_drift_is_named(self):
        """Панель папки подписывает то же право sources, что data-need канона."""
        tree = (mirror.LIB / "library_tree.dart").read_text(encoding="utf-8")
        patched = _patch(tree, "const String kCollectionScope = 'sources';",
                         "const String kCollectionScope = 'read';")
        problems = mirror.toolbar_problems(tree_text=patched)
        self.assertTrue(any("панель папки подписывает право" in line
                            for line in problems), problems)

    def test_toolbar_scope_drift_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "kDownloadLabel: 'queue',", "kDownloadLabel: 'sources',")
        problems = mirror.toolbar_problems(bulk_text=patched)
        self.assertTrue(any("канон требует" in line for line in problems), problems)

    def test_toolbar_invented_target_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(
            bulk,
            "<String>[kCollectLabel, kMarkLabel, kMoveLabel, kBulkLabel, "
            "kDownloadLabel, kClearLabel]",
            "<String>['Выкачать всё', kMarkLabel, kBulkLabel, kClearLabel]")
        problems = mirror.toolbar_problems(bulk_text=patched)
        self.assertTrue(any("которых нет в каноне sel-bar" in line for line in problems),
                        problems)

    # -- тексты панели, диалогов и сводок (шаг 4) ----------------------------------

    def test_bulk_dialog_texts_match_canon(self):
        self.assertEqual(mirror.bulk_texts_problems(), [], mirror.bulk_texts_problems())
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        hint = mirror._js_concat_text(mirror.JS.read_text(encoding="utf-8"),
                                      "Пустые поля не меняются", "в строке поиска.")
        self.assertEqual(mirror._dart_joined_constant(bulk, "kMarkHint", "bulk_bar.dart"),
                         hint, "подсказка диалога пометок не канонный текст")

    def test_summary_text_drift_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "const String kQueuedPrefix = 'В очередь: '",
                         "const String kQueuedPrefix = 'В очереди: '")
        problems = mirror.bulk_texts_problems(bulk_text=patched)
        self.assertTrue(any("kQueuedPrefix" in line for line in problems), problems)

    def test_dialog_hint_drift_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "'Пустые поля не меняются: отмечается только то, что вы заполнили. '",
                         "'Пустые поля не трогаются: отмечается только то, что вы заполнили. '")
        problems = mirror.bulk_texts_problems(bulk_text=patched)
        self.assertTrue(any("подсказки" in line for line in problems), problems)

    def test_plural_forms_drift_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "kRowPlural = <String>['строка', 'строки', 'строк']",
                         "kRowPlural = <String>['строка', 'строки', 'строчки']")
        problems = mirror.bulk_texts_problems(bulk_text=patched)
        self.assertTrue(any("kRowPlural" in line for line in problems), problems)

    def test_singular_title_drift_is_named(self):
        """Особая форма канона «Пометить: 1 строку» (app.js:1376) не теряется."""
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "n == 1 ? ' строку' : ' строк'",
                         "n == 1 ? ' строки' : ' строк'")
        problems = mirror.bulk_texts_problems(bulk_text=patched)
        self.assertTrue(any("singular-форму" in line for line in problems), problems)

    def test_mark_prefix_drift_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "const String kMarkPrefix = 'Пометить: '",
                         "const String kMarkPrefix = 'Пометка: '")
        problems = mirror.bulk_texts_problems(bulk_text=patched)
        self.assertTrue(any("kMarkPrefix" in line for line in problems), problems)

    # -- проводки массовых целей (шаг 4) -------------------------------------------

    def test_bulk_payloads_match_backend(self):
        self.assertEqual(mirror.payload_problems(), [], mirror.payload_problems())

    def test_invented_payload_key_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "..._target, 'confirm': true}",
                         "..._target, 'confirm': true, 'force': true}")
        problems = mirror.payload_problems(bulk_text=patched)
        self.assertTrue(any("ключ выдуман" in line for line in problems), problems)

    def test_remove_rows_without_confirm_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk,
                         "'bulk_remove_rows', <String, Object?>{..._target, 'confirm': true}",
                         "'bulk_remove_rows', <String, Object?>{..._target}")
        problems = mirror.payload_problems(bulk_text=patched)
        self.assertTrue(any("без confirm" in line for line in problems), problems)

    def test_no_settings_jump_without_tab_is_named(self):
        """Вкладка «Настройки» построена: подпись обязана назвать её."""
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(
            bulk,
            "const String kNoSettingsJump = 'откройте вкладку «Настройки»';",
            "const String kNoSettingsJump = 'выберите хранилище';")
        problems = mirror.payload_problems(bulk_text=patched)
        self.assertTrue(any("kNoSettingsJump" in line for line in problems), problems)

    def test_server_refusal_text_is_not_duplicated(self):
        """Клиент не выдумывает текст отказа бэка: он приходит из ответа."""
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "const String kDeleteCancelled = 'Удаление отменено';",
                         "const String kDeleteCancelled = 'Удаление отменено';\n"
                         "const String kInventedRefusal = 'Нужно явное подтверждение удаления';")
        problems = mirror.payload_problems(bulk_text=patched)
        self.assertTrue(any("дублирует серверный отказ" in line for line in problems),
                        problems)

    def test_adult_confirm_read_lost_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "res['adult_confirm'] == true", "res['adult_gate'] == true")
        problems = mirror.payload_problems(bulk_text=patched)
        self.assertTrue(any("adult_confirm" in line for line in problems), problems)

    def test_adult_confirm_repeat_is_named(self):
        """После adult_confirm цель не повторяется: спрашивание «мне есть 18» - W3."""
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "· ${_L10n.bulkBarAdultGateNotBuilt}');\n      return null;",
                         "· ${_L10n.bulkBarAdultGateNotBuilt}');\n      return res;")
        problems = mirror.payload_problems(bulk_text=patched)
        self.assertTrue(any("повторяет цель" in line for line in problems), problems)

    def test_mark_whitelist_drift_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "kMarkFieldKeys = <String>['user_rating', 'user_tags', 'notes', 'watched']",
                         "kMarkFieldKeys = <String>['user_rating', 'user_tags', 'notes', "
                         "'watched', 'status']")
        problems = mirror.payload_problems(bulk_text=patched)
        self.assertTrue(any("whitelist repo.save_fields" in line for line in problems),
                        problems)

    def test_mark_field_outside_whitelist_write_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "fields['notes'] = _notes.text.trim();",
                         "fields['status'] = _notes.text.trim();")
        problems = mirror.payload_problems(bulk_text=patched)
        self.assertTrue(any("пишет поля" in line for line in problems), problems)

    def test_folder_key_drift_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "${folder['total'] ?? 0}", "${folder['count'] ?? 0}")
        problems = mirror.payload_problems(bulk_text=patched)
        self.assertTrue(any("папки читаются с ключами" in line for line in problems),
                        problems)

    def test_collections_list_lost_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "widget.facade.call('collections_list', null)",
                         "widget.facade.call('folders', null)")
        problems = mirror.payload_problems(bulk_text=patched)
        self.assertTrue(any("collections_list" in line for line in problems), problems)

    def test_scope_missing_near_call_is_named(self):
        """Право подписывается рядом с вызовом - иначе 403 придёт молча."""
        snippet = (
            "const String kAdultGateNotBuilt = 'не построен: волна W3';\n"
            "const String kNoSettingsJump = 'откройте вкладку «Настройки»';\n"
            "const List<String> kMarkFieldKeys =\n"
            "    <String>['user_rating', 'user_tags', 'notes', 'watched'];\n"
            "if (res['adult_confirm'] == true) {\n"
            "  notice('$kAdultGateNotBuilt');\n"
            "  return null;\n"
            "}\n"
            "await bulkCall(facade, access, 'bulk_download',\n"
            "    <String, Object?>{'ids': ids, 'storage_id': sid},\n"
            "    'library', notice);\n"
        )
        problems = mirror.payload_problems(bulk_text=snippet, library_text=snippet)
        self.assertTrue(any("цель bulk_download: право queue не подписано" in line
                            for line in problems), problems)

    # -- вид библиотеки и плитки с обложками (шаг 4б) -----------------------------

    def test_tiles_match_canon(self):
        """Числа TILE, лимиты обложек, формула колонок, подписи и проводка - канон."""
        self.assertEqual(mirror.tiles_problems(), [], mirror.tiles_problems())

    def test_tile_size_numbers_drift_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "'medium': (w: 240, row: 218, gap: 10)",
                         "'medium': (w: 241, row: 218, gap: 10)")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("TILE medium" in line for line in problems), problems)

    def test_thumb_batch_limit_drift_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "const int kThumbBatchMax = 100;",
                         "const int kThumbBatchMax = 101;")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("THUMB_BATCH канона" in line for line in problems), problems)
        self.assertTrue(any("THUMB_BATCH_LIMIT бэка" in line for line in problems),
                        "лимит бэка (app/gui.py:70) не назван - клиент шлёт больше, "
                        "чем сервер принимает")

    def test_thumb_cache_limit_drift_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "const int kThumbCacheMax = 400;",
                         "const int kThumbCacheMax = 399;")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("THUMB_CACHE_MAX" in line for line in problems), problems)

    def test_thumb_debounce_drift_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "const int kThumbDebounceMs = 120;",
                         "const int kThumbDebounceMs = 200;")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("коалесинг" in line for line in problems), problems)

    def test_play_button_size_drift_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "const double kTilePlayPx = 44;",
                         "const double kTilePlayPx = 40;")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("tile-play" in line for line in problems), problems)

    def test_thumb_aspect_drift_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "aspectRatio: 16 / 9,", "aspectRatio: 4 / 3,")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("aspectRatio" in line for line in problems), problems)

    def test_tile_cols_formula_drift_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "(width - 2 + cfg.gap)", "(width + cfg.gap)")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("tileColsFor" in line for line in problems), problems)

    def test_tile_row_height_drift_is_named(self):
        """Высота ряда виртуализации канона считается по TILE.row (app.css:642-646)."""
        lib = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        patched = _patch(lib, "childAspectRatio: cfg.w / cfg.row,",
                         "childAspectRatio: cfg.w / 218.0,")
        problems = mirror.tiles_problems(library_text=patched)
        self.assertTrue(any("cfg.row" in line for line in problems), problems)

    def test_tile_check_label_rename_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "const String kTileCheckAria = 'Выбрать плитку';",
                         "const String kTileCheckAria = 'Выбрать элемент';")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("kTileCheckAria" in line for line in problems), problems)

    def test_view_group_label_drift_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "const String kViewGridLabel = 'Плиткой с превью';",
                         "const String kViewGridLabel = 'Плиткой';")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("view-toggle" in line for line in problems), problems)

    def test_invented_segment_value_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "ButtonSegment<String>(value: 'small'",
                         "ButtonSegment<String>(value: 'tiny'")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("choices" in line for line in problems), problems)

    def test_invented_setting_key_is_named(self):
        lib = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        patched = _patch(lib, "_persistSetting('view_mode'",
                         "_persistSetting('view_layout'")
        problems = mirror.tiles_problems(library_text=patched)
        self.assertTrue(any("view_mode/tile_size" in line for line in problems),
                        "выдуманный ключ настройки не назван - запись уйдёт "
                        "настройке вне схемы")

    def test_thumb_target_rename_is_named(self):
        lib = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        patched = _patch(lib, "'get_thumbs'", "'get_previews'")
        problems = mirror.tiles_problems(library_text=patched)
        self.assertTrue(any("get_thumbs" in line for line in problems), problems)

    def test_backend_thumb_refusal_duplication_is_named(self):
        lib = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        patched = _patch(lib, "'обложки не прочитаны: $refusal'",
                         "'обложки не прочитаны: обложка не скачана'")
        problems = mirror.tiles_problems(library_text=patched)
        self.assertTrue(any("дублирует отказ бэка" in line for line in problems),
                        problems)

    def test_thumb_mime_drift_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "'image/avif',", "'image/gif',")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("THUMB_MIME" in line for line in problems), problems)

    def test_lru_eviction_drift_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "_entries.remove(_entries.keys.first);",
                         "_entries.remove(_entries.keys.last);")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("LRU-кэш" in line for line in problems), problems)

    def test_inflight_guard_lost_is_named(self):
        """Батч в полёте не ставит тот же id в очередь повторно (факт прогона
        группы плиток: без guard'а один id спрашивается дважды за кадр)."""
        lib = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        patched = _patch(lib, "_thumbInFlight", "_thumbIgnored")
        problems = mirror.tiles_problems(library_text=patched)
        self.assertTrue(any("_thumbInFlight" in line or "батч в полёте" in line
                            for line in problems), problems)

    def test_queue_drain_before_call_lost_is_named(self):
        lib = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        patched = _patch(lib, "_thumbQueue.remove(id);", "// removed")
        problems = mirror.tiles_problems(library_text=patched)
        self.assertTrue(any("ids не снимаются" in line for line in problems), problems)

    def test_silent_thumb_refusal_is_named(self):
        lib = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        patched = _patch(lib, "_thumbError", "_thumbSilent")
        problems = mirror.tiles_problems(library_text=patched)
        self.assertTrue(any("отказ чтения обложек молчит" in line for line in problems),
                        problems)

    def test_grid_header_hidden_drift_is_named(self):
        lib = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        # Текущая форма - ветка списка под `!= 'grid'`; ломаем её на
        # всегда-истину, чтобы шапка строилась и в плитке. Подмена на
        # `== 'grid'` прошла бы вхолостую: страж принимает обе канонные
        # формы (ветку списка и ранний возврат плитки).
        patched = _patch(lib, "if (_viewMode != 'grid')", "if (true)")
        problems = mirror.tiles_problems(library_text=patched)
        self.assertTrue(any("шапка колонок" in line for line in problems), problems)

    def test_size_toggle_hidden_drift_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "if (!gridMode) return const SizedBox.shrink();",
                         "if (gridMode) return const SizedBox.shrink();")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("ряд размера" in line for line in problems), problems)

    def test_save_setting_guard_lost_is_named(self):
        """Канон пишет save_setting только при изменении (app.js:7210-7223)."""
        lib = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")
        patched = _patch(lib, "if (value == _viewMode) return;", "if (false) return;")
        problems = mirror.tiles_problems(library_text=patched)
        self.assertTrue(any("save_setting" in line for line in problems), problems)

    def test_scrim_roles_not_consumed_is_named(self):
        tiles = (mirror.LIB / "tiles.dart").read_text(encoding="utf-8")
        patched = _patch(tiles, "final Color scrim = roleColor(themeId, 'scrim');",
                         "final Color scrim = theme.colorScheme.surface;")
        problems = mirror.tiles_problems(tiles_text=patched)
        self.assertTrue(any("scrim" in line for line in problems), problems)

    # -- механизм диалога §3.8 (шаг 4) ---------------------------------------------

    def test_dialog_mechanism_matches_canon(self):
        self.assertEqual(mirror.dialog_mechanism_problems(), [],
                         mirror.dialog_mechanism_problems())

    def test_escape_trap_lost_is_named(self):
        trap = (mirror.LIB / "dialog_trap.dart").read_text(encoding="utf-8")
        patched = _patch(trap, "if (key == LogicalKeyboardKey.escape) {",
                         "if (key == LogicalKeyboardKey.enter) {")
        problems = mirror.dialog_mechanism_problems(trap_text=patched)
        self.assertTrue(any("LogicalKeyboardKey.escape" in line for line in problems),
                        problems)

    def test_disabled_focus_filter_lost_is_named(self):
        trap = (mirror.LIB / "dialog_trap.dart").read_text(encoding="utf-8")
        patched = _patch(trap, "if (candidate.canRequestFocus) targets.add(candidate);",
                         "targets.addAll(scope.traversalDescendants);")
        problems = mirror.dialog_mechanism_problems(trap_text=patched)
        self.assertTrue(any("canRequestFocus" in line for line in problems), problems)

    def test_dialog_scope_lost_is_named(self):
        """Обход ведётся по scope'у диалога: без него цели, которые строит
        контрол сам (сегменты рейтинга), остаются вне круга Tab."""
        trap = (mirror.LIB / "dialog_trap.dart").read_text(encoding="utf-8")
        patched = _patch(trap, "scope.traversalDescendants", "_order")
        problems = mirror.dialog_mechanism_problems(trap_text=patched)
        self.assertTrue(any("scope.traversalDescendants" in line for line in problems),
                        problems)
        patched2 = _patch(trap, "final FocusScopeNode scope;", "final FocusNode scope;")
        problems2 = mirror.dialog_mechanism_problems(trap_text=patched2)
        self.assertTrue(any("FocusScopeNode scope" in line for line in problems2), problems2)

    def test_close_exit_name_lost_is_named(self):
        trap = (mirror.LIB / "dialog_trap.dart").read_text(encoding="utf-8")
        patched = _patch(trap, "label: 'Закрыть'", "label: 'Крестик'")
        problems = mirror.dialog_mechanism_problems(trap_text=patched)
        self.assertTrue(any("не называет выход" in line for line in problems), problems)

    def test_decline_default_lost_is_named(self):
        """Разрушительный диалог: Enter должен вести отказ, не принятие (§3.8)."""
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "exitName: 'decline',", "exitName: 'accept',")
        problems = mirror.dialog_mechanism_problems(bulk_text=patched)
        self.assertTrue(any("разрушительный диалог" in line for line in problems), problems)

    def test_non_danger_dialog_exit_default_lost_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "exitName: 'exit',", "exitName: 'accept',")
        problems = mirror.dialog_mechanism_problems(bulk_text=patched)
        self.assertTrue(any("не ведут вход на крестик" in line for line in problems),
                        problems)

    def test_confirm_dialog_missing_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "=> ConfirmDialog(", "=> DangerSheet(")
        problems = mirror.dialog_mechanism_problems(bulk_text=patched)
        self.assertTrue(any("не строит ConfirmDialog" in line for line in problems),
                        problems)

    def test_accept_without_check_is_named(self):
        bulk = (mirror.LIB / "bulk_bar.dart").read_text(encoding="utf-8")
        patched = _patch(bulk, "onPressed: _checked ? () => Navigator.of(context).pop(true) : null,",
                         "onPressed: () => Navigator.of(context).pop(true),")
        problems = mirror.dialog_mechanism_problems(bulk_text=patched)
        self.assertTrue(any("не включается галкой" in line for line in problems), problems)

    def test_dialog_barriers_read_veil_token(self):
        """Каждый showDialog барьера читает veilColor темы - не литерал --veil."""
        self.assertEqual(mirror.token_usage_problems(), [], mirror.token_usage_problems())
        total = sum((mirror.LIB / name).read_text(encoding="utf-8").count("veilColor(")
                    for name in ("library_view.dart", "bulk_bar.dart", "video_card.dart"))
        self.assertGreaterEqual(total, 4,
                                f"veilColor прочитан {total} раз: затемнение диалогов "
                                "писалось бы литералом")


class ServeMirrorTest(unittest.TestCase):
    """Карточка «Доступ по HTTPS» (W3b, шаг 2): подписи карточки - значения
    словаря бэкенда, порядок caption - тот же, что serveCaption канона, право
    целей - SCOPE_OF, окна-только цели - WINDOW_ONLY с гейтом по человеку у
    сервера и текстом WINDOW_REASON, привязка - тот же POST /pair без ключа
    телом [{code}], адрес «у этой машины» - тот же LOOPBACK_HOSTS, согласие -
    галка до «Принять», значений токенов на экране нет."""

    def setUp(self) -> None:
        self.serve = (mirror.SERVE_FILE).read_text(encoding="utf-8")
        self.client = (mirror.LIB / "api_client.dart").read_text(encoding="utf-8")
        self.settings = (mirror.SETTINGS_FILE).read_text(encoding="utf-8")
        self.js = (mirror.ROOT / "ui_src" / "app.js").read_text(encoding="utf-8")

    def test_serve_card_matches_canonical(self):
        self.assertEqual(mirror.serve_problems(), [], mirror.serve_problems())
        for name, key in mirror.SERVE_TEXT_KEYS.items():
            self.assertEqual(mirror.dart_text_constant(self.serve, name, "serve_card.dart"),
                             i18n.t(key, "ru"), f"{name} != i18n {key}")
        for name, key in mirror.SERVE_CLIENT_TEXT_KEYS.items():
            self.assertEqual(mirror.dart_text_constant(self.client, name, "api_client.dart"),
                             i18n.t(key, "ru"), f"{name} != i18n {key}")
        scope = mirror.dart_text_constant(self.serve, "kServeScope", "serve_card.dart")
        for target in mirror.SERVE_TARGETS:
            self.assertEqual(scopes.scope_for(target), scope,
                             f"цель {target} имеет другое право, чем карточка")
        self.assertEqual(sorted(scopes.WINDOW_ONLY), ["serve_consent_accept",
                                                      "serve_pair_begin"],
                         "список окон-только целей разошёлся с ожиданием карточки")
        self.assertEqual(mirror.dart_string_list(self.client, "kLoopbackHosts",
                                                 "api_client.dart"),
                         re.findall(r'"([^"]+)"',
                                    re.search(r"var LOOPBACK_HOSTS = \[(.*?)\];",
                                              self.js, flags=re.S).group(1)),
                         "адреса «у сервера» расходятся с браузерным клиентом")
        js_keys = re.findall(r't\("([^"]+)"', mirror._js_body(self.js, "serveCaption"))
        dart_keys = [mirror.SERVE_TEXT_KEYS[name] for name in
                     re.findall(r"\b(k[A-Za-z]+)\b",
                                mirror._dart_body(self.serve, "serveCaption",
                                                  "serve_card.dart"))
                     if name in mirror.SERVE_TEXT_KEYS]
        self.assertEqual(dart_keys, js_keys,
                         "порядок подписей caption расходится с канонным")

    def test_serve_caption_names_are_dictionary_values(self):
        """Части caption - подписи словаря в том же порядке, что канон."""
        values = [mirror.dart_text_constant(self.serve, name, "serve_card.dart")
                  for name in mirror.SERVE_CAPTION_NAMES]
        self.assertEqual(values, [i18n.t(mirror.SERVE_TEXT_KEYS[name], "ru")
                                  for name in mirror.SERVE_CAPTION_NAMES])
        self.assertEqual(len(values), len(mirror.SERVE_CAPTION_NAMES))

    def test_serve_text_drift_is_named(self):
        broken = _patch(self.serve,
                        "const String kServeRefresh = 'Прочитать состояние доступа';",
                        "const String kServeRefresh = 'Обновить доступ';")
        problems = mirror.serve_problems(broken)
        self.assertTrue(any("kServeRefresh" in line for line in problems), problems)

    def test_invented_serve_text_is_named(self):
        broken = self.serve + ("\nconst String kPairBusyNote = "
                               "'на сервере уже выполняется другая операция';\n")
        problems = mirror.serve_problems(broken)
        self.assertTrue(any("kPairBusyNote" in line and "пары" in line
                            for line in problems),
                        f"выдуманный текст карточки не назван: {problems}")

    def test_missing_serve_target_is_named(self):
        broken = _patch(self.serve, "'serve_token_revoke'", "'serve_token_list'")
        problems = mirror.serve_problems(broken)
        self.assertTrue(any("serve_token_revoke" in line for line in problems),
                        f"потерянная цель доступа не названа: {problems}")

    def test_window_gate_removed_is_named(self):
        """§5 и §7: без гейта по человеку у сервера значение кода и согласие
        получил бы чужой адрес с правом server_config."""
        broken = _patch(self.serve,
                        "    if (!widget.facade.serverSideUi(access)) {\n"
                        "      _notify(t(context, (l10n) => l10n.httpExposeConsent,\n"
                        "          kExposeConsentRemote));\n"
                        "      return;\n    }\n", "")
        problems = mirror.serve_problems(broken)
        self.assertTrue(any("serve_consent_accept" in line and "отказ" in line
                            for line in problems),
                        f"снятый гейт §7 не назван: {problems}")

    def test_window_button_gate_lost_is_named(self):
        """Кнопки окна-только должны исчезать у чужого адреса, а не молчать."""
        broken = _patch(self.serve, "if (!widget.facade.httpMode || serverSide)",
                        "if (true)")
        problems = mirror.serve_problems(broken)
        self.assertTrue(any("не прячет окна-только контролы" in line
                            for line in problems), problems)

    def test_window_reason_text_drift_is_named(self):
        broken = _patch(self.serve,
                        "const String kPairCodeLocal =\n"
                        "    'значение кода привязки показывает человек у сервера: вызов из процесса '\n"
                        "    'сервера или HTTP с loopback этой машины и правом server_config; с '\n"
                        "    'чужого адреса по HTTP отказан';",
                        "const String kPairCodeLocal = 'код показан только локально';")
        problems = mirror.serve_problems(broken)
        self.assertTrue(any("http.pair_code_local" in line for line in problems), problems)

    def test_consent_accept_without_check_is_named(self):
        """§3.8: «Принять» включается галкой - без неё согласие принялось бы молча."""
        broken = _patch(self.serve,
                        "                onPressed: checked\n"
                        "                    ? () => Navigator.pop(context, true)\n"
                        "                    : null,",
                        "                onPressed: () => Navigator.pop(context, true),")
        problems = mirror.serve_problems(broken)
        self.assertTrue(any("не держится disabled" in line for line in problems), problems)

    def test_pair_with_token_is_named(self):
        """§5: /pair не предъявляет ключ - код и есть получение права."""
        anchor = ("      request.headers.contentType = ContentType.json;\n"
                  "      final bodyBytes = utf8.encode(jsonEncode(<Map<String, Object?>>[")
        injected = ("      request.headers.set(HttpHeaders.authorizationHeader, "
                    "'Bearer $token');\n" + anchor)
        broken = _patch(self.client, anchor, injected)
        problems = mirror.serve_problems(serve_text=self.serve, client_text=broken)
        self.assertTrue(any("предъявляет ключ" in line for line in problems), problems)

    def test_pair_body_form_drift_is_named(self):
        broken = _patch(self.client, "<String, Object?>{'code': code},",
                        "<String, Object?>{'token': code},")
        problems = mirror.serve_problems(serve_text=self.serve, client_text=broken)
        self.assertTrue(any("форма тела pair" in line for line in problems), problems)

    def test_loopback_drift_is_named(self):
        broken = _patch(self.client,
                        "const List<String> kLoopbackHosts = <String>['127.0.0.1', "
                        "'localhost', '::1', '[::1]'];",
                        "const List<String> kLoopbackHosts = <String>['127.0.0.1', "
                        "'::1', '[::1]'];")
        problems = mirror.serve_problems(serve_text=self.serve, client_text=broken)
        self.assertTrue(any("kLoopbackHosts" in line for line in problems), problems)

    def test_caption_order_drift_is_named(self):
        mode = ("  parts.add('${text((l10n) => l10n.pairMode, kPairMode)} '\n"
                "      '${state['mode'] ?? 'loopback'}');")
        consent = ("  parts.add(state['consent'] == true\n"
                   "      ? text((l10n) => l10n.pairConsentOn, kPairConsentOn)\n"
                   "      : text((l10n) => l10n.pairConsentOff, kPairConsentOff));")
        broken = self.serve.replace(mode, "@@").replace(consent, mode).replace("@@", consent)
        problems = mirror.serve_problems(broken)
        self.assertTrue(any("порядок подписей" in line for line in problems), problems)

    def test_token_value_printed_is_named(self):
        """§8: сводка привязки называет права, не значение выданного ключа."""
        broken = _patch(self.serve,
                        "            '${(scopes as List? ?? const <Object?>[]).join(' · ')}';",
                        "            '${(scopes as List? ?? const <Object?>[]).join(' · ')} "
                        "· $token';")
        problems = mirror.serve_problems(broken)
        self.assertTrue(any("печатает значение выданного токена" in line
                            for line in problems), problems)

    def test_built_serve_widget_under_stub_is_named(self):
        broken = _stub_back(self.settings, "_serve_access",
                            "Карточка доступа не построена: волна W3b.")
        problems = mirror.serve_problems(settings_text=broken)
        self.assertTrue(any("пряжет построенную карточку" in line for line in problems),
                        problems)
        self.assertTrue(any("одновременно" in line
                            for line in mirror.settings_problems(broken)), problems)

    def test_built_widget_list_missing_is_named(self):
        broken = _patch(self.settings,
                        "const Set<String> kSettingsWidgetsBuilt = <String>{\n"
                        "  '_serve_access', '_storages', '_ffmpeg', "
                        "'_google_account', '_refresh_meta',\n  '_peers',\n};\n", "")
        problems = mirror.settings_problems(broken)
        self.assertTrue(any("kSettingsWidgetsBuilt" in line for line in problems), problems)

    def test_serve_wiring_missing_is_named(self):
        broken = _patch(self.settings,
                        "return _widgetBlock(entry,\n"
                        "              ServeAccessCard(facade: widget.facade, onReload: "
                        "widget.onReload));",
                        "return _widgetStub(entry);")
        problems = mirror.serve_problems(settings_text=broken)
        self.assertTrue(any("не встраивает" in line for line in problems), problems)


class StoragesMirrorTest(unittest.TestCase):
    """Карточка хранилищ (W3b, шаг 3): подписи - словарь бэкенка и строки
    канона app.js, право мутаций - SCOPE_OF storage_*, право чтения -
    SCOPE_OF storages_list и storage_preview_detach, проводка - формы тел
    app/gui.py, пустой путь назван до запроса, отвязка - подсчёт до
    разрушительной цели, проводника папки нет (§2, §4)."""

    def setUp(self) -> None:
        self.card = mirror.STORAGES_FILE.read_text(encoding="utf-8")
        self.settings = mirror.SETTINGS_FILE.read_text(encoding="utf-8")

    def test_storages_card_matches_canonical(self):
        self.assertEqual(mirror.storages_problems(), [], mirror.storages_problems())
        flat = mirror.js_flat(mirror.JS.read_text(encoding="utf-8"))
        for name, key in mirror.STORAGE_TEXT_KEYS.items():
            self.assertEqual(mirror.dart_text_constant(self.card, name, "storages_card.dart"),
                             i18n.t(key, "ru"), f"{name} != i18n {key}")
        for name, needle in mirror.STORAGE_JS_TEXTS.items():
            self.assertIn(needle, flat, f"канон app.js потерял текст {needle!r}")
            self.assertEqual(mirror.dart_text_constant(self.card, name, "storages_card.dart"),
                             needle, f"{name} != канон app.js")
        for name, needle in mirror.STORAGE_JS_LABELS.items():
            self.assertIn(needle.lower(), flat.lower(),
                          f"канон app.js не имеет ветки {needle!r}")
            self.assertIn(needle.lower(),
                          mirror.dart_text_constant(self.card, name,
                                                    "storages_card.dart").lower(),
                          f"{name} не называет ветку канона")
        write = mirror.dart_text_constant(self.card, "kStorageScope", "storages_card.dart")
        read = mirror.dart_text_constant(self.card, "kStorageReadScope",
                                         "storages_card.dart")
        self.assertEqual(write, "sources")
        self.assertEqual(read, "read")
        for target in mirror.dart_string_list(self.card, "kStorageWriteTargets",
                                              "storages_card.dart"):
            self.assertEqual(scopes.scope_for(target), write, target)
        for target in mirror.dart_string_list(self.card, "kStorageReadTargets",
                                              "storages_card.dart"):
            self.assertEqual(scopes.scope_for(target), read, target)

    def test_storages_empty_line_names_server_source(self):
        """Непрочитанный список не обещает «Хранилищ нет» и называет цель."""
        pending = mirror.dart_text_constant(self.card, "kStoragesPending",
                                            "storages_card.dart")
        self.assertIn("storages_list", pending)
        self.assertNotIn("Хранилищ нет", pending)

    def test_storages_text_drift_is_named(self):
        broken = _patch(self.card, "const String kStorageCheck = 'Проверить доступность';",
                        "const String kStorageCheck = 'Перепроверить носители';")
        problems = mirror.storages_problems(broken)
        self.assertTrue(any("kStorageCheck" in line for line in problems), problems)

    def test_invented_storages_text_is_named(self):
        broken = self.card + ("\nconst String kStorageBusyNote = "
                              "'папка занята другим процессом';\n")
        problems = mirror.storages_problems(broken)
        self.assertTrue(any("kStorageBusyNote" in line and "пары" in line
                            for line in problems),
                        f"выдуманный текст карточки хранилищ не назван: {problems}")

    def test_storage_scope_drift_is_named(self):
        broken = _patch(self.card, "const String kStorageScope = 'sources';",
                        "const String kStorageScope = 'server_config';")
        problems = mirror.storages_problems(broken)
        self.assertTrue(any("storage_enable" in line and "SCOPE_OF" in line
                            for line in problems), problems)

    def test_pending_line_promising_empty_is_named(self):
        broken = _patch(self.card, "const String kStoragesPending =\n"
                                   "    'хранилища не прочитаны - список пуст до ответа сервера (цель '\n"
                                   "    'storages_list)';",
                        "const String kStoragesPending = 'Хранилищ нет до ответа сервера';")
        problems = mirror.storages_problems(broken)
        self.assertTrue(any("обещает" in line for line in problems), problems)

    def test_detach_without_preview_is_named(self):
        broken = _patch(self.card,
                        "          'storage_preview_detach', <String, Object?>{'id': storage['id']});",
                        "          'storage_check', null);")
        problems = mirror.storages_problems(broken)
        self.assertTrue(any("не спросила подсчёт" in line for line in problems), problems)

    def test_empty_path_named_after_request_is_named(self):
        body = mirror._dart_body(self.card, "_applyPath", "storages_card.dart")
        moved = body.replace("    if (path.isEmpty) {\n"
                             "      // Тот же канон: пустой путь назван причиной до запроса (§8).\n"
                             "      _notify(_L10n.storagePathNone);\n"
                             "      return;\n"
                             "    }\n", "")
        broken = self.card.replace(body, moved)
        problems = mirror.storages_problems(broken)
        self.assertTrue(any("пустой путь" in line for line in problems), problems)

    def test_folder_picker_returned_is_named(self):
        broken = _patch(self.card, "    final String path = _newPath.text.trim();",
                        "    final String path = (await widget.facade.call('pick_folder'))"
                        "['path'].toString();")
        problems = mirror.storages_problems(broken)
        self.assertTrue(any("проводник папки" in line for line in problems), problems)

    def test_dialog_default_becomes_accept_is_named(self):
        """§3.8: разрушительная ветка не принимается по Enter."""
        broken = _patch(self.card, "exitName: 'decline',", "exitName: 'accept',")
        problems = mirror.storages_problems(broken)
        self.assertTrue(any("«Отклонить»" in line for line in problems), problems)

    def test_enable_body_form_drift_is_named(self):
        broken = _patch(self.card,
                        "{'id': storage['id'], 'enabled': !enabled}",
                        "{'id': storage['id'], 'enabled': enabled}")
        problems = mirror.storages_problems(broken)
        self.assertTrue(any("storage_enable" in line and "не {id, enabled}" in line
                            for line in problems), problems)

    def test_built_storages_widget_under_stub_is_named(self):
        broken = _stub_back(self.settings, "_storages",
                            "Карточка хранилищ не построена: волна W3b.")
        problems = mirror.storages_problems(settings_text=broken)
        self.assertTrue(any("пряжет построенную карточку" in line for line in problems),
                        problems)
        self.assertTrue(any("одновременно" in line
                            for line in mirror.settings_problems(broken)), problems)

    def test_storages_wiring_missing_is_named(self):
        broken = _patch(self.settings,
                        "return _widgetBlock(entry,\n"
                        "              StoragesCard(facade: widget.facade, onReload: "
                        "widget.onReload));",
                        "return _widgetStub(entry);")
        problems = mirror.storages_problems(settings_text=broken)
        self.assertTrue(any("не встраивает" in line for line in problems), problems)


class FfmpegMirrorTest(unittest.TestCase):
    """Карточка ffmpeg (W3b, шаг 4): подписи состояния и фаз - строки канона,
    шапка оверлея - те же слова без HTML, право целей - SCOPE_OF, ход - поле
    ffmpeg из poll по канонному интервалу, скачивание - только по явному
    нажатию (§3.7: GPL-инструмент качает человек), остановка - отдельная цель."""

    def setUp(self) -> None:
        self.card = mirror.FFMPEG_FILE.read_text(encoding="utf-8")
        self.settings = mirror.SETTINGS_FILE.read_text(encoding="utf-8")

    def test_ffmpeg_card_matches_canonical(self):
        self.assertEqual(mirror.ffmpeg_problems(), [], mirror.ffmpeg_problems())
        flat = mirror.js_flat(mirror.JS.read_text(encoding="utf-8"))
        html = mirror.HTML.read_text(encoding="utf-8")
        for name, needle in mirror.FFMPEG_JS_TEXTS.items():
            self.assertTrue(needle in flat or needle in html,
                            f"источник канона потерял текст {needle!r}")
            self.assertEqual(mirror.dart_text_constant(self.card, name, "ffmpeg_card.dart"),
                             needle, f"{name} != канон")
        phases = mirror._dart_map(self.card, "kFfmpegPhases", "ffmpeg_card.dart")
        self.assertEqual(phases, mirror.FFMPEG_PHASE_LABELS,
                         "фазы установки разошлись со словарём канона")
        for name, fragments in mirror.FFMPEG_CANON_FRAGMENTS.items():
            self.assertEqual(mirror.dart_text_constant(self.card, name, "ffmpeg_card.dart"),
                             "".join(fragments), f"{name} != склейка канонных фрагментов")
            for fragment in fragments:
                self.assertIn(fragment, flat, f"канон потерял фрагмент {fragment!r}")
        scope = mirror.dart_text_constant(self.card, "kFfmpegScope", "ffmpeg_card.dart")
        for target in ("ffmpeg_start", "ffmpeg_stop"):
            self.assertEqual(scopes.scope_for(target), scope, target)
        state_body = mirror._dart_body(self.card, "_readState", "ffmpeg_card.dart")
        self.assertIn("'poll'", state_body)
        self.assertIn("res['ffmpeg']", state_body)
        self.assertIn("kPollIntervalMs", self.card)

    def test_ffmpeg_action_label_matches_the_schema(self):
        """Подпись кнопки поля берётся из схемы, а не с головы клиента."""
        entry = next(f for f in mirror.dart_settings_fields(self.settings)
                     if f.get("key") == "_ffmpeg")
        src = next(f for f in settings_schema.FIELDS if f["key"] == "_ffmpeg")
        self.assertEqual(entry["action"], src["action"])
        self.assertEqual(entry["actionLabel"], src["action_label"])

    def test_ffmpeg_text_drift_is_named(self):
        broken = _patch(self.card, "const String kFfmpegAbsent = 'не установлен';",
                        "const String kFfmpegAbsent = 'не найдено';")
        problems = mirror.ffmpeg_problems(broken)
        self.assertTrue(any("kFfmpegAbsent" in line for line in problems), problems)

    def test_invented_ffmpeg_text_is_named(self):
        broken = self.card + ("\nconst String kFfmpegBusyNote = "
                              "'качаем повторно, подождите';\n")
        problems = mirror.ffmpeg_problems(broken)
        self.assertTrue(any("kFfmpegBusyNote" in line and "пары" in line
                            for line in problems),
                        f"выдуманный текст карточки ffmpeg не назван: {problems}")

    def test_ffmpeg_scope_drift_is_named(self):
        broken = _patch(self.card, "const String kFfmpegScope = 'server_config';",
                        "const String kFfmpegScope = 'sources';")
        problems = mirror.ffmpeg_problems(broken)
        self.assertTrue(any("ffmpeg_start" in line and "SCOPE_OF" in line
                            for line in problems), problems)

    def test_download_without_press_is_named(self):
        """§3.7: оверлей не запускает скачивание сам - согласен человек кнопкой."""
        broken = _patch(self.card,
                        "    final Map<String, Object?> ff = _ff ?? <String, Object?>{};",
                        "    final Map<String, Object?> ff = _ff ?? <String, Object?>{};\n"
                        "    await _start();")
        problems = mirror.ffmpeg_problems(broken)
        self.assertTrue(any("запускает скачивание при открытии" in line
                            for line in problems), problems)

    def test_unknown_phase_silently_dropped_is_named(self):
        broken = _patch(self.card, "  return phase is String ? phase : '';",
                        "  return '';")
        problems = mirror.ffmpeg_problems(broken)
        self.assertTrue(any("неизвестная фаза" in line for line in problems), problems)

    def test_stop_target_missing_is_named(self):
        broken = _patch(self.card, "'ffmpeg_stop', null);", "'ffmpeg_start', null);")
        problems = mirror.ffmpeg_problems(broken)
        self.assertTrue(any("ffmpeg_stop" in line for line in problems), problems)

    def test_progress_from_wrong_poll_field_is_named(self):
        broken = _patch(self.card, "      final Object? ff = res['ffmpeg'];",
                        "      final Object? ff = res['logs'];")
        problems = mirror.ffmpeg_problems(broken)
        self.assertTrue(any("поле ffmpeg" in line for line in problems), problems)

    def test_overlay_default_becomes_accept_is_named(self):
        broken = _patch(self.card, "exitName: 'close',", "exitName: 'install',")
        problems = mirror.ffmpeg_problems(broken)
        self.assertTrue(any("«Закрыть»" in line for line in problems), problems)

    def test_poll_interval_written_as_number_is_named(self):
        broken = _patch(self.card, "Duration(milliseconds: kPollIntervalMs)",
                        "Duration(milliseconds: 500)")
        problems = mirror.ffmpeg_problems(broken)
        self.assertTrue(any("канонному интервалу" in line for line in problems), problems)

    def test_ffmpeg_wiring_missing_is_named(self):
        broken = _patch(self.settings,
                        "return _widgetBlock(entry, FfmpegCard(facade: widget.facade,\n"
                        "              actionLabel: entry['actionLabel'] as String));",
                        "return _widgetStub(entry);")
        problems = mirror.ffmpeg_problems(settings_text=broken)
        self.assertTrue(any("не встраивает FfmpegCard" in line for line in problems),
                        problems)

    def test_action_label_drift_is_named(self):
        broken = _patch(self.settings, "'action': 'ffmpeg-install', "
                                       "'actionLabel': 'Скачать ffmpeg',",
                        "'action': 'ffmpeg-install', 'actionLabel': 'Установить',")
        problems = mirror.settings_problems(broken)
        self.assertTrue(any("_ffmpeg" in line and "подпись кнопки" in line
                            for line in problems), problems)


class AccountMirrorTest(unittest.TestCase):
    """Карточка аккаунтов (W3b, шаг 5): подписи строки, фаз OAuth и кнопок
    оверлея - строки канона app.js и index.html, право пяти целей - SCOPE_OF
    (accounts), вход начинается только по явном нажатии, куки - содержимым в
    запросе (§2: окон входа нет, цели NATIVE в карточке не проводятся),
    непрочитанный список назван с источником poll (§8)."""

    def setUp(self) -> None:
        self.card = mirror.ACCOUNT_FILE.read_text(encoding="utf-8")
        self.settings = mirror.SETTINGS_FILE.read_text(encoding="utf-8")

    def test_account_card_matches_canonical(self):
        self.assertEqual(mirror.account_problems(), [], mirror.account_problems())
        flat = mirror.js_flat(mirror.JS.read_text(encoding="utf-8"))
        html = mirror.HTML.read_text(encoding="utf-8")
        for name, needle in mirror.ACCOUNT_JS_TEXTS.items():
            self.assertTrue(needle in flat or needle in html,
                            f"источник канона потерял текст {needle!r}")
            self.assertEqual(mirror.dart_text_constant(self.card, name,
                                                       "account_card.dart"),
                             needle, f"{name} != канон")
        for name, fragments in mirror.ACCOUNT_CANON_FRAGMENTS.items():
            self.assertEqual(mirror.dart_text_constant(self.card, name,
                                                       "account_card.dart"),
                             "".join(fragments), f"{name} != склейка канонных фрагментов")
            for fragment in fragments:
                self.assertIn(fragment, flat, f"канон потерял фрагмент {fragment!r}")
        scope = mirror.dart_text_constant(self.card, "kAccountScope",
                                          "account_card.dart")
        for target in mirror.ACCOUNT_TARGETS:
            self.assertEqual(scopes.scope_for(target), scope, target)
        self.assertEqual(mirror.dart_string_list(self.card, "kAccountTargets",
                                                 "account_card.dart"),
                         list(mirror.ACCOUNT_TARGETS),
                         "список целей карточки разошёлся с каноном app/gui.py")
        line_body = mirror._dart_body(self.card, "accountOAuthLine",
                                      "account_card.dart")
        for branch in ("_L10n.accountCardAccountWaitingLine",
                       "_L10n.accountCardAccountExchanging",
                       "_L10n.accountCardAccountDone"):
            self.assertIn(branch, line_body, f"фаза {branch} не названа веткой")
        self.assertIn("return error", line_body)
        self.assertIn("return reason", line_body)
        state_body = mirror._dart_body(self.card, "_readState", "account_card.dart")
        self.assertIn("'poll'", state_body)
        self.assertIn("res['account']", state_body)
        for native in mirror.ACCOUNT_NATIVE_TARGETS:
            self.assertNotIn(native, self.card,
                             f"цель NATIVE {native} вернулась в карточку (§2)")

    def test_account_text_drift_is_named(self):
        broken = _patch(self.card, "const String kAccountForgetButton = 'забыть';",
                        "const String kAccountForgetButton = 'удалить';")
        problems = mirror.account_problems(broken)
        self.assertTrue(any("kAccountForgetButton" in line for line in problems),
                        problems)

    def test_invented_account_text_is_named(self):
        broken = self.card + ("\nconst String kAccountSignedInNote = "
                              "'вход подтверждён, куки активны';\n")
        problems = mirror.account_problems(broken)
        self.assertTrue(any("kAccountSignedInNote" in line and "пары" in line
                            for line in problems),
                        f"выдуманный текст карточки аккаунтов не назван: {problems}")

    def test_account_scope_drift_is_named(self):
        broken = _patch(self.card, "const String kAccountScope = 'accounts';",
                        "const String kAccountScope = 'server_config';")
        problems = mirror.account_problems(broken)
        self.assertTrue(any("oauth_status" in line and "SCOPE_OF" in line
                            for line in problems), problems)

    def test_login_on_overlay_open_is_named(self):
        """Вход начинается по явном нажатии: оверлей не запускает oauth_start сам."""
        broken = _patch(self.card,
                        "    final TextEditingController cookies = TextEditingController();",
                        "    final TextEditingController cookies = TextEditingController();\n"
                        "    await widget.facade.call('oauth_start', null);")
        problems = mirror.account_problems(broken)
        self.assertTrue(any("запускает вход при открытии" in line for line in problems),
                        problems)

    def test_native_login_window_is_named(self):
        """§2: окно входа переложено на OAuth в браузере машины сервера - цель
        NATIVE в карточке названа, а не молча возвращена."""
        broken = _patch(self.card, "'oauth_forget', null);",
                        "'account_login_start', null);")
        problems = mirror.account_problems(broken)
        self.assertTrue(any("account_login_start" in line and "окно входа" in line
                            for line in problems), problems)

    def test_cookie_body_shape_drift_is_named(self):
        broken = _patch(self.card, "'account_import', <String, Object?>{'text': text});",
                        "'account_import', <String, Object?>{'path': text});")
        problems = mirror.account_problems(broken)
        self.assertTrue(any("{text}" in line for line in problems), problems)

    def test_forget_target_missing_is_named(self):
        broken = _patch(self.card, "'account_forget', <String, Object?>{'id': id});",
                        "'account_import', <String, Object?>{'id': id});")
        problems = mirror.account_problems(broken)
        self.assertTrue(any("account_forget" in line for line in problems), problems)

    def test_secret_hint_printed_is_named(self):
        broken = _patch(self.card, "  final Object? error = oauth['error'];",
                        "  if (oauth['hint'] is String) return oauth['hint'];\n"
                        "  final Object? error = oauth['error'];")
        problems = mirror.account_problems(broken)
        self.assertTrue(any("подсказки секретов" in line for line in problems), problems)

    def test_pending_caption_promises_empty_is_named(self):
        broken = _patch(self.card,
                        "const String kAccountsPending =\n"
                        "    'аккаунты не прочитаны - список пуст до ответа сервера (poll поле '\n"
                        "    'account)';",
                        "const String kAccountsPending =\n"
                        "    'Аккаунтов нет: сервер ещё не ответил';")
        problems = mirror.account_problems(broken)
        self.assertTrue(any("молчание прочиталось бы пустым реестром" in line
                            for line in problems), problems)

    def test_pending_caption_without_source_is_named(self):
        broken = _patch(self.card,
                        "'аккаунты не прочитаны - список пуст до ответа сервера (poll поле '\n"
                        "    'account)'",
                        "'аккаунты не прочитаны - список пуст до ответа сервера'")
        problems = mirror.account_problems(broken)
        self.assertTrue(any("не называет источник account" in line for line in problems),
                        problems)

    def test_overlay_default_becomes_apply_is_named(self):
        broken = _patch(self.card, "exitName: 'close',", "exitName: 'apply',")
        problems = mirror.account_problems(broken)
        self.assertTrue(any("«Закрыть»" in line for line in problems), problems)

    def test_cookies_field_without_label_is_named(self):
        broken = _patch(self.card, "label: _L10n.accountCardCookiesAriaLabel,",
                        "label: 'куки',")
        problems = mirror.account_problems(broken)
        self.assertTrue(any("не подписывает поле куков" in line for line in problems),
                        problems)

    def test_gate_missing_before_target_is_named(self):
        broken = _patch(self.card,
                        "  Future<void> _forget(String id) async {\n"
                        "    if (!await _gate()) return;",
                        "  Future<void> _forget(String id) async {")
        problems = mirror.account_problems(broken)
        self.assertTrue(any("_forget" in line and "_gate" in line for line in problems),
                        problems)

    def test_account_wiring_missing_is_named(self):
        broken = _patch(self.settings,
                        "return _widgetBlock(entry, AccountCard(facade: widget.facade));",
                        "return _widgetStub(entry);")
        problems = mirror.account_problems(settings_text=broken)
        self.assertTrue(any("не встраивает AccountCard" in line for line in problems),
                        problems)

    def test_account_stub_under_built_card_is_named(self):
        broken = _stub_back(self.settings, "_google_account",
                            "Карточка аккаунтов не построена: волна W3b.")
        problems = mirror.account_problems(settings_text=broken)
        self.assertTrue(any("заглушка аккаунтов осталась" in line for line in problems),
                        problems)
        self.assertTrue(any("одновременно" in line
                            for line in mirror.settings_problems(broken)), problems)


class RefreshMirrorTest(unittest.TestCase):
    """Карточка метаданных (W3b, шаг 6): подписи поля и хода - строки канона
    app.js и index.html, право целей - SCOPE_OF (sources), ход - поле
    refresh из poll по канонному интервалу, отказ бэкенка не дублируется
    текстом клиента (§8), «Остановить» видна только у идущего обхода."""

    def setUp(self) -> None:
        self.card = mirror.REFRESH_FILE.read_text(encoding="utf-8")
        self.settings = mirror.SETTINGS_FILE.read_text(encoding="utf-8")

    def test_refresh_card_matches_canonical(self):
        self.assertEqual(mirror.refresh_problems(), [], mirror.refresh_problems())
        flat = mirror.js_flat(mirror.JS.read_text(encoding="utf-8"))
        html = mirror.HTML.read_text(encoding="utf-8")
        for name, needle in mirror.REFRESH_JS_TEXTS.items():
            self.assertTrue(needle in flat or needle in html,
                            f"источник канона потерял текст {needle!r}")
            self.assertEqual(mirror.dart_text_constant(self.card, name,
                                                       "refresh_card.dart"),
                             needle, f"{name} != канон")
        scope = mirror.dart_text_constant(self.card, "kRefreshScope",
                                          "refresh_card.dart")
        for target in ("refresh_meta_start", "refresh_meta_stop"):
            self.assertEqual(scopes.scope_for(target), scope, target)
        state_body = mirror._dart_body(self.card, "_readState", "refresh_card.dart")
        self.assertIn("'poll'", state_body)
        self.assertIn("res['refresh']", state_body)
        self.assertIn("Duration(milliseconds: kPollIntervalMs)", self.card)
        pending = mirror.dart_text_constant(self.card, "kRefreshPending",
                                            "refresh_card.dart")
        self.assertIn("refresh", pending)
        self.assertNotIn("Метаданные обновлены", pending)
        for refusal in mirror.REFRESH_BACKEND_REFUSALS:
            self.assertNotIn(refusal, self.card,
                             f"отказ бэкенка {refusal!r} дублируется клиентом (§8)")
        self.assertIn("if (running)\n            TextButton(onPressed: _stop",
                      self.card, "«Остановить» не под веткой running")
        self.assertIn("liveRegion: true", self.card)

    def test_refresh_action_label_matches_the_schema(self):
        """Подпись кнопки поля берётся из схемы, а не с головы клиента."""
        entry = next(f for f in mirror.dart_settings_fields(self.settings)
                     if f.get("key") == "_refresh_meta")
        src = next(f for f in settings_schema.FIELDS if f["key"] == "_refresh_meta")
        self.assertEqual(entry["action"], src["action"])
        self.assertEqual(entry["actionLabel"], src["action_label"])

    def test_refresh_text_drift_is_named(self):
        broken = _patch(self.card, "const String kRefreshRunningPrefix = 'идёт ';",
                        "const String kRefreshRunningPrefix = 'качаем ';")
        problems = mirror.refresh_problems(broken)
        self.assertTrue(any("kRefreshRunningPrefix" in line for line in problems),
                        problems)

    def test_invented_refresh_text_is_named(self):
        broken = self.card + ("\nconst String kRefreshWaitingNote = "
                              "'ждём ответа площадки';\n")
        problems = mirror.refresh_problems(broken)
        self.assertTrue(any("kRefreshWaitingNote" in line and "пары" in line
                            for line in problems),
                        f"выдуманный текст карточки метаданных не назван: {problems}")

    def test_backend_refusal_duplicated_is_named(self):
        """§8: причину называет ответ сервера, а не строка клиента."""
        broken = self.card + ("\nconst String kRefreshBusyNote = "
                              "'Обновление метаданных уже идёт';\n")
        problems = mirror.refresh_problems(broken)
        self.assertTrue(any("дублирует отказ бэкенка" in line for line in problems),
                        problems)

    def test_refresh_scope_drift_is_named(self):
        broken = _patch(self.card, "const String kRefreshScope = 'sources';",
                        "const String kRefreshScope = 'server_config';")
        problems = mirror.refresh_problems(broken)
        self.assertTrue(any("refresh_meta_start" in line and "SCOPE_OF" in line
                            for line in problems), problems)

    def test_stop_without_running_branch_is_named(self):
        broken = _patch(self.card,
                        "          if (running)\n"
                        "            TextButton(onPressed: _stop,"
                        " child: Text(_L10n.refreshCardStop)),",
                        "          TextButton(onPressed: _stop,"
                        " child: Text(_L10n.refreshCardStop)),")
        problems = mirror.refresh_problems(broken)
        self.assertTrue(any("не под веткой running" in line for line in problems),
                        problems)

    def test_progress_from_wrong_poll_field_is_named(self):
        broken = _patch(self.card, "      final Object? refresh = res['refresh'];",
                        "      final Object? refresh = res['logs'];")
        problems = mirror.refresh_problems(broken)
        self.assertTrue(any("поле refresh" in line for line in problems), problems)

    def test_poll_interval_written_as_number_is_named(self):
        broken = _patch(self.card, "Duration(milliseconds: kPollIntervalMs)",
                        "Duration(milliseconds: 500)")
        problems = mirror.refresh_problems(broken)
        self.assertTrue(any("канонному интервалу" in line for line in problems),
                        problems)

    def test_pending_promises_finished_run_is_named(self):
        broken = _patch(self.card,
                        "    'метаданные не прочитаны - ход прогона пуст до ответа "
                        "сервера (poll '\n    'поле refresh)'",
                        "    'Метаданные обновлены: сервер молчит'")
        problems = mirror.refresh_problems(broken)
        self.assertTrue(any("обещает «Метаданные обновлены»" in line
                            for line in problems), problems)

    def test_pending_without_source_is_named(self):
        broken = _patch(self.card,
                        "    'метаданные не прочитаны - ход прогона пуст до ответа "
                        "сервера (poll '\n    'поле refresh)'",
                        "    'метаданные не прочитаны - ход прогона пуст до ответа "
                        "сервера'")
        problems = mirror.refresh_problems(broken)
        self.assertTrue(any("не называет poll поле refresh" in line
                            for line in problems), problems)

    def test_stop_target_missing_is_named(self):
        broken = _patch(self.card, "'refresh_meta_stop', null);",
                        "'refresh_meta_start', null);")
        problems = mirror.refresh_problems(broken)
        self.assertTrue(any("refresh_meta_stop" in line for line in problems),
                        problems)

    def test_refresh_wiring_missing_is_named(self):
        broken = _patch(self.settings,
                        "return _widgetBlock(entry, RefreshMetaCard(facade: widget.facade,\n"
                        "              actionLabel: entry['actionLabel'] "
                        "as String));",
                        "return _widgetStub(entry);")
        problems = mirror.refresh_problems(settings_text=broken)
        self.assertTrue(any("не встраивает RefreshMetaCard" in line
                            for line in problems), problems)

    def test_refresh_stub_under_built_card_is_named(self):
        broken = _stub_back(self.settings, "_refresh_meta",
                            "Кнопка метаданных не построена: волна W3b.")
        problems = mirror.refresh_problems(settings_text=broken)
        self.assertTrue(any("заглушка метаданных осталась" in line
                            for line in problems), problems)
        self.assertTrue(any("одновременно" in line
                            for line in mirror.settings_problems(broken)), problems)


class PeersMirrorTest(unittest.TestCase):
    """Карточка участников (W3c, шаг 1), SAS-сверка (шаг 2), каталоги
    (шаг 3) и wormhole (шаг 4): подписи диалога - plain-текст канона app.js и
    index.html (разметка `<b>`/`<code>` не печатается), право целей - SCOPE_OF
    (панель под mesh, запись ника и установка wormhole под server_config,
    legal_accept под queue) и гейт права до запроса (§4), формы тел -
    app/gui.py и app/api/*.py, обе пустые ветки поиска названы отдельно (§8),
    подтверждения - вход на «Отклонить», отчёт - на «ОК» (§3.8); SAS-форматы,
    иконки по индексам и проводка trust_sas_* сверены с app/mesh/sas.py, отмена
    не подтверждает; wormhole читает статус при открытии, ставится только по
    согласию (§3.7), шлёт {path}, принимает {code}, need_confirm ведёт
    legal_accept и повтор; остатков нет - капшоны и список непостроенных целей
    пусты и их пустота сверяется; заглушка участников под построенной
    карточкой - отказ."""

    def setUp(self) -> None:
        self.card = mirror.PEERS_FILE.read_text(encoding="utf-8")
        self.settings = mirror.SETTINGS_FILE.read_text(encoding="utf-8")

    @property
    def card_plain(self) -> str:
        """Исходник с локализованными подписями, приведёнными к kPeer-именам.

        Окно читает подписи через _L10n (словарь gen_l10n), а guard-тесты
        патчат канонные имена констант; страж нормализует так же, поэтому
        подмена снова попадает в сверяемый код. Сам перевод проверяют
        ARB-тесты (l10n_problems/l10n_usage_problems)."""
        return re.sub(r"_L10n\.peersCard(\w+)", r"kPeer\1", self.card)

    def test_peers_card_matches_canonical(self):
        self.assertEqual(mirror.peers_problems(), [], mirror.peers_problems())
        peer_flat = mirror.peer_plain(mirror.JS.read_text(encoding="utf-8"))
        html_notags = re.sub(r"<[^>]+>", "", mirror.HTML.read_text(encoding="utf-8"))
        for name, needle in mirror.PEER_JS_TEXTS.items():
            self.assertTrue(needle in peer_flat or needle in html_notags,
                            f"источник канона потерял текст {needle!r}")
            self.assertEqual(mirror.dart_text_constant(self.card, name,
                                                       "peers_card.dart"),
                             needle, f"{name} != канон")
        scope = mirror.dart_text_constant(self.card, "kPeerScope",
                                          "peers_card.dart")
        for target in ("peer_profile", "nick_search", "nick_probe",
                       "trust_op", "device_doctor",
                       *mirror.PEER_CATALOG_TARGETS):
            self.assertEqual(scopes.scope_for(target), scope, target)
        self.assertEqual(scopes.scope_for("save_setting"),
                         mirror.dart_text_constant(self.card, "kPeerSaveScope",
                                                   "peers_card.dart"))
        self.assertEqual(scopes.scope_for("wormhole_setup"),
                         mirror.dart_text_constant(self.card, "kPeerSetupScope",
                                                   "peers_card.dart"))
        self.assertEqual(scopes.scope_for("legal_accept"),
                         mirror.dart_text_constant(self.card, "kPeerLegalScope",
                                                   "peers_card.dart"))
        for target in mirror.PEER_WORMHOLE_TARGETS:
            required = scopes.scope_for(target)
            self.assertEqual(
                required, "server_config" if target == "wormhole_setup" else scope,
                target)
        gate_body = mirror._dart_body(self.card, "_gate", "peers_card.dart")
        self.assertIn("access.has(scope)", gate_body,
                      "гейт цели не проверяет право (§4)")
        self.assertIn("_gate(kPeerScope)", self.card)
        self.assertIn("_gate(kPeerSaveScope)", self.card)
        self.assertIn("_gate(kPeerSetupScope)", self.card)
        self.assertIn("_gate(kPeerLegalScope)", self.card)
        self.assertIn("exitName: 'close'", self.card)
        self.assertIn("exitName: 'decline'", self.card)
        self.assertIn("exitName: 'ok'", self.card)
        self.assertIn("liveRegion: true", self.card)
        results_body = mirror._dart_body(self.card, "_searchResults",
                                         "peers_card.dart")
        self.assertIn("_L10n.peersCardFoundNoChannelPrefix", results_body)
        self.assertIn("_L10n.peersCardNoAddresses", results_body)
        self.assertIn("_searched", self.card,
                      "«не искали» и «адресов нет» не различены (§8)")
        # Остатков нет: wormhole (шаг 4) - последний, и он построен.
        captions = mirror._dart_map(self.card, "kPeerBlocksNotBuilt",
                                    "peers_card.dart")
        self.assertEqual(captions, {}, "wormhole построен - остатков нет (§8)")
        self.assertEqual(mirror.dart_string_list(self.card,
                                                 "kPeerNotBuiltTargets",
                                                 "peers_card.dart"), [])
        self.assertEqual(mirror.PEER_NOT_BUILT_TARGETS, ())
        for target in mirror.PEER_WORMHOLE_TARGETS:
            self.assertIn(f"'{target}'", self.card,
                          f"цель {target} шага 4 не проведена")

    def test_peers_action_label_matches_the_schema(self):
        """Подпись кнопки поля берётся из схемы, а не с головы клиента."""
        entry = next(f for f in mirror.dart_settings_fields(self.settings)
                     if f.get("key") == "_peers")
        src = next(f for f in settings_schema.FIELDS if f["key"] == "_peers")
        self.assertEqual(entry["action"], src["action"])
        self.assertEqual(entry["actionLabel"], src["action_label"])

    def test_peer_status_text_drift_is_named(self):
        broken = _patch(self.card, "const String kPeerStatusNodes = 'узлов в DHT: ';",
                        "const String kPeerStatusNodes = 'узлы DHT: ';")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("kPeerStatusNodes" in line for line in problems), problems)

    def test_invented_peer_text_is_named(self):
        broken = self.card + ("\nconst String kPeerMagicNote = "
                              "'сеть проверена автоматически';\n")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("kPeerMagicNote" in line and "пары" in line
                            for line in problems),
                        f"выдуманный текст карточки участников не назван: {problems}")

    def test_peer_scope_drift_is_named(self):
        broken = _patch(self.card, "const String kPeerScope = 'mesh';",
                        "const String kPeerScope = 'sources';")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("peer_profile" in line and "SCOPE_OF" in line
                            for line in problems), problems)

    def test_peer_save_scope_drift_is_named(self):
        broken = _patch(self.card, "const String kPeerSaveScope = 'server_config';",
                        "const String kPeerSaveScope = 'mesh';")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("запись ника" in line and "SCOPE_OF" in line
                            for line in problems), problems)

    def test_gate_without_right_check_is_named(self):
        broken = _patch(self.card, "    if (!access.has(scope)) {",
                        "    if (false) {")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("не проверяет право в гейте" in line
                            for line in problems), problems)

    def test_wormhole_status_not_read_on_open_is_named(self):
        """Статус читается при открытии диалога (канон app.js:1859-1862)."""
        broken = _patch(self.card,
                        "    // Канон читает статус wormhole при открытии (app.js:1859-1862).\n"
                        "    _loadWormhole();\n",
                        "")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("wormhole_status при " in line for line in problems),
                        problems)

    def test_wormhole_setup_without_consent_is_named(self):
        """§3.7: установка качает пакеты - только по согласию человека."""
        broken = _patch(self.card_plain,
                        "    if (!await _ask(kPeerWormholeSetupButton, kPeerWormholeSetupQuestion)) {\n"
                        "      return;\n"
                        "    }\n",
                        "")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("согласи" in line for line in problems), problems)

    def test_wormhole_setup_scope_drift_is_named(self):
        broken = _patch(self.card,
                        "const String kPeerSetupScope = 'server_config';",
                        "const String kPeerSetupScope = 'mesh';")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("установка wormhole" in line for line in problems),
                        problems)

    def test_wormhole_send_path_drift_is_named(self):
        """Форма тела wormhole_send - {path} из app/api/wormhole.py."""
        broken = _patch(self.card,
                        "      Map<String, Object?> res = await widget.facade.call(\n"
                        "          'wormhole_send', <String, Object?>{'path': path});",
                        "      Map<String, Object?> res = await widget.facade.call(\n"
                        "          'wormhole_send', <String, Object?>{'file': path});")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("file" in line and "вне формы wormhole.py" in line
                            for line in problems), problems)

    def test_wormhole_receive_code_echo_is_named(self):
        """Код передачи уходит только телом запроса, не сводкой (§8)."""
        broken = _patch(self.card_plain,
                        "          : kPeerWormholeReceiveStarted);",
                        "          : '$kPeerWormholeReceiveStarted $code');")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("код передачи" in line for line in problems), problems)

    def test_wormhole_busy_branch_lost_is_named(self):
        broken = _patch(self.card_plain,
                        "    if (busy) {\n"
                        "      children.add(Semantics(liveRegion: true, label: kPeerWormholeBusy,\n"
                        "          child: Text(kPeerWormholeBusy,\n"
                        "              style: Theme.of(context).textTheme.bodySmall)));\n"
                        "    } else if (!installed) {",
                        "    if (!installed) {")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("kPeerWormholeBusy" in line for line in problems),
                        problems)

    def test_wormhole_target_lost_is_named(self):
        broken = _patch(self.card,
                        "await widget.facade.call('wormhole_setup', null);",
                        "await widget.facade.call('wormhole_setup_v2', null);")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("не проводит wormhole_setup" in line
                            for line in problems), problems)

    def test_caption_without_wave_is_named(self):
        """Остатков нет - подмена вводит капшон без волны в пустую карту."""
        broken = _patch(self.card,
                        "const Map<String, String> kPeerBlocksNotBuilt = <String, String>{};",
                        "const Map<String, String> kPeerBlocksNotBuilt = "
                        "<String, String>{'fake': 'не назван волной'};")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("не называет " in line and "fake" in line
                            for line in problems), problems)

    def test_catalog_label_drift_is_named(self):
        """Подпись секции каталогов сверена с plain-текстом app.js."""
        broken = _patch(self.card,
                        "const String kPeerCatalogRefreshButton = 'Обновить каталоги';",
                        "const String kPeerCatalogRefreshButton = 'Обновить зеркала';")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("kPeerCatalogRefreshButton" in line
                            for line in problems), problems)

    def test_catalog_scope_gate_lost_is_named(self):
        """Право mesh подписано до catalog_refresh (§4)."""
        broken = _patch(self.card,
                        "  Future<void> _catalogRefresh() async {\n"
                        "    if (!await _gate(kPeerScope)) return;",
                        "  Future<void> _catalogRefresh() async {")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("catalog_refresh" in line and "§4" in line
                            for line in problems), problems)

    def test_catalog_body_key_invented_is_named(self):
        """Ключ тела вне формы mesh_catalog.py - сервер молча проигнорирует."""
        broken = _patch(self.card, "'addr': '${row['addr'] ?? ''}',",
                        "'address': '${row['addr'] ?? ''}',")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("address" in line and "вне формы mesh_catalog.py" in line
                            for line in problems), problems)
        self.assertTrue(any("'addr'" in line and "не проводит" in line
                            for line in problems), problems)

    def test_catalog_wiring_lost_is_named(self):
        """Поиск по зеркалам зовёт catalog_list - иначе секция мертва."""
        broken = _patch(self.card, "'catalog_list',", "'catalog_list_v2',")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("не проводит catalog_list" in line
                            for line in problems), problems)

    def test_catalog_caption_return_is_named(self):
        """Построенные каталоги не числятся остаточком (§8)."""
        broken = _patch(self.card,
                        "const Map<String, String> kPeerBlocksNotBuilt = <String, String>{};",
                        "const Map<String, String> kPeerBlocksNotBuilt = "
                        "<String, String>{\n"
                        "  'catalogs': 'Каталоги участников не построены: "
                        "волна W3c шаг 3.',\n};")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("капшоны остаточков" in line for line in problems), problems)

    def test_catalog_built_target_in_not_built_list_is_named(self):
        """Список остаточков не называет построенную цель."""
        broken = _patch(self.card,
                        "const List<String> kPeerNotBuiltTargets = <String>[];",
                        "const List<String> kPeerNotBuiltTargets = "
                        "<String>['catalog_refresh'];")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("kPeerNotBuiltTargets" in line
                            for line in problems), problems)

    def test_sas_panel_matches_canonical(self):
        """SAS-панель сверена с app/mesh/sas.py и проводкой фасада."""
        self.assertEqual(mirror.sas_problems(), [], mirror.sas_problems())

    def test_sas_method_drift_is_named(self):
        panel = mirror.SAS_FILE.read_text(encoding="utf-8")
        broken = _patch(panel, "'words', 'emoji', 'icons', 'digits'",
                        "'words', 'emoji', 'digits'")
        problems = mirror.sas_problems(broken)
        self.assertTrue(any("METHODS" in line for line in problems), problems)

    def test_sas_icon_color_drift_is_named(self):
        panel = mirror.SAS_FILE.read_text(encoding="utf-8")
        broken = _patch(panel, "0xFFE5484D", "0xFF000000")
        problems = mirror.sas_problems(broken)
        self.assertTrue(any("цвета иконок" in line for line in problems), problems)

    def test_sas_cancel_confirming_is_named(self):
        """«Не совпало» не подтверждает устройство - это проверяет страж."""
        broken = _patch(self.card,
                        "  void _sasCancel() {\n    _updateDialog(() {",
                        "  void _sasCancel() {\n"
                        "    widget.facade.call('trust_sas_confirm', "
                        "<String, Object?>{});\n    _updateDialog(() {")
        problems = mirror.sas_problems(card_text=broken)
        self.assertTrue(any("отмена SAS" in line for line in problems), problems)

    def test_confirm_enter_exit_is_named(self):
        """§3.8: разрушительное решение не по Enter - вход ведёт «Отклонить»."""
        broken = _patch(self.card, "        exitName: 'decline',",
                        "        exitName: 'accept',")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("«Отклонить»" in line for line in problems), problems)

    def test_found_branch_merged_is_named(self):
        """§8: «адреса даны, канал не прошёл» и «адресов нет» - разные болезни."""
        broken = _patch(self.card_plain,
                        "      parts.add(_found > 0\n"
                        "          ? Text('${kPeerFoundNoChannelPrefix}$_found${kPeerFoundNoChannelSuffix}',\n"
                        "              style: theme.textTheme.bodySmall)\n"
                        "          : Text(kPeerNoAddresses, style: theme.textTheme.bodySmall));",
                        "      parts.add(Text(kPeerNoAddresses,\n"
                        "          style: Theme.of(context).textTheme.bodySmall));")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("kPeerFoundNoChannelPrefix" in line
                            for line in problems), problems)

    def test_search_busy_button_not_gated_is_named(self):
        broken = _patch(self.card,
                        "                onPressed:\n"
                        "                    _busy ? null : () => _search(_queryField?.text ?? ''),",
                        "                  onPressed: () => _search(_queryField?.text ?? ''),")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("не гасит кнопку поиска" in line
                            for line in problems), problems)

    def test_trust_wiring_form_lost_is_named(self):
        broken = _patch(self.card, "      'pubkey': pubkey,", "      'key': pubkey,")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("trust_op" in line for line in problems), problems)

    def test_profile_refusal_silent_is_named(self):
        broken = _patch(self.card_plain,
                        "    } on ApiFailure catch (failure) {\n"
                        "      _updateDialog(() => _dialogNotice = '${kPeerProfileError} · ${failure.reason}');\n"
                        "    }",
                        "    } on ApiFailure catch (failure) {\n"
                        "      _updateDialog(() => {});\n"
                        "    }")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("kPeerProfileError" in line for line in problems), problems)

    def test_search_empty_answer_silent_is_named(self):
        """§8: пустой ответ поиска без отказа - канон называет «Поиск не
        удался» (app.js:7408), молча пустой список прочитался бы «не нашли»."""
        broken = _patch(self.card_plain,
                        "        } else if (res.isEmpty) {\n"
                        "          // Пустой ответ без отказа - канон называет «Поиск не удался»\n"
                        "          // (app.js:7408-7409), а не молча пустым списком (§8).\n"
                        "          _dialogNotice = kPeerSearchError;\n"
                        "          _results = const <Object?>[];\n"
                        "          _found = 0;\n"
                        "        } else {",
                        "        } else {")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("Поиск не удался" in line for line in problems), problems)

    def test_probe_empty_answer_silent_is_named(self):
        """§8: пустой ответ пробы без отказа - «нет ответа» (app.js:7428),
        молчание прочиталось бы открытым каналом."""
        broken = _patch(self.card_plain,
                        "        _probes[addr] = refusal is String && refusal.isNotEmpty\n"
                        "            ? <String, Object?>{'error': refusal}\n"
                        "            : (res.isEmpty ? <String, Object?>{'error': kPeerNoResponse} : res);",
                        "        _probes[addr] = refusal is String && refusal.isNotEmpty\n"
                        "            ? <String, Object?>{'error': refusal}\n"
                        "            : res;")
        problems = mirror.peers_problems(broken)
        self.assertTrue(any("нет ответа" in line for line in problems), problems)

    def test_peers_wiring_missing_is_named(self):
        broken = _patch(self.settings,
                        "return _widgetBlock(entry, PeersCard(facade: widget.facade,\n"
                        "              actionLabel: entry['actionLabel'] as String));",
                        "return _widgetStub(entry);")
        problems = mirror.peers_problems(settings_text=broken)
        self.assertTrue(any("не встраивает PeersCard" in line
                            for line in problems), problems)

    def test_peers_stub_under_built_card_is_named(self):
        broken = _stub_back(self.settings, "_peers",
                            "Диалог «Участники» не построен: волна W3c.")
        problems = mirror.peers_problems(settings_text=broken)
        self.assertTrue(any("заглушка участников осталась" in line
                            for line in problems), problems)
        self.assertTrue(any("одновременно" in line
                            for line in mirror.settings_problems(broken)), problems)


class SyncMirrorTest(unittest.TestCase):
    """Вкладка «Синхронизация» (W6): строки источников, расписание, ход, итог
    и журнал - из poll; цели sync_start/sync_stop под sources (SCOPE_OF),
    право подписано до запроса, поля существуют у бэкенда, непрочитанное
    названо источником, вкладка встроена в табы вместо заглушки."""

    def setUp(self) -> None:
        self.view = mirror.SYNC_FILE.read_text(encoding="utf-8")
        self.tabs = mirror.TABS_FILE.read_text(encoding="utf-8")

    def test_sync_view_matches_canonical(self):
        self.assertEqual(mirror.sync_problems(), [], mirror.sync_problems())
        flat = mirror.js_flat(mirror.JS.read_text(encoding="utf-8"))
        html = re.sub(r"\s+", " ", mirror.HTML.read_text(encoding="utf-8"))
        for name, needle in mirror.SYNC_JS_TEXTS.items():
            self.assertIn(needle, flat, f"канон app.js потерял текст {needle!r}")
            self.assertEqual(mirror.dart_text_constant(self.view, name, "sync_view.dart"),
                             needle, f"{name} != канон app.js")
        for name, needle in mirror.SYNC_HTML_TEXTS.items():
            self.assertIn(needle, html, f"канон index.html потерял текст {needle!r}")
            self.assertEqual(mirror.dart_text_constant(self.view, name, "sync_view.dart"),
                             needle, f"{name} != канон index.html")
        scope = mirror.dart_text_constant(self.view, "kSyncScope", "sync_view.dart")
        for target in mirror.SYNC_TARGETS:
            self.assertEqual(scopes.scope_for(target), scope, target)
        state_body = mirror._dart_body(self.view, "_readState", "sync_view.dart")
        for needle in ("'poll'", "res['sources']", "res['runs']", "res['sync']",
                       "res['schedule']"):
            self.assertIn(needle, state_body, "поле канона не читается из poll")
        self.assertIn("Duration(milliseconds: kPollIntervalMs)", self.view)
        self.assertIn("import 'sync_view.dart'", self.tabs)
        self.assertIn("SyncHome(", self.tabs)

    def test_sync_stage_titles_match_canon(self):
        stages = mirror._dart_map(self.view, "kSyncStages", "sync_view.dart")
        block = re.search(r"var STAGE_TITLES = \{(.*?)\};",
                          mirror.JS.read_text(encoding="utf-8"), flags=re.S)
        self.assertIsNotNone(block, "канон потерял STAGE_TITLES")
        self.assertEqual(stages, dict(re.findall(r'([a-z_]+):\s*"([^"]*)"',
                                                block.group(1))),
                         "этапы записи разошлись со словарём канона")

    def test_sync_text_drift_is_named(self):
        broken = _patch(self.view, "const String kSyncAll = 'Актуализировать';",
                        "const String kSyncAll = 'Синхронизировать';")
        problems = mirror.sync_problems(broken)
        self.assertTrue(any("kSyncAll" in line for line in problems), problems)

    def test_invented_sync_text_is_named(self):
        broken = self.view + ("\nconst String kSyncWaitingNote = "
                              "'ждём ответа площадки';\n")
        problems = mirror.sync_problems(broken)
        self.assertTrue(any("kSyncWaitingNote" in line and "пары" in line
                            for line in problems), problems)

    def test_sync_scope_drift_is_named(self):
        broken = _patch(self.view, "const String kSyncScope = 'sources';",
                        "const String kSyncScope = 'server_config';")
        problems = mirror.sync_problems(broken)
        self.assertTrue(any("SCOPE_OF" in line for line in problems), problems)

    def test_gate_missing_before_target_is_named(self):
        broken = _patch(self.view,
                        "  Future<void> _start() async {\n"
                        "    if (!await _gate()) return;",
                        "  Future<void> _start() async {")
        problems = mirror.sync_problems(broken)
        self.assertTrue(any("_start" in line and "_gate" in line
                            for line in problems), problems)

    def test_source_id_lost_is_named(self):
        broken = _patch(self.view,
                        "'sync_start', <String, Object?>{'source_id': id});",
                        "'sync_start', null);")
        problems = mirror.sync_problems(broken)
        self.assertTrue(any("source_id" in line for line in problems), problems)

    def test_invented_sync_field_is_named(self):
        broken = _patch(self.view, "sync['meta_active']", "sync['meta_phase']")
        problems = mirror.sync_problems(broken)
        self.assertTrue(any("поля sync" in line for line in problems), problems)

    def test_invented_fetch_field_is_named(self):
        broken = _patch(self.view, "fetch['got']", "fetch['received']")
        problems = mirror.sync_problems(broken)
        self.assertTrue(any("поля fetch" in line for line in problems), problems)

    def test_invented_stage_field_is_named(self):
        broken = _patch(self.view, "stage['current']", "stage['position']")
        problems = mirror.sync_problems(broken)
        self.assertTrue(any("поля stage" in line for line in problems), problems)

    def test_invented_meta_field_is_named(self):
        broken = _patch(self.view, "m['done']", "m['processed']")
        problems = mirror.sync_problems(broken)
        self.assertTrue(any("поля meta" in line for line in problems), problems)

    def test_unknown_schedule_task_is_named(self):
        broken = _patch(self.view, "sched['scan']", "sched['rescan']")
        problems = mirror.sync_problems(broken)
        self.assertTrue(any("задачи расписания" in line for line in problems),
                        problems)

    def test_pending_promises_empty_is_named(self):
        broken = _patch(self.view,
                        "const String kSourcesPending =\n"
                        "    'источники не прочитаны - список пуст до ответа сервера "
                        "(poll поле sources)';",
                        "const String kSourcesPending = 'Источников пока нет.';")
        problems = mirror.sync_problems(broken)
        self.assertTrue(any("обещает" in line for line in problems), problems)

    def test_sync_queue_note_without_target_is_named(self):
        """Остаток канона назван: цель sync_queue_new и отсутствие кнопки."""
        broken = _patch(
            self.view,
            "    'Постановка новых в очередь не построена в этом клиенте: цель '\n"
            "    'sync_queue_new есть на сервере (право queue).';",
            "    'Постановка новых в очередь будет позже.';")
        problems = mirror.sync_problems(broken)
        self.assertTrue(any("sync_queue_new" in line for line in problems), problems)
        self.assertTrue(any("кнопки в клиенте нет" in line for line in problems),
                        problems)

    def test_tabs_embedding_missing_is_named(self):
        broken = _patch(self.tabs, "import 'sync_view.dart';", "")
        problems = mirror.sync_problems(tabs_text=broken)
        self.assertTrue(any("не импортирует sync_view.dart" in line
                            for line in problems), problems)


class FirstRunMirrorTest(unittest.TestCase):
    """Первый запуск (W6): AUP-диалог по legal_state с обязательной галкой и
    входом на отказ (§3.8), принятие legal_accept {aup, first_send} под queue;
    оверлей хранилища по прочитанному пустому storages_list, path текстом,
    storage_add {path} под sources, «Настроить позже» - на сессию."""

    def setUp(self) -> None:
        self.view = mirror.FIRST_RUN_FILE.read_text(encoding="utf-8")
        self.app = mirror.APP_FILE.read_text(encoding="utf-8")

    def test_first_run_matches_canonical(self):
        self.assertEqual(mirror.first_run_problems(), [],
                         mirror.first_run_problems())
        flat = mirror.js_flat(mirror.JS.read_text(encoding="utf-8"))
        for name, needle in mirror.AUP_JS_TEXTS.items():
            self.assertIn(needle, flat, f"канон app.js потерял текст {needle!r}")
            self.assertEqual(mirror.dart_text_constant(self.view, name,
                                                       "first_run.dart"),
                             needle, f"{name} != канон")
        for target, const in (("legal_accept", "kAupScope"),
                              ("storage_add", "kWizardScope"),
                              ("storages_list", "kWizardReadScope")):
            self.assertEqual(scopes.scope_for(target),
                             mirror.dart_text_constant(self.view, const,
                                                       "first_run.dart"), target)
        accept_body = mirror._dart_body(self.app, "_acceptAup", "app.dart")
        self.assertIn("{'aup': true, 'first_send': true}", accept_body)
        self.assertIn("access.has(kAupScope)", accept_body)

    def test_aup_accept_without_check_is_named(self):
        broken = _patch(
            self.view,
            "onPressed: checked ? () => Navigator.pop(context, true) : null,",
            "onPressed: () => Navigator.pop(context, true),")
        problems = mirror.first_run_problems(first_run_text=broken)
        self.assertTrue(any("disabled до" in line for line in problems), problems)

    def test_aup_decline_branch_lost_is_named(self):
        broken = _patch(self.app, "if (accepted != true) {", "if (false) {")
        problems = mirror.first_run_problems(app_text=broken)
        self.assertTrue(any("отказ не отделён" in line for line in problems), problems)

    def test_aup_accept_form_drift_is_named(self):
        broken = _patch(self.app, "{'aup': true, 'first_send': true}",
                        "{'aup': true}")
        problems = mirror.first_run_problems(app_text=broken)
        self.assertTrue(any("legal_accept" in line for line in problems), problems)

    def test_wizard_add_form_drift_is_named(self):
        broken = _patch(self.app, "{'path': path}", "{'folder': path}")
        problems = mirror.first_run_problems(app_text=broken)
        self.assertTrue(any("storage_add" in line for line in problems), problems)

    def test_wizard_later_not_dismissing_is_named(self):
        broken = _patch(self.app, "_storagesDismissed = true",
                        "_storagesDismissed = false")
        problems = mirror.first_run_problems(app_text=broken)
        self.assertTrue(any("Настроить позже" in line for line in problems),
                        problems)

    def test_aup_text_drift_is_named(self):
        broken = _patch(self.view, "const String kAupAccept = 'Принять';",
                        "const String kAupAccept = 'Согласен';")
        problems = mirror.first_run_problems(first_run_text=broken)
        self.assertTrue(any("kAupAccept" in line for line in problems), problems)


class AddFlowMirrorTest(unittest.TestCase):
    """Флоу добавления источника и скан (W6): паритет и tamper-отказы."""

    def setUp(self):
        self.add = mirror.ADD_FILE.read_text(encoding="utf-8")
        self.library = (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")

    def test_add_flow_matches_canon_and_scopes(self):
        """Тексты канона, цели под queue/sources, поля poll и бэкенда."""
        self.assertEqual(mirror.add_problems(), [], mirror.add_problems())
        for target in mirror.ADD_TARGETS:
            self.assertEqual(scopes.scope_for(target), "queue",
                             f"{target} не под queue - флоу подписал бы не то право")
        for target in mirror.SCAN_TARGETS:
            self.assertEqual(scopes.scope_for(target), "sources",
                             f"{target} не под sources - скан подписал бы не то право")
        self.assertIn("'adult_confirm'", self.add,
                      "гейт 18+ не читает отказ сервера adult_confirm")
        self.assertIn("'add_close'", self.add,
                      "выход не проводит add_close")

    def test_add_text_drift_is_named(self):
        broken = _patch(self.add, "const String kAddIndex = 'Индексировать';",
                        "const String kAddIndex = 'Индексировать!';")
        problems = mirror.add_problems(add_text=broken)
        self.assertTrue(any("kAddIndex" in line for line in problems), problems)

    def test_add_scope_drift_is_named(self):
        broken = _patch(self.add, "const String kAddScope = 'queue';",
                        "const String kAddScope = 'read';")
        problems = mirror.add_problems(add_text=broken)
        self.assertTrue(any("add_start" in line and "queue" in line
                            for line in problems), problems)

    def test_add_gate_lost_in_confirm_is_named(self):
        broken = _patch(self.add,
                        "Future<void> _confirm() async {\n"
                        "    if (!_gate(kAddScope)) return;",
                        "Future<void> _confirm() async {")
        problems = mirror.add_problems(add_text=broken)
        self.assertTrue(any("_confirm" in line and "queue" in line
                            for line in problems), problems)

    def test_add_start_payload_drift_is_named(self):
        broken = _patch(self.add, "'url': url,", "")
        problems = mirror.add_problems(add_text=broken)
        self.assertTrue(any("add_start" in line and "url" in line
                            for line in problems), problems)

    def test_adult_confirm_lost_is_named(self):
        broken = _patch(self.add, "if (res['adult_confirm'] == true) {",
                        "if (false) {")
        problems = mirror.add_problems(add_text=broken)
        self.assertTrue(any("adult_confirm" in line for line in problems), problems)

    def test_adult_accept_without_aup_is_named(self):
        broken = _patch(self.add, "{'adult': true, 'aup': true}",
                        "{'adult': true}")
        problems = mirror.add_problems(add_text=broken)
        self.assertTrue(any("legal_accept" in line for line in problems), problems)

    def test_unread_flow_promise_is_named(self):
        broken = _patch(
            self.add,
            "ход добавления не прочитан - жду ответ сервера (poll поле add_flow)",
            "Добавить источник")
        problems = mirror.add_problems(add_text=broken)
        self.assertTrue(any("add_flow" in line for line in problems), problems)

    def test_invented_flow_field_is_named(self):
        broken = _patch(self.add, "_flow?['url']", "_flow?['reason']")
        problems = mirror.add_problems(add_text=broken)
        self.assertTrue(any("reason" in line for line in problems), problems)

    def test_scan_scope_drift_is_named(self):
        broken = _patch(self.library,
                        "const String kScanScope = 'sources';",
                        "const String kScanScope = 'read';")
        problems = mirror.add_problems(library_text=broken)
        self.assertTrue(any("start_scan" in line and "sources" in line
                            for line in problems), problems)

    def test_scan_gate_lost_is_named(self):
        broken = _patch(self.library, "if (!access.has(kScanScope)) {",
                        "if (false) {")
        problems = mirror.add_problems(library_text=broken)
        self.assertTrue(any("_startScan" in line and "sources" in line
                            for line in problems), problems)

    def test_scan_field_loss_is_named(self):
        broken = _patch(self.library,
                        "final bool hasScan = res.containsKey('scan');",
                        "final bool hasScan = true;")
        problems = mirror.add_problems(library_text=broken)
        self.assertTrue(any("scan" in line and "пустое" in line
                            for line in problems), problems)


class L10nMirrorTest(unittest.TestCase):
    """Локализация окна (W3, этап 2): ARB сверены со словарём, окно их читает."""

    def setUp(self):
        self.ru = mirror.arb_data(mirror.L10N_RU)
        self.en = mirror.arb_data(mirror.L10N_EN)

    def test_arb_matches_dictionary(self):
        """ARB ru/en - геттеры словаря, карта ключей, плейсхолдеры и перевод."""
        self.assertEqual(mirror.l10n_problems(), [], mirror.l10n_problems())

    def test_window_consumes_dictionary(self):
        """Переведённые подписи читаются AppLocalizations, локаль - из настроек."""
        self.assertEqual(mirror.l10n_usage_problems(),
                         [], mirror.l10n_usage_problems())

    def test_missing_arb_resource_is_named(self):
        broken = dict(self.ru)
        broken.pop("tabLibrary")
        problems = mirror.l10n_problems(ru=broken, en=self.en)
        self.assertTrue(any("tabLibrary" in line for line in problems), problems)

    def test_untranslated_en_is_named(self):
        broken = dict(self.en)
        broken["tabLibrary"] = "Библиотека"
        problems = mirror.l10n_problems(ru=self.ru, en=broken)
        self.assertTrue(any("tabLibrary" in line for line in problems), problems)

    def test_getter_not_read_is_named(self):
        serve = (mirror.LIB / "serve_card.dart").read_text(encoding="utf-8")
        broken = _patch(serve, "(l10n) => l10n.pairRevoke",
                        "(l10n) => l10n.pairKeys")
        problems = mirror.l10n_usage_problems(
            files={"serve_card.dart": broken})
        self.assertTrue(any("pairRevoke" in line for line in problems), problems)

    def test_missing_locale_wiring_is_named(self):
        app = (mirror.LIB / "app.dart").read_text(encoding="utf-8")
        broken = _patch(app, "locale: localeOfSettings(_settings),", "")
        problems = mirror.l10n_usage_problems(files={"app.dart": broken})
        self.assertTrue(any("локаль" in line for line in problems), problems)

    def test_getter_outside_dictionary_is_named(self):
        saved = mirror.L10N_CONSUMED["tabs.dart"]
        mirror.L10N_CONSUMED["tabs.dart"] = saved + ("notAGetter",)
        try:
            problems = mirror.l10n_usage_problems()
        finally:
            mirror.L10N_CONSUMED["tabs.dart"] = saved
        self.assertTrue(any("notAGetter" in line for line in problems), problems)


class DiskOpsMirrorTest(unittest.TestCase):
    """Операции с диском (W6): переупаковка, перенос, сверка и дубликаты -
    подписи из app.js/index.html, цели и права из SCOPE_OF, формы тел из
    app/api/transfer.py, verify.py и app/gui.py, поля poll из снимков
    gui.py, разрушительные шаги через подтверждение §3.8, непрочитанное
    названо источником."""

    def setUp(self) -> None:
        self.repack = mirror.REPACK_FILE.read_text(encoding="utf-8")
        self.migrate = mirror.MIGRATE_FILE.read_text(encoding="utf-8")
        self.dedupe = mirror.DEDUPE_FILE.read_text(encoding="utf-8")
        self.library = (mirror.LIB / "library_view.dart").read_text(
            encoding="utf-8")

    def test_disk_ops_match_canonical(self):
        self.assertEqual(mirror.disk_ops_problems(), [],
                         mirror.disk_ops_problems())

    def test_renamed_canon_text_is_named(self):
        broken = _patch(self.migrate, "const String kMigrateStartPrefix = "
                        "'Начать перенос (';",
                        "const String kMigrateStartPrefix = "
                        "'Продолжить перенос (';")
        problems = mirror.disk_ops_problems(migrate_text=broken)
        self.assertTrue(any("kMigrateStartPrefix" in line for line in problems),
                        problems)

    def test_invented_disk_text_is_named(self):
        broken = self.repack + ("\nconst String kDiskInvented = "
                                "'новая подпись';\n")
        problems = mirror.disk_ops_problems(repack_text=broken)
        self.assertTrue(any("kDiskInvented" in line and "пары" in line
                            for line in problems), problems)

    def test_disk_scope_drift_is_named(self):
        broken = _patch(self.repack, "const String kRepackScope = 'sources';",
                        "const String kRepackScope = 'read';")
        problems = mirror.disk_ops_problems(repack_text=broken)
        self.assertTrue(any("SCOPE_OF" in line for line in problems), problems)

    def test_lost_target_is_named(self):
        broken = _patch(self.migrate, "await _send('migrate_stop', null);",
                        "await _send('migrate_pause', null);")
        problems = mirror.disk_ops_problems(migrate_text=broken)
        self.assertTrue(any("migrate_stop" in line for line in problems),
                        problems)

    def test_invented_request_key_is_named(self):
        broken = _patch(self.migrate,
                        "'target_storage_id': _target,",
                        "'storage_id': _target,")
        problems = mirror.disk_ops_problems(migrate_text=broken)
        self.assertTrue(any("target_storage_id" in line for line in problems),
                        problems)

    def test_invented_poll_field_is_named(self):
        broken = _patch(self.dedupe, "verify['broken_total']",
                        "verify['broken_count']")
        problems = mirror.disk_ops_problems(dedupe_text=broken)
        self.assertTrue(any("поля" in line and "broken_count" in line
                            for line in problems), problems)

    def test_start_before_gate_is_named(self):
        broken = _patch(self.dedupe,
                        "  Future<void> _startVerify() async {\n"
                        "    if (!_gate(kVerifyScope)) return;\n"
                        "    await _send('verify_start', _request());",
                        "  Future<void> _startVerify() async {\n"
                        "    await _send('verify_start', _request());")
        problems = mirror.disk_ops_problems(dedupe_text=broken)
        self.assertTrue(any("гейт" in line for line in problems), problems)

    def test_lost_confirm_guard_is_named(self):
        broken = _patch(self.migrate,
                        "    if (accepted != true) return;",
                        "    if (!mounted) return;")
        problems = mirror.disk_ops_problems(migrate_text=broken)
        self.assertTrue(any("не отличает отказ" in line for line in problems),
                        problems)

    def test_duplicated_backend_refusal_is_named(self):
        broken = self.dedupe + (
            "\nconst String kDiskDupRefusal = 'Проверка уже идёт';\n")
        problems = mirror.disk_ops_problems(dedupe_text=broken)
        self.assertTrue(any("дублирует отказ" in line for line in problems),
                        problems)

    def test_pending_promising_finish_is_named(self):
        broken = _patch(self.dedupe,
                        "const String kVerifyPendingState = 'проверка не "
                        "прочитана - состояние пусто до '\n    'ответа сервера "
                        "(poll поле verify)';",
                        "const String kVerifyPendingState = "
                        "'проверка завершена - битых нет';")
        problems = mirror.disk_ops_problems(dedupe_text=broken)
        self.assertTrue(any("kVerifyPendingState" in line for line in problems),
                        problems)

    def test_unread_groups_not_named_is_denied(self):
        broken = _patch(self.dedupe, "if (res['groups'] is! List) {",
                        "if (res['groups'] == null) {")
        problems = mirror.disk_ops_problems(dedupe_text=broken)
        self.assertTrue(any("groups" in line for line in problems), problems)

    def test_lost_library_embedding_is_named(self):
        broken = _patch(self.library, "import 'repack_dialog.dart';", "")
        problems = mirror.disk_ops_problems(library_text=broken)
        self.assertTrue(any("repack_dialog.dart" in line for line in problems),
                        problems)

    def test_no_selection_text_drift_is_named(self):
        broken = _patch(self.library,
                        "const String kDiskNoSelection = 'Сначала выберите "
                        "строки';",
                        "const String kDiskNoSelection = "
                        "'Сначала выберите файлы';")
        problems = mirror.disk_ops_problems(library_text=broken)
        self.assertTrue(any("kDiskNoSelection" in line for line in problems),
                        problems)


class PlatformTabsMirrorTest(unittest.TestCase):
    """Вкладки площадок и каталог площадки (W6, Ш1.7): канон ph*/cat*,
    platforms_list/site_catalog*, поля карточек и каналов, права целей и
    честные виды отказа. Непрочитанное названо, а не выдано пустым."""

    def setUp(self) -> None:
        self.platform = mirror.PLATFORM_FILE.read_text(encoding="utf-8")
        self.catalog = mirror.CATALOG_FILE.read_text(encoding="utf-8")
        self.tabs = mirror.TABS_FILE.read_text(encoding="utf-8")

    def test_platform_tabs_match_canon_and_sources(self):
        self.assertEqual(mirror.platform_problems(), [],
                         mirror.platform_problems())
        # Цели читаются из списков-констант (не пустых): сверка прав не
        # проходит вхолостую.
        self.assertTrue(mirror._dart_named_list(
            self.platform, "kPlatformReadTargets", "platform_tabs.dart"))
        self.assertTrue(mirror._dart_named_list(
            self.catalog, "kCatalogReadTargets", "catalog_view.dart"))
        self.assertEqual(
            set(mirror._dart_named_list(self.catalog, "kCatalogKinds",
                                       "catalog_view.dart")),
            mirror.catalog_backend_kinds(),
            "виды отказа Flutter != kinds бэкенда (app/catalog.py): "
            "отказ смазался бы в один")

    def test_platform_filter_drift_is_named(self):
        broken = _patch(self.platform,
                        "p.count > 0 && !p.hidden && (!p.adult || adultVisible)",
                        "!p.adult || true")
        problems = mirror.platform_problems(platform_text=broken)
        self.assertTrue(any("фильтр вкладок" in line for line in problems),
                        problems)

    def test_platform_page_limit_drift_is_named(self):
        broken = _patch(self.platform,
                        "const int kPlatformPageLimit = 100;",
                        "const int kPlatformPageLimit = 50;")
        problems = mirror.platform_problems(platform_text=broken)
        self.assertTrue(any("kPlatformPageLimit" in line for line in problems),
                        problems)

    def test_platform_scope_drift_is_named(self):
        broken = _patch(self.platform,
                        "const String kPlatformReadScope = 'read';",
                        "const String kPlatformReadScope = 'queue';")
        problems = mirror.platform_problems(platform_text=broken)
        self.assertTrue(any("SCOPE_OF" in line for line in problems), problems)

    def test_catalog_kind_smear_is_named(self):
        broken = _patch(self.catalog, "  kCatalogKindBlocked,\n", "")
        problems = mirror.platform_problems(catalog_text=broken)
        self.assertTrue(any("виды бэкенда" in line for line in problems),
                        problems)

    def test_catalog_blocked_hint_lost_is_named(self):
        broken = _patch(self.catalog, "if (_kind == kCatalogKindBlocked)",
                        "if (false)")
        problems = mirror.platform_problems(catalog_text=broken)
        self.assertTrue(any("blocked" in line for line in problems), problems)

    def test_catalog_retry_on_unsupported_is_named(self):
        broken = _patch(self.catalog,
                        "if (_kind != kCatalogKindUnsupported)",
                        "if (true)")
        problems = mirror.platform_problems(catalog_text=broken)
        self.assertTrue(any("unsupported" in line for line in problems),
                        problems)

    def test_catalog_invented_item_field_is_named(self):
        broken = _patch(self.catalog, "item['views']", "item['viewers']")
        problems = mirror.platform_problems(catalog_text=broken)
        self.assertTrue(any("viewers" in line for line in problems), problems)

    def test_catalog_invented_progress_field_is_named(self):
        broken = _patch(self.catalog, "progress['cards']",
                        "progress['card_count']")
        problems = mirror.platform_problems(catalog_text=broken)
        self.assertTrue(any("card_count" in line for line in problems),
                        problems)

    def test_catalog_unread_pretending_empty_is_named(self):
        broken = _patch(
            self.catalog,
            "const String kCatalogStatusPending =\n"
            "    'ход каталога не прочитан - жду ответ сервера (site_catalog_status)';",
            "const String kCatalogStatusPending =\n"
            "    'Карточек на этой странице нет';")
        problems = mirror.platform_problems(catalog_text=broken)
        self.assertTrue(any("kCatalogStatusPending" in line for line in problems),
                        problems)

    def test_platform_tabs_embed_lost_is_named(self):
        broken = _patch(self.tabs, "PlatformTabsBar(", "SizedBox(")
        problems = mirror.platform_problems(tabs_text=broken)
        self.assertTrue(any("вкладки площадок" in line for line in problems),
                        problems)

    def test_adult_platform_bypass_is_named(self):
        broken = _patch(self.tabs, "if (platform.adult) {", "if (false) {")
        problems = mirror.platform_problems(tabs_text=broken)
        self.assertTrue(any("гейт 18+" in line for line in problems), problems)


class LibraryParityMirrorTest(unittest.TestCase):
    """Фильтры библиотеки, счётчики шапки и бейдж очереди (W6, паритет-1):
    канон toolbar/ensureRange/renderStats, поля repo.stats и непрочитанное."""

    def setUp(self) -> None:
        self.tabs = mirror.TABS_FILE.read_text(encoding="utf-8")

    # -- фильтры библиотеки, шапка и бейдж очереди (W6, паритет-1) -----------

    def _library(self) -> str:
        return (mirror.LIB / "library_view.dart").read_text(encoding="utf-8")

    def test_library_parity_matches_canon(self):
        """Поиск, фильтры, чипсы тегов и счётчики шапки сверены с каноном."""
        self.assertEqual(mirror.library_parity_problems(),
                         [], mirror.library_parity_problems())
        js = (SRC / "ui_src" / "app.js").read_text(encoding="utf-8")
        self.assertEqual(mirror.js_library_search_debounce(js), 260,
                         "источник задержки поиска #search не назван в app.js")
        self.assertIn("const int kSearchDebounceMs = 260;", self._library(),
                      "поиск библиотеки не повторяет debounce канона")

    def test_search_debounce_drift_is_named(self):
        broken = _patch(self._library(),
                        "const int kSearchDebounceMs = 260;",
                        "const int kSearchDebounceMs = 300;")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("kSearchDebounceMs" in line for line in problems),
                        problems)

    def test_query_lost_in_load_more_is_named(self):
        broken = _patch(
            self._library(),
            "        'exclude_adult': true,\n        ..._filterArgs(),\n"
            "        'offset': offset, 'limit': kPageLimit, 'order': _orderArg(),",
            "        'exclude_adult': true,\n"
            "        'offset': offset, 'limit': kPageLimit, 'order': _orderArg(),")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("_loadMore" in line and "фильтр" in line
                            for line in problems), problems)

    def test_exclude_adult_lost_is_named(self):
        broken = self._library().replace("'exclude_adult': true",
                                         "'exclude_adult': false")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("exclude_adult" in line for line in problems),
                        problems)

    def test_rating_option_drift_is_named(self):
        broken = _patch(self._library(), "'3': 'рейтинг ≥ 3',",
                        "'3': 'рейтинг ≥ 2',")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("рейтинг" in line for line in problems), problems)

    def test_tag_limit_drift_is_named(self):
        broken = _patch(self._library(), "'limit': kTagsPopularLimit",
                        "'limit': 10")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("_loadTags" in line or "лимит" in line
                            for line in problems), problems)

    def test_stat_label_renamed_is_named(self):
        broken = _patch(self._library(),
                        "(label: 'Каналов', key: 'channels')",
                        "(label: 'Каналы', key: 'channels')")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("подписи шапки" in line for line in problems),
                        problems)

    def test_stat_invented_key_is_named(self):
        broken = _patch(self._library(), "key: 'bytes'", "key: 'size'")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("size" in line for line in problems), problems)

    def test_stats_unread_pretending_empty_is_named(self):
        broken = _patch(
            self._library(),
            "const String kStatsUnread =\n"
            "    'счётчики не прочитаны - жду ответ сервера (poll поле stats)';",
            "const String kStatsUnread = 'нет данных';")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("kStatsUnread" in line for line in problems),
                        problems)

    def test_queue_badge_shown_at_zero_is_named(self):
        broken = _patch(self.tabs, "queued <= 0", "queued < 0")
        problems = mirror.library_parity_problems(tabs_text=broken)
        self.assertTrue(any("бейдж" in line for line in problems), problems)

    def test_group_separator_lost_is_named(self):
        broken = _patch(self._library(),
                        "const String kGroupSeparator = '\\u00A0';",
                        "const String kGroupSeparator = ' ';")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("разделитель" in line or "kGroupSeparator" in line
                            for line in problems), problems)

    # -- переработка библиотеки (S2+S3 UX-аудита) ---------------------------

    def test_library_filter_row_without_search_is_named(self):
        """Поиск спрятан из строки фильтров - он обязан быть видим всегда."""
        broken = _patch(self._library(), "'library-search'",
                        "'library-search-box'")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("_filterRow" in line for line in problems), problems)

    def test_library_filter_panel_left_open_is_named(self):
        broken = _patch(self._library(),
                        "if (_filtersOpen) _filterPanel(context),",
                        "_filterPanel(context),")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("_filtersOpen" in line for line in problems),
                        problems)

    def test_library_active_filter_chip_lost_is_named(self):
        broken = _patch(
            self._library(),
            "if (_tag.isNotEmpty) ('${_L10n.libraryViewFilterChipTag}$_tag', () => _pickTag('')),",
            "")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("kFilterChipTag" in line or "чипсом" in line
                            for line in problems), problems)

    def test_library_reset_without_search_is_named(self):
        broken = _patch(self._library(), "      _searchText.text = '';\n", "")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("_resetFilters" in line and "поиск" in line
                            for line in problems), problems)

    def test_library_footer_stat_lost_is_named(self):
        broken = _patch(
            self._library(),
            "const List<String> kFooterStatKeys = <String>['total', 'queued', 'bytes'];",
            "const List<String> kFooterStatKeys = <String>['total'];")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("подвала" in line for line in problems), problems)

    def test_library_status_source_lost_is_named(self):
        broken = _patch(
            self._library(),
            "      if (_statsError != null)\n"
            "        (source: 'счётчики', text: _statsError!, "
            "level: _StatusLevel.warning),\n",
            "")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("_statsError" in line for line in problems),
                        problems)

    def test_library_status_placeholder_returned_is_named(self):
        broken = self._library() + "\nconst String kJournalEmpty = 'журнал пуст';\n"
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("журнал пуст" in line for line in problems),
                        problems)

    def test_library_empty_pool_without_add_is_named(self):
        broken = _patch(
            self._library(),
            "key: const Key('empty-pool-add'),\n                onPressed: _openAdd,",
            "key: const Key('empty-pool-add'),\n                onPressed: () {},")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("пустой пул" in line for line in problems), problems)

    def test_library_unread_rows_claimed_empty_is_named(self):
        broken = _patch(self._library(),
                        "        _rowsRead = res[kRowsKey] is List;\n", "")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("_loadFirst" in line for line in problems), problems)

    # -- переработка библиотеки (M1 UX-аудита) ------------------------------

    def test_library_narrow_width_drift_is_named(self):
        """Порог рейла не равен канонному max-width - дерево переключается рано."""
        broken = _patch(self._library(),
                        "const double kLibraryNarrowWidth = 900;",
                        "const double kLibraryNarrowWidth = 800;")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("kLibraryNarrowWidth" in line for line in problems),
                        problems)

    def test_library_toolbar_menu_target_lost_is_named(self):
        broken = _patch(self._library(),
                        "child: Text(_L10n.dedupeDialogDedupeToolbarLabel),",
                        "child: const Text('x'),")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("_toolbar" in line for line in problems), problems)

    def test_library_breadcrumb_folder_lost_is_named(self):
        broken = _patch(self._library(), "_L10n.libraryViewCrumbFolderOpen",
                        "_L10n.tabLibrary")
        problems = mirror.library_parity_problems(view_text=broken)
        self.assertTrue(any("_breadcrumb" in line for line in problems),
                        problems)


class GroupMirrorTest(unittest.TestCase):
    """Группировка музыкальной медиатеки (L1.1, упрощённо): метки строки -
    те же ключи, что app/repo.py AUDIO_TAG_KEYS; отсутствие метки названо,
    объём честен («показано X из Y»), сериалы не группируются."""

    def setUp(self) -> None:
        self.group = mirror.GROUP_FILE.read_text(encoding="utf-8")
        self.view = mirror.LIBRARY_FILE.read_text(encoding="utf-8")

    def test_grouping_matches_server_and_honest_label(self):
        self.assertEqual(mirror.group_problems(), [], mirror.group_problems())
        self.assertEqual(
            mirror.dart_string_list(self.group, "kGroupTagKeys",
                                    "group_headers.dart"),
            mirror.repo_audio_tag_keys(),
            "ключи группировки != AUDIO_TAG_KEYS app/repo.py")
        self.assertNotIn("season", self.group,
                         "сериалы решением человека не группируются")
        self.assertNotIn("episode", self.group,
                         "сериалы решением человека не группируются")

    def test_invented_tag_field_is_named(self):
        broken = _patch(self.group, "groupTagOf(row['artist'])",
                        "groupTagOf(row['genre'])")
        problems = mirror.group_problems(group_text=broken)
        self.assertTrue(any("genre" in line for line in problems), problems)

    def test_lost_row_tag_is_named(self):
        repo_text = mirror.REPO.read_text(encoding="utf-8")
        broken = _patch(repo_text, 'row["artist"] = tags.get("artist")',
                        'row["artist"] = None')
        problems = mirror.group_problems(repo_src=broken)
        self.assertTrue(any("artist" in line for line in problems), problems)

    def test_dishonest_volume_label_is_named(self):
        broken = _patch(self.group, "${_L10n.groupHeadersLoadedPrefix}$shown",
                        "${_L10n.groupHeadersLoadedPrefix}$total")
        problems = mirror.group_problems(group_text=broken)
        self.assertTrue(any("groupLoadedLabel" in line for line in problems),
                        problems)

    def test_group_toggle_lost_is_named(self):
        broken = _patch(self.view, "'group-toggle'", "'group-switch'")
        problems = mirror.group_problems(view_text=broken)
        self.assertTrue(any("переключател" in line for line in problems),
                        problems)

    def test_group_header_action_lost_is_named(self):
        """Пункт «выбрать группу» с другой подписью: меню теряет действие."""
        broken = _patch(self.group,
                        "kGroupSelectLabel = 'выбрать группу'",
                        "kGroupSelectLabel = 'выбрать'")
        problems = mirror.group_problems(group_text=broken)
        self.assertTrue(any("kGroupSelectLabel" in line for line in problems),
                        problems)

    def test_group_menu_action_not_wired_is_named(self):
        broken = _patch(self.group,
                        "if (action == MusicGroupAction.select) {",
                        "if (action == MusicGroupAction.collect) {")
        problems = mirror.group_problems(group_text=broken)
        self.assertTrue(any("выбрать группу" in line for line in problems),
                        problems)

    def test_partial_group_mark_lost_is_named(self):
        """Недогруженная группа без «N+» выдавала бы загруженное за полное."""
        broken = _patch(
            self.group,
            "'${partial ? kGroupPartialPrefix : ''}${pluralTracks(count)}'",
            "pluralTracks(count)")
        problems = mirror.group_problems(group_text=broken)
        self.assertTrue(any("неполное число" in line for line in problems),
                        problems)

    def test_group_collect_without_server_resolution_is_named(self):
        """Группа ушла явным списком вместо add_group - окно угадало состав."""
        broken = _patch(self.view,
                        "'add_group': MusicGroupRef(level, artist, album).toJson(),",
                        "'add': <int>[],")
        problems = mirror.group_problems(view_text=broken)
        self.assertTrue(any("сырыми метками" in line for line in problems),
                        problems)

    def test_group_collect_without_adult_gate_is_named(self):
        broken = _patch(
            self.view,
            "        'scope': _scope,\n"
            "        'exclude_adult': true,\n"
            "        ..._filterArgs(),",
            "        'scope': _scope,\n"
            "        ..._filterArgs(),")
        problems = mirror.group_problems(view_text=broken)
        self.assertTrue(any("18+" in line for line in problems), problems)

    def test_group_server_resolution_lost_is_named(self):
        api = mirror.GROUP_API.read_text(encoding="utf-8")
        broken = _patch(api, 'group = request.get("add_group")',
                        'group = request.get("group")')
        problems = mirror.group_problems(api_src=broken)
        self.assertTrue(any("add_group" in line for line in problems), problems)

    def test_group_adult_gate_in_repo_lost_is_named(self):
        repo_text = mirror.REPO.read_text(encoding="utf-8")
        broken = _patch(repo_text, 'list_kwargs["exclude_adult"] = True',
                        'list_kwargs["exclude_adult"] = False')
        problems = mirror.group_problems(repo_src=broken)
        self.assertTrue(any("18+" in line for line in problems), problems)

    def test_group_paging_lost_is_named(self):
        """Без листания группа шире страницы осталась бы неполной."""
        repo_text = mirror.REPO.read_text(encoding="utf-8")
        broken = _patch(repo_text, "offset += len(rows)", "offset += size")
        problems = mirror.group_problems(repo_src=broken)
        self.assertTrue(any("не листаются" in line for line in problems),
                        problems)


class PeopleMirrorTest(unittest.TestCase):
    """Экран «Люди» и карточка человека (L2.4): тексты - словарь или
    названные клиентские строки, права целей - SCOPE_OF, тела запросов - поля
    app/api/faces.py, гейт 18+ держится на adult_ok, вход - из карточки лиц,
    фильтр библиотеки шлёт person_ids/person_mode."""

    def setUp(self) -> None:
        self.people = mirror.PEOPLE_FILE.read_text(encoding="utf-8")
        self.person = mirror.PERSON_FILE.read_text(encoding="utf-8")
        self.faces = mirror.FACES_CARD_FILE.read_text(encoding="utf-8")
        self.library = mirror.LIBRARY_FILE.read_text(encoding="utf-8")

    def test_people_screens_match_backend(self):
        self.assertEqual(mirror.people_problems(), [], mirror.people_problems())
        for name, key in mirror.PEOPLE_TEXT_KEYS.items():
            self.assertEqual(
                mirror.dart_text_constant(self.people, name, "people_view.dart"),
                i18n.t(key, "ru"), f"{name} != i18n {key}")
        for target, scope_name in mirror.PEOPLE_TARGETS.items():
            self.assertEqual(
                scopes.scope_for(target),
                mirror.dart_text_constant(self.people, scope_name,
                                          "people_view.dart"),
                f"цель {target} имеет другое право, чем подписано в Dart")

    def test_new_people_files_are_policed(self):
        for name in ("faces_card.dart", "people_view.dart",
                     "person_detail.dart"):
            self.assertIn(name, mirror.PRODUCTION_FILES,
                          f"{name} не под сверкой литералов")

    def test_invented_people_text_is_named(self):
        broken = self.people + "\nconst String kPeopleMagic = 'магия';\n"
        problems = mirror.people_problems(broken)
        self.assertTrue(any("kPeopleMagic" in line for line in problems),
                        f"выдуманный текст не назван: {problems}")

    def test_people_text_drift_is_named(self):
        broken = _patch(self.people,
                        "Мне есть 18 лет - подтверждаю",
                        "18+ подтверждено")
        problems = mirror.people_problems(broken)
        self.assertTrue(any("kPeopleAdultDialogCheck" in line
                            for line in problems), problems)

    def test_people_scope_drift_is_named(self):
        broken = _patch(self.people,
                        "const String kPeopleMarkScope = 'mark';",
                        "const String kPeopleMarkScope = 'read';")
        problems = mirror.people_problems(broken)
        self.assertTrue(any("face_assign" in line for line in problems), problems)

    def test_lost_people_target_is_named(self):
        broken = _patch(self.person, "'person_delete'", "'person_remove'")
        problems = mirror.people_problems(person_text=broken)
        self.assertTrue(any("person_delete" in line for line in problems), problems)

    def test_face_assign_body_drift_is_named(self):
        broken = _patch(self.person, "'face_id': faceId", "'id': faceId")
        problems = mirror.people_problems(person_text=broken)
        self.assertTrue(any("face_assign" in line for line in problems), problems)

    def test_adult_cover_gate_removed_is_named(self):
        """Взрослый без adult_ok не показывает кропа - бэкенд всё равно откажет."""
        broken = _patch(self.people,
                        "if (!_coverAllowed(person)) continue;",
                        "if (false) continue;")
        problems = mirror.people_problems(broken)
        self.assertTrue(any("кроп взрослого" in line for line in problems),
                        problems)

    def test_adult_person_not_hidden_is_named(self):
        broken = _patch(self.people,
                        "if (!_coverAllowed(person)) return false;",
                        "if (false) return false;")
        problems = mirror.people_problems(broken)
        self.assertTrue(any("не скрыт" in line for line in problems), problems)

    def test_detail_cover_placeholder_lost_is_named(self):
        broken = _patch(self.person,
                        "if (!_coverAllowed) return _placeholder(context);",
                        "")
        problems = mirror.people_problems(person_text=broken)
        self.assertTrue(any("заглушкой" in line for line in problems), problems)

    def test_delete_confirm_without_count_is_named(self):
        broken = _patch(self.person,
                        r"'$count${_L10n.personDetailDeleteTail}'",
                        "_L10n.personDetailDeleteTail")
        problems = mirror.people_problems(person_text=broken)
        self.assertTrue(any("N лиц" in line for line in problems), problems)

    def test_delete_apply_without_check_is_named(self):
        broken = _patch(
            self.person,
            "onPressed:\n                  checked ? () => Navigator.of(dialogContext).pop(true) : null,",
            "onPressed: () => Navigator.of(dialogContext).pop(true),")
        problems = mirror.people_problems(person_text=broken)
        self.assertTrue(any("disabled" in line for line in problems), problems)

    def test_people_entry_lost_is_named(self):
        broken = _patch(self.faces, "import 'people_view.dart';\n", "")
        problems = mirror.people_problems(faces_text=broken)
        self.assertTrue(any("вход в «Люди»" in line for line in problems), problems)

    def test_library_person_filter_lost_is_named(self):
        broken = _patch(self.library, "'person_ids': _personIds,", "")
        problems = mirror.people_problems(library_text=broken)
        self.assertTrue(any("person_ids" in line for line in problems), problems)


class ShortcutsMirrorTest(unittest.TestCase):
    """Командный слой окна (L2 UX, DESIGN-UI §5.3): таблица привязок - один
    источник обработчика и шпаргалки, глобальные клавиши документа в ней,
    текстовое поле не перехватывает команды кроме Esc, библиотека ведёт
    команды теми же целями, что кнопки, а F5 при идущей работе спрашивает
    подтверждение."""

    def setUp(self) -> None:
        self.shortcuts = mirror.SHORTCUT_FILE.read_text(encoding="utf-8")
        self.library = mirror.LIBRARY_FILE.read_text(encoding="utf-8")
        self.app = mirror.APP_FILE.read_text(encoding="utf-8")

    def _problems(self, shortcuts: str | None = None,
                  library: str | None = None,
                  app: str | None = None) -> list[str]:
        return mirror.shortcut_problems(shortcuts_text=shortcuts,
                                        library_text=library, app_text=app)

    def test_command_layer_matches_design_and_wiring(self):
        self.assertEqual(mirror.shortcut_problems(), [],
                         mirror.shortcut_problems())

    def test_design_global_keys_are_really_bound(self):
        """Строка «global» §5.3 читается и каждая клавиша привязана во Flutter."""
        doc = (SRC / "docs" / "DESIGN-UI.md").read_text(encoding="utf-8")
        keys = mirror.design_global_keys(doc)
        self.assertEqual(keys, ["Esc", "Ctrl+F", "Ctrl+."],
                         "канон §5.3 изменился - сверка клавиатуры устарела")
        bindings = mirror.dart_shortcut_bindings(self.shortcuts)
        labels = {(label, control) for _c, _k, control, label in bindings}
        for documented in keys:
            control = documented.startswith("Ctrl+")
            label = documented[len("Ctrl+"):] if control else documented
            self.assertIn((label, control), labels,
                          f"{documented} из §5.3 не привязан во Flutter")

    def test_dropped_binding_is_named(self):
        broken = _patch(self.shortcuts,
                        "  ShortcutBinding(AppCommand.reindex, "
                        "LogicalKeyboardKey.f5, label: 'F5'),\n", "")
        problems = self._problems(shortcuts=broken)
        self.assertTrue(any("reindex" in line for line in problems), problems)

    def test_swapped_key_is_named(self):
        broken = _patch(
            self.shortcuts,
            "ShortcutBinding(AppCommand.focusList, LogicalKeyboardKey.keyL,\n"
            "      control: true, label: 'L')",
            "ShortcutBinding(AppCommand.focusList, LogicalKeyboardKey.keyK,\n"
            "      control: true, label: 'K')")
        problems = self._problems(shortcuts=broken)
        self.assertTrue(any("focusList" in line for line in problems), problems)

    def test_lost_ctrl_modifier_is_named(self):
        broken = _patch(self.shortcuts,
                        "LogicalKeyboardKey.keyF,\n      control: true",
                        "LogicalKeyboardKey.keyF,\n      control: false")
        problems = self._problems(shortcuts=broken)
        self.assertTrue(any("focusSearch" in line for line in problems), problems)

    def test_hand_copied_help_list_is_named(self):
        broken = _patch(
            self.shortcuts,
            "        for (final ShortcutBinding binding in kShortcutBindings)\n"
            "          _ShortcutRow(binding: binding),",
            "        const _ShortcutRow(binding: ShortcutBinding(\n"
            "            AppCommand.help, LogicalKeyboardKey.question,\n"
            "            label: '?')),")
        problems = self._problems(shortcuts=broken)
        self.assertTrue(any("showShortcutHelp" in line for line in problems),
                        problems)

    def test_help_without_dialog_mechanism_is_named(self):
        broken = _patch(self.shortcuts, "exitName: 'close',",
                        "exitName: 'help-exit',")
        problems = self._problems(shortcuts=broken)
        self.assertTrue(any("showShortcutHelp" in line for line in problems),
                        problems)

    def test_text_field_suppression_lost_is_named(self):
        broken = _patch(
            self.shortcuts,
            "    if (command != AppCommand.escape && focusInTextField()) {\n"
            "      return KeyEventResult.ignored;\n"
            "    }\n", "")
        problems = self._problems(shortcuts=broken)
        self.assertTrue(any("_onKey" in line for line in problems), problems)

    def test_escape_without_reset_is_named(self):
        broken = _patch(
            self.library,
            "    if (_searchText.text.isNotEmpty || _filtersActive) {\n"
            "      _resetFilters();\n"
            "      return true;\n"
            "    }\n", "")
        problems = self._problems(library=broken)
        self.assertTrue(any("_escape" in line for line in problems), problems)

    def test_reindex_without_confirmation_is_named(self):
        broken = _patch(
            self.library,
            "    if (_scanRunning || queued > 0) {\n"
            "      final bool? go = await _confirmReindex(queued: queued);\n"
            "      if (go != true || !mounted) return;\n"
            "    }\n", "")
        problems = self._problems(library=broken)
        self.assertTrue(any("_reindex" in line for line in problems), problems)

    def test_reindex_not_using_the_button_target_is_named(self):
        broken = _patch(self.library,
                        "    await _startScan();\n  }\n\n  /// Подтверждение F5",
                        "  }\n\n  /// Подтверждение F5")
        problems = self._problems(library=broken)
        self.assertTrue(any("F5" in line or "цели" in line for line in problems),
                        problems)

    def test_search_focus_wiring_lost_is_named(self):
        broken = _patch(self.library,
                        "              controller: _searchText,\n"
                        "              focusNode: _searchNode,\n",
                        "              controller: _searchText,\n")
        problems = self._problems(library=broken)
        self.assertTrue(any("поиска" in line for line in problems), problems)

    def test_help_not_reaching_the_shell_is_named(self):
        broken = _patch(self.app,
                        "    unawaited(showShortcutHelp(dialogContext));\n", "")
        problems = self._problems(app=broken)
        self.assertTrue(any("_globalCommand" in line for line in problems),
                        problems)

    def test_command_description_lost_is_named(self):
        broken = _patch(self.shortcuts,
                        "  AppCommand.focusList: 'Фокус на список',\n", "")
        problems = self._problems(shortcuts=broken)
        self.assertTrue(any("подписи" in line for line in problems), problems)
class StashroomMirrorTest(unittest.TestCase):
    """Клиент Stashroom (W3d): право чтения - из SCOPES, профиль - %APPDATA%\\
    Stashroom (не профиль сервера), привязка - POST /pair, секреты не
    печатаются. Каждое расхождение называется текстом."""

    def setUp(self) -> None:
        self.connect = mirror.STASHROOM_FILE.read_text(encoding="utf-8")

    def test_stashroom_client_matches_backend(self):
        self.assertEqual(mirror.stashroom_problems(), [],
                         mirror.stashroom_problems())

    def test_missing_client_is_named(self):
        with mock.patch.object(mirror, "STASHROOM_FILE",
                               SRC / "ui_flutter" / "lib" / "нет.dart"):
            problems = mirror.stashroom_problems()
        self.assertTrue(any("не построен" in line for line in problems),
                        problems)

    def test_read_scope_drift_is_named(self):
        broken = _patch(self.connect,
                        "const String kStashroomReadScope = 'read';",
                        "const String kStashroomReadScope = 'watch';")
        problems = mirror.stashroom_problems(broken)
        self.assertTrue(any("право чтения Stashroom" in line
                            for line in problems), problems)

    def test_profile_drift_to_server_dir_is_named(self):
        broken = _patch(self.connect, "env['APPDATA']",
                        "env['LOCALAPPDATA']")
        problems = mirror.stashroom_problems(broken)
        self.assertTrue(any("APPDATA" in line for line in problems), problems)
        self.assertTrue(any("профиль сервера" in line for line in problems),
                        problems)

    def test_pair_lost_is_named(self):
        broken = _patch(self.connect, "await facade.pair(code)",
                        "await facade.call('poll')")
        problems = mirror.stashroom_problems(broken)
        self.assertTrue(any("POST /pair" in line for line in problems),
                        problems)

    def test_secret_in_to_string_is_named(self):
        broken = _patch(
            self.connect,
            "String toString() => 'StashroomSession(${endpoint.authority})';",
            "String toString() => 'StashroomSession(${endpoint.authority}, "
            "$token)';")
        problems = mirror.stashroom_problems(broken)
        self.assertTrue(any("SEC-3" in line for line in problems), problems)


class StripCommentsTest(unittest.TestCase):
    """Снятие комментариев для текстовых сверок: код без пояснений, но
    строковые литералы целиком - прежний regex резал строку на `//` внутри
    литерала и не снимал `/* */`."""

    def test_line_comment_is_removed(self):
        self.assertEqual(mirror._strip_comments("a // b\nc"), "a \nc")

    def test_block_comment_is_removed(self):
        self.assertEqual(mirror._strip_comments("a /* b\nc */ d"), "a  d")

    def test_nested_block_comment_is_removed(self):
        """Dart вкладывает блочные комментарии: внешний закрывается вторым `*/`."""
        text = "a /* x /* y */ z */ b // c\n"
        self.assertEqual(mirror._strip_comments(text), "a  b \n")

    def test_comment_markers_inside_strings_are_kept(self):
        for literal in ("'https://example.org/a'", "'a /* b */ c'",
                        '"// not a comment"', "'''// x\n/* y */'''"):
            self.assertEqual(mirror._strip_comments(literal), literal,
                             f"строковый литерал {literal!r} принят за комментарий")

    def test_escaped_quote_does_not_end_the_string(self):
        text = r"var a = 'it\'s // here'; var b = 1; // tail"
        self.assertEqual(mirror._strip_comments(text),
                         r"var a = 'it\'s // here'; var b = 1; ")

    def test_raw_string_keeps_backslash(self):
        text = "var p = r'D:\\Видео\\'; // tail"
        self.assertEqual(mirror._strip_comments(text),
                         "var p = r'D:\\Видео\\'; ")

    def test_string_after_comment_is_kept(self):
        text = "// 'выдуманный отказ'\nconst String kReal = 'настоящий';"
        self.assertEqual(mirror._strip_comments(text),
                         "\nconst String kReal = 'настоящий';",
                         "код после комментария пострадал")


if __name__ == "__main__":
    unittest.main(verbosity=2)
