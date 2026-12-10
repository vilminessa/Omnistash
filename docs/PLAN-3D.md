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

- [ ] **Б1 (P0) Фиксы двух ревью** - 3 implementer'а:
  A: wormhole `path/dest`, `account_import`, SSRF `add_start`/`data_api_meta`,
  relay-квота по фактическому размеру.
  B: TLS в рабочем потоке, таймауты запроса/тела, лимит соединений,
  sqlite-утечка на соединение, замки `TokenStore`/`Pairing`/`ServeServer`.
  C: TOCTOU стартеров (migrate/repack/verify/add/oauth/wormhole), `Viewers`,
  HEAD/`Content-Length`/`Range`, падения bencode/dht, `max_bytes` в fetch.
- [ ] **Б2 (P0) W6:** вкладка «Синхронизация», глобальный AUP-диалог,
  оверлей первого запуска.
- [ ] **Б3 (P1) Медиатеки:** миграция v15 `libraries` + компилятор фильтров
  `app/library_filters.py`.
- [ ] **Б4 (P1) Choreia:** path-зависимость, экран плеера с честным отказом
  без DLL, открытие HLS-потока вместо браузера.
- [ ] **Б5 (P0) W6:** дерево библиотеки + коллекции, затем add-flow + скан.
- [ ] **Б6 (P1) Медиатеки:** CRUD в `repo.py` + домен `app/api/libraries.py`
  + скоупы, затем Flutter-селектор.
- [ ] **Б7 (P1) Адаптеры:** `docs/adapters/` (8 документов), kemono-семейство,
  pixiv с тестами на фикстурах.
- [ ] **Б8 (P2) Лица:** дизайн от analyst по отчёту исследователя; при
  одобренном стеке - spike без UI.
- [ ] **Б9 (P1) Медиатеки:** Flutter-редактор фильтра + сетка фото; v16
  rebuild `videos` под `image` с жёстким тестом.
- [ ] **Б10 (P1) Адаптеры:** hitomi + hentaichan.
- [ ] **Б11 (P1) Choreia:** нативная упаковка DLL и `flutter build windows`
  на установленном тулчейне + smoke.
- [ ] **Б12 (P0) W6:** `debug.bat`/README, судьба `ui_src` (fallback или
  удаление - только при закрытом паритете).
- [ ] **Финал:** полный `run_tests.py`, `flutter analyze/test`, mirror,
  `git status`; итоговый отчёт и бэклог.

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
- 10.12, пачка 5 (запущена, 3 агента): Б5 - дерево библиотеки и коллекции (Flutter); изображения - IMAGE_EXT и миграция v16 (rebuild videos под image); порядок в тестах - флейк test_dedupe и hit-test предупреждения account_card_test.
