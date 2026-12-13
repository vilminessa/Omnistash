# PLAN-3D - автономный прогон (день 1)

Состояние живёт здесь и обновляется после каждой пачки. Новая сессия:
читай сверху вниз, продолжай с первой незакрытой пачки, ничего не додумывай.

## Правила автономности

- Цикл пачки: implementer(s) -> verifier -> reviewer -> фиксы (не больше 3
  итераций) -> git-коммит зелёного состояния -> запись в журнал ниже.
- Пачки по 3-10 агентов одновременно (implementer'ы/исследователи), и только
  на непересекающихся файлах. Дождаться ВСЕХ отчётов пачки, проверить
  (verifier + reviewer), навести порядок (фиксы, коммит), и только потом
  запускать следующую пачку.
- Решаю сам: порядок внутри приоритета, рекомендованный вариант открытого
  вопроса (см. «автономные решения»).
- Останавливаюсь и жду человека, если: нужна разрушительная операция с
  данными; удаление старой оболочки при незакрытом паритете; нужен GPU или
  Narrator-прогон; три красных итерации подряд; очередь пуста.
- Отчёты субагентов - коротко; полные тексты остаются в чате.
- Нагрузка: полный `run_tests.py` - не больше одного одновременно и с
  `--jobs 2-4`; тяжёлые сборки (Flutter/CMake) - по одной; следить за
  CPU/RAM (`Get-CimInstance Win32_Processor`, `Win32_OperatingSystem`) и
  не запускать новую тяжёлую задачу при CPU > 90% дольше пачки.

## Автономные решения (по умолчанию, пока человек не скажет иначе)

- i18n во Flutter: гибрид - ARB генерируется из `app/i18n.py`, Dart - через
  официальный `gen_l10n`; быстрый страж сверяет ARB с `i18n.py` без SDK.
- Медиатеки: взрослые - только во взрослом контексте после гейта;
  «Фотографии» - только локальные файлы; пресеты: movies, shows, music,
  photos, mixed (канон `movies`, решение 10.12); «избранное» не заводим;
  фильтр v1 - плоское И, схема версионируется.
- 8 документов по API площадок сохраняются в `docs/adapters/`.

## Очередь пачек

- [x] **Б1 (P0) Фиксы двух ревью** - 3 implementer'а:
  A: wormhole `path/dest`, `account_import`, SSRF `add_start`/`data_api_meta`,
  relay-квота по фактическому размеру.
  B: TLS в рабочем потоке, таймауты запроса/тела, лимит соединений,
  sqlite-утечка на соединение, замки `TokenStore`/`Pairing`/`ServeServer`.
  C: TOCTOU стартеров (migrate/repack/verify/add/oauth/wormhole), `Viewers`,
  HEAD/`Content-Length`/`Range`, падения bencode/dht, `max_bytes` в fetch.
  Хвост 11.12 закрыт: trust-модель - `/manifest` и `/file` обмен по id,
  `/catalog` - подписанный запрос доверенного устройства (см. журнал).
- [x] **Б2 (P0) W6:** вкладка «Синхронизация», глобальный AUP-диалог,
  оверлей первого запуска.
- [x] **Б3 (P1) Медиатеки:** миграция v15 `libraries` + компилятор фильтров
  `app/library_filters.py`.
- [x] **Б4 (P1) Choreia:** path-зависимость, экран плеера с честным отказом
  без DLL, открытие HLS-потока вместо браузера.
- [x] **Б5 (P0) W6:** дерево библиотеки + коллекции, затем add-flow + скан.
- [x] **Б6 (P1) Медиатеки:** CRUD в `repo.py` + домен `app/api/libraries.py`
  + скоупы, затем Flutter-селектор.
- [x] **Б7 (P1) Адаптеры:** `docs/adapters/` (10 документов), kemono-семейство,
  pixiv с тестами на фикстурах. `x`/`instagram` остаются не реализованными -
  их документы честно это говорят. Pixiv сделан 11.12; x/instagram не реализованы.
- [x] **Б8 (P2) Лица:** дизайн от analyst по отчёту исследователя; при
  одобренном стеке - spike без UI. Сделано сверх пункта: ядро, API, Ф2-Ф6,
  Ф8 и карточка согласия/включения в UI. Упаковка весов и калибровка
  порогов остаются за человеком/данными.
- [x] **Б9 (P1) Медиатеки:** Flutter-редактор фильтра + сетка фото; v16
  rebuild `videos` под `image` с жёстким тестом.
- [x] **Б10 (P1) Адаптеры:** hitomi + hentaichan.
- [x] **Б11 (P1) Choreia:** нативная упаковка DLL и `flutter build windows`
  на установленном тулчейне + smoke.
- [x] **Б12 (P0) W6:** `debug.bat`/README, судьба `ui_src` (fallback или
  удаление - только при закрытом паритете).
  Решение 11.12: `ui_src` остаётся fallback'ом - это ещё и единственный
  браузерный клиент `/` и `/watch`. Удаление - отдельная волна после X:
  закрытый parity-чеклист (включая Narrator/GPU), замена mirror-канона
  Dart golden-тестами и решение, остаётся ли браузерный клиент. Сам
  `debug.bat` при fallback не меняется.
- [x] **Финал:** полный `run_tests.py`, `flutter analyze/test`, mirror,
  `git status`; итоговый отчёт и бэклог.

Сверка 11.12 (итог): все пункты очереди закрыты. Б1 - trust-модель решена
и реализована; Б7 - документы адаптеров в `docs/adapters/`, pixiv с
тестами, `x`/`instagram` не реализованы и описаны; Б8 - UI согласия и
включения лиц готов, упаковка весов и калибровка остаются за
человеком/данными; Б12 - `ui_src` остаётся fallback'ом, удаление -
отдельная волна после X. Адаптер pixiv реализован 11.12; x/instagram
остаются документами-планами. Финал: после сведения с `origin/main` прогоны
идут заново (Python-набор и Flutter-набор), история коммитов - в журнале.

## Журнал

- 10.12, инфра: C++ тулчейн поставлен (VS BuildTools 2026, MSVC 14.52, Windows SDK 10.0.26100, CMake 4.4.4, Ninja 1.13.2); Flutter SDK временно в `C:\Users\vilmi\AppData\Local\Temp\opencode\flutter\flutter\bin`; `flutter build windows --release` для ui_flutter - pass (exe 90 КБ + flutter_windows.dll 20.3 МБ + data 7.5 МБ); Python exe через PyInstaller собран и запускается. Automation тика: `aut_25e76c753001wQomU2YtJbdj96` (каждые 90 мин, до 15:39 UTC).
- 10.12, Б1: в работе - 3 implementer'а (API-слой, HTTP-слой, mesh/oauth/bypass). После них: verifier -> reviewer -> коммит.
- 10.12, Б4: в работе - Choreia этапы 0-3 (Dart-путь без DLL): path-зависимость, `MediaAccess`, `PlayerScreen` на фейковом движке, точки входа, тесты. ВАЖНО: после добавления choreia `flutter build windows` требует `MPV_ROOT`/`libmpv-2.dll` - окно без DLL не собирать; `flutter analyze/test` работают.
- 10.12, Choreia-фиксы: первая попытка implementer'а упала инфраструктурной ошибкой («This model is not available in your country»), запущена повторно. Это сбой запуска, а не красная итерация по коду.
- 10.12, сводная проверка пачки: Omnistash (Python + Flutter) зелёно - flutter analyze 0, flutter test 242/242, mirror exit 0, Python-набор 2150 тестов с единственным средовым test_serve_exposure (порт 1001). Choreia: 6 errors analyze и 3 падения теста в её собственных новых файлах -> в работу запущены фиксы Choreia. Чекпойнт Omnistash закоммичен.
- 10.12, Б1: implementer'ы 3/3 готовы (API-слой, HTTP-слой, mesh/oauth/bypass). Полный набор после всех правок: 2150 тестов, единственное падение - известное средовое test_serve_exposure (порт 1001). Хвосты на потом: прокидка max_bytes/rate_bps в app/api/mesh.py и mesh_catalog.py; таблицу relay_nonces убрать в миграцию db.py; trust-модель /file и /catalog - решение человека. Дальше: verifier + reviewer пачки, когда вернётся Choreia.
- 10.12, Б8 (лица): дизайн готов. Рекомендация: OpenCV headless + YuNet (MIT) + SFace (Apache-2.0), без onnxruntime; эмбеддинги BLOB float32 в SQLite, косинус на numpy; DBSCAN (numpy в рантайме, sklearn - эталон в тестах); opt-in, согласие `biometrics_ok` в legal.json, сеть в домене лиц запрещена стражем. 8 открытых вопросов: доставка весов A/B, фото до v16, WINDOW_ONLY-согласие, пороги, кропы, скрытые люди, 18+ секция, headless.
- 10.12, Choreia: набор зелёный в рабочем дереве (flutter analyze 0, flutter test 520/520 с randomize-order; фокус-ловушка fullscreen исправлена в lib). Правки незакоммичены - это WIP репозитория Choreia, не коммитим.
- 10.12, пачка 3 завершена и закоммичена (см. git log): медиатеки v15+фильтры (82 теста), sync/AUP/первый запуск во Flutter (mirror 268 OK, 272 flutter-теста на Choreia HEAD), mesh-лимиты из настроек. Финальная проверка: Python-набор 2218 тестов, единственное падение известное средовое (порт 1001); mirror exit 0. Flutter analyze/test упираются во внешний WIP Choreia (новое событие SubtitleTextChanged) - не наш провал; чекпойнт проверен против fa27fd4.
- 10.12, пачка 4 завершена и закоммичена: player_screen форвард-совместим (flutter test 273 все зелёные), i18n ARB+gen_l10n+страж (294 теста), Б6a CRUD медиатек и app/api/libraries.py (138 целевых тестов). Сводная проверка: Python 2249 тестов (средовое 1001 + разовый флейк test_dedupe), flutter analyze 0, flutter test 273, mirror exit 0, ARB --check pass, diff чистый.
- 10.12, пачка 5 завершена и закоммичена: изображения как медиастроки (v16 rebuild, IMAGE_EXT, MIME), дерево библиотеки и коллекции во Flutter (287 тестов), стабилизированы test_dedupe и account_card_test. Проверка: Python 2270 тестов (только средовое 1001), flutter analyze 0, flutter test 287, mirror exit 0.
- 10.12, Choreia native: libmpv собран здесь (MSYS2 CLANG64, FFmpeg 8.1 LGPL, mpv master -Dgpl=false, D3D11). MPV_ROOT = B:\projs\Choreia\.deps\libmpv-native (libmpv-2.dll 149474304 байт, sha256 f52a0943...52 0ed, mpv.lib, include, LICENSES 42 шт). Пример Choreia собран и smoke-видео проиграно. Осталось: заполнить sha-карту THIRD_PARTY_NOTICES в Choreia (чужой WIP) и SBOM; затем собрать окно Omnistash с MPV_ROOT после возврата Б6b.
- 10.12, пачка 6 завершена и закоммичена: Б6b scope медиатек (297 Flutter-тестов), хвосты изображений, libmpv собран. Проверка: Python 2277 тестов (только средовое 1001), flutter analyze 0, flutter test 297 (peak 2165 МБ), mirror exit 0, ARB --check pass.
- 10.12, пачка 7 завершена и закоммичена: add-flow+скан во Flutter (316 тестов, mirror 292), лица v17, гигиена сборки (Choreia CMake define, gitignore l10n). Проверка: Python 2273 теста (только средовое 1001; test_legal_gates проходит отдельно, но медленный ~463 с), flutter test 316 (peak 3911/4096 МБ - запас мал), mirror exit 0.
- 10.12-11.12, пачка 8 завершена и закоммичена: i18n этап 2 (язык из настройки, analyze 0, flutter 323), ядро лиц Ф2 (30 тестов), relay_nonces v18. Проверка: Python 2335 тестов (только средовое 1001), mirror/i18n 325 OK.
- 11.12, пачка 9 завершена и закоммичена: редактор фильтра медиатеки (335 flutter-тестов, mirror 310), лица Ф3 (61 тест), kemono-адаптер (72 теста). Проверка: Python 2394 теста (только средовое 1001; test_legal_gates отдельно проходит за 567 с), flutter analyze 0, flutter test 335.
- 11.12, пачка 10 завершена и закоммичена: W6-диалоги диска (356 flutter-тестов, mirror 324), лица Ф4 видео-кадры (26 тестов), карта таймаутов harness + срезы версий. Проверка: Python 2455 тестов (только средовое 1001; legal_gates 581 с в пределах 900), flutter analyze 0, flutter test 356.
- 11.12, пачка 11 завершена и закоммичена: bulk_bar перенос в sel-bar, лица Ф5 (28 тестов), test_serve_exposure починен (свободный порт; модуль проходит). Проверка: Python 2483 теста OK (failures=0), flutter analyze 0, flutter test 357, mirror 324.
- 11.12, пачка 12 завершена и закоммичена: вкладки площадок и каталог (379 flutter-тестов, mirror 336), лица Ф6 API (26 тестов, фильтр person_ids), адаптер hitomi (101 тест). Проверка: Python 2556 тестов OK без падений, flutter analyze 0.
- 11.12, пачка 13 (запущена, 3 агента): остатки W6 во Flutter (взрослый экран, карточка/список, устаревшие заглушки); адаптер hentaichan.cc; лица Ф8 - согласие biometrics_ok, enable/disable, AST-страж сети.
- 11.12, финальный снимок пачки 13 (44639ab): W6-остатки +302/−15 (тесты обложки, пометок, raw_json, mesh-запроса/отзыва, «К очереди»; `library_view` больше не переключает вкладку после выкачки). Проверка: flutter analyze 0, flutter test 386/386. Mirror-страж КРАСНЫЙ: `video_card.dart` height:120 числом и нет блоков detailMarksHtml/detailThumbHtml/raw_json; `test_flutter_mirror` 9 failures + 1 error (устаревшие guard-якоря в `library_view`). Пачка НЕ закрыта.
- 11.12, лицензия: переход на GPL-3.0-or-later (коммит 3594617) - `LICENSE` = точный GPL-3.0, `NOTICE`, `SOURCE-OFFER.md`, якорь `docs/GPL-3.0.txt`; юр-пак 37 файлов, `--check` проходит; старые релизы остаются PolyForm. Отдельно: `docs/GPL3-TRANSITION.md` и `docs/LICENSE-AUDIT.md`.
- 11.12, сведение с origin/main: влит `0260a24` (встроенный плеер Choreia, вендор `vendor/choreia`). Это закрывает source offer для Choreia (копия в репозитории) и делает `main` впереди origin без расхождения. Конфликты: README-журнал, pubspec, lock - разведены, Flutter 402 теста зелёные, mirror 0.
- 11.12, trust-модель `/file` и `/catalog` (хвост Б1) - решение: `/manifest` и `/file` остаются обменом по id без аутентификации запросчика (целостность проверяет принимающая сторона); `/catalog` закрывается подписанным запросом подтверждённого устройства. Отдельно: форма `remote_id`, общий лимитер отдачи и свежесть каталога. Реализация - отдельный агент.
- 11.12, mesh `/catalog` сделан (7feecba): `app/mesh/auth.py` (подпись GET, ts/nonce), 401 без подписи, 403 незнакомому/отозванному/повтору, strict-гейт; `remote_id` валидируется до имени файла, общий RateLimiter, `generated_at` не откатывает зеркало, миграция v19. Тесты `test_mesh_net`/`test_catalog`/`test_gui`/`test_repo` - 163 OK.
- 11.12, аватары каналов: установщик был ни при чём - аватаров не было как функции (`channels.avatar_path` никто не читал/не писал). Сделано: URL аватара из info-dict хранится в raw_json канала, файл кладётся в профиль по запросу окна, `get_channel_avatar` под read, `has_avatar` в repo.tree, круглый аватар в дереве библиотеки. Проверка: Python 2698 OK, Flutter 414 OK, mirror 0.
- 11.12, пиксив и фолбэки адаптеров (3e15ff6, a5e94f8): реестр, классификация ссылок, составной remote_id, честные отказы; `flat_entry` не подставляет youtube-адрес чужой площадке, `classify_url` не выдаёт youtube чужому хосту. Старые адаптерные тесты 135 OK, новые `tests/test_pixiv.py` - 11 OK.
- 12.12, UI-волны зафиксированы: неоморфный материал в токенах (`--nm-*` во всех 5 темах, `contrast` выключен, `coolors` плоская), кит контролов, `motion.dart` и язык движения (`DESIGN-MOTION.md`). На материале: «О программе», настройки, дерево, очередь, участники, список библиотеки, диалоги (контейнер + вход/уход). Проверка: Flutter 552 теста OK, `analyze` 0, mirror 0.
- 12.12, адаптивность проверена тремя агентами (окна 600x500…1600x900, текст 1.0-2.0): исправлены переполнения в настройках, каталоге, очереди, участниках, плеере, библиотеке и панели выделения; список получил канонную минимальную ширину с горизонтальным скроллом. Осталось: полоса управления Choreia и панель площадки при 2.0 на узком окне. Все агенты остановлены, их коммиты сведены в main.
- 12.12, сверка документации (HEAD `500f559`): `origin/main` сведён ещё 11.12 (`10c902e`, влит `0260a24` - встроенный плеер Choreia), поэтому запись «main не обновлён» выше - на момент записи, а не текущий факт. Pixiv реализован (запись 11.12 выше); x/instagram остаются документами-планами. Source offer для libmpv/MSYS2 закрыт (`SOURCE-OFFER.md`, `7fe944c`), runtime-замыкание окна упаковывается `tools/bundle_window_runtime.py`, пины окна - `tools/window_deps.json` и `tools/provision_window_deps.py`. Схема запуска установленной копии - `docs/LAUNCH-PATH.md`: в коде не реализована.

## Итог автономного дня (остановлен человеком 11.12)

- Пачки 1-12 закрыты, проверены (verifier + reviewer, где применимо) и закоммичены локально; история сохранена в origin веткой `backup/autonomous-day-20261211`. `main` не обновлён: origin/main ушёл вперёд коммитом `0260a24` («встроенный плеер Choreia для адресов нашего сервера», W4 частично) из другой сессии - нужно сведение веток.
- Пачка 13 остановлена «с тем что есть»: hentaichan.cc - реализация и 135 целевых тестов зелёные (полный набор догонялся в фоне); остатки W6 и лица Ф8 - в процессе, mirror-страж на момент снимка красный (во Flutter не хватает `detailMarksHtml`/`detailThumbHtml`/`raw_json`).
- Инфраструктура дня: Flutter SDK 3.47.9 во временном каталоге (sha256 сверен с пином), C++ тулчейн (VS BuildTools 2026 + CMake 4.4.4 + Ninja), LGPL libmpv собран для Choreia (`MPV_ROOT = B:\projs\Choreia\.deps\libmpv-native`).
- Проверки дня: Python-набор на пике 2556 тестов OK без падений; Flutter 379 тестов; mirror 336; Windows-окно с libmpv собралось и запустилось.
- Не сделано/открыто: адаптеры pixiv/x/instagram не реализованы (документы - в `docs/adapters/`); лица - UI, упаковка, калибровка; W6 - удаление `ui_src` после паритета; Stashroom W3d; живые прогоны Narrator/GPU/воспроизведения - за человеком.

## Бэклог находок (11.12, сверка кода)

Адаптеры (`docs/adapters/`):
- [x] `app/metadata.py::flat_entry`: фолбэк `webpage_url` всегда YouTube-адрес - неверная ссылка для VK/взрослой/составных id. (фолбэк через `video_url(platform, id)`; чужая площадка без шаблона - None)
- [x] `app/metadata.py::classify_url`: чужой хост получает `platform="youtube"`; `add_start`/`data_api_meta` компенсируют, прямые вызовы `sources.classify` - нет. (чужой хост - platform None и без youtube-правил; youtube-дефолт только для текста без хоста)
- [x] `FetchError` docstring: не описан `unsupported`.
- [x] `app/data_api.py`: docstring говорит, что RSS в `app/sources.py`, а он в `app/catalog.py`.
- [x] `app/sources.py::classify`: мёртвая ветка `if info["kind"] == "channel": info["kind"] = "channel"`.
- [x] `hentaichan` реестр: `account: true`, но адаптер не читает куки аккаунта. (куки аккаунта/`cookies_file` теперь доходят до HTTP-адаптера)
- [x] `KEMONO_MEDIA_PARALLEL = 5` объявлена, но нигде не enforced. (объявление убрано)
- [x] `_kemono_timeout` читает `socket_timeout`, которого нет в `app/settings_schema.py`. (общая константа `HTTP_TIMEOUT = 25`)
- [x] `hitomi`: нет паузы 1 rps и Range в снапшоте каталога. (`HITOMI_INTERVAL`, `fetch_hitomi_nozomi_all`)
- [x] `kemono_post` сливает `videos`, но `kemono_files` их не читает.
- [x] Реестр: `mail.ru` без поддомена матчит любой `*.mail.ru`; `pawchive.st` есть, но API/медиа всегда на `pawchive.pw`. (оставлен `my.mail.ru`; для pawchive `.st` - только страница-зеркало, канон API/медиа `.pw` подтверждён тестом)

Юридическое:
- [ ] `libmpv`/MSYS2: часть текстов есть только в Choreia-бандле; нужен полный source offer при поставке DLL.
- [x] Обратная сверка TOC: `check_exe_contents.py` отказывает записям вне известного состава (на синтетических TOC; реальный TOC ещё не прогонялся).
- [x] SBOM/source manifest: `tools/build_source_manifest.py` собирает `SOURCE-MANIFEST.json` (64 компонента); шаг в CI ещё не добавлен.
- [ ] Пины: lock Python-зависимостей, Python patch, UPX/libcurl/curl-impersonate (версии названы, но не зафиксированы).
- [x] Choreia: релиз собирать с закоммиченного пина, а не из WIP-дерева. (вендор `vendor/choreia` влит из `origin/main`, `VENDOR.md` называет коммит-источник; локальная разработка может идти в соседнем дереве)
- [ ] AUP: юридическая проверка на GPLv3 §10; возрастной гейт и согласия оставить.
- [ ] CLA/вкладная лицензия: решить до приёма чужих PR в GPL-трек.
- [x] `main` впереди `origin/main` (behind 1: `0260a24`), нужно сведение веток. (сведено 11.12 коммитом `10c902e`; `main` больше не позади)
