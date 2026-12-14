r"""Mirror-страж токенов темы: Dart-ассет сверяется с реестром и с CSS.

    python tools/check_flutter_mirror.py           # сверка, отказ называет причину
    python tools/check_flutter_mirror.py --check   # тот же ответ для CI-строки

GitHub-раннер Flutter не гоняет (docs/FLUTTER-TRANSITION.md §6: UI-тесты и
Impeller меряются на машине человека), поэтому расхождение двух клиентов
сверяется текстом ассета без тулчейна: ui_flutter/lib/theme_tokens.dart
парсится как текст и сравнивается с app/themes.py (роли, подписи, флаги dark,
пары контраста, границы шрифта, формула строки) и с ui_src/app.css (:root -
метрики DESIGN-UI §2). С волной W2 сюда легли и экраны: форма ответа списка
(`rows`/`total` из app/repo.py), `PAGE`/`POLL_MS` из ui_src/app.js, карта
статусов против `.status[data-s=...]`, сортируемые колонки против `LIST_COLS`
и `ORDER_COLS`, гейты и sort_col/sort_dir против схемы настроек и табы против
`TAB_RU`. На шаге карточки видео (W2, шаг 3) сверяются подписи kv против
`add(...)` в `openDetail`, списки статусов по действиям против guard-ов
канона, построенные действия против `data-detail` и прав из
`app/http/scopes.py` (SCOPE_OF), не построенные подписи и действия обязаны
называть волну или «нативная цель», поля карточки читаются только из
`repo.video_detail`, метки аудио - из `app/audio.py`, тексты отказа - из
`app/i18n.py`, а `GET /whoami` и `GET /watch/<id>` - против ui_src/app.js и
app/http/server.py. На шаге грида и группы (W2, шаг 4) сверяются ячейки
`rowHtml` против полного `LIST_COLS` (ключ, подпись, гейт, ширины wide/narrow
и breakpoint `max-width: 900px`), единицы `humanSize`, плюрализация
`plural`, aria-подписи чекбоксов, цели `sel-bar` из ui_src/index.html
(порядок и `data-need`; не построенные цели обязаны называть волну), канонные
тексты диалогов и сводок (`openMark`/`openBulk`/`bulkApply`/`runCollect`/
`bulkRemoveRows`), ключи проводок `bulk_*` и `save_fields` против
`request.get(...)` в app/gui.py и whitelist `repo.save_fields`, чтение
`adult_confirm` из отказа `_bulk_adult` (текст сервера не дублируется в
клиенте), механизм диалога §3.8 (`dialogExit`/`dialogEnter`: выход
`-decline`/`-close`, Enter на выход, Escape, disabled пропускаются) и
потребление новых токенов: барьеры диалогов (не менее четырёх) читают
`veilColor`. На шаге плиток (W2, шаг 4б) сверяются числа `TILE` против
    app.js:28-32, лимиты батча и кэша обложек и коалесинг против
    app.js:33-34, 3020-3042 и `THUMB_BATCH_LIMIT` бэка, формула `tileCols`
    против app.js:2967-2972, 44 px play-кнопки и 16/9 обложки против
    app.css:670-691, подписи плитки и ряда вида против `tileHtml` и
    index.html:109-124, ключи и `choices` `view_mode`/`tile_size` против
    схемы настроек и guard записи «только при изменении», проводка
    `get_thumbs` (`ids`/`thumbs`, право `read` из scopes, `has_thumb` из
    app/repo.py, LRU-кэш и снимание ids до вызова) против app.js и бэка,
    типы `THUMB_MIME` и тексты отказов бэка (не дублируются в клиенте),
    скрытие шапки и ряда размера (`hidden` из `applyViewState`) и
    потребление `--scrim`/`--on-scrim`/`--surface-2` плиткой. Плюс проверка,
    что production-код Flutter не держит
литералов: ни hex-цвета вне токенов, ни размера или длительности числом -
имена ролей читаются из реестра, барьер диалога читает --veil темы, кольцо
строки - --focus-ring.

На шаге W6 (операции с диском, `repack_dialog.dart`, `migrate_dialog.dart`,
`dedupe_dialog.dart`) сверяются подписи переупаковки, переноса, сверки и
дубликатов со строками app.js/index.html, цели и права - со SCOPE_OF,
формы тел - с app/api/transfer.py, verify.py, storage.py и app/gui.py,
поля хода - со снимками poll gui.py:205-223, разрушительные шаги - через
подтверждение §3.8 (имя+N, галка, вход на отказ), непрочитанное названо
источником, отказы бэкенда не дублируются текстом клиента.

Вкладки площадок и каталог площадки (W6, Ш1.7, `platform_tabs.dart`,
`catalog_view.dart`) сверяются с каноном ph*/cat* (ui_src/app.js:5884-6692,
ui_src/index.html:364-482): фильтр вкладок - с renderPlatformTabs (контент,
не скрыта, взрослая только при 18+ и флаге), страница и лимит чипсов - с
phLoad/phTags, сортировки - с селектами index.html, режимы и подписи
каталога - с catCaption, виды отказа - с CatalogError (blocked/empty/
unsupported) и отменой API (cancelled; неизвестный вид печатается, а не
смазывается в empty), поля карточек - с app/catalog.py:_normalize, каналов -
с repo.channels_recent, строк площадки - с repo.list_videos, progress - с
_cat_progress, цели и права - со SCOPE_OF (чтение read, add_start queue),
непрочитанное обязано называть источник и не обещать пустоту.

Это тот же приём, что tests/test_ui_settings_mirror.py для браузерного клиента:
значение берётся из одного источника, а второй сверяется с ним, иначе два
клиента на одном бэкенде расходятся незаметно для глаза.

Командный слой окна (L2 UX, `shortcuts.dart`) сверяется с клавиатурной
таблицей DESIGN-UI §5.3: строка «global» документа (`Esc`, `Ctrl+F`, `Ctrl+.`)
обязана быть в таблице привязок Dart, каждая команда - иметь свою привязку и
подпись шпаргалки, шпаргалка строится из той же таблицы и закрывается
механизмом §3.8, в текстовом поле команды не перехватываются (кроме Esc), а
библиотека ведёт команды теми же целями, что кнопки (переиндексация с
подтверждением при идущем скане/очереди).
"""

from __future__ import annotations

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import i18n, library_filters, settings as settings_module, settings_schema, themes
  # noqa: E402 - путь добавлен выше
from app.http import scopes  # noqa: E402 - путь добавлен выше
import build_flutter_l10n as l10n_gen  # noqa: E402 - путь добавлен выше
import build_flutter_theme as gen  # noqa: E402 - путь добавлен выше

TOKENS = ROOT / "ui_flutter" / "lib" / "theme_tokens.dart"
LIB = ROOT / "ui_flutter" / "lib"
CSS = ROOT / "ui_src" / "app.css"
JS = ROOT / "ui_src" / "app.js"
HTML = ROOT / "ui_src" / "index.html"
REPO = ROOT / "app" / "repo.py"
GUI = ROOT / "app" / "gui.py"
# Домен каталогов участников: Api наследует MeshCatalogMixin, формы тел
# catalog_* читаются здесь (app/gui.py держит только обёртки super()).
MESH_CATALOG = ROOT / "app" / "api" / "mesh_catalog.py"
AUDIO = ROOT / "app" / "audio.py"
SERVER = ROOT / "app" / "http" / "server.py"
MEDIA = ROOT / "app" / "http" / "media.py"
DB = ROOT / "app" / "db.py"

# Production-код Flutter: обязан читать токены, а не писать литералы.
# main.dart и spike-файлы здесь нет намеренно: стенд W0 держит фиксированную
# геометрию списка (высота ряда 44 px), и его числа описаны в
# docs/FLUTTER-TRANSITION.md §9 - это мерка, а не дизайн-токен.
# Шаг 4 добавил ячейки грида, панель целей и диалог-механизм: они тоже
# production-код (ширины колонок - канонные px из LIST_COLS, не числа из
# головы; тексты - канонные строки app.js/index.html, не выдуманные). Шаг 4б
# добавил плитки и ряд вида (tiles.dart): его числа - канонный TILE и
# лимиты обложек из app.js/app.css/gui.py, подписи - строки tileHtml и
# index.html, и он под сверкой стража. Шаг W3b добавил карточку доступа
# (serve_card.dart): её подписи - значения i18n, право целей - SCOPE_OF,
# гейт §5/§7 - WINDOW_ONLY с текстом WINDOW_REASON, привязка - тот же
# POST /pair без ключа, и он под сверкой стража. Шаг W3b шаг 3 добавил
# карточку хранилищ (storages_card.dart): её подписи - i18n и строки app.js,
# права мутаций и чтения - SCOPE_OF, проводка - формы тел app/gui.py,
# отвязка - подсчёт потерь до разрушительной цели, и она под сверкой стража.
# Шаг W3b шаг 4 добавил карточку ffmpeg (ffmpeg_card.dart): её подписи и фазы -
# строки app.js и index.html, право целей - SCOPE_OF, ход - поле ffmpeg из poll
# по канонному интервалу, скачивание - только по явному нажатию (§3.7).
# Шаг W3b шаг 5 добавил карточку аккаунтов (account_card.dart): её подписи -
# строки app.js и index.html, право пяти целей - SCOPE_OF (accounts), куки -
# содержимым в запросе и OAuth - браузером машины сервера (§2: окон входа нет).
# Шаг W3b шаг 6 добавил карточку метаданных (refresh_card.dart): её подписи -
# строки app.js и index.html, право целей - SCOPE_OF (sources), ход - поле
# refresh из poll по канонному интервалу, отказ бэкенка не дублируется (§8).
# Шаг W3c шаг 1 добавил карточку участников (peers_card.dart): её подписи -
# строки app.js и index.html, право целей - SCOPE_OF (mesh, запись ника под
# server_config), обе пустые ветки поиска названы отдельно; шаги 2-4 построили
# SAS, каталоги и wormhole - остатков нет, капшоны и список непостроенных
# целей пусты и сверяются (§8).
PRODUCTION_FILES = ("theme.dart", "library_view.dart", "app.dart", "tabs.dart",
                    "video_card.dart", "access.dart", "player.dart",
                    "grid_cells.dart", "bulk_bar.dart", "dialog_trap.dart",
                    "tiles.dart", "settings.dart", "serve_card.dart",
                    "storages_card.dart", "ffmpeg_card.dart",
                    "account_card.dart", "refresh_card.dart", "peers_card.dart",
                    "sas_panel.dart", "queue_view.dart", "sync_view.dart",
                    "first_run.dart", "native.dart", "media_access.dart",
                    "player_screen.dart", "library_tree.dart", "add_flow.dart",
                    "library_filter.dart", "repack_dialog.dart",
                    "migrate_dialog.dart", "dedupe_dialog.dart",
                    "platform_tabs.dart", "catalog_view.dart",
                    "faces_card.dart", "people_view.dart",
                    "person_detail.dart", "shortcuts.dart",
                    "group_headers.dart")

# Статусы без отдельного правила в CSS (.status[data-s=...]) читаются базовой
# подписью --muted: known и unavailable не имеют своей роли - это названо
# здесь же, а не молча.
DEFAULT_STATUS_ROLE = "muted"
DEFAULT_STATUSES = ("known", "unavailable")

HEX_LITERAL = re.compile(r"0x[0-9A-Fa-f]{6,8}")
SIZE_LITERAL = re.compile(r"(fontSize|letterSpacing|height):\s*[\d.]+")
DURATION_LITERAL = re.compile(r"Duration\(milliseconds:\s*[\d.]+\)")
ROLE_CALL = re.compile(r"role(?:Color)?\([^)]*?,\s*'([a-z0-9-]+)'\)")
JS_BODY_CANON = re.compile(r"arg == null \? '\{\}' : jsonEncode\(\[arg\]\)")


def _block(text: str, pattern: str) -> str:
    match = re.search(pattern, text, flags=re.S)
    if not match:
        raise AssertionError(f"в {TOKENS.name} не найден блок {pattern!r}: "
                             "токены темы потеряны")
    return match.group(1)


def parse(text: str) -> dict:
    """Значения сгенерированного Dart-ассета (текст-в-значение)."""
    ids = [part.strip().strip("'")
           for part in _block(text, r"const List<String> kThemeIds = <String>\[([^\]]*)\]").split(",")
           if part.strip()]
    default = re.search(r"const String kDefaultThemeId = '([^']*)';", text)
    labels = dict(re.findall(r"'([a-z0-9-]+)':\s*'([^']*)'",
                             _block(text, r"kThemeLabels = <String, String>\{([^}]*)\}")))
    darks = {key: value == "true" for key, value in
             re.findall(r"'([a-z0-9-]+)':\s*(true|false)",
                        _block(text, r"kThemeDark = <String, bool>\{([^}]*)\}"))}
    colors: dict[str, dict[str, int]] = {}
    body = _block(text, r"kThemeColors =\s*<String, Map<String, int>>\{(.*)\};")
    for theme_id, inner in re.findall(r"'([a-z0-9-]+)': <String, int>\{(.*?)\}",
                                      body, flags=re.S):
        colors[theme_id] = {name: int(value, 16) for name, value in
                            re.findall(r"'([a-z0-9-]+)':\s*0xff([0-9a-f]{6})", inner)}
    pairs = [(fg, bg, float(floor)) for fg, bg, floor in re.findall(
        r"ContrastPair\('([a-z0-9-]+)', '([a-z0-9-]+)', ([\d.]+)\)",
        _block(text, r"kContrastPairs = <ContrastPair>\[(.*?)\];"))]
    fonts = dict(re.findall(r"(\w+):\s*([\d.]+)",
                            _block(text, r"kFontBounds = FontBounds\((.*?)\)")))
    metrics_block = _block(text, r"const Metrics kMetrics = Metrics\((.*?)\);")
    metrics = {}
    for name, value in re.findall(r"(\w+):\s*(Cubic\([^)]*\)|[\d.]+)", metrics_block):
        metrics[name] = value
    veils = {theme_id: int(value, 16) for theme_id, value in
             re.findall(r"'([a-z0-9-]+)':\s*0x([0-9a-f]{8})",
                        _block(text, r"kThemeVeils = <String, int>\{([^}]*)\}"))}
    return {
        "ids": ids,
        "default": default.group(1) if default else "",
        "labels": labels,
        "dark": darks,
        "colors": colors,
        "pairs": pairs,
        "fonts": fonts,
        "metrics": metrics,
        "veils": veils,
    }


def registry_problems(parsed: dict) -> list[str]:
    """Ассет против реестра тем app/themes.py: роли, подписи, флаги, пары."""
    problems = []
    if parsed["ids"] != list(themes.ids()):
        problems.append(f"порядок id тем в Dart {parsed['ids']} != "
                        f"themes.ids() {list(themes.ids())}: карточка настроек "
                        f"и Flutter перекрасят не то")
    if parsed["default"] != themes.DEFAULT_THEME:
        problems.append(f"дефолтная тема в Dart {parsed['default']!r} != "
                        f"themes.DEFAULT_THEME {themes.DEFAULT_THEME!r}")
    expected_labels = {item["id"]: item["label"] for item in themes.themes()}
    if parsed["labels"] != expected_labels:
        problems.append(f"подписи тем расходятся: Dart {parsed['labels']}, "
                        f"реестр {expected_labels}")
    expected_dark = {item["id"]: bool(item["dark"]) for item in themes.themes()}
    if parsed["dark"] != expected_dark:
        problems.append(f"флаги dark расходятся: Dart {parsed['dark']}, "
                        f"реестр {expected_dark}")
    for theme_id in themes.ids():
        dart_roles = parsed["colors"].get(theme_id)
        if dart_roles is None:
            problems.append(f"тема {theme_id}: роли не выведены в Dart - "
                            "окно Flutter останется без палитры")
            continue
        registry = themes.css_vars(theme_id)
        for name in themes.PALETTE_VARS:
            css = name.lstrip("-")
            expected = int(registry[name][1:], 16)
            got = dart_roles.get(css)
            if got is None:
                problems.append(f"{theme_id} {css}: роли нет в Dart")
                continue
            if got != expected:
                problems.append(f"{theme_id} {css}: Dart 0xff{got:06x} != "
                                f"реестр {registry[name]}")
        extra = sorted(set(dart_roles) - {name.lstrip("-") for name in themes.PALETTE_VARS})
        if extra:
            problems.append(f"{theme_id}: в Dart есть роли вне реестра {extra}")
    expected_pairs = [(fg.lstrip("-"), bg.lstrip("-"), float(floor))
                      for fg, bg, floor in themes.CONTRAST_PAIRS]
    if parsed["pairs"] != expected_pairs:
        problems.append(f"пары контраста расходятся: Dart {parsed['pairs'][:4]}..., "
                        f"реестр {expected_pairs[:4]}... (всего пар "
                        f"{len(expected_pairs)})")
    fonts = parsed["fonts"]
    expected_fonts = {
        "sizeMin": float(themes.FONT_SIZE_MIN),
        "sizeMax": float(themes.FONT_SIZE_MAX),
        "sizeDefault": float(themes.FONT_SIZE_DEFAULT),
        "scaleMin": float(themes.FONT_SCALE_MIN),
        "scaleMax": float(themes.FONT_SCALE_MAX),
        "scaleDefault": float(themes.FONT_SCALE_DEFAULT),
        "rowMin": float(themes.ROW_MIN),
        "rowFactor": float(themes.ROW_FACTOR),
    }
    got_fonts = {name: float(value) for name, value in fonts.items()}
    if got_fonts != expected_fonts:
        problems.append(f"границы шрифта и формула строки расходятся: Dart "
                        f"{got_fonts}, константы app/themes.py {expected_fonts}")
    return problems


def metrics_problems(parsed: dict) -> list[str]:
    """Метрики в Dart против :root в ui_src/app.css (DESIGN-UI §2)."""
    expected = gen.metric_values()
    problems = []
    if set(parsed["metrics"]) != set(expected):
        missing = sorted(set(expected) - set(parsed["metrics"]))
        extra = sorted(set(parsed["metrics"]) - set(expected))
        if missing:
            problems.append(f"метрики не выведены в Dart: {missing}")
        if extra:
            problems.append(f"в Dart есть метрики вне :root: {extra}")
    for name, value in expected.items():
        got = parsed["metrics"].get(name)
        if got is None:
            continue
        if got != value:
            problems.append(f"{name}: Dart {got} != CSS {value} "
                            "(значение берётся из блока :root в app.css)")
    return problems


def _clean_css(text: str) -> str:
    """CSS без комментариев: комментарии объясняют ловушки и не код."""
    return re.sub(r"/\s*/\*.*?\*/\s*", "", text, flags=re.S)


def css_status_roles() -> dict[str, str]:
    """Роли цвета статусов из ui_src/app.css (.status[data-s=...]).

    Статусы без отдельного правила (known, unavailable) читаются базовой
    подписью `.status { color: ... }` - это названо, а не молча.
    """
    text = _clean_css(CSS.read_text(encoding="utf-8"))
    explicit = dict(re.findall(
        r'\.status\[data-s="([a-z]+)"\]\s*\{\s*color:\s*var\(--([a-z0-9-]+)\)',
        text))
    base = re.search(r'\.status\s*\{([^}]*)\}', text)
    base_role = None
    if base:
        match = re.search(r'color:\s*var\(--([a-z0-9-]+)\)', base.group(1))
        base_role = match.group(1) if match else None
    roles = dict(explicit)
    for status in DEFAULT_STATUSES:
        roles.setdefault(status, base_role or DEFAULT_STATUS_ROLE)
    if not roles:
        raise AssertionError("в ui_src/app.css нет правил .status[data-s=...] - "
                             "сверка карты статусов потеряла источник")
    return roles


def dart_status_roles(text: str) -> dict[str, str]:
    match = re.search(
        r"const Map<String, String> kStatusRoles = <String, String>\{(.*)\}",
        _clean_css(text), flags=re.S)
    if not match:
        raise AssertionError("в grid_cells.dart нет kStatusRoles - карта "
                             "цветов статусов потеряна")
    return dict(re.findall(r"'([a-z]+)':\s*'([a-z0-9-]+)'", match.group(1)))


def status_roles_problems(view_text: str | None = None) -> list[str]:
    """Карта статусов Flutter совпадает с CSS (тот же источник правды).

    На шаге 4 карта переехала в grid_cells.dart: маркер статуса рисуется
    ячейкой грида, а подпись строки для AT читает её из library_view.dart
    импортом - источник тот же, файл теперь другой (названо здесь).
    """
    expected = css_status_roles()
    text = (view_text if view_text is not None
            else (LIB / "grid_cells.dart").read_text(encoding="utf-8"))
    got = dart_status_roles(text)
    problems = []
    for status, role_name in sorted(expected.items()):
        value = got.get(status)
        if value is None:
            problems.append(f"статус {status}: роли нет в kStatusRoles - "
                            f"CSS красит её как {role_name}")
        elif value != role_name:
            problems.append(f"статус {status}: Flutter {value} != CSS {role_name}")
    extra = sorted(set(got) - set(expected))
    if extra:
        problems.append(f"kStatusRoles держит статусы вне CSS: {extra}")
    for role_name in sorted(set(got.values())):
        for theme_id in themes.ids():
            roles = {key.lstrip("-") for key in themes.css_vars(theme_id)}
            if role_name not in roles:
                problems.append(f"kStatusRoles: роль {role_name} не в теме "
                                f"{theme_id} - статус строки потеряет цвет")
    return problems


def contract_source_problems(view_text: str | None = None) -> list[str]:
    """Форма ответа списка и размеры страниц/опроса сверяются с источниками.

    Ключ `rows` и `total` - из app/repo.py: list_videos; размер страницы -
    из `PAGE` в ui_src/app.js; период опроса - из `POLL_MS` там же. Клиент
    обязан повторять значения, а не изобретать свои.
    """
    view = (view_text if view_text is not None
            else (LIB / "library_view.dart").read_text(encoding="utf-8"))
    repo_src = REPO.read_text(encoding="utf-8")
    js_src = JS.read_text(encoding="utf-8")
    problems = []
    if not re.search(r"const String kRowsKey\s*=\s*'rows'", view):
        problems.append("library_view.dart: ключ строк не 'rows' - форма ответа "
                        "фасада выдумана клиентом")
    if '"rows": rows' not in repo_src:
        problems.append("app/repo.py: list_videos не возвращает \"rows\" - "
                        "сверка потеряла источник формы ответа")
    if '"total":' not in repo_src:
        problems.append("app/repo.py: list_videos не возвращает \"total\" - "
                        "сверка потеряла источник счётчика строк")
    js_page = re.search(r"var PAGE\s*=\s*(\d+)", js_src)
    dart_page = re.search(r"const int kPageLimit\s*=\s*(\d+)", view)
    if not js_page or not dart_page:
        problems.append("размер страницы не найден в одном из источников "
                        "(ui_src/app.js: PAGE или library_view: kPageLimit)")
    elif js_page.group(1) != dart_page.group(1):
        problems.append(f"kPageLimit {dart_page.group(1)} != PAGE "
                        f"{js_page.group(1)} из ui_src/app.js: два клиента тянут "
                        "разное число строк за запрос")
    js_poll = re.search(r"var POLL_MS\s*=\s*(\d+)", js_src)
    dart_poll = re.search(r"const int kPollIntervalMs\s*=\s*(\d+)", view)
    if not js_poll or not dart_poll:
        problems.append("период опроса не найден в одном из источников "
                        "(ui_src/app.js: POLL_MS или library_view: kPollIntervalMs)")
    elif js_poll.group(1) != dart_poll.group(1):
        problems.append(f"kPollIntervalMs {dart_poll.group(1)} != POLL_MS "
                        f"{js_poll.group(1)} из ui_src/app.js: состояние опрачивается "
                        "с разной частотой")
    return problems


# Колонка «check» в LIST_COLS не имеет sortable - она не сортируется, и
# сверка колоннок исключает её; это названо здесь, а не молча.
NON_SORTABLE_COL = "check"
# platform в TAB_RU - динамические вкладки площадок (app.js:5955), не часть
# основной панели табов; сверка табов исключает их; это названо здесь же.
DYNAMIC_TAB = "platform"


def js_list_columns() -> list[tuple[str, str, str]]:
    """Сортируемые колонки из `LIST_COLS` в ui_src/app.js: (label, col, gate)."""
    js = JS.read_text(encoding="utf-8")
    block = re.search(r"var LIST_COLS = \[(.*?)\];", js, flags=re.S)
    if not block:
        raise AssertionError("в ui_src/app.js нет блока LIST_COLS - "
                             "сверка колонок потеряла источник")
    entries = re.findall(
        r'\{\s*key:\s*"([a-z0-9_-]+)"[^}]*?label:\s*"([^"]*)"'
        r'(?:[^}]*?sortable:\s*"([a-z_]+)")?(?:[^}]*?setting:\s*"([a-z_]+)")?\s*\}',
        block.group(1))
    columns = [(label, sortable, setting)
               for key, label, sortable, setting in entries if sortable]
    if not columns:
        raise AssertionError("в LIST_COLS нет ни одной sortable колонки - "
                             "источник сверки пуст")
    return columns


def repo_order_cols() -> list[str]:
    """Белый список колонок сортировки сервера: ключи ORDER_COLS в app/repo.py."""
    src = REPO.read_text(encoding="utf-8")
    block = re.search(r"ORDER_COLS: dict\[str, str\] = \{(.*?)\n\}", src,
                      flags=re.S)
    if not block:
        raise AssertionError("в app/repo.py нет ORDER_COLS - белый список "
                             "сервера потерян, сверка не имеет источника")
    keys = re.findall(r'"([a-z_]+)":\s', block.group(1))
    if not keys:
        raise AssertionError("ORDER_COLS пуст - сервер не принимает ни одной "
                             "колонки сортировки")
    return keys


def dart_sortable_columns(text: str) -> list[tuple[str, str, str]]:
    """Сортируемые колонки из `kSortableColumns` в library_view.dart."""
    block = re.search(
        r"const List<\(\{String label, String col, String gate\}\)>\s*"
        r"kSortableColumns\s*=\s*<\(\{String label, String col, String gate\}\)>\[(.*?)\];",
        text, flags=re.S)
    if not block:
        raise AssertionError("в library_view.dart нет kSortableColumns - "
                             "список колонок Flutter потерян")
    return [tuple(match) for match in re.findall(
        r"\(\s*label:\s*'([^']*)',\s*col:\s*'([^']*)',\s*gate:\s*'([^']*)'\s*\)",
        block.group(1))]


def sortable_columns_problems(view_text: str | None = None) -> list[str]:
    """Колонки Flutter сверены с ui_src/app.js и с белым списком сервера.

    Порядок и подписи - из `LIST_COLS`; ключи сортировки - обязаны входить в
    `ORDER_COLS` app/repo.py (иначе сервер молча держит default order);
    гейты колонок - существующие ключи схемы настроек; sort_col/sort_dir -
    тоже в схеме, иначе сохранение порядка пишет несуществующую настройку.
    """
    expected = js_list_columns()
    view = (view_text if view_text is not None
            else (LIB / "library_view.dart").read_text(encoding="utf-8"))
    got = dart_sortable_columns(view)
    problems = []
    if got != expected:
        problems.append(f"колонки Flutter {got} != LIST_COLS из ui_src/app.js "
                        f"{expected}: порядок или подписи расходятся - два "
                        "клиента рисуют разные колонки и разно порядок строк")
    dart_keys = [col for _label, col, _gate in got]
    repo_keys = repo_order_cols()
    missing = sorted(set(repo_keys) - set(dart_keys))
    extra = sorted(set(dart_keys) - set(repo_keys))
    if missing:
        problems.append(f"Flutter не сортирует ключи {missing}, которые "
                        "принимает сервер (app/repo.py: ORDER_COLS) - клик по "
                        "колонке теряет половину порядка браузера")
    if extra:
        problems.append(f"Flutter шлёт ключи {extra}, которых нет в белом "
                        "списке сервера ORDER_COLS - сервер молча держит "
                        "default order, и список выглядит рассортированным зря")
    schema_keys = {item["key"] for item in settings_schema.FIELDS}
    for label, _col, gate in got:
        if gate and gate not in schema_keys:
            problems.append(f"колонка {label}: гейт {gate} не в схеме "
                            "настроек - колонка не скрывается по настройке")
    js_gates = {gate for _label, _col, gate in expected if gate}
    unknown = sorted(js_gates - schema_keys)
    if unknown:
        problems.append(f"гейты {unknown} из LIST_COLS не в схеме настроек - "
                        "сверка потеряла источник скрытия колонок")
    for key in ("sort_col", "sort_dir"):
        if key not in schema_keys:
            problems.append(f"схема настроек не имеет ключа {key} - "
                            "сохранение порядка сортировки пишет в никуда")
    return problems


def js_tab_labels() -> list[str]:
    """Подписи табов из `TAB_RU` в ui_src/app.js:5739, в порядке словаря."""
    js = JS.read_text(encoding="utf-8")
    block = re.search(r"var TAB_RU = \{(.*?)\};", js, flags=re.S)
    if not block:
        raise AssertionError("в ui_src/app.js нет TAB_RU - подписи табов "
                             "потеряны, сверка не имеет источника")
    return [label for key, label in re.findall(r'([a-z_]+):\s*"([^"]*)"',
                                               block.group(1))
            if key != DYNAMIC_TAB]


def dart_tab_labels(tabs_text: str) -> list[str]:
    match = re.search(r"const List<String> kTabLabels = <String>\[(.*?)\];",
                      tabs_text, flags=re.S)
    if not match:
        raise AssertionError("в tabs.dart нет kTabLabels - порядок табов потерян")
    return re.findall(r"'([^']*)'", match.group(1))


def dart_tab_built(tabs_text: str) -> list[str]:
    """Вкладки, экраны которых построены (заглушек для них быть не должно)."""
    match = re.search(r"const List<String> kTabsBuilt = <String>\[(.*?)\];",
                      tabs_text, flags=re.S)
    if not match:
        raise AssertionError("в tabs.dart нет kTabsBuilt - построенные "
                             "вкладки не названы, сверка потеряла источник")
    return re.findall("'([^']*)'", match.group(1))

def dart_tab_stubs(tabs_text: str) -> dict[str, str]:
    """Заглушки unbuilt вкладок: подпись -> первый фрагмент текста панели."""
    match = re.search(
        r"const Map<String, String> kTabStubs = <String, String>\{(.*?)\};",
        tabs_text, flags=re.S)
    if not match:
        raise AssertionError("в tabs.dart нет kTabStubs - заглушки не "
                             "построенных вкладок потеряны")
    return dict(re.findall(r"'([^']+)':\s*'([^']*)'", match.group(1)))


def tabs_problems(tabs_text: str | None = None) -> list[str]:
    """Табы Flutter сверены с TAB_RU; заглушки называют, а не молчат.

    Первая вкладка (Библиотека) построена на W2 - заглушки для неё быть не
    должно; каждая unbuilt вкладка обязана называть волну, иначе человек не
    знает, когда экран появится, и пустая панель выглядит «пустым экраном».
    """
    if tabs_text is None:
        tabs_file = LIB / "tabs.dart"
        if not tabs_file.is_file():
            return ["tabs.dart не построен: табы окна (W2, шаг 2) отсутствуют"]
        tabs_text = tabs_file.read_text(encoding="utf-8")
    problems = []
    labels = dart_tab_labels(tabs_text)
    expected = js_tab_labels()
    if labels != expected:
        problems.append(f"порядок табов Flutter {labels} != TAB_RU из "
                        f"ui_src/app.js {expected} (без динамических вкладок "
                        "площадок): два клиента показывают вкладки в разном порядке")
    built = dart_tab_built(tabs_text)
    stubs = dart_tab_stubs(tabs_text)
    if labels and labels[0] not in built:
        problems.append("первая вкладка (Библиотека) построена на W2 и "
                        "обязана быть названа в kTabsBuilt: без списка "
                        "страж не различает построенные и unbuilt панели")
    outside = sorted(set(built) - set(labels))
    if outside:
        problems.append(f"kTabsBuilt держит подписи вне табов: {outside}")
    hidden_built = sorted(set(built) & set(stubs))
    if hidden_built:
        problems.append(f"вкладки {hidden_built} имеют заглушку, но их экран "
                        "построен: заглушка прячет построенную панель")
    missing = [label for label in labels
               if label not in built and label not in stubs]
    if missing:
        problems.append(f"вкладки {missing} не имеют заглушки: не построенный "
                        "экран показан молча - это выглядит пустым экраном")
    extra = sorted(set(stubs) - (set(labels) - set(built)))
    if extra:
        problems.append(f"kTabStubs держит подписи вне не построенных "
                        "табов: {extra}")
    for label, text in stubs.items():
        if not re.search(r"волна W\d", text):
            problems.append(f"заглушка {label} не называет волну: человек не "
                            "знает, когда экран будет построен")
    problems += adult_problems(tabs_text)
    return problems


# -- взрослая вкладка (W6-параллель): гейт 18+ в Flutter-оболочке ------------------

TABS_FILE = LIB / "tabs.dart"

# Тексты взрослой вкладки - значения словаря бэкенда (app/i18n.py); каждая
# константа Dart обязана повторить ru-строку источника, а не выдумать свою (§8).
ADULT_TEXT_KEYS = {
    "kAdultTabLabel": "adult.site",
    "kAdultNote": "adult.tab_note",
    "kAdultDialogTitle": "dlg.adult.title",
    "kAdultDialogText": "dlg.add_adult.text",
    "kAdultDialogCheck": "dlg.adult.check",
    "kAdultDenied": "toast.adult_denied",
    "kAdultHiddenNote": "toast.adult_hidden",
}

# Константы без канонного источника: канон прячет вкладку флагом настройки и
# спрашивает 18+ из контентных сценариев (add/catalog/bulk) - в оболочке это
# единственный вход в гейт, подписи минимальные и нейтральные. Названы, а не
# молча (§8).
ADULT_CLIENT_ONLY = ("kAdultTabSuffix", "kAdultConfirmLabel", "kAdultHideLabel")

# Константы права: имя сверяется со SCOPE_OF бэкенда.
ADULT_SCOPE_NAMES = ("kAdultReadScope", "kAdultAcceptScope", "kAdultConfigScope")

# Константы tabs.dart вне взрослой вкладки, у которых есть пара в сверке
# паритета библиотеки (бейдж очереди): adult_problems не считает их выдуманным
# текстом состояния.
TABS_MIRRORED_CONSTS = {"kQueueBadgeKey"}


def adult_problems(tabs_text: str | None = None) -> list[str]:
    """Взрослая вкладка Flutter сверена с каноном (W6-параллель).

    Видна только при датированном факте 18+ (legal_state, право read) И флаге
    show_adult_tab - один флаг вкладку не открывает (S-E1). Подтверждение -
    legal_accept {adult, aup} под queue (оба факта одним принятием, канон),
    показ/скрытие - adult_tab_show/hide под server_config, права подписаны до
    запроса (§4); отказ сервера назван текстом, скрытие возвращает на
    Библиотеку. Гейты 18+ контентных входов (добавление, каталог, массовая
    группа) обязаны остаться на месте.
    """
    if tabs_text is None:
        if not TABS_FILE.is_file():
            return ["tabs.dart не построен: взрослая вкладка (W6-параллель) "
                    "отсутствует - гейт 18+ не виден в Flutter-окне"]
        tabs_text = TABS_FILE.read_text(encoding="utf-8")
    problems: list[str] = []
    for name, key in ADULT_TEXT_KEYS.items():
        if not i18n.has(key):
            problems.append(f"i18n не имеет ключа {key} (константа {name}) - "
                            "сверка текста взрослой вкладки потеряла источник")
            continue
        if dart_text_constant(tabs_text, name, "tabs.dart") != i18n.t(key, "ru"):
            problems.append(f"tabs.dart: {name} != i18n {key} - вкладка называет "
                            "состояние словами, которых сервер не выдаёт (§8)")
    if "porn" in tabs_text.lower():
        problems.append("tabs.dart называет имя или домен взрослой площадки - "
                        "публичный текст обязан быть нейтральным (i18n adult.site)")
    # Право целей - из SCOPE_OF бэкенда, не с головы клиента.
    for target, const in (("legal_state", "kAdultReadScope"),
                          ("legal_accept", "kAdultAcceptScope"),
                          ("adult_tab_show", "kAdultConfigScope"),
                          ("adult_tab_hide", "kAdultConfigScope")):
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - взрослая "
                            "вкладка шлёт цель, которой нет на сервере")
            continue
        got = dart_text_constant(tabs_text, const, "tabs.dart")
        if got != required:
            problems.append(f"цель {target}: право вкладки {got!r} != SCOPE_OF "
                            f"{required!r} - вызов ушёл бы без подписанного права")
    # Входы в контент сохраняют гейт: серверные гейты на месте, общий список не
    # открывается флагом вкладки.
    for path, needle, reason in (
        (ROOT / "app" / "api" / "add.py", "adult_ok",
         "гейт 18+ добавления снят - взрослая ссылка прошла бы без подтверждения"),
        (ROOT / "app" / "api" / "catalog.py", "adult_ok",
         "гейт 18+ каталога снят - каталог взрослой площадки открылся бы без подтверждения"),
        (ROOT / "app" / "gui.py", "_bulk_adult",
         "массовый гейт 18+ потерян"),
        (LIB / "bulk_bar.dart", "adult_confirm",
         "массовая группа не читает adult_confirm из отказа сервера"),
        (JS, "!p.adult || state.adultVisible",
         "канон фильтра взрослой вкладки потерян - сверка не имеет источника"),
    ):
        if needle not in path.read_text(encoding="utf-8"):
            problems.append(f"{path.name}: {reason}")
    library = (LIB / "library_view.dart").read_text(encoding="utf-8")
    if "show_adult_tab" in library or "adult_tab" in library:
        problems.append("library_view.dart открывает взрослую площадку флагом - "
                        "общий список не должен зависеть от вкладки")
    # Ни одна константа строки не стоит без пары в таблицах сверки.
    declared = re.findall(r"const String (\w+) =\s*r?'[^']*", tabs_text)
    known = (set(ADULT_TEXT_KEYS) | set(ADULT_CLIENT_ONLY) |
             set(ADULT_SCOPE_NAMES) | TABS_MIRRORED_CONSTS)
    orphan = sorted(set(declared) - known)
    if orphan:
        problems.append(f"tabs.dart: константы {orphan} не имеют пары в таблицах "
                        "сверки (i18n, названные клиентские или права) - клиент "
                        "выдумал текст состояния (§8)")
    return problems


APP_FILE = LIB / "app.dart"


def adult_shell_problems(app_text: str | None = None) -> list[str]:
    """Оболочка (app.dart) сверена с гейтом взрослой вкладки (W6-параллель).

    Факт 18+ читается legal_state под read, флаг показа - из снимка настроек;
    вкладка видна только при обоих (S-E1: один флаг не открывает).
    Подтверждение - legal_accept {adult, aup} под queue (оба факта одним
    принятием, канон), показ/скрытие - adult_tab_show/hide под server_config,
    права подписаны до запроса (§4), отказ назван текстом (§8), скрытие
    выключает флаг и окно возвращается на Библиотеку (канон syncAdultTab).
    Отмены гейтов 18+ входов в контент сверяет adult_problems у источников.
    """
    if app_text is None:
        if not APP_FILE.is_file():
            return ["app.dart не построен: оболочка взрослой вкладки отсутствует"]
        app_text = APP_FILE.read_text(encoding="utf-8")
    problems: list[str] = []
    if "adult_ok" not in app_text:
        problems.append("app.dart не читает adult_ok - флаг показа остался бы "
                        "единственным условием вкладки (S-E1)")
    if "show_adult_tab" not in app_text:
        problems.append("app.dart не читает show_adult_tab - вкладка не знала "
                        "бы флаг")
    if not re.search(r"_adultConfirmedAt\.isNotEmpty\s*&&\s*_adultShown", app_text):
        problems.append("app.dart: видимость взрослой вкладки не читает adult_ok "
                        "И флаг одновременно - один флаг открывает вкладку (S-E1)")
    for target, const in (("legal_state", "kAdultReadScope"),
                          ("legal_accept", "kAdultAcceptScope"),
                          ("adult_tab_show", "kAdultConfigScope"),
                          ("adult_tab_hide", "kAdultConfigScope")):
        if scopes.scope_for(target) is None:
            continue
        if f"access.has({const})" not in app_text:
            problems.append(f"цель {target}: право {const} не подписано до "
                            "запроса - вызов ушёл бы без права (§4)")
    for needle, reason in (
        ("call('legal_state'", "факт 18+ не читается из legal_state"),
        ("call('legal_accept'", "подтверждение не регистрируется legal_accept"),
        ("call('adult_tab_show'", "вкладка не показывается через adult_tab_show"),
        ("call('adult_tab_hide'", "скрытие не выключает флаг через adult_tab_hide"),
        ("{'adult': true, 'aup': true}",
         "подтверждение 18+ не фиксирует aup - канон принимает оба факта "
         "одним явным принятием"),
    ):
        if needle not in app_text:
            problems.append(f"app.dart: {reason} (app/api/legal.py)")
    if "['error']" not in app_text:
        problems.append("app.dart не читает отказ целей - отказ выглядел бы "
                        "успехом (§8)")
    if "exitName: 'decline'" not in app_text:
        problems.append("app.dart: диалог 18+ не ведёт вход на отказ - Enter "
                        "принял бы согласие (§3.8)")
    if not re.search(r"onPressed:\s*checked\s*\?", app_text):
        problems.append("app.dart: «Принять» не держится disabled до галки - "
                        "согласие принялось бы молча (§3.8)")
    hide_body = _dart_body(app_text, "_hideAdult", "app.dart")
    if "'adult_tab_hide'" not in hide_body or "_adultShownOverride = false" not in hide_body:
        problems.append("app.dart: скрытие не выключает флаг - вкладка вернулась "
                        "бы по одному снимку настройки")
    tabs = TABS_FILE.read_text(encoding="utf-8")
    if "_tabs.index = 0" not in tabs:
        problems.append("tabs.dart: закрытие вкладки не возвращает на "
                        "Библиотеку - окно осталось бы на закрытой панели "
                        "(канон syncAdultTab)")
    if "liveRegion: true" not in tabs:
        problems.append("tabs.dart: причина скрытой вкладки не live-region - "
                        "AT не прочитает отказ")
    return problems


# -- экран «Люди» и карточка человека (L2.4): тексты, права, гейт 18+ и вход ------

PEOPLE_FILE = LIB / "people_view.dart"
PERSON_FILE = LIB / "person_detail.dart"
FACES_CARD_FILE = LIB / "faces_card.dart"

# Строки с парой в словаре app/i18n.py: значение Dart обязано повторить
# словарь (клиент не выдумывает свой текст там, где сервер уже назвал).
PEOPLE_TEXT_KEYS = {
    "kPeopleCancel": "btn.stop",
    "kPeopleAdultDialogTitle": "dlg.adult.title",
    "kPeopleAdultDialogText": "dlg.adult.text",
    "kPeopleAdultDialogCheck": "dlg.adult.check",
    "kPeopleAdultDenied": "toast.adult_denied",
}

# Клиентские строки экрана (в словаре их нет - новые ключи на шаге не
# заводились): каждая названа здесь явно, поэтому выдуманная молча строка
# отказывает. Сверка структурная: имя обязано быть в одной из таблиц.
PEOPLE_CLIENT_ONLY = {
    "kPeopleTitle", "kPeopleUnnamed", "kPeopleSearchHint", "kPersonSearch",
    "kPeopleShowHidden", "kPeopleUnassigned", "kPeopleRecluster",
    "kPeopleEmpty", "kPeopleNoMatches", "kPeopleUnread",
    "kPeopleRightsPending", "kPeopleFacesPrefix", "kPeopleHiddenBadge",
    "kPeopleAdultBadge", "kPeopleAdultHidden", "kPeopleAdultConfirm",
    "kPeopleAdultKept", "kPeopleFeatureOff", "kPeopleModelsMissing",
    "kPeopleFfmpegMissing", "kPeopleIndexHint", "kPeopleUnassignedDone",
    "kPeopleReclusterDone", "kPeopleMediaVideo", "kPeopleMediaPhoto",
    "kPeopleClose",
}

# Не тексты: права целей (SCOPE_OF) и предел пачки кропов
# (THUMB_BATCH_LIMIT app/gui.py).
PEOPLE_NON_TEXT_NAMES = {
    "kPeopleReadScope", "kPeopleMarkScope", "kPeopleSourcesScope",
    "kPeopleAdultAcceptScope", "kPeopleThumbBatch",
}

# Клиентские строки карточки человека.
PERSON_CLIENT_ONLY = {
    "kPersonTitle", "kPersonRename", "kPersonHide", "kPersonShow",
    "kPersonMerge", "kPersonSplit", "kPersonDelete", "kPersonFaces",
    "kPersonVideos", "kPersonSave", "kPersonNameLabel", "kPersonUnread",
    "kPersonNoFaces", "kPersonVideoUnknown", "kPersonFaceNoCrop",
    "kPersonFaceHuman", "kPersonDeleteTitle", "kPersonDeleteHead",
    "kPersonDeleteMiddle", "kPersonDeleteTail", "kPersonDeleteCheck",
    "kPersonDeleteApply", "kPersonSplitTitle", "kPersonSplitText",
    "kPersonSplitApply", "kPersonMergeTitle", "kPersonMergeText",
    "kPersonMergeApply", "kPersonAssignTitle", "kPersonThisIs",
    "kPersonNew", "kPersonMergeWith", "kPersonUnassign", "kPersonNoPeople",
    "kPersonFacePrefix", "kPersonAudio",
}

# Цели экрана и карточки -> константа права. Каждая цель обязана быть в
# SCOPE_OF бэкенда с тем же правом, что подписано в Dart (app/http/scopes.py).
PEOPLE_TARGETS = {
    "people_list": "kPeopleReadScope",
    "person_get": "kPeopleReadScope",
    "get_face_thumbs": "kPeopleReadScope",
    "legal_state": "kPeopleReadScope",
    "person_rename": "kPeopleMarkScope",
    "person_hide": "kPeopleMarkScope",
    "face_assign": "kPeopleMarkScope",
    "face_unassign": "kPeopleMarkScope",
    "person_merge": "kPeopleSourcesScope",
    "person_split": "kPeopleSourcesScope",
    "person_delete": "kPeopleSourcesScope",
    "faces_recluster": "kPeopleSourcesScope",
    "legal_accept": "kPeopleAdultAcceptScope",
}

# Проводка каждой цели: файл, функция и обязательные куски тела (форма тела -
# по app/api/faces.py, а не по памяти клиента).
PEOPLE_TARGET_BODIES = {
    "people_list": ("people_view.dart", "_load", ("'people_list'",)),
    "legal_state": ("people_view.dart", "_load", ("'legal_state'",)),
    "faces_recluster": ("people_view.dart", "_recluster",
                        ("'mode': mode", "kPeopleSourcesScope")),
    "legal_accept": ("people_view.dart", "_confirmAdult",
                     ("'adult': true", "kPeopleAdultAcceptScope")),
    "person_get": ("person_detail.dart", "_load",
                   ("'id': widget.personId",)),
    "get_face_thumbs": ("person_detail.dart", "_loadCovers",
                        ("'ids': ids.sublist(start, end)",)),
    "person_rename": ("person_detail.dart", "_rename",
                      ("'id': widget.personId", "'name': name",
                       "kPeopleMarkScope")),
    "person_hide": ("person_detail.dart", "_hide",
                    ("'id': widget.personId", "'hidden': !hidden",
                     "kPeopleMarkScope")),
    "face_assign": ("person_detail.dart", "_assignFace",
                    ("'face_id': faceId", "'person_id'", "kPeopleMarkScope")),
    "face_unassign": ("person_detail.dart", "_assignFace",
                      ("'face_id': faceId", "kPeopleMarkScope")),
    "person_merge": ("person_detail.dart", "_merge",
                     ("'source': widget.personId", "'target': target",
                      "kPeopleSourcesScope")),
    "person_split": ("person_detail.dart", "_split",
                     ("'id': widget.personId", "'face_ids': checked.toList()",
                      "kPeopleSourcesScope")),
    "person_delete": ("person_detail.dart", "_delete",
                      ("'id': widget.personId", "kPeopleSourcesScope")),
}


def people_problems(people_text: str | None = None,
                    person_text: str | None = None,
                    faces_text: str | None = None,
                    library_text: str | None = None) -> list[str]:
    """Экран «Люди» (L2.4) сверен с бэкендом: тексты, права, гейт 18+, вход.

    Подписи с парой в словаре равны app/i18n.py; каждая объявленная строка
    названа в таблицах (client-only или не текст) - выдуманная молча строка
    отказывает. Права целей сверены с SCOPE_OF, тела запросов - с полями,
    которые читает app/api/faces.py; право подписано до запроса обеими
    сторонами. Взрослый человек без adult_ok не показывает кропа (гейт 18+),
    а отказ бэкенка читается из поля error. Вход - из карточки лиц, а не
    пятой вкладкой; фильтр библиотеки шлёт person_ids/person_mode.
    """
    problems: list[str] = []

    def source(name: str, override: str | None,
               path: pathlib.Path) -> str:
        if override is not None:
            return override
        if not path.is_file():
            problems.append(f"{name} не построен: сверка L2.4 потеряла файл")
            return ""
        return path.read_text(encoding="utf-8")

    people = source("people_view.dart", people_text, PEOPLE_FILE)
    person = source("person_detail.dart", person_text, PERSON_FILE)
    faces = source("faces_card.dart", faces_text, FACES_CARD_FILE)
    library = (library_text if library_text is not None
               else LIBRARY_FILE.read_text(encoding="utf-8"))
    sources = {"people_view.dart": people, "person_detail.dart": person}

    # Тексты с парой в словаре: ровно значение app/i18n.py.
    for name, key in PEOPLE_TEXT_KEYS.items():
        expected = i18n.t(key, "ru")
        if dart_text_constant(people, name, "people_view.dart") != expected:
            problems.append(f"people_view.dart: {name} != словарь {key} - "
                            "клиент назвал состояние своими словами")

    # Каждая строка названа: клиентская или не текст (иначе выдумана молча).
    for source_name, text, client_only, non_text in (
        ("people_view.dart", people, PEOPLE_CLIENT_ONLY,
         PEOPLE_NON_TEXT_NAMES),
        ("person_detail.dart", person, PERSON_CLIENT_ONLY, set()),
    ):
        declared = set(re.findall(r"const String (\w+)", text))
        known = set(PEOPLE_TEXT_KEYS) | client_only | non_text
        orphan = sorted(declared - known)
        if orphan:
            problems.append(f"{source_name}: строки {orphan} не имеют пары в "
                            "таблицах сверки - текст выдуман молча (§8)")

    # Право каждой цели - из SCOPE_OF, а не из головы клиента (§4).
    for target, scope_name in PEOPLE_TARGETS.items():
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - "
                            "экран людей шлёт цель, которой нет на сервере")
            continue
        signed = dart_text_constant(people, scope_name, "people_view.dart")
        if required != signed:
            problems.append(f"цель {target}: право {signed!r} != SCOPE_OF "
                            f"{required!r} - цель ушла бы без подписанного права")

    # Право подписано ДО запроса: чтение - гейт экрана, правки - гейт
    # `_mutate` (право приходит аргументом, каждая цель ниже обязана назвать
    # свою константу), группы и 18+ - прямые гейты.
    for source_name, text in sources.items():
        if "access.has(kPeopleReadScope)" not in text:
            problems.append(f"{source_name}: чтение не подписано правом read "
                            "до запроса (§4)")
    for source_name, text in (("people_view.dart", people),
                              ("person_detail.dart", person)):
        if "_mutate" in text and "access.has(scope)" not in _dart_body(
                text, "_mutate", source_name):
            problems.append(f"{source_name}: правка не подписана правом до "
                            "запроса - цель ушла бы вслепую (§4)")
    if "access.has(kPeopleSourcesScope)" not in people:
        problems.append("people_view.dart: пересборка групп ушла бы без "
                        "подписанного права sources (§4)")
    if "access.has(kPeopleAdultAcceptScope)" not in people:
        problems.append("people_view.dart: дата 18+ пишется без подписанного "
                        "права queue до запроса (§4)")

    # Проводка целей и форма тел запросов.
    for target, (file_name, function, fragments) in PEOPLE_TARGET_BODIES.items():
        text = sources[file_name]
        if f"'{target}'" not in text:
            problems.append(f"{file_name}: цель {target} не вызывается - "
                            "действие экрана людей потеряно")
            continue
        body = _dart_body(text, function, file_name)
        for fragment in fragments:
            if fragment not in body:
                problems.append(f"{file_name}: {function} не шлёт {fragment!r} "
                                f"в {target} - форма тела разошлась с "
                                "app/api/faces.py")

    # Отказ бэкенда называется его текстом, а не выдуманной причиной.
    for source_name, text in sources.items():
        if "res['error']" not in text:
            problems.append(f"{source_name}: отказ цели не читается из поля "
                            "error - молчание выглядело бы успехом (§8)")

    # Гейт 18+: взрослый без adult_ok скрыт, кроп не запрашивается.
    if "if (!_coverAllowed(person)) continue;" not in people:
        problems.append("people_view.dart: кроп взрослого запрашивается без "
                        "проверки adult_ok - бэкенд всё равно откажет")
    if "if (!_coverAllowed(person)) return false;" not in people:
        problems.append("people_view.dart: взрослый человек не скрыт без "
                        "adult_ok - гейт 18+ не держится")
    if "person['adult'] != true || _adultOk.isNotEmpty" not in people:
        problems.append("people_view.dart: _coverAllowed не выводит гейт из "
                        "adult и adult_ok")
    if "if (!_coverAllowed) return;" not in person:
        problems.append("person_detail.dart: кроп взрослого запрашивается без "
                        "проверки adult_ok")
    if "if (!_coverAllowed) return _placeholder(context);" not in person:
        problems.append("person_detail.dart: кроп-обложка взрослого без "
                        "adult_ok не заменена заглушкой")
    if "legal['adult_ok']" not in people:
        problems.append("people_view.dart: факт 18+ не читается из legal_state - "
                        "гейт решался бы догадкой")

    # Удаление данных: подтверждение §3.8 называет N и держит цель disabled.
    delete_body = _dart_body(person, "_delete", "person_detail.dart")
    for needle, reason in (
        ("person-delete-check", "нет галки подтверждения"),
        ("person-delete-apply", "нет разрушительной цели"),
        ("onPressed:", "цель без условия"),
        ("checked ?", "цель не держится disabled до галки (§3.8)"),
        ("$count", "текст не называет N лиц"),
    ):
        if needle not in delete_body:
            problems.append(f"person_detail.dart: удаление данных - {reason}")

    # Вход из карточки лиц, а не пятой вкладкой: карточка встраивает кнопку
    # и пушит экран людей.
    if "import 'people_view.dart'" not in faces or "PeopleView(" not in faces:
        problems.append("faces_card.dart: вход в «Люди» потерян - экран людей "
                        "не открыть из настроек")
    if "'faces-people'" not in faces:
        problems.append("faces_card.dart: кнопка «Люди» не названа ключом - "
                        "вход не проверить")
    if "MaterialPageRoute" not in faces:
        problems.append("faces_card.dart: «Люди» открываются не маршрутом - "
                        "вкладка вернулась бы вместо экрана")

    # Фильтр библиотеки: чип людей уходит в list_videos обоими полями.
    args_body = _dart_body(library, "_filterArgs", "library_view.dart")
    for key in ("person_ids", "person_mode"):
        if f"'{key}'" not in args_body:
            problems.append(f"library_view.dart: _filterArgs не шлёт {key!r} - "
                            "фильтр людей не доходит до list_videos")
    if "filter-people" not in library:
        problems.append("library_view.dart: чип «Люди» не построен - фильтра "
                        "по людям нет в панели")
    if "'people_list'" not in _dart_body(library, "_loadPeople",
                                        "library_view.dart"):
        problems.append("library_view.dart: выбор людей читает не people_list - "
                        "список выдуман")
    if "'people-picker-apply'" not in _dart_body(library, "_pickPeople",
                                                "library_view.dart"):
        problems.append("library_view.dart: диалог людей не применяет выбор - "
                        "чип не меняет фильтр")
    return problems




# -- зеркало настроек (W3, шаг 1): Dart-список сверен со схемой ---------------------

SETTINGS_FILE = LIB / "settings.dart"
WIDGET_TYPES = {"account", "action", "storages", "serve"}
_DART_FIELD = re.compile(
    r"'(key|type|section|label|hidden|transient|secret|action|actionLabel)':\s*"
    r"('[^']*'|true|false)")
_DART_ENTRY = re.compile(r"\{[^{}]*\}", re.S)
_DART_PAIR = re.compile(r"\[\s*'([^']*)'\s*,\s*'([^']*)'\s*\]")


def _dart_value(raw: str):
    if raw.startswith("'"):
        return raw[1:-1]
    return raw == "true"


def dart_settings_region(text: str) -> str:
    """Текст зеркала: от объявления kSettingsFields до закрывающего `]`."""
    marker = "const List<Map<String, Object?>> kSettingsFields = <Map<String, Object?>>["
    try:
        start = text.index(marker)
    except ValueError:
        raise AssertionError("в settings.dart нет kSettingsFields - зеркало "
                             "настроек потеряно, сверка не имеет источника")
    depth = 0
    for index in range(start + len(marker) - 1, len(text)):
        if text[index] == "[":
            depth += 1
        elif text[index] == "]":
            depth -= 1
            if depth == 0:
                return text[start:index]
    raise AssertionError("в settings.dart зеркало kSettingsFields не завершено")


def _dart_settings_choices(chunk: str, start: int):
    """Список choices (пары ['id','подпись']); разбор по скобкам."""
    try:
        index = chunk.index("[", start)
    except ValueError:
        return None
    depth = 0
    position = index
    while position < len(chunk):
        if chunk[position] == "[":
            depth += 1
        elif chunk[position] == "]":
            depth -= 1
            if depth == 0:
                break
        position += 1
    else:
        return None
    return [list(pair) for pair in _DART_PAIR.findall(chunk[index:position + 1])]


def _dart_settings_default(chunk: str, start: int):
    match = re.match(r"\s*('[^']*'|true|false|-?\d+)", chunk[start:])
    if not match:
        return None            # у виджетов default не пишется - сверка не требует
    raw = match.group(1)
    if raw.startswith("'"):
        return raw[1:-1]
    if raw in ("true", "false"):
        return raw == "true"
    return int(raw)


def dart_settings_fields(text: str) -> list[dict]:
    """Поля зеркала по порядку: key/type/section/label/hidden/transient/
    secret/choices/min/max/default."""
    region = dart_settings_region(text)
    out: list[dict] = []
    for chunk in _DART_ENTRY.findall(region):
        entry: dict = {}
        for name, raw in _DART_FIELD.findall(chunk):
            entry[name] = _dart_value(raw)
        choice = re.search(r"'choices':", chunk)
        if choice:
            entry["choices"] = _dart_settings_choices(chunk, choice.end())
        default = re.search(r"'default':", chunk)
        if default:
            entry["default"] = _dart_settings_default(chunk, default.end())
        for bound in ("min", "max"):
            match = re.search(rf"'{bound}':\s*(-?\d+)", chunk)
            if match:
                entry[bound] = int(match.group(1))
        out.append(entry)
    if not out:
        raise AssertionError("kSettingsFields разобрался без полей - источник "
                             "сверки пуст")
    return out


def dart_settings_widgets(settings_text: str) -> dict[str, str]:
    """Заглушки transient-виджетов: key -> первый фрагмент текста (в нём
    обязана быть названа волна)."""
    match = re.search(
        r"const Map<String, String> kSettingsWidgetsNotBuilt = <String, String>\{(.*?)\};",
        settings_text, flags=re.S)
    if not match:
        raise AssertionError("в settings.dart нет kSettingsWidgetsNotBuilt - "
                             "виджет-заглушки карточки настроек потеряны")
    return dict(re.findall(r"'([^']+)':\s*\n?\s*'([^']*)'", match.group(1)))


def dart_settings_widgets_built(settings_text: str) -> list[str] | None:
    """Построенные transient-виджеты карточки (kSettingsWidgetsBuilt). None -
    списка нет: страж не различает построенное и названную заглушку."""
    try:
        return dart_string_list(settings_text, "kSettingsWidgetsBuilt", "settings.dart")
    except AssertionError:
        return None


def settings_problems(settings_text: str | None = None) -> list[str]:
    """Dart-зеркало карточки настроек сверено с app/settings_schema.py: ключ,
    тип, секция, подпись, список значений, границы и дефолты; виджет-заглушки
    названы с волной; hidden-поля не рисуются; секретные ключи под флагом
    (as_public не отдаёт значение); право записи подписывается до запроса.
    Молча пропавшее из зеркала поле - поле, которого человек не увидит в
    Flutter-окне (тот же договор, что tests/test_ui_settings_mirror.py для
    превью); подсказки (hint) не сверяются - сокращены намеренно."""
    if settings_text is None:
        if not SETTINGS_FILE.is_file():
            return ["settings.dart не построен: карточка настроек (W3, шаг 1) "
                    "отсутствует - Dart-зеркало схемы не имеет источника"]
        settings_text = SETTINGS_FILE.read_text(encoding="utf-8")
    fields = dart_settings_fields(settings_text)
    schema = list(settings_schema.FIELDS)
    by_key = {f["key"]: f for f in schema}
    problems: list[str] = []
    order = [f["key"] for f in fields]
    if len(order) != len(set(order)):
        problems.append("зеркало держит один ключ дважды - карточка рисовала бы "
                        "одно поле дважды")
    missing = sorted(set(by_key) - set(order))
    if missing:
        problems.append(f"зеркало не покрывает поля схемы {missing}: человек в "
                        "Flutter-окне не увидит их молча")
    extra = sorted(set(order) - set(by_key))
    if extra:
        problems.append(f"зеркало изобретает поля {extra}, которых нет в "
                        "app/settings_schema.py - карточка обещала бы запись "
                        "ключа, который сервер отбрасывает")
    if order != [f["key"] for f in schema]:
        problems.append("порядок зеркала расходится со схемой: секции карточки "
                        "переставлены относительно канона")
    widgets = dart_settings_widgets(settings_text)
    built = dart_settings_widgets_built(settings_text)
    transient_keys = [f["key"] for f in schema if f.get("transient")]
    if built is None:
        problems.append("settings.dart не имеет kSettingsWidgetsBuilt - страж не знает, "
                        "какие transient-виджеты построены: построенный виджет потерял "
                        "бы сверку, а карточка выглядела бы полной")
        covered = set(widgets)
    else:
        covered = set(widgets) | set(built)
    if covered != set(transient_keys):
        problems.append(f"transient-виджеты {sorted(covered ^ set(transient_keys))} не "
                        "покрыты: поле схемы без виджета и без заглушки человек не "
                        "увидит молча")
    if built is not None:
        overlap = sorted(set(widgets) & set(built))
        if overlap:
            problems.append(f"виджеты {overlap} названы построенными и заглушками "
                            "одновременно - заглушка пряжет реальную карточку")
        for key in built:
            if f"entry['key'] == '{key}'" not in settings_text:
                problems.append(f"виджет {key} назван построенным, но карточка не "
                                "встраивает его ветку - поле схемы не видно молча")
    secret_keys = set(settings_module.SECRET_KEYS)
    if "entry['hidden'] == true" not in settings_text:
        problems.append("карточка не пропускает hidden-поля схемы текстом - "
                        "скрытые поля рисовались бы как настройки")
    if "access.has(kSettingsScope)" not in settings_text:
        problems.append("карточка не подписывает право записи (server_config) до "
                        "запроса - вызов без права ушёл бы на сервер молча")
    for entry in fields:
        key = entry.get("key", "")
        src = by_key.get(key)
        if src is None:
            continue
        if entry.get("type") != src["type"]:
            problems.append(f"поле {key}: тип зеркала {entry.get('type')!r} != "
                            f"схема {src['type']!r} - карточка рисует не тот контрол")
        if entry.get("section", "") != src["section"]:
            problems.append(f"поле {key}: секция зеркала {entry.get('section')!r} "
                            f"!= схема {src['section']!r}")
        if entry.get("label", "") != src["label"]:
            problems.append(f"поле {key}: подпись зеркала {entry.get('label')!r} "
                            f"!= схема {src['label']!r}")
        if bool(entry.get("hidden")) != bool(src.get("hidden")):
            problems.append(f"поле {key}: флаг hidden разошёлся со схемой - "
                            "скрытое поле видно или видимое скрыто молча")
        if bool(entry.get("transient")) != bool(src.get("transient")):
            problems.append(f"поле {key}: флаг transient разошёлся со схемой - "
                            "виджет рисовался бы как настройка (пишется в файл)")
        if entry.get("secret") and key not in secret_keys:
            problems.append(f"поле {key}: зеркало называет его секретом, которого "
                            "нет в settings.SECRET_KEYS - признак «установлен» "
                            "выдуман")
        if key in secret_keys and not entry.get("secret"):
            problems.append(f"поле {key}: секретный ключ без флага secret - "
                            "карточка показала бы значение, которое бэкенд "
                            "скрывает (settings.as_public)")
        if src.get("transient"):
            if src["type"] not in WIDGET_TYPES:
                problems.append(f"поле {key}: transient-тип {src['type']} карточка "
                                "не умеет рисовать")
            if src["type"] == "action":
                if entry.get("action") != src.get("action"):
                    problems.append(f"виджет {key}: действие зеркала "
                                    f"{entry.get('action')!r} != схема "
                                    f"{src.get('action')!r} - карточка вызвала бы "
                                    "не то действие (app/settings_schema.py)")
                if entry.get("actionLabel") != src.get("action_label"):
                    problems.append(f"виджет {key}: подпись кнопки зеркала "
                                    f"{entry.get('actionLabel')!r} != схема "
                                    f"{src.get('action_label')!r} - человек читал бы "
                                    "не то действие")
            if built is not None and key in built:
                # Построенный виджет: волну называть не должен - его встройка
                # и тексты сверяются отдельно (serve_problems для доступа).
                continue
            if not re.search(r"волна W\d", widgets.get(key, "")):
                problems.append(f"виджет {key} не называет волну: человек не "
                                "знает, когда карточка появится")
            continue
        if src.get("hidden"):
            continue
        if src["type"] == "choice":
            expected = [list(pair) for pair in src["choices"]]
            if entry.get("choices") != expected:
                problems.append(f"поле {key}: список значений зеркала "
                                f"{entry.get('choices')} != схема {expected}")
            if entry.get("default") != src["default"]:
                problems.append(f"поле {key}: дефолт зеркала "
                                f"{entry.get('default')!r} != схема "
                                f"{src['default']!r}")
        elif src["type"] == "bool":
            if entry.get("default") is not src["default"]:
                problems.append(f"поле {key}: bool-умолчание зеркала "
                                f"{entry.get('default')!r} != схема "
                                f"{src['default']!r} - флажок стартовал бы не тем "
                                "значением")
        elif src["type"] == "int":
            if entry.get("default") != src["default"]:
                problems.append(f"поле {key}: дефолт зеркала "
                                f"{entry.get('default')!r} != схема "
                                f"{src['default']!r}")
            for bound in ("min", "max"):
                if entry.get(bound) != src.get(bound):
                    problems.append(f"поле {key}: граница {bound} зеркала "
                                    f"{entry.get(bound)!r} != схема "
                                    f"{src.get(bound)!r} - запись вне границы "
                                    "прошла бы без подписи")
        elif src["type"] == "str":
            if entry.get("default") != src["default"]:
                problems.append(f"поле {key}: дефолт зеркала "
                                f"{entry.get('default')!r} != схема "
                                f"{src['default']!r}")
    def find_field(name):
        return next((f for f in fields if f.get("key") == name), None)

    strict = find_field("mesh_strict")
    if strict is not None and strict.get("default") is not False:
        problems.append("mesh_strict в зеркале не выключен (схема: False) - снимок "
                        "окна включал бы strict молча")
    theme_entry = find_field("theme")
    if theme_entry is not None:
        if theme_entry.get("choices") != [list(pair) for pair in themes.labels()]:
            problems.append("поле theme: список тем зеркала разошёлся с "
                            "themes.labels() - один источник тем нарушен")
        if theme_entry.get("default") != themes.DEFAULT_THEME:
            problems.append("поле theme: дефолт зеркала не themes.DEFAULT_THEME")
    font_entry = find_field("font_family")
    if font_entry is not None:
        if font_entry.get("choices") != [list(pair) for pair in themes.font_labels()]:
            problems.append("поле font_family: список семейств зеркала разошёлся с "
                            "themes.font_labels()")
        if font_entry.get("default") != themes.FONT_DEFAULT:
            problems.append("поле font_family: дефолт зеркала не themes.FONT_DEFAULT")
    lang_entry = find_field("language")
    if lang_entry is not None:
        if lang_entry.get("choices") != [list(pair) for pair in i18n.languages()]:
            problems.append("поле language: список языков зеркала разошёлся с "
                            "i18n.languages()")
        if lang_entry.get("default") != i18n.DEFAULT_LANGUAGE:
            problems.append("поле language: дефолт зеркала не i18n.DEFAULT_LANGUAGE")
    return problems


# -- карточка видео (W2, шаг 3): подписи, статусы, права и тексты ---------------

def _detail_kv_block(js_text: str) -> str:
    start = js_text.find("function openDetail(")
    if start < 0:
        raise AssertionError("в ui_src/app.js нет openDetail - сверка карточки "
                             "потеряла источник")
    end = js_text.find("<dl class=\"kv\">", start)
    if end < 0:
        raise AssertionError("в ui_src/app.js openDetail не строит kv-блок - "
                             "список подписей не найден")
    return js_text[start:end]


def _actions_block(js_text: str) -> str:
    start = js_text.find("var actions = [];")
    if start < 0:
        raise AssertionError("в ui_src/app.js openDetail не строит ряд действий - "
                             "сверка действий потеряла источник")
    end = js_text.find("if (actions.length)", start)
    if end < 0:
        raise AssertionError("в ui_src/app.js openDetail не завершает ряд действий")
    return js_text[start:end]


def js_card_labels(js_text: str | None = None) -> list[str]:
    """Подписи kv карточки в порядке `add(...)` из openDetail (app.js:3581+)."""
    text = js_text if js_text is not None else JS.read_text(encoding="utf-8")
    return re.findall(r'add\("([^"]+)"', _detail_kv_block(text))


def dart_card_labels(card_text: str) -> list[str]:
    match = re.search(r"const List<String> kCardLabels = <String>\[(.*?)\];",
                      card_text, flags=re.S)
    if not match:
        raise AssertionError("в video_card.dart нет kCardLabels - список подписей "
                             "карточки Flutter потерян")
    return re.findall(r"'([^']*)'", match.group(1))


def _dart_map(text: str, name: str, source: str = "video_card.dart") -> dict[str, str]:
    """Карта `Map<String, String>` из Dart-ассета: подпись -> текст.

    Значение в Dart пишется несколькими соседними литералами (перенос строк
    для читаемости), поэтому собираются все литералы до следующего ключа:
    иначе сверка «называет волну» смотрела бы только первый фрагмент и
    отказывала на целой фразе (найдено фактом прогона стража). Ключ и значение
    могут быть именем `const String` (kToolbarScopes ссылается на подписи
    панели) - имя разворачивается в его текст (факт прогона: карта читалась
    пустой).
    """
    match = re.search(
        rf"const Map<String, String> {name} = <String, String>\{{(.*?)\}};",
        text, flags=re.S)
    if not match:
        raise AssertionError(f"в {source} нет {name} - карта потеряна, "
                             "сверка не имеет источника")
    block = _strip_comments(match.group(1))
    consts = _dart_string_consts(text)
    tokens = [(m.group(0), m.end()) for m in
              re.finditer(r"'[^']*'|[A-Za-z_][A-Za-z0-9_]*", block)]
    out: dict[str, str] = {}
    index = 0
    while index < len(tokens):
        key_tok, end = tokens[index]
        if ":" not in block[end:end + 3]:
            index += 1
            continue
        parts: list[str] = []
        scan = index + 1
        while scan < len(tokens):
            nxt_tok, nxt_end = tokens[scan]
            if ":" in block[nxt_end:nxt_end + 3]:
                break
            parts.append(_dart_entry(text, nxt_tok, consts, source))
            scan += 1
        out[_dart_entry(text, key_tok, consts, source)] = "".join(parts)
        index = scan
    return out


def dart_card_not_built(card_text: str) -> dict[str, str]:
    return _dart_map(card_text, "kCardFieldsNotBuilt")


def dart_actions_not_built(card_text: str) -> dict[str, str]:
    return _dart_map(card_text, "kCardActionsNotBuilt")


def _label_from(middle: str) -> str:
    """Метка кнопки: текст перед `</button>`. Канон доклеивает метку отдельной
    строкой (`data-detail="play">' + "Открыть</button>")`), поэтому берётся
    хвост после последнего кавычки/`>` - разметка отбрасывается.
    """
    tail = middle.split('"')[-1]
    return tail.lstrip(">").strip()


def js_action_labels(js_text: str | None = None) -> list[tuple[str, str]]:
    """Действия канона: (имя data-detail, подпись кнопки) в порядке push."""
    text = js_text if js_text is not None else JS.read_text(encoding="utf-8")
    block = _actions_block(text)
    found = re.findall(r'data-detail="([a-z0-9_-]+)"([\s\S]*?)</button>', block)
    if not found:
        raise AssertionError("в ui_src/app.js openDetail не нашёл ни одной кнопки "
                             "ряда действий - источник сверки пуст")
    return [(name, _label_from(middle)) for name, middle in found]


def dart_card_actions(card_text: str) -> list[tuple[str, str, str]]:
    match = re.search(
        r"const List<\(\{String label, String scope, String target\}\)>\s*"
        r"kCardActions\s*=\s*<\(\{String label, String scope, String target\}\)>\[(.*?)\];",
        card_text, flags=re.S)
    if not match:
        raise AssertionError("в video_card.dart нет kCardActions - список "
                             "действий Flutter потерян")
    return [tuple(part) for part in re.findall(
        r"\(\s*label:\s*'([^']*)',\s*scope:\s*'([^']*)',\s*target:\s*'([^']*)'\s*\)",
        match.group(1))]


def _dart_list(text: str, name: str) -> list[str]:
    match = re.search(rf"const List<String> {name} =\s*<String>\[(.*?)\];",
                      text, flags=re.S)
    if not match:
        raise AssertionError(f"в video_card.dart нет {name} - список статусов потерян")
    return re.findall(r"'([a-z_]+)'", match.group(1))


def dart_status_lists(card_text: str) -> dict[str, list[str]]:
    return {
        "download": _dart_list(card_text, "kDownloadStatuses"),
        "queue": _dart_list(card_text, "kQueueStatuses"),
        "playable": _dart_list(card_text, "kPlayableStatuses"),
        "mesh": _dart_list(card_text, "kMeshStatuses"),
    }


def js_status_guards(js_text: str | None = None) -> dict[str, list[str]]:
    """Статусы по действиям из канона: массивы `indexOf(data.status)` и пары
    `data.status === "..."` в порядке появления.

    Первый indexOf - «Скачать», второй - mesh; первые два `===` - «К очереди»,
    следующие два - «Открыть» (остальные `===` в этом блоке - отзыв mesh-копии,
    он проверяется на принадлежность скачанному статусу).
    """
    text = js_text if js_text is not None else JS.read_text(encoding="utf-8")
    block = _actions_block(text)
    indexed = [re.findall(r'"([a-z_]+)"', inner) for inner in
               re.findall(r"\[([^\]]*?)\]\s*\.indexOf\(data\.status\)", block)]
    if len(indexed) != 2:
        raise AssertionError(f"в ui_src/app.js найдено массивов статусов {len(indexed)}, "
                             "ожидается 2 (Скачать и mesh) - сверка потеряла источник")
    eq = re.findall(r'data\.status === "([a-z_]+)"', block)
    if len(eq) < 4:
        raise AssertionError(f"в ui_src/app.js пар `===` найдено {len(eq)}, "
                             "ожидается минимум 4 (очередь и плеер) - источник неполон")
    return {"download": indexed[0], "mesh": indexed[1],
            "queue": eq[:2], "playable": eq[2:4], "rest": eq[4:]}


def _select_columns(select_text: str) -> set[str]:
    """Имена колонок из SELECT: `id, kind, path`, `p.title`, `c.title AS channel`."""
    names = set()
    for part in select_text.split(","):
        part = part.strip()
        if not part:
            continue
        alias = re.search(r"\bAS\s+([a-z_]+)", part)
        if alias:
            names.add(alias.group(1))
            continue
        plain = re.match(r"(?:[a-z_]+\.)?([a-z_]+)", part)
        if plain:
            names.add(plain.group(1))
    return names


def _table_columns(db_src: str, table: str) -> set[str]:
    """Колонки таблицы из схемы db.py: строки `name TYPE` внутри CREATE."""
    match = re.search(
        rf"CREATE TABLE IF NOT EXISTS {table} \(([\s\S]*?)\n        \);", db_src)
    if not match:
        return set()
    return set(re.findall(r"^\s+([a-z_]+)\s+[A-Z]", match.group(1), flags=re.M))


def repo_detail_fields() -> set[str]:
    """Поля, которые отдаёт `repo.video_detail`: колонки videos (`v.*`) - из
    схемы db.py (CREATE videos, videos_v2) и колонок, добавленных `_add_column`
    и миграциями; алиасы SELECT, производные ключи и колонки files/playlists.
    """
    repo_src = REPO.read_text(encoding="utf-8")
    db_src = DB.read_text(encoding="utf-8")
    columns = (_table_columns(db_src, "videos")
               | _table_columns(db_src, "videos_v2")
               | set(re.findall(r'_add_column\(\s*conn,\s*"videos",\s*"([a-z_]+)\s+', db_src))
               | set(re.findall(r"ADD COLUMN\s*\n?\s*\"?([a-z_]+)\s+[A-Z]", db_src)))
    if not columns:
        raise AssertionError("в app/db.py не разобраны колонки videos - список "
                             "полей карточки потерян (v.* не разбор)")
    start = repo_src.find("def video_detail(")
    if start < 0:
        raise AssertionError("в app/repo.py нет video_detail - источник карточки потерян")
    block = repo_src[start:start + 1200]
    derived = set(re.findall(r'data\["([a-z_]+)"\]', block))
    main = re.search(r"SELECT ([\s\S]*?) FROM videos", block)
    aliases = _select_columns(main.group(1)) if main else set()
    files = re.search(r"SELECT ([\s\S]*?) FROM files", block)
    file_cols = _select_columns(files.group(1)) if files else set()
    playlists = re.search(r"SELECT ([\s\S]*?) FROM playlist_items", block)
    playlist_cols = _select_columns(playlists.group(1)) if playlists else set()
    return columns | derived | aliases | {"raw_json"} | file_cols | playlist_cols


def audio_meta_keys() -> set[str]:
    """Ключи меток аудио-файла: что пишет app/audio.py в format_json."""
    text = AUDIO.read_text(encoding="utf-8")
    keys = set(re.findall(r'meta\["([a-z_]+)"\]', text))
    probe_start = text.find("def probe(")
    if probe_start >= 0:
        probe_block = text[probe_start:text.find("def ", probe_start + 4)]
        probe_out = re.search(r"out = \{([\s\S]*?)\}", probe_block)
        if probe_out:
            keys |= set(re.findall(r'"([a-z_]+)":', probe_out.group(1)))
    tags = re.search(r"for key in \(([\s\S]*?)\)", text)
    if tags:
        keys |= set(re.findall(r'"([a-z_]+)"', tags.group(1)))
    return keys


def dart_card_reads(card_text: str) -> tuple[set[str], set[str], set[str]]:
    """Ключи, которые карточка читает: из ответа `get_video`, из записей `files`
    и из меток `format_json`.
    """
    data = set(re.findall(r"data\['([a-z_]+)'\]", card_text))
    files = set(re.findall(r"file\['([a-z_]+)'\]", card_text))
    audio = set(re.findall(r"audio\['([a-z_]+)'\]", card_text))
    return data, files, audio


def status_vocabulary() -> set[str]:
    """Статусы строки видео: список CHECK из схемы videos_v2 (app/db.py) плюс
    подписи реестра STATUS_LABELS (app/repo.py).

    `detached` есть в CHECK, но не в STATUS_LABELS: для него подпись читается
    текстом статуса как есть (repo.py: `STATUS_LABELS.get(status, status)`), и
    экран называет это своей подписью «статус: ...» - это не выдуманный статус,
    поэтому словарь включает оба источника, а не только подписи.
    """
    db_src = DB.read_text(encoding="utf-8")
    repo_src = REPO.read_text(encoding="utf-8")
    checks = re.findall(r"CHECK \(status IN \(([\s\S]*?)\)\)", db_src)
    if not checks:
        raise AssertionError("в app/db.py нет CHECK статуса videos - словарь "
                             "статусов потерян")
    names = {name for block in checks for name in re.findall(r"'([a-z_]+)'", block)}
    labels = re.search(r"STATUS_LABELS = \{(.*?)\n\}", repo_src, flags=re.S)
    if not labels:
        raise AssertionError("в app/repo.py нет STATUS_LABELS - реестр подписей потерян")
    return names | set(re.findall(r'"([a-z_]+)":', labels.group(1)))


def card_problems(card_text: str | None = None) -> list[str]:
    """Карточка Flutter сверена с JS-каноном, сервером и реестром полей.

    Порядок подписей kv - из openDetail; подписи, которые Flutter не рисует,
    обязаны быть в kCardFieldsNotBuilt и называть волну; действия канона -
    либо построены (подпись, право и цель совпадают со SCOPE_OF), либо
    названы не построенными (волна или «нативная цель»); списки статусов
    совпадают с guard-ами канона и существуют в STATUS_LABELS; поля читаются
    только те, что отдаёт video_detail (app/repo.py), а метки аудио - те, что
    пишет app/audio.py.
    """
    card = (card_text if card_text is not None
            else (LIB / "video_card.dart").read_text(encoding="utf-8"))
    js_text = JS.read_text(encoding="utf-8")
    problems = []
    labels = js_card_labels(js_text)
    not_built = dart_card_not_built(card)
    got_labels = dart_card_labels(card)
    expected = [label for label in labels if label not in not_built]
    if got_labels != expected:
        problems.append(f"подписи карточки Flutter {got_labels[:6]}... != канон "
                        f"openDetail {expected[:6]}... (всего {len(expected)}): два "
                        "клиента рисуют разные поля и в разных порядке")
    missing = sorted(set(labels) - set(got_labels) - set(not_built))
    if missing:
        problems.append(f"карточка Flutter не рисует и не называет подписи {missing} - "
                        "поле канона показано молча (пустая карточка выглядит успехом)")
    extra = sorted(set(not_built) - set(labels))
    if extra:
        problems.append(f"kCardFieldsNotBuilt держит подписи вне канона: {extra}")
    for label, text in not_built.items():
        if not re.search(r"волна W\d", text):
            problems.append(f"поле {label} не называет волну: человек не знает, "
                            "когда оно появится")
    js_actions = js_action_labels(js_text)
    built = dart_card_actions(card)
    actions_not_built = dart_actions_not_built(card)
    js_labels = [label for _name, label in js_actions]
    built_labels = [label for label, _scope, _target in built]
    if built_labels != [label for label in js_labels if label in built_labels]:
        problems.append(f"порядок построенных действий Flutter {built_labels} != канон "
                        f"{js_labels}: первичная кнопка в DOM слева - её кладёт первым app.js")
    unknown = sorted(set(built_labels) - set(js_labels))
    if unknown:
        problems.append(f"Flutter шлёт действия {unknown}, которых нет в каноне openDetail")
    unnamed = sorted(set(js_labels) - set(built_labels) - set(actions_not_built))
    if unnamed:
        problems.append(f"действия канона {unnamed} не построены и не названы: экран "
                        "выглядит полным, а кнопки отсутствуют молча")
    extra_actions = sorted(set(actions_not_built) - set(js_labels))
    if extra_actions:
        problems.append(f"kCardActionsNotBuilt держит подписи вне канона: {extra_actions}")
    for label, text in actions_not_built.items():
        if not re.search(r"волна W\d|нативная цель", text):
            problems.append(f"действие {label} не называет волну или нативную цель: "
                            "отсутствующая кнопка без причины")
    # Блоки карточки, кроме ряда действий: обложка, редактор пометок, raw_json.
    # Блок либо построен (kCardBlocksBuilt), либо назван остатком с волной
    # (kCardBlocksNotBuilt) - обе карты читаются, чтобы «построен» и
    # «не построен» не числились одновременно.
    js_blocks = [name for name in ("detailThumbHtml", "detailMarksHtml", "raw_json")
                 if name in js_text]
    if len(js_blocks) != 3:
        problems.append(f"в ui_src/app.js не найдены блоки карточки {js_blocks} - "
                        "сверка состава карточки потеряла источник")
    blocks_built = set(dart_string_list(card, "kCardBlocksBuilt", "video_card.dart"))
    blocks = _dart_map(card, "kCardBlocksNotBuilt")
    missing_blocks = sorted(set(js_blocks) - blocks_built - set(blocks))
    if missing_blocks:
        problems.append(f"карточка Flutter не строит и не называет блоки {missing_blocks} - "
                        "часть карточки канона отсутствует молча")
    both_blocks = sorted(blocks_built & set(blocks))
    if both_blocks:
        problems.append(f"блоки {both_blocks} названы построенными (kCardBlocksBuilt) и "
                        "непостроенными (kCardBlocksNotBuilt) одновременно - "
                        "состояние карточки противоречит само себе")
    extra_blocks = sorted(set(blocks) - set(js_blocks))
    if extra_blocks:
        problems.append(f"kCardBlocksNotBuilt держит имена вне канона: {extra_blocks}")
    extra_built = sorted(blocks_built - set(js_blocks))
    if extra_built:
        problems.append(f"kCardBlocksBuilt держит имена вне канона: {extra_built}")
    for name, text in blocks.items():
        if not re.search(r"волна W\d", text):
            problems.append(f"блок {name} не называет волну: человек не знает, "
                            "когда он появится")
    scope_names = {scope for _label, scope, _target in built if scope}
    unknown_scopes = sorted(scope_names - set(scopes.SCOPES))
    if unknown_scopes:
        problems.append(f"карточка требует скоупы {unknown_scopes}, которых нет в "
                        "app/http/scopes.py SCOPES - сервер никогда не выдаёт такое право")
    for label, scope, target in built:
        if target:
            required = scopes.scope_for(target)
            if required is None:
                problems.append(f"действие {label}: цель {target} не экспортируется по "
                                "HTTP (SCOPE_OF её нет) - клиент шлёт цель, которой нет")
            elif required != scope:
                problems.append(f"действие {label}: Flutter подписывает право {scope}, "
                                f"а сервер требует {required} для {target} - кнопка "
                                "пройдёт с отказом 403, который клиент не предсказал")
        elif scope == "watch":
            # Право на байты решает маршрут, не метод: SCOPE_OF его не содержит.
            if scopes.scope_for("watch") is not None:
                problems.append("SCOPE_OF имеет цель 'watch': право на байты "
                                "перестало быть маршрутным (media.py/hls.py)")
            if 'scope="watch"' not in MEDIA.read_text(encoding="utf-8"):
                problems.append("app/http/media.py не требует право watch - карточка "
                                "подписывает отказ по праву, которого сервер не проверяет")
    statuses = dart_status_lists(card)
    guards = js_status_guards(js_text)
    for name in ("download", "queue", "playable", "mesh"):
        if statuses[name] != guards[name]:
            problems.append(f"статусы {name}: Flutter {statuses[name]} != канон "
                            f"{guards[name]} - кнопка появляется на чужом статусе")
    for status in guards.get("rest", []):
        if status not in statuses["playable"]:
            problems.append(f"канон сравнивает статус {status} вне списков Flutter - "
                            "сверка потеряла часть guard-а")
    known = status_vocabulary()
    invented = sorted({status for list_ in statuses.values() for status in list_} - known)
    if invented:
        problems.append(f"карточка держит статусы {invented}, которых нет в словаре "
                        "статусов сервера (CHECK videos и STATUS_LABELS): подпись "
                        "строки выдумана")
    allowed = repo_detail_fields()
    data_keys, file_keys, audio_keys = dart_card_reads(card)
    playlist_keys = set(re.findall(r"playlist\['([a-z_]+)'\]", card))
    bad_data = sorted(data_keys - allowed)
    if bad_data:
        problems.append(f"карточка читает поля {bad_data}, которых не отдаёт "
                        "repo.video_detail - поле выдумано клиентом")
    bad_files = sorted(file_keys - allowed)
    if bad_files:
        problems.append(f"карточка читает записи files с ключами {bad_files}, которых "
                        "нет в SELECT files - путь файла выдуман")
    bad_playlists = sorted(playlist_keys - allowed)
    if bad_playlists:
        problems.append(f"карточка читает плейлисты с ключами {bad_playlists}, которых "
                        "нет в SELECT playlist_items - позиция и уборка выдуманы")
    bad_audio = sorted(audio_keys - audio_meta_keys())
    if bad_audio:
        problems.append(f"карточка читает метки format_json {bad_audio}, которых не "
                        "пишет app/audio.py - метки файла выдуманы")
    return problems


# -- проводка прав и адреса страницы плеера --------------------------------------

def route_problems(client_text: str | None = None) -> list[str]:
    """GET /whoami и GET /watch/<id>: тот же путь, что у браузерного клиента и
    сервера; тексты отказа - значения из словаря бэкенда (app/i18n.py).
    """
    client = (client_text if client_text is not None
              else (LIB / "api_client.dart").read_text(encoding="utf-8"))
    access_text = (LIB / "access.dart").read_text(encoding="utf-8")
    js_text = JS.read_text(encoding="utf-8")
    server_src = SERVER.read_text(encoding="utf-8")
    problems = []
    if "https://$host:$port/whoami" not in client:
        problems.append("api_client.dart: GET /whoami не построен - клиент не знает "
                        "права ключа и подписывает цели наугад (ui_src/app.js: fetchAccess)")
    if 'httpBaseUrl() + "/whoami"' not in js_text:
        problems.append("ui_src/app.js не читает /whoami - сверка прав потеряла источник")
    if 'path == "/whoami"' not in server_src:
        problems.append("app/http/server.py не отвечает на /whoami - клиент ходит в маршрут, "
                        "которого нет")
    if "watchUrl" not in client or "/watch/$videoId" not in client:
        problems.append("api_client.dart: адрес /watch/<id> не построен - карточка "
                        "не имеет пути к плееру")
    if 'httpBaseUrl() + "/watch/" + id' not in js_text:
        problems.append("ui_src/app.js не ходит на /watch/<id> - сверка пути плеера "
                        "потеряла источник")
    if 'path.startswith("/watch/")' not in server_src:
        problems.append("app/http/server.py не принимает /watch/ - Flutter открыл бы "
                        "адрес, которого сервер не обслуживает")
    if i18n.t("http.scope", "ru") != dart_text_constant(access_text, "kScopeDeniedText",
                                                        "access.dart"):
        problems.append("access.dart: текст отказа по праву не равен i18n http.scope - "
                        "клиент называет причину словами, которых сервер не выдаёт")
    if i18n.t("http.pairing", "ru") != dart_text_constant(access_text, "kUnpairedText",
                                                          "access.dart"):
        problems.append("access.dart: текст «не привязан» не равен i18n http.pairing - "
                        "401 подписан выдуманным текстом")
    return problems


def dart_text_constant(text: str, name: str, source: str) -> str:
    """Значение строковой константы Dart. Соседние литералы через перенос
    строки (и через `+`) склеиваются так же, как их склеивает Dart: подпись
    канона длиной в две строки сверяется целиком, а не первой частью."""
    match = re.search(rf"const String {name} =\s*((?:r?'[^']*'\s*\+?\s*)+);", text)
    if not match:
        raise AssertionError(f"в {source} нет константы {name} - текст сверки потерян")
    value = "".join(re.findall(r"r?'([^']*)'", match.group(1)))
    # Raw-литералы (`r'...'`) лежат в значении как есть; обычные литералы
    # расшифровываются: сверка сравнивает значения, а не запись в исходнике.
    if "r'" not in match.group(1):
        value = re.sub(r"\\([\\nrt'])", lambda m: _JS_ESCAPES[m.group(1)], value)
    return value


def dart_string_list(text: str, name: str, source: str) -> list[str]:
    """Список или набор строковых констант Dart (`List<String>` / `Set<String>`)."""
    match = re.search(rf"(?:const )?(?:List|Set)<String> {name} =\s*<String>\[(.*?)\];",
                      text, flags=re.S)
    if match is None:
        match = re.search(rf"(?:const )?(?:List|Set)<String> {name} =\s*<String>\{{(.*?)\}};",
                          text, flags=re.S)
    if match is None:
        raise AssertionError(f"в {source} нет списка {name} - сверка потеряла источник")
    return re.findall(r"'([^']*)'", match.group(1))


def _js_body(js: str, name: str) -> str:
    """Тело функции JS по имени (для сверки порядка подписей)."""
    match = re.search(rf"function {name}\s*\([^)]*\)\s*\{{", js)
    if not match:
        raise AssertionError(f"в ui_src/app.js нет функции {name} - канон потерял источник")
    depth = 0
    start = match.end() - 1
    for index in range(start, len(js)):
        if js[index] == "{":
            depth += 1
        elif js[index] == "}":
            depth -= 1
            if depth == 0:
                return js[start:index + 1]
    raise AssertionError(f"в ui_src/app.js тело {name} не закрыто")


def _dart_body(text: str, name: str, source: str) -> str:
    """Тело функции/метода Dart по имени (для сверки порядка подписей и
    проводки одного маршрута). Возвращаемый тип и `async` не обязательны."""
    match = re.search(rf"(?:^|\s)(?:[\w<>,?\s]+\s+)?{name}\s*\([^)]*\)\s*(?:async\s*)?\{{",
                      text)
    if not match:
        raise AssertionError(f"в {source} нет функции {name} - зеркало потеряло подпись")
    depth = 0
    start = match.end() - 1
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    raise AssertionError(f"в {source} тело {name} не закрыто")


def canon_texts_problems(card_text: str | None = None) -> list[str]:
    """Тексты канона карточки (нет хранилищ, нет носителя, ответ очереди) -
    те же строки, что печатает ui_src/app.js.
    """
    card = (card_text if card_text is not None
            else (LIB / "video_card.dart").read_text(encoding="utf-8"))
    js_text = JS.read_text(encoding="utf-8")
    problems = []
    for name, needle in (("kNoStoragesText", "нет хранилищ - добавьте в настройках"),
                         ("kNoMediaText", " (нет носителя)"),
                         ("kEnqueuedText", "В очередь поставлено: ")):
        if needle not in js_text:
            problems.append(f"ui_src/app.js не содержит текст {needle!r} - сверка "
                            "потеряла источник канона")
        if dart_text_constant(card, name, "video_card.dart") != needle:
            problems.append(f"video_card.dart: {name} != канон app.js ({needle!r}) - "
                            "два клиента называют одно состояние разными словами")
    return problems


# -- карточка доступа по HTTPS (W3b, шаг 2): тексты, право, гейт §5/§7 и /pair ----

SERVE_FILE = LIB / "serve_card.dart"

# Каждая подпись карточки - значение из словаря бэкенда (app/i18n.py): клиент
# называет состояние словами сервера, а не своими (константа без пары в
# словаре - выдуманный текст, и страж её называет).
SERVE_TEXT_KEYS = {
    "kServeRefresh": "serve.refresh",
    "kServePending": "serve.pending",
    "kPairBegin": "pair.begin",
    "kPairSubmit": "pair.submit",
    "kPairCodePh": "pair.code.ph",
    "kPairCodeLabel": "pair.code.label",
    "kPairNote": "pair.note",
    "kPairRunning": "pair.running",
    "kPairDown": "pair.down",
    "kPairAddress": "pair.address",
    "kPairMode": "pair.mode",
    "kPairConsentOn": "pair.consent_on",
    "kPairConsentOff": "pair.consent_off",
    "kPairAllowNone": "pair.allow_none",
    "kPairKeys": "pair.keys",
    "kPairKeysNone": "pair.keys_none",
    "kPairRevoke": "pair.revoke",
    "kPairCodeActive": "pair.code.active",
    "kPairCodeNone": "pair.code.none",
    "kPairCodeExpires": "pair.code.expires",
    "kPairCodeDigits": "pair.code.digits",
    "kPairCodeWords": "pair.code.words",
    "kPairAttempts": "pair.attempts",
    "kAccessGranted": "access.granted",
    "kPairPairing": "pair.pairing",
    "kPairEmpty": "http.pair_empty",
    "kTokensRevoked": "http.tokens_revoked",
    "kExposeTitle": "expose.title",
    "kExposeText": "expose.text",
    "kExposeDpi": "expose.dpi",
    "kExposeCheck": "expose.check",
    "kExposeDenied": "expose.denied",
    "kPairCodeLocal": "http.pair_code_local",
    "kExposeConsentRemote": "http.expose_consent",
    "kRightsPending": "access.unknown",
}

# Тексты, которые держит транспорт (api_client.dart), а не карточка.
SERVE_CLIENT_TEXT_KEYS = {"kBadJsonText": "http.bad_json"}

# Не тексты состояния: имя права сверяется со SCOPE_OF, а не со словарём.
SERVE_NON_TEXT_NAMES = {"kServeScope"}

# Порядок подписей caption - ровно тот же, что serveCaption в ui_src/app.js:
# части через « · ». Порядок разошёлся бы на экране сервера между двумя
# клиентами: человек читал бы разные сводки одного состояния.
SERVE_CAPTION_NAMES = ("kPairRunning", "kPairDown", "kPairAddress", "kPairMode",
                       "kPairConsentOn", "kPairConsentOff", "kPairAllowNone",
                       "kPairKeys", "kPairCodeActive", "kPairCodeExpires",
                       "kPairCodeNone", "kPairAttempts")

# Цели, которые карточка отправляет, и текст отказа окна-только (§5, §7).
SERVE_TARGETS = ("serve_state", "serve_pair_begin", "serve_consent_accept",
                 "serve_token_revoke")


def serve_problems(serve_text: str | None = None, client_text: str | None = None,
                   settings_text: str | None = None) -> list[str]:
    """Карточка «Доступ по HTTPS» (W3b, шаг 2) сверена с каноном: подписи -
    значения i18n, порядок caption - serveCaption из app.js, право целей -
    SCOPE_OF, цели окна-только - WINDOW_ONLY с гейтом loopback и текстом
    WINDOW_REASON, проводка привязки - POST /pair без ключа телом `[{code}]`,
    адрес «у этой машины» - LOOPBACK_HOSTS, согласие - галка до «Принять»
    (§3.8), значений токенов на экране нет (§8)."""
    if serve_text is None:
        if not SERVE_FILE.is_file():
            return ["serve_card.dart не построен: карточка доступа по HTTPS "
                    "(W3b, шаг 2) отсутствует - §5 и §7 у человека у сервера "
                    "не видны"]
        serve_text = SERVE_FILE.read_text(encoding="utf-8")
    client = (client_text if client_text is not None
              else (LIB / "api_client.dart").read_text(encoding="utf-8"))
    settings = (settings_text if settings_text is not None
                else SETTINGS_FILE.read_text(encoding="utf-8"))
    js_text = JS.read_text(encoding="utf-8")
    server_src = SERVER.read_text(encoding="utf-8")
    ctx_src = (ROOT / "app" / "http" / "context.py").read_text(encoding="utf-8")
    problems: list[str] = []

    # Тексты: каждая константа карточки названа ключом словаря и равна его ru.
    for name, key in SERVE_TEXT_KEYS.items():
        if not i18n.has(key):
            problems.append(f"i18n не имеет ключа {key} (константа {name}) - "
                            "сверка текста карточки потеряла источник бэкенда")
            continue
        if dart_text_constant(serve_text, name, "serve_card.dart") != i18n.t(key, "ru"):
            problems.append(f"serve_card.dart: {name} != i18n {key} - карточка "
                            "называет состояние словами, которых сервер не выдаёт")

    # Ни одна строковая константа карточки не стоит без пары в словаре:
    # выдуманный текст на клиенте = состояние, которого бэкенд не называет.
    declared = re.findall(r"const String (\w+) =\s*'[^']*", serve_text)
    orphan = sorted(set(declared) - set(SERVE_TEXT_KEYS) - SERVE_NON_TEXT_NAMES)
    if orphan:
        problems.append(f"serve_card.dart: константы {orphan} не имеют пары в таблице "
                        "сверки с i18n - клиент выдумал текст отказа или подписи (§8)")
    for name, key in SERVE_CLIENT_TEXT_KEYS.items():
        if not i18n.has(key):
            problems.append(f"i18n не имеет ключа {key} (константа {name}) - сверка "
                            "текста транспорта потеряла источник бэкенда")
            continue
        if dart_text_constant(client, name, "api_client.dart") != i18n.t(key, "ru"):
            problems.append(f"api_client.dart: {name} != i18n {key} - транспорт "
                            "называет битый ответ словами, которых сервер не выдаёт")

    # Право целей: та же карта, что отдаёт сервер.
    scope = dart_text_constant(serve_text, "kServeScope", "serve_card.dart")
    for target in SERVE_TARGETS:
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP (SCOPE_OF её "
                            "нет) - карточка шлёт цель, которой нет на сервере")
            continue
        if required != scope:
            problems.append(f"цель {target}: право карточки {scope!r} != SCOPE_OF "
                            f"{required!r} - вызов ушёл бы без подписанного права")
    if "kServeScope" not in serve_text or "access.has(kServeScope)" not in serve_text:
        problems.append("карточка доступа не подписывает право целей до запроса - "
                        "serve_* ушёл бы на сервер молча без проверки права")

    # Каждая цель карточки вызывается на клиенте: отсутствие вызова - молча
    # недоступный контрол (состояние, код, согласие или отзыв ключа).
    for target in SERVE_TARGETS:
        if f"'{target}'" not in serve_text:
            problems.append(f"serve_card.dart не вызывает цель {target} - человек у "
                            "сервера не имеет этого контрола (§5, §7, §8)")

    # Гейт «только у сервера» (§5, §7): цели из WINDOW_ONLY не отправляются с
    # чужого адреса и отказ назван текстом WINDOW_REASON из словаря.
    for target in sorted(scopes.WINDOW_ONLY):
        if target not in SERVE_TARGETS:
            problems.append(f"цель {target} окна-только не покрыта карточкой доступа "
                            "- человек у сервера не имеет её контрола")
            continue
        reason_key = scopes.WINDOW_REASON.get(target)
        if reason_key is None:
            problems.append(f"app/http/scopes.py не имеет WINDOW_REASON для {target} "
                            "- отказ окна-только не имеет текста источника")
            continue
        constant = next((name for name, key in SERVE_TEXT_KEYS.items() if key == reason_key),
                        None)
        if constant is None:
            problems.append(f"карточка доступа не держит константы с текстом {reason_key} "
                            f"(цель {target}) - отказ с чужого адреса назван молча")
            continue
        if not i18n.has(reason_key):
            problems.append(f"i18n не имеет ключа {reason_key} - отказ §5/§7 потерял источник")
            continue
        if dart_text_constant(serve_text, constant, "serve_card.dart") != i18n.t(reason_key, "ru"):
            problems.append(f"serve_card.dart: {constant} != i18n {reason_key} - отказ "
                            "окна-только назван выдуманным текстом")
    if serve_text.count("serverSideUi(access)") < 2:
        problems.append("карточка доступа не гейтит цели окна-только по человеку у "
                        "сервера (менее двух проверок serverSideUi) - значение кода "
                        "или согласие получил бы чужой адрес (§5, §7)")
    if "widget.facade.serverSideUi(access)" not in serve_text:
        problems.append("serve_card.dart не спрашивает фасад «у сервера» - гейт §5/§7 "
                        "реализован на клиенте без источника (app/http/context.py)")
    # Отказ окна-только назван в ветке цели: снятый гейт не должен выглядеть
    # как «кнопка работает» (молчания нет ни на чужом адресе, ни на отказе).
    # Подпись читается из словаря (l10n.dart): константа - fallback в том же
    # аргументе _notify, поэтому сверка ищет её внутри вызова, а не строкой
    # `_notify(kX)`.
    for target, reason_key in sorted(scopes.WINDOW_REASON.items()):
        constant = next((name for name, key in SERVE_TEXT_KEYS.items() if key == reason_key),
                        None)
        if constant is not None and not re.search(
                rf"_notify\([^;]*?\b{constant}\b", serve_text, flags=re.S):
            problems.append(f"serve_card.dart: цель {target} не называет отказ "
                            f"{constant} - с чужого адреса контрол молчал бы (§5, §7)")
    if "!widget.facade.httpMode || serverSide" not in serve_text:
        problems.append("serve_card.dart не прячет окна-только контролы у чужого адреса "
                        "(нет ветки !httpMode || serverSide) - кнопка кода и согласие "
                        "показались бы удалённому клиенту (канон serveWidget)")

    # Адрес «у этой машины»: тот же список, что у браузерного клиента и бэка.
    loopback = dart_string_list(client, "kLoopbackHosts", "api_client.dart")
    js_loopback_match = re.search(r"var LOOPBACK_HOSTS = \[(.*?)\];", js_text, flags=re.S)
    if js_loopback_match is None:
        problems.append("ui_src/app.js не имеет LOOPBACK_HOSTS - сверка адреса "
                        "«у сервера» потеряла источник (§5, §7)")
        js_loopback = []
    else:
        js_loopback = re.findall(r'"([^"]+)"', js_loopback_match.group(1))
    if loopback != js_loopback:
        problems.append(f"api_client.dart: kLoopbackHosts {loopback} != LOOPBACK_HOSTS "
                        f"ui_src/app.js {js_loopback} - два клиента решают «у сервера» "
                        "разными адресами (§5, §7)")
    ctx_loopback_match = re.search(r"LOOPBACK = \((.*?)\)", ctx_src, flags=re.S)
    if ctx_loopback_match is None:
        problems.append("app/http/context.py не имеет LOOPBACK - сверка адреса "
                        "серверной машины потеряла источник (§5)")
        ctx_loopback = []
    else:
        ctx_loopback = re.findall(r'"([^"]+)"', ctx_loopback_match.group(1))
    missing = sorted(set(ctx_loopback) - set(loopback))
    if missing:
        problems.append(f"api_client.dart: адреса бэка {missing} не в kLoopbackHosts - "
                        "окно этой машины отказало бы себе (§5)")
    if "access.has('server_config')" not in client:
        problems.append("api_client.dart: serverSideUi не проверяет право server_config "
                        "- loopback-адрес без права назван «у сервера» (§7)")
    if "httpMode" not in serve_text:
        problems.append("serve_card.dart не различает http-клиент и mock-окно - поле "
                        "кода показано там, где его некому вводить (канон serveWidget)")

    # Привязка: тот же маршрут, тело и отсутствие ключа, что у канона.
    try:
        pair_body = _dart_body(client, "pair", "api_client.dart")
    except AssertionError:
        pair_body = ""
        problems.append("api_client.dart: pair не построен - клиент не может принять "
                        "код, который показал человек у сервера (§5)")
    if pair_body:
        if "/pair" not in pair_body:
            problems.append("api_client.dart: pair не ходит на /pair - маршрут потерян")
        if "openUrl('POST'" not in pair_body:
            problems.append("api_client.dart: pair не POST - сервер отказывает привязку "
                            "подписью http.pair_post_only")
        if re.search(r"authorization", pair_body, flags=re.I):
            problems.append("api_client.dart: pair предъявляет ключ - привязка с "
                            "чужим ключом принялась бы вместо кода (§5)")
        if "{'code': code}" not in pair_body:
            problems.append("api_client.dart: форма тела pair не [{code}] - сервер "
                            "не разберёт код (app/http/server.py: _body)")
        if "adoptToken" not in pair_body and "adoptToken" not in serve_text:
            problems.append("выданный ключ не принимается после /pair - дальнейшие "
                            "вызовы идут со старым ключом, права не перечитаны (§8)")
    if 'base + "/pair"' not in js_text:
        problems.append("ui_src/app.js не ходит на /pair - сверка привязки потеряла источник")
    if "JSON.stringify([{ code: code }])" not in js_text:
        problems.append("ui_src/app.js не имеет канонного тела [{code}] - сверка формы "
                        "привязки потеряла источник")
    if 'path == "/pair"' not in server_src:
        problems.append("app/http/server.py не обслуживает /pair - Flutter открыл бы "
                        "маршрут, которого сервер не имеет")

    # Порядок подписей caption - тот же, что serveCaption канона.
    js_caption = _js_body(js_text, "serveCaption")
    js_keys = re.findall(r't\("([^"]+)"', js_caption)
    dart_caption = _dart_body(serve_text, "serveCaption", "serve_card.dart")
    dart_keys = []
    for name in re.findall(r"\b(k[A-Za-z]+)\b", dart_caption):
        if name in SERVE_TEXT_KEYS:
            dart_keys.append(SERVE_TEXT_KEYS[name])
    if dart_keys != js_keys:
        problems.append(f"serveCaption: порядок подписей Flutter {dart_keys} != канона "
                        f"app.js {js_keys} - человек у сервера читал бы другую сводку "
                        "того же состояния")

    # Диалог согласия: галка до «Принять» (§3.8, тот же legalDialog) и отказ
    # отправляет accept:false - согласие «не принято» записывается на сервере.
    if "CheckboxListTile" not in serve_text:
        problems.append("serve_card.dart: диалог §7 не имеет галки человека - согласие "
                        "принялось бы молча (§3.8)")
    if not re.search(r"onPressed:\s*checked\s*\?", serve_text):
        problems.append("serve_card.dart: «Принять» не держится disabled до галки - "
                        "тот же канон legal-accept disabled (index.html:624)")
    if "'accept': accept" not in serve_text:
        problems.append("serve_card.dart: проводка согласия не {accept} - сервер не "
                        "прочитал бы решение человека (app/gui.py: serve_consent_accept)")
    if "exitName: 'decline'" not in serve_text:
        problems.append("serve_card.dart: диалог согласия не ведёт вход на «Отклонить» "
                        "- дефолт §3.8 стал бы принятием")
    if "liveRegion: true" not in serve_text:
        problems.append("serve_card.dart: подпись состояния не live-region - AT не "
                        "прочитает изменение (канон serve-state aria-live=polite)")
    if re.search(r"\$token\b", serve_text) or "${token}" in serve_text:
        problems.append("serve_card.dart печатает значение выданного токена - §8: "
                        "на экране сервера видны метки и скоупы, не значения")
    if "adoptToken(token)" not in serve_text:
        problems.append("serve_card.dart не принимает ключ после привязки через фасад - "
                        "права перечитаны, но вызовы идут со старым значением")

    # Встройка в карточку настроек: виджет построен, заглушки его не пряжут.
    if "ServeAccessCard" not in settings:
        problems.append("settings.dart не встраивает ServeAccessCard - карточка "
                        "доступа не видна у человека у сервера (§5, §7)")
    if "import 'serve_card.dart'" not in settings:
        problems.append("settings.dart не импортирует serve_card.dart - встройка "
                        "карточки доступа потеряна")
    built = dart_string_list(settings, "kSettingsWidgetsBuilt", "settings.dart")
    stubs = dart_settings_widgets(settings)
    overlap = sorted(set(built) & set(stubs))
    if overlap:
        problems.append(f"settings.dart: виджеты {overlap} построены и имеют заглушку "
                        "одновременно - заглушка пряжет построенную карточку")
    return problems


# -- карточка хранилищ (W3b, шаг 3): тексты канона, права и два шага отвязки ---

STORAGES_FILE = LIB / "storages_card.dart"

# Подписи карточки, которые лежат в словаре бэкенка (app/i18n.py).
STORAGE_TEXT_KEYS = {
    "kStoragePathLabel": "storage.path.label",
    "kStoragePathApply": "storage.path.apply",
    "kStoragePathNone": "storage.path.none",
    "kStoragePathTip": "storage.path.tip",
    "kStorageAdd": "storage.add.label",
    "kStorageCheck": "storage.check.label",
    "kStorageClientNote": "storage.client.note",
}

# Строки канона виджета и его обработчиков (ui_src/app.js: storagesHtml,
# storage_*). Соседние литералы склеиваются: длинная подпись пишется частями.
STORAGE_JS_TEXTS = {
    "kStoragesEmpty":
        "Хранилищ нет. Добавьте папку, в которую будете скачивать и которую "
        "будем индексировать.",
    "kStorageEnableOn": "включить",
    "kStorageEnableOff": "отключить",
    "kStorageDefault": "по умолчанию",
    "kStorageDetach": "отвязать",
    "kStorageRestore": "вернуть",
    "kStorageForget": "забыть навсегда",
    "kStateAvailable": "доступно",
    "kStateUnavailable": "недоступно",
    "kStateDetached": "отвязано",
    "kNoMedium": "нет носителя",
    "kFreeSuffix": " свободно",
    "kNoSize": "—",
    "kChecking": "Проверяем…",
    "kMoved": "Переехало файлов: ",
    "kMovedPresent": ", найдено на месте: ",
    "kDetachedToastHead": "Отвязано «",
    "kDetachedToastRemoved": "»: забыто файлов ",
    "kKeptTrace": ", след остался",
    "kRestoredToast":
        "Возвращено - запустите переиндексацию, чтобы вернуть файлы",
    "kAlreadyAdded": "Это хранилище уже добавлено",
    "kAddedToast": "Хранилище добавлено: ",
    "kRestorePromptHead": "Папка уже была в библиотеке как «",
    "kRestorePromptTail":
        "».\n\nВернуть её? Файлы восстановятся при переиндексации, без перекачки.",
    "kRestoredNamedTail": "» возвращено - запустите переиндексацию",
    "kMovedPromptHead": "Это хранилище «",
    "kMovedPromptMiddle": "», но раньше оно лежало по другому пути:\n",
    "kMovedPromptTail":
        "\n\nУказать новый путь? Файлы перепривяжу, ничего не перекачивая.",
    "kForgetPrompt":
        "Удалить след папки совсем? Восстановить её после этого получится "
        "только обычной переиндексацией.",
    "kDetachPromptHead": "Отвязать «",
    "kDetachPromptFiles": "»?\n\nБудет забыто файлов: ",
    "kDetachPromptDetached": "\nВидео останется без файла («откреплено»): ",
    "kDetachPromptLocal":
        "\nБудут удалены как локальные (без площадочной личности): ",
    "kDetachPromptKept": "\nКопия в другом хранилище не пострадает: ",
    "kDetachPromptAsk": "\n\nОтвязать?",
    "kTracePrompt":
        "Оставить след папки?\n\nОК - оставить след: при следующем добавлении "
        "я узнаю папку и предложю вернуть её без перекачки.\nОтмена - забыть "
        "совсем: не останется ничего, восстановление будет только обычной "
        "переиндексацией.",
}

# Подписи кнопок диалога: канон спрашивает native confirm («ОК»/«Отмена»),
# Flutter читает имя ветки словами из того же текста - сверка ведёт
# регистронезависимое вхождение, а не равенство.
STORAGE_JS_LABELS = {
    "kTraceAccept": "оставить след",
    "kTraceDecline": "забыть совсем",
    "kForgetAccept": "удалить след",
}

# Имена, которые не являются текстом состояния: права и заметка карточки.
STORAGE_NON_TEXT_NAMES = {"kStorageScope", "kStorageReadScope", "kStoragesPending"}


_JS_ESCAPES = {"\\": "\\", "n": "\n", "r": "\r", "t": "\t",
               chr(39): chr(39), chr(34): chr(34)}


def js_flat(js: str) -> str:
    """Склейка соседних строковых литералов JS (`'a' + "b"` и переносы) и
    расшифровка escape-последовательностей (`\n` в исходнике - два символа,
    а в значении строки - перевод строки; `\\` - один символ). Длинная
    подпись канона читается целиком, а не первой частью."""
    flat = re.sub(r"(['\"])\s*\+\s*(['\"])", "", js)
    flat = re.sub(r"(['\"])\s*\n\s*(['\"])", "", flat)
    return re.sub(r"\\([\\nrt'\"])",
                  lambda m: _JS_ESCAPES[m.group(1)], flat)


def storages_problems(card_text: str | None = None,
                      settings_text: str | None = None) -> list[str]:
    """Карточка хранилищ (W3b, шаг 3) сверена с каноном: подписи - словарь
    бэкенка и строки ui_src/app.js, право мутаций - SCOPE_OF storage_*,
    право чтения - SCOPE_OF storages_list и storage_preview_detach, проводка
    `{id, enabled}`, `{id, path}`, `{id, keep_trace}` и `{path}`, пустой путь
    назван до запроса, отвязка спрашивает подсчёт до разрушительной цели,
    диалоги ведут вход на «Отклонить» (§3.8), проводника папки нет (§2, §4),
    непрочитанный список назван подписью, а не «Хранилищ нет»."""
    if card_text is None:
        if not STORAGES_FILE.is_file():
            return ["storages_card.dart не построен: карточка хранилищ "
                    "(W3b, шаг 3) отсутствует - §8: путь, доступность и "
                    "отвязка не видны у человека с правом sources"]
        card_text = STORAGES_FILE.read_text(encoding="utf-8")
    settings = (settings_text if settings_text is not None
                else SETTINGS_FILE.read_text(encoding="utf-8"))
    js_text = JS.read_text(encoding="utf-8")
    flat = js_flat(js_text)
    problems: list[str] = []

    for name, key in STORAGE_TEXT_KEYS.items():
        if not i18n.has(key):
            problems.append(f"i18n не имеет ключа {key} (константа {name}) - "
                            "сверка текста карточки хранилищ потеряла источник")
            continue
        if dart_text_constant(card_text, name, "storages_card.dart") != i18n.t(key, "ru"):
            problems.append(f"storages_card.dart: {name} != i18n {key} - карточка "
                            "называет состояние словами, которых сервер не выдаёт")

    for name, needle in STORAGE_JS_TEXTS.items():
        if needle not in flat:
            problems.append(f"ui_src/app.js не содержит текст {needle!r} - сверка "
                            "карточки хранилищ потеряла источник канона")
            continue
        if dart_text_constant(card_text, name, "storages_card.dart") != needle:
            problems.append(f"storages_card.dart: {name} != канон app.js "
                            f"({needle!r}) - два клиента называют одно состояние "
                            "разными словами")

    for name, needle in STORAGE_JS_LABELS.items():
        if needle.lower() not in flat.lower():
            problems.append(f"ui_src/app.js не содержит текст {needle!r} - сверка "
                            "имени ветки диалога потеряла источник канона")
            continue
        if needle.lower() not in dart_text_constant(card_text, name,
                                                    "storages_card.dart").lower():
            problems.append(f"storages_card.dart: {name} не называет ветку канона "
                            f"({needle!r}) - кнопка диалога обещала бы не то решение")

    declared = re.findall(r"const String (\w+) =\s*r?'[^']*", card_text)
    known = (set(STORAGE_TEXT_KEYS) | set(STORAGE_JS_TEXTS) | set(STORAGE_JS_LABELS)
             | STORAGE_NON_TEXT_NAMES)
    orphan = sorted(set(declared) - known)
    if orphan:
        problems.append(f"storages_card.dart: константы {orphan} не имеют пары в "
                        "таблицах сверки (i18n или строки app.js) - клиент выдумал "
                        "текст состояния (§8)")
    pending = dart_text_constant(card_text, "kStoragesPending", "storages_card.dart")
    if "storages_list" not in pending:
        problems.append("storages_card.dart: подпись «не прочитано» не называет цель "
                        "storages_list - пустота выглядела бы «Хранилищ нет» (§8)")
    if "Хранилищ нет" in pending:
        problems.append("storages_card.dart: подпись непрочитанного списка обещает "
                        "«Хранилищ нет» - молчание прочиталось бы пустым списком")

    # Права: мутации и чтение берутся из карты бэкенка, не с головы.
    write_scope = dart_text_constant(card_text, "kStorageScope", "storages_card.dart")
    read_scope = dart_text_constant(card_text, "kStorageReadScope",
                                    "storages_card.dart")
    for target in dart_string_list(card_text, "kStorageWriteTargets", "storages_card.dart"):
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - карточка "
                            "хранилищ шлёт цель, которой нет на сервере")
            continue
        if required != write_scope:
            problems.append(f"цель {target}: право карточки {write_scope!r} != "
                            f"SCOPE_OF {required!r} - запись ушла бы без подписанного права")
    for target in dart_string_list(card_text, "kStorageReadTargets", "storages_card.dart"):
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - чтение "
                            "списка хранилищ не имеет источника права")
            continue
        if required != read_scope:
            problems.append(f"цель {target}: право чтения {read_scope!r} != SCOPE_OF "
                            f"{required!r} - список читался бы без подписанного права")
    if "access.has(kStorageScope)" not in card_text:
        problems.append("карточка хранилищ не подписывает право sources до запроса - "
                        "запись чужой рукой ушла бы на сервер молча (§8)")
    if "access.has(kStorageReadScope)" not in card_text:
        problems.append("карточка хранилищ не подписывает право read до чтения "
                        "списка - отказ сервера не был бы назван до обращения")

    # Проводка канона (app/gui.py): формы тел те же, что у браузера.
    for needle, reason in (
        ("{'id': storage['id'], 'enabled': !enabled}",
         "проводка storage_enable не {id, enabled} - сервер не понял бы переключение"),
        ("{'id': storage['id'], 'path': path}",
         "проводка storage_set_path не {id, path} - путь не записался бы"),
        ("{'id': storage['id'], 'keep_trace': keepTrace}",
         "проводка storage_detach не {id, keep_trace} - след папки решался бы молча"),
        ("{'path': path}", "проводка storage_add не {path} - папка не добавлена бы"),
        ("{'id': storage['id']}",
         "проводка целей хранилищ не имеет {id} - сервер не понял бы, какую строку править"),
    ):
        if needle not in card_text:
            problems.append(f"storages_card.dart: {reason} (app/gui.py: storage_*)")
    if "'pick_folder'" in card_text or "путь…" in card_text:
        problems.append("storages_card.dart зовёт проводник папки - диалог папки "
                        "удалён с переложением запуска (§2, §4): цель отказана "
                        "«доступно только на сервере», а путь пишется текстом")
    if "kStoragePathTip" not in card_text:
        problems.append("карточка хранилищ не называет, что проводник решает сервер "
                        "(i18n storage.path.tip) - поле пути выглядело бы диалогом")
    apply_block = _dart_body(card_text, "_applyPath", "storages_card.dart")
    none_at = max(apply_block.find("kStoragePathNone"),
                  apply_block.find("_L10n.storagePathNone"))
    call_at = apply_block.find("'storage_set_path'")
    if none_at < 0:
        problems.append("storages_card.dart: пустой путь не назван вовсе - "
                        "пустое поле ушло бы на сервер молча (§8, канон 5110)")
    elif none_at > call_at:
        problems.append("storages_card.dart: пустой путь назван после запроса - "
                        "отказ должен звучать до обращения (§8, канон 5110)")
    detach_body = _dart_body(card_text, "_detach", "storages_card.dart")
    preview_block = detach_body.find("'storage_preview_detach'")
    detach_block = detach_body.find("'storage_detach'")
    if preview_block < 0 or detach_block < 0 or preview_block > detach_block:
        problems.append("storages_card.dart: отвязка не спросила подсчёт потерь "
                        "до разрушительной цели - диалог не назвал бы, что забыто (§3.8)")

    # Диалоги §3.8: разрушительные цели ведут вход на «Отклонить».
    if "exitName: 'decline'" not in card_text:
        problems.append("карточка хранилищ не ведёт вход диалога на «Отклонить» - "
                        "отвязка или Forget приняли бы решение по Enter (§3.8)")
    if "liveRegion: true" not in card_text:
        problems.append("карточка хранилищ не live-region для подписи состояния - "
                        "перестроение списка AT не прочитает (канон .notice aria-live)")
    if "humanSizeOf" not in card_text:
        problems.append("карточка хранилищ не читает humanSize канона - размер "
                        "свободного места был бы выдуман числом")
    if re.search(r"(\$kFreeSuffix|\$\{_L10n\.storagesCardFreeSuffix\})",
                 card_text) is None:
        problems.append("карточка хранилищ не называет суффикс канона « свободно» - "
                        "число без подписи читалось бы как размер файла")

    # Встройка: виджет построен, заглушки его не пряжут, подпись поля названа.
    if "StoragesCard" not in settings:
        problems.append("settings.dart не встраивает StoragesCard - карточка "
                        "хранилищ не видна (§8)")
    if "import 'storages_card.dart'" not in settings:
        problems.append("settings.dart не импортирует storages_card.dart - встройка "
                        "карточки хранилищ потеряна")
    if "_widgetHeading(entry)" not in settings:
        problems.append("settings.dart не подписывает transient-виджет строкой схемы "
                        "(label и hint) - виджет рисовался бы без имени поля")
    built = dart_string_list(settings, "kSettingsWidgetsBuilt", "settings.dart")
    stubs = dart_settings_widgets(settings)
    overlap = sorted(set(built) & set(stubs))
    if overlap:
        problems.append(f"settings.dart: виджеты {overlap} построены и имеют заглушку "
                        "одновременно - заглушка пряжет построенную карточку")
    return problems


# -- карточка ffmpeg (W3b, шаг 4): канонные тексты оверлея, право и ход из poll ---

FFMPEG_FILE = LIB / "ffmpeg_card.dart"

# Строки канона установки ffmpeg (ui_src/app.js: renderFfmpegState,
# renderFfmpegBody, пометка поля перекодировки; заголовок - index.html).
FFMPEG_JS_TEXTS = {
    "kFfmpegFound": "найден: ",
    "kFfmpegDownloading": "скачивается ",
    "kFfmpegPercent": "%",
    "kFfmpegAbsent": "не установлен",
    "kTranscodeAbsentNote": "ffmpeg не найден - перекодировка недоступна. ",
    "kInstallFromNote": "Установить ffmpeg",
    "kFfmpegTitle": "Установка FFmpeg",
    "kFfmpegStop": "Остановить",
    "kFfmpegRetry": "Повторить",
    "kFfmpegClose": "Закрыть",
    "kFfmpegCancel": "Отмена",
    "kFfmpegInstall": "Скачать FFmpeg",
    "kFfmpegInstalled": "FFmpeg установлен",
    "kFfmpegFailed": "Не удалось: ",
}

# Фазы установки: пары «ключ снимка -> подпись» из словаря канона (app.js:2175).
FFMPEG_PHASE_LABELS = {
    "start": "начинаем",
    "download": "скачиваем",
    "extract": "распаковываем",
    "verify": "проверяем",
    "done": "готово",
}

# Фрагменты канонных текстов оверлея (части, разделённые HTML-разметкой):
# страж сверяет каждый фрагмент со склеенным источником app.js.
FFMPEG_CANON_FRAGMENTS = {
    "kFfmpegHead": [
        "Склейка видео и аудио, метаданные, субтитры ",
        "внутрь файла",
        " и перекодировка требуют ",
        "ffmpeg",
        " - внешнего инструмента под GPL.",
    ],
    "kFfmpegGplNote": [
        "Omnistash его не содержит и не распространяет: вы скачиваете его сами "
        "с gyan.dev (при недоступности - зеркало BtbN на GitHub). Файлы "
        "встают в ",
        r"%LOCALAPPDATA%\Omnistash\bin",
        " (порядка 100 МБ на диске), удаляются простым удалением этой папки. "
        "Без ffmpeg всё остальное работает: качаются готовые потоки, просто "
        "без склейки.",
    ],
}

# Не тексты состояния: имя права сверяется со SCOPE_OF, разделитель — с
# канонным « · ».
FFMPEG_NON_TEXT_NAMES = {"kFfmpegScope", "kFfmpegDot"}


def ffmpeg_problems(card_text: str | None = None,
                    settings_text: str | None = None) -> list[str]:
    """Карточка ffmpeg (W3b, шаг 4) сверена с каноном: подписи состояния и
    фаз - строки ui_src/app.js, шапка оверлея - те же слова без HTML, право
    целей - SCOPE_OF (ffmpeg_start и ffmpeg_stop = server_config), ход
    читается из poll (поле ffmpeg), установка идёт только по явному нажатию
    (§3.7: GPL-инструмент качает человек), остановка - отдельная цель,
    ошибка и успех названы текстом, диалог ведёт вход на «Закрыть» (§3.8)."""
    if card_text is None:
        if not FFMPEG_FILE.is_file():
            return ["ffmpeg_card.dart не построен: карточка ffmpeg "
                    "(W3b, шаг 4) отсутствует - §3.7: качает человек по "
                    "кнопке, ход из poll не виден"]
        card_text = FFMPEG_FILE.read_text(encoding="utf-8")
    settings = (settings_text if settings_text is not None
                else SETTINGS_FILE.read_text(encoding="utf-8"))
    js_text = JS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    flat = js_flat(js_text)
    problems: list[str] = []

    for name, needle in FFMPEG_JS_TEXTS.items():
        if needle not in flat and needle not in html:
            problems.append(f"ui_src/app.js или ui_src/index.html не содержит "
                            f"текст {needle!r} - сверка карточки ffmpeg потеряла "
                            "источник канона")
            continue
        if dart_text_constant(card_text, name, "ffmpeg_card.dart") != needle:
            problems.append(f"ffmpeg_card.dart: {name} != канон ({needle!r}) - "
                            "два клиента называют одно состояние разными словами")

    # Фазы: тот же словарь канона, порядок пар не важен; неизвестная фаза
    # называется как есть (канон печатает phase без словаря).
    dart_phases = _dart_map(card_text, "kFfmpegPhases", "ffmpeg_card.dart")
    if dart_phases != FFMPEG_PHASE_LABELS:
        problems.append(f"ffmpeg_card.dart: фазы установки {dart_phases} != канон "
                        f"{FFMPEG_PHASE_LABELS} - ход установки читался бы "
                        "выдуманными словами")
    phase_body = _dart_body(card_text, "ffmpegPhaseText", "ffmpeg_card.dart")
    if "kFfmpegPhases" not in phase_body or "return phase" not in phase_body:
        problems.append("ffmpeg_card.dart: неизвестная фаза не называется как есть - "
                        "фаза вне канона молчала бы (app.js:2180 печатает phase)")

    # Шапка оверлея: фрагменты канонного текста без разметки.
    for name, fragments in FFMPEG_CANON_FRAGMENTS.items():
        joined = "".join(fragments)
        if dart_text_constant(card_text, name, "ffmpeg_card.dart") != joined:
            problems.append(f"ffmpeg_card.dart: {name} != склейка канонных "
                            "фрагментов - карточка выдумала текст про GPL (§3.7)")
        for fragment in fragments:
            if fragment not in flat:
                problems.append(f"ui_src/app.js не содержит фрагмент {fragment!r} "
                                f"(текст {name}) - сверка потеряла источник канона")

    # Право целей из карты бэкенка, не с головы клиента.
    scope = dart_text_constant(card_text, "kFfmpegScope", "ffmpeg_card.dart")
    for target in ("ffmpeg_start", "ffmpeg_stop"):
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - карточка "
                            "ffmpeg шлёт цель, которой нет на сервере")
            continue
        if required != scope:
            problems.append(f"цель {target}: право карточки {scope!r} != SCOPE_OF "
                            f"{required!r} - установка ушла бы без подписанного права")
    if "access.has(kFfmpegScope)" not in card_text:
        problems.append("карточка ffmpeg не подписывает право server_config до "
                        "запроса - установка правила бы сервер чужой рукой (§4)")

    # Ход установки читается тем же снимком, что у канона (app.js:1117).
    state_body = _dart_body(card_text, "_readState", "ffmpeg_card.dart")
    if "'poll'" not in state_body:
        problems.append("карточка ffmpeg не читает poll - ход установки был бы "
                        "выдуманным числом (§8)")
    if "res['ffmpeg']" not in state_body:
        problems.append("карточка ffmpeg не читает поле ffmpeg из poll - состояние "
                        "«найден/скачивается/не установлен» потеряло источник")
    if "Duration(milliseconds: kPollIntervalMs)" not in card_text:
        problems.append("карточка ffmpeg не перечитывает ход по канонному интервалу "
                        "опроса (kPollIntervalMs) - процент зависал бы на старом или "
                        "интервал был бы написан числом из головы")

    # Установка - только по явному нажатию (§3.7): оверлей не запускает цель сам.
    overlay_body = _dart_body(card_text, "_openOverlay", "ffmpeg_card.dart")
    start_at = overlay_body.find("_start()")
    dialog_at = overlay_body.find("showDialog")
    if "'ffmpeg_start'" in overlay_body or (start_at >= 0 and dialog_at >= 0
                                            and start_at < dialog_at):
        problems.append("карточка ffmpeg запускает скачивание при открытии оверлея - "
                        "человек не согласился качать (§3.7: GPL-инструмент)")
    if "'ffmpeg_start'" not in _dart_body(card_text, "_start", "ffmpeg_card.dart"):
        problems.append("карточка ffmpeg не проводит ffmpeg_start - кнопка оверлея "
                        "не сделала бы ничего (app/gui.py: ffmpeg_start)")
    if "'ffmpeg_stop'" not in _dart_body(card_text, "_stop", "ffmpeg_card.dart"):
        problems.append("карточка ffmpeg не проводит ffmpeg_stop - установку нельзя "
                        "остановить (app/gui.py: ffmpeg_stop)")
    if "res['error']" not in card_text:
        problems.append("карточка ffmpeg не читает отказ цели - busy и ошибка "
                        "выглядели бы успехом (§8)")
    if "exitName: 'close'" not in card_text:
        problems.append("карточка ffmpeg не ведёт вход оверлея на «Закрыть» - "
                        "Enter принялся бы качать (§3.8: дефолт не-разрушительного "
                        "диалога - выход)")
    if "liveRegion: true" not in card_text:
        problems.append("карточка ffmpeg не live-region - изменение хода AT не "
                        "прочитает (канон notice и scan-text)")
    if "'if (found)'" not in card_text and "if (found)" not in card_text:
        problems.append("карточка ffmpeg не скрывает кнопку скачивания при найденном "
                        "ffmpeg - началась бы лишняя загрузка (§3.7)")

    # Встройка: подпись кнопки берётся из схемы, заглушки не пряжут виджет.
    if "FfmpegCard" not in settings:
        problems.append("settings.dart не встраивает FfmpegCard - карточка ffmpeg "
                        "не видна (§3.7)")
    if "import 'ffmpeg_card.dart'" not in settings:
        problems.append("settings.dart не импортирует ffmpeg_card.dart - встройка "
                        "карточки ffmpeg потеряна")
    if "actionLabel: entry['actionLabel'] as String" not in settings:
        problems.append("settings.dart не печатает action_label схемы на кнопке - "
                        "действие названо бы текстом клиента (§4)")
    declared = re.findall(r"const String (\w+) =\s*r?'[^']*", card_text)
    known = (set(FFMPEG_JS_TEXTS) | set(FFMPEG_CANON_FRAGMENTS.keys())
             | FFMPEG_NON_TEXT_NAMES)
    orphan = sorted(set(declared) - known)
    if orphan:
        problems.append(f"ffmpeg_card.dart: константы {orphan} не имеют пары в "
                        "таблицах сверки (строки app.js или фрагменты канона) - "
                        "клиент выдумал текст состояния (§8)")
    built = dart_string_list(settings, "kSettingsWidgetsBuilt", "settings.dart")
    stubs = dart_settings_widgets(settings)
    overlap = sorted(set(built) & set(stubs))
    if overlap:
        problems.append(f"settings.dart: виджеты {overlap} построены и имеют заглушку "
                        "одновременно - заглушка пряжет построенную карточку")
    return problems


# -- карточка аккаунтов Google и OAuth (W3b, шаг 5): канон, право и окна §2 ---------

ACCOUNT_FILE = LIB / "account_card.dart"

# Строки канона аккаунтов (ui_src/app.js: renderAccountState,
# renderAccountOverlayBody, startOAuth/refreshOAuth/forgetOAuth,
# importCookies; заголовок оверлея - index.html:635). Сканонных текстов в
# i18n нет (есть только sec.account), поэтому сверка идёт по строкам app.js.
ACCOUNT_JS_TEXTS = {
    "kAccountsOpenButton": "Аккаунты: вход и куки…",
    "kAccountsImportButton": "Импортировать cookies.txt…",
    "kAccountForgetButton": "забыть",
    "kAccountDot": "· ",
    "kAccountEmptyNote":
        "Аккаунтов нет: куки применяются только у источников, к которым "
        "аккаунт привязан.",
    "kAccountOverlayTitle": "Вход в Google",
    "kAccountHead":
        "Чтобы качать возрастной контент и не получать «подтвердите, что вы "
        "не бот», качалке нужны куки вашей сессии YouTube.",
    "kAccountWaitingLine":
        "Вход ждёт подтверждения: откройте страницу в браузере на машине "
        "сервера",
    "kAccountUrlDash": " - ",
    "kAccountExchanging": "Обмен кода на ключ…",
    "kAccountDone":
        "Вход выполнен: refresh-токен сохранён в профиле сервера.",
    "kCookiesPlaceholder": "содержимое cookies.txt (Netscape-формат)…",
    "kCookiesAriaLabel": "Содержимое cookies.txt",
    "kOAuthStartButton": "Войти через браузер сервера (OAuth)",
    "kOAuthStatusButton": "Состояние входа",
    "kOAuthForgetButton": "Забыть вход OAuth",
    "kCookiesApplyButton": "Добавить куки из вставленного текста",
    "kAccountClose": "Закрыть",
    "kOAuthStartToast":
        "Вход идёт: подтвердите его в браузере на машине сервера",
    "kOAuthForgetToast":
        "Вход OAuth забыт: сохранённые токены удалены из профиля",
    "kImportToast": "Аккаунт добавлен из переданных кук",
    "kOAuthStartReason": "Запуск OAuth-цикла",
    "kOAuthForgetReason": "Вход забыт",
}

# Фрагменты канонного текста «как это работает» (части, разделённые разметкой
# <b>): страж сверяет каждый фрагмент со склеенным источником app.js.
ACCOUNT_CANON_FRAGMENTS = {
    "kAccountHowNote": [
        "Как это работает: отдельное окно входа больше не открывается - вход "
        "OAuth поднимает страницу подтверждения в системном браузере на машине "
        "сервера (PKCE, client_secret нигде), подтверждённый код возвращается "
        "на loopback этой машины и становится аккаунтом. Второй путь: вставьте "
        "ниже содержимое cookies.txt (экспорт из Firefox; из свежих Chrome/Edge "
        "экспорт сломан - шифрование v127+). Копии кук хранятся ",
        "зашифрованными",
        " (DPAPI - привязка к Windows-учётке сервера, на другой машине файл "
        "бесполезен). Мы ничего не отправляем наружу: и запросы, и хранение - "
        "только на этом компьютере. Войдя, вы соглашаетесь с правилами "
        "площадки; аккаунт можно забыть в любой момент.",
    ],
}

# Не тексты канона: имя права сверяется со SCOPE_OF; заглушка непрочитанного
# списка - факт карточки (страж сверяет её отдельно: источник и запрет
# «Аккаунтов нет» из молчания).
ACCOUNT_NON_TEXT_NAMES = {"kAccountScope", "kAccountsPending"}

# Цели карточки (app/http/scopes.py: account_* и oauth_* под accounts).
ACCOUNT_TARGETS = ("account_forget", "account_import", "oauth_forget",
                   "oauth_start", "oauth_status")

# Окна входа убраны с переложением запуска (§2): эти цели - NATIVE reserved
# (app/http/scopes.py), карточка не имеет права их возвращать.
ACCOUNT_NATIVE_TARGETS = ("account_login_start", "account_login_stop",
                          "account_capture_now", "account_visible",
                          "browser_address", "browser_add_from_address",
                          "browser_open", "browser_close",
                          "browser_open_system_browser")


def account_problems(card_text: str | None = None,
                     settings_text: str | None = None) -> list[str]:
    """Карточка аккаунтов (W3b, шаг 5) сверена с каноном: подписи строки,
    фаз OAuth и кнопок оверлея - строки ui_src/app.js и index.html, право
    всех пяти целей - SCOPE_OF (accounts), право подписано до запроса (§4),
    список читается из poll (поле account), OAuth начинается только по
    явном нажатии (не при открытии оверлея), куки приходят содержимым в
    запросе (§2: окон входа нет и целей NATIVE в карточке быть не может),
    отказ бэкенка назван текстом, значения токенов не печатаются (§8),
    вход оверлея ведётся на «Закрыть» (§3.8)."""
    if card_text is None:
        if not ACCOUNT_FILE.is_file():
            return ["account_card.dart не построен: карточка аккаунтов "
                    "(W3b, шаг 5) отсутствует - §2: OAuth в браузере машины "
                    "сервера и куки содержимым в запросе не видны у сервера"]
        card_text = ACCOUNT_FILE.read_text(encoding="utf-8")
    settings = (settings_text if settings_text is not None
                else SETTINGS_FILE.read_text(encoding="utf-8"))
    js_text = JS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    flat = js_flat(js_text)
    problems: list[str] = []

    for name, needle in ACCOUNT_JS_TEXTS.items():
        if needle not in flat and needle not in html:
            problems.append(f"ui_src/app.js или ui_src/index.html не содержит "
                            f"текст {needle!r} - сверка карточки аккаунтов "
                            "потеряла источник канона")
            continue
        if dart_text_constant(card_text, name, "account_card.dart") != needle:
            problems.append(f"account_card.dart: {name} != канон ({needle!r}) - "
                            "два клиента называют один вход разными словами")

    for name, fragments in ACCOUNT_CANON_FRAGMENTS.items():
        joined = "".join(fragments)
        if dart_text_constant(card_text, name, "account_card.dart") != joined:
            problems.append(f"account_card.dart: {name} != склейка канонных "
                            "фрагментов - карточка выдумала текст про куки "
                            "и DPAPI (§2)")
        for fragment in fragments:
            if fragment not in flat:
                problems.append(f"ui_src/app.js не содержит фрагмент {fragment!r} "
                                f"(текст {name}) - сверка потеряла источник канона")

    # Фазы OAuth: тот же порядок веток канона (waiting/exchanging/done по
    # фазе, затем отказ сервера, затем reason) - молчания нет (§8).
    line_body = _dart_body(card_text, "accountOAuthLine", "account_card.dart")
    for branch, local in (
            ("kAccountWaitingLine", "_L10n.accountCardAccountWaitingLine"),
            ("kAccountExchanging", "_L10n.accountCardAccountExchanging"),
            ("kAccountDone", "_L10n.accountCardAccountDone")):
        if branch not in line_body and local not in line_body:
            problems.append(f"account_card.dart: фаза {branch} не названа веткой - "
                            "ход цикла канона (app.js:2256-2264) потерян")
    if "return error" not in line_body or "return reason" not in line_body:
        problems.append("account_card.dart: отказ или неизвестная фаза не "
                        "называются текстом сервера - фаза вне канона молчала бы")
    for secret in ("['hint']", "['signed_in']", "['scope']"):
        if secret in card_text:
            problems.append(f"account_card.dart печатает {secret} из oauth_status - "
                            "значения и подсказки секретов на экране нет (§8: "
                            "oauth_status их не возвращает)")

    # Право всех пяти целей из карты бэкенка, не с головы клиента (§4).
    scope = dart_text_constant(card_text, "kAccountScope", "account_card.dart")
    if tuple(dart_string_list(card_text, "kAccountTargets", "account_card.dart")) \
            != ACCOUNT_TARGETS:
        problems.append("account_card.dart: список целей карточки != канон "
                        f"{ACCOUNT_TARGETS} - карточка вызвала бы не то (app/gui.py)")
    for target in ACCOUNT_TARGETS:
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - карточка "
                            "аккаунтов шлёт цель, которой нет на сервере")
            continue
        if required != scope:
            problems.append(f"цель {target}: право карточки {scope!r} != SCOPE_OF "
                            f"{required!r} - вход ушёл бы без подписанного права")
    if "access.has(kAccountScope)" not in card_text:
        problems.append("карточка аккаунтов не подписывает право accounts до "
                        "запроса - вход правила бы сервер чужой рукой (§4)")
    for method in ("_forget", "_openOverlay", "_startOAuth", "_refreshOAuth",
                   "_forgetOAuth", "_importCookies"):
        body = _dart_body(card_text, method, "account_card.dart")
        if "_gate()" not in body:
            problems.append(f"карточка аккаунтов: {method} не подписывает право "
                            "через _gate - цель ушла бы до согласия человека (§4)")

    # Проводка целей - форма тела канона (app/gui.py), не выдуманная.
    if "'account_forget'" not in _dart_body(card_text, "_forget",
                                            "account_card.dart"):
        problems.append("карточка аккаунтов не проводит account_forget - «забыть» "
                        "не удалил бы аккаунт (app/gui.py: account_forget)")
    if "'id'" not in _dart_body(card_text, "_forget", "account_card.dart"):
        problems.append("карточка аккаунтов не проводит {id} для account_forget - "
                        "форма тела канона потеряна")
    import_body = _dart_body(card_text, "_importCookies", "account_card.dart")
    if "'account_import'" not in import_body:
        problems.append("карточка аккаунтов не проводит account_import - куки из "
                        "вставленного текста не добавились бы (§2: диалога файла нет)")
    if "'text'" not in import_body:
        problems.append("карточка аккаунтов не проводит {text} для account_import - "
                        "содержимое куков не ушло бы в запрос (app.js:2310)")
    if "'oauth_start'" not in _dart_body(card_text, "_startOAuth",
                                         "account_card.dart"):
        problems.append("карточка аккаунтов не проводит oauth_start - кнопка "
                        "входа не начала бы цикл (app/gui.py: oauth_start)")
    if "'oauth_status'" not in _dart_body(card_text, "_refreshOAuth",
                                          "account_card.dart"):
        problems.append("карточка аккаунтов не перечитывает oauth_status - «Состояние "
                        "входа» оставила бы фазу на старом снимке (§8)")
    if "'oauth_status'" not in _dart_body(card_text, "_openOverlay",
                                          "account_card.dart"):
        problems.append("карточка аккаунтов не читает фазу при открытии оверлея - "
                        "refreshOAuth канона (app.js:2248) потерян")
    if "'oauth_forget'" not in _dart_body(card_text, "_forgetOAuth",
                                          "account_card.dart"):
        problems.append("карточка аккаунтов не проводит oauth_forget - токены "
                        "остались бы в профиле (app/gui.py: oauth_forget)")

    # Вход OAuth начинается только по явном нажатии: оверлей не запускает
    # цель сам (тот же §3.7-принцип согласия, что качает человек).
    overlay_body = _dart_body(card_text, "_openOverlay", "account_card.dart")
    start_at = overlay_body.find("_startOAuth")
    dialog_at = overlay_body.find("showDialog")
    if "'oauth_start'" in overlay_body or (start_at >= 0 and dialog_at >= 0
                                           and start_at < dialog_at):
        problems.append("карточка аккаунтов запускает вход при открытии оверлея - "
                        "человек не нажимал «Войти» (вход по явном нажатии)")

    # Окна входа не возвращаются (§2): цели NATIVE в карточке не проводятся.
    for native in ACCOUNT_NATIVE_TARGETS:
        if native in card_text:
            problems.append(f"account_card.dart проводит {native} - окно входа "
                            "вернулось бы как цель (§2: OAuth переехал на accounts, "
                            "цель reserved в app/http/scopes.py)")

    # Список читается из poll полем account; непрочитанный назван с источником.
    state_body = _dart_body(card_text, "_readState", "account_card.dart")
    if "'poll'" not in state_body:
        problems.append("карточка аккаунтов не читает poll - список был бы выдуманным (§8)")
    if "res['account']" not in state_body:
        problems.append("карточка аккаунтов не читает поле account из poll - "
                        "реестр меток потерял источник (app/gui.py:536-544)")
    pending = dart_text_constant(card_text, "kAccountsPending", "account_card.dart")
    if "account" not in pending:
        problems.append("account_card.dart: подпись «не прочитано» не называет "
                        "источник account из poll - пустота выглядела бы списком (§8)")
    if "Аккаунтов нет" in pending:
        problems.append("account_card.dart: подпись непрочитанного обещает "
                        "«Аккаунтов нет» - молчание прочиталось бы пустым реестром")
    if "kAccountEmptyNote" not in card_text:
        problems.append("account_card.dart: прочитанный пустой список не назван "
                        "подписью канона (app.js:2227) - «нет аккаунтов» выдумано")
    if "res['error']" not in card_text:
        problems.append("карточка аккаунтов не читает отказ цели - busy и пустые "
                        "куки выглядели бы успехом (§8)")
    if "exitName: 'close'" not in card_text:
        problems.append("карточка аккаунтов не ведёт вход оверлея на «Закрыть» - "
                        "Enter принялся бы качать куки (§3.8: дефолт "
                        "не-разрушительного диалога - выход)")
    if "liveRegion: true" not in card_text:
        problems.append("карточка аккаунтов не live-region - фаза входа AT не "
                        "прочитает (канон notice и account-list)")
    if ("label: kCookiesAriaLabel" not in card_text
            and "label: _L10n.accountCardCookiesAriaLabel" not in card_text):
        problems.append("карточка аккаунтов не подписывает поле куков для AT "
                        "(канон aria-label app.js:2289) - поле нечитаемо")

    # Встройка и заглушки: виджет построен, заглушки не пряжет его.
    if "AccountCard" not in settings:
        problems.append("settings.dart не встраивает AccountCard - карточка "
                        "аккаунтов не видна (§2)")
    if "import 'account_card.dart'" not in settings:
        problems.append("settings.dart не импортирует account_card.dart - встройка "
                        "карточки аккаунтов потеряна")
    if "'_google_account'" not in settings:
        problems.append("settings.dart не ветвит виджет _google_account - "
                        "построенная карточка не подключена к ключу схемы")
    declared = re.findall(r"const String (\w+) =\s*r?'[^']*", card_text)
    known = (set(ACCOUNT_JS_TEXTS) | set(ACCOUNT_CANON_FRAGMENTS.keys())
             | ACCOUNT_NON_TEXT_NAMES)
    orphan = sorted(set(declared) - known)
    if orphan:
        problems.append(f"account_card.dart: константы {orphan} не имеют пары в "
                        "таблицах сверки (строки app.js и index.html или фрагменты "
                        "канона) - клиент выдумал текст входа (§8)")
    built = dart_string_list(settings, "kSettingsWidgetsBuilt", "settings.dart")
    stubs = dart_settings_widgets(settings)
    overlap = sorted(set(built) & set(stubs))
    if overlap:
        problems.append(f"settings.dart: виджеты {overlap} построены и имеют заглушку "
                        "одновременно - заглушка пряжет построенную карточку")
    if "_google_account" in stubs:
        problems.append("settings.dart: заглушка аккаунтов осталась под "
                        "построенной карточкой - §2 не виден, а заглушка лжёт")
    return problems


# -- карточка метаданных с площадки (W3b, шаг 6): канон хода, право и отказ ---------

REFRESH_FILE = LIB / "refresh_card.dart"

# Строки канона обхода метаданных (ui_src/app.js: renderRefresh - span поля
# и панель хода; сводка запуска - app.js:5033; «Остановить» - index.html:152).
REFRESH_JS_TEXTS = {
    "kRefreshRunningPrefix": "идёт ",
    "kRefreshSlash": " / ",
    "kRefreshProgressPrefix": "Метаданные ",
    "kRefreshDot": " · ",
    "kRefreshErrorsPrefix": "ошибок ",
    "kRefreshStop": "Остановить",
    "kRefreshToastPrefix": "Обновление метаданных: ",
    "kRefreshToastSuffix": " видео",
}

# Не тексты канона: право сверяется со SCOPE_OF, заглушка непрочитанного
# хода - факт карточки (страж сверяет источник и запрет обещать прогон).
REFRESH_NON_TEXT_NAMES = {"kRefreshScope", "kRefreshPending"}

# Отказы бэкенка (app/gui.py): карточка показывает их текстом ответа, а не
# дублирует строкой у себя - клиент не выдумывает причину (§8).
REFRESH_BACKEND_REFUSALS = (
    "Обновление метаданных уже идёт",
    "Идёт синхронизация - дождитесь, она сама обновит метаданные источников",
    "Обновлять нечего: площадочных видео нет",
)


def refresh_problems(card_text: str | None = None,
                     settings_text: str | None = None) -> list[str]:
    """Карточка метаданных (W3b, шаг 6) сверена с каноном: подписи поля и
    хода - строки ui_src/app.js, «Остановить» - index.html, право целей -
    SCOPE_OF (refresh_meta_start и refresh_meta_stop = sources), право
    подписано до запроса (§4), ход читается из poll полем refresh и
    перечитывается канонным интервалом, остановка видна только у идущего
    обхода (канон hidden), отказ бэкенка не дублируется текстом клиента,
    сводка печатается текстом ответа (§8), непрочитанный ход назван с
    источником и не обещает завершённый прогон."""
    if card_text is None:
        if not REFRESH_FILE.is_file():
            return ["refresh_card.dart не построен: карточка метаданных "
                    "(W3b, шаг 6) отсутствует - §8: ход обхода из poll не виден"]
        card_text = REFRESH_FILE.read_text(encoding="utf-8")
    settings = (settings_text if settings_text is not None
                else SETTINGS_FILE.read_text(encoding="utf-8"))
    js_text = JS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    flat = js_flat(js_text)
    problems: list[str] = []

    for name, needle in REFRESH_JS_TEXTS.items():
        if needle not in flat and needle not in html:
            problems.append(f"ui_src/app.js или ui_src/index.html не содержит "
                            f"текст {needle!r} - сверка карточки метаданных "
                            "потеряла источник канона")
            continue
        if dart_text_constant(card_text, name, "refresh_card.dart") != needle:
            problems.append(f"refresh_card.dart: {name} != канон ({needle!r}) - "
                            "два клиента называют один прогон разными словами")

    # Право целей из карты бэкенка, не с головы клиента (§4).
    scope = dart_text_constant(card_text, "kRefreshScope", "refresh_card.dart")
    for target in ("refresh_meta_start", "refresh_meta_stop"):
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - карточка "
                            "метаданных шлёт цель, которой нет на сервере")
            continue
        if required != scope:
            problems.append(f"цель {target}: право карточки {scope!r} != SCOPE_OF "
                            f"{required!r} - обход ушёл бы без подписанного права")
    if "access.has(kRefreshScope)" not in card_text:
        problems.append("карточка метаданных не подписывает право sources до "
                        "запроса - обход правил бы строки чужой рукой (§4)")
    if "'refresh_meta_start'" not in _dart_body(card_text, "_start",
                                                 "refresh_card.dart"):
        problems.append("карточка метаданных не проводит refresh_meta_start - "
                        "кнопка не начала бы обход (app.js:5030)")
    if "'refresh_meta_stop'" not in _dart_body(card_text, "_stop",
                                               "refresh_card.dart"):
        problems.append("карточка метаданных не проводит refresh_meta_stop - "
                        "обход нельзя остановить (app.js:7323)")
    if "res['error']" not in card_text:
        problems.append("карточка метаданных не читает отказ цели - busy и «нечего» "
                        "выглядели бы успехом (§8)")

    # Ход читается тем же снимком, что у канона (app.js:1115), и перечитывается
    # канонным интервалом опроса.
    state_body = _dart_body(card_text, "_readState", "refresh_card.dart")
    if "'poll'" not in state_body:
        problems.append("карточка метаданных не читает poll - счётчики были бы "
                        "выдуманными (§8)")
    if "res['refresh']" not in state_body:
        problems.append("карточка метаданных не читает поле refresh из poll - "
                        "ход прогона потерял источник (app/gui.py:521)")
    if "Duration(milliseconds: kPollIntervalMs)" not in card_text:
        problems.append("карточка метаданных не перечитывает ход по канонному "
                        "интервалу опроса (kPollIntervalMs) - счётчики зависали бы "
                        "на старом или интервал был бы написан числом из головы")

    # Подпись поля и хода по канону; сводка бэкенка печатается как есть.
    state_fn = _dart_body(card_text, "refreshStateText", "refresh_card.dart")
    if (("kRefreshRunningPrefix" not in state_fn
         and "_L10n.refreshCardRunningPrefix" not in state_fn)
            or "kRefreshSlash" not in state_fn):
        problems.append("refresh_card.dart: состояние идущего обхода не названо "
                        "канонным «идёт N / M» (app.js:1307-1308)")
    if "summary" not in state_fn:
        problems.append("refresh_card.dart: сводка после обхода не печатается "
                        "текстом бэкенка - завершение молчало бы (§8)")
    progress_fn = _dart_body(card_text, "refreshProgressText", "refresh_card.dart")
    if (("kRefreshErrorsPrefix" not in progress_fn
         and "_L10n.refreshCardErrorsPrefix" not in progress_fn)
            or "current" not in progress_fn):
        problems.append("refresh_card.dart: ход прогона не называет текущую строку "
                        "и ошибки по канону (app.js:1291-1294)")

    # «Остановить» видна только у идущего обхода (канон hidden по running).
    if "if (running)" not in card_text:
        problems.append("карточка метаданных не прячет «Остановить» без идущего "
                        "обхода - остановка выглядела бы доступной (§8)")
    if "if (running)\n            TextButton(onPressed: _stop" not in card_text:
        problems.append("refresh_card.dart: «Остановить» рисуется не под веткой "
                        "running - остановка была бы видна без обхода "
                        "(канон hidden, index.html:152)")
    if "TextButton(onPressed: _stop" not in card_text:
        problems.append("карточка метаданных не даёт «Остановить» у идущего "
                        "обхода - прогон нельзя прервать (index.html:152)")

    # Отказы бэкенка текстом ответа, а не строкой клиента (§8): клиент
    # дублирует причину, если она лежит у него в константе.
    for refusal in REFRESH_BACKEND_REFUSALS:
        if refusal in card_text:
            problems.append(f"refresh_card.dart дублирует отказ бэкенка "
                            f"{refusal!r} текстом клиента - причину называет "
                            "ответ сервера, а не карточка (§8)")

    # Непрочитанный ход назван с источником и не обещает прогон.
    pending = dart_text_constant(card_text, "kRefreshPending", "refresh_card.dart")
    if "refresh" not in pending:
        problems.append("refresh_card.dart: подпись «не прочитано» не называет "
                        "poll поле refresh - пустота выглядела бы прогоном (§8)")
    if "Метаданные обновлены" in pending:
        problems.append("refresh_card.dart: подпись непрочитанного хода обещает "
                        "«Метаданные обновлены» - молчание прочиталось бы итогом")
    if "liveRegion: true" not in card_text:
        problems.append("карточка метаданных не live-region - счётчики хода AT не "
                        "прочитает (канон scan-text и refresh-stop-btn)")

    # Встройка и заглушки.
    if "RefreshMetaCard" not in settings:
        problems.append("settings.dart не встраивает RefreshMetaCard - карточка "
                        "метаданных не видна (§8)")
    if "import 'refresh_card.dart'" not in settings:
        problems.append("settings.dart не импортирует refresh_card.dart - встройка "
                        "карточки метаданных потеряна")
    if "'_refresh_meta'" not in settings:
        problems.append("settings.dart не ветвит виджет _refresh_meta - "
                        "построенная карточка не подключена к ключу схемы")
    declared = re.findall(r"const String (\w+) =\s*r?'[^']*", card_text)
    known = set(REFRESH_JS_TEXTS) | REFRESH_NON_TEXT_NAMES
    orphan = sorted(set(declared) - known)
    if orphan:
        problems.append(f"refresh_card.dart: константы {orphan} не имеют пары в "
                        "таблицах сверки (строки app.js и index.html) - клиент "
                        "выдумал текст прогона (§8)")
    built = dart_string_list(settings, "kSettingsWidgetsBuilt", "settings.dart")
    stubs = dart_settings_widgets(settings)
    overlap = sorted(set(built) & set(stubs))
    if overlap:
        problems.append(f"settings.dart: виджеты {overlap} построены и имеют заглушку "
                        "одновременно - заглушка пряжет построенную карточку")
    if "_refresh_meta" in stubs:
        problems.append("settings.dart: заглушка метаданных осталась под "
                        "построенной карточкой - §8 не виден, а заглушка лжёт")
    return problems


# -- вкладка «Очередь» (W6): строки и ход из poll, цели воркера ---------------

QUEUE_FILE = LIB / "queue_view.dart"

# Строки канона панели очереди: index.html:300-356 (панель, кнопки, заметки,
# таблица) и renderQueue/renderDl app.js:4017-4168.
QUEUE_JS_TEXTS = {
    "kQueueTitle": "Очередь загрузки",
    "kQueueStart": "Запустить",
    "kQueueStop": "Остановить",
    "kQueueColStatus": "Статус",
    "kQueueColTitle": "Название",
    "kQueueColKey": "Ключ",
    "kQueueEmpty": "Очередь пуста.",
    "kQueueRowFallback": "—",
    "kQueueRowRetry": "повторить эту",
    "kQueueDlFallbackTitle": "…",
    "kQueueDonePrefix": "скачано ",
    "kQueueFailedPrefix": " · ошибок ",
    "kQueueAttemptedPrefix": " · в этой сессии ",
    "kQueueEtaPrefix": " · осталось ",
    "kQueueSpeedSuffix": "/с",
    "kQueueRetriedPrefix": "В очередь возвращено: ",
    "kQueueRequeuedPrefix": "В очередь снова: ",
    "kQueueRequeueFailed": "Не удалось поставить в очередь",
    "kQueueDot": " · ",
}

# Тексты M13 из словаря бэкенда (app/i18n.py): подписи повтора, флага
# «другая дорога» и его подсказки.
QUEUE_I18N_TEXTS = {
    "kQueueRetry": "queue.retry.label",
    "kQueueChain": "queue.chain.label",
    "kQueueChainTip": "queue.chain.tip",
    "kQueueChainOn": "queue.chain.on",
    "kQueueChainOff": "queue.chain.off",
}

# Заметки панели - index.html:318-336 (текст и кнопки; пробелы разметки
# схлопываются перед сверкой).
QUEUE_HTML_TEXTS = {
    "kQueueFfmpegNote":
        "ffmpeg не найден: склейка, метаданные и субтитры в файл, "
        "перекодировка - недоступны.",
    "kQueueFfmpegInstall": "Установить ffmpeg",
    "kQueueBotNote":
        "Площадка просила войти в аккаунт («подтвердите, что вы не бот») - "
        "настройте аккаунт Google.",
    "kQueueAccountSetup": "Настроить аккаунт",
    "kQueueHide": "Скрыть",
}

# Не тексты канона: право сверяется со SCOPE_OF, подпись непрочитанного
# снимка - факт панели (страж сверяет источник и запрет пустой очереди).
# Пустая очередь (M4, аудит UX) подсказывает вход в библиотеку: канон молчит
# после «Очередь пуста.», строки в окне берутся из библиотеки, и переход в неё
# (или честное «недоступен») - решение окна, а не текст сервера.
QUEUE_NON_TEXT_NAMES = {
    "kQueueScope", "kQueuePending", "kQueueEmptyHint", "kQueueToLibrary",
    "kQueueNoLibraryLink",
}

# Цели вкладки: три метода воркера (app/api/queue_sync.py) и постановка
# строки enqueue - все под queue (app/http/scopes.py).
QUEUE_TARGETS = ("queue_start", "queue_stop", "queue_retry", "enqueue")


def repo_queue_fields() -> set[str]:
    """Поля строки очереди из repo.queue_rows: SELECT и производная подпись."""
    src = REPO.read_text(encoding="utf-8")
    match = re.search(r"def queue_rows\([\s\S]*?SELECT ([\s\S]*?) FROM videos",
                      src)
    if not match:
        raise AssertionError("в app/repo.py нет SELECT очереди - сверка полей "
                             "строки потеряла источник")
    return _select_columns(match.group(1)) | {"status_label"}


def worker_state_fields() -> tuple[set[str], set[str]]:
    """Ключи снимка DownloadWorker.state и карточки current (app/queue.py)."""
    src = (ROOT / "app" / "queue.py").read_text(encoding="utf-8")
    state = re.search(r"self\._state = \{([\s\S]*?)\}", src)
    if not state:
        raise AssertionError("в app/queue.py нет снимка состояния воркера - "
                             "сверка хода потеряла источник")
    current = re.search(r"self\._state\[\"current\"\] = \{([\s\S]*?)\}", src)
    keys = set(re.findall(r'"([a-z_]+)":', state.group(1)))
    current_keys = (set(re.findall(r'"([a-z_]+)":', current.group(1)))
                    if current else set())
    if not keys or not current_keys:
        raise AssertionError("снимок воркера не разобрался - поля хода пусты")
    return keys, current_keys


def queue_problems(view_text: str | None = None,
                   tabs_text: str | None = None) -> list[str]:
    """Вкладка «Очередь» (W6) сверена с каноном и бэкендом.

    Строки и ход читаются из того же poll, что у браузера (`queue`, `dl`,
    `ffmpeg`, `account`), три цели воркера и enqueue подписаны правом queue до
    запроса (§4), `queue_retry` несёт `attempt_chain` из флага «другая
    дорога», повтор строки не шлёт storage_id, отказ сервера не дублируется
    текстом клиента (§8), поля строки и хода существуют у бэкенда, панель
    встроена в табы вместо заглушки, а каждая константа текста имеет пару в
    каноне (app.js/index.html/i18n)."""
    if view_text is None:
        if not QUEUE_FILE.is_file():
            return ["queue_view.dart не построен: вкладка «Очередь» (W6) "
                    "отсутствует - строки и ход загрузки не видны"]
        view_text = QUEUE_FILE.read_text(encoding="utf-8")
    tabs = (tabs_text if tabs_text is not None
            else TABS_FILE.read_text(encoding="utf-8"))
    js_text = JS.read_text(encoding="utf-8")
    flat = js_flat(js_text)
    html_flat = re.sub(r"\s+", " ", HTML.read_text(encoding="utf-8"))
    problems: list[str] = []

    for name, needle in QUEUE_JS_TEXTS.items():
        if needle not in flat and needle not in html_flat:
            problems.append(f"ui_src/app.js или ui_src/index.html не содержит "
                            f"текст {needle!r} - сверка вкладки очереди "
                            "потеряла источник канона")
            continue
        if dart_text_constant(view_text, name, "queue_view.dart") != needle:
            problems.append(f"queue_view.dart: {name} != канон ({needle!r}) - "
                            "два клиента называют очередь разными словами")

    for name, key in QUEUE_I18N_TEXTS.items():
        if not i18n.has(key):
            problems.append(f"i18n не имеет ключа {key} (константа {name}) - "
                            "сверка текста очереди потеряла источник")
            continue
        if dart_text_constant(view_text, name, "queue_view.dart") != i18n.t(key, "ru"):
            problems.append(f"queue_view.dart: {name} != i18n {key} - панель "
                            "называет состояние словами, которых сервер не выдаёт")

    for name, needle in QUEUE_HTML_TEXTS.items():
        if needle not in html_flat:
            problems.append(f"ui_src/index.html не содержит текст {needle!r} "
                            f"(константа {name}) - сверка пометок очереди "
                            "потеряла источник")
            continue
        if dart_text_constant(view_text, name, "queue_view.dart") != needle:
            problems.append(f"queue_view.dart: {name} != канон index.html - "
                            "пометка очереди названа другими словами")

    # Право целей - из карты бэкенда (§4), не с головы клиента.
    scope = dart_text_constant(view_text, "kQueueScope", "queue_view.dart")
    for target in QUEUE_TARGETS:
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - "
                            "вкладка очереди шлёт цель, которой нет на сервере")
            continue
        if required != scope:
            problems.append(f"цель {target}: право вкладки {scope!r} != SCOPE_OF "
                            f"{required!r} - вызов ушёл бы без подписанного права")
    # Гейт спрашивается в теле КАЖДОЙ queue-цели, а не глобальной подстрокой
    # файла: право живёт в общем _gate, и кнопка без него ушла бы серверу без
    # подписанного права (§4).
    if "access.has(kQueueScope)" not in _dart_body(view_text, "_gate",
                                                   "queue_view.dart"):
        problems.append("queue_view.dart: _gate не подписывает право queue - "
                        "качалка правила бы чужой рукой (§4)")
    for body in ("_start", "_stop", "_retryFailed", "_retryRow"):
        if "_gate()" not in _dart_body(view_text, body, "queue_view.dart"):
            problems.append(f"queue_view.dart: {body} не спрашивает _gate до "
                            "цели - вызов ушёл бы без подписанного права (§4)")

    # Проводка целей: старт/стоп/повтор и флаг «другая дорога» в теле.
    for target, body in (("queue_start", "_start"), ("queue_stop", "_stop")):
        if f"'{target}'" not in _dart_body(view_text, body, "queue_view.dart"):
            problems.append(f"queue_view.dart: {body} не проводит {target} - "
                            "кнопка ничего не сделала бы")
    retry_body = _dart_body(view_text, "_retryFailed", "queue_view.dart")
    if "'queue_retry'" not in retry_body or "'attempt_chain'" not in retry_body:
        problems.append("queue_view.dart: повтор упавших не шлёт "
                        "queue_retry {attempt_chain} - «другая дорога» потеряна (M13)")
    if "'attempt_chain': _chain" not in retry_body:
        problems.append("queue_view.dart: тело повтора не читает attempt_chain "
                        "из флага «другая дорога» - галочка ни на что не влияет")
    row_body = _dart_body(view_text, "_retryRow", "queue_view.dart")
    if "'enqueue'" not in row_body or "'ids'" not in row_body:
        problems.append("queue_view.dart: повтор строки не проводит "
                        "enqueue {ids} - строка не вернулась бы в очередь")
    if "storage_id" in row_body:
        problems.append("queue_view.dart: повтор строки шлёт storage_id - "
                        "канон оставляет прежнее хранилище (coalesce в enqueue)")
    if "res['error']" not in view_text:
        problems.append("queue_view.dart не читает отказ целей - отказ выглядел "
                        "бы успехом (§8)")

    # Ход и строки читаются тем же poll, что у канона, и перечитываются
    # канонным интервалом постоянно (`setInterval` канона), а не только пока
    # воркер идёт: очередь меняет и другая вкладка, и сервер в простое.
    state_body = _dart_body(view_text, "_readState", "queue_view.dart")
    for needle, reason in (
        ("'poll'", "ход не читается из poll"),
        ("res['dl']", "снимок воркера (поле dl) не прочитан"),
        ("res['queue']", "строки очереди (поле queue) не прочитаны"),
        ("res['ffmpeg']", "пометка ffmpeg не прочитана"),
        ("res['account']", "аккаунты не прочитаны - подсказка «не бот» не гаснет"),
    ):
        if needle not in state_body:
            problems.append(f"queue_view.dart: {reason} - поле канона потеряно")
    if "Duration(milliseconds: kPollIntervalMs)" not in view_text:
        problems.append("queue_view.dart не перечитывает снимок по канонному "
                        "интервалу опроса (kPollIntervalMs)")
    if view_text.count("failed > 0") < 2:
        problems.append("queue_view.dart: повтор и флаг «другая дорога» не "
                        "привязаны к числу упавших строк (канон hidden)")

    # Поля строки и хода - только те, что отдаёт бэкенд.
    row_fields = set(re.findall(r"row\['([a-z_]+)'\]", view_text))
    unknown = sorted(row_fields - repo_queue_fields())
    if unknown:
        problems.append(f"queue_view.dart читает поля строки {unknown}, которых "
                        "нет в repo.queue_rows - поле выдумано клиентом")
    state_keys, current_keys = worker_state_fields()
    dl_fields = set(re.findall(r"\bdl\['([a-z_]+)'\]", view_text))
    unknown = sorted(dl_fields - state_keys)
    if unknown:
        problems.append(f"queue_view.dart читает поля dl {unknown}, которых нет "
                        "в снимке DownloadWorker.state")
    current_fields = set(re.findall(r"\bcurrent\['([a-z_]+)'\]", view_text))
    unknown = sorted(current_fields - current_keys)
    if unknown:
        problems.append(f"queue_view.dart читает поля current {unknown}, которых "
                        "нет в снимке текущей закачки")
    ff_fields = set(re.findall(r"\bff\['([a-z_]+)'\]", view_text))
    core_src = (ROOT / "app" / "api" / "core.py").read_text(encoding="utf-8")
    gui_src = GUI.read_text(encoding="utf-8")
    for name in sorted(ff_fields):
        if name not in core_src and name not in gui_src:
            problems.append(f"queue_view.dart читает поле ffmpeg {name!r}, "
                            "которого не пишет бэкенд - пометка выдумана")

    # Непрочитанная очередь названа источником и не притворяется пустой.
    pending = dart_text_constant(view_text, "kQueuePending", "queue_view.dart")
    empty_text = dart_text_constant(view_text, "kQueueEmpty", "queue_view.dart")
    if "queue" not in pending:
        problems.append("queue_view.dart: подпись «не прочитано» не называет "
                        "poll поле queue - пустота выглядела бы пустой очередью (§8)")
    if empty_text in pending:
        problems.append("queue_view.dart: подпись непрочитанной очереди "
                        "обещает «Очередь пуста» - молчание прочиталось бы ответом")
    queue_src = (ROOT / "app" / "queue.py").read_text(encoding="utf-8")
    for refusal in sorted(set(re.findall(r'"error":\s*"([^"]+)"', queue_src))):
        if f"'{refusal}'" in view_text:
            problems.append(f"queue_view.dart дублирует отказ воркера "
                            f"{refusal!r} текстом клиента - причину называет "
                            "ответ сервера (§8)")

    # Встройка в табы: вкладка не заглушка.
    if "import 'queue_view.dart'" not in tabs:
        problems.append("tabs.dart не импортирует queue_view.dart - панель "
                        "очереди не встроена")
    if "QueueHome(" not in tabs:
        problems.append("tabs.dart не встраивает QueueHome - вкладка «Очередь» "
                        "осталась бы заглушкой")

    # Константы без пары в таблицах сверки - выдуманный текст (§8).
    declared = re.findall(r"const String (\w+) =\s*r?'[^']*", view_text)
    known = (set(QUEUE_JS_TEXTS) | set(QUEUE_I18N_TEXTS)
             | set(QUEUE_HTML_TEXTS) | QUEUE_NON_TEXT_NAMES)
    orphan = sorted(set(declared) - known)
    if orphan:
        problems.append(f"queue_view.dart: константы {orphan} не имеют пары в "
                        "таблицах сверки (канон app.js/index.html/i18n) - клиент "
                        "выдумал текст очереди (§8)")
    return problems


# -- вкладка «Синхронизация» (W6): источники, расписание, ход, итог, журнал ------

SYNC_FILE = LIB / "sync_view.dart"
QUEUE_SYNC = ROOT / "app" / "api" / "queue_sync.py"
SCHEDULE_SRC = ROOT / "app" / "schedule.py"

# Тексты канона панели синхронизации: renderSources/renderRuns/renderSync/
# renderSchedule (ui_src/app.js:2389-2411, 3973-4132) и подписи хода.
SYNC_JS_TEXTS = {
    "kModeFull": "Полная",
    "kModePartial": "Частичная",
    "kModeManual": "Ручная",
    "kSourceDefaultStorage": "по умолчанию",
    "kSourceAccountPrefix": "аккаунт: ",
    "kSyncRow": "Синк",
    "kSyncRowTip": "Синхронизировать только этот источник",
    "kSyncFallbackTitle": "…",
    "kSyncStageOne": "этап 1/2 · источник ",
    "kSyncStageTwo": "этап 2/2 · ",
    "kSyncFetchPrefix": " · записей ",
    "kSyncMetaTitle": "Актуализация: метаданные",
    "kSyncErrorsPrefix": "ошибок ",
    "kSyncNewPrefix": "новых ",
    "kSyncDone": "Синхронизация завершена",
    "kSyncAborted": "Синхронизация прервана",
    "kSyncSummarySources": "источников ",
    "kSyncSummaryNew": " · новых ",
    "kRunsStatsDash": "—",
    "kScheduleScan": "Автоскан",
    "kScheduleSync": "Автосинк",
    "kScheduleOff": "выключен",
    "kScheduleEvery": "каждые ",
    "kScheduleMinutes": " мин",
    "kScheduleNext": " · следующий через ",
    "kScheduleLast": " · последний ",
    "kScheduleNote": "(работает, пока открыто окно; без окна — omnistash.py --sync)",
}

# Тексты разметки панели - ui_src/index.html:238-298.
SYNC_HTML_TEXTS = {
    "kSyncTitle": "Источники",
    "kSyncAll": "Актуализировать",
    "kSyncAllTip": "Синк всех источников, затем метаданные видео вне источников",
    "kSyncStop": "Остановить",
    "kSyncColSource": "Источник",
    "kSyncColKind": "Тип",
    "kSyncColMode": "Режим",
    "kSyncColWhere": "Куда",
    "kSyncColTotal": "Всего",
    "kSyncColDownloaded": "Скачано",
    "kSyncColPending": "Ожидает",
    "kSyncColLast": "Последний синк",
    "kSourcesEmpty": "Источников пока нет.",
    "kSourcesEmptyHint": "Добавьте плейлист или канал кнопкой «Добавить» в шапке.",
    "kSyncResultsTitle": "Итог синхронизации",
    "kSyncColNew": "Новых",
    "kSyncColKnown": "Уже было",
    "kSyncColRemoved": "Убрано",
    "kSyncColQueued": "В очередь",
    "kSyncColError": "Ошибка",
    "kRunsTitle": "Журнал запусков",
    "kRunsColKind": "Запуск",
    "kRunsColStarted": "Начат",
    "kRunsColFinished": "Завершён",
    "kRunsColSummary": "Итог",
    "kRunsEmpty": "Журнал пуст.",
}

# Не тексты состояния: право сверяется со SCOPE_OF, разделители - строки канона,
# подписи непрочитанного - факт панели (сверяются отдельно), капшон называет
# волну непостроенной цели. Разделы панели (M4, аудит UX) - навигация клиента:
# короткие подписи сегмента «Источники/Итог/Журнал», его семантическая подпись,
# значения сегмента и подпись пустого итога; канон держит те же таблицы
# подряд, а сегмент - решение окна, поэтому строки названы здесь, а не сверены
# с app.js.
SYNC_NON_TEXT_NAMES = {
    "kSyncScope", "kSyncDot", "kSyncSlash", "kScheduleColon", "kScheduleJoin",
    "kSyncPending", "kSourcesPending", "kRunsPending", "kSyncQueueNotBuilt",
    "kSyncSectionLabel", "kSyncShortResults", "kSyncShortRuns",
    "kSyncSectionSources", "kSyncSectionResults", "kSyncSectionRuns",
    "kSyncResultsEmpty",
}

# Цели вкладки из app/api/queue_sync.py - обе под sources (app/http/scopes.py).
SYNC_TARGETS = ("sync_start", "sync_stop")


def _split_top(text: str) -> list[str]:
    """Части SELECT по запятым верхнего уровня: запятая внутри IN (...) не режет."""
    parts: list[str] = []
    depth = 0
    buf = ""
    for char in text:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        if char == "," and depth == 0:
            parts.append(buf)
            buf = ""
        else:
            buf += char
    if buf.strip():
        parts.append(buf)
    return parts


def _select_names(select: str) -> set[str]:
    """Имена колонок и алиасов SELECT: `p.title`, `s.label AS storage_label`,
    `SUM(...) total` - хвост после закрывающей скобки."""
    names: set[str] = set()
    for part in _split_top(select):
        part = " ".join(part.split())
        if not part:
            continue
        alias = re.search(r"\bAS\s+([a-z_]+)$", part, flags=re.I)
        if alias:
            names.add(alias.group(1))
            continue
        tail = re.search(r"\)\s+([a-z_]+)$", part)
        if tail:
            names.add(tail.group(1))
            continue
        plain = re.match(r"(?:[a-z_]+\.)?([a-z_]+)$", part)
        if plain:
            names.add(plain.group(1))
    return names


def repo_source_fields() -> set[str]:
    """Поля строки sources: SELECT repo.sources плюс подпись аккаунта."""
    src = REPO.read_text(encoding="utf-8")
    match = re.search(r"def sources\([\s\S]*?SELECT ([\s\S]*?) FROM playlists p", src)
    if not match:
        raise AssertionError("в app/repo.py нет SELECT sources - сверка полей "
                             "строки источников потеряла источник")
    return _select_names(match.group(1)) | {"kind_label", "account_label"}


def repo_run_fields() -> set[str]:
    """Поля записи журнала: колонки таблицы runs (app/db.py) плюс stats."""
    return _table_columns(DB.read_text(encoding="utf-8"), "runs") | {"stats"}


def sync_state_fields() -> dict[str, set[str]]:
    """Поля снимка синка из app/api/queue_sync.py: ход и вложенные
    meta/fetch/stage - источник полей, которые читает вкладка."""
    src = QUEUE_SYNC.read_text(encoding="utf-8")
    initial = re.search(r"self\._sync = \{(.*?)\}", src, flags=re.S)
    if not initial:
        raise AssertionError("в app/api/queue_sync.py нет снимка _sync - сверка "
                             "хода синка потеряла источник")
    top = set(re.findall(r'"([a-z_]+)":', initial.group(1)))
    top |= set(re.findall(r'self\._sync\["([a-z_]+)"\]', src))
    top |= set(re.findall(r'self\._sync\.get\("([a-z_]+)"', src))
    for block in re.findall(r"self\._sync\.update\(([\s\S]*?)\)\s*\n", src):
        top |= set(re.findall(r"([a-z_]+)=", block))
    nested: dict[str, set[str]] = {}
    for name in ("meta", "fetch", "stage"):
        block = re.search(rf'self\._sync\["{name}"\] = \{{(.*?)\}}', src, flags=re.S)
        nested[name] = (set(re.findall(r'"([a-z_]+)":', block.group(1)))
                        if block else set())
    return {"top": top, **nested}


def schedule_slot_fields() -> set[str]:
    """Поля записи расписания: interval, next_in, last (schedule.state)."""
    src = SCHEDULE_SRC.read_text(encoding="utf-8")
    block = re.search(r"out\[key\] = \{(.*?)\}", src, flags=re.S)
    if not block:
        raise AssertionError("в app/schedule.py нет снимка state - сверка "
                             "расписания потеряла источник")
    return set(re.findall(r'"([a-z_]+)":', block.group(1)))


def sync_problems(view_text: str | None = None,
                  tabs_text: str | None = None) -> list[str]:
    """Вкладка «Синхронизация» (W6) сверена с каноном и бэкендом.

    Строки источников, расписание, ход, итог и журнал читаются из того же
    poll, что у браузера (app/api/core.py: sources/runs/sync/schedule), цели
    sync_start/sync_stop подписаны правом sources до запроса (§4), синк
    строки шлёт `{source_id}`, поля строки/хода/журнала существуют у бэкенда,
    непрочитанные снимки названы источником, а не пустым списком (§8), и
    вкладка встроена в табы вместо заглушки."""
    if view_text is None:
        if not SYNC_FILE.is_file():
            return ["sync_view.dart не построен: вкладка «Синхронизация» (W6) "
                    "отсутствует - источники, расписание, ход и журнал не видны"]
        view_text = SYNC_FILE.read_text(encoding="utf-8")
    tabs = (tabs_text if tabs_text is not None
            else TABS_FILE.read_text(encoding="utf-8"))
    js_text = JS.read_text(encoding="utf-8")
    flat = js_flat(js_text)
    html_flat = re.sub(r"\s+", " ", HTML.read_text(encoding="utf-8"))
    problems: list[str] = []

    for name, needle in SYNC_JS_TEXTS.items():
        if needle not in flat:
            problems.append(f"ui_src/app.js не содержит текст {needle!r} "
                            f"(константа {name}) - сверка вкладки синхронизации "
                            "потеряла источник канона")
            continue
        if dart_text_constant(view_text, name, "sync_view.dart") != needle:
            problems.append(f"sync_view.dart: {name} != канон ({needle!r}) - два "
                            "клиента называют синхронизацию разными словами")

    for name, needle in SYNC_HTML_TEXTS.items():
        if needle not in html_flat:
            problems.append(f"ui_src/index.html не содержит текст {needle!r} "
                            f"(константа {name}) - сверка панели синхронизации "
                            "потеряла источник канона")
            continue
        if dart_text_constant(view_text, name, "sync_view.dart") != needle:
            problems.append(f"sync_view.dart: {name} != канон index.html "
                            f"({needle!r}) - панель названа другими словами")

    # Этапы записи - тот же словарь STAGE_TITLES канона.
    stages = _dart_map(view_text, "kSyncStages", "sync_view.dart")
    js_stages = re.search(r"var STAGE_TITLES = \{(.*?)\};", js_text, flags=re.S)
    if not js_stages:
        problems.append("ui_src/app.js не имеет STAGE_TITLES - сверка этапов "
                        "записи потеряла источник")
    else:
        canon_stages = dict(re.findall(r'([a-z_]+):\s*"([^"]*)"',
                                       js_stages.group(1)))
        if stages != canon_stages:
            problems.append(f"sync_view.dart: этапы записи {stages} != "
                            f"STAGE_TITLES канона {canon_stages}")

    # Право целей - из карты бэкенда (§4), не с головы клиента.
    scope = dart_text_constant(view_text, "kSyncScope", "sync_view.dart")
    for target in SYNC_TARGETS:
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - вкладка "
                            "синхронизации шлёт цель, которой нет на сервере")
            continue
        if required != scope:
            problems.append(f"цель {target}: право вкладки {scope!r} != SCOPE_OF "
                            f"{required!r} - вызов ушёл бы без подписанного права")
    if "access.has(kSyncScope)" not in _dart_body(view_text, "_gate",
                                                  "sync_view.dart"):
        problems.append("sync_view.dart: _gate не подписывает право sources - "
                        "синк правил бы источники чужой рукой (§4)")
    for body in ("_start", "_stop", "_startSource"):
        if "_gate()" not in _dart_body(view_text, body, "sync_view.dart"):
            problems.append(f"sync_view.dart: {body} не спрашивает _gate до "
                            "цели - вызов ушёл бы без подписанного права (§4)")

    # Проводка целей: старт/стоп и source_id одного источника.
    if "'sync_start'" not in _dart_body(view_text, "_start", "sync_view.dart"):
        problems.append("sync_view.dart: _start не проводит sync_start - кнопка "
                        "«Актуализировать» ничего не сделала бы")
    source_body = _dart_body(view_text, "_startSource", "sync_view.dart")
    if "'sync_start'" not in source_body or "'source_id'" not in source_body:
        problems.append("sync_view.dart: синк строки не шлёт sync_start "
                        "{source_id} - кнопка строки потеряла адрес источника")
    if "'sync_stop'" not in _dart_body(view_text, "_stop", "sync_view.dart"):
        problems.append("sync_view.dart: _stop не проводит sync_stop - "
                        "«Остановить» ничего не сделала бы")
    if "res['error']" not in view_text:
        problems.append("sync_view.dart не читает отказ целей - отказ выглядел "
                        "бы успехом (§8)")

    # Снимок читается тем же poll, что у канона, и перечитывается всегда.
    state_body = _dart_body(view_text, "_readState", "sync_view.dart")
    for needle, reason in (
        ("'poll'", "состояние не читается из poll"),
        ("res['sources']", "источники (поле sources) не прочитаны"),
        ("res['runs']", "журнал запусков (поле runs) не прочитан"),
        ("res['sync']", "ход синка (поле sync) не прочитан"),
        ("res['schedule']", "расписание (поле schedule) не прочитано"),
    ):
        if needle not in state_body:
            problems.append(f"sync_view.dart: {reason} - поле канона потеряно")
    if "Duration(milliseconds: kPollIntervalMs)" not in view_text:
        problems.append("sync_view.dart не перечитывает снимок по канонному "
                        "интервалу опроса (kPollIntervalMs)")

    # Поля строки источников - только те, что отдаёт repo.sources.
    src_fields = set(re.findall(r"\bsrc\['([a-z_]+)'\]", view_text))
    unknown = sorted(src_fields - repo_source_fields())
    if unknown:
        problems.append(f"sync_view.dart читает поля источника {unknown}, "
                        "которых нет в repo.sources - поле выдумано клиентом")

    # Поля журнала - только колонки runs и разобранный stats.
    run_fields = set(re.findall(r"\brun\['([a-z_]+)'\]", view_text))
    unknown = sorted(run_fields - repo_run_fields())
    if unknown:
        problems.append(f"sync_view.dart читает поля запуска {unknown}, которых "
                        "нет в repo.runs - запись журнала выдумана")

    # Поля хода синка и вложенных снимков.
    state = sync_state_fields()
    sync_fields = set(re.findall(r"\bsync\['([a-z_]+)'\]", view_text))
    unknown = sorted(sync_fields - state["top"])
    if unknown:
        problems.append(f"sync_view.dart читает поля sync {unknown}, которых "
                        "нет в снимке queue_sync - ход выдуман")
    for nested, pattern in (("meta", r"\bm\['([a-z_]+)'\]"),
                            ("fetch", r"\bfetch\['([a-z_]+)'\]"),
                            ("stage", r"\bstage\['([a-z_]+)'\]")):
        got = set(re.findall(pattern, view_text))
        unknown = sorted(got - state[nested])
        if unknown:
            problems.append(f"sync_view.dart читает поля {nested} {unknown}, "
                            "которых нет в снимке queue_sync - ход выдуман")

    # Расписание: задачи из schedule.KEYS, поля записи - из schedule.state.
    sched_fields = set(re.findall(r"\bsched\['([a-z_]+)'\]", view_text))
    keys_block = re.search(r"KEYS = \(([^)]*)\)",
                           SCHEDULE_SRC.read_text(encoding="utf-8"))
    keys = (set(re.findall(r'"([a-z_]+)"', keys_block.group(1)))
            if keys_block else set())
    if not keys:
        problems.append("app/schedule.py не имеет KEYS - сверка расписания "
                        "потеряла источник")
    unknown = sorted(sched_fields - keys)
    if unknown:
        problems.append(f"sync_view.dart читает задачи расписания {unknown}, "
                        "которых нет в schedule.KEYS")
    slot_fields = set(re.findall(r"\bslot\['([a-z_]+)'\]", view_text))
    unknown = sorted(slot_fields - schedule_slot_fields())
    if unknown:
        problems.append(f"sync_view.dart читает поля расписания {unknown}, "
                        "которых нет в schedule.state")

    # Непрочитанное названо источником и не притворяется пустым.
    pending = {
        "kSyncPending": ("sync", None),
        "kSourcesPending": ("sources", "kSourcesEmpty"),
        "kRunsPending": ("runs", "kRunsEmpty"),
    }
    for name, (field_name, empty_name) in pending.items():
        text = dart_text_constant(view_text, name, "sync_view.dart")
        if field_name not in text:
            problems.append(f"sync_view.dart: подпись «не прочитано» ({name}) не "
                            f"называет poll поле {field_name} - пустота выглядела "
                            "бы ответом (§8)")
        if empty_name is not None:
            empty = dart_text_constant(view_text, empty_name, "sync_view.dart")
            if empty in text:
                problems.append(f"sync_view.dart: {name} обещает {empty!r} - "
                                "молчание прочиталось бы пустым списком")

    # Остаток канона назван честно: цель есть на сервере (право queue), а
    # кнопки в клиенте нет - подпись не прячет это и не обещает волну.
    queue_note = dart_text_constant(view_text, "kSyncQueueNotBuilt", "sync_view.dart")
    if "sync_queue_new" not in queue_note:
        problems.append("sync_view.dart: kSyncQueueNotBuilt не называет цель "
                        "sync_queue_new - остаток канона спрятан")
    if scopes.scope_for("sync_queue_new") != "queue":
        problems.append("app/http/scopes.py: sync_queue_new не под queue - "
                        "подпись обещает серверную цель без права")
    elif "queue" not in queue_note:
        problems.append("sync_view.dart: kSyncQueueNotBuilt не называет право "
                        "queue серверной цели")
    if "не построена" not in queue_note:
        problems.append("sync_view.dart: kSyncQueueNotBuilt не говорит, что "
                        "кнопки в клиенте нет - человек ищет её молча")

    # Встройка в табы: вкладка не заглушка.
    if "import 'sync_view.dart'" not in tabs:
        problems.append("tabs.dart не импортирует sync_view.dart - панель "
                        "синхронизации не встроена")
    if "SyncHome(" not in tabs:
        problems.append("tabs.dart не встраивает SyncHome - вкладка "
                        "«Синхронизация» осталась бы заглушкой")

    # Константы без пары в таблицах сверки - выдуманный текст (§8).
    declared = re.findall(r"const String (\w+) =\s*r?'[^']*", view_text)
    known = (set(SYNC_JS_TEXTS) | set(SYNC_HTML_TEXTS) | SYNC_NON_TEXT_NAMES)
    orphan = sorted(set(declared) - known)
    if orphan:
        problems.append(f"sync_view.dart: константы {orphan} не имеют пары в "
                        "таблицах сверки (канон app.js/index.html) - клиент "
                        "выдумал текст синхронизации (§8)")
    return problems


# -- первый запуск (W6): AUP-диалог и оверлей первого хранилища -------------------

FIRST_RUN_FILE = LIB / "first_run.dart"

# Тексты канона из ui_src/app.js: boot-диалог правил (4911-4923) и его отклики.
AUP_JS_TEXTS = {
    "kAupTitle": "Правила использования",
    "kAupText": (
        "Участие в mesh и функция relay работают в рамках документа\n"
        "docs/ACCEPTABLE_USE.md (лежит рядом с программой): контент - "
        "только ваши права, передача - другим лицам, relay - opt-in "
        "с квотами.\n\nБез принятия правил функции mesh/relay не включаются."
    ),
    "kAupAccepted": "Правила приняты - спасибо",
    "kAupDenied": "Правила не приняты - mesh/relay остаются выключенными",
}

# Тексты разметки диалога правил (ui_src/index.html:611-629).
AUP_HTML_TEXTS = {
    "kAupTitle": "Правила использования",
    "kAupCheck": "Правила использования приняты",
    "kAupAccept": "Принять",
    "kAupDecline": "Отклонить",
}

# Тексты оверлея первого хранилища (ui_src/index.html:645-669); разметка
# <b> снимается перед сверкой - канон несёт её только для выделения.
WIZARD_HTML_TEXTS = {
    "kWizardTitle": "Где хранить видео?",
    "kWizardText": (
        "Omnistash индексирует и скачивает в папки-хранилища. Укажите первую: "
        "позже можно добавить ещё (внешний диск, сетевой шар) и выбрать, куда "
        "качать, при каждой загрузке."
    ),
    "kWizardMuted": (
        "Папку можно сменить в любой момент в настройках; смена пути не "
        "перекачивает файлы."
    ),
    "kWizardAdd": "Добавить папку",
    "kWizardLater": "Настроить позже",
}

# Подписи поля пути живут атрибутами (placeholder/aria-label), поэтому
# сверяются с разметкой как есть, а не со снятыми тегами.
WIZARD_HTML_ATTRS = {
    "kWizardPathLabel": "Путь папки хранилища",
    "kWizardPathHint": "путь папки хранилища…",
}


def first_run_problems(first_run_text: str | None = None,
                       app_text: str | None = None) -> list[str]:
    """Первый запуск (W6) сверен с каноном: AUP-диалог и оверлей хранилища.

    Диалог правил спрашивается по legal_state (aup_accepted_at пуст), галка
    обязательна, вход ведёт на отказ (§3.8: Escape/крестик ничего не пишут),
    принятие - `legal_accept {aup, first_send}` под queue (app/http/scopes.py)
    и больше не повторяется; оверлей хранилища спрашивается только по
    прочитанному пустому storages_list, путь пишется текстом, добавление -
    `storage_add {path}` под sources, «Настроить позже» скрывает его на сессию.
    Тексты - строки app.js и index.html, не выдуманные клиентом."""
    if first_run_text is None:
        if not FIRST_RUN_FILE.is_file():
            return ["first_run.dart не построен: первый запуск (W6) "
                    "отсутствует - правила и первое хранилище не спрашиваются"]
        first_run_text = FIRST_RUN_FILE.read_text(encoding="utf-8")
    if app_text is None:
        app_text = APP_FILE.read_text(encoding="utf-8")
    js_text = JS.read_text(encoding="utf-8")
    flat = js_flat(js_text)
    html_flat = re.sub(r"\s+", " ", HTML.read_text(encoding="utf-8"))
    html_plain = re.sub(r"<[^>]+>", "", html_flat)
    problems: list[str] = []

    for name, needle in AUP_JS_TEXTS.items():
        if needle not in flat:
            problems.append(f"ui_src/app.js не содержит текст {needle!r} "
                            f"(константа {name}) - сверка AUP-диалога потеряла "
                            "источник канона")
            continue
        if dart_text_constant(first_run_text, name, "first_run.dart") != needle:
            problems.append(f"first_run.dart: {name} != канон app.js ({needle!r}) "
                            "- правила названы словами, которых канон не знает")

    for table, source in ((AUP_HTML_TEXTS, html_flat),
                          (WIZARD_HTML_TEXTS, html_plain),
                          (WIZARD_HTML_ATTRS, html_flat)):
        for name, needle in table.items():
            if needle not in source:
                problems.append(f"ui_src/index.html не содержит текст {needle!r} "
                                f"(константа {name}) - сверка первого запуска "
                                "потеряла источник канона")
                continue
            if dart_text_constant(first_run_text, name, "first_run.dart") != needle:
                problems.append(f"first_run.dart: {name} != канон index.html "
                                f"({needle!r}) - оверлей назван другими словами")

    # Права целей: legal_accept, storage_add и чтение списка хранилищ.
    for target, const in (("legal_accept", "kAupScope"),
                          ("storage_add", "kWizardScope"),
                          ("storages_list", "kWizardReadScope")):
        required = scopes.scope_for(target)
        got = dart_text_constant(first_run_text, const, "first_run.dart")
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - первый "
                            "запуск шлёт цель, которой нет на сервере")
        elif required != got:
            problems.append(f"цель {target}: право {got!r} != SCOPE_OF "
                            f"{required!r} - вызов ушёл бы без подписанного права")

    # Механизм диалога §3.8: вход на отказ, галка до принятия, без крестика.
    if "exitName: 'decline'" not in first_run_text:
        problems.append("first_run.dart: диалог правил не ведёт вход на отказ - "
                        "Enter принял бы согласие (§3.8)")
    if not re.search(r"onPressed:\s*checked\s*\?", first_run_text):
        problems.append("first_run.dart: «Принять» не держится disabled до "
                        "галки - согласие принялось бы молча (§3.8)")
    if "showExitIcon: false" not in first_run_text:
        problems.append("first_run.dart: у диалога правил есть крестик, а канон "
                        "legalDialog его не рисует - выход один, «Отклонить»")
    if "exitName: 'later'" not in first_run_text:
        problems.append("first_run.dart: оверлей хранилища не ведёт вход на "
                        "«Настроить позже» - Escape не закрыл бы его (§3.8)")

    # Оболочка: чтение legal_state, отказ ничего не пишет, принятие - под
    # правом queue и один раз.
    if "call('legal_state'" not in app_text:
        problems.append("app.dart не читает legal_state - правила спрашивались "
                        "бы из локальной памяти, а не факта сервера")
    ask_body = _dart_body(app_text, "_askAup", "app.dart")
    if "if (_aupAsked) return;" not in ask_body:
        problems.append("app.dart: _askAup не помнит, что вопрос задан - диалог "
                        "правил повторялся бы")
    denied_at = max(ask_body.find("kAupDenied"),
                    ask_body.find("_L10n.firstRunAupDenied"))
    accept_at = ask_body.find("_acceptAup()")
    if ("accepted != true" not in ask_body or denied_at < 0 or accept_at < 0
            or denied_at > accept_at):
        problems.append("app.dart: отказ не отделён от принятия - Escape/крестик "
                        "могли бы записать согласие (§3.8)")
    accept_body = _dart_body(app_text, "_acceptAup", "app.dart")
    if "'legal_accept'" not in accept_body:
        problems.append("app.dart: принятие не регистрируется legal_accept")
    if "{'aup': true, 'first_send': true}" not in accept_body:
        problems.append("app.dart: legal_accept не той формы - канон фиксирует "
                        "{aup, first_send} (app/legal.py)")
    if "access.has(kAupScope)" not in accept_body:
        problems.append("app.dart: право queue не подписано до legal_accept (§4)")

    # Оболочка: список хранилищ, оверлей только по прочитанному пустому,
    # путь текстом и storage_add {path} под sources.
    if "call('storages_list'" not in app_text:
        problems.append("app.dart не читает storages_list - оверлей первого "
                        "хранилища решался бы без списка")
    wizard_body = _dart_body(app_text, "_maybeWizard", "app.dart")
    if "_storagesDismissed = true" not in wizard_body:
        problems.append("app.dart: «Настроить позже» не скрывает оверлей на "
                        "сессию - он возвращался бы каждым тиком")
    add_body = _dart_body(app_text, "_addStorage", "app.dart")
    if "'storage_add'" not in add_body or "{'path': path}" not in add_body:
        problems.append("app.dart: добавление папки не шлёт storage_add {path} - "
                        "сервер не понял бы, что добавить")
    if "access.has(kWizardScope)" not in add_body:
        problems.append("app.dart: право sources не подписано до storage_add (§4)")

    # Константы без пары в таблицах сверки - выдуманный текст (§8).
    declared = re.findall(r"const String (\w+) =\s*r?'[^']*", first_run_text)
    known = (set(AUP_JS_TEXTS) | set(AUP_HTML_TEXTS) | set(WIZARD_HTML_TEXTS)
             | set(WIZARD_HTML_ATTRS)
             | {"kAupScope", "kWizardScope", "kWizardReadScope",
                "kAupRightsPending"})
    orphan = sorted(set(declared) - known)
    if orphan:
        problems.append(f"first_run.dart: константы {orphan} не имеют пары в "
                        "таблицах сверки (канон app.js/index.html) - клиент "
                        "выдумал текст первого запуска (§8)")
    return problems


# -- дерево библиотеки и панель папки (W6) -------------------------------------

TREE_FILE = LIB / "library_tree.dart"
LIBRARY_API = ROOT / "app" / "api" / "library.py"
CORE_API = ROOT / "app" / "api" / "core.py"

# Тексты канона дерева и панели папки: renderTree/updateCollectionBar/
# bindCollections (ui_src/app.js:2805-2984).
TREE_JS_TEXTS = {
    "kTreePoolLabel": "Пул",
    "kTreeChannelsLabel": "Каналы",
    "kTreePlaylistsLabel": "Плейлисты",
    "kTreeCollectionsLabel": "Коллекции",
    "kTreeNoChannels": "нет каналов",
    "kTreeNoPlaylists": "нет плейлистов",
    "kTreeNoCollections": "нет коллекций",
    "kTreeUnnamed": "Без названия",
    "kTreePoolIcon": "📥",
    "kTreeChannelIcon": "▶",
    "kTreePlaylistIcon": "☰",
    "kTreeCollectionIcon": "📁",
    "kCollectionTitlePrefix": "Папка «",
    "kCollectionTitleSuffix": "» · ",
    "kCollectionCreateTip": "Новая папка (можно из видео разных площадок)",
    "kCollectionCreatePrompt": "Имя новой коллекции:",
    "kCollectionRenamePrompt": "Новое имя папки:",
    "kCollectionAddedPrefix": "Добавлено в папку: ",
    "kCollectionRemovedPrefix": "Убрано из папки: ",
    "kCollectionDeleteCancelled": "Удаление папки отменено",
    "kCollectionNoSelection": "Сначала выделите строки",
    "kCollectExistingPrefix": "Существующие папки:",
    "kCollectPromptHint": "Введите номер или новое имя:",
    "kCollectNoFoldersHint": "Папок пока нет - введите имя новой:",
}

# Строки разметки панели: ui_src/index.html (sel-bar 180-201, col-bar 204-216).
TREE_HTML_TEXTS = {
    "kCollectionRenameLabel": "Переименовать…",
    "kCollectionDeleteLabel": "Удалить папку",
    "kCollectionRemoveLabel": "Убрать из папки",
    "kCollectionDownloadAllLabel": "Скачать всё",
    "kCollectionOpsLabel": "Операции…",
    "kCollectionAddToLabel": "В коллекцию…",
}

# Фрагменты разрушительного диалога удаления папки (канон legalDialog,
# app.js:2969-2975): имя и N вставляются между фрагментами.
TREE_DELETE_FRAGMENTS = {
    "kCollectionDeleteTitlePrefix": "Удалить папку «",
    "kCollectionDeleteTitleSuffix": "»?",
    "kCollectionDeleteBodyHead": "Убираются только связи папки (",
    "kCollectionDeleteBodyTail":
        "): строки видео и файлы на диске НЕ трогаются. Папку можно создать "
        "снова - «В коллекцию…»\nили «Операции…» вернут связи выбранным строкам.",
    "kCollectionDeleteCheck":
        "Подтверждаю: убрать папку (строки и файлы остаются)",
}

# Клиентские подписи, у которых нет строки канона (названы, а не молча):
# группа медиатек не рисуется браузером этой ревизии (сервер её отдаёт,
# app/repo.py:1211-1217), полоса медиатек над списком - тоже клиентская
# (канон держит медиатеки только узлами дерева), у «+» нет текста
# (только title), диалоги имени и сводки - форма клиента, непрочитанный
# счётчик и непрочитанные медиатеки - честные подписи §8.
TREE_CLIENT_ONLY = {
    "kTreeLibrariesLabel", "kTreeNoLibraries", "kTreeLibraryIcon",
    "kLibraryCreateLabel", "kLibraryEditLabel", "kActionsAria",
    "kLibrariesUnread", "kLibrariesRefusedPrefix",
    "kCollectionCountPending", "kCollectionAddSelected",
    "kCollectionCreateAccept", "kCollectionRenameAccept",
    "kCollectionCreatedPrefix", "kCollectionRenamedPrefix",
    "kCollectionDeleted",
    "kCollectPickAccept", "kCollectUnreadPrefix",
}


def _py_block(src: str, name: str) -> str:
    """Тело python-функции/метода по имени (до следующего def любого отступа)."""
    start = src.find(f"def {name}(")
    if start < 0:
        raise AssertionError(f"в источнике нет функции {name} - сверка потеряла "
                             "источник")
    match = re.search(r"\n\s*(?:async )?def ", src[start + 1:])
    end = start + 1 + match.start() if match else len(src)
    return src[start:end]


def repo_scope_types() -> list[str]:
    """Типы областей, которые принимает repo.list_videos: pool (дефолт) + ветки."""
    block = _py_block(REPO.read_text(encoding="utf-8"), "list_videos")
    if 'scope = scope or {"type": "pool"}' not in block:
        raise AssertionError("repo.list_videos не держит дефолт пула - сверка "
                             "областей потеряла источник")
    types = re.findall(r'scope\.get\("type"\) == "([a-z]+)"', block)
    if not types:
        raise AssertionError("в repo.list_videos нет веток scope - сверка "
                             "областей потеряла источник")
    # Вторая ветка collection в функции - порядок строк папки (position),
    # не новый тип области: порядок первого появления сохранён.
    return ["pool"] + list(dict.fromkeys(types))


def repo_tree_keys() -> list[str]:
    """Ключи снимка repo.tree (return {...} дерева)."""
    block = _py_block(REPO.read_text(encoding="utf-8"), "tree")
    ret = re.search(r"return \{([\s\S]*?)\}", block)
    if not ret:
        raise AssertionError("repo.tree не возвращает словарь - сверка дерева "
                             "потеряла источник")
    keys = re.findall(r'"([a-z_]+)":', ret.group(1))
    if not keys:
        raise AssertionError("return repo.tree разобрался без ключей")
    return keys


def _dart_map_after(body: str, target: str) -> set[str]:
    """Ключи литерального map, переданного сразу после имени цели."""
    index = body.find(f"'{target}'")
    if index < 0:
        return set()
    start = body.find("{", index)
    if start < 0:
        return set()
    depth = 0
    for position in range(start, len(body)):
        char = body[position]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return set(re.findall(r"'([a-z_]+)':", body[start:position + 1]))
    return set()


# Цели панели папки и методы экрана, которые их проводят.
TREE_TARGET_BODIES = {
    "collection_create": "_createCollection",
    "collection_rename": "_renameCollection",
    "collection_delete": "_deleteCollection",
    "collection_edit": "_editCollection",
}


def tree_problems(tree_text: str | None = None,
                  view_text: str | None = None) -> list[str]:
    """Дерево библиотеки и панель папки (W6) сверены с каноном и бэкендом.

    Области дерева - ровно те типы, что принимает repo.list_videos; ключи
    снимка и поля узлов - из repo.tree/collection_list/libraries_list (поле,
    которого сервер не отдаёт, названо выдуманным); тексты - строки
    ui_src/app.js и index.html; четыре цели папки - методы app/api/library.py
    под правом SCOPE_OF (sources), право подписано до запроса; формы тел -
    ключи request.get(...) сервера; непрочитанное дерево названо и не
    притворяется пустыми группами (§8); выбор области уходит в scope
    list_videos.
    """
    if tree_text is None:
        if not TREE_FILE.is_file():
            return ["library_tree.dart не построен: дерево областей и панель "
                    "папки (W6) отсутствуют - выбор области не меняет список"]
        tree_text = TREE_FILE.read_text(encoding="utf-8")
    view = (view_text if view_text is not None
            else (LIB / "library_view.dart").read_text(encoding="utf-8"))
    js_text = JS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    flat = js_flat(js_text)
    flat_html = re.sub(r"\s+", " ", html)
    repo_src = REPO.read_text(encoding="utf-8")
    problems: list[str] = []

    # Тексты: каждая константа повторяет строку канона.
    for name, needle in TREE_JS_TEXTS.items():
        if needle not in flat:
            problems.append(f"ui_src/app.js не содержит текст {needle!r} "
                            f"(константа {name}) - сверка дерева потеряла "
                            "источник канона")
            continue
        if dart_text_constant(tree_text, name, "library_tree.dart") != needle:
            problems.append(f"library_tree.dart: {name} != канон ({needle!r}) - "
                            "два клиента называют дерево разными словами")
    for name, needle in TREE_HTML_TEXTS.items():
        if needle not in flat_html:
            problems.append(f"ui_src/index.html не содержит текст {needle!r} "
                            f"(константа {name}) - сверка панели папки потеряла "
                            "источник")
            continue
        if dart_text_constant(tree_text, name, "library_tree.dart") != needle:
            problems.append(f"library_tree.dart: {name} != канон index.html "
                            f"({needle!r}) - панель папки названа другими словами")
    for name, needle in TREE_DELETE_FRAGMENTS.items():
        if needle not in flat:
            problems.append(f"ui_src/app.js не содержит фрагмент {needle!r} "
                            f"(константа {name}) - сверка удаления папки потеряла "
                            "источник")
            continue
        if dart_text_constant(tree_text, name, "library_tree.dart") != needle:
            problems.append(f"library_tree.dart: {name} != канон ({needle!r}) - "
                            "диалог удаления папки назван другими словами")

    # Области: те же типы, что принимает сервер.
    expected_types = repo_scope_types()
    got_types = dart_string_list(tree_text, "kScopeTypes", "library_tree.dart")
    if got_types != expected_types:
        problems.append(f"области Flutter {got_types} != сервер {expected_types} "
                        "(app/repo.py: list_videos scope) - узел дерева открыл бы "
                        "область, которой сервер не знает, или потерял область канона")

    # Ключи снимка дерева: repo.tree отдаёт их все, клиент обязан их читать.
    expected_keys = repo_tree_keys()
    got_keys = dart_string_list(tree_text, "kTreeKeys", "library_tree.dart")
    if sorted(got_keys) != sorted(expected_keys):
        problems.append(f"ключи дерева Flutter {got_keys} != repo.tree "
                        f"{expected_keys} - группа канона потеряна или выдумана")
    for key in expected_keys:
        if f"'{key}'" not in tree_text:
            problems.append(f"library_tree.dart не читает узел tree.{key} - "
                            "группа канона потеряна")
    core_src = CORE_API.read_text(encoding="utf-8")
    if '"tree": repo.tree(conn' not in core_src:
        problems.append("app/api/core.py не отдаёт tree в poll - сверка дерева "
                        "потеряла источник снимка")
    if dart_text_constant(tree_text, "kTreeKey", "library_tree.dart") != "tree":
        problems.append("library_tree.dart: kTreeKey != 'tree' - дерево читается "
                        "не из снимка poll")

    # Поля узлов - только те, что отдаёт бэкенд.
    sources = {
        "tree": _py_block(repo_src, "tree"),
        "collection": _py_block(repo_src, "collection_list"),
        "library": _py_block(repo_src, "libraries_list"),
    }
    # lib - узел снимка poll.tree (навигация: id/name/preset); row - строка
    # libraries_list (счётчик и ошибка фильтра - единственный источник COUNT).
    node_source = {"pool": "tree", "ch": "tree", "pl": "tree",
                   "lib": "tree", "c": "collection",
                   "item": "collection", "node": "collection",
                   "row": "library"}
    for variable, key in re.findall(
            r"\b(pool|ch|pl|lib|c|item|node|row)\??\['([a-z_]+)'\]", tree_text):
        source_name = node_source[variable]
        if not re.search(rf"\b{key}\b", sources[source_name]):
            problems.append(f"library_tree.dart читает {variable}['{key}'], "
                            f"которого нет в {source_name} - поле узла выдумано "
                            "клиентом")

    # Цели папки: методы сервера, их ключи запроса и право SCOPE_OF.
    api_src = LIBRARY_API.read_text(encoding="utf-8")
    server_keys: dict[str, set[str]] = {}
    for target in TREE_TARGET_BODIES:
        block = _py_block(api_src, target)
        server_keys[target] = set(re.findall(
            r'request\.get\("([a-z_]+)"\)', block))
        if not server_keys[target]:
            problems.append(f"app/api/library.py: {target} не читает "
                            "request.get(...) - сверка формы тела потеряла источник")
    dart_targets = dart_string_list(tree_text, "kCollectionTargets",
                                    "library_tree.dart")
    if sorted(dart_targets) != sorted(server_keys):
        problems.append(f"цели папки Flutter {dart_targets} != методы "
                        f"app/api/library.py {sorted(server_keys)} - кнопка без "
                        "цели или цель без кнопки")
    scope_const = dart_text_constant(tree_text, "kCollectionScope",
                                     "library_tree.dart")
    for target in dart_targets:
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - панель "
                            "папки шлёт цель, которой нет на сервере")
            continue
        if required != scope_const:
            problems.append(f"цель {target}: право панели {scope_const!r} != "
                            f"SCOPE_OF {required!r} - вызов ушёл бы без "
                            "подписанного права")

    # Подпись права до запроса и проводка целей на экране.
    sign_body = _dart_body(view, "_signedForCollection", "library_view.dart")
    if "access.has(kCollectionScope)" not in sign_body:
        problems.append("library_view.dart: право папки не подписано до запроса "
                        "(нет access.has(kCollectionScope)) - §4")
    call_body = _dart_body(view, "_collectionCall", "library_view.dart")
    if "bulkCall" not in call_body or "kCollectionScope" not in call_body:
        problems.append("library_view.dart: вызов папки не идёт через bulkCall с "
                        "правом sources - гейт права обойдён")
    for target, body_name in TREE_TARGET_BODIES.items():
        body = _dart_body(view, body_name, "library_view.dart")
        if "_signedForCollection()" not in body:
            problems.append(f"library_view.dart: {body_name} не подписывает право "
                            "папки до запроса - цель ушла бы серверу молча (§4)")
        if f"'{target}'" not in body:
            problems.append(f"library_view.dart: {body_name} не проводит "
                            f"{target} - кнопка ничего не сделала бы")
        if target == "collection_edit":
            # Тело связи собирают два входа: явные строки/папка (_collectAdd)
            # и группа (_collectGroup, add_group + контекст list) - сервер
            # читает ключи обоих, сверка тоже.
            chunks = [body,
                      _dart_body(view, "_collectGroup", "library_view.dart")]
            got = set()
            for chunk in chunks:
                got |= set(re.findall(
                    r"'(add|remove|add_group|list)'", chunk))
                if "'id': id" in chunk or "'id': target.id" in chunk:
                    got.add("id")
        else:
            got = _dart_map_after(body, target)
        expected = server_keys.get(target, set())
        missing = sorted(expected - got)
        extra = sorted(got - expected)
        if missing:
            problems.append(f"library_view.dart: {target} не шлёт ключи "
                            f"{missing} (app/api/library.py) - сервер не понял "
                            "бы запрос")
        if extra:
            problems.append(f"library_view.dart: {target} шлёт ключи {extra}, "
                            "которых нет в app/api/library.py - поле выдумано "
                            "клиентом")

    # Scope области уходит в КАЖДЫЙ запрос списка (включая чтение строк
    # папки для явного списка id целей связей).
    for body_name in ("_loadFirst", "_loadMore", "_reloadLoadedPages",
                      "_folderRowIds", "_groupRowIds"):
        if "'scope': _scope" not in _dart_body(view, body_name,
                                              "library_view.dart"):
            problems.append(f"library_view.dart: {body_name} не шлёт scope - "
                            "выбор области в дереве не влиял бы на список")

    # Встройка дерева и чтение poll.tree.
    if "import 'library_tree.dart'" not in view:
        problems.append("library_view.dart не импортирует library_tree.dart - "
                        "дерево не встроено")
    if "LibraryTree(" not in view:
        problems.append("library_view.dart не строит LibraryTree - области "
                        "библиотеки не видны")
    if "LibraryActionBar(" not in view:
        problems.append("library_view.dart не строит LibraryActionBar - операции "
                        "папки и выделения не видны")
    if "kTreeKey" not in _dart_body(view, "_pollJournal", "library_view.dart"):
        problems.append("library_view.dart: poll не читает дерево (kTreeKey) - "
                        "снимок poll.tree потерян")
    if "_openScope(" not in _dart_body(view, "_selectScope", "library_view.dart"):
        problems.append("library_view.dart: выбор области не открывает её - "
                        "узел дерева менял бы только подсветку")
    if "_loadFirst()" not in _dart_body(view, "_openScope", "library_view.dart"):
        problems.append("library_view.dart: открытие области не перечитывает "
                        "список - строки прежней области остались бы под новым фильтром")

    # Непрочитанное названо и не притворяется пустым.
    unread = dart_text_constant(tree_text, "kTreeUnread", "library_tree.dart")
    if "tree" not in unread:
        problems.append("library_tree.dart: текст непрочитанного дерева не "
                        "называет poll поле tree - пустота выглядела бы ответом")
    for name in ("kTreeNoChannels", "kTreeNoPlaylists", "kTreeNoCollections"):
        empty = dart_text_constant(tree_text, name, "library_tree.dart")
        if empty in unread:
            problems.append(f"library_tree.dart: непрочитанное дерево обещает "
                            f"{empty!r} - молчание прочиталось бы пустым списком (§8)")
    if ("kTreeUnread" not in _dart_body(tree_text, "build", "library_tree.dart")
            and "_L10n.libraryTreeTreeUnread"
            not in _dart_body(tree_text, "build", "library_tree.dart")):
        problems.append("library_tree.dart: ветка непрочитанного дерева не "
                        "названа в build - пустые группы выглядели бы ответом")
    field_unread = dart_text_constant(tree_text, "kTreeFieldUnreadPrefix",
                                      "library_tree.dart")
    if "tree" not in field_unread:
        problems.append("library_tree.dart: непрочитанное поле группы не "
                        "называет poll tree")
    pending = dart_text_constant(tree_text, "kCollectionCountPending",
                                 "library_tree.dart")
    if "не прочитан" not in pending:
        problems.append("library_tree.dart: непрочитанный счётчик папки не "
                        "назван - ноль выглядел бы пустой папкой (§8)")
    title_body = _dart_body(view, "_collectionTitle", "library_view.dart")
    for needle, localized in (
            ("kCollectionTitlePrefix",
             "_L10n.libraryTreeCollectionTitlePrefix"),
            ("kCollectionCountPending",
             "_L10n.libraryTreeCollectionCountPending"),
            ("pluralRows", None)):
        if needle not in title_body and not (localized
                                             and localized in title_body):
            problems.append(f"library_view.dart: заголовок папки не читает "
                            f"{needle} - канон updateCollectionBar потерян")
    if f'aria-label="{dart_text_constant(tree_text, "kTreeAria", "library_tree.dart")}"' not in html:
        problems.append("library_tree.dart: kTreeAria != aria-label дерева "
                        "(index.html:91)")

    # Панель папки: «Скачать всё», «Операции…» и «В коллекцию…» встроены и
    # проводят канонные запросы (index.html:210-213, app.js:2908-2956,
    # 7305-7308). Право подписывает хозяин экрана до вызова.
    for needle, reason in (
        ("onDownloadFolder: _downloadFolder",
         "«Скачать всё» панели папки не встроена - цель мертва"),
        ("onBulkFolder: _openFolderBulk",
         "«Операции…» панели папки не встроена - цель мертва"),
        ("onCollectFolder: _collectFolder",
         "«В коллекцию…» панели папки не встроена - цель мертва"),
        ("onCollectSelected: _collectSelected",
         "«В коллекцию…» панели выделения не встроена - цель мертва"),
        ("CollectionPickDialog(", "диалог выбора папки не строится"),
    ):
        if needle not in view:
            problems.append(f"library_view.dart: {reason} ({needle})")
    download_body = _dart_body(view, "_downloadFolder", "library_view.dart")
    for key in ("'bulk_download'", "'collection_id': _collectionId()", "'storage_id'"):
        if key not in download_body:
            problems.append(f"library_view.dart: «Скачать всё» папки не шлёт {key} - "
                            "выкачка папки ушла бы без цели или хранилища")
    collect_body = _dart_body(view, "_collectAdd", "library_view.dart")
    for needle, reason in (
        ("'collection_edit'", "строки не добавляются в папку"),
        ("'add': ids", "collection_edit не шлёт add"),
        ("kCollectionNoSelection", "пустой выбор не назван причиной"),
    ):
        if needle not in collect_body and not (
                needle == "kCollectionNoSelection"
                and "_L10n.libraryTreeCollectionNoSelection" in collect_body):
            problems.append(f"library_view.dart: _collectAdd - {reason} ({needle})")
    # Выбор папки общий для трёх входов (выделение, папка, группа): список,
    # создание и непрочитанное живут там, а не в _collectAdd.
    pick_body = _dart_body(view, "_pickCollectionTarget", "library_view.dart")
    for needle, reason in (
        ("'collections_list'", "список папок не читается"),
        ("'collection_create'", "новая папка не создаётся"),
        ("unread: unread", "непрочитанный список папок не доходит до диалога"),
    ):
        if needle not in pick_body:
            problems.append(
                f"library_view.dart: _pickCollectionTarget - {reason} ({needle})")

    # Медиатеки: источник - libraries_list домена libraries под правом read;
    # отказ назван в группе дерева; «+ медиатека» и правка текущей живут в
    # заголовке группы (M1 убрал отдельную полосу чипсов), а пустая медиатека
    # называет фильтр, а не показывает пустой экран.
    if "call('libraries_list'" not in view:
        problems.append("library_view.dart не читает libraries_list - группа "
                        "медиатек не имеет источника (app/api/libraries.py)")
    libraries_api = (ROOT / "app" / "api" / "libraries.py").read_text(encoding="utf-8")
    if "def libraries_list(" not in libraries_api:
        problems.append("app/api/libraries.py не имеет libraries_list - сверка "
                        "медиатек потеряла источник")
    if scopes.scope_for("libraries_list") != "read":
        problems.append("libraries_list не под правом read - группа медиатек "
                        "читала бы список без подписанного права")
    if "librariesUnread: _librariesError" not in view:
        problems.append("library_view.dart не передаёт отказ библиотек в дерево - "
                        "непрочитанное выглядело бы пустой группой")
    if "onCreateLibrary: () => _openLibraryEditor()" not in view:
        problems.append("library_view.dart не ведёт «+ медиатека» к редактору")
    if "onEditLibrary: (Map<String, Object?> library) =>" not in view:
        problems.append("library_view.dart не ведёт правку медиатеки к редактору")
    if "onScope: _selectScope" not in view:
        problems.append("library_view.dart не ведёт дерево областью экрана - "
                        "выбор узла не менял бы список")
    try:
        empty_body = _dart_body(view, "_emptyLibrary", "library_view.dart")
    except AssertionError:
        problems.append("library_view.dart: пустая медиатека не имеет вида "
                        "(нет _emptyLibrary) - пустой экран выглядел бы ответом")
    else:
        for needle, localized in (
                ("kLibraryEmptyText", "_L10n.libraryViewLibraryEmptyText"),
                ("kLibraryFilterPrefix", "_L10n.libraryViewLibraryFilterPrefix")):
            if needle not in empty_body and localized not in empty_body:
                problems.append(f"library_view.dart: пустая медиатека не читает "
                                f"{needle} - пусто не отличить от «не подходит»")


    # Константы без пары в таблицах сверки - выдуманный текст (§8).
    declared = re.findall(r"const String (\w+) =\s*r?'[^']*", tree_text)
    known = (set(TREE_JS_TEXTS) | set(TREE_HTML_TEXTS)
             | set(TREE_DELETE_FRAGMENTS) | TREE_CLIENT_ONLY
             | {"kTreeUnread", "kTreeFieldUnreadPrefix", "kTreeAria",
                "kTreeKey", "kCollectionScope"})
    orphan = sorted(set(declared) - known)
    if orphan:
        problems.append(f"library_tree.dart: константы {orphan} не имеют пары в "
                        "таблицах сверки (канон app.js/index.html или названные "
                        "клиентские) - клиент выдумал текст состояния (§8)")
    return problems


# -- редактор фильтра медиатеки (Б6c) -----------------------------------------

FILTER_FILE = LIB / "library_filter.dart"
LIBRARIES_API = ROOT / "app" / "api" / "libraries.py"
FILTERS_SRC = ROOT / "app" / "library_filters.py"

# Подписи редактора, которых канон этой ревизии не рисует (в ui_src/app.js
# медиатеки есть только областью списка, редактор - первый клиент формы), и
# структурные строки (имена целей и прав, префиксы состояний): каждая
# `const String` файла обязана иметь пару здесь - проверка ниже не пропустит
# выдуманный текст (§8).
FILTER_CLIENT_ONLY = {
    "kFilterCreateTitle", "kFilterEditTitle", "kFilterNameLabel",
    "kFilterNameHint", "kFilterMediaTitle", "kFilterPlatformTitle",
    "kFilterStorageTitle", "kFilterStatusTitle", "kFilterPlatformTagsTitle",
    "kFilterLocalTagsTitle", "kFilterLocalTagsHint", "kFilterRatingTitle",
    "kFilterWatchedTitle", "kFilterQueryTitle", "kFilterQueryHint",
    "kFilterAny", "kFilterWatchedAny", "kFilterWatchedYes",
    "kFilterWatchedNo", "kFilterSaveLabel", "kFilterCancelLabel",
    "kFilterDeleteLabel", "kFilterNoPlatforms", "kFilterNoTags",
    "kFilterDeleteTitlePrefix", "kFilterDeleteTitleSuffix",
    "kFilterDeleteBodyPrefix", "kFilterDeleteBodyTail",
    "kFilterDeleteCheck", "kFilterDeleted", "kFilterSavedPrefix",
    "kFilterDeleteCancelled",
    # Группы условий (v2): канон редактор не рисует, подписи клиентские.
    "kFilterMatchTitle", "kFilterMatchAll", "kFilterMatchAny",
    "kFilterGroupTitlePrefix", "kFilterGroupAddLabel",
    "kFilterGroupRemoveLabel", "kFilterGroupMatchTitle",
}

FILTER_KNOWN_EXTRA = {
    "kSpecMatch", "kSpecMatchAny", "kFilterReadScope", "kFilterWriteScope",
    "kLibraryPreviewTarget", "kLibraryCreateTarget", "kLibraryEditTarget",
    "kLibraryDeleteTarget", "kTagsPopularTarget", "kPlatformsListTarget",
    "kFilterPreviewPrefix", "kFilterPreviewPending",
    "kFilterPreviewNoCount", "kFilterPreviewAriaPrefix",
    "kFilterNoFieldPrefix", "kFilterOtherRulesPrefix", "kFilterCountPending",
}


def dart_string_map(text: str, name: str, source: str) -> dict[str, str]:
    """Литеральный `const Map<String, String>` Dart (подписи, операторы)."""
    match = re.search(
        rf"const Map<String, String> {name} = <String, String>\{{(.*?)\}};",
        text, flags=re.S)
    if not match:
        raise AssertionError(f"в {source} нет карты {name} - сверка потеряла "
                             "источник")
    return dict(re.findall(r"'([^']*)':\s*'([^']*)'", match.group(1)))


def js_status_order(js: str) -> list[str]:
    """Порядок статусов фильтра канона (`STATUS_ORDER`, app.js:38-39)."""
    match = re.search(r"var STATUS_ORDER = \[(.*?)\];", js, flags=re.S)
    if not match:
        raise AssertionError("в ui_src/app.js нет STATUS_ORDER - сверка "
                             "статусов потеряла канон")
    return re.findall(r"\"([a-z_]+)\"", match.group(1))


def js_status_labels(js: str) -> dict[str, str]:
    """Подписи статусов канона (`statusLabel`, app.js:1234-1241)."""
    body = _js_body(js, "statusLabel")
    match = re.search(r"var known = \{(.*?)\};", body, flags=re.S)
    if not match:
        raise AssertionError("в statusLabel канона нет карты подписей")
    return dict(re.findall(r"([a-z_]+):\s*\"([^\"]*)\"", match.group(1)))


def repo_media_labels(repo_src: str) -> dict[str, str]:
    """Подписи типа дорожки сервера (`MEDIA_LABELS`, app/repo.py:41-42)."""
    match = re.search(r"MEDIA_LABELS = \{(.*?)\}", repo_src, flags=re.S)
    if not match:
        raise AssertionError("в app/repo.py нет MEDIA_LABELS - сверка типов "
                             "медиа потеряла источник")
    return dict(re.findall(r"\"([a-z]+)\":\s*\"([^\"]*)\"", match.group(1)))


# Цели редактора и право, под которым каждая объявлена в app/http/scopes.py.
FILTER_TARGETS = {
    "kLibraryPreviewTarget": "read",
    "kTagsPopularTarget": "read",
    "kPlatformsListTarget": "read",
    "kLibraryCreateTarget": "sources",
    "kLibraryEditTarget": "sources",
    "kLibraryDeleteTarget": "sources",
}

# Метод экрана, который проводит цель: тело обязано называть её константой.
FILTER_TARGET_BODIES = {
    "kLibraryPreviewTarget": "_runPreview",
    "kTagsPopularTarget": "_loadTags",
    "kPlatformsListTarget": "_loadPlatforms",
    "kLibraryCreateTarget": "_save",
    "kLibraryEditTarget": "_save",
    "kLibraryDeleteTarget": "_delete",
}


def library_filter_problems(filter_text: str | None = None,
                            view_text: str | None = None,
                            tree_text: str | None = None) -> list[str]:
    """Редактор медиатеки (Б6c) сверен со спецификацией фильтра и правами.

    Форма фильтра - единственный компилятор app/library_filters.py: поля и
    операторы формы обязаны быть его белым списком, версия и match - его
    константами, значения watched - его WATCHED_VALUES. Подписи статусов и
    типов дорожки - канон app.js/repo.py. Цели editor'а (preview/tags/
    platforms - read, create/edit/delete - sources) сверяются с SCOPE_OF, и
    право подписано в теле ДО вызова. Превью не вычисляется на клиенте: тело
    `_runPreview` шлёт фильтр в библиотеку, называет отказ сервера и не
    выдаёт ответ без total за ноль; правка коалесится debounce-ом, а ответ
    старого запроса не затирает новый. Удаление - разрушительный диалог,
    называющий N, и цель с confirm: true.
    """
    if filter_text is None:
        if not FILTER_FILE.is_file():
            return ["library_filter.dart не построен: редактор медиатеки "
                    "(Б6c) отсутствует - фильтр не создать и не поправить"]
        filter_text = FILTER_FILE.read_text(encoding="utf-8")
    view = (view_text if view_text is not None
            else (LIB / "library_view.dart").read_text(encoding="utf-8"))
    tree = (tree_text if tree_text is not None
            else (LIB / "library_tree.dart").read_text(encoding="utf-8"))
    js_text = JS.read_text(encoding="utf-8")
    repo_src = REPO.read_text(encoding="utf-8")
    problems: list[str] = []

    # Версия и режим - константы компилятора.
    filters_src = FILTERS_SRC.read_text(encoding="utf-8")
    if "def compile_filter(" not in filters_src:
        problems.append("app/library_filters.py не имеет compile_filter - "
                        "сверка редактора потеряла компилятор")
    libraries_api = LIBRARIES_API.read_text(encoding="utf-8")
    for target in ("library_preview", "library_create", "library_edit",
                   "library_delete"):
        if f"def {target}(" not in libraries_api:
            problems.append(f"app/api/libraries.py не имеет {target} - "
                            "сверка редактора потеряла источник цели")
    version = re.search(r"const int kSpecVersion = (\d+);", filter_text)
    if not version:
        problems.append("library_filter.dart: нет kSpecVersion - версия "
                        "спецификации не названа")
    elif int(version.group(1)) != library_filters.SPEC_VERSION:
        problems.append(f"library_filter.dart: kSpecVersion "
                        f"{version.group(1)} != SPEC_VERSION "
                        f"{library_filters.SPEC_VERSION}")
    spec_match = dart_text_constant(filter_text, "kSpecMatch",
                                    "library_filter.dart")
    if spec_match not in library_filters.MATCH_MODES:
        problems.append(f"library_filter.dart: kSpecMatch {spec_match!r} не "
                        f"из MATCH_MODES {library_filters.MATCH_MODES}")
    spec_match_any = dart_text_constant(filter_text, "kSpecMatchAny",
                                        "library_filter.dart")
    if spec_match_any not in library_filters.MATCH_MODES:
        problems.append(f"library_filter.dart: kSpecMatchAny "
                        f"{spec_match_any!r} не из MATCH_MODES "
                        f"{library_filters.MATCH_MODES}")

    # Тип дорожки: значения компилятора, подписи сервера.
    types = dart_string_list(filter_text, "kMediaTypeOrder",
                             "library_filter.dart")
    if types != list(library_filters.MEDIA_TYPES):
        problems.append(f"library_filter.dart: типы медиа {types} != "
                        f"MEDIA_TYPES {list(library_filters.MEDIA_TYPES)}")
    expected_media = repo_media_labels(repo_src)
    got_media = dart_string_map(filter_text, "kMediaTypeLabels",
                                "library_filter.dart")
    if got_media != expected_media:
        problems.append(f"library_filter.dart: подписи типов {got_media} != "
                        f"MEDIA_LABELS app/repo.py {expected_media} - тип "
                        "назван другими словами")

    # Статусы: порядок и подписи канона app.js.
    expected_status = js_status_order(js_text)
    got_status = dart_string_list(filter_text, "kStatusOrder",
                                  "library_filter.dart")
    if got_status != expected_status:
        problems.append(f"library_filter.dart: порядок статусов {got_status} "
                        f"!= STATUS_ORDER канона {expected_status}")
    expected_labels = js_status_labels(js_text)
    got_labels = dart_string_map(filter_text, "kStatusLabels",
                                 "library_filter.dart")
    if got_labels != expected_labels:
        problems.append(f"library_filter.dart: подписи статусов {got_labels} "
                        f"!= statusLabel канона {expected_labels}")

    # Просмотрено - значения компилятора.
    watched = dart_string_list(filter_text, "kWatchedValues",
                               "library_filter.dart")
    if watched != list(library_filters.WATCHED_VALUES):
        problems.append(f"library_filter.dart: watched {watched} != "
                        f"WATCHED_VALUES {list(library_filters.WATCHED_VALUES)}")

    # Поля формы и операторы - белый список FIELD_SPECS.
    ops = dart_string_map(filter_text, "kFilterOps", "library_filter.dart")
    for field, op in sorted(ops.items()):
        if field not in library_filters.FIELD_SPECS:
            problems.append(f"library_filter.dart: поле {field!r} не из "
                            "FIELD_SPECS - сервер отказал бы правилу")
            continue
        allowed = library_filters.FIELD_SPECS[field][0]
        if op not in allowed:
            problems.append(f"library_filter.dart: оператор {op!r} не "
                            f"применим к {field!r} (допустимы {allowed})")
    spec_body = _dart_body(filter_text, "toSpec", "library_filter.dart")
    build_body = _dart_body(filter_text, "buildRules", "library_filter.dart")
    built = set(re.findall(r"add\('([a-z_]+)'", build_body))
    if built != set(ops):
        problems.append(f"library_filter.dart: buildRules строит {sorted(built)}, "
                        f"а kFilterOps объявляет {sorted(ops)} - поле "
                        "потеряно или выдумано")
    if "'op': kFilterOps[field]" not in build_body:
        problems.append("library_filter.dart: правило пишет оператор не из "
                        "kFilterOps - клиент выдумал бы оператор")
    take_body = _dart_body(filter_text, "_take", "library_filter.dart")
    parsed = set(re.findall(r"case '([a-z_]+)':", take_body))
    if parsed != set(ops):
        problems.append(f"library_filter.dart: _take читает {sorted(parsed)}, "
                        f"а kFilterOps объявляет {sorted(ops)} - сохранённое "
                        "правило не вернулось бы в форму")

    # Группы условий (v2): сохранённая группа обязана вернуться в спецификацию,
    # а форма - уметь добавить, удалить и переключить И/ИЛИ группы и верха.
    if library_filters.SPEC_VERSION >= 2:
        if "raw['groups']" not in filter_text:
            problems.append("library_filter.dart: сохранённые groups не "
                            "читаются - сохранение срезало бы группу фильтра")
        if "'groups': groupSpecs" not in spec_body:
            problems.append("library_filter.dart: toSpec не пишет groups - "
                            "правила группы потерялись бы при сохранении")
        if "'match': match" not in spec_body:
            problems.append("library_filter.dart: toSpec не пишет match "
                            "верхнего уровня - И/ИЛИ потерялся бы")
        layout = _dart_body(filter_text, "build", "library_filter.dart")
        if "groups.add" not in layout:
            problems.append("library_filter.dart: группу нельзя добавить в форме")
        if "_matchChips" not in layout:
            problems.append("library_filter.dart: у верхнего уровня нет "
                            "переключателя И/ИЛИ")
        group_body = _dart_body(filter_text, "_groupCard", "library_filter.dart")
        if "groups.remove" not in group_body:
            problems.append("library_filter.dart: группу нельзя удалить из формы")
        if "_matchChips" not in group_body:
            problems.append("library_filter.dart: у группы нет переключателя "
                            "И/ИЛИ")

    # Цели: метод сервера, право SCOPE_OF и подпись права до вызова.
    read_scope = dart_text_constant(filter_text, "kFilterReadScope",
                                    "library_filter.dart")
    write_scope = dart_text_constant(filter_text, "kFilterWriteScope",
                                     "library_filter.dart")
    for name, expected in FILTER_TARGETS.items():
        target = dart_text_constant(filter_text, name, "library_filter.dart")
        actual = scopes.scope_for(target)
        if actual is None:
            problems.append(f"library_filter.dart: цель {target} не "
                            "экспортируется по HTTP (app/http/scopes.py)")
            continue
        if actual != expected:
            problems.append(f"library_filter.dart: {name} - цель {target} под "
                            f"правом {actual!r}, а редактор ждёт {expected!r}")
        body_name = FILTER_TARGET_BODIES[name]
        body = _dart_body(filter_text, body_name, "library_filter.dart")
        if name not in body:
            problems.append(f"library_filter.dart: {body_name} не проводит "
                            f"{name} - кнопка ничего не сделала бы")
    if read_scope != "read":
        problems.append("library_filter.dart: kFilterReadScope != read - "
                        "превью читает библиотеку не под тем правом")
    if write_scope != "sources":
        problems.append("library_filter.dart: kFilterWriteScope != sources - "
                        "запись медиатеки не под тем правом")
    for body_name, scope_name in (("_loadOptions", "kFilterReadScope"),
                                  ("_runPreview", "kFilterReadScope"),
                                  ("_save", "kFilterWriteScope"),
                                  ("_delete", "kFilterWriteScope")):
        body = _dart_body(filter_text, body_name, "library_filter.dart")
        if f"access.has({scope_name})" not in body:
            problems.append(f"library_filter.dart: {body_name} не подписывает "
                            f"{scope_name} до запроса (§4)")

    # Превью - сервер, не клиент: отказ его текстом, ответ без total не ноль,
    # старый ответ не затирает новый, правка коалесится.
    preview = _dart_body(filter_text, "_runPreview", "library_filter.dart")
    for needle, reason in (
        ("_refusalOf", "отказ сервера не назван его текстом"),
        ("kFilterPreviewNoCount", "ответ без total не назван непрочитанным"),
        ("_previewError", "отказ превью не выводится в подпись"),
        ("seq != _previewSeq", "ответ старого запроса затирает новый"),
    ):
        if needle not in preview and not (
                needle == "kFilterPreviewNoCount"
                and "_L10n.libraryFilterPreviewNoCount" in preview):
            problems.append(f"library_filter.dart: _runPreview - {reason}")
    changed = _dart_body(filter_text, "_changed", "library_filter.dart")
    if "kPreviewDebounceMs" not in changed or "Timer(" not in changed:
        problems.append("library_filter.dart: правка не коалесится "
                        "debounce-таймером - превью на каждое нажатие")
    line = _dart_body(filter_text, "_previewLine", "library_filter.dart")
    if ("kFilterPreviewPending" not in line
            and "_L10n.libraryFilterPreviewPending" not in line):
        problems.append("library_filter.dart: ожидание превью не названо - "
                        "пустота выглядела бы нулём")

    # Удаление: N назван, галка обязательна, цель с confirm.
    delete = _dart_body(filter_text, "_delete", "library_filter.dart")
    if "'confirm': true" not in delete:
        problems.append("library_filter.dart: library_delete без "
                        "confirm: true - сервер отказал бы (app/api/libraries.py)")
    if "LibraryDeleteDialog(" not in delete:
        problems.append("library_filter.dart: удаление без разрушительного "
                        "диалога - цель ушла бы без подтверждения")
    for needle in ("kFilterDeleteTitlePrefix", "widget.name",
                   "kFilterDeleteTitleSuffix", "pluralRows(widget.total!)",
                   "kFilterCountPending", "onPressed: _checked ?"):
        if needle not in filter_text:
            problems.append(f"library_filter.dart: диалог удаления не держит "
                            f"{needle} - N или галка подтверждения потеряны")

    # Экран: заголовок группы медиатек ведёт редактор (M1: прежней полосы
    # чипсов нет), сохранение перечитывает список и открывает медиатеку,
    # удаление возвращает пул.
    tree_build = _dart_body(tree, "build", "library_tree.dart")
    for needle in ("onCreateLibrary", "onEditLibrary",
                   "kLibraryCreateLabel", "kLibraryEditLabel"):
        alt = {"kLibraryCreateLabel": "_L10n.libraryTreeLibraryCreateLabel",
               "kLibraryEditLabel": "_L10n.libraryTreeLibraryEditLabel"}.get(needle)
        if needle not in tree_build and not (alt and alt in tree_build):
            problems.append(f"library_tree.dart: заголовок группы медиатек не "
                            f"держит {needle} - редактор не открыть")
    editor = _dart_body(view, "_openLibraryEditor", "library_view.dart")
    for needle, reason in (
        ("LibraryFilterDialog(", "редактор не встроен"),
        ("_loadLibraries()", "после сохранения полоса не перечитана"),
        ("_openScope(", "созданная медиатека не открыта / удалённая не снята"),
        ("kFilterDeleted", "удаление не названо"),
        ("kFilterSavedPrefix", "сохранение не названо"),
    ):
        if needle in editor:
            continue
        if needle == "kFilterDeleted" and "_L10n.libraryFilterDeleted" in editor:
            continue
        if needle == "kFilterSavedPrefix" and \
                "_L10n.libraryFilterSavedPrefix" in editor:
            continue
        problems.append(f"library_view.dart: _openLibraryEditor - {reason}")
    for needle in ("onCreateLibrary: () => _openLibraryEditor()",
                   "onEditLibrary: (Map<String, Object?> library) =>"):
        if needle not in view:
            problems.append(f"library_view.dart: дерево не передаёт {needle} "
                            "редактору")

    # Константы без пары в таблицах сверки - выдуманный текст (§8).
    declared = re.findall(r"const String (\w+) =\s*r?'[^']*", filter_text)
    known = set(FILTER_CLIENT_ONLY) | FILTER_KNOWN_EXTRA
    orphan = sorted(set(declared) - known)
    if orphan:
        problems.append(f"library_filter.dart: константы {orphan} не имеют "
                        "пары в таблицах сверки (канон app.js/repo.py или "
                        "названные клиентские) - клиент выдумал текст (§8)")
    return problems


# -- фильтры библиотеки, счётчики шапки и бейдж очереди (W6, паритет-1) --------

LIBRARY_FILE = LIB / "library_view.dart"

# Подписи панели фильтров: каждая константа Dart обязана повторить строку
# канона (ui_src/index.html:95-136), а не выдумать свою (§8).
LIBRARY_FILTER_TEXTS = {
    "kSearchHint": "Поиск по названию, описанию, тегам…",
    "kStatusFilterTitle": "Фильтр по статусу",
    "kStatusFilterAny": "все статусы",
    "kRatingFilterTitle": "Фильтр по рейтингу",
    "kMediaFilterTitle": "Фильтр по типу дорожки",
    "kLibTagsAria": "Фильтр по тегам",
    "kLibTagsAll": "все",
}

# Подписи переработки библиотеки (S2+S3 UX-аудита): у строки фильтров,
# чипсов активных фильтров и пустых состояний нет строки браузерного канона -
# они построены по отчёту аудита, и каждая константа названа здесь, а не
# выдумана молча (§8).
LIBRARY_UX_TEXTS = {
    "kFiltersToggleLabel": "Фильтры",
    "kFiltersResetLabel": "Сбросить",
    "kResetFiltersLabel": "Сбросить фильтры",
    "kLibraryPoolEmpty": "Библиотека пуста. Добавьте источник или папку-хранилище",
    "kJournalMoreLabel": "Подробнее",
    "kJournalLessLabel": "Свернуть",
    "kRowsUnread": "список не прочитан - ответ сервера без поля rows",
}


def js_library_search_debounce(js: str) -> int:
    """Задержка debounce поиска #search в каноне (app.js:7168-7171)."""
    match = re.search(
        r'\$\("search"\)\.addEventListener\("input", debounce\(function \(\) \{'
        r"[\s\S]*?\}, (\d+)\)\);", js)
    if not match:
        raise AssertionError("в ui_src/app.js нет debounce поиска #search - "
                             "сверка поиска потеряла канон")
    return int(match.group(1))


def js_select_options(html: str, select_id: str) -> list[tuple[str, str]]:
    """Значения селекта канона: [(value, подпись)] из ui_src/index.html."""
    block = re.search(rf'<select id="{select_id}"[^>]*>(.*?)</select>',
                      html, flags=re.S)
    if not block:
        raise AssertionError(f"в ui_src/index.html нет селекта #{select_id} - "
                             "сверка фильтров потеряла канон")
    options = [(value, re.sub(r"\s+", " ", label).strip())
               for value, label in re.findall(
                   r'<option value="([^"]*)"[^>]*>(.*?)</option>',
                   block.group(1), flags=re.S)]
    if not options:
        raise AssertionError(f"селект #{select_id} канона разобрался без option")
    return options


def js_stats_labels(js: str) -> list[str]:
    """Подписи счётчиков шапки в порядке `renderStats` (app.js:1215-1231)."""
    body = _js_body(js, "renderStats")
    labels = [label.strip() for label in
              re.findall(r"<span>([^<]+) <b>", body)]
    if len(labels) != 6:
        raise AssertionError(f"в renderStats канона найдено подписей {len(labels)}, "
                             "ожидается 6 - сверка шапки потеряла источник")
    return labels


def repo_stats_keys(repo_src: str) -> set[str]:
    """Ключи снимка repo.stats (app/repo.py: stats)."""
    block = _py_block(repo_src, "stats")
    ret = re.search(r"return \{([\s\S]*?)\}", block)
    if not ret:
        raise AssertionError("repo.stats не возвращает словарь - сверка "
                             "счётчиков потеряла источник")
    keys = set(re.findall(r'"([a-z_]+)":', ret.group(1)))
    if not keys:
        raise AssertionError("return repo.stats разобрался без ключей")
    return keys


def dart_stats_counters(view_text: str) -> list[tuple[str, str]]:
    """Счётчики шапки Dart: [(подпись, поле снимка)] из kStatsCounters.

    Шапка рисуется библиотекой (library_view.dart) - тем же снимком poll.stats,
    что фильтр статусов; бейдж очереди в tabs.dart читает только `queued`.
    """
    match = re.search(
        r"const List<\(\{String label, String key\}\)> kStatsCounters =\s*"
        r"<\(\{String label, String key\}\)>\[(.*?)\];", view_text, flags=re.S)
    if not match:
        raise AssertionError("в library_view.dart нет kStatsCounters - счётчики "
                             "шапки потеряны, сверка не имеет источника")
    counters = re.findall(r"\(label:\s*'([^']*)', key:\s*'([a-z_]+)'\)",
                          match.group(1))
    if not counters:
        raise AssertionError("kStatsCounters разобрался без счётчиков")
    return counters


def library_parity_problems(view_text: str | None = None,
                            tabs_text: str | None = None,
                            filter_text: str | None = None) -> list[str]:
    """Фильтры библиотеки и счётчики шапки сверены с каноном (W6, паритет-1).

    Поиск - тот же debounce 260 мс поля #search; фильтры status/query/
    rating_min/tag/media_kind уходят в КАЖДЫЙ запрос страницы (первая,
    догрузка, перечитывание) вместе с exclude_adult: true; подписи селектов -
    option канона index.html; чипсы тегов - tags_popular {limit: 40} и подпись
    name (n); шесть подписей шапки - renderStats из полей repo.stats;
    бейдж очереди читает stats.queued и скрыт при нуле; непрочитанное названо,
    а не выдано нулями.

    S2+S3 UX-аудита: одна строка фильтров (поиск всегда видим, панель
    статуса/рейтинга/типа/тегов под кнопкой, вид и размер рядом, чипсы
    активных фильтров и сброс), три главных счётчика компактной строкой
    подвала из того же kStatsCounters (остальные числа - в дереве и очереди),
    один канал статуса из семи источников с уровнем и сворачиваемым журналом
    без заглушек пустоты и пустые состояния пула/фильтра с целью дальше.

    M1 UX-аудита: порог узкого окна - канонный max-width, рейл дерева назван,
    крошки области читают её имя, toolbar держит плотный набор целей, отдельной
    полосы скана нет (ход - в строке статуса), LibraryActionBar - одна панель
    с одним селектом хранилища и кнопками папки/выделения.
    """
    view = (view_text if view_text is not None
            else LIBRARY_FILE.read_text(encoding="utf-8"))
    tabs = (tabs_text if tabs_text is not None
            else TABS_FILE.read_text(encoding="utf-8"))
    filter_dart = (filter_text if filter_text is not None
                   else FILTER_FILE.read_text(encoding="utf-8"))
    js = JS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    repo_src = REPO.read_text(encoding="utf-8")
    problems: list[str] = []

    # Поиск: задержка канона и коалесинг ввода.
    expected_debounce = js_library_search_debounce(js)
    match = re.search(r"const int kSearchDebounceMs = (\d+);", view)
    if not match:
        problems.append("library_view.dart: нет kSearchDebounceMs - задержка "
                        "поиска не названа")
    elif int(match.group(1)) != expected_debounce:
        problems.append(f"kSearchDebounceMs {match.group(1)} != debounce "
                        f"{expected_debounce} мс канона (app.js:7168-7171): "
                        "поиск шлёт чаще или реже браузера")
    handler = _dart_body(view, "_searchChanged", "library_view.dart")
    if "Timer(" not in handler or "kSearchDebounceMs" not in handler:
        problems.append("library_view.dart: _searchChanged не коалесит ввод "
                        "таймером kSearchDebounceMs - запрос на каждое нажатие")
    if "_applyFilters()" not in handler:
        problems.append("library_view.dart: _searchChanged не перезапрашивает "
                        "список - поиск ничего не меняет")
    if "onChanged: _searchChanged" not in view:
        problems.append("library_view.dart: поле поиска не связано с "
                        "_searchChanged - ввод не доходит до фильтра")

    # Фильтры: весь набор полей ensureRange в каждом запросе страницы.
    args_body = _dart_body(view, "_filterArgs", "library_view.dart")
    for key in ("status", "query", "rating_min", "tag", "media_kind"):
        if f"'{key}'" not in args_body:
            problems.append(f"library_view.dart: _filterArgs не шлёт {key!r} - "
                            "фильтр канона ensureRange потерян")
    for body_name in ("_loadFirst", "_loadMore", "_reloadLoadedPages"):
        body = _dart_body(view, body_name, "library_view.dart")
        if "_filterArgs()" not in body:
            problems.append(f"library_view.dart: {body_name} не передаёт "
                            "фильтры (_filterArgs) - страница другого набора")
        if "'exclude_adult': true" not in body:
            problems.append(f"library_view.dart: {body_name} не шлёт "
                            "exclude_adult: true (канон app.js:3354) - общий "
                            "список открыл бы взрослое")

    # Подписи панели фильтров - строки канона.
    for name, needle in LIBRARY_FILTER_TEXTS.items():
        if needle not in html and needle not in js:
            problems.append(f"канон не содержит текст {needle!r} (константа "
                            f"{name}) - сверка фильтров потеряла источник")
            continue
        if dart_text_constant(view, name, "library_view.dart") != needle:
            problems.append(f"library_view.dart: {name} != канон ({needle!r}) - "
                            "два клиента называют фильтр разными словами")
    expected_rating = js_select_options(html, "rating-filter")
    got_rating = list(dart_string_map(view, "kRatingFilterLabels",
                                      "library_view.dart").items())
    if got_rating != expected_rating:
        problems.append(f"library_view.dart: подписи рейтинга {got_rating} != "
                        f"option #rating-filter {expected_rating} - фильтр "
                        "называет не те пороги")
    expected_media = js_select_options(html, "media-filter")
    got_media = list(dart_string_map(view, "kMediaFilterLabels",
                                     "library_view.dart").items())
    if got_media != expected_media:
        problems.append(f"library_view.dart: подписи типа дорожки {got_media} "
                        f"!= option #media-filter {expected_media}")
    status_options = _dart_body(view, "_statusOptions", "library_view.dart")
    for needle, reason in (
        ("kStatusOrder", "не перебирает все статусы канона (STATUS_ORDER)"),
        ("kStatusLabels", "не читает подписи статусов канона (statusLabel)"),
        ("byStatus[status]", "не читает счётчик статуса из poll.stats"),
        ("byStatus == null", "непрочитанный снимок не назван - счётчики "
                             "выглядели бы нулями"),
    ):
        if needle not in status_options:
            problems.append(f"library_view.dart: _statusOptions {reason}")

    # Чипсы тегов: тот же вызов и подпись канона.
    js_limit = re.search(r'call\("tags_popular", \{ limit: (\d+) \}\)', js)
    if not js_limit:
        problems.append("ui_src/app.js не зовёт tags_popular с limit - сверка "
                        "чипсов тегов потеряла канон")
    limit_match = re.search(r"const int kTagsPopularLimit = (\d+);",
                            filter_dart)
    if not limit_match:
        problems.append("library_filter.dart: нет kTagsPopularLimit - лимит "
                        "чипсов не назван")
    elif js_limit and limit_match.group(1) != js_limit.group(1):
        problems.append(f"kTagsPopularLimit {limit_match.group(1)} != limit "
                        f"{js_limit.group(1)} канона - чипсы просят другой срез")
    tags_body = _dart_body(view, "_loadTags", "library_view.dart")
    if "'limit': kTagsPopularLimit" not in tags_body:
        problems.append("library_view.dart: _loadTags не передаёт лимит "
                        "канона - чипсы просят не тот срез тегов")
    if "res['tags']" not in tags_body:
        problems.append("library_view.dart: _loadTags не читает поле tags - "
                        "ответ назван бы пустым списком")
    chips = _dart_body(view, "_tagChips", "library_view.dart")
    for needle, reason in (
        ("tag['name']", "чипс не назван именем тега канона"),
        ("tag['n']", "чипс не называет число строк канона"),
        ("tags.isEmpty", "пустой ответ не прячет полосу (канон hidden)"),
    ):
        if needle not in chips:
            problems.append(f"library_view.dart: _tagChips - {reason}")

    # Счётчики шапки: подписи и поля снимка (рисует библиотека).
    expected_labels = js_stats_labels(js)
    counters = dart_stats_counters(view)
    got_labels = [label for label, _key in counters]
    if got_labels != expected_labels:
        problems.append(f"library_view.dart: подписи шапки {got_labels} != "
                        f"renderStats канона {expected_labels}: шапка двух "
                        "клиентов разная")
    stats_keys = repo_stats_keys(repo_src)
    for label, key in counters:
        if key not in stats_keys:
            problems.append(f"library_view.dart: счётчик {label!r} читает "
                            f"{key!r}, которого нет в repo.stats "
                            f"{sorted(stats_keys)} - поле выдумано клиентом")
    stat_text = _dart_body(view, "_statText", "library_view.dart")
    if "humanSizeOf(raw)" not in stat_text:
        problems.append("library_view.dart: объём не читает humanSize канона - "
                        "единицы подписи выдуманы")
    if "groupedCount(raw)" not in stat_text:
        problems.append("library_view.dart: числа не группируются разделителем "
                        "ru-RU")
    if "kStatMissing" not in stat_text:
        problems.append("library_view.dart: отсутствующее поле снимка не "
                        "названо - ноль выдал бы непрочитанное за значение")
    group_body = _dart_body(view, "groupedCount", "library_view.dart")
    if "kGroupSeparator" not in group_body:
        problems.append("library_view.dart: groupedCount не использует "
                        "kGroupSeparator")
    if "const String kGroupSeparator = '\\u00A0';" not in view:
        problems.append("library_view.dart: разделитель разрядов не "
                        "неразрывный пробел (toLocaleString ru-RU канона)")
    if "_statsBar(context)" not in view:
        problems.append("library_view.dart: шапка счётчиков не встроена в окно")
    bar_body = _dart_body(view, "_statsBar", "library_view.dart")
    if ("kStatsUnread" not in bar_body
            and "_L10n.libraryViewStatsUnread" not in bar_body):
        problems.append("library_view.dart: непрочитанная шапка не названа")
    unread = dart_text_constant(view, "kStatsUnread", "library_view.dart")
    if "stats" not in unread or "не прочитан" not in unread:
        problems.append("library_view.dart: kStatsUnread не называет источник "
                        "(poll поле stats) - непрочитанное выглядело бы пустой "
                        "шапкой или нулями (§8)")
    poll_body = _dart_body(tabs, "_pollStats", "tabs.dart")
    for needle, reason in (
        ("res['stats']", "счётчики бейджа не читаются из poll"),
        ("res['error']", "отказ снимка не назван текстом сервера"),
    ):
        if needle not in poll_body:
            problems.append(f"tabs.dart: _pollStats - {reason}")

    # Бейдж очереди: число из stats.queued, скрыт при нуле.
    if "badge.textContent = stats.queued" not in js:
        problems.append("ui_src/app.js не кладёт queued в бейдж - сверка "
                        "потеряла канон")
    badge = _dart_body(tabs, "_queueBadge", "tabs.dart")
    if "'$queued'" not in badge:
        problems.append("tabs.dart: бейдж не называет число строк очереди")
    if "ValueKey<String>(kQueueBadgeKey)" not in badge:
        problems.append("tabs.dart: бейдж без ключа kQueueBadgeKey - тест и "
                        "AT не найдут его узлом")
    tab_content = _dart_body(tabs, "_tabContent", "tabs.dart")
    if "queued <= 0" not in tab_content:
        problems.append("tabs.dart: бейдж строится и при нуле - канон прячет "
                        "его (hidden = !stats.queued)")
    queued_body = _dart_body(tabs, "_queuedCount", "tabs.dart")
    if "_stats?['queued']" not in queued_body:
        problems.append("tabs.dart: бейдж читает не stats.queued")

    # Снимок stats библиотеки: статусы фильтра обновляются тем же poll.
    journal = _dart_body(view, "_pollJournal", "library_view.dart")
    if "res['stats']" not in journal:
        problems.append("library_view.dart: _pollJournal не читает снимок "
                        "stats - счётчики статусов не обновились бы")

    # -- S2+S3 UX-аудита: одна строка фильтров, счётчики в подвале, один
    # канал статуса и пустые состояния -----------------------------------------
    for name, needle in LIBRARY_UX_TEXTS.items():
        if dart_text_constant(view, name, "library_view.dart") != needle:
            problems.append(f"library_view.dart: {name} != названную подпись "
                            f"UX-аудита ({needle!r}) - клиент выдумал текст (§8)")
    row_body = _dart_body(view, "_filterRow", "library_view.dart")
    for needle, reason in (
        ("'library-search'", "поиска нет в строке фильтров - он обязан быть "
                             "видим всегда"),
        ("'filters-toggle'", "кнопки «Фильтры» нет в строке фильтров"),
        ("_activeFilterCount", "кнопка не считает активные фильтры"),
        ("viewToggle(", "переключатель вида не в строке фильтров"),
        ("sizeToggle(", "переключатель размера не в строке фильтров"),
    ):
        if needle not in row_body:
            problems.append(f"library_view.dart: _filterRow - {reason}")
    if not re.search(r"if \(_filtersOpen\)\s*_filterPanel\(", view):
        problems.append("library_view.dart: панель фильтров не раскрывается по "
                        "_filtersOpen - постоянные полосы остались бы в шапке")
    panel = _dart_body(view, "_filterPanel", "library_view.dart")
    for needle, reason in (
        ("'filter-status'", "селект статуса не в панели"),
        ("'filter-rating'", "селект рейтинга не в панели"),
        ("'filter-media'", "селект типа дорожки не в панели"),
        ("_tagChips(", "чипсы тегов не в панели"),
    ):
        if needle not in panel:
            problems.append(f"library_view.dart: _filterPanel - {reason}")
    chips = _dart_body(view, "_activeFilters", "library_view.dart")
    for needle, reason in (
        ("kFilterChipStatus", "активный статус не назван чипсом"),
        ("kFilterChipRating", "активный рейтинг не назван чипсом"),
        ("kFilterChipMedia", "активный тип не назван чипсом"),
        ("kFilterChipTag", "активный тег не назван чипсом"),
        ("kFiltersResetLabel", "кнопки «Сбросить» нет"),
        ("_resetFilters", "«Сбросить» не сбрасывает фильтры"),
    ):
        alt = {"kFilterChipStatus": "_L10n.libraryViewFilterChipStatus",
               "kFilterChipRating": "_L10n.libraryViewFilterChipRating",
               "kFilterChipMedia": "_L10n.libraryViewFilterChipMedia",
               "kFilterChipTag": "_L10n.libraryViewFilterChipTag",
               "kFiltersResetLabel": "_L10n.libraryViewFiltersResetLabel",
               }.get(needle)
        if needle not in chips and not (alt and alt in chips):
            problems.append(f"library_view.dart: _activeFilters - {reason}")
    reset = _dart_body(view, "_resetFilters", "library_view.dart")
    for needle, reason in (
        ("_searchText.text = ''", "поиск не очищается"),
        ("_query = ''", "запрос не сбрасывается"),
        ("_status = ''", "статус не сбрасывается"),
        ("_ratingMin = ''", "рейтинг не сбрасывается"),
        ("_mediaKind = ''", "тип дорожки не сбрасывается"),
        ("_tag = ''", "тег не сбрасывается"),
        ("_applyFilters()", "список не перечитывается"),
    ):
        if needle not in reset:
            problems.append(f"library_view.dart: _resetFilters - {reason}")

    # Счётчики шапки - компактной строкой подвала, источник тот же.
    footer_keys = dart_string_list(view, "kFooterStatKeys", "library_view.dart")
    counter_keys = [key for _label, key in counters]
    if footer_keys != ["total", "queued", "bytes"]:
        problems.append(f"library_view.dart: строка подвала {footer_keys} != "
                        "(Всего · В очереди · Объём) - аудит назвал три "
                        "главных числа")
    outside = sorted(set(footer_keys) - set(counter_keys))
    if outside:
        problems.append(f"library_view.dart: строка подвала читает {outside} "
                        "вне kStatsCounters - подпись числа выдумана")
    stats_body = _dart_body(view, "_statsBar", "library_view.dart")
    if "kStatsCounters" not in stats_body or "kFooterStatKeys" not in stats_body:
        problems.append("library_view.dart: _statsBar не выбирает счётчики из "
                        "kStatsCounters по kFooterStatKeys - подписи не из "
                        "источника канона")

    # Один канал статуса: семь прежних источников, уровень, сворачиваемый
    # журнал; заглушки пустоты не возвращаются.
    entries = _dart_body(view, "_statusEntries", "library_view.dart")
    for field in ("_error", "_persistError", "_thumbError", "_statsError",
                  "_tagsError", "_librariesError", "_notice"):
        if field not in entries:
            problems.append(f"library_view.dart: канал статуса не сводит "
                            f"{field} - сообщение потерялось бы")
    if "_StatusLevel" not in entries:
        problems.append("library_view.dart: сообщения канала без уровня - "
                        "отказ не отличить от ответа")
    if "'journal-toggle'" not in view or "_journalOpen" not in view:
        problems.append("library_view.dart: журнал не сворачиваемый - "
                        "«Подробнее» не раскрывает его")
    for placeholder in ("действий пока не было", "журнал пуст"):
        if placeholder in _strip_comments(view):
            problems.append(f"library_view.dart: заглушка {placeholder!r} "
                            "вернулась - пустое выдаётся за сообщение (§8)")

    # Пустые состояния: пул ведёт к добавлению, пустой фильтр - к сбросу.
    empty_pool = _dart_body(view, "_emptyPool", "library_view.dart")
    if ("kLibraryPoolEmpty" not in empty_pool
            and "_L10n.libraryViewLibraryPoolEmpty" not in empty_pool):
        problems.append("library_view.dart: пустой пул не назван подписью - "
                        "пустое место выглядит ответом")
    if "_openAdd" not in empty_pool:
        problems.append("library_view.dart: пустой пул без кнопки добавления - "
                        "нет пути к первому источнику")
    no_matches = _dart_body(view, "_noMatches", "library_view.dart")
    if (("kResetFiltersLabel" not in no_matches
         and "_L10n.libraryViewResetFiltersLabel" not in no_matches)
            or "_resetFilters" not in no_matches):
        problems.append("library_view.dart: пустой фильтр без сброса - "
                        "«Ничего не найдено» не имеет пути назад")

    # Непрочитанное не выдаётся пустым: пустые состояния показываются только
    # по ответу, где строки действительно названы.
    first_body = _dart_body(view, "_loadFirst", "library_view.dart")
    if "_rowsRead" not in first_body:
        problems.append("library_view.dart: _loadFirst не отличает ответ без rows "
                        "от пустого списка - молчание станет пустой библиотекой (§8)")
    state_body = _dart_body(view, "rowsOrState", "library_view.dart")
    if (("kRowsUnread" not in state_body
         and "_L10n.libraryViewRowsUnread" not in state_body)
            or "_rowsRead" not in state_body):
        problems.append("library_view.dart: ответ без rows не назван до пустых "
                        "состояний - пустота выдана за прочитанную (§8)")

    # -- M1 UX-аудита: рейл дерева, крошки, одна нижняя панель, плотный toolbar
    narrow_js = re.search(r"\(max-width:\s*(\d+)px\)", js)
    narrow_rail = re.search(r"const double kLibraryNarrowWidth = (\d+);", view)
    if not narrow_rail:
        problems.append("library_view.dart: нет kLibraryNarrowWidth - порог "
                        "узкого окна дерева не назван")
    elif narrow_js and narrow_rail.group(1) != narrow_js.group(1):
        problems.append(f"kLibraryNarrowWidth {narrow_rail.group(1)} != канонный "
                        f"max-width {narrow_js.group(1)}px: рейл дерева "
                        "переключается на другой ширине")
    if "kTreeRailWidth" not in view:
        problems.append("library_view.dart: рейл дерева не называет ширину "
                        "(kTreeRailWidth)")
    crumb = _dart_body(view, "_breadcrumb", "library_view.dart")
    for needle, reason in (
        ("kCrumbRoot", "корень крошки не назван"),
        ("kCrumbFolderOpen", "область папки не названа крошкой"),
        ("_scopeName()", "имя области не читается из снимка дерева"),
    ):
        alt = {"kCrumbRoot": "_L10n.tabLibrary",
               "kCrumbFolderOpen": "_L10n.libraryViewCrumbFolderOpen"}.get(needle)
        if needle not in crumb and not (alt and alt in crumb):
            problems.append(f"library_view.dart: _breadcrumb - {reason}")
    toolbar = _dart_body(view, "_toolbar", "library_view.dart")
    for needle, localized in (
            ("kAddSourceLabel", "_L10n.btnAdd"),
            ("kRescanLabel", "_L10n.btnRescan"),
            ("kVerifyButton", "_L10n.dedupeDialogVerifyButton"),
            ("kRepackToolbarLabel", "_L10n.repackDialogToolbarLabel"),
            ("kDedupeToolbarLabel", "_L10n.dedupeDialogDedupeToolbarLabel"),
            ("kMigrateToolbarLabel", "_L10n.migrateDialogMigrateToolbarLabel"),
            ("MenuAnchor(", None)):
        if needle not in toolbar and not (localized and localized in toolbar):
            problems.append(f"library_view.dart: _toolbar не держит {needle} - "
                            "плотный ряд канонных целей потерян")
    if "ScanBar(" in view:
        problems.append("library_view.dart: отдельная полоса скана вернулась - "
                        "ход принадлежит строке статуса (M1)")
    entries_body = _dart_body(view, "_statusEntries", "library_view.dart")
    if "scanStatusText(_scan)" not in entries_body:
        problems.append("library_view.dart: ход скана не в строке статуса")
    tree = TREE_FILE.read_text(encoding="utf-8")
    bar_match = re.search(r"\nclass LibraryActionBar\b[\s\S]*?\n}\n", tree)
    if not bar_match:
        problems.append("library_tree.dart: нет LibraryActionBar - панели "
                        "выделения и папки не сведены")
    else:
        bar = bar_match.group(0)
        selects = len(re.findall(r"DropdownButton<String>", bar))
        if selects != 1:
            problems.append(f"LibraryActionBar держит {selects} селекта(ов) "
                            "хранилища - M1 требует один")
        for needle in ("Key('action-storage')", "sel-download",
                       "folder-download-all"):
            if needle not in bar:
                problems.append(f"LibraryActionBar не держит {needle} - кнопки "
                                "папки/выделения потеряны")
    return problems


# -- группировка музыкальной медиатеки (L1.1, упрощённо) -----------------------

GROUP_FILE = LIB / "group_headers.dart"
GROUP_API = ROOT / "app" / "api" / "library.py"

# Подписи группировки не имеют строки браузерного канона этой ревизии (канон
# группировку не рисует): каждая константа названа здесь, а не выдумана молча
# (§8). «показано X из Y» - честность объёма: группа видит только загруженные
# строки, COUNT по меткам сервер не отдаёт. Действия группы (L1.5) тоже
# клиентские, кроме «В коллекцию…» - она сверяется с каноном панели.
GROUP_CLIENT_ONLY = {
    "kGroupNoTags": "без тегов",
    "kGroupNoAlbum": "без альбома",
    "kGroupAlbumArrow": "→ ",
    "kGroupToggleLabel": "Артист → Альбом",
    "kGroupLoadedPrefix": "показано ",
    "kGroupLoadedMiddle": " из ",
    "kGroupLoadedSuffix": " строк - группы собраны по загруженному",
    "kGroupSelectLabel": "выбрать группу",
    "kGroupActionsLabel": "действия группы",
    "kGroupPartialPrefix": "≥ ",
    "kGroupSelectedPrefix": "Выбрано строк группы: ",
    "kGroupRowsSuffix": " строк группы",
}


def repo_audio_tag_keys(repo_src: str | None = None) -> list[str]:
    """Ключи музыкальных меток строки: AUDIO_TAG_KEYS в app/repo.py."""
    src = repo_src if repo_src is not None else REPO.read_text(encoding="utf-8")
    match = re.search(r"AUDIO_TAG_KEYS:[^=]*=\s*\(([^)]*)\)", src)
    if not match:
        raise AssertionError("в app/repo.py нет AUDIO_TAG_KEYS - сверка "
                             "группировки потеряла источник меток")
    keys = re.findall(r'"([a-z_]+)"', match.group(1))
    if not keys:
        raise AssertionError("AUDIO_TAG_KEYS пуст - группировать нечего")
    return keys


def group_problems(group_text: str | None = None,
                   view_text: str | None = None,
                   repo_src: str | None = None,
                   api_src: str | None = None) -> list[str]:
    """Группировка музыкальной медиатеки сверена с сервером и честной подписью.

    Ключи группировки Dart равны repo.AUDIO_TAG_KEYS, и каждая метка реально
    кладётся в строку list_videos; клиент читает только их (сериалы решением
    человека НЕ группируются); отсутствие метки названо отдельной подписью, а
    не выдуманным артистом; подпись объёма различает показанное X и всего Y
    (группа видит только загруженное); переключатель живёт в строке фильтров и
    скрыт в плитке; группировка не уходит аргументом в запрос списка.

    L1.5: заголовок группы несёт оба действия («выбрать группу», «В
    коллекцию…»), недогруженная группа подписана «≥ N», а состав группы для
    папки разрешает СЕРВЕР (`collection_edit add_group` + контекст списка ->
    repo.group_ids): клиент не угадывает его по загруженной странице, взрослые
    строки в группу не входят, а пропавшие строки не считаются связями.
    """
    group = (group_text if group_text is not None
             else GROUP_FILE.read_text(encoding="utf-8"))
    view = (view_text if view_text is not None
            else LIBRARY_FILE.read_text(encoding="utf-8"))
    repo_text = (repo_src if repo_src is not None
                 else REPO.read_text(encoding="utf-8"))
    api_text = (api_src if api_src is not None
                else GROUP_API.read_text(encoding="utf-8"))
    problems: list[str] = []
    tag_keys = repo_audio_tag_keys(repo_text)
    dart_keys = dart_string_list(group, "kGroupTagKeys", "group_headers.dart")
    if dart_keys != tag_keys:
        problems.append(f"group_headers.dart: kGroupTagKeys {dart_keys} != "
                        f"app/repo.py AUDIO_TAG_KEYS {tag_keys} - окно "
                        "группирует не те метки, что отдаёт строка")
    list_body = _py_block(repo_text, "list_videos")
    for key in tag_keys:
        if (f'row["{key}"]' not in list_body
                or f'tags.get("{key}")' not in list_body):
            problems.append(f"app/repo.py: list_videos не кладёт метку {key!r} "
                            "в строку из format_json - заголовок группы был "
                            "бы пустым или выдуманным")
    reads = set(re.findall(r"\[['\"]([a-z_]+)['\"]\]", group))
    invented = sorted(reads - set(tag_keys))
    if invented:
        problems.append(f"group_headers.dart читает поля {invented} вне "
                        f"AUDIO_TAG_KEYS: метка выдумана (сериалы решением "
                        "человека не группируются)")
    if not reads:
        problems.append("group_headers.dart не читает ни одной метки строки - "
                        "группировка потеряла источник")
    for name, needle in GROUP_CLIENT_ONLY.items():
        if dart_text_constant(group, name, "group_headers.dart") != needle:
            problems.append(f"group_headers.dart: {name} != названную подпись "
                            f"({needle!r}) - клиент выдумал текст (§8)")
    grouping = _dart_body(group, "buildMusicGroups", "group_headers.dart")
    for missing, local in (("kGroupNoTags", "_L10n.groupHeadersNoTags"),
                           ("kGroupNoAlbum", "_L10n.groupHeadersNoAlbum")):
        if missing not in grouping and local not in grouping:
            problems.append(f"group_headers.dart: отсутствие метки не названо "
                            f"({missing}) - пустое имя выглядело бы артистом (§8)")
    label = _dart_body(group, "groupLoadedLabel", "group_headers.dart")
    for needle, reason in (
        ("$shown", "загруженное X не различается"),
        ("$total", "полное Y списка не называется"),
        ("kGroupLoadedPrefix", "подпись не читает названный текст"),
    ):
        if needle not in label and not (needle == "kGroupLoadedPrefix"
                                        and "_L10n.groupHeadersLoadedPrefix"
                                        in label):
            problems.append(f"group_headers.dart: groupLoadedLabel - {reason} - "
                            "объём выдан за полный состав групп")
    filter_row = _dart_body(view, "_filterRow", "library_view.dart")
    if ("'group-toggle'" not in filter_row
            or ("kGroupToggleLabel" not in filter_row
                and "_L10n.groupHeadersToggleLabel" not in filter_row)):
        problems.append("library_view.dart: переключателя группировки нет в "
                        "строке фильтров")
    if not re.search(r"_viewMode != 'grid'[\s\S]{0,220}group-toggle",
                     filter_row):
        problems.append("library_view.dart: переключатель группировки не скрыт "
                        "в плитке - заголовкам групп некуда встать")
    grouped = _dart_body(view, "_groupedRows", "library_view.dart")
    for needle, reason in (
        ("buildMusicGroups(", "список не собирается группировкой"),
        ("groupLoadedLabel(_rows.length, _total)",
         "подпись объёма не передаёт загруженное X и полное Y"),
        ("_buildRow(", "строки группы - не те же строки списка"),
        ("onSelect:", "заголовок не ведёт выбор группы"),
        ("onCollect:", "заголовок не ведёт «В коллекцию…»"),
        ("partial: more", "заголовок не получает частичность списка"),
    ):
        if needle not in grouped:
            problems.append(f"library_view.dart: _groupedRows - {reason}")
    if "group_by" in view:
        problems.append("library_view.dart: группировка ушла аргументом запроса - "
                        "сервер такого параметра не читает (это презентация строк)")

    # -- L1.5: действия заголовка группы и серверный резолв её состава --------
    bulk_text = (LIB / "bulk_bar.dart").read_text(encoding="utf-8")
    if dart_text_constant(group, "kGroupCollectLabel",
                          "group_headers.dart") != dart_text_constant(
                              bulk_text, "kCollectLabel", "bulk_bar.dart"):
        problems.append("group_headers.dart: kGroupCollectLabel != kCollectLabel "
                        "панели - две подписи одной цели расходятся")
    for needle, reason in (
        ("PopupMenuButton<MusicGroupAction>", "меню действий группы не построено"),
        ("kGroupSelectLabel", "подпись «выбрать группу» не стоит в меню"),
        ("kGroupCollectLabel", "подпись «В коллекцию…» не стоит в меню"),
        ("required this.partial", "недогруженная группа не подписана partial"),
        ("partial ? kGroupPartialPrefix",
         "счётчик не различает неполное число от полного"),
        ("'level': level.name", "уровень группы не уходит серверу"),
        ("'artist': artist", "артист не уходит серверу"),
        ("'album': album", "альбом не уходит серверу"),
    ):
        if needle not in group:
            problems.append(f"group_headers.dart: {reason}")
    # Пункты меню ведут свои обработчики: выбор - onSelect, коллекция -
    # onCollect (по одной подписи канона мало - пункт мог стать вторым).
    if not re.search(r"if \(action == MusicGroupAction\.select\) \{\s*"
                     r"onSelect\(\);", group):
        problems.append("group_headers.dart: пункт «выбрать группу» не ведёт "
                        "onSelect - действие мертво")
    if not re.search(r"\} else \{\s*onCollect\(\);", group):
        problems.append("group_headers.dart: пункт «В коллекцию…» не ведёт "
                        "onCollect - действие мертво")

    group_rows = _dart_body(view, "_groupRowIds", "library_view.dart")
    for needle, reason in (
        ("rowInGroup(", "строки группы сверяются не метками группировки"),
        ("'exclude_adult': true", "гейт 18+ не держится при чтении группы"),
        ("_filterArgs()", "фильтры экрана не применяются к группе"),
        ("offset += page.length", "страницы группы не листаются"),
        ("total is num && offset >= total.toInt()",
         "чтение не останавливается на total"),
    ):
        if needle not in group_rows:
            problems.append(f"library_view.dart: _groupRowIds - {reason}")

    collect = _dart_body(view, "_collectGroup", "library_view.dart")
    for needle, reason in (
        ("_signedForCollection()", "право sources не подписано до запроса"),
        ("'collection_edit'", "группа не идёт целью collection_edit"),
        ("MusicGroupRef(level, artist, album).toJson()",
         "группа не передана сырыми метками"),
        ("'list':", "контекст списка не передан"),
        ("'scope': _scope", "область списка не передана"),
        ("'exclude_adult': true", "гейт 18+ не держится"),
        ("'group_total'", "состав группы из ответа не назван"),
    ):
        if needle not in collect:
            problems.append(f"library_view.dart: _collectGroup - {reason}")

    edit = _py_block(api_text, "collection_edit")
    for needle, reason in (
        ('request.get("add_group")', "сервер не читает add_group"),
        ('request.get("list")', "сервер не читает контекст списка"),
        ("repo.group_ids(", "сервер не разрешает id группы"),
        ("self._list_kwargs(list_request)",
         "резолв теряет разбор фильтров списка"),
        ('result["group_total"]', "ответ не называет состав группы"),
        ("self._existing_video_ids(", "пропавшие строки не отсеиваются"),
    ):
        if needle not in edit:
            problems.append(f"app/api/library.py: collection_edit - {reason}")

    resolved = _py_block(repo_text, "group_ids")
    # id - не метка: остальные поля строки обязаны быть из AUDIO_TAG_KEYS.
    tag_reads = set(re.findall(r'row\.get\("([a-z_]+)"\)', resolved)) - {"id"}
    invented = sorted(tag_reads - set(tag_keys))
    if invented:
        problems.append(f"app/repo.py: group_ids сверяет поля {invented} вне "
                        f"AUDIO_TAG_KEYS - группа не тех меток")
    for needle, reason in (
        ("list_videos(", "резолв не читает тот же список"),
        ('list_kwargs["exclude_adult"] = True',
         "группа может принести взрослые строки без гейта 18+"),
        ('row.get("artist")', "артист не сверяется"),
        ('row.get("album")', "альбом не сверяется"),
        ("offset += len(rows)", "страницы резолва не листаются"),
        ("offset >= total", "резолв не останавливается на total"),
        ("seen", "повтор строк между страницами не схлопывается"),
    ):
        if needle not in resolved:
            problems.append(f"app/repo.py: group_ids - {reason}")
    return problems


ADD_FILE = LIB / "add_flow.dart"
ADD_SRC = ROOT / "app" / "api" / "add.py"
SCAN_SRC = ROOT / "app" / "api" / "scan.py"
CORE_SRC = ROOT / "app" / "api" / "core.py"

# Тексты канона оверлея добавления: renderAddFlow/bindAdd/runAdd/addAction
# (ui_src/app.js:5387-5742), ADD_MODES (5331-5335), storageRowHtml/
# accountRowHtml (5337-5370) и разметка ui_src/index.html:519-530.
# Значение сверяется в склейке app.js (js_flat), поэтому длинная фраза
# читается целиком.
ADD_JS_TEXTS = {
    "kAddTitle": "Добавить источник",
    "kAddUrlLabel": "Ссылка на плейлист, канал или видео",
    "kAddUrlPlaceholder":
        "https://youtube.com/playlist?list=… или https://youtube.com/@channel",
    "kAddUrlHint": "Поддерживаются ссылки на плейлист и на канал. Метаданные "
                   "снимаются до записи в базу, поэтому «Отмена» ничего не стоит.",
    "kAddIndex": "Индексировать",
    "kAddCancel": "Отмена",
    "kAddClose": "Закрыть",
    "kAddConfirm": "Добавить",
    "kAddNoUrl": "Вставьте ссылку",
    "kAddModeLabel": "Режим синхронизации",
    "kAddModePartial": "Частичная",
    "kAddModePartialTip": "Новые видео попадают в индекс, контент выбираете вручную",
    "kAddModeFull": "Полная",
    "kAddModeFullTip": "Новые видео сразу встают в очередь загрузки",
    "kAddModeManual": "Ручная",
    "kAddModeManualTip": "Источник обновляется только по вашей кнопке",
    "kAddStorageLabel": "Куда качать",
    "kAddStorageAria": "Хранилище для загрузок этого источника",
    "kAddStorageHint": "Выбор запоминается у источника: синхронизация и режим "
                       "«Полная» будут качать именно сюда.",
    "kAddStorageNone": "нет хранилищ - добавьте в настройках",
    "kAddStorageNoMedia": " (нет носителя)",
    "kAddAccountLabel": "Аккаунт Google",
    "kAddAccountAria": "Аккаунт для входа на площадку",
    "kAddAccountNone": "без аккаунта",
    "kAddAccountHint": "Куки аккаунта уходят в синк и загрузку только этого источника.",
    "kAddAccountEmpty": "Аккаунтов нет: если площадка просит вход («подтвердите, "
                        "что вы не бот»), войдите в настройках.",
    "kAddFetchTitle": "Индексация источника",
    "kAddFetchGot": "Получаем записи ",
    "kAddFetchSlash": " / ",
    "kAddFetchThen": " · затем посчитаем, чего в библиотеке ещё нет",
    "kAddConfirmTitle": "Точно добавить?",
    "kAddCountPlaylist": "Плейлист",
    "kAddCountChannels": "Авторы",
    "kAddCountVideos": "Видео",
    "kAddCountLinks": "Связи",
    "kAddCountSkipped": "Пропущено",
    "kAddCountDupes": "Повторы в списке",
    "kAddNoteNew": "новый",
    "kAddNoteExists": "уже есть - обновится",
    "kAddNoteNewChannels": "новых",
    "kAddNoteKnownChannels": "новых, ещё ",
    "kAddNoteInIndex": " уже в индексе",
    "kAddNoteKnownVideos": "новых, уже в библиотеке ",
    "kAddNoteCreate": "создать",
    "kAddNoteLinked": "создать, уже связано ",
    "kAddNoteSkipped": "записей недоступно (приватно/удалено)",
    "kAddNoteDupes": "не будут добавлены",
    "kAddMixWarn": "Это микс: YouTube пересобирает его состав почти каждый день.",
    "kAddSkippedWarn": " записей площадка не отдаёт - они останутся счётчиком, "
                       "но не станут строками.",
    "kAddKindUploads": " · загрузки канала",
    "kAddKindPlaylist": " · плейлист",
    "kAddCountDot": " · ",
    "kAddCountSuffix": " записей",
    "kAddCommitTitle": "Создание в базе",
    "kAddCommitText": "Одна транзакция: падение на любой стадии откатит всё, "
                      "отмена тоже.",
    "kAddStageDone": "✓",
    "kAddStageActive": "…",
    "kAddStageWait": "○",
    "kAddStageReady": "готово",
    "kAddStageSlash": " / ",
    "kAddDoneTitle": "Готово",
    "kAddDonePlaylist": "Плейлист: ",
    "kAddDoneDash": "—",
    "kAddDoneNew": "Новых видео: ",
    "kAddDoneKnown": "Уже было в библиотеке: ",
    "kAddDoneLinks": "Связей создано: ",
    "kAddDoneStorage": "Куда качать: ",
    "kAddDoneStorageDefault": "по умолчанию",
    "kAddDoneAccount": "Аккаунт: ",
    "kAddDoneAccountNone": "не привязан",
    "kAddDoneRemoved": "Убрано из плейлиста: ",
    "kAddQueuedPrefix": "В очередь загрузки поставлено: ",
    "kAddQueuedArrow": " → ",
    "kAddPickerTitle": "Что скачать сейчас: ",
    "kAddPickerShown": " (показаны первые ",
    "kAddPickerOf": " из ",
    "kAddPickerAll": "Выбрать все",
    "kAddPickerLater": "Позже",
    "kAddPickerGo": "Загрузить выбранные",
    "kAddPickerGoCount": "Загрузить выбранные (",
    "kAddPickerGoClose": ")",
    "kAddPickerQueued": "В очередь поставлено: ",
    "kAddErrorTitle": "Не получилось",
    "kAddErrorUnknown": "Неизвестная ошибка",
    "kAddRetry": "Попробовать снова",
    "kAddMesh": "Запросить у участников сети",
    "kAddSite": "Открыть на площадке",
}

# Тексты словаря, которые повторяет диалог 18+ (канон legalDialog):
# заголовок, текст, галка и отказ.
ADD_I18N_TEXTS = {
    "kAddAdultTitle": "dlg.adult.title",
    "kAddAdultText": "dlg.add_adult.text",
    "kAddAdultCheck": "dlg.adult.check",
    "kAddAdultDenied": "toast.adult_denied",
    "kAddDecline": "btn.stop",
}

# Подписи, которых канон не даёт: клиентские названия непрочитанного хода и
# не построенных целей (каждая называет волну или честную причину) плюс имя
# права. Список назван, а не спрятан (§8).
ADD_CLIENT_ONLY = {
    "kAddScope",
    "kAddAccept",
    "kAddAccountsUnread",
    "kAddStoragesUnread",
    "kAddFlowPending",
    "kAddStagesUnread",
    "kAddQueueJumpNotBuilt",
    "kAddMeshNotBuilt",
}

# Цели флоу: добавление и подтверждение 18+ под queue, скан - sources
# (app/http/scopes.py).
ADD_TARGETS = ("add_start", "add_confirm", "add_close", "legal_accept")
SCAN_TARGETS = ("start_scan", "stop_scan")

# Тексты кнопок и полосы скана - index.html:25-29 и renderScan
# (ui_src/app.js:1243-1267).
SCAN_TEXTS = {
    "kRescanLabel": "Переиндексировать",
    "kRescanTip": "Пройти папки библиотеки и обновить индекс",
    "kScanCancelLabel": "Отмена",
    "kAddSourceLabel": "Добавить",
    "kAddSourceTip": "Добавить плейлист или канал",
    "kScanRunningPrefix": "Переиндексация ",
    "kScanSlash": " / ",
    "kScanPathPrefix": " · ",
}


def _brace_blocks(src: str, marker: str) -> list[str]:
    """Все словарные блоки Python после marker: парная скобка считается, так
    что вложенный словарь (fetch внутри add_flow) не обрывает блок."""
    blocks: list[str] = []
    position = 0
    while True:
        start = src.find(marker, position)
        if start < 0:
            return blocks
        begin = src.find("{", start)
        if begin < 0:
            return blocks
        depth = 0
        end = begin
        for index in range(begin, len(src)):
            if src[index] == "{":
                depth += 1
            elif src[index] == "}":
                depth -= 1
                if depth == 0:
                    end = index
                    break
        blocks.append(src[begin:end + 1])
        position = end + 1


def add_backend_fields() -> dict[str, set[str]]:
    """Поля снимка add_flow из app/api/add.py по блокам.

    Верхние ключи - все `"key":` и именованные аргументы `key=` источника
    (обновления `self._add.update(...)` пишут их так); вложенные блоки
    (fetch/plan/result/stage) читаются из своих словарей, чтобы клиент не
    прочитал выдуманное поле.
    """
    src = ADD_SRC.read_text(encoding="utf-8")
    top = set(re.findall(r'"([a-z_]+)":', src))
    top |= set(re.findall(r"([a-z_]+)=", src))
    stages = re.search(r"def _stages\(([\s\S]*?)\n    def ", src)
    stage_keys = (set(re.findall(r'"([a-z_]+)":', stages.group(1)))
                  if stages else set())
    nested = {"fetch": set(), "plan": set(), "result": set()}
    for name, marker in (("fetch", '"fetch": {'), ("plan", "plan={"),
                         ("result", "result={")):
        for block in _brace_blocks(src, marker):
            nested[name] |= set(re.findall(r'"([a-z_]+)":', block))
    return {"top": top, "stage": stage_keys, **nested}


def scan_backend_fields() -> set[str]:
    """Ключи снимка scan из app/api/scan.py: ход, сводка и детали дублей."""
    src = SCAN_SRC.read_text(encoding="utf-8")
    return set(re.findall(r'"([a-z_]+)":', src)) | set(re.findall(r"([a-z_]+)=", src))


def add_problems(add_text: str | None = None,
                 library_text: str | None = None) -> list[str]:
    """Флоу добавления источника и полоса скана (W6) сверены с каноном.

    Тексты - строки renderAddFlow/bindAdd/runAdd/addAction (ui_src/app.js) и
    словаря; цели add_* и legal_accept - под queue, скан - под sources
    (app/http/scopes.py), право подписано до запроса в каждой ветке; формы
    add_start/add_confirm/add_close/enqueue сверены с app/api/add.py; поля
    add_flow/scan/account читаются из снимка poll (app/api/core.py) и
    существуют у бэкенда; непрочитанное названо, а не выдано за пустое;
    отказ 18+ спрашивает подтверждение и не повторяет запуск без него;
    диалог встроен в библиотеку.
    """
    if add_text is None:
        if not ADD_FILE.is_file():
            return ["add_flow.dart не построен: флоу добавления источника и "
                    "скан (W6) отсутствуют - «Добавить» и «Переиндексировать» "
                    "не работают"]
        add_text = ADD_FILE.read_text(encoding="utf-8")
    library = (library_text if library_text is not None
               else (LIB / "library_view.dart").read_text(encoding="utf-8"))
    js_text = JS.read_text(encoding="utf-8")
    flat = js_flat(js_text)
    html_flat = re.sub(r"\s+", " ", HTML.read_text(encoding="utf-8"))
    problems: list[str] = []

    # Тексты флоу и скана - канон или словарь, не выдумка клиента.
    for name, needle in ADD_JS_TEXTS.items():
        if needle not in flat and needle not in html_flat:
            problems.append(f"ui_src/app.js или index.html не содержит текст "
                            f"{needle!r} - сверка флоу добавления потеряла "
                            "источник канона")
            continue
        if dart_text_constant(add_text, name, "add_flow.dart") != needle:
            problems.append(f"add_flow.dart: {name} != канон ({needle!r}) - "
                            "два клиента называют фазу разными словами")
    for name, key in ADD_I18N_TEXTS.items():
        if not i18n.has(key):
            problems.append(f"i18n не имеет ключа {key} (константа {name}) - "
                            "сверка текста флоу потеряла источник")
            continue
        if dart_text_constant(add_text, name, "add_flow.dart") != i18n.t(key, "ru"):
            problems.append(f"add_flow.dart: {name} != i18n {key} - диалог "
                            "называет состояние словами, которых сервер не выдаёт")
    settings_text = SETTINGS_FILE.read_text(encoding="utf-8")
    if (dart_text_constant(add_text, "kAddAccept", "add_flow.dart")
            != dart_text_constant(settings_text, "kLegalAccept", "settings.dart")):
        problems.append("add_flow.dart: kAddAccept != «Принять» карточки "
                        "настроек - одно действие названо разными словами")
    for name, needle in SCAN_TEXTS.items():
        if needle not in flat and needle not in html_flat:
            problems.append(f"ui_src/app.js или index.html не содержит текст "
                            f"{needle!r} - сверка скана потеряла источник канона")
            continue
        if dart_text_constant(library, name, "library_view.dart") != needle:
            problems.append(f"library_view.dart: {name} != канон ({needle!r}) - "
                            "полоса скана названа другими словами")

    # Права целей - из карты бэкенда (§4).
    add_scope = dart_text_constant(add_text, "kAddScope", "add_flow.dart")
    for target in ADD_TARGETS:
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - флоу "
                            "добавления шлёт цель, которой нет на сервере")
            continue
        if required != add_scope:
            problems.append(f"цель {target}: право флоу {add_scope!r} != SCOPE_OF "
                            f"{required!r} - вызов ушёл бы без подписанного права")
    scan_scope = dart_text_constant(library, "kScanScope", "library_view.dart")
    for target in SCAN_TARGETS:
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - скан "
                            "шлёт цель, которой нет на сервере")
            continue
        if required != scan_scope:
            problems.append(f"цель {target}: право скана {scan_scope!r} != "
                            f"SCOPE_OF {required!r} - скан ушёл бы без права")

    # Гейт подписан в теле каждой ветки, а не подстрокой файла (§4).
    for body in ("_run", "_confirm", "_enqueuePicked"):
        if "_gate(kAddScope)" not in _dart_body(add_text, body, "add_flow.dart"):
            problems.append(f"add_flow.dart: {body} не подписывает право queue до "
                            "цели - вызов ушёл бы серверу без права (§4)")
    for body in ("_startScan", "_stopScan"):
        if "access.has(kScanScope)" not in _dart_body(library, body,
                                                      "library_view.dart"):
            problems.append(f"library_view.dart: {body} не подписывает право "
                            "sources до цели - скан ушёл бы без права (§4)")

    # Проводка целей: формы тел - те же, что читает app/api/add.py.
    start_body = _dart_body(add_text, "_start", "add_flow.dart")
    for needle, reason in (
        ("'add_start'", "add_start не вызывается - индексация не начнётся"),
        ("'url'", "тело add_start не несёт url"),
        ("'mode'", "тело add_start не несёт mode"),
        ("'storage_id'", "тело add_start не несёт storage_id"),
        ("'account_id'", "тело add_start не несёт account_id"),
    ):
        if needle not in start_body:
            problems.append(f"add_flow.dart: {reason} (app/api/add.py:add_start)")
    confirm_body = _dart_body(add_text, "_confirm", "add_flow.dart")
    for needle, reason in (
        ("'add_confirm'", "add_confirm не вызывается - план не запишется"),
        ("'mode'", "тело add_confirm не несёт mode"),
        ("'storage_id'", "тело add_confirm не несёт storage_id"),
        ("'account_id'", "тело add_confirm не несёт account_id"),
    ):
        if needle not in confirm_body:
            problems.append(f"add_flow.dart: {reason} (app/api/add.py:add_confirm)")
    if "'add_close'" not in _dart_body(add_text, "_close", "add_flow.dart"):
        problems.append("add_flow.dart: выход не проводит add_close - фаза A "
                        "продолжала бы качать, фаза C не откатилась бы")
    picker_body = _dart_body(add_text, "_enqueuePicked", "add_flow.dart")
    for needle, reason in (
        ("'enqueue'", "пикер не ставит выбранное в очередь"),
        ("'ids'", "тело enqueue не несёт ids"),
        ("'storage_id'", "тело enqueue не несёт storage_id"),
    ):
        if needle not in picker_body:
            problems.append(f"add_flow.dart: {reason} (канон app.js:5713-5724)")

    # Гейт 18+: отказ сервера спрашивает подтверждение, принятие пишется
    # legal_accept {adult, aup}, отказ не повторяет запуск.
    if "res['adult_confirm']" not in start_body:
        problems.append("add_flow.dart: отказ adult_confirm не читается - "
                        "взрослая ссылка прошла бы без подтверждения 18+")
    if "'legal_accept'" not in start_body:
        problems.append("add_flow.dart: подтверждение 18+ не записывается "
                        "legal_accept - гейт не запомнился бы")
    if "{'adult': true, 'aup': true}" not in start_body:
        problems.append("add_flow.dart: legal_accept не фиксирует оба факта "
                        "{adult, aup} - канон принимает их одним принятием")
    if ("if (accepted != true)" not in start_body
            or "await _start(url);" not in start_body):
        problems.append("add_flow.dart: отказ от подтверждения 18+ не "
                        "останавливает повтор - запуск прошёл бы без галки")
    if ("kAddAdultDenied" not in start_body
            and "_L10n.toastAdultDenied" not in start_body):
        problems.append("add_flow.dart: отказ 18+ не назван текстом словаря")

    # Отказ сервера не дублируется текстом клиента (§8).
    add_src = ADD_SRC.read_text(encoding="utf-8")
    code = _strip_comments(add_text)
    for refusal in sorted(set(re.findall(r'"error":\s*"([^"]+)"', add_src))):
        if f"'{refusal}'" in code:
            problems.append(f"add_flow.dart дублирует отказ сервера {refusal!r} "
                            "текстом клиента - причину называет ответ сервера (§8)")

    # Снимок poll: поля читаются, непрочитанное не выдаётся за пустое.
    state_body = _dart_body(add_text, "_readState", "add_flow.dart")
    for needle, reason in (
        ("'poll'", "ход не читается из poll"),
        ("res['add_flow']", "снимок add_flow не прочитан"),
        ("res['account']", "аккаунты не прочитаны - выбор аккаунта врал бы"),
    ):
        if needle not in state_body:
            problems.append(f"add_flow.dart: {reason} - поле канона потеряно")
    if "Duration(milliseconds: kPollIntervalMs)" not in add_text:
        problems.append("add_flow.dart не перечитывает снимок по канонному "
                        "интервалу опроса (kPollIntervalMs)")
    if "if (_flowUnread)" not in add_text:
        problems.append("add_flow.dart: непрочитанный add_flow не назван - форма "
                        "выдала бы молчание за праздный флоу (§8)")
    poll_body = _dart_body(library, "_pollJournal", "library_view.dart")
    if "res['scan']" not in poll_body:
        problems.append("library_view.dart: полоса скана не читает poll поле scan")
    if "containsKey('scan')" not in poll_body:
        problems.append("library_view.dart: отсутствие поля scan стирает ход - "
                        "непрочитанное выдано за пустое (§8)")
    core_src = CORE_SRC.read_text(encoding="utf-8")
    for needle in ('"add_flow": add_flow', '"scan": scan',
                   '"account": account_state'):
        if needle not in core_src:
            problems.append(f"app/api/core.py не отдаёт {needle!r} - сверка poll "
                            "потеряла источник")

    # Поля, которые читает клиент, существуют у бэкенда.
    backend = add_backend_fields()
    for label, pattern, allowed in (
        ("add_flow", r"_flow[?!]?\['([a-z_]+)'\]", backend["top"]),
        ("плана", r"plan\['([a-z_]+)'\]", backend["plan"]),
        ("итога", r"result\['([a-z_]+)'\]", backend["result"]),
        ("fetch", r"fetch\?*\['([a-z_]+)'\]", backend["fetch"]),
        ("стадии", r"stage\['([a-z_]+)'\]", backend["stage"]),
    ):
        read = set(re.findall(pattern, add_text))
        unknown = sorted(read - allowed)
        if unknown:
            problems.append(f"add_flow.dart читает поля {label} {unknown}, которых "
                            "нет в снимке app/api/add.py - поле выдумано клиентом")
    scan_read = set(re.findall(r"(?:_scan!?|scan)\['([a-z_]+)'\]", library))
    unknown = sorted(scan_read - scan_backend_fields())
    if unknown:
        problems.append(f"library_view.dart читает поля scan {unknown}, которых "
                        "нет в app/api/scan.py - ход выдуман клиентом")
    account_keys = set(re.findall(
        r'"([a-z_]+)":', _brace_blocks(core_src, "account_state = {")[0]
        if _brace_blocks(core_src, "account_state = {") else ""))
    account_read = set(re.findall(r"account\['([a-z_]+)'\]", add_text))
    unknown = sorted(account_read - account_keys - {"accounts"})
    if unknown:
        problems.append(f"add_flow.dart читает поля account {unknown}, которых "
                        "нет в снимке app/api/core.py - аккаунт выдуман")
    if "accounts" not in account_keys:
        problems.append("app/api/core.py: снимок account без accounts - выбор "
                        "аккаунта потерял источник")

    # Встройка в библиотеку: кнопки и полоса ведут к цели, а не висят мёртво.
    if "import 'add_flow.dart'" not in library:
        problems.append("library_view.dart не импортирует add_flow.dart - флоу "
                        "добавления не встроен")
    if "showAddSourceDialog(" not in library:
        problems.append("library_view.dart не открывает флоу добавления - кнопка "
                        "«Добавить» осталась бы без цели")
    for target in SCAN_TARGETS:
        if f"'{target}'" not in library:
            problems.append(f"library_view.dart не проводит {target} - кнопка "
                            "скана не работает")

    # Константы без пары в таблицах сверки - выдуманный текст (§8).
    declared = re.findall(r"const String (\w+) =", add_text)
    known = set(ADD_JS_TEXTS) | set(ADD_I18N_TEXTS) | ADD_CLIENT_ONLY
    orphan = sorted(set(declared) - known)
    if orphan:
        problems.append(f"add_flow.dart: константы {orphan} не имеют пары в "
                        "таблицах сверки (канон app.js/index.html/i18n или "
                        "названные клиентские) - клиент выдумал текст (§8)")
    pending = dart_text_constant(add_text, "kAddFlowPending", "add_flow.dart")
    if "add_flow" not in pending:
        problems.append("add_flow.dart: подпись непрочитанного хода не называет "
                        "poll поле add_flow - пустота выглядела бы праздным "
                        "флоу (§8)")
    if dart_text_constant(add_text, "kAddUrlLabel", "add_flow.dart") in pending:
        problems.append("add_flow.dart: подпись непрочитанного хода обещает "
                        "форму добавления - молчание прочиталось бы ответом")
    return problems


# -- операции с диском (W6): переупаковка, перенос, сверка и дубликаты ------------

REPACK_FILE = LIB / "repack_dialog.dart"
MIGRATE_FILE = LIB / "migrate_dialog.dart"
DEDUPE_FILE = LIB / "dedupe_dialog.dart"
TRANSFER_API = ROOT / "app" / "api" / "transfer.py"
VERIFY_API = ROOT / "app" / "api" / "verify.py"
STORAGE_API = ROOT / "app" / "api" / "storage.py"
REPACK_MODULE = ROOT / "app" / "repack.py"
MIGRATE_MODULE = ROOT / "app" / "migrate.py"

# Подписи диалогов - канонные строки ui_src/app.js и ui_src/index.html.
# Значение берётся из канона, Dart сверяется с ним; выдуманных текстов нет.
DISK_TEXTS: dict[str, dict[str, str]] = {
    "repack_dialog.dart": {
        "kRepackTitle": "Переупаковка по шаблону",
        "kRepackToolbarLabel": "Переупаковать…",
        "kRepackAreaPrefix": "Область: ",
        "kRepackTemplatePrefix": "шаблон: ",
        "kRepackPending": "Считаю, что и как переименуется…",
        "kRepackConflictNote": "Конфликты пропускаются: в целевой папке уже "
                              "лежит чужой файл с таким именем.",
        "kRepackNoMetaNote": "Без метаданных: этих файлов касается шаблон, но "
                            "построить путь не из чего - они остаются как есть.",
        "kRepackHint": "Переименование идёт внутри того же хранилища: сайдкар, "
                       "субтитры и обложка меняют имя вместе с видео, папки "
                       "создаются сами, пустые убираются. Отмена безопасна. "
                       "Чтобы уехать на другой диск - «Перенести…».",
        "kRepackFactRename": "Будет переименовано",
        "kRepackFactUnchanged": "Уже по шаблону",
        "kRepackFactConflicts": "Конфликтов имён",
        "kRepackFactNoMeta": "Без метаданных",
        "kRepackFactBytes": "Объём",
        "kRepackCancel": "Отмена",
        "kRepackStartPrefix": "Начать (",
        "kRepackStop": "Остановить",
        "kRepackClose": "Закрыть",
        "kRepackStartedPrefix": "Переименованию: ",
        "kRepackProgressSuffix": " файл(ов)",
        "kRepackMorePrefix": "… и ещё ",
        "kRepackScopeSelectedPrefix": "выделенные строки: ",
        "kRepackScopeChannelPrefix": "канал «",
        "kRepackScopePlaylistPrefix": "плейлист «",
        "kRepackScopeSuffix": "»",
        "kRepackScopePool": "весь Пул",
        "kRepackArrow": "→",
    },
    "migrate_dialog.dart": {
        "kMigrateTitle": "Перенос в другое хранилище",
        "kMigrateToolbarLabel": "Перенести…",
        "kMigrateTargetLabel": "Перенести в:",
        "kMigratePending": "Считаю, что и сколько переедет…",
        "kMigrateFactFiles": "Файлов",
        "kMigrateFactBytes": "Объём",
        "kMigrateFactConflicts": "Конфликтов имён",
        "kMigrateFactAlready": "Уже на месте",
        "kMigrateFactMissing": "Не найдено на диске",
        "kMigrateConflictNote": "Конфликты пропускаются: в цели уже лежит "
                               "файл с тем же именем, но другим содержимым.",
        "kMigrateMissingNote": "Этих файлов больше нет: их перенести некуда, "
                              "следующий скан отметит их как пропавшие.",
        "kMigrateHint": "Копия проверяется контрольной суммой, оригинал "
                        "удаляется последним - только после успешной проверки. "
                        "Остановку можно нажать в любой момент.",
        "kMigrateCancel": "Отмена",
        "kMigrateStartPrefix": "Начать перенос (",
        "kMigrateStop": "Остановить",
        "kMigrateClose": "Закрыть",
        "kMigrateArrowJoin": "  →  ",
        "kMigrateProgressFiles": " файл(ов) · ",
        "kMigrateProgressOf": " из ",
        "kMigrateConfirmCheck": "Я понимаю и подтверждаю",
        "kDiskAcceptLabel": "Принять",
        "kDiskDeclineLabel": "Отклонить",
    },
    "dedupe_dialog.dart": {
        "kDedupeTitle": "Сверка и дубликаты",
        "kDedupeToolbarLabel": "Дубликаты",
        "kVerifyButton": "Целостность",
        "kVerifyStopLabel": "Остановить проверку",
        "kVerifyProgressPrefix": "Проверка ",
        "kVerifyProgressDot": " · ",
        "kVerifyRepairPrefix": "Перекачать битые (",
        "kVerifyRepairSuffix": ")",
        "kVerifyHide": "Скрыть",
        "kVerifyHashMismatch": " - хеш не совпал",
        "kVerifyQueuedPrefix": "В очередь поставлено: ",
        "kDedupeMovesPrefix": "Возможные переезды (",
        "kDedupeMovesHint": "Файл совпал по хешу с записью, которая указывает "
                           "на недоступное хранилище: проверить нечем, поэтому "
                           "я не стал гадать. Скажите, что произошло.",
        "kDedupeMoveKeep": "Переехал",
        "kDedupeMoveCopy": "Это копия",
        "kDedupeFromPrefix": "запись была в: ",
        "kDedupeFromUnknown": "неизвестном месте",
        "kDedupeGroupsPrefix": "Дубликаты (",
        "kDedupeGroupsMiddle": " групп, ",
        "kDedupeGroupsSuffix": " файлов)",
        "kDedupeHint": "Оставьте одну копию - остальные будут удалены с диска "
                       "вместе с их сайдкарами.",
        "kDedupeKeepSelected": "Оставить выбранную",
        "kDedupeEmpty": "Копий не найдено: у каждого видео на диске лежит "
                        "одна копия.",
        "kDedupeKeptPrefix": "Оставлена копия: ",
        "kDedupePartialSuffix": " (часть не удалилась)",
        "kDedupeCopyToast": "Принято: пара остаётся в разделе «Дубликаты»",
        "kDedupeChooseKeep": "Выберите, какую копию оставить",
        "kDedupeSectionTitle": "Дубликаты",
        "kDedupeConfirmTitle": "Удалить остальные копии с диска?",
        "kDedupeConfirmCheck": "Я понимаю и подтверждаю",
    },
}

# Тексты, которых в каноне нет: клиентские подписи хода/подтверждения.
# Причина названа - страж не даёт выдать их за строки канона молча.
DISK_CLIENT_ONLY: dict[str, str] = {
    "kMigrateNoTarget": "канон держит пустой select и не называет причину; "
                        "здесь отказ назван до запроса",
    "kMigrateConfirmHead": "подтверждение migrate_start добавлено Flutter-"
                           "клиентом по §3.8 (канон стартует прямо)",
    "kMigrateConfirmTail": "то же подтверждение: N файлов называет клиент",
    "kMigratePendingState": "непрочитанный ход migrate назван источником "
                            "(poll), а не пустым прогоном (§8)",
    "kRepackPendingState": "непрочитанный ход repack назван источником "
                           "(poll), а не пустым прогоном (§8)",
    "kVerifyPendingState": "непрочитанный ход verify назван источником "
                           "(poll), а не пустым итогом (§8)",
    "kDedupeConfirmHead": "фрагмент канонного confirm (app.js:2789) одной "
                          "строкой - канон разделяет его переносами",
    "kDedupeConfirmCountPrefix": "N удаляемых файлов - требование §3.8; канон "
                                 "называет только оставляемый путь",
    "kDuplicatesPending": "непрочитанный список duplicates назван источником "
                          "(цель duplicates), а не пустым списком",
    "kDuplicatesNoField": "ответ без поля groups - непрочитанное, а не «копий "
                          "нет» (§8)",
}

# Право цели - из app/http/scopes.py, не с головы клиента (§4).
DISK_TARGETS: dict[str, dict[str, str]] = {
    "repack_dialog.dart": {
        "repack_preview": "read",
        "repack_start": "sources",
        "repack_stop": "sources",
    },
    "migrate_dialog.dart": {
        "migrate_preview": "read",
        "migrate_start": "sources",
        "migrate_stop": "sources",
    },
    "dedupe_dialog.dart": {
        "verify_start": "sources",
        "verify_stop": "sources",
        "repair_broken": "queue",
        "duplicates": "read",
        "dedupe_resolve": "sources",
    },
}

# Константы права Dart сверяются с картой бэкенда напрямую.
DISK_SCOPE_CONSTANTS: tuple[tuple[str, str, str], ...] = (
    ("repack_dialog.dart", "kRepackScope", "repack_start"),
    ("repack_dialog.dart", "kRepackReadScope", "repack_preview"),
    ("migrate_dialog.dart", "kMigrateScope", "migrate_start"),
    ("migrate_dialog.dart", "kMigrateReadScope", "migrate_preview"),
    ("dedupe_dialog.dart", "kVerifyScope", "verify_start"),
    ("dedupe_dialog.dart", "kRepairScope", "repair_broken"),
    ("dedupe_dialog.dart", "kDedupeReadScope", "duplicates"),
)

# Ключи тел запросов: те, что читает бэкенд (app/api/transfer.py,
# app/api/verify.py, app/api/storage.py и app/gui.py).
DISK_REQUEST_KEYS: dict[str, set[str]] = {
    "repack_dialog.dart": {"ids", "scope"},
    "migrate_dialog.dart": {"video_ids", "target_storage_id"},
    "dedupe_dialog.dart": {"video_id", "keep_file_id", "keep_path"},
}

# Поля снимков poll, которые диалог обязан читать, и их источник в app/gui.py.
DISK_STATE_FIELDS: dict[str, tuple[str, set[str]]] = {
    "repack_dialog.dart": ("repack", {
        "running", "done", "total", "current", "summary", "errors"}),
    "migrate_dialog.dart": ("migrate", {
        "running", "done", "total", "bytes_done", "bytes_total", "current",
        "summary", "errors"}),
    "dedupe_dialog.dart": ("verify", {
        "running", "done", "total", "current", "broken", "broken_total",
        "summary"}),
}

# Отказы бэкенда не дублируются текстом клиента (§8): причину называет ответ.
DISK_BACKEND_REFUSALS: tuple[str, ...] = (
    "Перенос уже идёт",
    "Нечего переносить: ",
    "Переупаковка уже идёт",
    "Нечего переупаковывать",
    "Проверка уже идёт",
    "Ремонтировать нечего",
    "Не выбран файл, который оставить",
    "Файл-кандидат не найден в индексе",
    "Не выбраны видео для переноса",
    "Хранилище-получатель не найдено",
    "Шаблон имени пустой",
)

# Константы без текстовой пары: права (сверяются с scopes.py отдельно).
DISK_NON_TEXT_NAMES = {
    "kRepackScope", "kRepackReadScope", "kMigrateScope", "kMigrateReadScope",
    "kVerifyScope", "kRepairScope", "kDedupeReadScope",
}


def disk_state_fields() -> dict[str, set[str]]:
    """Поля снимков poll migrate/repack/verify из словарей app/gui.py:205-223."""
    gui_src = GUI.read_text(encoding="utf-8")
    out: dict[str, set[str]] = {}
    for name in ("migrate", "repack", "verify"):
        match = re.search(rf"self\._{name}: dict = \{{(.*?)\}}", gui_src, flags=re.S)
        if match:
            out[name] = set(re.findall(r'"([a-z_]+)":', match.group(1)))
    return out


def disk_backend_request_keys() -> set[str]:
    """Ключи тел, которые читают цели операций с диском на бэкенде."""
    src = "\n".join(path.read_text(encoding="utf-8") for path in (
        TRANSFER_API, VERIFY_API, STORAGE_API, GUI))
    keys = set(re.findall(r'request\.get\("([a-z_]+)"', src))
    keys |= set(re.findall(r'\(request or \{\}\)\.get\("([a-z_]+)"', src))
    return keys


def disk_ops_problems(repack_text: str | None = None,
                      migrate_text: str | None = None,
                      dedupe_text: str | None = None,
                      library_text: str | None = None) -> list[str]:
    """Операции с диском (W6) сверены с каноном: подписи - строки
    ui_src/app.js и index.html, цели и права - app/http/scopes.py, формы тел -
    app/api/transfer.py, verify.py, storage.py и app/gui.py, поля хода -
    снимки poll app/gui.py:205-223, отказы бэкенда не дублируются, право
    подписано до запроса, разрушительные шаги идут через подтверждение §3.8
    (имя+N, галка, вход на отказ), непрочитанное названо источником."""
    texts: dict[str, str] = {}
    for path, given, name in (
            (REPACK_FILE, repack_text, "repack_dialog.dart"),
            (MIGRATE_FILE, migrate_text, "migrate_dialog.dart"),
            (DEDUPE_FILE, dedupe_text, "dedupe_dialog.dart")):
        if given is not None:
            texts[name] = given
        elif path.is_file():
            texts[name] = path.read_text(encoding="utf-8")
        else:
            return [f"{name} не построен: операции с диском (W6) отсутствуют"]
    js = JS.read_text(encoding="utf-8")
    flat = js_flat(js)
    html = HTML.read_text(encoding="utf-8")
    library = (library_text if library_text is not None
               else (LIB / "library_view.dart").read_text(encoding="utf-8"))
    problems: list[str] = []

    # 1. Подписи - канонные строки, не выдуманные клиентом.
    known: set[str] = set(DISK_NON_TEXT_NAMES) | set(DISK_CLIENT_ONLY)
    for source, mapping in DISK_TEXTS.items():
        known |= set(mapping)
        for name, needle in mapping.items():
            if needle not in flat and needle not in html:
                problems.append(f"ui_src/app.js или ui_src/index.html не "
                                f"содержит текст {needle!r} - сверка операций "
                                f"с диском потеряла источник канона ({name})")
                continue
            try:
                got = dart_text_constant(texts[source], name, source)
            except AssertionError:
                problems.append(f"{source}: нет константы {name} - текст "
                                "канона потерян")
                continue
            if got != needle:
                problems.append(f"{source}: {name} != канон ({needle!r}) - два "
                                "клиента называют одну операцию разными словами")
    for source, text in texts.items():
        declared = set(re.findall(r"const String (\w+) =", text))
        orphan = sorted(declared - known)
        if orphan:
            problems.append(f"{source}: константы {orphan} не имеют пары в "
                            "таблицах сверки (канон или названные клиентские) - "
                            "клиент выдумал текст (§8)")

    # 2. Цели и права: каждая цель под тем правом, что в app/http/scopes.py.
    for source, targets in DISK_TARGETS.items():
        for target, scope in targets.items():
            required = scopes.scope_for(target)
            if required is None:
                problems.append(f"цель {target} не экспортируется по HTTP - "
                                "диалог шлёт цель, которой нет на сервере")
            elif required != scope:
                problems.append(f"цель {target}: право {scope!r} != SCOPE_OF "
                                f"{required!r}")
            if f"'{target}'" not in texts[source]:
                problems.append(f"{source} не проводит {target} - цель канона "
                                "потеряна")
    for source, name, target in DISK_SCOPE_CONSTANTS:
        required = scopes.scope_for(target)
        try:
            got = dart_text_constant(texts[source], name, source)
        except AssertionError:
            problems.append(f"{source}: нет константы права {name}")
            continue
        if got != required:
            problems.append(f"{source}: {name} = {got!r} != SCOPE_OF({target}) "
                            f"{required!r} - цель ушла бы без подписанного права")

    # 3. Формы тел - ключи, которые читает бэкенд.
    backend_keys = disk_backend_request_keys()
    for source, keys in DISK_REQUEST_KEYS.items():
        for key in sorted(keys):
            if key not in backend_keys:
                problems.append(f"ключ {key!r} ({source}) не читается бэкендом - "
                                "проводка выдумана клиентом")
            if f"'{key}'" not in texts[source]:
                problems.append(f"{source} не передаёт ключ {key!r} - форма "
                                "тела канона потеряна")

    # 4. Поля хода из poll: те же имена, что в снимках app/gui.py.
    fields = disk_state_fields()
    for source, (state_name, required) in DISK_STATE_FIELDS.items():
        backend = fields.get(state_name)
        if backend is None:
            problems.append(f"app/gui.py: нет снимка _{state_name} - ход "
                            "диалога потерял источник")
            continue
        missing = sorted(required - backend)
        if missing:
            problems.append(f"app/gui.py: в снимке {state_name} нет полей "
                            f"{missing} - клиент читал бы выдуманное")
        text = texts[source]
        for field_name in sorted(required):
            if f"['{field_name}']" not in text:
                problems.append(f"{source}: поле {field_name!r} снимка "
                                f"{state_name} не читается - часть хода не "
                                "видна")
        read = set(re.findall(
            r"(?:state|verify|repack|migrate)\['([a-z_]+)'\]", text))
        unknown = sorted(read - backend)
        if unknown:
            problems.append(f"{source}: читает поля {unknown}, которых нет в "
                            f"снимке {state_name} - ход выдуман")

    # 5. Ход читается poll'ом по канонному интервалу, права - из access.
    for source, text in texts.items():
        if "'poll'" not in text:
            problems.append(f"{source} не читает poll - ход был бы выдуман")
        if "Duration(milliseconds: kPollIntervalMs)" not in text:
            problems.append(f"{source} не перечитывает ход по канонному "
                            "интервалу опроса (kPollIntervalMs)")
        if "widget.access.has(" not in text:
            problems.append(f"{source} не подписывает право до запроса (§4)")
        if "widget.access.denial(" not in text:
            problems.append(f"{source} не называет отказ права текстом i18n")

    # 6. Право подписано ДО цели (порядок в файле: гейт выше вызова).
    for source, gate, target in (
            ("repack_dialog.dart", "_gate(kRepackScope)", "'repack_start'"),
            ("migrate_dialog.dart", "_gate(kMigrateScope)", "'migrate_start'"),
            ("dedupe_dialog.dart", "_gate(kVerifyScope)", "'verify_start'"),
            ("dedupe_dialog.dart", "_gate(kRepairScope)", "'repair_broken'")):
        text = texts[source]
        if gate not in text:
            problems.append(f"{source}: нет гейта {gate} - цель без права")
        elif text.index(gate) > text.index(target):
            problems.append(f"{source}: {target} отправляется до гейта права")

    # 7. Разрушительные шаги - только после подтверждения §3.8 с N и галкой.
    for source, body_name, target in (
            ("migrate_dialog.dart", "_start", "'migrate_start'"),
            ("dedupe_dialog.dart", "_resolveGroup", "'dedupe_resolve'")):
        try:
            body = _dart_body(texts[source], body_name, source)
        except AssertionError as exc:
            problems.append(str(exc))
            continue
        if "DiskConfirmDialog(" not in body:
            problems.append(f"{source}:{body_name} выполняет {target} без "
                            "диалога подтверждения §3.8")
        elif body.index("DiskConfirmDialog(") > body.index(target):
            problems.append(f"{source}:{body_name} шлёт {target} до "
                            "подтверждения")
        if "accepted != true" not in body:
            problems.append(f"{source}:{body_name} не отличает отказ "
                            "подтверждения от согласия")
    migrate = texts["migrate_dialog.dart"]
    for needle, why in (
            ("exitName: 'decline'", "вход подтверждения не на отказ §3.8"),
            ("onExit: () => Navigator.of(context).pop(false)",
             "Escape не ведёт отказ"),
            ("onPressed: _checked ?", "«Принять» не включается галкой"),
            ("Checkbox(", "подтверждение без галки")):
        if needle not in migrate:
            problems.append(f"migrate_dialog.dart: {needle!r} не найден - {why}")
    for source in ("migrate_dialog.dart", "dedupe_dialog.dart"):
        if "barrierColor: veilColor(" not in texts[source]:
            problems.append(f"{source}: барьер подтверждения не читает "
                            "veilColor темы")

    # 8. Отказы бэкенда не дублируются текстом клиента (§8).
    backend_text = "\n".join(path.read_text(encoding="utf-8") for path in (
        TRANSFER_API, VERIFY_API, STORAGE_API, GUI, REPACK_MODULE,
        MIGRATE_MODULE))
    code = {name: _strip_comments(text) for name, text in texts.items()}
    for refusal in DISK_BACKEND_REFUSALS:
        if refusal not in backend_text:
            problems.append(f"бэкенд не содержит отказ {refusal!r} - сверка "
                            "потеряла источник")
            continue
        for name, text in code.items():
            if refusal in text:
                problems.append(f"{name} дублирует отказ бэкенда {refusal!r} "
                                "текстом клиента - причину называет сервер (§8)")

    # 9. Непрочитанное названо источником и не обещает итог (§8).
    pending_sources = {
        "kRepackPendingState": ("repack", "repack_dialog.dart"),
        "kMigratePendingState": ("migrate", "migrate_dialog.dart"),
        "kVerifyPendingState": ("verify", "dedupe_dialog.dart"),
        "kDuplicatesPending": ("duplicates", "dedupe_dialog.dart"),
    }
    for name, (field_name, source) in pending_sources.items():
        value = dart_text_constant(texts[source], name, source)
        if field_name not in value or "не прочитан" not in value:
            problems.append(f"{source}: {name} не называет непрочитанный "
                            f"источник {field_name} - пустота выглядела бы "
                            "ответом сервера (§8)")
    if "res['groups'] is! List" not in texts["dedupe_dialog.dart"]:
        problems.append("dedupe_dialog.dart не отличает ответ без groups от "
                        "пустого списка - молчание выдано за «копий нет» (§8)")

    # 10. Диалоги встроены в экран библиотеки, кнопки ведут к ним.
    for needle, why in (
            ("import 'repack_dialog.dart'", "переупаковка не встроена"),
            ("RepackDialog(", "кнопка переупаковки не открывает диалог"),
            ("import 'migrate_dialog.dart'", "перенос не встроен"),
            ("MigrateDialog(", "кнопка переноса не открывает диалог"),
            ("import 'dedupe_dialog.dart'", "сверка не встроена"),
            ("DedupeDialog(", "кнопка сверки не открывает диалог")):
        if needle not in library:
            problems.append(f"library_view.dart: {needle!r} не найден - {why}")
    if dart_text_constant(library, "kDiskNoSelection",
                          "library_view.dart") not in flat:
        problems.append("library_view.dart: kDiskNoSelection != канон "
                        "«Сначала выберите строки» (app.js:2363)")
    return problems



# -- нативные цели окна (W6): путь журнала и запрет HTTP ------------------------

NATIVE_FILE = LIB / "native.dart"
PLAYER_FILE = LIB / "player.dart"
PATHS = ROOT / "app" / "paths.py"

# Цели, которые выполняет само окно: app/http/scopes.py: NATIVE держит их как
# честный 403 устаревшим клиентам, поэтому Flutter не вправе звать их фасадом.
NATIVE_TARGETS = ("open_file", "open_folder", "open_log")


def native_problems(native_text: str | None = None,
                    lib: pathlib.Path | None = None,
                    player_text: str | None = None) -> list[str]:
    """Нативные цели окна (W6) сверены с app/paths.py и scopes.NATIVE.

    Путь журнала - тот же профиль, что `profile_dir()/log_path()`: имя
    приложения и файла читаются из app/paths.py, разделитель - у платформы
    (`Platform.pathSeparator`), а не выдуманная обратная косая черта. Нативные
    цели (`open_file`/`open_folder`/`open_log`) входят в NATIVE и не
    вызываются по HTTP (`facade.call`): их выполняет окно (native.dart), а
    сервер держит их ради честного 403.
    """
    if native_text is None:
        if not NATIVE_FILE.is_file():
            return ["native.dart не построен: нативные цели окна (W6) "
                    "отсутствуют - окно не откроет файл, папку и журнал"]
        native_text = NATIVE_FILE.read_text(encoding="utf-8")
    if player_text is None:
        player_text = (PLAYER_FILE.read_text(encoding="utf-8")
                       if PLAYER_FILE.is_file() else "")
    problems: list[str] = []
    paths_src = PATHS.read_text(encoding="utf-8")
    app_name = re.search(r'APP_NAME = "([^"]+)"', paths_src)
    log_name = re.search(r'def log_path\(\)[\s\S]*?return profile_dir\(\) / "([^"]+)"',
                         paths_src)
    if not app_name or not log_name:
        problems.append("app/paths.py: имя профиля или путь журнала не найден - "
                        "сверка нативных целей потеряла источник")
    else:
        # Путь журнала сверяется в теле logPathFrom, а не подстрокой всего
        # файла: упоминание в комментарии или соседней функции не доказывает,
        # что журнал строится из профиля app/paths.py.
        try:
            log_body = _dart_body(native_text, "logPathFrom", "native.dart")
        except AssertionError:
            log_body = ""
            problems.append("native.dart: функции logPathFrom нет - путь "
                            "журнала не сверить с app/paths.py")
        if log_body:
            if "LOCALAPPDATA" not in log_body:
                problems.append("native.dart: logPathFrom не читает "
                                "%LOCALAPPDATA% - журнал искался бы не в профиле "
                                "app/paths.py")
            if "Platform.pathSeparator" not in log_body:
                problems.append("native.dart: logPathFrom склеивает путь журнала "
                                "вручную - разделитель берётся у платформы "
                                "(app/paths.py: Path)")
            if app_name.group(1) not in log_body:
                problems.append(f"native.dart: logPathFrom не называет профиль "
                                f"{app_name.group(1)!r} app/paths.py - журнал "
                                "открылся бы из чужой папки")
            if log_name.group(1) not in log_body:
                problems.append(f"native.dart: logPathFrom не называет файл "
                                f"{log_name.group(1)!r} app/paths.py: "
                                "log_path() - открылся бы не журнал")
    for target in NATIVE_TARGETS:
        if target not in scopes.NATIVE:
            problems.append(f"цель {target} не в NATIVE app/http/scopes.py - "
                            "окно выполняло бы её как серверную, и честный "
                            "403 устаревшим клиентам потерян")
    for dart_file in sorted((lib if lib is not None else LIB).glob("*.dart")):
        src = dart_file.read_text(encoding="utf-8")
        for target in NATIVE_TARGETS + ("open_path", "open_url"):
            if re.search(rf"call\(\s*['\"]{target}['\"]", src):
                problems.append(f"{dart_file.name} вызывает нативную цель "
                                f"{target} по HTTP (facade.call) - её выполняет "
                                "окно, а сервер ответит 403")
    # Аргументы ShellExecute - вызов в теле, а не слово в комментарии: цель,
    # склеенная в строку команды, снова отдала бы `&`/`|`/`%` оболочке.
    for text, name, source in ((native_text, "openFile", "native.dart"),
                               (player_text, "open", "player.dart")):
        try:
            body = _dart_body(text, name, source)
        except AssertionError:
            problems.append(f"{source}: нет тела {name} - сверка ShellExecute "
                            "потеряла источник")
            continue
        if "shellExecuteArgs(" not in _strip_comments(body):
            problems.append(f"{source}: {name} не зовёт shellExecuteArgs - "
                            "цель ушла бы строкой команды через оболочку")
    return problems


# -- карточка участников (W3c, шаг 1) и SAS-сверка (шаг 2): канон, право --------

PEERS_FILE = LIB / "peers_card.dart"

# Строки канона диалога «Участники» (ui_src/app.js: openPeerOverlay,
# peerStatusText, deviceRowsHtml, renderPeerBody и обработчики peer-body;
# заголовок и выход - ui_src/index.html:604-605).
PEER_JS_TEXTS = {
    "kPeerOverlayTitle": "Участники",
    "kPeerClose": "Закрыть",
    "kPeerLoading": "Читаю профиль…",
    "kPeerProfileError": "Не удалось прочитать профиль",
    "kPeerNickLabel": "Мой никнейм",
    "kPeerNickHint":
        "Объявляется в каталоге имён DHT: другие участники, знающие ник, "
        "найдут ваш адрес и ключ (списка ваших видео в записи нет). Регистр "
        "не важен; старое имя живёт до суток.",
    "kPeerNickPlaceholder": "например Иван Петров",
    "kPeerNickSave": "Сохранить и объявить",
    "kPeerParticipationDht": " · участие включено, DHT поднимается…",
    "kPeerParticipationOff":
        " · участие выключено: ник сохранится, но не объявится",
    "kPeerNickToast": "Ник сохранён",
    "kPeerNickToastAnnounced": " и объявлен в каталоге",
    "kPeerFpLabel": "Мой отпечаток ключа",
    "kPeerFpHint":
        "Ник НЕ доказывает личность - её доказывает отпечаток: сверьте его "
        "друг с другом при личном общении.",
    "kPeerTrustLabel": "Доверенные устройства",
    "kPeerTrustHint":
        "Устройство = его ключ. «Подтвердить» - вы сверили отпечаток лично "
        "(или по видеосвязи) и ставите отметку сами; отзыв отсекает манифесты "
        "и файлы этого устройства при восстановлении. Без отметки ключ - "
        "просто запомненный контакт (TOFU).",
    "kPeerDevicesEmpty":
        "Пока никого: устройства появятся после первого контакта (поиск, "
        "проверка адреса, восстановление) или переноса уже запомненных адресов.",
    "kPeerBadgeVerified": "подтверждено",
    "kPeerBadgeRevoked": "отозвано - манифесты и файлы не принимаем",
    "kPeerBadgeTofu": "запомнено автоматически (TOFU)",
    "kPeerHealthAlive": " · жив",
    "kPeerHealthDead": " · молчит (проба)",
    "kPeerDot": " · ",
    "kPeerNoName": "без имени",
    "kPeerDash": "—",
    "kPeerLabelButton": "Имя",
    "kPeerLabelPlaceholder": "имя устройства",
    "kPeerVerifyButton": "Отпечаток…",
    "kPeerRevokeButton": "Отозвать доверие…",
    "kPeerRestoreButton": "Вернуть доверие",
    "kPeerDoctorButton": "Диагностика…",
    "kPeerForgetButton": "Забыть",
    "kPeerVerifyQuestion":
        "Вы сверили отпечаток этого устройства лично (или по видеосвязи)?\n\n"
        "Подтверждение - ваше решение: программа сама личность доказать не "
        "может, она только запомнит отметку.",
    "kPeerRevokeQuestion":
        "Отозвать доверие устройству?\n\nЕго манифесты и файлы перестанут "
        "приниматься при восстановлении (включая будущие).",
    "kPeerForgetQuestion":
        "Забыть устройство совсем?\n\nПри новом контакте оно вернётся как "
        "запомненное автоматически (TOFU).",
    "kPeerDoneToast": "Готово",
    "kPeerReportEmpty": "Отчёт пуст",
    "kPeerFindLabel": "Найти участника по нику",
    "kPeerSearchPrefix":
        "Поиск точный (DHT не ищет по части ника): собеседник набирает ваш "
        "ник ровно - как он сохранён здесь: ",
    "kPeerSearchSuffix":
        ". Один ник у разных ключей покажет всех - выбирайте по отпечатку.",
    "kPeerQueryPlaceholder": "ник участника",
    "kPeerFindButton": "Найти",
    "kPeerFindBusyButton": "Ищу…",
    "kPeerSearchError": "Поиск не удался",
    "kPeerSearchNetError": "Поиск не удался (сеть)",
    "kPeerFoundNoChannelPrefix": "DHT нашла адресов: ",
    "kPeerFoundNoChannelSuffix":
        " - но ни один не прошёл проверку канала (TLS). На машине собеседника "
        "проверьте: приложение ЗАПУЩЕНО, версия b0.1.10, порт входящий открыт "
        "(строка «Брандмауэр» в журнале), участие включено.",
    "kPeerNoAddresses":
        "Адресов в сети нет: собеседник, вероятно, не запущен (LAN-адрес "
        "живёт в памяти работающего приложения) либо ник не объявлен - у него "
        "в этом же диалоге строка «объявлен ник … (приняли N)». Поиск точный: "
        "наберите столь же, сколько он сохранил (регистр не важен).",
    "kPeerProbeButton": "Проверить адрес",
    "kPeerProbePrefix": "канал открыт, ключ ",
    "kPeerProbeFirstPin": " (первый контакт - запомнен)",
    "kPeerProbeVerified": " · подтверждён",
    "kPeerProbeRevoked": " · ДОВЕРИЕ ОТОЗВАНО",
    "kPeerPinned": " · ключ запомнен",
    "kPeerNoResponse": "нет ответа",
    "kPeerProbeFooter":
        "«Проверить адрес» открывает шифрованный канал и сверяет ключ "
        "участника - никаких запросов о видео. После проверки адрес работает "
        "и в восстановлении файлов.",
    "kPeerStatusNodes": "узлов в DHT: ",
    "kPeerStatusExternal": "внешний IP: ",
    "kPeerStatusIpUnknown": "внешний IP: ещё не выучен",
    "kPeerStatusUpnp": "UPnP: ",
    "kPeerStatusNickDeclared": "объявлен ник «",
    "kPeerStatusNickClose": "»",
    "kPeerStatusAccepted": " (приняли ",
    "kPeerStatusAcceptedClose": ")",
    "kPeerStatusNotAccepted": " (пока не приняли)",
    "kPeerStatusNickNever": "ник ещё не объявлялся",
    "kPeerStatusHello": "LAN-приветствий получено: ",
    "kPeerStatusHelloNone": " (соседи по сети не видны)",
    "kPeerStatusStrictOn": "strict: вкл - только подтверждённые устройства",
    "kPeerStatusStrictOff": "strict: выкл",
    "kPeerStatusMdnsSearch": "mDNS: ищем, найдено ",
    "kPeerStatusMdnsOff": "mDNS: выключен",
    "kPeerStatusMdnsMissing":
        "mDNS: zeroconf не установлена (pip install zeroconf)",
    "kPeerCatalogLabel": "Каталоги участников",
    "kPeerCatalogHint":
        "Что лежит сейчас у участников (их подписанные снапшоты, зеркало с "
        "версиями строк). Восстановление идёт по вашей строке - чужие "
        "метаданные не принимаются. ",
    "kPeerCatalogOriginsPrefix": "Зеркала: ",
    "kPeerCatalogOriginsEmpty": "Пока пусто.",
    "kPeerCatalogEntriesSuffix": " строк",
    "kPeerCatalogRefreshButton": "Обновить каталоги",
    "kPeerCatalogQueryPlaceholder": "поиск по названию/id",
    "kPeerCatalogSearchButton": "Искать",
    "kPeerCatalogRestoreButton": "Восстановить…",
    "kPeerCatalogFriendButton": "Забрать у друга…",
    "kPeerCatalogEmptyRows":
        "В зеркалах ничего не найдено (обновите каталоги или измените запрос).",
    "kPeerCatalogSyncedPrefix": " · синк ",
    "kPeerCatalogNotMine": " · нет в моём индексе",
    "kPeerCatalogRefreshToast": "Каталогов обновлено: ",
    "kPeerCatalogRefreshNetError": "Обновление каталогов не удалось (сеть)",
    "kPeerCatalogRestoreQuestion":
        "Восстановить файл у участника?\n\nПуть привычный: манифесты -> "
        "стоп-лист -> перенос -> sha256 -> структура.",
    "kPeerCatalogFriendQuestion":
        "Забрать файл у друга по ЕГО строке?\n\nЭто чужая строка: в ваш "
        "индекс она НЕ заводится, файл ляжет с пометкой происхождения "
        "(origin=friend). Хеш берётся из подписанного манифеста друга и "
        "сверяется по sha256 после переноса.",
    "kPeerCatalogRestoreToast": "Запрос у участника запущен: ",
    "kPeerCatalogFriendToast": "Забор у друга запущен: ",
    "kPeerWormholeLabel": "Разовая передача по коду",
    "kPeerWormholeHint":
        "magic-wormhole: файл уходит по короткому коду (например "
        "7-кот-слово-дерево) - без адресов, портов и брандмауэра; код сообщают "
        "собеседнику. Установка отдельная, в изолированное окружение (в exe не "
        "вшивается). Ход и код - в журнал. ",
    "kPeerWormholeInstalled": "Установлен.",
    "kPeerWormholeNotInstalled": "Не установлен.",
    "kPeerWormholeBusy":
        "Идёт установка или передача - ждите сообщения в журнале…",
    "kPeerWormholeSetupButton": "Установить…",
    "kPeerWormholePathPlaceholder": "путь к файлу",
    "kPeerWormholeSendButton": "Отправить…",
    "kPeerWormholeCodePlaceholder": "7-кот-слово-дерево",
    "kPeerWormholeReceiveButton": "Принять…",
    "kPeerWormholeSetupQuestion":
        "Поставить magic-wormhole в отдельное окружение?\n\n"
        "Первый раз качает пакеты (минуты); ход - в журнал.",
    "kPeerWormholeSetupStarted": "Установка запущена - смотрите журнал",
    "kPeerWormholePathMissing": "Укажите путь к файлу",
    "kPeerWormholeSendQuestion":
        "Отправить файл по коду wormhole?\n\n"
        "Код появится в журнале - передайте его собеседнику.",
    "kPeerWormholeSendStarted": "Отправка запущена - код в журнале",
    "kPeerWormholeSendCancelled": "Отправка отменена",
    "kPeerWormholeCodeMissing": "Укажите код передачи",
    "kPeerWormholeReceiveStarted": "Приём запущен - итог в журнале",
}

# Не тексты канона: права сверяются со SCOPE_OF; подписи кнопок
# подтверждений канон ведёт через window.confirm и рисует их браузер
# (названное расхождение - страж сверяет тело диалога и вход §3.8, а не
# подписи «ОК»/«Отмена»).
PEER_NON_TEXT_NAMES = {"kPeerScope", "kPeerSaveScope", "kPeerSetupScope",
                       "kPeerLegalScope", "kPeerOk", "kPeerCancel"}

# Остаток W3c: wormhole (шаг 4) построен последним - непостроенных целей у
# диалога больше нет, и карточка обязана это говорить пустым списком, а не
# держать построенную цель в остатке.
PEER_NOT_BUILT_TARGETS: tuple[str, ...] = ()

# Цели wormhole (W3c шаг 4): статус читается при открытии, установка идёт
# только по согласию человека (§3.7), отправка и приём - по короткому коду.
PEER_WORMHOLE_TARGETS = ("wormhole_status", "wormhole_setup",
                         "wormhole_send", "wormhole_receive")

# Формы тел wormhole читаются в app/api/wormhole.py (app/gui.py держит
# обёртки super()): статус и установка без тела, отправка {path}, приём
# {code} (папка назначения - серверное умолчание, канон её не шлёт).
PEER_WORMHOLE_SRC = ROOT / "app" / "api" / "wormhole.py"
PEER_WORMHOLE_WIRING = {
    "_loadWormhole": ("wormhole_status", ()),
    "_wormholeSetup": ("wormhole_setup", ()),
    "_wormholeSend": ("wormhole_send", ("path",)),
    "_wormholeReceive": ("wormhole_receive", ("code",)),
}

# Каталоги участников (W3c шаг 3): цели, которые карточка проводит, и формы
# тел канона (ui_src/app.js:7518-7568; ключи читает app/api/mesh_catalog.py).
PEER_CATALOG_TARGETS = ("catalog_refresh", "catalog_list",
                        "catalog_restore", "catalog_restore_friend")
PEER_CATALOG_WIRING = {
    "_catalogRefresh": ("catalog_refresh", ()),
    "_catalogList": ("catalog_list", ("query",)),
    "_catalogRestore": ("catalog_restore", ("remote_id", "origin", "addr")),
    "_catalogFriend": ("catalog_restore_friend",
                       ("remote_id", "origin", "addr", "title")),
}

# Канонные подписи секций, которые остаточки называют (§8: молча «диалог
# полный» был бы обманом).
PEER_BLOCK_LABELS = ("Каталоги участников", "Разовая передача по коду")

# Содержимое строковых литералов app.js: одинарные и двойные кавычки на
# одной строке, escape-последовательности расшифрованы. Комментарии и код
# (операторы `<`, `>`) в поток не попадают, HTML разметка снимается.
_PEER_LITERAL = re.compile(
    r"'((?:[^'\\\n]|\\[\s\S])*)'|\"((?:[^\"\\\n]|\\[\s\S])*)\"")


def peer_plain(js_text: str) -> str:
    """Plain-текст канона диалога: содержимое строковых литералов app.js по
    порядку исходника, escape расшифрованы (`\\n` - перевод строки), соседние
    литералы склеены без разделителей (склейка `+`), HTML разметка снята
    (`<b>ровно</b>` - «ровно»). Сверка карточки участников читает этот
    поток: сравнение подстрок с кодом app.js иначе ломалось на разметке и
    склейках канона."""
    parts = []
    for match in _PEER_LITERAL.finditer(js_text):
        raw = match.group(1) if match.group(1) is not None else match.group(2)
        value = re.sub(r"\\([\s\S])",
                       lambda m: _JS_ESCAPES.get(m.group(1), m.group(1)), raw)
        parts.append(re.sub(r"<[^>]+>", "", value))
    return "".join(parts)


def _dart_request_keys(body: str, target: str) -> list[str]:
    """Ключи тела запроса Dart после литерала цели (`'key':` в карте аргумента):
    проводка сверяется с ключами, которые читает бэкенк, а не по ощущению."""
    marker = f"'{target}'"
    index = body.find(marker)
    if index < 0:
        return []
    return re.findall(r"'([a-z_]+)':", body[index + len(marker):])


def _request_keys(name: str, src: str) -> set[str]:
    """Ключи запроса, которые цель читает: `request.get("k")` и
    `(request or {}).get("k")` в теле метода домена (та же форма, что
    _gui_keys, но источник - app/api/*.py: app/gui.py держит только обёртки
    super()). Тело режется следующим методом класса, функцией модуля
    (`def main`) или концом файла - последний метод домена тоже читается."""
    m = re.search(rf"    def {name}\(self[^)]*\) -> dict:"
                  rf"([\s\S]*?)(?=\n    def |\ndef |\Z)", src)
    if not m:
        raise AssertionError(f"в домене нет цели {name} - проводка потеряла источник")
    body = m.group(1)
    keys = set(re.findall(r'request\.get\("([a-z_]+)"', body))
    keys |= set(re.findall(r'\(request or \{\}\)\.get\("([a-z_]+)"', body))
    return keys


def peers_problems(card_text: str | None = None,
                   settings_text: str | None = None) -> list[str]:
    """Карточка участников (W3c) сверена с каноном: подписи диалога,
    статусной строки, устройства, поиска, каталогов и wormhole - строки
    ui_src/app.js и index.html; право целей - SCOPE_OF (панель под mesh,
    запись ника и установка wormhole под server_config, согласие LEG-3 под
    queue), право подписано до запроса (§4); проводка - формы тел app/gui.py,
    app/api/mesh_catalog.py и app/api/wormhole.py; обе пустые ветки поиска,
    пустота каталогов и состояние wormhole названы отдельно (§8); установка
    wormhole спрашивает согласие человека до цели (§3.7); подтверждения
    ведёт диалог с канонным телом и входом на «Отклонить» (§3.8); остатков
    нет - капшоны и список непостроенных целей обязаны быть пустыми."""
    if card_text is None:
        if not PEERS_FILE.is_file():
            return ["peers_card.dart не построен: карточка участников "
                    "(W3c, шаг 1) отсутствует - §8: профиль, ник и поиск "
                    "не видны у сервера"]
        card_text = PEERS_FILE.read_text(encoding="utf-8")
    # Карточка читает подписи словарём (_L10n.peersCardX): сверки канона ниже
    # ищут канонные имена констант, поэтому локализованная форма возвращается
    # к kPeerX - таблицы канона остаются одним источником, а сам перевод
    # проверяют ARB-проверки (l10n_problems/l10n_usage_problems).
    card_text = re.sub(r"_L10n\.peersCard(\w+)", r"kPeer\1", card_text)
    settings = (settings_text if settings_text is not None
                else SETTINGS_FILE.read_text(encoding="utf-8"))
    js_text = JS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    # Канон диалога несёт разметку (`<b>` в статусах, `<code>` в отпечатке и
    # нике поиска) и склеивает длинные подписи через `+`: сверка читает
    # содержимое строковых литералов app.js (escape расшифрованы, соседние
    # склеены, HTML снят) - plain-текст канона без кода и разметки.
    peer_flat = peer_plain(js_text)
    html_notags = re.sub(r"<[^>]+>", "", html)
    problems: list[str] = []

    for name, needle in PEER_JS_TEXTS.items():
        if needle not in peer_flat and needle not in html_notags:
            problems.append(f"ui_src/app.js или ui_src/index.html не содержит "
                            f"текст {needle!r} - сверка карточки участников "
                            "потеряла источник канона")
            continue
        if dart_text_constant(card_text, name, "peers_card.dart") != needle:
            problems.append(f"peers_card.dart: {name} != канон ({needle!r}) - "
                            "два клиента называют один диалог разными словами")

    # Права целей из карты бэкенка (§4). Гейт карточки: право проверяется
    # до каждого запроса через _gate(scope) - body гейта обязан читать
    # access.has и называть отказ.
    scope = dart_text_constant(card_text, "kPeerScope", "peers_card.dart")
    save_scope = dart_text_constant(card_text, "kPeerSaveScope", "peers_card.dart")
    for target in ("peer_profile", "nick_search", "nick_probe", "trust_op",
                   "device_doctor"):
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - карточка "
                            "участников шлёт цель, которой нет на сервере")
            continue
        if required != scope:
            problems.append(f"цель {target}: право карточки {scope!r} != SCOPE_OF "
                            f"{required!r} - сеть правилась бы чужой рукой")
    if scopes.scope_for("save_setting") != save_scope:
        problems.append(f"запись ника: право карточки {save_scope!r} != SCOPE_OF "
                        f"save_setting {scopes.scope_for('save_setting')!r} - "
                        "настройка писалась бы без подписанного права")
    setup_scope = dart_text_constant(card_text, "kPeerSetupScope",
                                     "peers_card.dart")
    if scopes.scope_for("wormhole_setup") != setup_scope:
        problems.append(f"установка wormhole: право карточки {setup_scope!r} != "
                        f"SCOPE_OF wormhole_setup "
                        f"{scopes.scope_for('wormhole_setup')!r} - пакеты "
                        "ставились бы без подписанного права")
    legal_scope = dart_text_constant(card_text, "kPeerLegalScope",
                                     "peers_card.dart")
    if scopes.scope_for("legal_accept") != legal_scope:
        problems.append(f"согласие LEG-3: право карточки {legal_scope!r} != "
                        f"SCOPE_OF legal_accept "
                        f"{scopes.scope_for('legal_accept')!r} - согласие "
                        "писалось бы без подписанного права")
    for target in PEER_WORMHOLE_TARGETS:
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - карточка "
                            "участников шлёт цель, которой нет на сервере")
        elif target == "wormhole_setup":
            if required != setup_scope:
                problems.append(f"цель {target}: право карточки {setup_scope!r} != "
                                f"SCOPE_OF {required!r} - установка шла бы "
                                "чужой рукой")
        elif required != scope:
            problems.append(f"цель {target}: право карточки {scope!r} != SCOPE_OF "
                            f"{required!r} - передача шла бы чужой рукой")
    for target in PEER_CATALOG_TARGETS:
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - карточка "
                            "участников шлёт каталог, которого нет на сервере")
        elif required != scope:
            problems.append(f"цель {target}: право карточки {scope!r} != SCOPE_OF "
                            f"{required!r} - каталоги правились бы чужой рукой")
    gate_body = _dart_body(card_text, "_gate", "peers_card.dart")
    if "access.has(scope)" not in gate_body:
        problems.append("карточка участников не проверяет право в гейте целей - "
                        "запросы шли бы без проверки (§4)")
    if "_gate(kPeerScope)" not in card_text:
        problems.append("карточка участников не подписывает право mesh до "
                        "запроса (§4)")
    if "_gate(kPeerSaveScope)" not in card_text:
        problems.append("карточка участников не подписывает право записи ника "
                        "до запроса (§4)")
    if "_gate(kPeerSetupScope)" not in card_text:
        problems.append("карточка участников не подписывает право server_config "
                        "до установки wormhole (§4)")
    if "_gate(kPeerLegalScope)" not in card_text:
        problems.append("карточка участников не подписывает право queue до "
                        "legal_accept (§4)")

    # Проводка целей - формы тела канона (app/gui.py и app.js обработчики).
    if "'peer_profile'" not in _dart_body(card_text, "_loadProfile",
                                          "peers_card.dart"):
        problems.append("карточка участников не читает peer_profile - тело "
                        "диалога не имело бы источника (§8)")
    if "'peer_profile'" not in _dart_body(card_text, "_reloadProfile",
                                          "peers_card.dart"):
        problems.append("карточка участников не перечитывает профиль после "
                        "записи - сводка осталась бы на старом снимке (§8)")
    search_body = _dart_body(card_text, "_search", "peers_card.dart")
    if "'nick_search'" not in search_body or "'query'" not in search_body:
        problems.append("карточка участников не проводит nick_search с {query} - "
                        "поиск не ушёл бы (app.js:7406)")
    if "kPeerSearchError" not in search_body:
        problems.append("карточка участников не называет пустой ответ поиска "
                        "канонной подписью «Поиск не удался» (app.js:7408) - "
                        "молчание прочиталось бы пустым списком без причины (§8)")
    probe_body = _dart_body(card_text, "_probe", "peers_card.dart")
    if "'nick_probe'" not in probe_body or "'addr'" not in probe_body \
            or "'pubkey'" not in probe_body:
        problems.append("карточка участников не проводит nick_probe с "
                        "{addr, pubkey} - форма тела канона потеряна (app.js:7425)")
    if "kPeerNoResponse" not in probe_body:
        problems.append("карточка участников не называет пустой ответ пробы "
                        "«нет ответа» в теле цели - молчание прочиталось бы "
                        "каналом (§8)")
    trust_body = _dart_body(card_text, "_trustOp", "peers_card.dart")
    if "'trust_op'" not in trust_body or "'op'" not in trust_body \
            or "'pubkey'" not in trust_body:
        problems.append("карточка участников не проводит trust_op с {op, pubkey} - "
                        "отметка доверия не писалась бы (app/gui.py: trust_op)")
    if "'label'" not in trust_body:
        problems.append("карточка участников не проводит {label} для имени "
                        "устройства (app/gui.py: trust_op label)")
    doctor_body = _dart_body(card_text, "_doctor", "peers_card.dart")
    if "'device_doctor'" not in doctor_body or "'pubkey'" not in doctor_body:
        problems.append("карточка участников не проводит device_doctor с "
                        "{pubkey} - отчёт диагностики не пришёл бы")
    nick_body = _dart_body(card_text, "_saveNick", "peers_card.dart")
    if "'save_setting'" not in nick_body or "'mesh_nick'" not in nick_body:
        problems.append("карточка участников не пишет ник целью save_setting с "
                        "ключом mesh_nick (app.js:7392) - ник не объявился бы")
    # Каталоги участников (шаг 3): каждая цель подписана правом mesh до
    # запроса, форма тела сверена с app/api/mesh_catalog.py (ключи, которые
    # сервер читает; app/gui.py держит только обёртки super()).
    catalog_src = MESH_CATALOG.read_text(encoding="utf-8")
    for method, (target, canon_keys) in PEER_CATALOG_WIRING.items():
        catalog_body = _dart_body(card_text, method, "peers_card.dart")
        if f"'{target}'" not in catalog_body:
            problems.append(f"карточка участников не проводит {target} - секция "
                            f"каталогов не работает (канон app.js: {method})")
            continue
        if "_gate(kPeerScope)" not in catalog_body:
            problems.append(f"карточка участников не подписывает право mesh до "
                            f"{target} (§4)")
        backend = _request_keys(target, catalog_src)
        sent = _dart_request_keys(catalog_body, target)
        for key in canon_keys:
            if key not in backend:
                problems.append(f"цель {target}: форма канона шлёт {key!r}, а "
                                "mesh_catalog.py его не читает - сверка потеряла "
                                "источник")
            if key not in sent:
                problems.append(f"карточка участников не проводит {key!r} в "
                                f"{target} - форма тела канона потеряна")
        extra = sorted(set(sent) - backend)
        if extra:
            problems.append(f"карточка участников шлёт {target} ключи {extra} вне "
                            "формы mesh_catalog.py - сервер молча их проигнорирует")
    # Wormhole (шаг 4): статус читается при открытии, установка - под
    # server_config и только по согласию (§3.7), передача - {path} под mesh,
    # согласие LEG-3 фиксируется legal_accept {first_send} под queue, приём -
    # {code} под mesh. Формы тел - app/api/wormhole.py, не выдуманы.
    wormhole_src = PEER_WORMHOLE_SRC.read_text(encoding="utf-8")
    for method, (target, canon_keys) in PEER_WORMHOLE_WIRING.items():
        wh_body = _dart_body(card_text, method, "peers_card.dart")
        if f"'{target}'" not in wh_body:
            problems.append(f"карточка участников не проводит {target} - секция "
                            f"wormhole не работает (канон: {method})")
            continue
        gate_name = "kPeerSetupScope" if target == "wormhole_setup" else "kPeerScope"
        if f"_gate({gate_name})" not in wh_body:
            problems.append(f"карточка участников не подписывает право "
                            f"{gate_name} до {target} (§4)")
        backend = _request_keys(target, wormhole_src)
        sent = _dart_request_keys(wh_body, target)
        for key in canon_keys:
            if key not in backend:
                problems.append(f"цель {target}: форма канона шлёт {key!r}, а "
                                "wormhole.py его не читает - сверка потеряла "
                                "источник")
            if key not in sent:
                problems.append(f"карточка участников не проводит {key!r} в "
                                f"{target} - форма тела канона потеряна")
        extra = sorted(set(sent) - backend)
        if extra:
            problems.append(f"карточка участников шлёт {target} ключи {extra} вне "
                            "формы wormhole.py - сервер молча их проигнорирует")
    setup_body = _dart_body(card_text, "_wormholeSetup", "peers_card.dart")
    if "kPeerWormholeSetupQuestion" not in setup_body:
        problems.append("карточка участников ставит wormhole без вопроса канона: "
                        "согласие человека не названо (§3.7)")
    ask_at = setup_body.find("_ask(")
    call_at = setup_body.find("'wormhole_setup'")
    if ask_at < 0 or (call_at >= 0 and ask_at > call_at):
        problems.append("карточка участников зовёт wormhole_setup до согласия "
                        "человека - установка качала бы пакеты молча (§3.7)")
    send_body = _dart_body(card_text, "_wormholeSend", "peers_card.dart")
    for needed in ("need_confirm", "kPeerWormholeSendCancelled",
                   "_acceptFirstSend()"):
        if needed not in send_body:
            problems.append(f"карточка участников не ведёт {needed} в отправке - "
                            "предупреждение LEG-3 потеряно (канон whDoSend)")
    legal_body = _dart_body(card_text, "_acceptFirstSend", "peers_card.dart")
    if "'legal_accept'" not in legal_body or "'first_send'" not in legal_body:
        problems.append("карточка участников не фиксирует согласие "
                        "legal_accept {first_send} - предупреждение о правах "
                        "не принято (LEG-3)")
    receive_body = _dart_body(card_text, "_wormholeReceive", "peers_card.dart")
    notice = re.search(
        r"_dialogNotice\s*=\s*([^;]*kPeerWormholeReceiveStarted[^;]*);",
        receive_body)
    if not notice or re.search(r"\$|\bcode\b", notice.group(1)):
        problems.append("карточка участников повторяет код передачи в сводке - "
                        "код уходит только телом запроса (§8)")
    if "res['error']" not in card_text:
        problems.append("карточка участников не читает отказ цели - refusal "
                        "выглядел бы успехом (§8)")

    # Ветки диалога по канону: две разные болезни поиска названы отдельно;
    # до ответа профиль назван чтением, а не молча; отказ чтения назван
    # канонной подписью в теле чтения (не в объявлении константы - там
    # имя есть всегда, и молча съеденный отказ не проходил бы сверку).
    overlay_body = _dart_body(card_text, "_openOverlay", "peers_card.dart")
    if "kPeerLoading" not in overlay_body:
        problems.append("карточка участников не называет чтение профиля до "
                        "ответа - пустой диалог выглядел бы профилем (§8)")
    load_body = _dart_body(card_text, "_loadProfile", "peers_card.dart")
    if "kPeerProfileError" not in load_body:
        problems.append("peers_card.dart: _loadProfile не называет отказ чтения "
                        "профиля подписью kPeerProfileError («Не удалось "
                        "прочитать профиль») - молчание прочиталось бы "
                        "профилем (§8)")
    results_body = _dart_body(card_text, "_searchResults", "peers_card.dart")
    for branch in ("kPeerFoundNoChannelPrefix", "kPeerNoAddresses"):
        if branch not in results_body:
            problems.append(f"карточка участников не называет ветку поиска "
                            f"{branch} - две болезни выглядели бы одинаково (§8)")
    if "_searched" not in card_text:
        problems.append("карточка участников не различает «не искали» и "
                        "«адресов нет» - молча пустый список (§8)")
    if "_busy ? null" not in card_text or "kPeerFindBusyButton" not in card_text:
        problems.append("карточка участников не гасит кнопку поиска во время "
                        "хода и не называет «Ищу…» (канон disabled)")
    if "kPeerDevicesEmpty" not in card_text:
        problems.append("карточка участников не называет пустой реестр устройств "
                        "подписью канона (§8)")
    # Секция каталогов (шаг 3) рисуется в диалоге и называет всё, что канон:
    # зеркала профиля, кнопку обновления, поиск и пустой список строк.
    if "_catalogSection" not in overlay_body:
        problems.append("карточка участников не рисует секцию каталогов в диалоге - "
                        "шаг 3 не виден человеку")
    catalog_section = _dart_body(card_text, "_catalogSection", "peers_card.dart")
    for needed in ("kPeerCatalogRefreshButton", "kPeerCatalogQueryPlaceholder",
                   "kPeerCatalogSearchButton", "kPeerCatalogEmptyRows",
                   "kPeerCatalogOriginsEmpty", "kPeerCatalogEntriesSuffix"):
        if needed not in catalog_section:
            problems.append(f"карточка участников не называет {needed} в секции "
                            "каталогов - канон catalogSectionHtml потерян (§8)")
    if "['catalogs']" not in catalog_section:
        problems.append("карточка участников не читает зеркала профиля (catalogs) - "
                        "origins канона не названы")
    if "_catalogBusy ? null" not in catalog_section:
        problems.append("карточка участников не гасит «Обновить каталоги» на время "
                        "хода (канон peerState.busy disabled)")
    catalog_row = _dart_body(card_text, "_catalogRow", "peers_card.dart")
    for needed in ("kPeerCatalogRestoreButton", "kPeerCatalogFriendButton",
                   "kPeerCatalogNotMine", "kPeerCatalogSyncedPrefix", "own_id"):
        if needed not in catalog_row:
            problems.append(f"карточка участников не называет {needed} в строке "
                            "зеркала - канон catalogRowsHtml потерян (§8)")

    # Секция wormhole (шаг 4): статус читается при открытии (канон
    # app.js:1859-1862), секция рисует все ветки канона - занято, не
    # установлен, установлен с двумя полями.
    if "_loadWormhole()" not in overlay_body:
        problems.append("карточка участников не читает wormhole_status при "
                        "открытии диалога (канон app.js:1859-1862)")
    if "_wormholeSection" not in overlay_body:
        problems.append("карточка участников не рисует секцию wormhole в диалоге "
                        "- шаг 4 не виден человеку")
    wh_section = _dart_body(card_text, "_wormholeSection", "peers_card.dart")
    for needed in ("kPeerWormholeLabel", "kPeerWormholeHint",
                   "kPeerWormholeInstalled", "kPeerWormholeNotInstalled",
                   "kPeerWormholeBusy", "kPeerWormholeSetupButton",
                   "kPeerWormholeSendButton", "kPeerWormholeReceiveButton",
                   "['installed']", "['busy']"):
        if needed not in wh_section:
            problems.append(f"карточка участников не называет {needed} в секции "
                            "wormhole - канон wormholeSectionHtml потерян (§8)")

    # §3.8: оверлей - выход; подтверждения - вход на «Отклонить»; отчёт - ОК.
    if "exitName: 'close'" not in card_text:
        problems.append("карточка участников не ведёт вход оверлея на «Закрыть» - "
                        "Enter принялся бы править доверие (§3.8)")
    if "exitName: 'decline'" not in card_text:
        problems.append("карточка участников не ведёт вход подтверждений на "
                        "«Отклонить» - Enter подтвердил бы сверку без человека (§3.8)")
    if "exitName: 'ok'" not in card_text:
        problems.append("карточка участников не ведёт вход отчёта диагностики на "
                        "выход (§3.8: диалог не-разрушительный)")
    if "liveRegion: true" not in card_text:
        problems.append("карточка участников не live-region - статус и сводки AT "
                        "не прочитает (канон data-peer-status и notice)")

    # Остатков нет (W3c шаг 4 построил последний - wormhole): карта капшонов
    # и список непостроенных целей обязаны быть пустыми, и эта пустота
    # сверяется. Вернувшийся остаток обязан назвать волну (§8), а построенная
    # цель не может числиться непостроенной.
    captions = _dart_map(card_text, "kPeerBlocksNotBuilt", "peers_card.dart")
    if captions:
        problems.append(f"peers_card.dart: капшоны остаточков {sorted(captions.keys())} "
                        "не пусты - wormhole построен (шаг 4); остаток обязан "
                        "называть волну (§8)")
    for key, caption in captions.items():
        if not re.search(r"волна W\d", caption):
            problems.append(f"peers_card.dart: капшон остаточка {key!r} не называет "
                            "волну: когда секция появится (§8)")
    named_not_built = dart_string_list(card_text, "kPeerNotBuiltTargets",
                                       "peers_card.dart")
    if tuple(named_not_built) != PEER_NOT_BUILT_TARGETS:
        problems.append(f"kPeerNotBuiltTargets {named_not_built} != "
                        f"{list(PEER_NOT_BUILT_TARGETS)} - список остаточков называет "
                        "не те цели (построенная числится непостроенной или новая "
                        "не названа)")
    for label in PEER_BLOCK_LABELS:
        if label not in peer_flat:
            problems.append(f"ui_src/app.js не содержит подпись секции {label!r} - "
                            "сверка остаточков потеряла источник канона")

    # Встройка и заглушки transient-виджетов.
    if "PeersCard" not in settings:
        problems.append("settings.dart не встраивает PeersCard - карточка "
                        "участников не видна (§8)")
    if "import 'peers_card.dart'" not in settings:
        problems.append("settings.dart не импортирует peers_card.dart - встройка "
                        "карточки участников потеряна")
    if "entry['key'] == '_peers'" not in settings:
        problems.append("settings.dart не ветвит виджет _peers - построенная "
                        "карточка не подключена к ключу схемы")
    declared = re.findall(r"const String (\w+) =\s*r?'[^']*", card_text)
    known = set(PEER_JS_TEXTS) | PEER_NON_TEXT_NAMES
    orphan = sorted(set(declared) - known)
    if orphan:
        problems.append(f"peers_card.dart: константы {orphan} не имеют пары в "
                        "таблицах сверки (строки app.js и index.html) - клиент "
                        "выдумал текст диалога (§8)")
    built = dart_string_list(settings, "kSettingsWidgetsBuilt", "settings.dart")
    stubs = dart_settings_widgets(settings)
    overlap = sorted(set(built) & set(stubs))
    if overlap:
        problems.append(f"settings.dart: виджеты {overlap} построены и имеют заглушку "
                        "одновременно - заглушка пряжет построенную карточку")
    if "_peers" in stubs:
        problems.append("settings.dart: заглушка участников осталась под "
                        "построенной карточкой - §8 не виден, а заглушка лжёт")
    return problems


# -- SAS-сверка (W3c, шаг 2) ------------------------------------------------

SAS_FILE = LIB / "sas_panel.dart"


def sas_problems(panel_text: str | None = None,
                 card_text: str | None = None) -> list[str]:
    """SAS-сверка (W3c шаг 2) сверена с каноном app/mesh/sas.py.

    Форматы и подписи; формы/цвета иконок (Flutter рисует по индексам, SVG
    ему недоступен без новой зависимости); проводка trust_sas_begin
    {addr, method} и trust_sas_confirm {pubkey} под правом mesh; отмена НЕ
    подтверждает устройство - решает человек.
    """
    from app.mesh import sas as sas_mod

    if panel_text is None:
        if not SAS_FILE.is_file():
            return ["sas_panel.dart не построен: SAS-сверка (W3c, шаг 2) "
                    "отсутствует - устройство нельзя было бы сверить"]
        panel_text = SAS_FILE.read_text(encoding="utf-8")
    if card_text is None:
        card_text = PEERS_FILE.read_text(encoding="utf-8")
    problems: list[str] = []

    methods = dart_string_list(panel_text, "kSasMethods", "sas_panel.dart")
    if tuple(methods) != tuple(sas_mod.METHODS):
        problems.append(f"sas_panel.dart: форматы {methods} != METHODS "
                        f"{list(sas_mod.METHODS)} - формат сверки разошёлся")
    labels = _dart_map(panel_text, "kSasMethodLabels", "sas_panel.dart")
    if labels != dict(sas_mod.METHOD_LABELS):
        problems.append(f"sas_panel.dart: подписи форматов {labels} != "
                        f"METHOD_LABELS {dict(sas_mod.METHOD_LABELS)}")
    shapes = dart_string_list(panel_text, "kSasIconShapes", "sas_panel.dart")
    if tuple(shapes) != tuple(sas_mod._ICON_SHAPES):
        problems.append(f"sas_panel.dart: формы иконок {shapes} != "
                        f"_ICON_SHAPES {list(sas_mod._ICON_SHAPES)} - "
                        "рисуется не та пиктограмма")
    colors_match = re.search(r"kSasIconColors\s*=\s*<int>\[(.*?)\]",
                             panel_text, flags=re.S)
    colors = re.findall(r"0xFF([0-9A-Fa-f]{6})",
                        colors_match.group(1) if colors_match else "")
    canon_colors = [value.lstrip("#").upper() for value in sas_mod._ICON_COLORS]
    if [value.upper() for value in colors] != canon_colors:
        problems.append(f"sas_panel.dart: цвета иконок {colors} != "
                        f"_ICON_COLORS {list(sas_mod._ICON_COLORS)} - цвет "
                        "перестал соответствовать индексу")
    if "i % 8" not in panel_text or "i ~/ 8" not in panel_text:
        problems.append("sas_panel.dart не раскладывает индекс на форму "
                        "(index % 8) и цвет (index ~/ 8) - канон sas.py")
    if "shown_indexes" not in panel_text:
        problems.append("sas_panel.dart не читает shown_indexes - иконки "
                        "рисовались бы без индексов (SVG Flutter не умеет без "
                        "новой зависимости)")
    client_src = (ROOT / "app" / "mesh" / "client.py").read_text(
        encoding="utf-8")
    if "shown_indexes" not in client_src:
        problems.append("app/mesh/client.py не отдаёт shown_indexes - "
                        "Flutter-панель осталась бы без индексов иконок")

    begin_body = _dart_body(card_text, "_sasBegin", "peers_card.dart")
    for needed in ("'trust_sas_begin'", "'addr'", "'method'"):
        if needed not in begin_body:
            problems.append(f"карточка участников не проводит {needed} в "
                            "trust_sas_begin - сверка не началась бы")
    confirm_body = _dart_body(card_text, "_sasConfirm", "peers_card.dart")
    for needed in ("'trust_sas_confirm'", "'pubkey'"):
        if needed not in confirm_body:
            problems.append(f"карточка участников не проводит {needed} в "
                            "trust_sas_confirm - подтверждение не дошло бы")
    cancel_body = _dart_body(card_text, "_sasCancel", "peers_card.dart")
    if "trust_sas_confirm" in cancel_body:
        problems.append("отмена SAS подтверждает устройство - решение "
                        "человека подменено самим клиентом")
    for target in ("trust_sas_begin", "trust_sas_confirm"):
        required = scopes.scope_for(target)
        if required != "mesh":
            problems.append(f"цель {target}: SCOPE_OF {required!r} != 'mesh' - "
                            "сверка правилась бы чужой рукой")
    if "onConfirm: _sasConfirm" not in card_text \
            or "onCancel: _sasCancel" not in card_text:
        problems.append("peers_card.dart не связала решения панели SAS с "
                        "своими обработчиками - кнопки были бы мёртвыми")
    if "kSasStartButton" not in card_text:
        problems.append("peers_card.dart не рисует кнопку SAS-сверки - шаг 2 "
                        "не виден человеку")

    js_text = JS.read_text(encoding="utf-8")
    for name in ("kSasCancelled", "kSasConfirmed", "kSasNoAddr"):
        needle = dart_text_constant(panel_text, name, "sas_panel.dart")
        if needle not in js_text:
            problems.append(f"sas_panel.dart: {name} ({needle!r}) нет в каноне "
                            "app.js - две оболочки говорят разное")
    return problems


# -- ячейки грида, панель выделения и bulk-цели (W2, шаг 4) -------------------------




BULK_TARGETS = ("bulk_download", "bulk_tags", "bulk_rating",
                "bulk_collection", "bulk_remove_rows", "save_fields")
BULK_API = ROOT / "app" / "api" / "bulk.py"


def bulk_selection_keys() -> set[str]:
    """Ключи общего помощника `_bulk_selection` (app/api/bulk.py:15-43).

    Группа - мультивыбор (`ids`) ИЛИ папка (`collection_id`): «Скачать всё» и
    операции панели папки шлют второй ключ, и он читается сервером, хотя тела
    целей app/gui.py его не называют.
    """
    block = _py_block(BULK_API.read_text(encoding="utf-8"), "_bulk_selection")
    keys = set(re.findall(r'request\.get\("([a-z_]+)"\)', block))
    if not keys:
        raise AssertionError("_bulk_selection не читает ключей - сверка "
                             "проводки потеряла источник формы группы")
    return keys


def _unescape(text: str) -> str:
    """Разворачивает `\n`/`\r`/`\t` в исходном тексте литерала: сверка
    сравнивает значение, что человек читает на экране, а не запись в файле
    (канон диалога удаления пишет `\n\n` в разметке, Dart - тот же перенос)."""
    for needle, value in (("\\n", "\n"), ("\\r", "\r"), ("\\t", "\t")):
        text = text.replace(needle, value)
    return text


def _strip_comments(text: str) -> str:
    """Код без комментариев, но со строковыми литералами целиком.

    Сверки «клиент не выдумывает текст» читают код, а не пояснения, где
    канонный отказ сервера назван цитатой (факт прогона стража: комментарий
    bulk_bar.dart:156 давал ложное «дублирует отказ»).

    Dart комментирует `//` до конца строки и `/* ... */` - блочные
    комментарии вкладываются друг в друга. Оба вида встречаются и ВНУТРИ
    строковых литералов (`'https://...'`, `'a /* b */ c'`), а прежний regex
    резал строку на первом `//` и не снимал блочные вовсе: сверка читала
    обрывок литерала или комментарий как код. Здесь строки (`'`, `"`,
    тройные, raw `r'...'`) переносятся как есть, экранирование учитывается;
    содержимое интерполяции `${...}` остаётся частью литерала - это данные
    сверки, и полноценный лексер Dart стражу не нужен (названное
    ограничение: кавычка вложенной строки внутри интерполяции закрыла бы
    внешний литерал раньше срока).
    """
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        char = text[i]
        pair = text[i:i + 2]
        if pair == "//":
            end = text.find("\n", i)
            i = n if end < 0 else end
            continue
        if pair == "/*":
            depth = 0
            while i < n:
                if text.startswith("/*", i):
                    depth += 1
                    i += 2
                elif text.startswith("*/", i):
                    depth -= 1
                    i += 2
                    if depth == 0:
                        break
                else:
                    i += 1
            continue
        if char in "'\"":
            # raw-литерал: кавычке предшествует r/R, и это не конец имени.
            raw = (i > 0 and text[i - 1] in "rR"
                   and (i < 2 or not (text[i - 2].isalnum()
                                      or text[i - 2] == "_")))
            quote = char
            closing = quote * 3 if text.startswith(quote * 3, i) else quote
            j = i + len(closing)
            while j < n:
                if not raw and text[j] == "\\":
                    j += 2
                    continue
                if text.startswith(closing, j):
                    j += len(closing)
                    break
                j += 1
            out.append(text[i:j])
            i = j
            continue
        out.append(char)
        i += 1
    return "".join(out)


def _dart_string_consts(text: str) -> dict[str, str]:
    """Имена `const String` файла -> значение целиком. Нужны, когда список или
    карта собраны из имён констант, а не из литералов (kToolbarBuilt и
    kToolbarScopes в bulk_bar.dart - факт прогона стража: прежний разбор
    литералов давал пустой список и цели канона казались «не названными»)."""
    out: dict[str, str] = {}
    for m in re.finditer(r"const String (\w+) =([\s\S]*?);", text):
        out[m.group(1)] = _unescape("".join(re.findall(r"'([^']*)'", m.group(2))))
    return out


def _dart_entry(text: str, token: str, consts: dict[str, str], source: str) -> str:
    """Элемент списка/карты: строковый литерал или имя `const String`."""
    literal = re.fullmatch(r"'([^']*)'", token)
    if literal:
        return _unescape(literal.group(1))
    if token in consts:
        return consts[token]
    raise AssertionError(f"{source}: элемент {token!r} не литерал и не const String - "
                         "значение не прочитать, сверка без источника")


def _dart_named_list(text: str, name: str, source: str) -> list[str]:
    match = re.search(rf"const List<String> {name} =\s*<String>\[(.*?)\];",
                      text, flags=re.S)
    if not match:
        raise AssertionError(f"в {source} нет {name} - список потерян, "
                             "сверка не имеет источника")
    consts = _dart_string_consts(text)
    return [_dart_entry(text, tok, consts, source)
            for tok in re.findall(r"'[^']*'|[A-Za-z_][A-Za-z0-9_]*",
                                  _strip_comments(match.group(1)))]


def _dart_joined_constant(text: str, name: str, source: str) -> str:
    """Значение `const String`, написанное соседними литералами (перенос для
    читаемости) - собранное целиком, иначе сверка видела бы огрызок."""
    match = re.search(rf"const String {name} =([\s\S]*?);", text)
    if not match:
        raise AssertionError(f"в {source} нет константы {name} - текст потерян")
    return _unescape("".join(re.findall(r"'([^']*)'", match.group(1))))


def _parse_literal(text: str, quote: int) -> tuple[str, int]:
    """Литерал, начинающийся на позиции `quote` (кавычка): содержимое с
    развёрнутыми `\n`/`\r`/`\t` и позиция закрывающей кавычки."""
    closing = text[quote]
    j = quote + 1
    buf: list[str] = []
    while j < len(text):
        ch = text[j]
        if ch == "\\":
            buf.append({"\\n": "\n", "\\r": "\r", "\\t": "\t"}.get(
                "\\" + text[j + 1], text[j + 1]))
            j += 2
            continue
        if ch == closing:
            break
        buf.append(ch)
        j += 1
    return "".join(buf), j


def _literal_containing(text: str, needle: str) -> tuple[int, str, int]:
    """Литерал, содержащий `needle`: (кавычка начала, содержимое, кавычка конца).
    Кавычки внутри разметки (`class="muted"`) не начало строки: читаем назад,
    пока литерал не окажется тем, что содержит needle (факт прогона стража:
    первая найденная кавычка давала 'muted' и цепочка обрывалась)."""
    i = text.find(needle)
    if i < 0:
        raise AssertionError(f"в ui_src/app.js не найден текст {needle!r} - "
                             "сверка потеряла источник подсказки")
    search = i
    while search >= 0:
        quote = max(text.rfind("'", 0, search), text.rfind('"', 0, search))
        if quote < 0:
            break
        content, j = _parse_literal(text, quote)
        # Настоящий литерал не пересекает перенос строки (JS так не пишет):
        # candidate, у которого содержимое со `\n`, - кавычка внутри разметки,
        # он не строка подсказки (факт прогона: такая пара кавычек обрывала
        # цепочку посреди фразы).
        if "\n" in text[quote + 1:j]:
            search = quote - 1
            continue
        if needle in text[quote + 1:j]:
            return quote, content, j
        search = quote - 1
    raise AssertionError(f"строковый литерал с {needle!r} не найден - "
                         "сверка потеряла источник подсказки")


def _js_concat_text(text: str, start: str, end: str) -> str:
    """Канонный текст из цепочки конкатенации литералов: литерал, содержащий
    `start`, и его соседи через `+` до литерала с `end`. разметка HTML
    вырезается, переносы разворачиваются - сравнивается значение, что человек
    читает на экране.

    Прежняя форма (склейка всех литералов окна между подстроками) давала
    огрызки с `+` и обрывки посреди фразы - kMarkHint читался пустым (факт
    прогона стража).
    """
    _quote, content, j = _literal_containing(text, start)
    parts: list[str] = [content]
    while end not in "".join(parts):
        k = j + 1
        while k < len(text) and (text[k].isspace() or text[k] == "+"):
            k += 1
        if k >= len(text) or text[k] not in "'\"":
            break  # цепочка обрывается на вызове (bulkLabel()) - конец дальше
        content, j = _parse_literal(text, k)
        if "\n" in text[k + 1:j]:
            break  # за k не строка подсказки, а разметка/код - цепочка обрывается
        parts.append(content)
    joined = re.sub(r"<[^>]*>", "", "".join(parts)).strip()
    if end not in joined:
        raise AssertionError(f"цепочка литералов от {start!r} не доходит до "
                             f"{end!r} - сверка текста потеряла источник")
    return joined


def js_all_list_cols(js_text: str | None = None) -> list[tuple[str, str, str, str, float, float]]:
    """Все колонки `LIST_COLS`: (key, label, gate, sortable, wide, narrow).

    Ширины - канонные px числа; для `title` канон пишет `minmax(180px, 1fr)` -
    берётся минимум px (остаток ширины), это тот вес, что переносится в flex.
    """
    text = js_text if js_text is not None else JS.read_text(encoding="utf-8")
    block = re.search(r"var LIST_COLS = \[(.*?)\];", text, flags=re.S)
    if not block:
        raise AssertionError("в ui_src/app.js нет блока LIST_COLS - "
                             "сверка колонок потеряла источник")
    cols = []
    for body in re.findall(r"\{([^{}]*?)\}", block.group(1), flags=re.S):
        key = re.search(r'key:\s*"([^"]+)"', body)
        label = re.search(r'label:\s*"([^"]*)"', body)
        widths = re.search(r"w:\s*\[([^\]]*)\]", body)
        if not key or not label or not widths:
            continue
        parts = re.findall(r'"([^"]*)"|([\d.]+)', widths.group(1))
        nums = []
        for quoted, bare in parts:
            source = quoted or bare
            px = re.search(r"(\d+)px", source)
            nums.append(float(px.group(1)) if px else float(source))
        if len(nums) != 2:
            raise AssertionError(f"колонка {key.group(1)}: w не пара wide/narrow - "
                                 "сверка весов потеряла источник")
        sortable = re.search(r'sortable:\s*"([a-z_]+)"', body)
        setting = re.search(r'setting:\s*"([a-z_]+)"', body)
        cols.append((key.group(1), label.group(1),
                     setting.group(1) if setting else "",
                     sortable.group(1) if sortable else "", nums[0], nums[1]))
    if not cols:
        raise AssertionError("LIST_COLS разобрался пустым - источник сверки пуст")
    return cols


def dart_row_cells(grid_text: str) -> list[tuple[str, str, str, float, float]]:
    match = re.search(
        r"const List<\(\{String key, String label, String gate, double wide, double narrow\}\)>\s*"
        r"kRowCells\s*=\s*<\(\{String key, String label, String gate, double wide, double narrow\}\)>\[(.*?)\];",
        grid_text, flags=re.S)
    if not match:
        raise AssertionError("в grid_cells.dart нет kRowCells - состав колонок "
                             "Flutter потерян")
    return [(key, label, gate, float(wide), float(narrow)) for key, label, gate, wide, narrow in
            re.findall(r"\(\s*key:\s*'([^']*)',\s*label:\s*'([^']*)',\s*gate:\s*'([^']*)',"
                       r"\s*wide:\s*([\d.]+),\s*narrow:\s*([\d.]+)\s*\)", match.group(1))]


def dart_cell_sort_keys(grid_text: str) -> dict[str, str]:
    match = re.search(
        r"const Map<String, String> kCellSortKeys = <String, String>\{(.*?)\};",
        grid_text, flags=re.S)
    if not match:
        raise AssertionError("в grid_cells.dart нет kCellSortKeys - ключи "
                             "сортировки колонок потеряны")
    return dict(re.findall(r"'([a-z_]+)':\s*'([a-z_]+)'", match.group(1)))


def grid_problems(grid_text: str | None = None, js_text: str | None = None,
                  html_text: str | None = None) -> list[str]:
    """Ячейки строки сверены с канонным составом колонок и их числами.

    Порядок, подписи, гейты и веса wide/narrow - из `LIST_COLS` (числа px
    перенесены как flex-весы - форма названа расхождением, но значения те же);
    ключи сортировки - канонные `sortable` и белый список ORDER_COLS;
    breakpoint узкого экрана - канонный `max-width: 900px`; единицы размера,
    плюрализация, aria-подписи чекбоксов и значки badges - те же строки канона.
    """
    grid = (grid_text if grid_text is not None
            else (LIB / "grid_cells.dart").read_text(encoding="utf-8"))
    js = js_text if js_text is not None else JS.read_text(encoding="utf-8")
    html = html_text if html_text is not None else HTML.read_text(encoding="utf-8")
    cols = js_all_list_cols(js)
    cells = dart_row_cells(grid)
    problems = []
    expected = [(key, label, gate, wide, narrow)
                for key, label, gate, _sortable, wide, narrow in cols]
    if cells != expected:
        problems.append(f"колонки ячеек Flutter {cells[:4]}... != LIST_COLS "
                        f"{expected[:4]}... (всего {len(expected)}): порядок, "
                        "подписи, гейты или веса wide/narrow расходятся - два "
                        "клиента рисуют разные гриды")
    schema_keys = {item["key"] for item in settings_schema.FIELDS}
    for key, _label, gate, _w, _n in cells:
        if gate and gate not in schema_keys:
            problems.append(f"колонка {key}: гейт {gate} не в схеме настроек - "
                            "колонка не скрывается по настройке")
    sort_map = {key: sortable for key, _l, _g, sortable, _w, _n in cols if sortable}
    cell_sorts = dart_cell_sort_keys(grid)
    if set(cell_sorts) != set(sort_map):
        problems.append(f"ключи сортировки ячеек {sorted(cell_sorts)} != sortable "
                        f"колонок {sorted(sort_map)} (колонка check не сортируется - "
                        "это названо в ассете): грид предлагает чужой порядок")
    wrong = sorted(f"{k}: {cell_sorts[k]} != {sort_map[k]}"
                   for k in set(cell_sorts) & set(sort_map) if cell_sorts[k] != sort_map[k])
    if wrong:
        problems.append(f"ключи ORDER_COLS ячеек расходятся с каноном: {wrong}")
    unknown = sorted(set(cell_sorts.values()) - set(repo_order_cols()))
    if unknown:
        problems.append(f"ячейки шлют ключи сортировки {unknown} вне белого "
                        "списка сервера ORDER_COLS - сервер молча держит default order")
    narrow_js = re.search(r"\(max-width:\s*(\d+)px\)", js)
    narrow_dart = re.search(r"const double kGridNarrowPx\s*=\s*(\d+)", grid)
    if not narrow_js or not narrow_dart:
        problems.append("breakpoint узкого экрана не найден в одном из источников "
                        "(ui_src/app.js: max-width, grid_cells: kGridNarrowPx)")
    elif narrow_js.group(1) != narrow_dart.group(1):
        problems.append(f"kGridNarrowPx {narrow_dart.group(1)} != канонный "
                        f"max-width {narrow_js.group(1)}px: узкий экран пересчитывает "
                        "весы на разной ширине")
    units_js = re.search(r"var units = \[([^\]]*)\]", js)
    if not units_js:
        problems.append("в ui_src/app.js нет единиц humanSize - сверка размера "
                        "потеряла источник")
    else:
        js_units = re.findall(r'"([^"]+)"', units_js.group(1))
        dart_units = _dart_named_list(grid, "kSizeUnits", "grid_cells.dart")
        if dart_units != js_units:
            problems.append(f"единицы размера Flutter {dart_units} != канон humanSize "
                            f"{js_units}: подписи байтов расходятся на один знак")
    for name, needle, source in (("kSelectRowAria", 'aria-label="Выбрать строку"', js),
                                 ("kSelectAllAria", 'aria-label="Выбрать всё"', html),
                                 ("kSelectAllTitle", 'title="Выбрать всё на странице"', html)):
        if needle not in source:
            problems.append(f"в источнике нет подписи {needle!r} - сверка чекбоксов "
                            "потеряла канон")
        if dart_text_constant(grid, name, "grid_cells.dart") not in source:
            problems.append(f"grid_cells.dart: {name} не повторает канонную подпись "
                            f"{needle!r} - чекбоксы двух клиентов называются разными словами")
    for glyph in ("★", "✓", "—"):
        if glyph not in js:
            problems.append(f"канонный значок/прочерк {glyph!r} не найден в ui_src/app.js")
        if glyph not in grid:
            problems.append(f"grid_cells.dart не рисует {glyph!r} - ячейки теряют "
                            "значки рейтинга/просмотрено и прочерк пустого")
    if "slice(0, 3)" not in js:
        problems.append("канонная колонка «Теги» не ограничена тремя тегами "
                        "(slice(0, 3)) - сверка потеряла источник")
    if "take(3)" not in grid:
        problems.append("grid_cells.dart не берёт первые три тега площадки (take(3))")
    return problems


def js_sel_bar_targets(html_text: str | None = None) -> list[tuple[str, str]]:
    """Цели панели `sel-bar` из ui_src/index.html: (подпись, право data-need)."""
    html = html_text if html_text is not None else HTML.read_text(encoding="utf-8")
    block = re.search(r'<div class="sel-bar"[\s\S]*?</div>', html)
    if not block:
        raise AssertionError("в ui_src/index.html нет sel-bar - панель выделения "
                             "потеряла источник")
    targets = []
    for m in re.finditer(r'<button[^>]*>([\s\S]*?)</button>', block.group(0)):
        open_tag = m.group(0)[:m.group(0).find(">") + 1]
        need = re.search(r'data-need="([a-z]+)"', open_tag)
        label = m.group(1).strip()
        if label:
            targets.append((label, need.group(1) if need else ""))
    if not targets:
        raise AssertionError("sel-bar разобрался без целей - источник сверки пуст")
    return targets


# Канонные цели `sel-bar`, которые канон скрывает до области коллекции
# (`hidden` у sel-collect-remove/rename/delete, index.html:182-185,199-200):
# их дом - панель папки `CollectionBar` (library_tree.dart), а не полоса
# выделения. Подпись канона -> (файл, константа подписи).
SEL_BAR_COLLECTION_TARGETS: dict[str, tuple[str, str]] = {
    "Убрать из папки": ("library_tree.dart", "kCollectionRemoveLabel"),
    "Переименовать…": ("library_tree.dart", "kCollectionRenameLabel"),
    "Удалить папку": ("library_tree.dart", "kCollectionDeleteLabel"),
}

# Те же подписи, прочитанные окном через словарь (_L10n): страж ищет и
# локализованную форму, иначе перевод выглядел бы потерянной кнопкой.
SEL_BAR_COLLECTION_LOCAL: dict[str, str] = {
    "kCollectionRemoveLabel": "_L10n.libraryTreeCollectionRemoveLabel",
    "kCollectionRenameLabel": "_L10n.libraryTreeCollectionRenameLabel",
    "kCollectionDeleteLabel": "_L10n.libraryTreeCollectionDeleteLabel",
}


def toolbar_problems(bulk_text: str | None = None, html_text: str | None = None,
                     tree_text: str | None = None) -> list[str]:
    """Построенные цели панели сверены с канонным рядом `sel-bar`.

    Порядок построенных - тот же DOM (без пропущенных); право цели - тот же
    `data-need` (для «Операции…» права смешиваются внутри диалога и полоса её
    не гасит - канонный комментарий index.html); каждая не построенная цель
    обязана быть названа с волной, иначе полоса выглядит полной молча.
    Папочные цели канона живут в нижней панели действий (`LibraryActionBar`):
    страж находит их подпись и встройку там, а не только отсутствие в полосе.
    """
    bulk = (bulk_text if bulk_text is not None
            else (LIB / "bulk_bar.dart").read_text(encoding="utf-8"))
    tree = (tree_text if tree_text is not None
            else (LIB / "library_tree.dart").read_text(encoding="utf-8"))
    targets = js_sel_bar_targets(html_text)
    canon_labels = [label for label, _need in targets]
    need_map = dict(targets)
    built = _dart_named_list(bulk, "kToolbarBuilt", "bulk_bar.dart")
    scopes_map = _dart_map(bulk, "kToolbarScopes", "bulk_bar.dart")
    not_built = _dart_map(bulk, "kToolbarTargetsNotBuilt", "bulk_bar.dart")
    problems = []
    if built != [label for label in canon_labels if label in built]:
        problems.append(f"порядок построенных целей {built} != канонный sel-bar "
                        f"{canon_labels} без пропущенных: первичная и ряд целей "
                        "переставлены")
    unknown = sorted(set(built) - set(canon_labels))
    if unknown:
        problems.append(f"панель шлёт цели {unknown}, которых нет в каноне sel-bar")
    # Папочные цели: подпись обязана быть в LibraryActionBar, а не только в
    # комментарии. NotBuilt с волной - законная альтернатива.
    collection_bar = re.search(r"\nclass LibraryActionBar\b[\s\S]*?\n}\n", tree)
    home_built: set[str] = set()
    for label, (file_name, const_name) in SEL_BAR_COLLECTION_TARGETS.items():
        if label not in canon_labels:
            problems.append(f"домашняя цель {label!r} не найдена в каноне sel-bar - "
                            "карта целей устарела")
            continue
        if label in not_built:
            continue
        found = dart_text_constant(tree, const_name, file_name)
        if found != label:
            problems.append(f"цель канона {label!r} не построена и не названа: "
                            f"{file_name} {const_name} = {found!r} - полоса "
                            "выглядит полной, а кнопки отсутствуют молча")
            continue
        local_name = SEL_BAR_COLLECTION_LOCAL.get(const_name, '')
        if collection_bar is None or (
                const_name not in collection_bar.group(0)
                and (not local_name or local_name not in collection_bar.group(0))):
            problems.append(f"цель {label!r}: {const_name} объявлена, но "
                            "CollectionBar её не строит - панель папки выглядит "
                            "полной молча")
            continue
        home_built.add(label)
    if home_built:
        declared_scope = dart_text_constant(tree, "kCollectionScope", "library_tree.dart")
        for need in sorted({need_map.get(label, "") for label in home_built} - {""}):
            if declared_scope != need:
                problems.append(f"панель папки подписывает право {declared_scope!r}, "
                                f"канон требует {need!r} для целей "
                                f"{sorted(home_built)} - кнопка пройдёт с отказом, "
                                "который клиент не предсказал")
    unnamed = sorted(set(canon_labels) - set(built) - set(not_built) - home_built)
    if unnamed:
        problems.append(f"цели канона {unnamed} не построены и не названы: полоса "
                        "выглядит полной, а кнопки отсутствуют молча")
    extra = sorted(set(not_built) - set(canon_labels))
    if extra:
        problems.append(f"kToolbarTargetsNotBuilt держит подписи вне канона: {extra}")
    for label, text in not_built.items():
        if not re.search(r"волна W\d", text):
            problems.append(f"цель {label} не называет волну: человек не знает, "
                            "когда она появится")
    for label in built:
        got = scopes_map.get(label, "")
        required = need_map.get(label, "")
        if got != required:
            problems.append(f"цель {label}: Flutter подписывает право {got!r}, "
                            f"канон требует {required!r} (data-need) - кнопка "
                            "пройдёт с отказом, который клиент не предсказал")
        if got and got not in set(scopes.SCOPES):
            problems.append(f"цель {label}: скоуп {got} не существует в "
                            "app/http/scopes.py SCOPES")
    return problems


def bulk_texts_problems(bulk_text: str | None = None, js_text: str | None = None,
                        html_text: str | None = None) -> list[str]:
    """Тексты панели, диалогов и сводок - те же строки канона (app.js и
    index.html): клиент не выдумывает слова для состояний и ответов."""
    bulk = (bulk_text if bulk_text is not None
            else (LIB / "bulk_bar.dart").read_text(encoding="utf-8"))
    js = js_text if js_text is not None else JS.read_text(encoding="utf-8")
    html = html_text if html_text is not None else HTML.read_text(encoding="utf-8")
    hay = js + "\n" + html
    problems = []
    pairs = (
        ("kSelCountPrefix", "Выбрано: "), ("kToolbarAria", "Действия над выбранными"),
        ("kCollectLabel", "В коллекцию…"),
        ("kStorageLabel", "Хранилище:"), ("kTagsAddLabel", "Теги добавить"),
        ("kTagsRemoveLabel", "Теги убрать"), ("kRatingLabel", "Рейтинг"),
        ("kFolderLabel", "Папка"), ("kTagsLabel", "Теги"), ("kNotesLabel", "Заметка"),
        ("kWatchedLabel", "просмотрено"),
        ("kTagsAddPlaceholder", "через запятую, несколько"),
        ("kTagsRemovePlaceholder", "теги, которые надо снять"),
        ("kTagsPlaceholder", "через запятую"), ("kResetLabel", "сбросить"),
        ("kUnmarkLabel", "снять отметку"), ("kCancelLabel", "Отмена"),
        ("kCloseLabel", "Закрыть"), ("kApplyLabel", "Применить"),
        ("kRemoveConfirmTitle", "Убрать строки из индекса"),
        ("kRemoveConfirmCheck", "Я понимаю и подтверждаю"),
        ("kAcceptLabel", "Принять"), ("kDeclineLabel", "Отклонить"),
        ("kDeleteCancelled", "Удаление отменено"),
        ("kNothingFilled", "Ничего не заполнено"),
        ("kNoStorageText", "Не выбрано хранилище - добавьте папку в настройках"),
        ("kNoSelectionText", "Сначала выберите строки или откройте папку"),
        ("kNoFoldersOption", "папок пока нет"),
        ("kQueuedPrefix", "В очередь: "), ("kSkipPrefix", " · пропущено: "),
        ("kGonePrefix", " · строк в индексе нет: "), ("kSummaryJoin", " · "),
        ("kTagsLine", "Теги: "), ("kRatingLine", "Рейтинг "),
        ("kMarkedPrefix", "Помечено строк: "), ("kCollectAddPrefix", "В папку «"),
        ("kCollectRemovePrefix", "Из папки «"), ("kCollectSuffix", "»: "),
        ("kFromPrefix", " из "), ("kRemoveSuccessPrefix", "Убраны строки из индекса: "),
        ("kFilesKeptNote", " (файлы на диске не тронуты)"),
        ("kFolderTargetPrefix", "папка «"), ("kFolderTargetSuffix", "»"),
    )
    for name, needle in pairs:
        if needle not in hay:
            problems.append(f"канон не содержит текст {needle!r} - сверка потеряла "
                            "источник (app.js/index.html)")
        if dart_text_constant(bulk, name, "bulk_bar.dart") != needle:
            problems.append(f"bulk_bar.dart: {name} != канон {needle!r} - два "
                            "клиента называют одно состояние разными словами")
    # Подсказки диалогов: канон - цепочка конкатенации литералов разметки.
    for name, start, end in (("kMarkHint", "Пустые поля не меняются",
                             "в строке поиска."),
                             ("kBulkHint", "Теги - ваши локальные метки",
                              "подтверждения диалога."),
                             ("kRemoveConfirmTail", ") уйдут из индекса",
                              "переиндексацией папок.")):
        joined = _js_concat_text(js, start, end)
        got = _dart_joined_constant(bulk, name, "bulk_bar.dart")
        if got != joined:
            problems.append(f"bulk_bar.dart: {name} != канонный текст подсказки "
                            f"(сверка по склейке литералов app.js): {got[:60]}... "
                            f"vs {joined[:60]}...")
    head_tail = dart_text_constant(bulk, "kRemoveConfirmHead", "bulk_bar.dart")
    if head_tail not in js:
        problems.append(f"начало разрушительного текста {head_tail!r} не найдено "
                        "в каноне - диалог, называющий N, потерял источник")
    # Плюрализация и заголовки диалогов группы: счёт строк и титул панели
    # живут в bulk_bar.dart (сводка и диалоги), поэтому сверка здесь, а не
    # в grid_problems - иначе страж искал бы список не в том файле (факт
    # прогона: kRowPlural в grid_cells.dart не найден).
    plural_js = re.search(r'\["строка", "строки", "строк"\]', js)
    if not plural_js:
        problems.append("канонная плюрализация строк не найдена в ui_src/app.js - "
                        "сводки группы потеряли источник")
    elif _dart_named_list(bulk, "kRowPlural", "bulk_bar.dart") != ["строка", "строки", "строк"]:
        problems.append("kRowPlural в bulk_bar.dart != канонная плюрализация plural "
                        "(app.js:1476,1554): сводка считает строки по другому правилу")
    for prefix_name, prefix, js_needle in (("kMarkPrefix", "Пометить: ", '"Пометить: "'),
                                           ("kBulkPrefix", "Операции: ", '"Операции: "')):
        if js_needle not in js:
            problems.append(f"в ui_src/app.js нет заголовка {js_needle} - диалог "
                            "группы потерял источник")
        if dart_text_constant(bulk, prefix_name, "bulk_bar.dart") != prefix:
            problems.append(f"подпись заголовка {prefix_name} != канон {prefix!r} - "
                            "диалог двух клиентов назван разными словами")
    if '" строку"' not in js or '" строк"' not in js:
        problems.append("канонная singular-форма заголовка пометок не найдена в "
                        "app.js:1376 - сверка потеряла источник")
    if "' строку'" not in bulk or "' строк'" not in bulk:
        problems.append("markTitleFor не повторяет singular-форму канона «1 строку» - "
                        "титул диалога на одну строку расходится с браузером")
    return problems


def payload_problems(bulk_text: str | None = None, library_text: str | None = None) -> list[str]:
    """Проводки массовых целей: ключи запроса - те же, что читает сервер, и
    право подписывается до вызова. whitelist пометок - из repo.save_fields;
    отказ бэка (без confirm, adult_confirm) не дублируется текстом клиента,
    а приходит из ответа; после adult-отказа повтор не отправляется."""
    bulk = (bulk_text if bulk_text is not None
            else (LIB / "bulk_bar.dart").read_text(encoding="utf-8"))
    lib = (library_text if library_text is not None
           else (LIB / "library_view.dart").read_text(encoding="utf-8"))
    gui = GUI.read_text(encoding="utf-8")
    repo_src = REPO.read_text(encoding="utf-8")
    js = JS.read_text(encoding="utf-8")
    combined = bulk + "\n" + lib
    problems = []
    for target in BULK_TARGETS:
        # Ключи собираются из окна вокруг вызова: payload может быть объявлен
        # строкой выше (bulk_collection в bulk_bar.dart), а прежний разбор
        # inline-литерала `<String, Object?>{...}` не работал - `?` в дженерике
        # regex читал как квантификатор, и ни одна цель не находилась (факт
        # прогона стража).
        hits = list(re.finditer(rf"'{target}'", combined))
        if not hits:
            problems.append(f"цель {target} не вызывается из production Dart - "
                            "панель не имеет пути к ней")
            continue
        keys: set[str] = set()
        for hit in hits:
            window = combined[max(0, hit.start() - 320): hit.start() + 320]
            keys |= set(re.findall(r"'([a-z_]+)':", window))
        server = _gui_keys(target, gui) | {"ids"} | bulk_selection_keys()
        extra = sorted(keys - server)
        if extra:
            problems.append(f"{target}: проводка шлёт ключи {extra}, которых сервер "
                            "не читает (app/gui.py request.get) - ключ выдуман")
        if target == "bulk_remove_rows" and "confirm" not in keys:
            problems.append("bulk_remove_rows отправляется без confirm:true - "
                            "разрушительная цель уйдёт без галки человека (app/gui.py:931)")
        if target == "bulk_collection" and "collection_id" not in combined:
            problems.append("bulk_collection не передаёт collection_id - папочная "
                            "цель уйдёт без папки всегда (runCollect app.js:1669-1671)")
    dart_code = _strip_comments(combined)
    for refused in ("Нужно явное подтверждение удаления",
                    "Группа содержит строки взрослой площадки"):
        if refused in gui and refused in dart_code:
            problems.append(f"production Dart дублирует серверный отказ {refused!r} - "
                            "текст приходит из ответа, клиент его не выдумывает")
    if "'adult_confirm'" not in bulk:
        problems.append("bulk_bar.dart не читает adult_confirm из отказа - "
                        "гейт 18+ пройдёт как успех (app/gui.py: _bulk_adult)")
    if '"adult_confirm": True' not in gui:
        problems.append("app/gui.py не возвращает adult_confirm - сверка гейта "
                        "потеряла источник")
    if "res.adult_confirm" not in js:
        problems.append("ui_src/app.js не читает adult_confirm - канон потерял "
                        "источник спрашивания 18+")
    if not re.search(r"'adult_confirm'\]\s*==\s*true[\s\S]{0,240}return null", bulk):
        problems.append("bulk_bar.dart после adult_confirm повторяет цель - "
                        "спрашивания «мне есть 18» не построено (волна W3)")
    gate_note = _dart_joined_constant(bulk, "kAdultGateNotBuilt", "bulk_bar.dart")
    if "не построен" not in gate_note or not re.search(r"волна W\d", gate_note):
        problems.append("kAdultGateNotBuilt не называет причину и волну - отказ "
                        "выглядит случайным")
    # Текст отказа живёт в bulk_bar.dart (там же, где сводка панели), а
    # потребляется library_view.dart: страж читает константу из источника и
    # сверяет, что экран её действительно показывает (факт прогона: поиск по
    # library_view.dart не находил константу).
    jump_note = _dart_joined_constant(bulk, "kNoSettingsJump", "bulk_bar.dart")
    if "kNoSettingsJump" not in lib:
        problems.append("library_view.dart не показывает kNoSettingsJump - отказ без "
                        "хранилища не называет переход на настройки")
    if "switchTab(\"settings\")" not in js:
        problems.append("канонный переход на настройки после отказа без хранилища "
                        "не найден в app.js - сверка потеряла источник")
    # Вкладка «Настройки» построена: подпись обязана назвать её (переадресации
    # из библиотеки ещё нет - LibraryHome не получает перехода), а не волну.
    if "Настройки" not in jump_note:
        problems.append("kNoSettingsJump не называет вкладку «Настройки» - "
                        "человек не знает, куда идти за хранилищем")
    whitelist = set(re.findall(r'if "([a-z_]+)" in fields', repo_src))
    marks = _dart_named_list(bulk, "kMarkFieldKeys", "bulk_bar.dart")
    if sorted(marks) != sorted(whitelist):
        problems.append(f"ключи пометок Flutter {sorted(marks)} != whitelist "
                        f"repo.save_fields {sorted(whitelist)} - запись трогает поле, "
                        "которое сервер не принимает из окна")
    writes = set(re.findall(r"fields\['([a-z_]+)'\]", bulk))
    invented = sorted(writes - whitelist)
    if invented:
        problems.append(f"диалог пометок пишет поля {invented} вне whitelist - "
                        "статус или метаданные площадки недопустимы из окна")
    folder_keys = set(re.findall(r"folder\['([a-z_]+)'\]", bulk))
    col_block = re.search(r"def collection_list([\s\S]*?)\"\"\"([\s\S]*?)\"\"\"([\s\S]*?)return",
                          repo_src)
    aliases = (set(re.findall(r"c\.([a-z_]+)", repo_src[repo_src.find("def collection_list"):
                                            repo_src.find("def collection_list") + 600]))
               | {"total"})
    bad = sorted(folder_keys - aliases)
    if bad:
        problems.append(f"папки читаются с ключами {bad}, которых нет в SELECT "
                        "repo.collection_list - подпись папки выдумана")
    if "'collections_list'" not in bulk:
        problems.append("bulk_bar.dart не читает collections_list - папки диалога "
                        "не имеют пути к списку")
    if '"collections"' not in gui:
        problems.append("app/gui.py collections_list не возвращает collections - "
                        "сверка списка папок потеряла источник")
    for target in BULK_TARGETS + ("collections_list",):
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP (SCOPE_OF её "
                            "нет) - клиент шлёт цель, которой нет")
            continue
        pattern = (rf"'{target}'[\s\S]{{0,240}}'{required}'"
                   rf"|'{required}'[\s\S]{{0,320}}'{target}'")
        if not re.search(pattern, combined):
            problems.append(f"цель {target}: право {required} не подписано рядом с "
                            "вызовом - отказ 403 придёт молча (тот же applyAccess "
                            "канона требует права до действия)")
    return problems


def js_tile_sizes(js_src: str) -> dict[str, tuple[int, int, int]]:
    """Размерный ряд канона `TILE` (ui_src/app.js:28-32): w, row, gap px."""
    block = re.search(r"var TILE = \{([\s\S]*?)\};", js_src)
    if not block:
        raise AssertionError("в ui_src/app.js нет блока TILE - сверка плиток "
                             "потеряла источник")
    out = {name: (int(w), int(row), int(gap)) for name, w, row, gap in
           re.findall(r"([a-z]+):\s*\{\s*w:\s*(\d+),\s*row:\s*(\d+),\s*gap:\s*(\d+)\s*\}",
                      block.group(1))}
    if not out:
        raise AssertionError("TILE пустой - сверка плиток потеряла источник")
    return out


def dart_tile_sizes(tiles_src: str) -> dict[str, tuple[float, float, float]]:
    """Размерный ряд Flutter `kTileSizes` (tiles.dart) тем же разбором."""
    out = {name: (float(w), float(row), float(gap)) for name, w, row, gap in
           re.findall(r"'([a-z]+)':\s*\(w:\s*([\d.]+),\s*row:\s*([\d.]+),\s*gap:\s*([\d.]+)\)",
                      tiles_src)}
    if not out:
        raise AssertionError("в tiles.dart нет kTileSizes с числами канона - "
                             "размерный ряд написан на глаз")
    return out


def _js_int(js_src: str, name: str) -> int:
    m = re.search(rf"var {name} = (\d+);", js_src)
    if not m:
        raise AssertionError(f"в ui_src/app.js нет {name} - сверка потеряла источник")
    return int(m.group(1))


def _dart_int(tiles_src: str, name: str) -> int | None:
    m = re.search(rf"const int {name} = (\d+);", tiles_src)
    return int(m.group(1)) if m else None


def css_tile_rule(css_src: str, rule: str) -> str:
    block = re.search(rf"\.{rule} \{{([\s\S]*?)\}}", css_src)
    if not block:
        raise AssertionError(f"в ui_src/app.css нет .{rule} - сверка потеряла источник")
    return block.group(1)


def html_toggle_labels(html_src: str, group_id: str) -> list[str]:
    """aria-label ряда переключателей канона (ui_src/index.html:109-124):
    первой - подпись группы `role="group"`, далее - подписи целей по порядку."""
    block = re.search(rf'id="{group_id}"[\s\S]*?</span>', html_src)
    if not block:
        raise AssertionError(f"в ui_src/index.html нет ряда id={group_id} - "
                             "сверка потеряла источник подписей")
    return re.findall(r'aria-label="([^"]+)"', block.group(0))


def tiles_problems(tiles_text: str | None = None,
                   library_text: str | None = None) -> list[str]:
    """Плитки и вид библиотеки (W2, шаг 4б) против канона и бэка.

    Числа `TILE`, лимиты обложек (`THUMB_BATCH`/`THUMB_CACHE_MAX` и
    `THUMB_BATCH_LIMIT` бэка), коалесинг 120 мс, формула `tileCols`, 44 px
    play-кнопки и 16/9 обложки, подписи `tileHtml` и ряда
    `view-toggle`/`size-toggle`, ключи и `choices` `view_mode`/`tile_size`
    со схемы, проводка `get_thumbs` (ключ `ids`, ответ `thumbs`, право `read`
    из scopes, `has_thumb` из repo.py, LRU-кэш, снятие ids из очереди до
    вызова), типы `THUMB_MIME`, скрытие шапки/размера по `applyViewState`,
    guard `save_setting` «только при изменении» и тексты отказов бэка,
    которые клиент не дублирует.
    """
    tiles = (tiles_text if tiles_text is not None
             else (LIB / "tiles.dart").read_text(encoding="utf-8"))
    lib = (library_text if library_text is not None
           else (LIB / "library_view.dart").read_text(encoding="utf-8"))
    js = JS.read_text(encoding="utf-8")
    css = CSS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    gui = GUI.read_text(encoding="utf-8")
    repo_src = REPO.read_text(encoding="utf-8")
    combined = tiles + "\n" + lib
    problems: list[str] = []

    # -- размерный ряд и лимиты обложек --------------------------------------
    js_sizes = js_tile_sizes(js)
    dart_sizes = dart_tile_sizes(tiles)
    if sorted(js_sizes) != sorted(dart_sizes):
        problems.append(f"kTileSizes Flutter {sorted(dart_sizes)} != канон TILE "
                        f"{sorted(js_sizes)} - размерный ряд не совпадает по составу")
    for name, expected in js_sizes.items():
        got = dart_sizes.get(name)
        if got is not None and tuple(float(v) for v in expected) != got:
            problems.append(f"TILE {name}: Flutter {got} != канон app.js {expected} "
                            "- ширина/ряд/зазор плитки написаны на глаз")
    batch_js = _js_int(js, "THUMB_BATCH")
    cache_js = _js_int(js, "THUMB_CACHE_MAX")
    batch_dart = _dart_int(tiles, "kThumbBatchMax")
    cache_dart = _dart_int(tiles, "kThumbCacheMax")
    gui_batch = re.search(r"THUMB_BATCH_LIMIT = (\d+)", gui)
    if batch_dart is None or batch_dart != batch_js:
        problems.append(f"kThumbBatchMax = {batch_dart} != THUMB_BATCH канона "
                        f"{batch_js} (app.js:34) - батч обложек не канонный")
    if gui_batch is None or (batch_dart is not None and batch_dart != int(gui_batch.group(1))):
        problems.append(f"kThumbBatchMax = {batch_dart} != THUMB_BATCH_LIMIT бэка "
                        f"{gui_batch.group(1) if gui_batch else '?'} (app/gui.py:70) - "
                        "клиент шлёт id больше, чем сервер принимает")
    if cache_dart is None or cache_dart != cache_js:
        problems.append(f"kThumbCacheMax = {cache_dart} != THUMB_CACHE_MAX канона "
                        f"{cache_js} (app.js:33) - кэш обложек не канонный")
    debounce_js = re.search(r"function scheduleThumbLoad\([\s\S]*?\}, (\d+)\);", js)
    if not debounce_js:
        raise AssertionError("в app.js нет setTimeout в scheduleThumbLoad - "
                             "сверка коалесинга потеряла источник")
    debounce_dart = _dart_int(tiles, "kThumbDebounceMs")
    if debounce_dart is None or debounce_dart != int(debounce_js.group(1)):
        problems.append(f"kThumbDebounceMs = {debounce_dart} != коалесинг канона "
                        f"{debounce_js.group(1)} мс (app.js:3041) - плитки одного "
                        "кадре спрашивают обложки не одним батчем")

    # -- геометрия плитки из CSS -----------------------------------------------
    play_block = css_tile_rule(css, "tile-play")
    play_px = set(re.findall(r"(?:width|height): (\d+)px", play_block))
    if len(play_px) != 1:
        raise AssertionError(f".tile-play держит размеры {sorted(play_px)} - "
                             "сверка play-кнопки потеряла однозначный источник")
    play_dart = re.search(r"const double kTilePlayPx = (\d+);", tiles)
    if play_dart is None or int(play_dart.group(1)) != int(next(iter(play_px))):
        problems.append(f"kTilePlayPx = {play_dart.group(1) if play_dart else '?'} != "
                        f".tile-play {next(iter(play_px))} px (app.css:690-691) - "
                        "play-кнопка не канонного размера")
    thumb_block = css_tile_rule(css, "tile-thumb")
    aspect_js = re.search(r"aspect-ratio: (\d+) / (\d+)", thumb_block)
    if not aspect_js:
        raise AssertionError(".tile-thumb не объявляет aspect-ratio - сверка "
                             "обложки потеряла источник")
    aspect_dart = re.search(r"aspectRatio: (\d+) / (\d+)", tiles)
    if not aspect_dart or (aspect_dart.group(1), aspect_dart.group(2)) != (
            aspect_js.group(1), aspect_js.group(2)):
        dart_pair = (f"{aspect_dart.group(1)}/{aspect_dart.group(2)}"
                     if aspect_dart else "не объявлен")
        problems.append(f"обложка Flutter aspectRatio {dart_pair} != "
                        f"канон .tile-thumb {aspect_js.group(1)}/{aspect_js.group(2)} "
                        "(app.css:673) - форма превью не канонная")
    cols_js = re.search(r'clientWidth - (\d+)', js)
    cols_dart = re.search(r"width - (\d+) \+ cfg\.gap\) / \(cfg\.w \+ cfg\.gap", tiles)
    if not cols_js or int(cols_js.group(1)) != 2:
        raise AssertionError("tileCols канона не читает ширину с минусом рамки - "
                             "сверка формулы потеряла источник")
    if not cols_dart or int(cols_dart.group(1)) != int(cols_js.group(1)):
        problems.append("tileColsFor Flutter не повторяет формулу канона "
                        "(width - 2 + gap)/(w + gap) - число колонок решается не "
                        "шириной контейнера (app.js:2967-2972)")
    if "Math.max(1, Math.floor((width + cfg.gap) / (cfg.w + cfg.gap))" not in js:
        raise AssertionError("формула tileCols в app.js не найдена - источник потерен")
    if "cols < 1 ? 1 : cols" not in tiles:
        problems.append("tileColsFor не держит минимум 1 колонку - узкий экран "
                        "даёт ноль (канон Math.max(1, ...) app.js:2971)")
    if "cfg.w / cfg.row" not in lib:
        problems.append("_buildTiles не задаёт высоту ряда канонным cfg.row "
                        "(aspect w/row) - виртуализация канона считает по row "
                        "(app.css:642-646, paintGrid cfg.row)")

    # -- подписи плитки и ряда вида --------------------------------------------
    consts = _dart_string_consts(tiles)
    tile_start = js.find("function tileHtml")
    if tile_start < 0:
        raise AssertionError("в app.js нет tileHtml - сверка подписей плитки "
                             "потеряла источник")
    tile_block = js[tile_start:tile_start + 1200]
    for name, needle in (("kNoThumbLabel", "нет обложки"),
                         ("kTileCheckAria", "Выбрать плитку"),
                         ("kTilePlayAria", "Открыть в плеере")):
        if needle not in tile_block:
            raise AssertionError(f"подпись {needle!r} не в tileHtml - источник потерен")
        got = consts.get(name)
        if got is None:
            problems.append(f"tiles.dart не объявляет {name} - подпись канона "
                            f"{needle!r} не перенесена")
        elif got != needle:
            problems.append(f"подпись {name} = {got!r} != канон tileHtml {needle!r} "
                            "- клиент выдумывает слово")
    if "нет обложки" not in js:
        raise AssertionError("заглушка noThumbNode не найдена в app.js - источник потерен")
    view_labels = html_toggle_labels(html, "view-toggle")
    size_labels = html_toggle_labels(html, "size-toggle")
    expected_view = [consts.get("kViewToggleAria"), consts.get("kViewListLabel"),
                     consts.get("kViewGridLabel")]
    expected_size = [consts.get("kSizeToggleAria"), consts.get("kSizeSmallLabel"),
                     consts.get("kSizeMediumLabel"), consts.get("kSizeLargeLabel")]
    for labels, expected, gid in ((view_labels, expected_view, "view-toggle"),
                                  (size_labels, expected_size, "size-toggle")):
        if len(expected) != len(labels) or any(
                got is None or got != want for got, want in zip(expected, labels)):
            problems.append(f"подписи ряда {gid} Flutter {expected} != канон "
                            f"index.html {labels} - группа или цель названа не тем текстом")

    # -- настройки вида и размера ------------------------------------------------
    fields = {item["key"]: item for item in settings_schema.FIELDS}
    choice_ids = {item["key"]: {c[0] for c in item.get("choices") or []}
                  for item in settings_schema.FIELDS}
    for key in ("view_mode", "tile_size"):
        if key not in fields:
            problems.append(f"ключ {key} не в схеме настроек - save_setting "
                            "пишется настройке, которой нет")
    dart_values = set(re.findall(r"ButtonSegment<String>\(value: '([a-z]+)'", tiles))
    canon_values = choice_ids.get("view_mode", set()) | choice_ids.get("tile_size", set())
    if dart_values != canon_values:
        problems.append(f"значения ряда вида Flutter {sorted(dart_values)} != choices "
                        f"схемы {sorted(canon_values)} - выдуманный или потерянный variant")
    for key, default, declaration in (("view_mode", "list", "String _viewMode = 'list';"),
                                      ("tile_size", "medium", "String _tileSize = 'medium';")):
        item = fields.get(key)
        if item is not None and item.get("default") != default:
            problems.append(f"дефолт {key} в схеме {item.get('default')!r} != Flutter "
                            f"{default!r} - два клиента стартуют с разным видом")
        if declaration not in lib:
            problems.append(f"{declaration!r} не в library_view.dart - дефолт {key} "
                            "не объявлен как в схеме")
    if "_persistSetting('view_mode'" not in lib or "_persistSetting('tile_size'" not in lib:
        problems.append("library_view.dart не пишет через _persistSetting ключи "
                        "view_mode/tile_size - выбор вида не переживёт перезапуск "
                        "(saveSetting канона app.js:7210-7223)")
    if 'if (state.viewMode !== "list") saveSetting("view_mode", "list")' not in js \
            or 'if (state.viewMode !== "grid") saveSetting("view_mode", "grid")' not in js:
        raise AssertionError("guard записи вида в каноне не найден - источник потерен")
    if "if (value == _viewMode) return;" not in lib or "size == _tileSize" not in lib:
        problems.append("переключение вида/размера пишет save_setting даже без "
                        "изменения - канон app.js:7210-7223 пишет только при разнице")
    if '$("grid-head").hidden = grid' not in js or '$("size-toggle").hidden = !grid' not in js:
        raise AssertionError("скрытие шапки/размера в applyViewState канона не найдено - "
                             "источник потерен")
    # Форма может быть любой из двух: ветка списка под `!= 'grid'` или
    # ранний возврат плитки под `== 'grid'`. Важно, что шапка строится
    # только в списке.
    if ("if (_viewMode != 'grid')" not in lib
            and "if (_viewMode == 'grid')" not in lib):
        problems.append("шапка колонок не скрывается в режиме плитки - канон "
                        '"grid-head" hidden = grid (app.js:2974-2985)')
    if "if (!gridMode) return const SizedBox.shrink();" not in tiles:
        problems.append("ряд размера не скрывается в списке - канон "
                        '"size-toggle" hidden = !grid (app.js:2979) - '
                        "скрытый контрол обязан не быть в обходе")

    # -- проводка обложек: цель, ключи, кэш, очередь ---------------------------
    if "'get_thumbs'" not in lib:
        problems.append("get_thumbs не вызывается из production Dart - плитки не "
                        "имеют пути к обложке (канон scheduleThumbLoad app.js:3027)")
    required = scopes.scope_for("get_thumbs")
    if required != "read":
        problems.append(f"цель get_thumbs экспортируется с правом {required!r} != read "
                        "(app/http/scopes.py) - сверка права потеряла источник")
    server_keys = _gui_keys("get_thumbs", gui)
    if "ids" not in server_keys:
        raise AssertionError("app/gui.py get_thumbs не читает ids - источник потерен")
    if "'ids'" not in lib or "{'ids': ids}" not in lib:
        problems.append("get_thumbs вызывается без ключа ids - проводка не канонная "
                        "(app.js:3027 { ids: ids })")
    thumbs_block = gui[gui.find("def get_thumbs"):gui.find("def get_thumbs") + 900]
    if '"thumbs"' not in thumbs_block:
        raise AssertionError("app/gui.py get_thumbs не возвращает thumbs - источник потерен")
    if "res['thumbs']" not in lib:
        problems.append("Flutter не читает ответ thumbs - обложки ответа не доходят")
    if '"has_thumb"' not in repo_src:
        raise AssertionError("app/repo.py не ставит has_thumb (1453) - источник потерен")
    if "'has_thumb'" not in lib:
        problems.append("has_thumb не читается из строки выборки - канон tileHtml "
                        "рисует обложку только когда файл есть (app.js:3535)")
    if "_thumbInFlight" not in lib:
        problems.append("батч в полёте не блокирует повторную постановку в очередь - "
                        "один id спрашивается несколько раз в одном кадре, канон же "
                        "снимает ids из thumbQueue до вызова (app.js:3024-3025)")
    if "_thumbQueue.remove(id)" not in lib:
        problems.append("ids не снимаются из очереди до вызова get_thumbs - канон "
                        "thumbQueue.delete(id) до call (app.js:3025)")
    if "thumbQueue.delete(id)" not in js:
        raise AssertionError("снятие ids из очереди в каноне не найдено - источник потерен")
    if ".slice(0, THUMB_BATCH)" not in js:
        raise AssertionError("нарезка батча в каноне не найдена - источник потерен")
    if "take(kThumbBatchMax)" not in lib:
        problems.append("очередь не режется лимитом kThumbBatchMax - батч может "
                        "превысить лимит бэка и получить отказ текстом")
    if "thumbCache.delete(thumbCache.keys().next().value)" not in js:
        raise AssertionError("LRU-вытеснение канона не найдено (rememberThumb) - "
                             "источник потерен")
    if "_entries.keys.first" not in tiles:
        problems.append("LRU-кэш Flutter не снимает старейший - кэш растёт без "
                        "вытеснения (rememberThumb app.js:2996-2998)")
    if "capacity = kThumbCacheMax" not in tiles:
        problems.append("ThumbCache не держит capacity из kThumbCacheMax - лимит кэша "
                        "написан на глаз")
    if 'rememberThumb(id, "")' not in js:
        raise AssertionError("кэш пустышки в каноне не найден (ids.forEach) - источник потерен")
    if "_thumbs.remember(id, decodeThumbDataUri(uri))" not in lib:
        problems.append("ответ кэшируется не по всем ids батча - отсутствие обложки "
                        "не запоминается пустышкой и спрашивается повторно "
                        "(app.js:3034-3036)")
    if "_thumbError" not in lib:
        problems.append("отказ чтения обложек молчит - канон .catch снимает ids без "
                        "текста (app.js:3038-3040), здесь отказ обязан быть назван")

    # -- типы обложек и тексты отказов бэка ------------------------------------
    mime_js = set(re.findall(r': "([^"]+)"',
                             re.search(r"THUMB_MIME = \{([\s\S]*?)\}", gui).group(1)))
    dart_mime_match = re.search(r"kThumbMimes = <String>\{([\s\S]*?)\}", tiles)
    if not dart_mime_match:
        problems.append("kThumbMimes не объявлен - типы data-URI бэка не сверены")
    else:
        dart_mime = set(re.findall(r"'([^']+)'", dart_mime_match.group(1)))
        if dart_mime != mime_js:
            problems.append(f"kThumbMimes {sorted(dart_mime)} != THUMB_MIME бэка "
                            f"{sorted(mime_js)} (app/gui.py:71-73) - картинка иного "
                            "типа показана как обложка")
    dart_code = _strip_comments(combined)
    for refused in ("слишком много id за раз", "обложка не скачана",
                    "не прочиталась или слишком большая"):
        if refused in gui and refused in dart_code:
            problems.append(f"production Dart дублирует отказ бэка {refused!r} - "
                            "текст приходит из ответа, клиент его не выдумывает")

    # -- потребление токенов плиткой --------------------------------------------
    if "var(--scrim)" not in play_block or "var(--on-scrim)" not in play_block:
        raise AssertionError(".tile-play не читает --scrim/--on-scrim - источник потерен")
    if "'scrim'" not in tiles or "'on-scrim'" not in tiles:
        problems.append("tiles.dart не читает роли scrim/on-scrim - подложка "
                        "play-кнопки написана литералом (app.css:696-697)")
    if "var(--surface-2)" not in thumb_block:
        raise AssertionError(".tile-thumb не читает --surface-2 - источник потерен")
    if "surfaceContainerLow" not in tiles:
        problems.append("подложка обложки не читает --surface-2 темы (surfaceContainerLow) - "
                        "пустая превью-ячейка красится литералом (app.css:675)")
    return problems


def _gui_keys(name: str, gui_src: str) -> set[str]:
    """Ключи запроса, которые цель читает: `request.get("k")` и
    `(request or {}).get("k")` (тот же ключ в другой форме записи -
    bulk_remove_rows:931, факт прогона стража: прежний regex его не видел)."""
    m = re.search(rf"    def {name}\(self[^)]*\) -> dict:([\s\S]*?)\n    def ", gui_src)
    if not m:
        raise AssertionError(f"в app/gui.py нет цели {name} - проводка потеряла источник")
    body = m.group(1)
    keys = set(re.findall(r'request\.get\("([a-z_]+)"', body))
    keys |= set(re.findall(r'\(request or \{\}\)\.get\("([a-z_]+)"', body))
    return keys


def dialog_mechanism_problems(trap_text: str | None = None, bulk_text: str | None = None,
                              js_text: str | None = None, html_text: str | None = None) -> list[str]:
    """Механизм диалога §3.8 потребляется panel'ью так же, как канон: выход
    по «-decline»/«-close», Enter и Escape ведут выход, disabled пропускаются,
    имя выхода и заголовок - канонные подписи."""
    trap = (trap_text if trap_text is not None
            else (LIB / "dialog_trap.dart").read_text(encoding="utf-8"))
    bulk = (bulk_text if bulk_text is not None
            else (LIB / "bulk_bar.dart").read_text(encoding="utf-8"))
    js = js_text if js_text is not None else JS.read_text(encoding="utf-8")
    html = html_text if html_text is not None else HTML.read_text(encoding="utf-8")
    problems = []
    for needle, text, source in (("class DialogTrap", trap, "dialog_trap.dart"),
                                 ("class DialogScaffold", trap, "dialog_trap.dart"),
                                 ("LogicalKeyboardKey.escape", trap, "dialog_trap.dart"),
                                 # Точная форма фильтра: комментарий §3.8 упоминает
                                 # canRequestFocus отдельно, и общая подпись
                                 # проходила бы даже без фильтра (факт guard-теста).
                                 ("candidate.canRequestFocus", trap, "dialog_trap.dart"),
                                 # Обход ведётся по scope'у диалога: SegmentedButton
                                 # строит цели сам и не принимает focusNode, поэтому
                                 # именованный список не покрывает ряд рейтинга.
                                 ("scope.traversalDescendants", trap, "dialog_trap.dart"),
                                 ("FocusScopeNode scope", trap, "dialog_trap.dart")):
        if needle not in text:
            problems.append(f"{source}: {needle} не найден - ловушка Tab/Escape "
                            "или фильтр disabled потеряны (§3.8)")
    if '[id$="-decline"], [id$="-later"]' not in js or '[id$="-close"]' not in js:
        problems.append("ui_src/app.js не имеет канонного dialogExit («-decline»/«-later» "
                        "затем «-close», app.js:4796-4799) - сверка входа диалога "
                        "потеряла источник: безопасный дефолт §3.8 не сверен")
    if 'aria-label="Закрыть"' not in html:
        problems.append("в ui_src/index.html нет подписи выхода «Закрыть» - крестик "
                        "диалога потерял имя")
    if "label: 'Закрыть'" not in trap:
        problems.append("dialog_trap.dart не называет выход «Закрыть» - AT читает "
                        "крестик без имени")
    exit_names = re.findall(r"exitName:\s*'([a-z]+)'", bulk)
    if exit_names.count("exit") < 2:
        problems.append("диалоги «Пометить…»/«Операции…» не ведут вход на крестик "
                        "(-close) - не-разрушительный дефолт §3.8 потерян")
    if exit_names.count("decline") < 1:
        problems.append("разрушительный диалог не ведёт вход на «Отклонить» "
                        "(-decline) - §3.8 дефолт отказ, а не принятие")
    if "=> ConfirmDialog(" not in bulk:
        problems.append("bulk_bar.dart не строит ConfirmDialog - разрушительная "
                        "цель без галки подтверждения (§3.7)")
    for html_id in ("legal-decline", "legal-accept"):
        if html_id not in html:
            problems.append(f"в ui_src/index.html нет {html_id} - механизм "
                            "подтверждения правил потерял источник сверки")
    if "button:not([disabled])" not in js or "el.offsetParent !== null" not in js:
        problems.append("в ui_src/app.js нет канонного обхода диалога "
                        "(dialogFocusables :not([disabled]) + dialogTargets "
                        "offsetParent, app.js:4778-4786) - сверка потеряла "
                        "источник: скрытые и disabled цели в Tab не входят")
    if "onPressed: _checked ?" not in bulk:
        problems.append("ConfirmDialog: «Принять» не включается галкой - тот же "
                        "канон legal-accept disabled до подтверждения")
    return problems


# -- вкладки площадок и каталог площадки (W6, Ш1.7) ---------------------------

PLATFORM_FILE = LIB / "platform_tabs.dart"
CATALOG_FILE = LIB / "catalog_view.dart"
CATALOG_SRC = ROOT / "app" / "catalog.py"
CATALOG_API = ROOT / "app" / "api" / "catalog.py"

# Строки канона панели площадки (ph*): phRender/phTagsRender + index.html.
PLATFORM_JS_TEXTS = {
    "kPlatformEmpty":
        "Пока пусто: добавьте видео/канал/плейлист ссылкой кнопкой "
        "«+ Добавить» — они появятся здесь.",
    "kPlatformMore": "Показать ещё",
    "kPlatformTagsAll": "все",
    "kPlatformDash": "—",
    "kPlatformCountPrefix": "найдено: ",
}

# Строки канона к��талога (cat*): catRender/catFail/catNotice/catFlowDone.
CATALOG_JS_TEXTS = {
    "kCatalogNotLoaded": "Каталог не загружен",
    "kCatalogCardsEmpty": "Карточек на этой странице нет",
    "kCatalogCancelled": "Загрузка остановлена",
    "kCatalogRetry": "Повторить",
    "kCatalogSearchButton": "Поиск по запросу",
    "kCatalogBlockedHint":
        "Площадка недоступна из вашей сети: поможет VPN/прокси. Если ссылка "
        "известна — вставьте её в «+ Добавить» и запросите файл у участников "
        "сети Omnistash.",
    "kCatalogDateMissing": "дата не получена",
    "kCatalogViewsMissing": "просмотры не получены",
    "kCatalogViewsSuffix": " просмотров",
    "kCatalogPeoplePrefix": "исполнители: ",
    "kCatalogInLibrary": "В библиотеке",
    "kCatalogUnavailable": "недоступно на площадке",
    "kCatalogAdding": "Добавляю…",
    "kCatalogCommitting": "Записываю…",
    "kCatalogAddLabel": "+ Добавить",
    "kCatalogMoreBroken": "Догрузить остановленный лист",
    "kCatalogMoreChannelsBroken": "Перечитать каналы",
    "kCatalogMoreCapped": "Загрузить оставшиеся страницы",
    "kCatalogMoreChannels": "Перечитать каналы заново",
    "kCatalogChipAll": "все",
    "kCatalogChipCountOpen": " (",
    "kCatalogChipCountClose": ")",
    "kCatalogAllChannels": "все каналы",
    "kCatalogNoUrl": "У карточки нет ссылки",
    "kCatalogFailedToast":
        "Это видео недоступно на площадке (удалено, приватное или "
        "geo-ограничение): повтор не поможет",
    "kCatalogAlready": "Уже в библиотеке",
    "kCatalogAddedQueuedPrefix": "Добавлено, в очереди загрузки ",
    "kCatalogAddedQueuedStoragePrefix": " → «",
    "kCatalogAddedManual":
        "Добавлено: метаданные записаны, качаем по кнопке (режим «Ручная» в "
        "настройках)",
    "kCatalogAddFailed": "Не получилось",
    "kCatalogAddErrorPrefix": "Не удалось добавить: ",
}

# Вид отказа -> константа Dart: каждый kind бэкенда назван, неизвестный -
# печатается как есть (не смазывается в empty).
CATALOG_KIND_CONSTANTS = {
    "blocked": "kCatalogKindBlocked",
    "empty": "kCatalogKindEmpty",
    "unsupported": "kCatalogKindUnsupported",
    "cancelled": "kCatalogKindCancelled",
}

# Клиентские пометки карточки: сервер их не отдаёт (canon app.js ставит
# it.failed сам, added приходит из _mark_in_library).
CATALOG_CLIENT_ITEM_FIELDS = {"failed"}


def _int_const(text: str, name: str, source: str) -> int:
    match = re.search(rf"const int {name} = (\d+);", text)
    if not match:
        raise AssertionError(f"в {source} нет {name} - сверка числа потеряла источник")
    return int(match.group(1))


def html_select_options(html_text: str, select_id: str) -> list[tuple[str, str]]:
    """Пары (value, подпись) селекта index.html - канонный список сортировок."""
    match = re.search(rf'<select id="{select_id}"[^>]*>([\s\S]*?)</select>',
                      html_text)
    if not match:
        raise AssertionError(f"в ui_src/index.html нет селекта {select_id} - "
                             "сверка сортировки потеряла источник")
    pairs = re.findall(r'<option value="([^"]+)"[^>]*>([^<]*)</option>',
                       match.group(1))
    if not pairs:
        raise AssertionError(f"селект {select_id} без option - источник пуст")
    return pairs


def catalog_backend_kinds() -> set[str]:
    """Виды отказа каталога, которые реально называет бэкенд.

    CatalogError держит kind (blocked/unsupported/empty - по умолчанию
    empty), отмена в app/api/catalog.py кладёт cancelled.
    """
    src = CATALOG_SRC.read_text(encoding="utf-8")
    kinds = set(re.findall(r'kind="([a-z]+)"', src))
    default = re.search(r'kind: str = "([a-z]+)"', src)
    if default:
        kinds.add(default.group(1))
    api = CATALOG_API.read_text(encoding="utf-8")
    kinds |= set(re.findall(r'"kind": "([a-z]+)"', api))
    if not kinds:
        raise AssertionError("в app/catalog.py не разобраны виды отказа - сверка "
                             "честных kind потеряла источник")
    return kinds


def catalog_item_fields() -> set[str]:
    """Поля карточки каталога из app/catalog.py:_normalize (+added из gui)."""
    block = _py_block(CATALOG_SRC.read_text(encoding="utf-8"), "_normalize")
    keys = set(re.findall(r'^\s*"([a-z_]+)":', block, flags=re.M))
    if not keys:
        raise AssertionError("_normalize разобрался без полей - форма карточки "
                             "каталога потеряна")
    return keys | {"added"}


def catalog_progress_fields() -> set[str]:
    """Поля progress из app/api/catalog.py:_cat_progress (done/total/cards)."""
    src = CATALOG_API.read_text(encoding="utf-8")
    block = _py_block(src, "_cat_progress")
    ret = re.search(r'return \{"done":[\s\S]*?\}', block)
    if not ret:
        raise AssertionError("_cat_progress не возвращает словарь - сверка хода "
                             "потеряла источник")
    return set(re.findall(r'"([a-z_]+)":', ret.group(0)))


def repo_channel_fields() -> set[str]:
    """Колонки repo.channels_recent: что реально приходит в чипсы каналов."""
    block = _py_block(REPO.read_text(encoding="utf-8"), "channels_recent")
    select = re.search(r"SELECT ([\s\S]*?) FROM channels c", block)
    if not select:
        raise AssertionError("channels_recent не имеет SELECT - сверка каналов "
                             "потеряла источник")
    return _select_columns(select.group(1))


def repo_list_video_fields() -> set[str]:
    """Поля строки repo.list_videos: SELECT + производные ключи после него."""
    block = _py_block(REPO.read_text(encoding="utf-8"), "list_videos")
    select = re.search(r"SELECT (v\.id[\s\S]*?) FROM videos v", block)
    if not select:
        raise AssertionError("list_videos не имеет SELECT - сверка строк "
                             "площадки потеряла источник")
    return (_select_columns(select.group(1))
            | {"status_label", "media_label", "platform_tags", "has_thumb"})


def platforms_list_fields() -> set[str]:
    """Поля строки platforms_list (app/api/catalog.py: реестр площадок)."""
    block = _py_block(CATALOG_API.read_text(encoding="utf-8"), "platforms_list")
    row = re.search(r"out\.append\(\{([\s\S]*?)\}\)", block)
    if not row:
        raise AssertionError("platforms_list не строит строку площадки - сверка "
                             "вкладок потеряла источник")
    keys = set(re.findall(r'"([a-z_]+)":', row.group(1)))
    if not keys:
        raise AssertionError("строка platforms_list разобралась без полей")
    return keys


def platform_problems(platform_text: str | None = None,
                      catalog_text: str | None = None,
                      tabs_text: str | None = None) -> list[str]:
    """Вкладки площадок и каталог (W6, Ш1.7) сверены с каноном.

    Вкладки - platforms_list с фильтром renderPlatformTabs (контент, не
    скрыта, взрослая только при 18+ и флаге); панель - list_videos с
    platform/query/tag/order/offset/limit 100 и tags_popular {platform,
    limit 40}; каталог - site_catalog* с честным kind отказа, progress
    (done/total/cards), карточки только из полей app/catalog.py и add_start по
    кнопке. Права целей - SCOPE_OF, подписываются до запроса; непрочитанное
    названо источником, а не пустым списком.
    """
    problems: list[str] = []
    if platform_text is None:
        if not PLATFORM_FILE.is_file():
            return ["platform_tabs.dart не построен: вкладки площадок и панель "
                    "(W6, Ш1.7) отсутствуют - площадки не видны в окне"]
        platform_text = PLATFORM_FILE.read_text(encoding="utf-8")
    if catalog_text is None:
        if not CATALOG_FILE.is_file():
            return ["catalog_view.dart не построен: каталог площадки "
                    "(W6, Ш1.7) отсутствует - site_catalog не виден в окне"]
        catalog_text = CATALOG_FILE.read_text(encoding="utf-8")
    if tabs_text is None:
        tabs_text = TABS_FILE.read_text(encoding="utf-8")
    js = JS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    flat = js_flat(js)

    def constant(name: str, text: str, source: str) -> str | None:
        try:
            return dart_text_constant(text, name, source)
        except AssertionError:
            problems.append(f"{source}: нет константы {name} - текст состояния "
                            "потерян")
            return None

    for name, needle in PLATFORM_JS_TEXTS.items():
        got = constant(name, platform_text, "platform_tabs.dart")
        if needle not in flat and needle not in html:
            problems.append(f"ui_src/app.js или index.html не содержит текст "
                            f"{needle!r} - сверка панели площадки потеряла "
                            "источник канона")
        elif got is not None and got != needle:
            problems.append(f"platform_tabs.dart: {name} != канон ({needle!r}) - "
                            "два клиента называют одно состояние разными словами")
    for name, needle in CATALOG_JS_TEXTS.items():
        got = constant(name, catalog_text, "catalog_view.dart")
        if needle not in flat:
            problems.append(f"ui_src/app.js не содержит текст {needle!r} - "
                            "сверка каталога потеряла источник канона")
        elif got is not None and got != needle:
            problems.append(f"catalog_view.dart: {name} != канон ({needle!r}) - "
                            "два клиента называют одно состояние разными словами")

    # Фильтр вкладок - тот же, что renderPlatformTabs: взрослая вкладка без
    # 18+ и флага не появляется (один флаг гейт не обходит).
    js_cond = re.search(
        r"return (p\.count > 0 && !p\.hidden && \(!p\.adult \|\| "
        r"state\.adultVisible\));", js)
    dart_cond = re.search(
        r"(p\.count > 0 && !p\.hidden && \(!p\.adult \|\| adultVisible\))",
        platform_text)
    if not js_cond:
        problems.append("ui_src/app.js не содержит канонного фильтра вкладок "
                        "площадок - сверка потеряла источник")
    elif not dart_cond:
        problems.append("platform_tabs.dart: фильтр вкладок не повторяет канон "
                        "renderPlatformTabs (count > 0 && !hidden && (!adult || "
                        "adultVisible)) - пустые/скрытые/взрослые вкладки или "
                        "обход гейта 18+")
    elif dart_cond.group(1) != js_cond.group(1).replace("state.", ""):
        problems.append(f"фильтр вкладок Flutter {dart_cond.group(1)!r} != канон "
                        f"{js_cond.group(1)!r} - два клиента показывают разные вкладки")

    # Числа канона: страница площадки 100, чипсы 40, предел страниц 8, опрос 300.
    ph_load = _js_body(js, "phLoad")
    limit = re.search(r"limit:\s*(\d+)", ph_load)
    if not limit:
        problems.append("phLoad канона не называет limit - сверка страницы "
                        "площадки потеряла источник")
    elif int(limit.group(1)) != _int_const(platform_text, "kPlatformPageLimit",
                                         "platform_tabs.dart"):
        problems.append("kPlatformPageLimit != limit из phLoad (100): панель "
                        "площадки тянет не ту страницу")
    ph_tags = _js_body(js, "phTags")
    tag_limit = re.search(r"limit:\s*(\d+)", ph_tags)
    if not tag_limit:
        problems.append("phTags канона не называет limit - лимит чипсов потерян")
    elif int(tag_limit.group(1)) != _int_const(platform_text, "kPlatformTagsLimit",
                                              "platform_tabs.dart"):
        problems.append("kPlatformTagsLimit != limit из phTags (40): клиент "
                        "просит не тот список тегов")
    max_pages = re.search(r"var CAT_MAX_PAGES = (\d+)", js)
    if not max_pages:
        problems.append("в ui_src/app.js нет CAT_MAX_PAGES - предел листа потерян")
    elif int(max_pages.group(1)) != _int_const(catalog_text, "kCatalogMaxPages",
                                             "catalog_view.dart"):
        problems.append("kCatalogMaxPages != CAT_MAX_PAGES: лист листается "
                        "не до того предела")
    cat_poll = _js_body(js, "catPoll")
    poll_ms = re.findall(r"\},\s*(\d+)\);", cat_poll)
    if not poll_ms:
        problems.append("catPoll канона не называет период опроса - ход "
                        "каталога потерял источник")
    elif int(poll_ms[-1]) != _int_const(catalog_text, "kCatalogPollMs",
                                      "catalog_view.dart"):
        problems.append("kCatalogPollMs != setTimeout catPoll (300): ход "
                        "каталога опрашивается с другой частотой")

    # Селекты сортировки - те же значения и подписи, что index.html.
    for select_id, dart_list, dart_map, source in (
        ("ph-sort", "kPlatformSorts", "kPlatformSortLabels", "platform_tabs.dart"),
        ("cat-sort", "kCatalogSorts", "", "catalog_view.dart"),
    ):
        pairs = html_select_options(html, select_id)
        values = [value for value, _label in pairs]
        text = (platform_text if source == "platform_tabs.dart"
                else catalog_text)
        try:
            got_values = dart_string_list(text, dart_list, source)
        except AssertionError:
            problems.append(f"{source}: нет списка {dart_list} - сортировка канона "
                            "потеряна")
            continue
        if got_values != values:
            problems.append(f"{source}: {dart_list} {got_values} != {select_id} "
                            f"index.html {values} - клиенты сортируют по-разному")
        if select_id == "ph-sort":
            # Колонка сортировки уходит серверу как order.col: вне ORDER_COLS
            # он молча держит default order, и список выглядит отсортированным зря.
            repo_keys = set(repo_order_cols())
            for value in got_values:
                col = value.split(":")[0]
                if col not in repo_keys:
                    problems.append(f"{source}: колонка сортировки {col!r} не в "
                                    "ORDER_COLS app/repo.py - порядок площадки "
                                    "потерялся бы молча")
        if not dart_map:
            # cat-sort короткие подписи канона сверяет отдельная проверка
            # sortNames из catCaption (полные подписи селекта длиннее).
            continue
        got_map = _dart_map(text, dart_map, source)
        expected_map = dict(pairs)
        if got_map != expected_map:
            problems.append(f"{source}: {dart_map} {got_map} != подписи {select_id} "
                            f"{expected_map} - подпись сортировки выдумана")

    # Режимы и подписи сортировки каталога - словари catCaption канона.
    caption = _js_body(js, "catCaption")
    names = re.search(r"var names = \{([\s\S]*?)\};", caption)
    sort_names = re.search(r"var sortNames = \{([\s\S]*?)\};", caption)
    if not names or not sort_names:
        problems.append("catCaption канона не держит names/sortNames - сводка "
                        "каталога потеряла источник")
    else:
        js_modes = dict(re.findall(r'([a-z_]+):\s*"([^"]*)"', names.group(1)))
        js_sorts = dict(re.findall(r'([a-z_]+):\s*"([^"]*)"', sort_names.group(1)))
        if _dart_map(catalog_text, "kCatalogModeNames",
                     "catalog_view.dart") != js_modes:
            problems.append("kCatalogModeNames != names catCaption - режим "
                            "каталога назван другими словами")
        if _dart_map(catalog_text, "kCatalogSortNames",
                     "catalog_view.dart") != js_sorts:
            problems.append("kCatalogSortNames != sortNames catCaption - подпись "
                            "сортировки выдумана")

    # Виды отказа: каждый kind бэкенда назван константой, неизвестный печатается.
    backend_kinds = catalog_backend_kinds()
    try:
        dart_kinds = set(_dart_named_list(catalog_text, "kCatalogKinds",
                                          "catalog_view.dart"))
    except AssertionError:
        dart_kinds = set()
        problems.append("catalog_view.dart: нет списка kCatalogKinds - виды "
                        "отказа каталога не названы")
    missing_kinds = sorted(backend_kinds - dart_kinds)
    if missing_kinds:
        problems.append(f"kCatalogKinds не покрывает виды бэкенда {missing_kinds} "
                        "(app/catalog.py, app/api/catalog.py): отказ смазался бы "
                        "в один")
    extra_kinds = sorted(dart_kinds - backend_kinds)
    if extra_kinds:
        problems.append(f"kCatalogKinds держит виды вне бэкенда: {extra_kinds}")
    for kind in sorted(backend_kinds):
        name = CATALOG_KIND_CONSTANTS.get(kind)
        if name is None:
            problems.append(f"вид отказа {kind} не назван константой Dart - "
                            "клиент не отличит его от другого")
            continue
        got = constant(name, catalog_text, "catalog_view.dart")
        if got is not None and got != kind:
            problems.append(f"catalog_view.dart: {name} = {got!r} != kind {kind!r} "
                            "- отказ назван не тем видом")
    if not re.search(r"!known && _kind\.isNotEmpty[\s\S]{0,300}?"
                     r"(kCatalogKindUnknownPrefix|_L10n\.catalogViewKindUnknownPrefix)",
                     catalog_text):
        problems.append("catalog_view.dart: неизвестный kind не печатается как "
                        "есть - он выглядел бы empty")

    # Вид отказа решает, что предложить: blocked - подсказка канона и повтор,
    # unsupported - без повтора, empty/unsupported - поиск.
    if not re.search(r"if \(_kind == kCatalogKindBlocked\)[\s\S]{0,400}?"
                     r"(kCatalogBlockedHint|_L10n\.catalogViewBlockedHint)",
                     catalog_text):
        problems.append("catalog_view.dart: blocked не отличает подсказку "
                        "VPN/прокси канона - вид отказа потерян")
    if not re.search(r"if \(_kind != kCatalogKindUnsupported\)[\s\S]{0,400}?"
                     r"(kCatalogRetry|_L10n\.catalogViewRetry)",
                     catalog_text):
        problems.append("catalog_view.dart: повтор предлагается и при "
                        "unsupported (или не предлагается вовсе)")
    if not re.search(r"_kind == kCatalogKindEmpty \|\|\s*"
                     r"_kind == kCatalogKindUnsupported", catalog_text):
        problems.append("catalog_view.dart: поиск по запросу не привязан к "
                        "empty/unsupported - человек не узнает, что делать")

    # Непрочитанное названо источником и не выдаётся пустым списком.
    unread = {
        "kCatalogStatusPending": ("site_catalog_status",),
        "kCatalogItemsNoField": ("items",),
        "kCatalogChannelsPending": ("site_catalog_channels",),
        "kPlatformsPending": ("platforms_list",),
        "kPlatformRowsPending": ("list_videos",),
    }
    for name, sources in unread.items():
        source = ("platform_tabs.dart" if name.startswith("kPlatform")
                  else "catalog_view.dart")
        got = constant(name, platform_text if source == "platform_tabs.dart"
                       else catalog_text, source)
        if got is None:
            continue
        for needle in sources:
            if needle not in got:
                problems.append(f"{source}: {name} не называет источник "
                                f"{needle} - непрочитанное без причины")
        if "Пока пусто" in got or "Карточек на этой" in got:
            problems.append(f"{source}: {name} обещает пустоту - непрочитанное "
                            "выдано за пустой список (§8)")
    if not re.search(r"items\.isEmpty && !_loading && _error\.isEmpty",
                     catalog_text):
        problems.append("catalog_view.dart: «карточек нет» рисуется до ответа "
                        "или поверх отказа - пустота выдана за факт")
    if not re.search(r"if \(items is List && items\.isNotEmpty\) "
                     r"_items = _rowsOf\(items\);", catalog_text):
        problems.append("catalog_view.dart: ответ статуса без items чистит "
                        "список - непрочитанное стало пустым (§8)")

    # Права: цели подписываются до запроса, отказ показывается текстом.
    platform_read = constant("kPlatformReadScope", platform_text,
                             "platform_tabs.dart")
    try:
        platform_targets = _dart_named_list(platform_text, "kPlatformReadTargets",
                                            "platform_tabs.dart")
    except AssertionError:
        platform_targets = []
        problems.append("platform_tabs.dart: нет kPlatformReadTargets - цели "
                        "панели не названы")
    for target in platform_targets:
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - вкладки "
                            "площадок шлют цель, которой нет")
        elif platform_read is not None and required != platform_read:
            problems.append(f"цель {target}: право панели {platform_read!r} != "
                            f"SCOPE_OF {required!r} - вызов без подписанного права")
    catalog_read = constant("kCatalogReadScope", catalog_text, "catalog_view.dart")
    try:
        catalog_read_targets = _dart_named_list(catalog_text, "kCatalogReadTargets",
                                                "catalog_view.dart")
    except AssertionError:
        catalog_read_targets = []
        problems.append("catalog_view.dart: нет kCatalogReadTargets - цели "
                        "каталога не названы")
    for target in catalog_read_targets:
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - каталог "
                            "шлёт цель, которой нет")
        elif catalog_read is not None and required != catalog_read:
            problems.append(f"цель {target}: право каталога {catalog_read!r} != "
                            f"SCOPE_OF {required!r} - вызов без подписанного права")
    catalog_queue = constant("kCatalogAddScope", catalog_text, "catalog_view.dart")
    try:
        queue_targets = _dart_named_list(catalog_text, "kCatalogQueueTargets",
                                         "catalog_view.dart")
    except AssertionError:
        queue_targets = []
        problems.append("catalog_view.dart: нет kCatalogQueueTargets - добавление "
                        "не названо")
    for target in queue_targets:
        required = scopes.scope_for(target)
        if required is None:
            problems.append(f"цель {target} не экспортируется по HTTP - каталог "
                            "шлёт цель, которой нет")
        elif catalog_queue is not None and required != catalog_queue:
            problems.append(f"цель {target}: право {catalog_queue!r} != SCOPE_OF "
                            f"{required!r} - добавление ушло бы без права")
    for name, text in (("platform_tabs.dart", platform_text),
                       ("catalog_view.dart", catalog_text)):
        if "access.has(" not in text:
            problems.append(f"{name}: право не подписано до запроса (§4)")
        if "access.denial(" not in text:
            problems.append(f"{name}: отказ не назван текстом сервера - "
                            "причина выдумана клиентом (§8)")

    # Карточки читают только поля, которые реально отдаёт источник.
    allowed_items = catalog_item_fields()
    read_items = set(re.findall(r"item\['([a-z_]+)'\]", catalog_text))
    invented = sorted(read_items - allowed_items - CATALOG_CLIENT_ITEM_FIELDS)
    if invented:
        problems.append(f"catalog_view.dart читает поля карточки {invented}, "
                        "которых нет в app/catalog.py:_normalize - поле выдумано")
    progress_fields = catalog_progress_fields()
    read_progress = set(re.findall(r"progress\['([a-z_]+)'\]", catalog_text))
    bad_progress = sorted(read_progress - progress_fields)
    if bad_progress:
        problems.append(f"catalog_view.dart читает поля progress {bad_progress} "
                        "вне _cat_progress (done/total/cards)")
    channel_fields = repo_channel_fields()
    channels_body = _dart_body(catalog_text, "_channelChips",
                               "catalog_view.dart")
    read_channels = set(re.findall(r"channel\['([a-z_]+)'\]", channels_body))
    bad_channels = sorted(read_channels - channel_fields)
    if bad_channels:
        problems.append(f"catalog_view.dart читает поля канала {bad_channels} "
                        "вне repo.channels_recent")
    list_fields = repo_list_video_fields()
    rows_body = _dart_body(platform_text, "_libraryRows", "platform_tabs.dart")
    read_rows = set(re.findall(r"row\['([a-z_]+)'\]", rows_body))
    bad_rows = sorted(read_rows - list_fields)
    if bad_rows:
        problems.append(f"platform_tabs.dart читает поля строки {bad_rows} вне "
                        "repo.list_videos - колонка выдумана")
    platform_row_fields = platforms_list_fields()
    info = re.search(r"static PlatformInfo\? fromRow[\s\S]*?\n  \}", platform_text)
    read_info = set(re.findall(r"row\['([a-z_]+)'\]",
                               info.group(0) if info else ""))
    bad_info = sorted(read_info - platform_row_fields)
    if bad_info:
        problems.append(f"PlatformInfo.fromRow читает поля {bad_info} вне "
                        "platforms_list - вкладка выдумана")
    catalog_body = _dart_body(catalog_text, "_load",
                              "catalog_view.dart")
    for needle, reason in (
        ("'platform': widget.platform", "площадка не уходит в site_catalog"),
        ("'force': force", "force не передаётся - «Обновить» молчал бы кэшем"),
        ("'restart': true", "restart не передаётся - смена режима ждала бы "
                            "старый прогон"),
    ):
        if needle not in catalog_body:
            problems.append(f"catalog_view.dart: {reason} (app/api/catalog.py)")

    # Вкладки встроены в окно, а взрослая остаётся под гейтом.
    if "PlatformTabsBar(" not in tabs_text or "PlatformPanel(" not in tabs_text:
        problems.append("tabs.dart не строит вкладки площадок/панель - площадки "
                        "не видны в окне")
    if "visiblePlatforms(" not in tabs_text:
        problems.append("tabs.dart не фильтрует площадки каноном - пустые или "
                        "взрослые вкладки могли появиться")
    if "kPlatformsListTarget, null" not in tabs_text:
        problems.append("tabs.dart не читает platforms_list - вкладки не из "
                        "чего строить")
    if not re.search(r"if \(platform\.adult\)\s*\{[\s\S]{0,300}?_adultOpen = true",
                     tabs_text):
        problems.append("tabs.dart: взрослая вкладка площадки не ведёт в гейт "
                        "18+ - её контент открылся бы общим путём")
    return problems


def token_usage_problems() -> list[str]:
    """Новые токены (veil, кольцо фокуса) реально потребляются экранами.

    Барьер диалога и кольцо строки обязаны читать veilColor и focusRing: без
    этого цвет затемнения и ширина кольца пишались бы литералом, и literal-
    страж их не поймал бы (он сверяет hex и размеры fontSize/height).
    """
    problems = []
    library = (LIB / "library_view.dart").read_text(encoding="utf-8")
    theme_text = (LIB / "theme.dart").read_text(encoding="utf-8")
    if "veilColor(" not in library:
        problems.append("library_view.dart: барьер диалога не читает veilColor - "
                        "затемнение --veil темы не применено (литерал или Colors.black)")
    if "focusRing(" not in library:
        problems.append("library_view.dart: кольцо фокуса строки не читает focusRing - "
                        "ширина и цвета --focus-ring не применены")
    if "kThemeVeils" not in theme_text:
        problems.append("theme.dart не читает kThemeVeils - подложка диалога не из токенов")
    if "focusRingFocus" not in theme_text or "focusRingGap" not in theme_text:
        problems.append("theme.dart не читает ширины кольца из kMetrics - кольцо "
                        "строки написано числом")
    # На шаге 4 барьеров стало четыре группы плюс карточка: каждый showDialog
    # обязан читать veilColor темы - иначе затемнение пишется литералом.
    veil_total = 0
    for name in ("library_view.dart", "bulk_bar.dart", "video_card.dart"):
        veil_total += (LIB / name).read_text(encoding="utf-8").count("veilColor(")
    if veil_total < 4:
        problems.append(f"барьеры диалогов читают veilColor {veil_total} раз "
                        "(ожидаем не менее четырёх: карточка, «Пометить…», "
                        "«Операции…», подтверждение удаления) - затемнение "
                        "--veil темы применён не везде")
    return problems


def veil_problems(parsed: dict) -> list[str]:
    """Подложка диалога: ARGB каждой темы совпадает с --veil из реестра тем."""
    problems = []
    for theme_id in themes.ids():
        value = themes.css_vars(theme_id).get("--veil")
        if value is None:
            problems.append(f"тема {theme_id}: реестр не объявляет --veil - барьер "
                            "диалога потерял источник затемнения")
            continue
        match = re.match(r"rgba\(\s*(\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\s*\)", value.strip())
        if not match:
            problems.append(f"тема {theme_id}: --veil = {value!r} не rgba - "
                            "затемнение не переносится числом")
            continue
        red, green, blue, alpha = match.groups()
        expected = (round(float(alpha) * 255) << 24) | (int(red) << 16) | (int(green) << 8) | int(blue)
        got = parsed["veils"].get(theme_id)
        if got is None:
            problems.append(f"тема {theme_id}: veil не выведен в Dart - диалог Flutter "
                            "останется без затемнения")
            continue
        if got != expected:
            problems.append(f"тема {theme_id}: Dart 0x{got:08x} != реестр {value.strip()} "
                            "- барьер карточки красит не той палитрой")
    extra = sorted(set(parsed["veils"]) - set(themes.ids()))
    if extra:
        problems.append(f"kThemeVeils держит темы вне реестра: {extra}")
    return problems


def generation_problems() -> list[str]:
    """Ассет совпадает с генерацией байт-в-байт (детерминированный вывод)."""
    if not TOKENS.is_file():
        return [f"{TOKENS.relative_to(ROOT)} не построен: "
                "python tools/build_flutter_theme.py"]
    if TOKENS.read_text(encoding="utf-8") != gen.render():
        return [f"{TOKENS.relative_to(ROOT)} не совпадает с генерацией "
                "tools/build_flutter_theme.py - ассет правил кто-то руками"]
    return []


# -- командный слой окна (L2 UX): горячие клавиши по §5.3 ---------------------

SHORTCUT_FILE = LIB / "shortcuts.dart"

# Строка «global» таблицы DESIGN-UI §5.3 - единственная канонная часть
# клавиатуры в документе; остальные привязки командного слоя (`/`, Ctrl+L,
# F5, `?`) - расширение L2 из постановки UX-переработки, они сверяются с
# таблицей Dart ниже.
DESIGN_GLOBAL_ROW = re.compile(r"^\| global \|(.+)$", re.M)

# Полная таблица привязок: команда -> [(имя LogicalKeyboardKey, Ctrl, подпись
# шпаргалки)]. Глобальные клавиши §5.3 (`Esc`, `Ctrl+F`, `Ctrl+.`) входят сюда
# же: документ обязан быть подмножеством, а каждая команда - иметь привязку.
SHORTCUT_EXPECTED = {
    "focusSearch": [("slash", False, "/"), ("keyF", True, "F")],
    "escape": [("escape", False, "Esc")],
    "clearSelection": [("period", True, ".")],
    "focusList": [("keyL", True, "L")],
    "reindex": [("f5", False, "F5")],
    "help": [("question", False, "?")],
}

# Что делает каждая команда в библиотеке: кусок тела _command после case.
SHORTCUT_COMMAND_WIRING = {
    "focusSearch": "_searchNode.requestFocus()",
    "escape": "_escape()",
    "clearSelection": "_clearSelection()",
    "focusList": "_listNode.requestFocus()",
    "reindex": "_reindex()",
    "help": "return false",
}


def design_global_keys(doc: str) -> list[str]:
    """Клавиши строки «global» таблицы §5.3 - канон документации."""
    match = DESIGN_GLOBAL_ROW.search(doc)
    if not match:
        raise AssertionError("в docs/DESIGN-UI.md нет строки «global» §5.3 - "
                             "сверка клавиатуры потеряла канон")
    keys = re.findall(r"`([^`]+)`", match.group(1))
    if not keys:
        raise AssertionError("строка «global» §5.3 разобралась без клавиш")
    return keys


def dart_shortcut_bindings(text: str) -> list[tuple[str, str, bool, str]]:
    """[(команда, клавиша, Ctrl, подпись)] из kShortcutBindings."""
    match = re.search(r"const List<ShortcutBinding> kShortcutBindings =\s*"
                      r"<ShortcutBinding>\[(.*?)\];", text, flags=re.S)
    if not match:
        raise AssertionError("в shortcuts.dart нет kShortcutBindings - "
                             "таблица горячих клавиш потеряна")
    return [(command, key, control == "true", label)
            for command, key, control, label in re.findall(
                r"ShortcutBinding\(AppCommand\.(\w+),\s*"
                r"LogicalKeyboardKey\.(\w+)(?:,\s*control:\s*(true))?,\s*"
                r"label:\s*'([^']*)'\)", match.group(1))]


def dart_app_commands(text: str) -> list[str]:
    """Значения enum AppCommand (док-комментарии вырезаны)."""
    match = re.search(r"enum AppCommand \{(.*?)\n\}", text, flags=re.S)
    if not match:
        raise AssertionError("в shortcuts.dart нет enum AppCommand - "
                             "команды клавиатуры потеряны")
    body = re.sub(r"///[^\n]*", "", match.group(1))
    return re.findall(r"(\w+)\s*,", body)


def dart_shortcut_descriptions(text: str) -> dict[str, str]:
    """Подписи команд шпаргалки из kShortcutDescriptions."""
    match = re.search(r"kShortcutDescriptions =\s*<AppCommand, String>\{(.*?)\};",
                      text, flags=re.S)
    if not match:
        raise AssertionError("в shortcuts.dart нет kShortcutDescriptions - "
                             "шпаргалка не назовёт команды")
    return dict(re.findall(r"AppCommand\.(\w+):\s*'([^']*)'", match.group(1)))


def _command_segments(body: str) -> dict[str, str]:
    """Куски тела _command после каждого case AppCommand.<имя>:."""
    parts = re.split(r"case AppCommand\.(\w+):", body)
    return {parts[index]: parts[index + 1]
            for index in range(1, len(parts) - 1, 2)}


def shortcut_problems(shortcuts_text: str | None = None,
                      library_text: str | None = None,
                      app_text: str | None = None) -> list[str]:
    """Командный слой окна (L2 UX) сверен с DESIGN-UI §5.3 и проводками.

    Таблица kShortcutBindings - один источник обработчика и шпаргалки:
    глобальные клавиши §5.3 (`Esc`, `Ctrl+F`, `Ctrl+.`) обязаны быть в ней,
    у каждой команды - ровно своя привязка и подпись; шпаргалка строится из
    таблицы и закрывается механизмом §3.8; в текстовом поле команды не
    перехватываются (кроме Esc); библиотека ведёт команды теми же целями,
    что кнопки (_startScan, _clearSelection, _resetFilters), а F5 при идущем
    скане/очереди спрашивает подтверждение.
    """
    shortcuts = (shortcuts_text if shortcuts_text is not None
                 else SHORTCUT_FILE.read_text(encoding="utf-8"))
    library = (library_text if library_text is not None
               else LIBRARY_FILE.read_text(encoding="utf-8"))
    app = (app_text if app_text is not None
           else APP_FILE.read_text(encoding="utf-8"))
    doc = (ROOT / "docs" / "DESIGN-UI.md").read_text(encoding="utf-8")
    problems: list[str] = []

    bindings = dart_shortcut_bindings(shortcuts)
    got: dict[str, list[tuple[str, bool, str]]] = {}
    for command, key, control, label in bindings:
        got.setdefault(command, []).append((key, control, label))
    for command, expected in SHORTCUT_EXPECTED.items():
        if got.get(command) != expected:
            problems.append(
                f"shortcuts.dart: привязки {command} {got.get(command)} != "
                f"{expected} §5.3 - клавиша ведёт не ту команду или потеряна")
    for command in sorted(set(got) - set(SHORTCUT_EXPECTED)):
        problems.append(f"shortcuts.dart: команда {command} вне таблицы §5.3 - "
                        "выдуманная привязка")

    # Глобальные клавиши документа покрыты таблицей (по подписи и Ctrl).
    labels = {(label, control) for _command, _key, control, label in bindings}
    for documented in design_global_keys(doc):
        control = documented.startswith("Ctrl+")
        label = documented[len("Ctrl+"):] if control else documented
        if (label, control) not in labels:
            problems.append(f"DESIGN-UI §5.3 называет {documented!r}, а таблица "
                            "Flutter его не привязывает - клавиша документа молчит")

    # Каждая команда названа в шпаргалке, и наоборот.
    commands = set(dart_app_commands(shortcuts))
    described = set(dart_shortcut_descriptions(shortcuts))
    if commands != set(got):
        problems.append(f"shortcuts.dart: команды {sorted(commands)} != "
                        f"привязанные {sorted(got)} - команда без клавиши")
    if described != commands:
        problems.append(f"shortcuts.dart: подписи {sorted(described)} != "
                        f"команды {sorted(commands)} - шпаргалка потеряет строку")

    # Шпаргалка строится из той же таблицы и закрывается механизмом §3.8.
    help_body = _dart_body(shortcuts, "showShortcutHelp", "shortcuts.dart")
    for needle, reason in (
        ("kShortcutBindings", "шпаргалка не строится из таблицы привязок - "
                              "список скопирован руками"),
        ("DialogScaffold(", "шпаргалка не диалог §3.8 (DialogScaffold)"),
        ("exitName: 'close'", "у шпаргалки нет выхода -close: Escape не закроет"),
    ):
        if needle not in help_body:
            problems.append(f"shortcuts.dart: showShortcutHelp - {reason}")

    # Текстовое поле: символьные команды не перехватываются, Esc - исключение.
    key_body = _dart_body(shortcuts, "_onKey", "shortcuts.dart")
    for needle, reason in (
        ("commandFor(event, control: _controlDown)",
         "команда не читается из таблицы"),
        ("focusInTextField()", "нет проверки фокуса в текстовом поле - ввод "
                               "перехватывался бы как команда"),
        ("command != AppCommand.escape",
         "Esc исключён неверно: только он обязан работать из текстового поля"),
    ):
        if needle not in key_body:
            problems.append(f"shortcuts.dart: _onKey - {reason}")
    field_body = _dart_body(shortcuts, "focusInTextField", "shortcuts.dart")
    for needle, reason in (
        ("primaryFocus", "фокус не читается из FocusManager"),
        ("EditableTextState", "текстовое поле не распознаётся (EditableText)"),
    ):
        if needle not in field_body:
            problems.append(f"shortcuts.dart: focusInTextField - {reason}")

    # Библиотека ведёт команды теми же целями, что кнопки.
    if "ShortcutCommands(" not in library or "onCommand: _command" not in library:
        problems.append("library_view.dart: командный слой не встроен - "
                        "горячие клавиши библиотеки молчат")
    command_body = _dart_body(library, "_command", "library_view.dart")
    segments = _command_segments(command_body)
    for command, call in SHORTCUT_COMMAND_WIRING.items():
        if command not in segments:
            problems.append(f"library_view.dart: _command не ведёт {command}")
        elif call not in segments[command]:
            problems.append(f"library_view.dart: {command} не вызывает {call} - "
                            "горячая клавиша делает не то, что кнопка")
    escape_body = _dart_body(library, "_escape", "library_view.dart")
    for needle, reason in (
        ("_actionsController.isOpen", "открытое меню toolbar не закрывается"),
        ("_columnsController.isOpen", "открытое меню колонок не закрывается"),
        ("_drawerOpen", "выезжающая панель дерева не закрывается"),
        ("_filtersOpen", "панель фильтров не закрывается"),
        ("_resetFilters()", "активный фильтр не сбрасывается"),
    ):
        if needle not in escape_body:
            problems.append(f"library_view.dart: _escape - {reason}")
    reindex_body = _dart_body(library, "_reindex", "library_view.dart")
    for needle, reason in (
        ("_scanRunning", "идущий скан не учитывается"),
        ("queued", "идущая очередь не учитывается"),
        ("_confirmReindex(queued: queued)", "подтверждение не спрашивается"),
        ("_startScan()", "F5 не ведёт к той же цели, что кнопка меню"),
    ):
        if needle not in reindex_body:
            problems.append(f"library_view.dart: _reindex - {reason}")
    confirm_body = _dart_body(library, "_confirmReindex", "library_view.dart")
    for needle, reason in (
        ("DialogScaffold(", "подтверждение не диалог §3.8"),
        ("exitName: 'decline'", "вход подтверждения не на отказ §3.8"),
        ("trap.node('accept')", "у подтверждения нет цели запуска"),
        ("trap.node('decline')", "у подтверждения нет цели отмены"),
    ):
        if needle not in confirm_body:
            problems.append(f"library_view.dart: _confirmReindex - {reason}")
    for needle, reason in (
        ("focusNode: _searchNode", "поле поиска не принимает фокус команды"),
        ("focusNode: _listNode", "область списка не принимает фокус команды"),
        ("'library-list-focus'", "у области списка нет ключа для теста"),
    ):
        if needle not in library:
            problems.append(f"library_view.dart: {reason}")

    # Оболочка окна: `?` открывает шпаргалку поверх вкладок.
    if "ShortcutCommands(" not in app or "onCommand: _globalCommand" not in app:
        problems.append("app.dart: командный слой окна не встроен - `?` не работает")
    global_body = _dart_body(app, "_globalCommand", "app.dart")
    for needle, reason in (
        ("AppCommand.help", "шпаргалка не единственная команда оболочки"),
        ("showShortcutHelp(", "шпаргалка не открывается"),
        ("canPop()", "шпаргалка наслаивается на открытый диалог/плеер"),
    ):
        if needle not in global_body:
            problems.append(f"app.dart: _globalCommand - {reason}")
    return problems


# -- локализация Flutter (l10n): ARB из единого словаря app/i18n.py ---------------

L10N_DIR = ROOT / "ui_flutter" / "lib" / "l10n"
L10N_RU = L10N_DIR / "app_ru.arb"
L10N_EN = L10N_DIR / "app_en.arb"
L10N_YAML = ROOT / "ui_flutter" / "l10n.yaml"
PUBSPEC = ROOT / "ui_flutter" / "pubspec.yaml"
# Кириллица в английском значении - непереведённая подпись (второй язык
# показал бы русский текст); плейсхолдеры - аргументы ICU-подписи.
CYRILLIC = re.compile(r"[\u0400-\u04FF]")
PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def arb_data(path: pathlib.Path) -> dict:
    """ARB как JSON-объект; битый файл назван, а не трейсбеком."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise AssertionError(f"{path.name} не JSON: {error}")
    if not isinstance(data, dict):
        raise AssertionError(f"{path.name}: ARB обязан быть JSON-объектом")
    return data


def arb_messages(data: dict) -> dict[str, str]:
    """Сообщения ARB: @-ключи (метаданные и карта исходных ключей) - не тексты."""
    return {key: value for key, value in data.items() if not key.startswith("@")}


def l10n_config_problems() -> list[str]:
    """l10n.yaml и pubspec включают официальный gen_l10n на нашем источнике."""
    problems: list[str] = []
    if not L10N_YAML.is_file():
        return ["ui_flutter/l10n.yaml не построен: gen_l10n не знает, откуда ARB"]
    text = L10N_YAML.read_text(encoding="utf-8")
    for needle, reason in (
        ("template-arb-file: app_ru.arb",
         "шаблон не app_ru.arb - ключи без перевода не подставятся из ru"),
        ("output-localization-file: app_localizations.dart",
         "выходной файл локализации не назван"),
        ("output-class: AppLocalizations", "класс локализации не назван"),
    ):
        if needle not in text:
            problems.append(f"ui_flutter/l10n.yaml: {reason} ({needle!r})")
    pubspec = PUBSPEC.read_text(encoding="utf-8") if PUBSPEC.is_file() else ""
    if not re.search(r"^flutter:\s*$[\s\S]*?^\s+generate:\s*true\s*$", pubspec, re.M):
        problems.append("ui_flutter/pubspec.yaml: flutter.generate не true - "
                        "gen_l10n не запустится")
    # Сгенерированные AppLocalizations импортируют этих два пакета: без них
    # flutter analyze называет ошибки в чужом коде (факт прогона W6).
    for dep in ("flutter_localizations:", "intl:"):
        if dep not in pubspec:
            problems.append(f"ui_flutter/pubspec.yaml: нет зависимости "
                            f"{dep.rstrip(':')} - AppLocalizations не соберутся")
    return problems


def l10n_generation_problems() -> list[str]:
    """ARB совпадают с генерацией tools/build_flutter_l10n.py байт-в-байт."""
    problems: list[str] = []
    for path, text in l10n_gen.render().items():
        if not path.is_file():
            problems.append(f"{path.relative_to(ROOT)} не построен: "
                            "python tools/build_flutter_l10n.py")
        elif path.read_text(encoding="utf-8") != text:
            problems.append(f"{path.relative_to(ROOT)} не совпадает с "
                            "генерацией tools/build_flutter_l10n.py - ARB "
                            "правил кто-то руками")
    return problems


def l10n_problems(ru: dict | None = None,
                  en: dict | None = None) -> list[str]:
    """ARB Flutter сверены с единым словарём app/i18n.py.

    Проверки: ARB совпадают с генерацией; имена ресурсов ru - все геттеры
    _TEXTS, en - ровно вне RU_ONLY; карта KEY_MAP в каждом ARB возвращает
    исходные ключи; набор плейсхолдеров {…} ru/en одной подписи совпадает;
    в en-значениях нет кириллицы; пустых значений нет. Аргументы ru/en -
    подменённые ARB для guard-тестов; None - файлы репозитория.
    """
    problems: list[str] = []
    if ru is None or en is None:
        problems += l10n_generation_problems()
        if problems:
            return problems
    if ru is None:
        ru = arb_data(L10N_RU)
    if en is None:
        en = arb_data(L10N_EN)
    problems += l10n_config_problems()
    messages_ru = arb_messages(ru)
    messages_en = arb_messages(en)
    key_of = {getter: key for key, getter in l10n_gen.getter_map().items()}
    expected_ru = key_of
    expected_en = {getter: key for getter, key in key_of.items()
                   if key not in i18n.RU_ONLY}

    # Имена ресурсов: ru - весь словарь, en - только переводимые ключи.
    missing = sorted(set(expected_ru) - set(messages_ru))
    extra = sorted(set(messages_ru) - set(expected_ru))
    if missing:
        problems.append(f"ARB ru не содержит ресурсов {missing}: подписи "
                        "словаря потеряны")
    if extra:
        problems.append(f"ARB ru держит ресурсы {extra} вне _TEXTS: подписи "
                        "выдуманы")
    outside = sorted(set(messages_en) - set(messages_ru))
    if outside:
        problems.append(f"ARB en держит ресурсы {outside} вне ru: второй язык "
                        "переводит то, чего нет в шаблоне")
    missing_en = sorted(getter for getter in messages_ru
                        if getter not in messages_en
                        and key_of.get(getter) not in i18n.RU_ONLY)
    if missing_en:
        problems.append(f"ARB en не переводит {missing_en}, хотя эти ключи не "
                        "в i18n.RU_ONLY: второй язык показал бы русский текст")
    translated_ru_only = sorted(getter for getter in messages_en
                                if key_of.get(getter) in i18n.RU_ONLY)
    if translated_ru_only:
        problems.append(f"ARB en переводит ключи i18n.RU_ONLY "
                        f"{translated_ru_only}: список и файл разошлись")

    # Карта исходных ключей: нормализация имён ресурсов не теряет словарь.
    for name, data, expected in (("ru", ru, expected_ru),
                                 ("en", en, expected_en)):
        got = data.get(l10n_gen.KEY_MAP)
        if not isinstance(got, dict):
            problems.append(f"ARB {name}: нет карты {l10n_gen.KEY_MAP} - "
                            "исходные ключи после нормализации потеряны")
            continue
        if got != expected:
            lost = sorted(set(expected) - set(got))
            invented = sorted(set(got) - set(expected))
            renamed = sorted(getter for getter in set(got) & set(expected)
                             if got[getter] != expected[getter])
            problems.append(f"ARB {name}: карта {l10n_gen.KEY_MAP} расходится с "
                            f"getter_map() (нет {lost}, лишние {invented}, "
                            f"не те ключи {renamed})")

    # Плейсхолдеры одной подписи на двух языках - одни и те же аргументы.
    for getter in sorted(set(messages_ru) & set(messages_en)):
        ru_ph = set(PLACEHOLDER.findall(messages_ru[getter]))
        en_ph = set(PLACEHOLDER.findall(messages_en[getter]))
        if ru_ph != en_ph:
            problems.append(f"{getter}: плейсхолдеры ru {sorted(ru_ph)} != en "
                            f"{sorted(en_ph)} - аргументы подписи разойдутся")

    # Английский текст действительно английский: кириллица = непереведённое.
    for getter, value in messages_en.items():
        found = CYRILLIC.search(value)
        if found:
            short = value if len(value) <= 60 else value[:57] + "..."
            problems.append(f"ARB en {getter}: кириллица в {short!r} - второй "
                            "язык показал бы русский текст")

    # Пустое значение - потерянная подпись, а не «ничего».
    for name, messages in (("ru", messages_ru), ("en", messages_en)):
        empty = sorted(key for key, value in messages.items()
                       if not isinstance(value, str) or not value.strip())
        if empty:
            problems.append(f"ARB {name}: пустые значения {empty} - подпись "
                            "потеряна молча")
    return problems


# Подписи, уже показанные окном через AppLocalizations: файл -> геттеры
# gen_l10n, которые обязаны читаться в тексте файла. Значения констант
# сверяют таблицы выше (i18n / канон); здесь - что окно читает словарь, а не
# только русскую константу: перевод не потерян молча.
L10N_CONSUMED = {
    "tabs.dart": (
        "tabLibrary", "tabSync", "tabQueue", "tabSettings",
        "adultSite", "adultTabNote", "toastAdultHidden",
    ),
    "app.dart": (
        "dlgAdultTitle", "dlgAddAdultText", "dlgAdultCheck", "toastAdultDenied",
    ),
    "serve_card.dart": (
        "serveRefresh", "servePending", "pairBegin", "pairSubmit",
        "pairCodePh", "pairCodeLabel", "pairNote", "pairRunning", "pairDown",
        "pairAddress", "pairMode", "pairConsentOn", "pairConsentOff",
        "pairAllowNone", "pairKeys", "pairKeysNone", "pairRevoke",
        "pairCodeActive", "pairCodeNone", "pairCodeExpires", "pairCodeDigits",
        "pairCodeWords", "pairAttempts", "accessGranted", "pairPairing",
        "httpPairEmpty", "httpTokensRevoked", "exposeTitle",
        "exposeText", "exposeDpi", "exposeCheck", "exposeDenied",
        "httpPairCodeLocal", "httpExposeConsent", "accessUnknown",
        "httpPairing",
    ),
    "access.dart": ("httpScope",),
    "api_client.dart": ("httpBadJson",),
    "people_view.dart": (
        "dlgAdultTitle", "dlgAdultText", "dlgAdultCheck", "btnStop",
    ),
    "person_detail.dart": ("btnStop",),
}


def l10n_usage_problems(files: dict[str, str] | None = None) -> list[str]:
    """Окно действительно читает словарь gen_l10n, а не только объявляет его.

    Каждая подпись, у которой есть i18n-ключ и которая сверяется таблицами
    выше, обязана читаться в своём файле геттером AppLocalizations
    (`l10n.<getter>`): русская константа остаётся fallback, но на втором
    языке окно показывает перевод. app.dart обязан провести локаль из
    настройки `language` и делегаты gen_l10n - иначе словарь не поднимется
    вовсе. files - подменённые тексты для guard-тестов.
    """
    overrides = files or {}
    problems: list[str] = []

    def source(name: str) -> str | None:
        if name in overrides:
            return overrides[name]
        path = LIB / name
        return path.read_text(encoding="utf-8") if path.is_file() else None

    known = set(l10n_gen.getter_map().values())
    for name, getters in L10N_CONSUMED.items():
        text = source(name)
        if text is None:
            problems.append(f"{name} не построен: перевод окна словарём потерян")
            continue
        for getter in getters:
            if getter not in known:
                problems.append(f"{name}: геттер {getter} не из getter_map() - "
                                "сверка перевода потеряла источник словаря")
            elif not re.search(rf"l10n\.{getter}\b", text):
                problems.append(f"{name}: {getter} не читается из "
                                "AppLocalizations - подпись осталась только "
                                "русской константой")
    app_text = source("app.dart")
    if app_text is None:
        problems.append("app.dart не построен: локаль окна не проведена")
    else:
        for needle, reason in (
            ("locale: localeOfSettings(",
             "локаль окна не берётся из настройки language (i18n.dart)"),
            ("localizationsDelegates: AppLocalizations.localizationsDelegates",
             "делегаты gen_l10n не подключены - AppLocalizations не поднимется"),
            ("supportedLocales: AppLocalizations.supportedLocales",
             "supportedLocales не из gen_l10n - язык en не поддержится"),
        ):
            if needle not in app_text:
                problems.append(f"app.dart: {reason}")
    # Каждый локализованный геттер файла `_L10n` читает ресурс словаря, а не
    # выдуманное имя: `_L10n.x` объявлен в этом же файле и его тело называет
    # `l10n.<getter>` из getter_map(). Это держит перевод всех экранов, а не
    # только названных в L10N_CONSUMED.
    for path in sorted((ROOT / "ui_flutter" / "lib").glob("*.dart")):
        text = source(path.name)
        if text is None:
            continue
        used = set(re.findall(r"_L10n\.(\w+)", text))
        if not used:
            continue
        helper = re.search(r"abstract final class _L10n \{(.*?)\n\}", text, re.S)
        declared: dict[str, str] = {}
        if helper:
            for m in re.finditer(r"static String get (\w+) => [^;]*?l10n\.(\w+)",
                                 helper.group(1)):
                declared[m.group(1)] = m.group(2)
        missing = sorted(used - set(declared))
        if missing:
            problems.append(f"{path.name}: _L10n.{missing[0]} не объявлен в "
                            "файле - подпись не прочитается словарём")
        for local, getter in declared.items():
            if getter not in known:
                problems.append(f"{path.name}: _L10n.{local} читает "
                                f"l10n.{getter}, которого нет в getter_map() - "
                                "перевод потерял источник словаря")
    return problems


def literal_problems(lib: pathlib.Path = LIB) -> list[str]:
    """Production-код Flutter не держит литералов цвета, размера и длительности.

    Стенд (main.dart и spike-файлы) под проверкой не стоит: его геометрия
    названа в docs/FLUTTER-TRANSITION.md §9 и в README, это мерка, а не токен.
    """
    problems = []
    for name in PRODUCTION_FILES:
        path = lib / name
        if not path.is_file():
            problems.append(f"{name} не построен: production-код темы и экрана "
                            "потерян")
            continue
        if path.name == "theme_tokens.dart":
            continue
        text = path.read_text(encoding="utf-8")
        if path.name == "sas_panel.dart":
            # Цвета SAS-иконок - данные протокола (sas._ICON_COLORS), а не
            # палитра окна. Исключается РОВНО блок kSasIconColors: его
            # значения сверяет sas_problems с Python-каноном, поэтому
            # ослабления правила нет - остальной hex всё равно откажет.
            block = re.search(r"kSasIconColors\s*=\s*<int>\[.*?\]", text,
                              flags=re.S)
            if block:
                text = text[:block.start()] + text[block.end():]
        for match in HEX_LITERAL.finditer(text):
            problems.append(f"{path.name}: hex-литерал {match.group(0)} - роль "
                            "должна читаться из токенов темы")
        for match in SIZE_LITERAL.finditer(text):
            problems.append(f"{path.name}: размер написан числом "
                            f"({match.group(0)}) - читается из kMetrics или из "
                            "настройки (ThemeIdentity)")
        for match in DURATION_LITERAL.finditer(text):
            problems.append(f"{path.name}: длительность написана числом "
                            f"({match.group(0)}) - читается из kMetrics или из "
                            "канонного POLL_MS")
        names = set(ROLE_CALL.findall(text))
        known = {name.lstrip("-") for name in themes.PALETTE_VARS}
        unknown = sorted(names - known)
        if unknown:
            problems.append(f"{path.name}: имена ролей вне реестра {unknown}")
        for role_name in sorted(names):
            for theme_id in themes.ids():
                roles = {key.lstrip("-") for key in themes.css_vars(theme_id)}
                if role_name not in roles:
                    problems.append(f"{path.name}: роль {role_name} не в теме "
                                    f"{theme_id} - часть окна потеряет цвет")
    return problems


def contract_problems() -> list[str]:
    """Проводка вызовов фасада: `{}` без аргумента, `[аргумент]` с аргументом.

    Канонный источник - ui_src/app.js:547 и app/http/server.py: _body; Dart
    обязан повторять ту же форму, иначе два клиента одного бэкенда шлют разное.
    """
    problems = []
    client = LIB / "api_client.dart"
    if not client.is_file():
        return ["ui_flutter/lib/api_client.dart не построен: транспорт к --serve "
                "проверен стендом W0, а не кодом репозитория"]
    text = client.read_text(encoding="utf-8")
    if not JS_BODY_CANON.search(text):
        problems.append("api_client.dart: форма тела не совпадает с канонной "
                        "({} когда аргумента нет, [аргумент] когда есть) - "
                        "ui_src/app.js:547")
    js = (ROOT / "ui_src" / "app.js").read_text(encoding="utf-8")
    if "(arg === undefined || arg === null) ? \"{}\"" not in js:
        problems.append("ui_src/app.js: канонная форма тела не найдена - "
                        "сверка не имеет источника")
    field = next(item for item in settings_schema.FIELDS if item["key"] == "theme")
    ids_in_dart = parse(TOKENS.read_text(encoding="utf-8"))["ids"]
    if [choice[0] for choice in field["choices"]] != ids_in_dart:
        problems.append(f"choices поля theme ({[choice[0] for choice in field['choices']]}) "
                        f"!= порядок тем в Flutter ({ids_in_dart}): настройка "
                        "не применится к Flutter-окну")
    return problems


# -- Stashroom (W3d): второй клиент того же сервера ------------------------------

STASHROOM_FILE = LIB / "stashroom_connect.dart"


def stashroom_problems(connect_text: str | None = None) -> list[str]:
    """Клиент Stashroom сверен с бэкендом: право чтения, профиль и привязка.

    Профиль клиента - `%APPDATA%\\Stashroom` (docs/FLUTTER-TRANSITION.md §2),
    не профиль сервера `%LOCALAPPDATA%\\Omnistash`: адрес и путь строятся из
    APPDATA и имени продукта. Право `read` - имя из SCOPES, а не выдуманное
    клиентом. Привязка - тот же `POST /pair`, что у окна (ApiClient.pair),
    ключ и пин не печатаются toString (SEC-3), а сессия запечатана DPAPI.
    """
    if connect_text is None:
        if not STASHROOM_FILE.is_file():
            return ["stashroom_connect.dart не построен: клиент Stashroom (W3d) "
                    "отсутствует - подключение и профиль не сверены"]
        connect_text = STASHROOM_FILE.read_text(encoding="utf-8")
    problems: list[str] = []
    read_scope = dart_text_constant(connect_text, "kStashroomReadScope",
                                   "stashroom_connect.dart")
    if read_scope not in scopes.SCOPES:
        problems.append(f"право чтения Stashroom {read_scope!r} не из SCOPES "
                        f"{scopes.SCOPES} - сервер такого права не знает")
    else:
        expected = scopes.scope_for("get_initial")
        if expected is not None and read_scope != expected:
            problems.append(f"право чтения Stashroom {read_scope!r} != SCOPE_OF "
                            f"get_initial {expected!r}: /whoami и список "
                            "открывались бы под разными правами")
    profile = _dart_body(connect_text, "stashroomProfileDir",
                         "stashroom_connect.dart")
    if "env['APPDATA']" not in profile:
        problems.append("stashroomProfileDir не читает APPDATA - профиль "
                        "клиента потерян или угадан")
    if "env['LOCALAPPDATA']" in profile:
        problems.append("stashroomProfileDir читает LOCALAPPDATA - это профиль "
                        "сервера, клиент и сервер разные продукты (§2)")
    if "kStashroomAppName" not in profile:
        problems.append("stashroomProfileDir строит путь не из имени продукта - "
                        "два имени разошлись бы")
    if "kStashroomSessionFile" not in _dart_body(
            connect_text, "stashroomSessionPath", "stashroom_connect.dart"):
        problems.append("stashroomSessionPath не читает имя файла сессии из "
                        "константы - путь выдуман второй раз")
    if "facade.pair(code)" not in connect_text:
        problems.append("экран подключения не зовёт POST /pair - привязка "
                        "клиента потеряна")
    elif "pair(" not in (LIB / "api_client.dart").read_text(encoding="utf-8"):
        problems.append("api_client.dart не имеет pair() - вызов клиента не "
                        "имеет транспорта")
    if ("CryptProtectData" not in connect_text
            or "CryptUnprotectData" not in connect_text):
        problems.append("сессия Stashroom не запечатана DPAPI - ключ лежал бы "
                        "открытым текстом в %APPDATA%")
    if re.search(r"toString\(\)[^;]*\$(?:token|pin)", connect_text):
        problems.append("toString Stashroom печатает ключ или пин (SEC-3)")
    return problems


def problems() -> list[str]:
    """Все сверки одним списком; каждая строка называет причину."""
    if not TOKENS.is_file():
        return generation_problems()
    parsed = parse(TOKENS.read_text(encoding="utf-8"))
    out = generation_problems()
    out += registry_problems(parsed)
    out += metrics_problems(parsed)
    out += literal_problems()
    out += status_roles_problems()
    out += contract_source_problems()
    out += sortable_columns_problems()
    out += tabs_problems()
    out += settings_problems()
    out += contract_problems()
    out += card_problems()
    out += grid_problems()
    out += toolbar_problems()
    out += bulk_texts_problems()
    out += payload_problems()
    out += tiles_problems()
    out += dialog_mechanism_problems()
    out += route_problems()
    out += canon_texts_problems()
    out += serve_problems()
    out += storages_problems()
    out += ffmpeg_problems()
    out += account_problems()
    out += refresh_problems()
    out += queue_problems()
    out += sync_problems()
    out += first_run_problems()
    out += tree_problems()
    out += library_filter_problems()
    out += library_parity_problems()
    out += group_problems()
    out += add_problems()
    out += disk_ops_problems()
    out += native_problems()
    out += peers_problems()
    out += sas_problems()
    out += adult_shell_problems()
    out += platform_problems()
    out += people_problems()
    out += shortcut_problems()
    out += stashroom_problems()
    out += token_usage_problems()
    out += veil_problems(parsed)
    out += l10n_problems()
    out += l10n_usage_problems()
    return out


def main(argv: list[str]) -> int:
    found = problems()
    if found:
        print("отказ mirror-стража токенов темы:", file=sys.stderr)
        for line in found:
            print("  ", line, file=sys.stderr)
        return 1
    parsed = parse(TOKENS.read_text(encoding="utf-8"))
    if "--verbose" in argv:
        print(f"тем {len(parsed['ids'])}, ролей на тему "
              f"{len(themes.PALETTE_VARS)}, метрик {len(parsed['metrics'])}, "
              f"контрастных пар {len(parsed['pairs'])}")
        return 0
    print("токены Flutter совпадают с app/themes.py, ui_src/app.css и "
          f"списком тем настроек ({len(parsed['ids'])} тем, "
          f"{len(parsed['metrics'])} метрик, {len(parsed['pairs'])} пар, "
          f"veil {len(parsed['veils'])} тем); колонки ({len(js_list_columns())}) "
          f"и табы ({len(js_tab_labels())}) сверены с ui_src/app.js, ORDER_COLS "
          f"app/repo.py и схемой настроек; карточка: подписей "
          f"{len(js_card_labels())}, действий {len(js_action_labels())}, "
          "права целей сверены с app/http/scopes.py, /whoami и /watch/ - с "
          "ui_src/app.js и app/http/server.py; грид: колонок ячеек "
          f"{len(js_all_list_cols())} с весами wide/narrow и breakpoint "
          "900px, панель целей: канонных "
          f"{len(js_sel_bar_targets())} (построенные и названные с волной), "
          "проводки bulk_* и whitelist пометок сверены с app/gui.py и "
          "app/repo.py, механизмы диалогов §3.8 сверены с dialogExit и "
          "dialogEnter из ui_src/app.js; плитки: рядов TILE "
          f"{len(js_tile_sizes(JS.read_text(encoding='utf-8')))} с чисел app.js, "
          "лимиты батча/кэша и коалесинг сверены с app.js и THUMB_BATCH_LIMIT бэка, "
          "формула колонок и 44 px play - с app.css, подписи плитки и ряда вида - с "
          "tileHtml и index.html, ключи и choices view_mode/tile_size - со схемы "
          "настроек, проводка get_thumbs (ids/thumbs, has_thumb, LRU, право read) - "
          "с app.js, repo.py, gui.py и scopes, тексты отказов бэка в клиенте не "
          "дублируются; карточка настроек (W3 шаг 1): полей "
          f"{len(settings_schema.FIELDS)} зеркало сверено со схемой (ключ, тип, "
          "секция, подпись, список значений, границы, дефолты), виджетов "
          f"{len(dart_settings_widgets(SETTINGS_FILE.read_text(encoding='utf-8')))} "
          "заглушки названы с волной, hidden не рисуются, секреты под флагом "
          "и право записи подписано до запроса; карточка доступа (W3b шаг 2): "
          f"подписей {len(SERVE_TEXT_KEYS)} сверено с i18n (выдуманных строк нет), "
          "caption по порядку serveCaption канона, целей "
          f"{len(SERVE_TARGETS)} под право "
          f"{dart_text_constant(SERVE_FILE.read_text(encoding='utf-8'), 'kServeScope', 'serve_card.dart')}, "
          f"окно-только целей {len(scopes.WINDOW_ONLY)} гейтится по человеку у сервера с "
          "текстом WINDOW_REASON (§5, §7), привязка - тот же POST /pair без ключа "
          "телом [{code}], адрес «у этой машины» - тот же LOOPBACK_HOSTS, согласие "
          f"- галка до «Принять» (§3.8), значений токенов на экране нет (§8); карточка "
          f"хранилищ (W3b шаг 3): подписей {len(STORAGE_TEXT_KEYS) + len(STORAGE_JS_TEXTS) + len(STORAGE_JS_LABELS)} "
          f"сверено со словарём и строками app.js, целей "
          f"{len(dart_string_list(STORAGES_FILE.read_text(encoding='utf-8'), 'kStorageWriteTargets', 'storages_card.dart'))} "
          f"под право "
          f"{dart_text_constant(STORAGES_FILE.read_text(encoding='utf-8'), 'kStorageScope', 'storages_card.dart')} "
          f"и целей чтения под {dart_text_constant(STORAGES_FILE.read_text(encoding='utf-8'), 'kStorageReadScope', 'storages_card.dart')}, "
          "проводка {id, enabled} / {id, path} / {id, keep_trace} / {path}, пустой "
          "путь назван до запроса, отвязка спрашивает подсчёт до разрушительной "
          "цели, вход диалога - «Отклонить» (§3.8), проводника папки нет (§2, §4), "
          "непрочитанный список назван подписью, а не «Хранилищ нет» (§8); карточка "
          f"ffmpeg (W3b шаг 4): подписей {len(FFMPEG_JS_TEXTS)} сверено со строками "
          f"app.js и index.html, фаз {len(FFMPEG_PHASE_LABELS)} по канонному "
          "словарю, шапка оверлея по фрагментам канона (GPL не вшиваем, §3.7), "
          f"целей 2 под право "
          f"{dart_text_constant(FFMPEG_FILE.read_text(encoding='utf-8'), 'kFfmpegScope', 'ffmpeg_card.dart')} "
          "и ход читается из poll (поле ffmpeg) по канонному интервалу; установка "
          "идёт только по явному нажатию, остановка - отдельная цель, отказ и успех "
          "названы текстом, вход оверлея - «Закрыть» (§3.8); карточка аккаунтов "
          f"(W3b шаг 5): подписей {len(ACCOUNT_JS_TEXTS)} сверено со строками app.js "
          f"и index.html, фрагментов канона "
          f"{sum(len(v) for v in ACCOUNT_CANON_FRAGMENTS.values())} (окна входа нет, "
          "§2), целей "
          f"{len(dart_string_list(ACCOUNT_FILE.read_text(encoding='utf-8'), 'kAccountTargets', 'account_card.dart'))} "
          f"под право "
          f"{dart_text_constant(ACCOUNT_FILE.read_text(encoding='utf-8'), 'kAccountScope', 'account_card.dart')}, "
          "список читается из poll полем account, вход начинается только по явном "
          "нажатии и не возвращается окнами NATIVE, куки - содержимым в запросе, "
          "значения токенов не печатаются (§8), вход оверлея - «Закрыть» (§3.8); карточка "
          f"метаданных (W3b шаг 6): подписей {len(REFRESH_JS_TEXTS)} сверено со строками "
          "app.js и index.html, целей 2 под право "
          f"{dart_text_constant(REFRESH_FILE.read_text(encoding='utf-8'), 'kRefreshScope', 'refresh_card.dart')}, "
          "ход читается из poll полем refresh по канонному интервалу, «Остановить» "
          "видна только у идущего обхода, отказ бэкенка не дублируется текстом "
          "клиента, сводка печатается текстом ответа (§8); карточка участников "
          f"(W3c: шаг 1, SAS - шаг 2, каталоги - шаг 3, wormhole - шаг 4): подписей {len(PEER_JS_TEXTS)} сверено со plain-текстом "
          "app.js и index.html (разметка канона не печатается), цели 13 сверены "
          f"с SCOPE_OF (панель под {dart_text_constant(PEERS_FILE.read_text(encoding='utf-8'), 'kPeerScope', 'peers_card.dart')}, "
          f"установка wormhole под {dart_text_constant(PEERS_FILE.read_text(encoding='utf-8'), 'kPeerSetupScope', 'peers_card.dart')}, "
          f"запись ника под {dart_text_constant(PEERS_FILE.read_text(encoding='utf-8'), 'kPeerSaveScope', 'peers_card.dart')}, "
          f"legal_accept под {dart_text_constant(PEERS_FILE.read_text(encoding='utf-8'), 'kPeerLegalScope', 'peers_card.dart')}) "
          "через гейт права до запроса (§4), формы тел сверены с app/gui.py, "
          "app/api/mesh_catalog.py и app/api/wormhole.py, обе пустые ветки поиска и пустота каталогов "
          "названы отдельно (§8), wormhole читает статус при открытии и ставится только по согласию (§3.7), подтверждения ведут "
          "вход на «Отклонить», отчёт - на «ОК» (§3.8); SAS-сверка сверена с "
          "app/mesh/sas.py (форматы и подписи, формы/цвета иконок по индексам, "
          "проводка trust_sas_begin {addr, method} и trust_sas_confirm {pubkey} "
          "под mesh, отмена не подтверждает); остатков нет: капшоны и список "
          "непостроенных целей пусты (§8); вкладка синхронизации (W6): подписей "
          f"{len(SYNC_JS_TEXTS) + len(SYNC_HTML_TEXTS)} сверено с каноном, целей "
          f"{len(SYNC_TARGETS)} под sources, поля источников/хода/журнала/"
          "расписания сверены с app/api/queue_sync.py, app/repo.py и "
          "app/schedule.py, непрочитанное названо; первый запуск (W6): диалог "
          "AUP и оверлей хранилища сверены с app.js/index.html, legal_accept "
          "под queue, storage_add под sources; дерево библиотеки и панель папки "
          f"(W6): областей {len(repo_scope_types())} сверено со scope list_videos, "
          f"ключей снимка {len(repo_tree_keys())} - с repo.tree, целей папки "
          f"{len(TREE_TARGET_BODIES)} под право "
          f"{dart_text_constant(TREE_FILE.read_text(encoding='utf-8'), 'kCollectionScope', 'library_tree.dart')}, "
          "непрочитанное дерево названо (не пустые группы); музыкальная "
          "группировка: метки строки сверены с AUDIO_TAG_KEYS app/repo.py, "
          "сериалы не группируются, объём подписан «показано X из Y», "
          "недогруженная группа - «N+», действия заголовка (выбор группы, "
          "«В коллекцию…») сверены, состав группы для папки разрешает сервер "
          "(collection_edit add_group -> repo.group_ids) с гейтом 18+ и без "
          "пропавших строк; "
          "флоу добавления и "
          f"скан (W6): текстов канона {len(ADD_JS_TEXTS)} + i18n "
          f"{len(ADD_I18N_TEXTS)}, целей добавления {len(ADD_TARGETS)} под queue "
          f"и скана {len(SCAN_TARGETS)} под sources, поля add_flow/scan сверены "
          "с app/api/add.py, scan.py и core.py, непрочитанное названо; "
          "операции с диском (W6): переупаковка, перенос, сверка и дубликаты "
          f"сверены с app.js/index.html, целей {sum(len(t) for t in DISK_TARGETS.values())} "
          "под права app/http/scopes.py, поля poll и формы тел - с "
          "app/api/transfer.py, verify.py и app/gui.py, разрушительные шаги - "
          "через подтверждение §3.8; "
          "локализация: ARB ru "
          f"{len(arb_messages(arb_data(L10N_RU)))} / en "
          f"{len(arb_messages(arb_data(L10N_EN)))} ресурсов сверены со словарём "
          "app/i18n.py (геттеры gen_l10n, исходные ключи - в "
          f"{l10n_gen.KEY_MAP}); экран «Люди» и карточка человека (L2.4): "
          f"подписей словаря {len(PEOPLE_TEXT_KEYS)}, клиентских строк "
          f"{len(PEOPLE_CLIENT_ONLY) + len(PERSON_CLIENT_ONLY)}, целей "
          f"{len(PEOPLE_TARGETS)} сверено с SCOPE_OF app/http/scopes.py, "
          "право подписано до запроса, гейт 18+ по adult_ok (кроп взрослого "
          "не запрашивается), вход - из карточки лиц, фильтр библиотеки шлёт "
          "person_ids/person_mode; командный слой (L2 UX): привязок "
          f"{len(dart_shortcut_bindings(SHORTCUT_FILE.read_text(encoding='utf-8')))} "
          "сверено с §5.3, шпаргалка строится из таблицы и закрывается §3.8, "
          "ввод в текстовом поле не перехватывается (кроме Esc)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
