---
title: "W6: леджер канона ui_src"
tags: [area/product, kind/report, status/current]
updated: 2026-12-13
aliases: [W6-CANON-LEDGER, Леджер канона]
---

# W6: леджер канона ui_src

Удаление `ui_src/app.js` и `ui_src/index.html` снимает канон, на который
ссылаются mirror-страж (`tools/check_flutter_mirror.py`, десятки групп
`*_problems`) и тест-модули окна. Леджер - таблица судьбы каждой группы
проверок: ни одна проверка не пропадает молча, и каждая строка называет,
что с ней станет и почему.

- волна: W6
- канон: `ui_src/app.js`, `ui_src/index.html` (удаляются)
- счётчик retire: 0

## Формат и правила

Колонки: `id | что проверяет | якорь | судьба | замена | причина`.

- `G-<имя>` - группа `*_problems` из `tools/check_flutter_mirror.py`;
  `T-<модуль>` - тест-модуль из `tests/`. Каждая группа и каждый модуль,
  читающий `app.js`/`index.html`, покрыты ровно одной строкой.
- Якорь - `app.js:<строка>`, `index.html:<строка>` или имя функции сверки.
  Пока канон на месте, строка якоря обязана существовать в файле.
- `pending` - решение ещё не принято, допустим только пока
  `ui_src/app.js` существует.
- `retarget` - проверка переписана на тест; замена - имя теста
  (`файл.py` или `файл.py::Класс.метод`) в `tests/` или `ui_flutter/test/`.
- `fixture` - проверка переезжает на снимок канона; замена - ключ JSON из
  `docs/w6_canon_fixtures.json`, `tests/fixtures/w6_canon/*.json` или
  `tests/canon/*.json`. Сейчас существует только `tests/canon/*.json`
  (`ui_texts.json`); первые два пути - **будущие**: появятся, когда начнётся
  перенос проверок на снимки.
- `widget` - проверка становится widget-тестом Flutter-окна; замена - имя
  теста в `ui_flutter/test/`.
- `retire` - проверка снимается осознанно: замена «нет», причина обязана
  назвать, что её заменило, и подпись волны (`W6...`).
- Счётчик retire в шапке равен числу retire-строк. Поднять его можно только
  вместе с решением по строке: рост без решения - красный.
- `python tools/w6_canon_ledger.py --check` проверяет таблицу,
  `--report` печатает сводку до/после удаления канона.

Grep по `tests/` (`app.js|index.html`) даёт 24 модуля - все названы строками
`T-`; новый модуль, сославшийся на канон, `--check` не пропустит без строки.

## Группы mirror-стража (tools/check_flutter_mirror.py)

| id | что проверяет | якорь | судьба | замена | причина |
|----|---------------|-------|--------|--------|---------|
| G-registry_problems | Ассет против реестра тем app/themes.py: роли, подписи, флаги, пары. | registry_problems | pending | нет | к решению |
| G-metrics_problems | Метрики в Dart против :root в ui_src/app.css (DESIGN-UI §2). | metrics_problems | pending | нет | к решению |
| G-status_roles_problems | Карта статусов Flutter совпадает с CSS (тот же источник правды). | status_roles_problems | pending | нет | к решению |
| G-contract_source_problems | Форма ответа списка и размеры страниц/опроса сверяются с источниками. | contract_source_problems | pending | нет | к решению |
| G-sortable_columns_problems | Колонки Flutter сверены с ui_src/app.js и с белым списком сервера. | sortable_columns_problems | pending | нет | к решению |
| G-tabs_problems | Табы Flutter сверены с TAB_RU; заглушки называют, а не молчат. | tabs_problems | pending | нет | к решению |
| G-adult_problems | Взрослая вкладка Flutter сверена с каноном (W6-параллель). | adult_problems | pending | нет | к решению |
| G-adult_shell_problems | Оболочка (app.dart) сверена с гейтом взрослой вкладки (W6-параллель). | adult_shell_problems | pending | нет | к решению |
| G-settings_problems | Dart-зеркало карточки настроек сверено с app/settings_schema.py: ключ, тип, секция, подпись, список значений, границы и дефолты. | settings_problems | pending | нет | к решению |
| G-card_problems | Карточка Flutter сверена с JS-каноном, сервером и реестром полей. | card_problems | pending | нет | к решению |
| G-route_problems | GET /whoami и GET /watch/<id>: тот же путь, что у браузерного клиента и сервера; тексты отказа - из словаря бэкенда. | route_problems | pending | нет | к решению |
| G-canon_texts_problems | Тексты канона карточки (нет хранилищ, нет носителя, ответ очереди) - те же строки, что печатает ui_src/app.js. | canon_texts_problems | pending | нет | к решению |
| G-serve_problems | Карточка «Доступ по HTTPS» (W3b, шаг 2) сверена с каноном: подписи - i18n, порядок caption - serveCaption из app.js, право целей - SCOPE_OF. | index.html:624 | pending | нет | к решению |
| G-storages_problems | Карточка хранилищ (W3b, шаг 3) сверена с каноном: подписи - словарь бэкенда и строки ui_src/app.js, право мутаций - SCOPE_OF storage_*. | storages_problems | pending | нет | к решению |
| G-ffmpeg_problems | Карточка ffmpeg (W3b, шаг 4) сверена с каноном: подписи состояния и фаз - строки ui_src/app.js, шапка оверлея - те же слова без HTML. | app.js:2180 | pending | нет | к решению |
| G-account_problems | Карточка аккаунтов (W3b, шаг 5) сверена с каноном: подписи строки, фаз OAuth и кнопок оверлея - строки ui_src/app.js и index.html. | app.js:2256 | pending | нет | к решению |
| G-refresh_problems | Карточка метаданных (W3b, шаг 6) сверена с каноном: подписи поля и хода - строки ui_src/app.js, «Остановить» - index.html. | app.js:5030 | pending | нет | к решению |
| G-queue_problems | Вкладка «Очередь» (W6) сверена с каноном и бэкендом. | queue_problems | pending | нет | к решению |
| G-sync_problems | Вкладка «Синхронизация» (W6) сверена с каноном и бэкендом. | sync_problems | pending | нет | к решению |
| G-first_run_problems | Первый запуск (W6) сверен с каноном: AUP-диалог и оверлей хранилища. | first_run_problems | pending | нет | к решению |
| G-tree_problems | Дерево библиотеки и панель папки (W6) сверены с каноном и бэкендом. | index.html:91 | pending | нет | к решению |
| G-library_parity_problems | Поиск, фильтры и счётчики шапки библиотеки (W6) сверены с каноном и бэкендом. | library_parity_problems | pending | нет | к решению |
| G-library_filter_problems | Редактор медиатеки (Б6c) сверен со спецификацией фильтра и правами. | library_filter_problems | pending | нет | к решению |
| G-people_problems | Экран «Люди» и карточка человека (L2.4) сверены с каноном: тексты - со словарём app/i18n.py, право каждой цели - со SCOPE_OF, формы тел - с app/api/faces.py, гейт 18+ и фильтр person_ids/person_mode библиотеки. | people_problems | pending | нет | к решению |
| G-shortcut_problems | Командный слой клавиш (L2) сверён с DESIGN-UI §5.3: таблица привязок, подписи, проводки, подавление в текстовом поле, §3.8 шпаргалки. | shortcut_problems | pending | нет | к решению |
| G-stashroom_problems | Клиент Stashroom (W3d) сверён с бэкендом: право read, профиль %APPDATA%\Stashroom, pair через ApiClient, DPAPI, секреты не в toString. | stashroom_problems | pending | нет | к решению |
| G-group_problems | Группировка медиатеки по артисту/альбому (L1.1) сверена: ключи меток из format_json, подписи групп, честная подпись «показано X из Y», переключатель в фильтрах. | group_problems | pending | нет | к решению |
| G-add_problems | Флоу добавления источника и полоса скана (W6) сверены с каноном. | app.js:5713 | pending | нет | к решению |
| G-disk_ops_problems | Операции с диском (W6) сверены с каноном: подписи - строки ui_src/app.js и index.html, цели и права - app/http/scopes.py. | app.js:2363 | pending | нет | к решению |
| G-native_problems | Нативные цели окна (W6) сверены с app/paths.py и scopes.NATIVE. | native_problems | pending | нет | к решению |
| G-peers_problems | Карточка участников (W3c) сверена с каноном: подписи диалога, статусной строки, устройства, поиска, каталогов и wormhole. | app.js:7406 | pending | нет | к решению |
| G-sas_problems | SAS-сверка (W3c шаг 2) сверена с каноном app/mesh/sas.py. | sas_problems | pending | нет | к решению |
| G-grid_problems | Ячейки строки сверены с канонным составом колонок и их числами. | grid_problems | pending | нет | к решению |
| G-toolbar_problems | Построенные цели панели сверены с канонным рядом `sel-bar`. | toolbar_problems | pending | нет | к решению |
| G-bulk_texts_problems | Тексты панели, диалогов и сводок - те же строки канона (app.js и index.html): клиент не выдумывает слова. | app.js:1476 | pending | нет | к решению |
| G-payload_problems | Проводки массовых целей: ключи запроса - те же, что читает сервер, и право подписывается до вызова. | app.js:1669 | pending | нет | к решению |
| G-tiles_problems | Плитки и вид библиотеки (W2, шаг 4б) против канона и бэка. | app.js:34 | pending | нет | к решению |
| G-dialog_mechanism_problems | Механизм диалога §3.8 потребляется так же, как канон: выход по «-decline»/«-close», Enter и Escape, disabled пропускаются. | app.js:4796 | pending | нет | к решению |
| G-platform_problems | Вкладки площадок и каталог (W6, Ш1.7) сверены с каноном. | platform_problems | pending | нет | к решению |
| G-token_usage_problems | Новые токены (veil, кольцо фокуса) реально потребляются экранами. | token_usage_problems | pending | нет | к решению |
| G-veil_problems | Подложка диалога: ARGB каждой темы совпадает с --veil из реестра тем. | veil_problems | pending | нет | к решению |
| G-generation_problems | Ассет совпадает с генерацией байт-в-байт (детерминированный вывод). | generation_problems | pending | нет | к решению |
| G-l10n_config_problems | l10n.yaml и pubspec включают официальный gen_l10n на нашем источнике. | l10n_config_problems | pending | нет | к решению |
| G-l10n_generation_problems | ARB совпадают с генерацией tools/build_flutter_l10n.py байт-в-байт. | l10n_generation_problems | pending | нет | к решению |
| G-l10n_problems | ARB Flutter сверены с единым словарём app/i18n.py. | l10n_problems | pending | нет | к решению |
| G-l10n_usage_problems | Окно действительно читает словарь gen_l10n, а не только объявляет его. | l10n_usage_problems | pending | нет | к решению |
| G-literal_problems | Production-код Flutter не держит литералов цвета, размера и длительности. | literal_problems | pending | нет | к решению |
| G-contract_problems | Проводка вызовов фасада: `{}` без аргумента, `[аргумент]` с аргументом. | app.js:547 | pending | нет | к решению |

## Тест-модули, читающие канон (tests/)

| id | что проверяет | якорь | судьба | замена | причина |
|----|---------------|-------|--------|--------|---------|
| T-test_adult_gate | M15: вкладка взрослой площадки скрыта до подтверждения 18+. | app.js + index.html | pending | нет | к решению |
| T-test_brand_theme | Тема «Бренд» (coolors): вывод из палитры человека сверяется числами. | app.js | pending | нет | к решению |
| T-test_build_client | Страж S7: сборка клиентского бандла, его пины и конвейер CI. | index.html | pending | нет | к решению |
| T-test_canon_texts | Fixture текстового канона браузерного клиента: заморожен и сверяется. | app.js + index.html | pending | нет | к решению |
| T-test_exe_contents | Страж сверки состава собранного exe (tools/check_exe_contents.py). | app.js + index.html | pending | нет | к решению |
| T-test_flutter_mirror | Mirror-страж токенов темы: Dart-ассет сверяется с реестром тем и с CSS. | app.js + index.html | pending | нет | к решению |
| T-test_i18n | Подписи интерфейса (M15): русский по умолчанию, английский - второй язык. | app.js + index.html | pending | нет | к решению |
| T-test_legal_gates | Стражи §5.3 LEGAL-REVIEW: возрастные и AUP-гейты не ослаблены. | app.js | pending | нет | к решению |
| T-test_peer_dialog_guard | Страж диалога «Участники» в ui_src/app.js: SAS-сверка и отказ не ослаблены. | app.js | pending | нет | к решению |
| T-test_public_texts | Нейтральные публичные тексты: имя и домены взрослой площадки не в текстах окна. | app.js + index.html | pending | нет | к решению |
| T-test_serve | SV-C S1: HTTPS-сервер с тем же фасадом для клиента (docs/SERVER-CLIENT.md §3, §5). | app.js + index.html | pending | нет | к решению |
| T-test_serve_exposure | Страж S6: режимы экспозиции, адресный гейт и привязка по короткому коду. | app.js + index.html | pending | нет | к решению |
| T-test_subtitles_api | S3: API и воркер субтитров - гейты, прогресс, отмена, кэш, сайдкар и права. | app.js | pending | нет | к решению |
| T-test_themes | Темы и шрифт интерфейса (M15): палитра и стек-семейства одним источником. | app.js | pending | нет | к решению |
| T-test_ui_catalog | Страж: карточки каталога и плитки (DESIGN-UI шаг 3). | app.js + index.html | pending | нет | к решению |
| T-test_ui_dialogs | Страж: диалоги (DESIGN-UI шаг 5). | app.js + index.html | pending | нет | к решению |
| T-test_ui_grid | Страж: семантика и клавиатура списка библиотеки (DESIGN-UI шаг 2). | app.js + index.html | pending | нет | к решению |
| T-test_ui_http_scopes | Страж S5: клиентская UI по HTTP со скоупами (docs/SERVER-CLIENT.md §4, §8). | app.js + index.html | pending | нет | к решению |
| T-test_ui_motion | Страж: движения интерфейса (DESIGN-UI шаг 7, §4). | app.js + index.html | pending | нет | к решению |
| T-test_ui_selbar | Страж: панель мультивыбора (DESIGN-UI шаг 4). | app.js + index.html | pending | нет | к решению |
| T-test_ui_settings | Страж: настройки (DESIGN-UI шаг 6, §3.5). | app.js | pending | нет | к решению |
| T-test_ui_settings_mirror | Зеркало настроек в превью (ui_src/app.js) сверяется со схемой бэкенда. | app.js | pending | нет | к решению |
| T-test_ui_transport | Страж S0: HTTP-транспорт клиента (docs/SERVER-CLIENT.md §3, §4). | app.js + index.html | pending | нет | к решению |
| T-test_ui_watch | SV-C S4: страница воспроизведения клиента (docs/SERVER-CLIENT.md §3, §6, §7). | app.js | pending | нет | к решению |

## Связано

- [[FLUTTER-TRANSITION]]
- [[REVIEW-12.12]]
- [[STATUS]]
- [[PLAN-3D]]
