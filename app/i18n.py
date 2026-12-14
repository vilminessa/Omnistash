"""Подписи интерфейса (M15): русский по умолчанию и английский как второй.

Словарь покрывает то, что РЕАЛЬНО выводится в окне: вкладки, кнопки шапки,
колонки списка, разделы карточки настроек, новые поля темы/шрифта/языка,
диалоги согласий и нейтральное имя взрослой площадки. Всё, что словарь
не покрывает - остаётся русской подписью: UI держит русскую строку как
fallback и не показывает пустоту (никто не переводит «всё подряд»).

Нейтральные публичные тексты: возрастная площадка называется «взрослая
площадка» / "adult site", без имени площадки и её доменов. Внутренние id
и домены реестра (app/platforms.py, БД) от этого не меняются - функционал
сохраняется.
"""

from __future__ import annotations

DEFAULT_LANGUAGE = "ru"

LANGS: tuple = (("ru", "Русский"), ("en", "English"))

# Ключи, у которых сознательно нет английского варианта: второй язык
# показывает русскую строку из разметки (fallback), а не пустоту. Один
# список читают Python-тест (tests/test_i18n.py) и страж ARB
# (tools/check_flutter_mirror.py): в en-файл gen_l10n они не попадают.
RU_ONLY = frozenset({"dlg.first_send.text"})

# Подписи по ключам. Ключ, где есть только ru - сознательно не переводим:
# UI в этом случае показывает русскую строку (fallback из разметки/кода).
_TEXTS: dict = {
    # ---- вкладки -----------------------------
    "tab.library": {"ru": "Библиотека", "en": "Library"},
    "tab.sync": {"ru": "Синхронизация", "en": "Sync"},
    "tab.queue": {"ru": "Очередь", "en": "Queue"},
    "tab.settings": {"ru": "Настройки", "en": "Settings"},

    # ---- шапка и кнопки ----------------------
    "btn.rescan": {"ru": "Переиндексировать", "en": "Reindex"},
    "btn.rescan.tip": {"ru": "Пройти папки библиотеки и обновить индекс",
                       "en": "Scan library folders and refresh the index"},
    "btn.stop": {"ru": "Отмена", "en": "Cancel"},
    "btn.add": {"ru": "Добавить", "en": "Add"},
    "btn.add.tip": {"ru": "Добавить плейлист или канал",
                    "en": "Add a playlist or a channel"},

    # ---- колонки списка ----------------------
    "col.status": {"ru": "Статус", "en": "Status"},
    "col.title": {"ru": "Название", "en": "Title"},
    "col.channel": {"ru": "Канал", "en": "Channel"},
    "col.dur": {"ru": "Время", "en": "Duration"},
    "col.date": {"ru": "Дата", "en": "Date"},
    "col.size": {"ru": "Размер", "en": "Size"},
    # Подписи шапки грида (kRowCells в grid_cells.dart): канон LIST_COLS
    # остаётся русским, окно читает перевод через cellLabel().
    "col.media": {"ru": "Тип", "en": "Type"},
    "col.views": {"ru": "Просмотры", "en": "Views"},
    "col.likes": {"ru": "Лайки", "en": "Likes"},
    "col.comments": {"ru": "Комменты", "en": "Comments"},
    "col.tags": {"ru": "Теги", "en": "Tags"},
    "col.sync": {"ru": "Синк", "en": "Sync"},

    # ---- поля ввода --------------------------
    "ph.search": {"ru": "Поиск по названию, описанию, тегам…",
                  "en": "Search by title, description, tags…"},
    "ph.site": {"ru": "Поиск на площадке…", "en": "Search on the site…"},

    # ---- разделы карточки настроек -----------
    "sec.library": {"ru": "Библиотека", "en": "Library"},
    "sec.download": {"ru": "Загрузка", "en": "Downloads"},
    "sec.mesh": {"ru": "Mesh", "en": "Mesh"},
    "sec.schedule": {"ru": "Расписание", "en": "Schedule"},
    "sec.account": {"ru": "Аккаунт Google", "en": "Google account"},
    # Раздел G2 (OAuth/Data API) добавлен сводкой: название раздела тоже
    # переводится, иначе карточка настроек на втором языке показывает русское.
    "sec.metadata": {"ru": "Метаданные API", "en": "Metadata API"},
    "sec.appearance": {"ru": "Внешний вид", "en": "Appearance"},
    "sec.other": {"ru": "Прочее", "en": "Other"},
    # §3.5 шаг 6: вторичный слой редких полей (mesh, обход, PO-токены).
    "sec.extra": {"ru": "Дополнительно", "en": "Advanced"},
    # SV-C S1: доступ по HTTPS для клиента (docs/SERVER-CLIENT.md §7).
    "sec.http": {"ru": "Доступ по HTTPS", "en": "HTTPS access"},
    # Движки субтитров (docs/SUBTITLES-ENGINES.md): отдельный раздел карточки.
    "sec.subtitles": {"ru": "Субтитры", "en": "Subtitles"},

    # ---- новые поля темы/шрифта/языка --------
    "settings.theme.label": {"ru": "Тема", "en": "Theme"},
    "settings.theme.hint": {
        "ru": "Палитра окна: тёмная, светлая, контрастная или своя. "
              "Цвета задаются CSS-переменными, читаемость проверяется "
              "по контрасту подписей и подложек.",
        "en": "Window palette: dark, light, high contrast, or custom. "
              "Colors are CSS variables; readability is checked by the "
              "contrast of text against surfaces."},
    "settings.font_size.label": {"ru": "Размер шрифта, пикселов",
                                 "en": "Font size, pixels"},
    "settings.font_size.hint": {
        "ru": "Базовый размер текста окна. Строки списка растут вместе с "
              "текстом (высота строки --row-h), плитка остаётся "
              "фиксированной - layout не ломается.",
        "en": "Base text size of the window. List rows grow with the text "
              "(row height --row-h), tiles stay fixed - the layout does not "
              "break."},
    "settings.font_scale.label": {"ru": "Множитель размера текста",
                                  "en": "Text size multiplier"},
    "settings.font_scale.hint": {
        "ru": "Умножает базовый размер (100 = как задан). Множитель "
              "поднимает и высоту строк списка, поэтому подписи не "
              "обрезаются.",
        "en": "Multiplies the base size (100 = as set). The multiplier also "
              "grows list row heights, so captions are not clipped."},
    "settings.font_family.label": {"ru": "Семейство шрифта",
                                   "en": "Font family"},
    "settings.font_family.hint": {
        "ru": "Системные стек-семейства: ничего не скачивается и не "
              "вшивается - окно использует то, что есть в системе.",
        "en": "System font stacks: nothing is downloaded or embedded - the "
              "window uses what the system already has."},
    "settings.language.label": {"ru": "Язык интерфейса", "en": "Interface language"},
    "settings.language.hint": {
        "ru": "Русский по умолчанию; английский - второй язык. Подписи, "
              "которых словарь не покрывает, остаются русскими.",
        "en": "Russian by default; English is the second language. Captions "
              "the dictionary does not cover stay Russian."},
    "settings.show_adult_tab.label": {"ru": "Показывать вкладку взрослой площадки",
                                      "en": "Show the adult site tab"},
    "settings.show_adult_tab.hint": {
        "ru": "По умолчанию выключено: вкладка взрослой площадки появляется "
              "только после явного подтверждения 18+ (согласие фиксируется "
              "отдельно от настроек). Без подтверждения в интерфейсе нет "
              "ссылки на эту площадку, её карточек и фильтров; гейты "
              "18+ (добавление, массовые операции, каталог) не обходятся.",
        "en": "Off by default: the adult site tab appears only after an "
              "explicit 18+ confirmation (the consent is stored apart from "
              "settings). Without confirmation the interface has no link to "
              "that site, no cards and no filters; the 18+ gates (add, bulk "
              "operations, catalog) are not bypassed."},

    # ---- новые поля SV-C S1: доступ по HTTPS ------------------------------
    # Подписи на русском берёт схема (settings_schema), английская карта нужна
    # только второму языку: карточка настроек не остаётся русской.
    "settings.serve_enabled.label": {"ru": "Доступ по HTTPS (--serve)",
                                     "en": "HTTPS access (--serve)"},
    "settings.serve_enabled.hint": {
        "ru": "Тот же процесс Omnistash поднимает HTTPS-слушатель рядом с "
              "окном: браузер-клиент читает ту же библиотеку и работает с "
              "той же очередью, а база и хранилища остаются у сервера. По "
              "умолчанию выключено: включение - явное согласие, права "
              "клиента задаются скоупами на ключе доступа, обращения "
              "пишутся в журнал аудита.",
        "en": "The same Omnistash process opens an HTTPS listener next to "
              "the window: a browser client reads the same library and works "
              "with the same queue, while the database and storages stay on "
              "the server. Off by default: turning it on is explicit consent, "
              "client rights come from scopes on the access key, and every "
              "call is written to the audit log."},
    "settings.serve_bind.label": {"ru": "Куда привязать слушатель",
                                  "en": "Where to bind the listener"},
    "settings.serve_bind.hint": {
        "ru": "По умолчанию «только этот компьютер» (127.0.0.1). Сеть "
              "(LAN), Tailscale и обычный порт (0.0.0.0) требуют явного "
              "согласия «что уходит наружу»: без него слушатель остаётся на "
              "этом компьютере, а отказ назван в журнале. Обычный порт "
              "кроме того требует allowlist - списка адресов или CIDR.",
        "en": "By default \"this computer only\" (127.0.0.1). LAN, Tailscale "
              "and a plain port (0.0.0.0) need the explicit consent about "
              "what leaves outward; without it the listener stays on this "
              "machine and the refusal is written to the log. A plain port "
              "also needs an allowlist - a list of addresses or CIDRs."},
    "settings.serve_port.label": {"ru": "Порт HTTP-сервера клиента",
                                  "en": "Client HTTP server port"},
    "settings.serve_port.hint": {
        "ru": "TLS на этом порту, адрес стабилен между перезапусками; при "
              "занятости слушатель не поднимется, причина - в журнале. "
              "ВАЖНО для совместимости: DPI-утилиты (zapret и подобные) по "
              "умолчанию перехватывают порты 1024-65535 (а также 80/443) - "
              "держите порт ВНЕ этой зоны: рекомендуется 444-1023, по "
              "умолчанию 1001 (рядом с mesh 1000). Выключать DPI-программу "
              "не нужно.",
        "en": "TLS on this port; the address stays stable across restarts, "
              "and a busy port means the listener does not start (the reason "
              "goes to the log). IMPORTANT for compatibility: DPI tools "
              "(zapret and similar) intercept ports 1024-65535 and 80/443 by "
              "default - keep the port OUTSIDE that zone: 444-1023 is "
              "recommended, 1001 by default (next to mesh 1000). Turning the "
              "DPI program off is not needed."},
    "settings.serve_rate_mbit.label": {"ru": "Ограничение отдачи клиенту, Мбит/с",
                                       "en": "Client delivery limit, Mbit/s"},
    "settings.serve_rate_mbit.hint": {
        "ru": "Отдача клиенту не быстрее этого (по умолчанию 10); 0 - без "
              "ограничения. Тот же ограничитель скорости, что у mesh-сервера: "
              "быстрая выкачка не выжирает канал.",
        "en": "Delivery to a client is no faster than this (10 by default); "
              "0 means no limit. The same rate limiter the mesh server uses: "
              "a fast pull does not eat the whole channel."},
    "settings.serve_watchers_max.label": {"ru": "Одновременных зрителей, максимум",
                                          "en": "Max concurrent viewers"},
    "settings.serve_watchers_max.hint": {
        "ru": "Сколько клиентов играют одновременно (байты медиа и HLS); "
              "сверх лимита - честный отказ «сервер ограничил отдачу», полоса "
              "не выдумывается. 0 - без лимита.",
        "en": "How many clients may play at once (media bytes and HLS); over "
              "the limit the server answers honestly \"the server limited "
              "delivery\" and no progress bar is invented. 0 means no limit."},
    "settings.serve_hls_transcode.label": {"ru": "Перекодировать видео для браузера",
                                           "en": "Transcode video for the browser"},
    "settings.serve_hls_transcode.hint": {
        "ru": "Ре-encode HEVC/VP9/AV1 жрёт CPU и качество: по умолчанию "
              "выключено, отказ называет кодек и говорит, что браузер не "
              "играет этот файл без перекодирования. Включается, когда байты "
              "файла браузеру действительно не годятся.",
        "en": "Re-encoding HEVC/VP9/AV1 burns CPU and quality: off by "
              "default, and the refusal names the codec and says the browser "
              "cannot play this file without re-encoding. Turn it on only "
              "when the file bytes really do not work for the browser."},
    # ---- SV-C S6: экспозиция, allowlist и привязка -----------------------
    # Согласие `serve_expose_consent` в словаре НЕ покрывается: поле скрыто в
    # карточке (решение принимает диалог), а отказ о прямой записи называет
    # подпись `http.expose_consent` - переводимого текста карточки здесь нет.
    "settings.serve_allowlist.label": {"ru": "Allowlist адресов (IP или CIDR)",
                                       "en": "Allowlist of addresses (IP or CIDR)"},
    "settings.serve_allowlist.hint": {
        "ru": "Список через запятую или пробел: 192.168.1.7, 10.0.0.0/24. "
              "Для обычного порта (0.0.0.0) обязателен: без него слушатель "
              "не поднимается. Битый элемент списка назван причиной - "
              "«половина списка понята» было бы доступом, которого нет в "
              "плане. Loopback-клиент всегда свой.",
        "en": "Comma- or space-separated list: 192.168.1.7, 10.0.0.0/24. "
              "Required for a plain port (0.0.0.0); without it the listener "
              "does not start. A broken entry is named - \"half the list was "
              "understood\" would be access nobody planned. A loopback "
              "client is always local."},
    "settings.serve_pair_scope.label": {"ru": "Права, которые выдаёт привязка",
                                        "en": "Rights issued by pairing"},
    "settings.serve_pair_scope.hint": {
        "ru": "Код привязки выдаёт ключ с пресетом прав: «читатель и плеер» "
              "(read+watch), «читатель, закачка и пометки» "
              "(read+watch+queue+mark), «оператор» (все скоупы, кроме "
              "нативного окна). По умолчанию читатель: клиент смотрит и "
              "играет, но не качает и не меняет настройки.",
        "en": "The pairing code issues a key with a preset: \"reader and "
              "player\" (read+watch), \"reader, downloads and marks\" "
              "(read+watch+queue+mark), \"operator\" (every scope except the "
              "native window). Reader by default: the client looks and plays, "
              "but does not download or change settings."},
    "settings.serve_pair_minutes.label": {"ru": "Срок кода привязки, минут",
                                          "en": "Pairing code lifetime, minutes"},
    "settings.serve_pair_minutes.hint": {
        "ru": "Код одноразовый и живёт это время; истёкший код отказан "
              "подписью, а не молчанием. После 5 неверных попыток с одного "
              "адреса перебор затормозен, задержка растёт и видна в журнале.",
        "en": "The code is single-use and lives this long; an expired code is "
              "refused with a caption, not silence. After 5 wrong attempts "
              "from one address the brute force is throttled, the delay grows "
              "and is visible in the log."},
    "settings._serve_access.label": {
        "ru": "Состояние, согласие и ключи доступа",
        "en": "State, consent and access keys"},
    "settings._serve_access.hint": {
        "ru": "Показывает, поднят ли слушатель, куда он слушает и что "
              "согласие говорит про наружу; отсюда же принимается согласие "
              "«что уходит наружу» и показывается одноразовый код привязки "
              "(значение кода отдаёт только окно сервера). Список ключей "
              "показывает метки и скоупы - значений токенов здесь нет, "
              "ключ можно отозвать.",
        "en": "Shows whether the listener is up, where it listens and what "
              "the consent says about outward traffic; the \"what leaves "
              "outward\" consent is accepted here, and the single-use pairing "
              "code is shown here (its value is given to the server window "
              "only). The key list shows labels and scopes - no token values, "
              "and a key can be revoked."},

    # ---- движки субтитров ----------------------------------------------
    # Реальные движки - опциональные пакеты, которые человек ставит сам;
    # тексты честно называют пакет, лицензию и куда класть модель.
    "settings.subtitle_asr_engine.label": {"ru": "Распознавание речи (ASR)",
                                           "en": "Speech recognition (ASR)"},
    "settings.subtitle_asr_engine.hint": {
        "ru": "«Фейковое» работает всегда: конвейер (аудио -> сегменты -> VTT) "
              "проверяется без моделей. faster-whisper - реальный движок: это "
              "опциональный пакет (faster-whisper, MIT), ставится отдельно; "
              "модель - папка CTranslate2 в subtitle-models профиля. Нет пакета "
              "или модели - честный отказ с причиной, а не тихая подмена фейком.",
        "en": "\"Fake\" always works: the pipeline (audio -> segments -> VTT) "
              "is checked without models. faster-whisper is the real engine: "
              "an optional package (faster-whisper, MIT) installed separately; "
              "the model is a CTranslate2 folder in the profile's "
              "subtitle-models. No package or model - an honest refusal with "
              "the reason, not a silent fake."},
    "settings.subtitle_mt_engine.label": {"ru": "Перевод субтитров",
                                          "en": "Subtitle translation"},
    "settings.subtitle_mt_engine.hint": {
        "ru": "«Фейковый» работает всегда. OPUS-MT - реальный перевод: веса "
              "CC-BY 4.0 (Helsinki-NLP), нужен CTranslate2 (ставится "
              "отдельно); модель - папка opus-mt-<src>-<tgt> в "
              "subtitle-models. Нет пакета или модели - честный отказ с "
              "причиной.",
        "en": "\"Fake\" always works. OPUS-MT is the real translator: weights "
              "CC-BY 4.0 (Helsinki-NLP), needs CTranslate2 (installed "
              "separately); the model is an opus-mt-<src>-<tgt> folder in "
              "subtitle-models. No package or model - an honest refusal with "
              "the reason."},
    "settings.subtitle_prefer_lang.label": {"ru": "Язык дорожки для плеера",
                                            "en": "Player track language"},
    "settings.subtitle_prefer_lang.hint": {
        "ru": "Код языка дорожки, которую плеер показывает по умолчанию "
              "(например ru). Пусто - первая дорожка файла.",
        "en": "Language code of the track the player shows by default (for "
              "example ru). Empty - the first track of the file."},

    # ---- диалоги согласий --------------------
    "dlg.adult.title": {"ru": "Возрастной контент", "en": "Adult content"},
    "dlg.adult.text": {
        "ru": "Группа содержит строки взрослой площадки. Подтвердите, что "
              "вам есть 18 лет, вы применяете эти материалы только для "
              "личного пользования и несёте ответственность за скачиваемое "
              "(docs/ACCEPTABLE_USE.md).",
        "en": "The group contains rows from the adult site. Confirm that you "
              "are 18 or older, that you use these materials for personal "
              "use only, and that you are responsible for what you download "
              "(docs/ACCEPTABLE_USE.md)."},
    "dlg.adult.check": {"ru": "Мне есть 18 лет - подтверждаю",
                        "en": "I am 18 or older - I confirm"},
    "dlg.catalog_adult.text": {
        "ru": "Каталог этой площадки содержит материалы для взрослых. "
              "Подтвердите, что вам есть 18 лет и использование — личное "
              "(docs/ACCEPTABLE_USE.md).",
        "en": "The catalog of this site contains adult materials. Confirm "
              "that you are 18 or older and that the use is personal "
              "(docs/ACCEPTABLE_USE.md)."},
    "dlg.add_adult.text": {
        "ru": "Эта площадка содержит материалы для взрослых. Подтвердите, "
              "что вам есть 18 лет, вы применяете эти материалы только для "
              "личного пользования и несёте ответственность за скачиваемое "
              "(docs/ACCEPTABLE_USE.md).",
        "en": "This site contains adult materials. Confirm that you are 18 "
              "or older, that you use these materials for personal use only, "
              "and that you are responsible for what you download "
              "(docs/ACCEPTABLE_USE.md)."},
    "dlg.aup.title": {"ru": "Правила использования", "en": "Usage rules"},
    "dlg.aup.check": {"ru": "Правила использования приняты",
                      "en": "Usage rules accepted"},
    # Только русская подпись: английский вариант этого длинного диалога
    # пока не переводим (UI показывает русскую строку из разметки).
    "dlg.first_send.text": {
        "ru": "Файл уходит другим лицам - только в рамках ваших прав."},

    # ---- Ф8: согласие на биометрию и включение лиц ------------------------
    # Тексты opt-in: что считается, где хранится, почему это особая
    # категория, что имена не присваиваются автоматом и как удалить данные.
    "faces.optin.title": {
        "ru": "Распознавание лиц: согласие на биометрию",
        "en": "Face recognition: biometrics consent"},
    "faces.optin.text": {
        "ru": "Распознавание лиц работает только с вашего явного согласия. "
              "Что считается: лица на кадрах ваших видео и фото, их "
              "эмбеддинги (числовые векторы для сравнения) и кропы лиц "
              "(небольшие фрагменты изображения). Где хранится: в вашем "
              "профиле на этом компьютере - строки в базе и файлы кропов; "
              "наружу ничего не уходит, индексация и сравнение выполняются "
              "локально (внешний ffmpeg извлекает кадры, модели считают "
              "лица). Это особая категория биометрии: GDPR (ст. 9), 152-ФЗ "
              "и BIPA требуют явного согласия - без него распознавание не "
              "включается. Имена не присваиваются автоматически: группа "
              "лиц остаётся безымянной, пока вы сами не назовёте человека. "
              "Удалить данные можно по человеку или все сразу в любой "
              "момент - выключение распознавания ничего не удаляет.",
        "en": "Face recognition works only with your explicit consent. "
              "What is processed: faces in frames of your videos and photos, "
              "their embeddings (numeric vectors used for comparison) and "
              "face crops (small image fragments). Where it is stored: in "
              "your profile on this computer - rows in the database and crop "
              "files; nothing leaves the machine, indexing and matching run "
              "locally (the external ffmpeg extracts frames, models compute "
              "faces). This is a special category of biometric data: GDPR "
              "(Art. 9), 152-FZ and BIPA require explicit consent - face "
              "recognition is not enabled without it. Names are not assigned "
              "automatically: a group of faces stays unnamed until you name a "
              "person yourself. You can delete the data per person or all at "
              "once at any moment - disabling recognition deletes nothing."},
    "faces.optin.check": {
        "ru": "Даю явное согласие на обработку биометрии (лица, эмбеддинги, "
              "кропы) на этом компьютере",
        "en": "I give explicit consent to biometric processing (faces, "
              "embeddings, crops) on this computer"},
    "faces.enable": {"ru": "Включить распознавание лиц",
                     "en": "Enable face recognition"},
    "faces.disable": {"ru": "Выключить распознавание лиц",
                      "en": "Disable face recognition"},
    "faces.enabled": {"ru": "Распознавание лиц включено",
                      "en": "Face recognition is on"},
    "faces.disabled": {"ru": "Распознавание лиц выключено",
                       "en": "Face recognition is off"},
    "faces.consent_at": {"ru": "Согласие на биометрию:",
                         "en": "Biometrics consent:"},
    "faces.consent_none": {"ru": "согласия на биометрию нет",
                           "en": "no biometrics consent"},
    "faces.denied.consent": {
        "ru": "Нужно явное согласие на биометрию: без него распознавание "
              "лиц не включается",
        "en": "Explicit biometrics consent is required: face recognition "
              "cannot be enabled without it"},
    "faces.denied.remote": {
        "ru": "Включение биометрии доступно только у машины сервера: "
              "локальное окно или HTTP с loopback и правом server_config",
        "en": "Enabling biometrics is available only at the server machine: "
              "the local window or HTTP from loopback with server_config"},
    "faces.disable.kept": {
        "ru": "Распознавание выключено; лица, эмбеддинги и кропы сохранены - "
              "удалить их можно по человеку или все сразу",
        "en": "Recognition is off; faces, embeddings and crops are kept - "
              "delete them per person or all at once"},
    "faces.title": {"ru": "Распознавание лиц", "en": "Face recognition"},
    "faces.status_unread": {
        "ru": "состояние лиц не прочитано",
        "en": "face state not read"},
    "faces.model_missing": {
        "ru": "Модели лиц не найдены в профиле: распознавание не запустится, "
              "пока вы не положите веса в папку профиля",
        "en": "Face models are not in the profile: recognition will not run "
              "until you put the weights into the profile folder"},
    "faces.ffmpeg_missing": {
        "ru": "ffmpeg не найден: кадры из видео не извлечь",
        "en": "ffmpeg not found: frames cannot be extracted from video"},
    "faces.indexing_idle": {
        "ru": "Индексация лиц не идёт: прогон не запущен",
        "en": "Face indexing is not running: no run started"},
    "faces.indexing_running": {
        "ru": "Индексация лиц идёт", "en": "Face indexing is running"},
    "faces.counts_persons": {"ru": "Люди:", "en": "People:"},
    "faces.counts_faces": {"ru": "Лица:", "en": "Faces:"},
    "faces.counts_unassigned": {"ru": "Без группы:", "en": "Unassigned:"},
    "faces.counts_videos": {"ru": "Видео:", "en": "Videos:"},

    # ---- служебные подсказки -------------------
    "toast.saved": {"ru": "Сохранено", "en": "Saved"},
    "toast.adult_denied": {"ru": "Подтверждение 18+ не получено",
                           "en": "18+ confirmation not received"},
    "toast.adult_hidden": {"ru": "Вкладка взрослой площадки скрыта: "
                                "подтвердите 18+",
                           "en": "The adult site tab is hidden: confirm 18+"},
    "adult.site": {"ru": "Взрослая площадка", "en": "Adult site"},
    "adult.tab_note": {"ru": "Возрастной контент", "en": "Adult content"},

    # ---- подписи HTTP-клиента (docs/SERVER-CLIENT.md S0) -------------------
    # Причина отказа приходит со стороны сервера; когда тела ответа нет, UI
    # показывает эту подпись по коду - без выдуманных данных.
    "http.pairing": {"ru": "ключ доступа не принят - привязка не завершена",
                     "en": "access key not accepted - pairing not completed"},
    "http.no_token": {"ru": "ключ доступа не получен - привязка не завершена",
                      "en": "access key not received - pairing not completed"},
    "http.scope": {"ru": "право не выдано сервером",
                   "en": "the server did not grant this right"},
    "http.missing": {"ru": "не найдено", "en": "not found"},
    "http.busy": {"ru": "на сервере уже выполняется другая операция",
                  "en": "another operation is already running on the server"},
    "http.too_large": {"ru": "слишком большой запрос для сервера",
                       "en": "request is too large for the server"},
    "http.rate": {"ru": "сервер ограничил отдачу (лимит скорости или зрителей)",
                  "en": "the server limited delivery (rate or viewer limit)"},
    "http.server": {"ru": "сервер ответил ошибкой",
                    "en": "the server answered with an error"},
    "http.bad_answer": {"ru": "неожиданный ответ сервера",
                        "en": "unexpected answer from the server"},
    "http.bad_json": {"ru": "сервер ответил не JSON",
                      "en": "the server answered with non-JSON"},
    "http.offline": {"ru": "сервер не отвечает",
                     "en": "the server does not answer"},
    "http.desktop": {"ru": "доступно только на сервере",
                     "en": "available on the server only"},
    "http.local": {"ru": "это локальная настройка клиента, серверу не передаётся",
                   "en": "this is a local client setting, not sent to the server"},

    # ---- подписи HTTP-сервера (docs/SERVER-CLIENT.md S1) -------------------
    # Их называет сервер в теле ответа: клиент показывает причину как есть,
    # а не подставляет свою подпись, когда сервер молчит.
    "http.scope_denied": {"ru": "не выдан скоуп", "en": "scope not granted"},
    "http.post_only": {"ru": "вызов метода - только POST",
                       "en": "method calls must use POST"},
    "http.get_only": {"ru": "этот маршрут читается только GET",
                      "en": "this route is read with GET only"},
    "http.bad_body": {"ru": "тело запроса не разобрано",
                      "en": "the request body was not parsed"},
    "http.body_too_large": {"ru": "тело запроса слишком большое",
                            "en": "the request body is too large"},
    "http.scopes_none": {"ru": "пустой список скоупов - доступа нет",
                         "en": "empty scope list - no access"},
    "http.tokens_broken": {"ru": "файл токенов не расшифровывается "
                                 "(DPAPI или битый файл)",
                           "en": "the token file cannot be decrypted "
                                 "(DPAPI or a broken file)"},
    "http.tokens_dpapi": {"ru": "DPAPI не удалось зашифровать токены",
                          "en": "DPAPI could not encrypt the tokens"},
    "http.tokens_limit": {"ru": "ключей достигнут лимит - сначала отзовите лишний",
                          "en": "key limit reached - revoke an extra key first"},
    # Подписи байтовых маршрутов (§3, S2): что не найдено и почему отказали.
    "http.thumb_missing": {"ru": "обложка не найдена", "en": "thumbnail not found"},
    "http.file_missing": {"ru": "файл не найден или пропал с диска",
                          "en": "file not found or gone from disk"},
    "http.subs_missing": {"ru": "субтитры не найдены", "en": "subtitles not found"},
    "http.subs_format": {"ru": "формат субтитров браузер не читает",
                         "en": "the browser cannot read this subtitle format"},
    "http.range": {"ru": "запрошенная часть файла не читается",
                   "en": "the requested byte range is not readable"},
    # Подписи HLS (§6, S3): отказ называет кодек или инструмент, а не молчит.
    "http.hls_codec": {"ru": "браузер не играет этот кодек без перекодирования "
                              "(включите «Перекодировать видео для браузера»)",
                       "en": "the browser cannot play this codec without "
                             "re-encoding (enable \"Transcode video for the browser\")"},
    "http.hls_encoder": {"ru": "в сборке ffmpeg нет нужного энкодера",
                         "en": "this ffmpeg build has no needed encoder"},
    "http.hls_no_ffmpeg": {"ru": "ffmpeg не установлен - перекладка невозможна "
                                  "(установка - кнопка в окне)",
                           "en": "ffmpeg is not installed - remux is impossible "
                                 "(install is a button in the window)"},
    "http.hls_probe_failed": {"ru": "кодек файла не прочитан",
                              "en": "the file codec was not read"},
    "http.hls_failed": {"ru": "HLS не построен", "en": "HLS was not built"},
    "http.hls_busy": {"ru": "перекладка этого видео уже идёт - подождите",
                      "en": "remux of this video is already running - wait"},
    "http.hls_segment": {"ru": "плейлист или сегмент не найдены в кеше",
                         "en": "playlist or segment not found in the cache"},
    "http.hls_image": {"ru": "изображение не воспроизводится через HLS - это не видео",
                       "en": "an image does not play over HLS - it is not a video"},
    # Страница воспроизведения клиента (S4) и её подписи: отказ называет
    # состояние строки, а не пустой плеер.
    "http.watch_missing": {"ru": "страница воспроизведения не собрана "
                                  "(нет ui_src/watch.html)",
                           "en": "the playback page is not built "
                                 "(ui_src/watch.html is missing)"},
    "watch.back": {"ru": "← Библиотека", "en": "← Library"},
    "watch.title": {"ru": "Воспроизведение", "en": "Playback"},
    "watch.loading": {"ru": "загрузка…", "en": "loading…"},
    "watch.audio": {"ru": "аудио", "en": "audio"},
    "watch.no_track": {"ru": "дорожка не скачана", "en": "track not downloaded"},
    "watch.browser_hls": {"ru": "браузер не играет HLS - нужен hls.js или Safari",
                          "en": "the browser cannot play HLS - hls.js or Safari is needed"},
    "watch.failed": {"ru": "воспроизведение не получилось", "en": "playback failed"},
    "watch.subs_show": {"ru": "Показать субтитры", "en": "Show captions"},
    "watch.subs_hide": {"ru": "Скрыть субтитры", "en": "Hide captions"},
    "watch.captions": {"ru": "Субтитры", "en": "Captions"},
    "watch.bytes": {"ru": "байты файла", "en": "file bytes"},
    "watch.thumb": {"ru": "обложка", "en": "thumbnail"},
    "watch.files_head": {"ru": "Файлы этого видео", "en": "Files of this video"},
    "watch.files_none": {"ru": "файлы не найдены", "en": "no files found"},
    "watch.hash": {"ru": "хеш выдан", "en": "hash granted"},
    "watch.hash_none": {"ru": "хеш не вычислен", "en": "hash not computed"},
    "watch.gone": {"ru": "файл пропал с диска", "en": "file gone from disk"},

    # ---- привязка и экспозиция (SV-C S6, docs/SERVER-CLIENT.md §5, §7) ----
    # Причина отказа называется всегда: «код не принят», «код истёк»,
    # «сервер не показывал код», «перебор затормозен», «адрес не в allowlist».
    "http.pair_denied": {"ru": "код привязки не принят - привязка не завершена",
                         "en": "pairing code not accepted - pairing not completed"},
    "http.pair_used": {"ru": "код привязки уже использован - покажите новый код",
                       "en": "the pairing code was already used - show a new code"},
    "http.pair_expired": {"ru": "код привязки истёк - покажите новый код",
                          "en": "the pairing code expired - show a new code"},
    "http.pair_empty": {"ru": "код привязки не введён",
                        "en": "pairing code not entered"},
    "http.pair_no_code": {"ru": "сервер не показывал код привязки - покажите код в окне",
                          "en": "the server did not show a pairing code - show the code in the window"},
    "http.pair_throttle": {"ru": "слишком много неверных попыток с этого адреса - подождите",
                           "en": "too many wrong attempts from this address - wait"},
    "http.pair_post_only": {"ru": "привязка - только POST",
                            "en": "pairing must use POST"},
    "http.pair_code_local": {"ru": "значение кода привязки показывает человек у сервера: вызов из процесса сервера или HTTP с loopback этой машины и правом server_config; с чужого адреса по HTTP отказан",
                             "en": "the pairing code value is revealed only to a person at the server: a call in the server process or HTTP from loopback with server_config; remote HTTP is refused"},
    "http.pair_listener_down": {
        "ru": "слушатель не поднят - привязка невозможна (включите доступ по HTTPS)",
        "en": "the listener is not up - pairing is impossible (turn HTTPS access on)"},
    "http.allowlist": {"ru": "адрес клиента не в allowlist - доступ не выдан",
                       "en": "the client address is not in the allowlist - access is not granted"},
    "http.allowlist_required": {
        "ru": "обычный порт (0.0.0.0) требует allowlist: без списка адресов "
              "слушатель не поднимается",
        "en": "a plain port (0.0.0.0) needs an allowlist: without a list of "
              "addresses the listener is not started"},
    "http.expose_consent": {"ru": "согласие «что уходит наружу» принимает человек у сервера: вызов из процесса сервера или HTTP с loopback этой машины и правом server_config; с чужого адреса по HTTP не принимается",
                            "en": "consent about what leaves outward is accepted only by a person at the server: the server process or HTTP from loopback with server_config; remote HTTP is not accepted"},
    "http.tokens_revoked": {"ru": "ключ отозван", "en": "key revoked"},
    "http.tokens_absent": {"ru": "ключ не найден - отзывать нечего",
                           "en": "key not found - nothing to revoke"},

    # ---- диалог согласия и привязка в интерфейсе --------------------------
    "expose.title": {"ru": "Что уходит наружу", "en": "What leaves outward"},
    "expose.text": {
        "ru": "Слушатель за пределами этого компьютера отдаёт: подписи строк "
              "библиотеки, обложки, длительности, размеры, счётчики состояния "
              "(poll) и байты медиа по запросу клиента; журнал обращений "
              "пишется на сервере. Пути дисков наружу не уходят: байты "
              "раздаются по id строки и id файла. Доступ решают скоупы на "
              "ключе, который выдал привязка; перебор кода затормозен; "
              "число ключей ограничено.",
        "en": "A listener outside this computer serves: library row captions, "
              "thumbnails, durations, sizes, state counters (poll) and media "
              "bytes on request; the access journal is written on the server. "
              "Disk paths never leave: bytes are served by row id and file id. "
              "Rights come from scopes on the key that pairing issued; code "
              "brute force is throttled; the number of keys is limited."},
    "expose.check": {"ru": "Согласие «что уходит наружу» принято",
                     "en": "Consent about what leaves outward is accepted"},
    "expose.denied": {"ru": "Согласие не принято - доступ наружу не включается",
                      "en": "Consent not accepted - outward access is not turned on"},
    "pair.title": {"ru": "Привязка к серверу", "en": "Pairing with the server"},
    "pair.code.label": {"ru": "Код привязки (6 цифр или 4 слова)",
                        "en": "Pairing code (6 digits or 4 words)"},
    "pair.code.ph": {"ru": "код от человека у сервера…",
                     "en": "the code shown by a person at the server…"},
    "pair.begin": {"ru": "Показать код привязки", "en": "Show the pairing code"},
    "pair.submit": {"ru": "Привязать этот браузер", "en": "Pair this browser"},
    "pair.note": {"ru": "Код показывает человек у сервера: локальное окно с правом server_config "
                       "или консоль этой машины; права выдаёт сервер по пресету в настройках; "
                       "код одноразовый и истёкший код не примется",
                  "en": "The code is shown by a person at the server: the local "
                       "window with server_config or this machine's console; the "
                       "server grants rights by the preset in settings; the code "
                       "is single-use and an expired code will not be accepted"},
    "pair.pairing": {"ru": "ключ принят - права:", "en": "key accepted - rights:"},
    "pair.keys": {"ru": "Ключи доступа", "en": "Access keys"},
    "pair.keys_none": {"ru": "ключей не выдано", "en": "no keys issued"},
    "pair.revoke": {"ru": "отозвать", "en": "revoke"},
    "pair.store_none": {"ru": "реестр ключей не открыт - привязка невозможна",
                        "en": "the key store is not open - pairing is impossible"},
    "tokens.store_none": {"ru": "реестр ключей не открыт - отзывать нечего",
                          "en": "the key store is not open - nothing to revoke"},
    # Состояние доступа по HTTPS (виджет карточки): поднят ли слушатель, куда,
    # принято ли согласие, активен ли код и сколько было неверных попыток.
    "pair.running": {"ru": "слушатель поднят", "en": "listener is up"},
    "pair.down": {"ru": "слушатель не поднят", "en": "listener is not up"},
    "pair.mode": {"ru": "режим:", "en": "mode:"},
    "pair.address": {"ru": "слушает:", "en": "listens on:"},
    "pair.consent_on": {"ru": "согласие принято", "en": "consent accepted"},
    "pair.consent_off": {"ru": "согласия нет", "en": "no consent"},
    "pair.attempts": {"ru": "неверных попыток привязки:",
                      "en": "wrong pairing attempts:"},
    "pair.code.active": {"ru": "код активен", "en": "code is active"},
    "pair.code.none": {"ru": "код не показан", "en": "no code shown"},
    "pair.code.expires": {"ru": "истекает через", "en": "expires in"},
    "pair.code.words": {"ru": "4 слова", "en": "4 words"},
    "pair.code.digits": {"ru": "6 цифр", "en": "6 digits"},
    "pair.allow_none": {"ru": "allowlist пуст", "en": "allowlist is empty"},
    # Виджет состояния доступа: подписи «прочитать» и «ещё не прочитано» -
    # молчания и выдуманных «ноль ключей» нет.
    "serve.refresh": {"ru": "Прочитать состояние доступа",
                      "en": "Read the access state"},
    "serve.pending": {"ru": "состояние доступа не прочитано - нажмите «Прочитать состояние»",
                      "en": "the access state was not read - press Read the access state"},
    "http.no_server": {"ru": "страница открыта не сервером - привязка невозможна",
                       "en": "the page was not opened by the server - pairing is impossible"},
    # Кнопки диалога согласия и плеера привязки.
    "expose.accept": {"ru": "Принять согласие", "en": "Accept consent"},
    "expose.decline": {"ru": "Не принимать", "en": "Do not accept"},
    "expose.dpi": {
        "ru": "Порт в зоне перехвата DPI (1024-65535, а также 80/443): трафик "
              "может замедляться или искажаться. Держите порт вне зоны "
              "(рекомендуем 444-1023, по умолчанию 1001); выключать "
              "DPI-утилиту не нужно.",
        "en": "A port inside the DPI interception zone (1024-65535, plus "
              "80/443) can be slowed or mangled. Keep the port outside that "
              "zone (444-1023 recommended, 1001 by default); turning the DPI "
              "tool off is not needed."},

    # ---- права ключа клиента (SV-C S5, docs/SERVER-CLIENT.md §4, §8) ------
    # Права клиент читает у сервера (GET /whoami). Чего не выдано - называется
    # подписью, а не серой кнопкой и не молчанием; имена скоупов не переводим:
    # их говорит сервер в 403 и они те же в реестре токенов.
    "access.granted": {"ru": "права ключа:", "en": "key rights:"},
    "access.missing": {"ru": "не выдано:", "en": "not granted:"},
    "access.unknown": {"ru": "права ключа не прочитаны",
                       "en": "key rights were not read"},
    "access.none": {"ru": "на ключе нет ни одного скоупа - доступ не выдан",
                    "en": "the key has no scopes - access is not granted"},
    "access.native": {"ru": "часть целей доступна только на сервере: диалог "
                            "папки, проводник, окно площадки, вход в аккаунт",
                      "en": "some targets are available on the server only: "
                            "the folder picker, the explorer, the site window, "
                            "the account sign-in"},

    # ---- «где я» (DESIGN-UI §1 №25) ---------------------------------------
    # На широком экране активная вкладка читается цветом + underline + фоном;
    # на узком строка вкладок может не помещаться, поэтому добавлен второй
    # индикатор - текстовая строка «Где я».
    "ui.where": {"ru": "Где я:", "en": "Where am I:"},
    "ui.where.pool": {"ru": "весь пул", "en": "whole pool"},
    "ui.where.platform": {"ru": "площадка", "en": "site"},

    # ---- M13: повтор упавших «другой дорогой» -----------------------------
    "queue.retry.label": {"ru": "Повторить упавшие", "en": "Retry failed"},
    "queue.chain.label": {"ru": "Попробовать другую дорогу",
                          "en": "Try another road"},
    "queue.chain.tip": {
        "ru": "Для упавших строк: забыть дорогу, которая выиграла, и прогнать "
              "цепочку дорог выкачки заново. Сеть пользователя не меняется - "
              "обход DPI не трогается.",
        "en": "For failed rows: forget the road that won and walk the download "
              "road chain again. The user's network is not changed - the DPI "
              "bypass is not touched."},
    "queue.chain.on": {"ru": "другая дорога прогоняется заново",
                       "en": "another road is walked again"},
    "queue.chain.off": {"ru": "прежная выигравшая дорога площадки",
                        "en": "the site road that won stays"},

    # ---- локальные предпочтения клиента (§8) ------------------------------
    # Тема, шрифт и язык применяются к этому клиенту и лежат в localStorage:
    # окно сервера от них не меняется.
    "prefs.local.note": {
        "ru": "вид этого клиента: значение сохраняется у вас и не меняет окно "
              "сервера",
        "en": "this client's view: the value is saved for you and does not "
              "change the server window"},
    "prefs.local.denied": {
        "ru": "localStorage недоступен - настройка клиента не сохранится",
        "en": "localStorage is unavailable - the client setting will not be "
              "saved"},

    # ---- поле пути вместо диалога папки (§8) ------------------------------
    # Клиент не имеет проводника сервера: путь пишется текстом, а доступность
    # проверяет сервер (storage_check и storage_set_path отвечают причиной).
    "storage.path.label": {"ru": "Путь папки на сервере",
                           "en": "Folder path on the server"},
    "storage.path.apply": {"ru": "Применить путь", "en": "Apply path"},
    "storage.add.label": {"ru": "+ Добавить папку", "en": "+ Add folder"},
    "storage.check.label": {"ru": "Проверить доступность",
                            "en": "Check availability"},
    "storage.path.tip": {
        "ru": "диалог папки доступен только на сервере: путь пишется здесь, "
              "доступность проверяет сервер",
        "en": "the folder picker is available on the server only: the path is "
              "typed here, availability is checked by the server"},
    "storage.path.none": {"ru": "путь не указан - сервер ничего не проверяет",
                          "en": "path not given - the server checks nothing"},
    "storage.client.note": {
        "ru": "хранилища правит сервер: путь и доступность читает он, проводник "
              "этого клиента отсутствует",
        "en": "storages are owned by the server: it reads the path and "
              "availability, this client has no explorer"},

    # ---- экран «О программе» (окно Flutter) -------------------------------
    # Версия приходит из get_initial (app/api/core.py: version) - второго
    # места нет. Тексты лицензий лежат ассетами окна
    # (ui_flutter/assets/licenses) и сверяются с корневыми копиями по sha256
    # (tests/test_flutter_licenses.py).
    "about.title": {"ru": "О программе", "en": "About"},
    "about.open": {"ru": "О программе и лицензии",
                   "en": "About and licenses"},
    "about.version": {"ru": "Версия", "en": "Version"},
    "about.version.unknown": {"ru": "не прочитана", "en": "not read"},
    "about.license.name": {"ru": "GPL-3.0-or-later",
                           "en": "GPL-3.0-or-later"},
    "about.license.text": {
        "ru": "Свободная программа под GNU GPL v3 или новее: её можно "
              "использовать, изучать, распространять и изменять. Исходный "
              "код открыт, текст лицензии - в списке ниже.",
        "en": "Free software under the GNU GPL v3 or later: you may use, "
              "study, share and modify it. The source is open; the license "
              "text is in the list below."},
    "about.source": {"ru": "Исходный код", "en": "Source code"},
    "about.licenses": {"ru": "Лицензии и уведомления",
                       "en": "Licenses and notices"},
    "about.license.gpl": {"ru": "Omnistash - GNU GPL-3.0-or-later",
                          "en": "Omnistash - GNU GPL-3.0-or-later"},
    "about.license.notice": {"ru": "NOTICE - авторство и товарные знаки",
                             "en": "NOTICE - authorship and trademarks"},
    "about.license.source_offer": {
        "ru": "SOURCE-OFFER.md - предложение исходного кода",
        "en": "SOURCE-OFFER.md - Corresponding Source offer"},
    "about.license.choreia": {"ru": "Choreia - MIT (медиаплеер окна)",
                              "en": "Choreia - MIT (the window's media "
                                    "player)"},
    "about.license.libmpv": {"ru": "libmpv - LGPL-2.1-or-later",
                             "en": "libmpv - LGPL-2.1-or-later"},
    "about.license.mpv": {"ru": "mpv - LGPL-2.1-or-later",
                          "en": "mpv - LGPL-2.1-or-later"},
    "about.license.ffmpeg": {"ru": "FFmpeg - LGPL-2.1-or-later",
                             "en": "FFmpeg - LGPL-2.1-or-later"},
    "about.license.libmpv_copyright": {
        "ru": "libmpv - Copyright (mpv и FFmpeg)",
        "en": "libmpv - Copyright (mpv and FFmpeg)"},
    "about.license.unreadable": {"ru": "текст лицензии не прочитан: ",
                                  "en": "license text not read: "},
    "about.all_licenses": {"ru": "Все лицензии пакетов и Flutter",
                           "en": "All package and Flutter licenses"},
    "about.third_party": {
        "ru": "Окно собрано на Flutter и Dart (BSD-3-Clause и другие "
              "permissive-лицензии). В его состав входит Choreia (MIT), а с "
              "плеером - libmpv (LGPL-2.1-or-later) с частями mpv и FFmpeg. "
              "Полные тексты компонентов - в списке выше и в "
              "THIRD_PARTY_NOTICES.md репозитория.",
        "en": "The window is built on Flutter and Dart (BSD-3-Clause and "
              "other permissive licenses). It includes Choreia (MIT) and, "
              "with the player, libmpv (LGPL-2.1-or-later) with parts of mpv "
              "and FFmpeg. Full component texts are in the list above and in "
              "the repository's THIRD_PARTY_NOTICES.md."},

    # ---- история обложек/аватаров (окно Flutter) -------------------------
    # Диалог спрашивает `get_avatar_history {kind, id}` под правом read и
    # показывает снимки с датой захвата; пустая история и отказ названы, а не
    # оставлены пустым местом.
    "detail.avatar_history": {"ru": "История обложек",
                              "en": "Cover history"},
    "detail.avatar_history.channel": {"ru": "История аватара",
                                      "en": "Avatar history"},
    "detail.avatar_history.loading": {"ru": "История загружается…",
                                      "en": "Loading history…"},
    "detail.avatar_history.empty": {
        "ru": "История пуста: сохранённых снимков нет",
        "en": "History is empty: no saved snapshots"},
    "detail.avatar_history.refused": {"ru": "История не прочитана",
                                      "en": "History could not be read"},
    "detail.avatar_history.no_reason": {"ru": "ответ без причины",
                                        "en": "no reason given"},
    "detail.avatar_history.bad_items": {
        "ru": "ответ без списка снимков",
        "en": "response has no snapshot list"},
    "detail.avatar_history.current": {"ru": "текущая обложка",
                                      "en": "current cover"},
    "detail.avatar_history.past": {"ru": "прошлая обложка",
                                   "en": "past cover"},
    "detail.avatar_history.captured": {"ru": "захвачено",
                                       "en": "captured"},
    "detail.avatar_history.source": {"ru": "источник", "en": "source"},
    "detail.avatar_history.image_broken": {"ru": "снимок не разобран",
                                           "en": "snapshot could not be decoded"},
    # ---- Flutter-окно: подписи экранов (ui_flutter/lib) -------------------
    "ui.app.no_server_message": {"ru": "Сервер не запущен: запустите ярлык Omnistash - он поднимет сервер и откроет это окно.", "en": "The server is not running: start the Omnistash shortcut - it will bring the server up and open this window."},
    "ui.stashroom_app.stashroom_hidden_section_note": {"ru": "Раздел скрыт в Stashroom: он доступен только в окне Omnistash на сервере.", "en": "The section is hidden in Stashroom: it is available only in the Omnistash window on the server."},
    "ui.shortcuts.title": {"ru": "Горячие клавиши", "en": "Keyboard shortcuts"},
    "ui.shortcuts.hint": {"ru": "Esc закрывает шпаргалку.", "en": "Esc closes the cheat sheet."},
    "ui.grid_cells.row_aria": {"ru": "Выбрать строку", "en": "Select row"},
    "ui.grid_cells.all_aria": {"ru": "Выбрать всё", "en": "Select all"},
    "ui.grid_cells.all_title": {"ru": "Выбрать всё на странице", "en": "Select all on the page"},
    "ui.video_card.no_storages_text": {"ru": "нет хранилищ - добавьте в настройках", "en": "no storages - add one in settings"},
    "ui.video_card.no_media_text": {"ru": " (нет носителя)", "en": " (no medium)"},
    "ui.video_card.enqueued_text": {"ru": "В очередь поставлено: ", "en": "Queued: "},
    "ui.player_screen.player_title": {"ru": "Плеер", "en": "Player"},
    "ui.player_screen.open_in_browser": {"ru": "Открыть в браузере", "en": "Open in browser"},
    "ui.player_screen.player_retry": {"ru": "Повторить", "en": "Retry"},
    "ui.player_screen.player_opening": {"ru": "плеер открывается…", "en": "opening the player…"},
    "ui.player_screen.no_plugin_text": {"ru": "плеер не открыт: нативная часть Choreia не подключена - плагин окна не зарегистрирован (MissingPluginException)", "en": "the player did not open: the native part of Choreia is not connected - the window plugin is not registered (MissingPluginException)"},
    "ui.player_screen.no_engine_text": {"ru": "плеер не открыт: движок libmpv не создался (create() вернул null) - libmpv-2.dll не найден или не загрузился", "en": "the player did not open: the libmpv engine was not created (create() returned null) - libmpv-2.dll was not found or did not load"},
    "ui.tabs.confirm_label": {"ru": "Подтвердить 18+", "en": "Confirm 18+"},
    "ui.tabs.hide_label": {"ru": "Скрыть вкладку", "en": "Hide tab"},
    "ui.platform_tabs.view_catalog": {"ru": "Каталог", "en": "Catalog"},
    "ui.platform_tabs.view_title": {"ru": "Режим просмотра площадки", "en": "Site view mode"},
    "ui.platform_tabs.add": {"ru": "+ Добавить", "en": "+ Add"},
    "ui.platform_tabs.add_tip": {"ru": "Добавить видео/канал/плейлист этой площадки", "en": "Add a video/channel/playlist of this site"},
    "ui.platform_tabs.empty": {"ru": "Пока пусто: добавьте видео/канал/плейлист ссылкой кнопкой «+ Добавить» — они появятся здесь.", "en": "Nothing yet: add a video/channel/playlist by link with the “+ Add” button - they will appear here."},
    "ui.platform_tabs.platforms_pending": {"ru": "площадки не прочитаны - жду ответ platforms_list", "en": "sites not read - waiting for platforms_list"},
    "ui.platform_tabs.rows_pending": {"ru": "список не прочитан - ответ без поля rows/total (list_videos)", "en": "list not read - answer without rows/total (list_videos)"},
    "ui.platform_tabs.tags_pending": {"ru": "теги площадки не прочитаны - жду ответ tags_popular", "en": "site tags not read - waiting for tags_popular"},
    "ui.platform_tabs.no_field_prefix": {"ru": "ответ сервера без поля ", "en": "server answer without the field "},
    "ui.platform_tabs.rights_pending": {"ru": "права не прочитаны - жду ответ /whoami", "en": "rights not read - waiting for /whoami"},
    "ui.platform_tabs.count_prefix": {"ru": "найдено: ", "en": "found: "},
    "ui.platform_tabs.total_pending": {"ru": "счётчик не прочитан", "en": "counter not read"},
    "ui.platform_tabs.loading": {"ru": "загружаю строки площадки…", "en": "loading site rows…"},
    "ui.platform_tabs.more": {"ru": "Показать ещё", "en": "Show more"},
    "ui.platform_tabs.tags_all": {"ru": "все", "en": "all"},
    "ui.platform_tabs.tags_title": {"ru": "Фильтр по тегам", "en": "Filter by tags"},
    "ui.platform_tabs.sort_title": {"ru": "Сортировка", "en": "Sorting"},
    "ui.platform_tabs.search_prefix": {"ru": "Поиск на ", "en": "Search on "},
    "ui.group_headers.no_tags": {"ru": "без тегов", "en": "no tags"},
    "ui.group_headers.no_album": {"ru": "без альбома", "en": "no album"},
    "ui.group_headers.toggle_label": {"ru": "Артист → Альбом", "en": "Artist → Album"},
    "ui.group_headers.loaded_prefix": {"ru": "показано ", "en": "shown "},
    "ui.group_headers.loaded_middle": {"ru": " из ", "en": " of "},
    "ui.group_headers.loaded_suffix": {"ru": " строк - группы собраны по загруженному", "en": " rows - groups are built from what is loaded"},
    "ui.group_headers.select_label": {"ru": "выбрать группу", "en": "select group"},
    "ui.group_headers.collect_label": {"ru": "В коллекцию…", "en": "To collection…"},
    "ui.group_headers.actions_label": {"ru": "действия группы", "en": "group actions"},
    "ui.group_headers.selected_prefix": {"ru": "Выбрано строк группы: ", "en": "Group rows selected: "},
    "ui.group_headers.rows_suffix": {"ru": " строк группы", "en": " group rows"},
    "ui.refresh_card.running_prefix": {"ru": "идёт ", "en": "running "},
    "ui.refresh_card.progress_prefix": {"ru": "Метаданные ", "en": "Metadata "},
    "ui.refresh_card.errors_prefix": {"ru": "ошибок ", "en": "errors "},
    "ui.refresh_card.stop": {"ru": "Остановить", "en": "Stop"},
    "ui.refresh_card.toast_prefix": {"ru": "Обновление метаданных: ", "en": "Metadata refresh: "},
    "ui.refresh_card.toast_suffix": {"ru": " видео", "en": " videos"},
    "ui.refresh_card.pending": {"ru": "метаданные не прочитаны - ход прогона пуст до ответа сервера (poll поле refresh)", "en": "metadata not read - the run progress is empty until the server answers (poll field refresh)"},
    "ui.queue_view.title": {"ru": "Очередь загрузки", "en": "Download queue"},
    "ui.queue_view.start": {"ru": "Запустить", "en": "Start"},
    "ui.queue_view.stop": {"ru": "Остановить", "en": "Stop"},
    "ui.queue_view.col_key": {"ru": "Ключ", "en": "Key"},
    "ui.queue_view.empty": {"ru": "Очередь пуста.", "en": "The queue is empty."},
    "ui.queue_view.empty_hint": {"ru": "Строки появляются из библиотеки: скачайте видео там или из карточки.", "en": "Rows come from the library: download a video there or from its card."},
    "ui.queue_view.to_library": {"ru": "Открыть библиотеку", "en": "Open the library"},
    "ui.queue_view.no_library_link": {"ru": "Переход в библиотеку недоступен: экран открыт вне оболочки вкладок.", "en": "The library is not reachable: the screen is open outside the tab shell."},
    "ui.queue_view.pending": {"ru": "очередь не прочитана - жду ответ сервера (poll поле queue)", "en": "queue not read - waiting for the server answer (poll field queue)"},
    "ui.queue_view.row_retry": {"ru": "повторить эту", "en": "retry this one"},
    "ui.queue_view.done_prefix": {"ru": "скачано ", "en": "downloaded "},
    "ui.queue_view.failed_prefix": {"ru": " · ошибок ", "en": " · errors "},
    "ui.queue_view.attempted_prefix": {"ru": " · в этой сессии ", "en": " · this session "},
    "ui.queue_view.eta_prefix": {"ru": " · осталось ", "en": " · left "},
    "ui.queue_view.speed_suffix": {"ru": "/с", "en": "/s"},
    "ui.queue_view.retried_prefix": {"ru": "В очередь возвращено: ", "en": "Returned to the queue: "},
    "ui.queue_view.requeued_prefix": {"ru": "В очередь снова: ", "en": "Queued again: "},
    "ui.queue_view.requeue_failed": {"ru": "Не удалось поставить в очередь", "en": "Could not put into the queue"},
    "ui.queue_view.ffmpeg_note": {"ru": "ffmpeg не найден: склейка, метаданные и субтитры в файл, перекодировка - недоступны.", "en": "ffmpeg not found: muxing, metadata and subtitles into the file, transcoding - unavailable."},
    "ui.queue_view.ffmpeg_install": {"ru": "Установить ffmpeg", "en": "Install ffmpeg"},
    "ui.queue_view.bot_note": {"ru": "Площадка просила войти в аккаунт («подтвердите, что вы не бот») - настройте аккаунт Google.", "en": "The site asked to sign in (“confirm you are not a bot”) - set up a Google account."},
    "ui.queue_view.account_setup": {"ru": "Настроить аккаунт", "en": "Set up account"},
    "ui.queue_view.hide": {"ru": "Скрыть", "en": "Hide"},
    "ui.sas_panel.title_prefix": {"ru": "Ваша сверка «", "en": "Your verification code «"},
    "ui.sas_panel.title_middle": {"ru": "» - сверьте ГОЛОСОМ с собеседником (его сверка - на его устройстве):", "en": "» - verify it BY VOICE with the other person (their code is on their device):"},
    "ui.sas_panel.question": {"ru": "Совпали?", "en": "Do they match?"},
    "ui.sas_panel.confirm_prefix": {"ru": "Совпало - подтвердить ", "en": "They match - confirm "},
    "ui.sas_panel.confirm_button": {"ru": "Совпало", "en": "They match"},
    "ui.sas_panel.cancel_button": {"ru": "Не совпало", "en": "They do not match"},
    "ui.sas_panel.cancelled": {"ru": "Сверка отменена - устройство не подтверждено", "en": "Verification cancelled - the device is not confirmed"},
    "ui.sas_panel.confirmed": {"ru": "Устройство подтверждено сверкой", "en": "The device is confirmed by the check"},
    "ui.sas_panel.no_addr": {"ru": "Нет адреса устройства - сначала проверьте адрес", "en": "No device address - check the address first"},
    "ui.sas_panel.start_button": {"ru": "Сверить…", "en": "Verify…"},
    "ui.sas_panel.busy": {"ru": "Сверяю…", "en": "Verifying…"},
    "ui.sas_panel.format_label": {"ru": "Формат сверки", "en": "Verification format"},
    "ui.ffmpeg_card.ffmpeg_found": {"ru": "найден: ", "en": "found: "},
    "ui.ffmpeg_card.ffmpeg_downloading": {"ru": "скачивается ", "en": "downloading "},
    "ui.ffmpeg_card.ffmpeg_absent": {"ru": "не установлен", "en": "not installed"},
    "ui.ffmpeg_card.transcode_absent_note": {"ru": "ffmpeg не найден - перекодировка недоступна. ", "en": "ffmpeg not found - transcoding is unavailable. "},
    "ui.ffmpeg_card.install_from_note": {"ru": "Установить ffmpeg", "en": "Install ffmpeg"},
    "ui.ffmpeg_card.ffmpeg_title": {"ru": "Установка FFmpeg", "en": "FFmpeg installation"},
    "ui.ffmpeg_card.ffmpeg_stop": {"ru": "Остановить", "en": "Stop"},
    "ui.ffmpeg_card.ffmpeg_retry": {"ru": "Повторить", "en": "Retry"},
    "ui.ffmpeg_card.ffmpeg_close": {"ru": "Закрыть", "en": "Close"},
    "ui.ffmpeg_card.ffmpeg_cancel": {"ru": "Отмена", "en": "Cancel"},
    "ui.ffmpeg_card.ffmpeg_install": {"ru": "Скачать FFmpeg", "en": "Download FFmpeg"},
    "ui.ffmpeg_card.ffmpeg_installed": {"ru": "FFmpeg установлен", "en": "FFmpeg is installed"},
    "ui.ffmpeg_card.ffmpeg_failed": {"ru": "Не удалось: ", "en": "Failed: "},
    "ui.ffmpeg_card.ffmpeg_head": {"ru": "Склейка видео и аудио, метаданные, субтитры внутрь файла и перекодировка требуют ffmpeg - внешнего инструмента под GPL.", "en": "Muxing video and audio, metadata, subtitles into the file and transcoding require ffmpeg - an external tool under the GPL."},
    "ui.ffmpeg_card.ffmpeg_gpl_note": {"ru": "Omnistash его не содержит и не распространяет: вы скачиваете его сами с gyan.dev (при недоступности - зеркало BtbN на GitHub). Файлы встают ", "en": "Omnistash does not contain or distribute it: you download it yourself from gyan.dev (or the BtbN mirror on GitHub if unavailable). Files are placed "},
    "ui.faces_card.people": {"ru": "Люди", "en": "People"},
    "ui.account_card.accounts_open_button": {"ru": "Аккаунты: вход и куки…", "en": "Accounts: sign-in and cookies…"},
    "ui.account_card.accounts_import_button": {"ru": "Импортировать cookies.txt…", "en": "Import cookies.txt…"},
    "ui.account_card.account_forget_button": {"ru": "забыть", "en": "forget"},
    "ui.account_card.account_empty_note": {"ru": "Аккаунтов нет: куки применяются только у источников, к которым аккаунт привязан.", "en": "No accounts: cookies apply only to the sources the account is attached to."},
    "ui.account_card.accounts_pending": {"ru": "аккаунты не прочитаны - список пуст до ответа сервера (poll поле account)", "en": "accounts not read - the list is empty until the server answers (poll field account)"},
    "ui.account_card.account_overlay_title": {"ru": "Вход в Google", "en": "Google sign-in"},
    "ui.account_card.account_head": {"ru": "Чтобы качать возрастной контент и не получать «подтвердите, что вы не бот», качалке нужны куки вашей сессии YouTube.", "en": "To download age-restricted content and avoid “confirm you are not a bot”, the downloader needs cookies from your YouTube session."},
    "ui.account_card.account_how_note": {"ru": "Как это работает: отдельное окно входа больше не открывается - вход OAuth поднимает страницу подтверждения в системном браузере на машине сервера (PKCE, client_secret нигде), подтверждённый код возвращается на loopback этой машины и становится аккаунтом. Второй путь: вставьте ниже содержимое cookies.txt (экспорт из Firefox; из свежих Chrome/Edge экспорт сломан - шифрование v127+). Копии кук хранятся зашифрованными (DPAPI - привязка к Windows-учётке сервера, на другой машине файл бесполезен). Мы ничего не отправляем наружу: и запросы, и хранение - только на этом компьютере. Войдя, вы соглашаетесь с правилами площадки; аккаунт можно забыть в любой момент.", "en": "How it works: a separate sign-in window no longer opens - the OAuth flow brings up a confirmation page in the system browser on the server machine (PKCE, no client_secret anywhere), and the confirmed code comes back to loopback on this machine and becomes an account. Second path: paste the contents of cookies.txt below (exported from Firefox; export from recent Chrome/Edge is broken - v127+ encryption). Cookie copies are stored encrypted (DPAPI - bound to the server's Windows account; the file is useless on another machine). We send nothing outward: both requests and storage stay on this computer. By signing in you agree to the site's rules; the account can be forgotten at any moment."},
    "ui.account_card.account_waiting_line": {"ru": "Вход ждёт подтверждения: откройте страницу в браузере на машине сервера", "en": "Sign-in is waiting for confirmation: open the page in a browser on the server machine"},
    "ui.account_card.account_exchanging": {"ru": "Обмен кода на ключ…", "en": "Exchanging the code for a key…"},
    "ui.account_card.account_done": {"ru": "Вход выполнен: refresh-токен сохранён в профиле сервера.", "en": "Signed in: the refresh token is stored in the server profile."},
    "ui.account_card.cookies_placeholder": {"ru": "содержимое cookies.txt (Netscape-формат)…", "en": "contents of cookies.txt (Netscape format)…"},
    "ui.account_card.cookies_aria_label": {"ru": "Содержимое cookies.txt", "en": "Contents of cookies.txt"},
    "ui.account_card.o_auth_start_button": {"ru": "Войти через браузер сервера (OAuth)", "en": "Sign in through the server browser (OAuth)"},
    "ui.account_card.o_auth_status_button": {"ru": "Состояние входа", "en": "Sign-in state"},
    "ui.account_card.o_auth_forget_button": {"ru": "Забыть вход OAuth", "en": "Forget the OAuth sign-in"},
    "ui.account_card.cookies_apply_button": {"ru": "Добавить куки из вставленного текста", "en": "Add cookies from the pasted text"},
    "ui.account_card.account_close": {"ru": "Закрыть", "en": "Close"},
    "ui.account_card.o_auth_start_toast": {"ru": "Вход идёт: подтвердите его в браузере на машине сервера", "en": "Sign-in in progress: confirm it in the browser on the server machine"},
    "ui.account_card.o_auth_forget_toast": {"ru": "Вход OAuth забыт: сохранённые токены удалены из профиля", "en": "OAuth sign-in forgotten: saved tokens were removed from the profile"},
    "ui.account_card.import_toast": {"ru": "Аккаунт добавлен из переданных кук", "en": "Account added from the provided cookies"},
    "ui.account_card.o_auth_start_reason": {"ru": "Запуск OAuth-цикла", "en": "Starting the OAuth flow"},
    "ui.account_card.o_auth_forget_reason": {"ru": "Вход забыт", "en": "Sign-in forgotten"},
    "ui.first_run.aup_text": {"ru": "Участие в mesh и функция relay работают в рамках документа\ndocs/ACCEPTABLE_USE.md (лежит рядом с программой): контент - только ваши права, передача - другим лицам, relay - opt-in с квотами.\n\nБез принятия правил функции mesh/relay не включаются.", "en": "Mesh participation and the relay feature work within docs/ACCEPTABLE_USE.md (shipped next to the program): content - only what you have rights to, transfer - to other people, relay - opt-in with quotas.\n\nWithout accepting the rules, the mesh/relay features are not enabled."},
    "ui.first_run.aup_accept": {"ru": "Принять", "en": "Accept"},
    "ui.first_run.aup_decline": {"ru": "Отклонить", "en": "Decline"},
    "ui.first_run.aup_accepted": {"ru": "Правила приняты - спасибо", "en": "Rules accepted - thank you"},
    "ui.first_run.aup_denied": {"ru": "Правила не приняты - mesh/relay остаются выключенными", "en": "Rules not accepted - mesh/relay stay off"},
    "ui.first_run.aup_rights_pending": {"ru": "права ключа ещё не прочитаны - принятие не отправляется", "en": "key rights not read yet - acceptance is not sent"},
    "ui.first_run.wizard_title": {"ru": "Где хранить видео?", "en": "Where to store videos?"},
    "ui.first_run.wizard_text": {"ru": "Omnistash индексирует и скачивает в папки-хранилища. Укажите первую: позже можно добавить ещё (внешний диск, сетевой шар) и выбрать, куда качать, при каждой загрузке.", "en": "Omnistash indexes and downloads into storage folders. Point out the first one: you can add more later (an external disk, a network share) and choose where to download for each download."},
    "ui.first_run.wizard_muted": {"ru": "Папку можно сменить в любой момент в настройках; смена пути не перекачивает файлы.", "en": "The folder can be changed at any time in settings; changing the path does not re-download files."},
    "ui.first_run.wizard_path_label": {"ru": "Путь папки хранилища", "en": "Storage folder path"},
    "ui.first_run.wizard_path_hint": {"ru": "путь папки хранилища…", "en": "storage folder path…"},
    "ui.first_run.wizard_add": {"ru": "Добавить папку", "en": "Add folder"},
    "ui.first_run.wizard_later": {"ru": "Настроить позже", "en": "Set up later"},
    "ui.adult_site.view_catalog": {"ru": "Каталог", "en": "Catalog"},
    "ui.adult_site.view_title": {"ru": "Режим просмотра площадки", "en": "Site view mode"},
    "ui.adult_site.add": {"ru": "+ Добавить", "en": "+ Add"},
    "ui.adult_site.add_tip": {"ru": "Добавить видео/канал/плейлист этой площадки", "en": "Add a video/channel/playlist of this site"},
    "ui.adult_site.empty": {"ru": "Пока пусто: добавьте видео/канал/плейлист ссылкой кнопкой «+ Добавить» — они появятся здесь.", "en": "Nothing yet: add a video/channel/playlist by link with the “+ Add” button - they will appear here."},
    "ui.adult_site.rows_pending": {"ru": "список не прочитан - ответ без поля rows/total (list_videos)", "en": "list not read - answer without rows/total (list_videos)"},
    "ui.adult_site.tags_pending": {"ru": "теги площадки не прочитаны - жду ответ tags_popular", "en": "site tags not read - waiting for tags_popular"},
    "ui.adult_site.rights_pending": {"ru": "права не прочитаны - жду ответ /whoami", "en": "rights not read - waiting for /whoami"},
    "ui.adult_site.no_field_prefix": {"ru": "ответ сервера без поля ", "en": "server answer without the field "},
    "ui.adult_site.count_prefix": {"ru": "найдено: ", "en": "found: "},
    "ui.adult_site.total_pending": {"ru": "счётчик не прочитан", "en": "counter not read"},
    "ui.adult_site.loading": {"ru": "загружаю строки площадки…", "en": "loading site rows…"},
    "ui.adult_site.more": {"ru": "Показать ещё", "en": "Show more"},
    "ui.adult_site.tags_all": {"ru": "все", "en": "all"},
    "ui.adult_site.tags_title": {"ru": "Фильтр по тегам", "en": "Filter by tags"},
    "ui.adult_site.sort_title": {"ru": "Сортировка", "en": "Sorting"},
    "ui.adult_site.platform_missing": {"ru": "взрослая площадка не названа ответом platforms_list - открывать нечего", "en": "the adult site is not named by the platforms_list answer - nothing to open"},
    "ui.people_view.people_title": {"ru": "Люди", "en": "People"},
    "ui.people_view.people_unnamed": {"ru": "Без имени", "en": "Unnamed"},
    "ui.people_view.people_search_hint": {"ru": "Поиск по имени", "en": "Search by name"},
    "ui.people_view.person_search": {"ru": "Поиск человека", "en": "Search for a person"},
    "ui.people_view.people_show_hidden": {"ru": "Показать скрытых", "en": "Show hidden"},
    "ui.people_view.people_unassigned": {"ru": "Неразобранные лица", "en": "Unassigned faces"},
    "ui.people_view.people_recluster": {"ru": "Пересобрать группы", "en": "Rebuild groups"},
    "ui.people_view.people_empty": {"ru": "Людей нет: лица ещё не сгруппированы", "en": "No people: faces are not grouped yet"},
    "ui.people_view.people_no_matches": {"ru": "Ничего не найдено по фильтру", "en": "Nothing matches the filter"},
    "ui.people_view.people_unread": {"ru": "люди не прочитаны: people_list не ответил", "en": "people not read: people_list did not answer"},
    "ui.people_view.people_rights_pending": {"ru": "права не прочитаны - цель не подписана", "en": "rights not read - the target is not signed"},
    "ui.people_view.people_faces_prefix": {"ru": "лиц: ", "en": "faces: "},
    "ui.people_view.people_hidden_badge": {"ru": "скрыт", "en": "hidden"},
    "ui.people_view.people_adult_hidden": {"ru": "Взрослые люди скрыты: подтвердите, что вам есть 18 лет", "en": "Adult people are hidden: confirm that you are 18 or older"},
    "ui.people_view.people_adult_confirm": {"ru": "Подтвердить 18+", "en": "Confirm 18+"},
    "ui.people_view.people_adult_kept": {"ru": "Взрослые люди остаются скрытыми: подтверждение 18+ не получено", "en": "Adult people stay hidden: 18+ confirmation was not received"},
    "ui.people_view.people_feature_off": {"ru": "Распознавание лиц выключено: группы не обновляются, список остаётся", "en": "Face recognition is off: groups are not updated, the list stays"},
    "ui.people_view.people_models_missing": {"ru": "Модели лиц не установлены: новые лица не индексируются", "en": "Face models are not installed: new faces are not indexed"},
    "ui.people_view.people_ffmpeg_missing": {"ru": "ffmpeg не найден: лица из видео не индексируются, фото - индексируются", "en": "ffmpeg not found: faces from videos are not indexed, photos are"},
    "ui.people_view.people_index_hint": {"ru": "Лица ищутся только в видео и фото: аудио не индексируется", "en": "Faces are searched only in videos and photos: audio is not indexed"},
    "ui.people_view.people_unassigned_done": {"ru": "Готово: неразобранные лица собраны в новые безымянные группы", "en": "Done: unassigned faces are gathered into new unnamed groups"},
    "ui.people_view.people_recluster_done": {"ru": "Готово: группы пересобраны", "en": "Done: groups rebuilt"},
    "ui.people_view.people_media_video": {"ru": "видео", "en": "video"},
    "ui.people_view.people_media_photo": {"ru": "фото", "en": "photo"},
    "ui.people_view.people_close": {"ru": "Закрыть", "en": "Close"},
    "ui.person_detail.title": {"ru": "Человек", "en": "Person"},
    "ui.person_detail.rename": {"ru": "Переименовать", "en": "Rename"},
    "ui.person_detail.hide": {"ru": "Скрыть", "en": "Hide"},
    "ui.person_detail.show": {"ru": "Показать", "en": "Show"},
    "ui.person_detail.merge": {"ru": "Объединить…", "en": "Merge…"},
    "ui.person_detail.split": {"ru": "Разделить…", "en": "Split…"},
    "ui.person_detail.delete": {"ru": "Удалить данные человека", "en": "Delete the person's data"},
    "ui.person_detail.faces": {"ru": "Лица", "en": "Faces"},
    "ui.person_detail.videos": {"ru": "Видео и фото", "en": "Videos and photos"},
    "ui.person_detail.save": {"ru": "Сохранить", "en": "Save"},
    "ui.person_detail.name_label": {"ru": "Имя человека", "en": "Person name"},
    "ui.person_detail.unread": {"ru": "карточка человека не прочитана", "en": "the person card was not read"},
    "ui.person_detail.no_faces": {"ru": "Лиц нет", "en": "No faces"},
    "ui.person_detail.video_unknown": {"ru": "название не прочитано", "en": "title not read"},
    "ui.person_detail.face_no_crop": {"ru": "кроп не сохранён", "en": "crop not saved"},
    "ui.person_detail.face_human": {"ru": "привязано вручную", "en": "attached manually"},
    "ui.person_detail.delete_title": {"ru": "Удалить данные человека", "en": "Delete the person's data"},
    "ui.person_detail.delete_head": {"ru": "Удалить данные человека «", "en": "Delete the data of the person «"},
    "ui.person_detail.delete_tail": {"ru": " лиц вернутся в авто-пул: кропы и эмбеддинги этого человека стираются, сами лица не пропадают. Видео и фото на диске не трогаются.", "en": " faces will return to the auto pool: the crops and embeddings of this person are erased, the faces themselves do not disappear. Videos and photos on disk are not touched."},
    "ui.person_detail.delete_check": {"ru": "Я понимаю и подтверждаю", "en": "I understand and confirm"},
    "ui.person_detail.delete_apply": {"ru": "Удалить", "en": "Delete"},
    "ui.person_detail.split_title": {"ru": "Разделить человека", "en": "Split the person"},
    "ui.person_detail.split_text": {"ru": "Отмеченные лица уйдут в нового безымянного человека - его можно назвать потом.", "en": "The marked faces will go to a new unnamed person - you can name it later."},
    "ui.person_detail.split_apply": {"ru": "Отделить", "en": "Detach"},
    "ui.person_detail.merge_title": {"ru": "Объединить с…", "en": "Merge with…"},
    "ui.person_detail.merge_text": {"ru": "Лица выбранного человека перейдут к этому, а сам он исчезнет из списка.", "en": "The faces of the selected person will move to this one, and it will disappear from the list."},
    "ui.person_detail.merge_apply": {"ru": "Объединить", "en": "Merge"},
    "ui.person_detail.assign_title": {"ru": "Назначить лицо", "en": "Assign a face"},
    "ui.person_detail.this_is": {"ru": "Это ", "en": "This is "},
    "ui.person_detail.new": {"ru": "Новый человек", "en": "New person"},
    "ui.person_detail.merge_with": {"ru": "Объединить с…", "en": "Merge with…"},
    "ui.person_detail.unassign": {"ru": "Отвязать от человека", "en": "Unassign from the person"},
    "ui.person_detail.no_people": {"ru": "Людей для выбора нет", "en": "No people to choose"},
    "ui.person_detail.face_prefix": {"ru": "лицо ", "en": "face "},
    "ui.dedupe_dialog.dedupe_title": {"ru": "Сверка и дубликаты", "en": "Verification and duplicates"},
    "ui.dedupe_dialog.dedupe_toolbar_label": {"ru": "Дубликаты", "en": "Duplicates"},
    "ui.dedupe_dialog.verify_button": {"ru": "Целостность", "en": "Integrity"},
    "ui.dedupe_dialog.verify_stop_label": {"ru": "Остановить проверку", "en": "Stop the check"},
    "ui.dedupe_dialog.verify_progress_prefix": {"ru": "Проверка ", "en": "Checking "},
    "ui.dedupe_dialog.verify_repair_prefix": {"ru": "Перекачать битые (", "en": "Re-download broken ("},
    "ui.dedupe_dialog.verify_hide": {"ru": "Скрыть", "en": "Hide"},
    "ui.dedupe_dialog.verify_hash_mismatch": {"ru": " - хеш не совпал", "en": " - hash mismatch"},
    "ui.dedupe_dialog.verify_queued_prefix": {"ru": "В очередь поставлено: ", "en": "Queued: "},
    "ui.dedupe_dialog.verify_pending_state": {"ru": "проверка не прочитана - состояние пусто до ответа сервера (poll поле verify)", "en": "check not read - the state is empty until the server answers (poll field verify)"},
    "ui.dedupe_dialog.dedupe_moves_prefix": {"ru": "Возможные переезды (", "en": "Possible moves ("},
    "ui.dedupe_dialog.dedupe_moves_hint": {"ru": "Файл совпал по хешу с записью, которая указывает на недоступное хранилище: проверить нечем, поэтому я не стал гадать. Скажите, что произошло.", "en": "The file matched by hash a record pointing to an unavailable storage: there is nothing to check it against, so I did not guess. Tell me what happened."},
    "ui.dedupe_dialog.dedupe_move_keep": {"ru": "Переехал", "en": "Moved"},
    "ui.dedupe_dialog.dedupe_move_copy": {"ru": "Это копия", "en": "It is a copy"},
    "ui.dedupe_dialog.dedupe_from_prefix": {"ru": "запись была в: ", "en": "the record was in: "},
    "ui.dedupe_dialog.dedupe_from_unknown": {"ru": "неизвестном месте", "en": "an unknown place"},
    "ui.dedupe_dialog.dedupe_groups_prefix": {"ru": "Дубликаты (", "en": "Duplicates ("},
    "ui.dedupe_dialog.dedupe_groups_middle": {"ru": " групп, ", "en": " groups, "},
    "ui.dedupe_dialog.dedupe_groups_suffix": {"ru": " файлов)", "en": " files)"},
    "ui.dedupe_dialog.dedupe_hint": {"ru": "Оставьте одну копию - остальные будут удалены с диска вместе с их сайдкарами.", "en": "Keep one copy - the rest will be deleted from disk together with their sidecars."},
    "ui.dedupe_dialog.dedupe_keep_selected": {"ru": "Оставить выбранную", "en": "Keep the selected one"},
    "ui.dedupe_dialog.dedupe_empty": {"ru": "Копий не найдено: у каждого видео на диске лежит одна копия.", "en": "No copies found: every video on disk has one copy."},
    "ui.dedupe_dialog.dedupe_kept_prefix": {"ru": "Оставлена копия: ", "en": "Kept copy: "},
    "ui.dedupe_dialog.dedupe_partial_suffix": {"ru": " (часть не удалилась)", "en": " (part was not deleted)"},
    "ui.dedupe_dialog.dedupe_copy_toast": {"ru": "Принято: пара остаётся в разделе «Дубликаты»", "en": "Accepted: the pair stays in the “Duplicates” section"},
    "ui.dedupe_dialog.dedupe_choose_keep": {"ru": "Выберите, какую копию оставить", "en": "Choose which copy to keep"},
    "ui.dedupe_dialog.dedupe_section_title": {"ru": "Дубликаты", "en": "Duplicates"},
    "ui.dedupe_dialog.dedupe_confirm_title": {"ru": "Удалить остальные копии с диска?", "en": "Delete the other copies from disk?"},
    "ui.dedupe_dialog.dedupe_confirm_head": {"ru": "Останется: ", "en": "Will stay: "},
    "ui.dedupe_dialog.dedupe_confirm_count_prefix": {"ru": ". Будет удалено файлов: ", "en": ". Files to delete: "},
    "ui.dedupe_dialog.dedupe_confirm_check": {"ru": "Я понимаю и подтверждаю", "en": "I understand and confirm"},
    "ui.dedupe_dialog.duplicates_pending": {"ru": "дубликаты не прочитаны - список пуст до ответа сервера (цель duplicates)", "en": "duplicates not read - the list is empty until the server answers (target duplicates)"},
    "ui.dedupe_dialog.duplicates_no_field": {"ru": "ответ сервера без поля groups", "en": "server answer without the field groups"},
    "ui.migrate_dialog.migrate_title": {"ru": "Перенос в другое хранилище", "en": "Move to another storage"},
    "ui.migrate_dialog.migrate_toolbar_label": {"ru": "Перенести…", "en": "Move…"},
    "ui.migrate_dialog.migrate_target_label": {"ru": "Перенести в:", "en": "Move to:"},
    "ui.migrate_dialog.migrate_pending": {"ru": "Считаю, что и сколько переедет…", "en": "Counting what and how much will move…"},
    "ui.migrate_dialog.migrate_fact_files": {"ru": "Файлов", "en": "Files"},
    "ui.migrate_dialog.migrate_fact_bytes": {"ru": "Объём", "en": "Size"},
    "ui.migrate_dialog.migrate_fact_conflicts": {"ru": "Конфликтов имён", "en": "Name conflicts"},
    "ui.migrate_dialog.migrate_fact_already": {"ru": "Уже на месте", "en": "Already in place"},
    "ui.migrate_dialog.migrate_fact_missing": {"ru": "Не найдено на диске", "en": "Not found on disk"},
    "ui.migrate_dialog.migrate_conflict_note": {"ru": "Конфликты пропускаются: в цели уже лежит файл с тем же именем, но другим содержимым.", "en": "Conflicts are skipped: the target already has a file with the same name but different contents."},
    "ui.migrate_dialog.migrate_missing_note": {"ru": "Этих файлов больше нет: их перенести некуда, следующий скан отметит их как пропавшие.", "en": "These files are gone: there is nowhere to move them, the next scan will mark them as missing."},
    "ui.migrate_dialog.migrate_hint": {"ru": "Копия проверяется контрольной суммой, оригинал удаляется последним - только после успешной проверки. Остановку можно нажать в любой момент.", "en": "The copy is checked by checksum, the original is deleted last - only after a successful check. Stop can be pressed at any moment."},
    "ui.migrate_dialog.migrate_start_prefix": {"ru": "Начать перенос (", "en": "Start the move ("},
    "ui.migrate_dialog.migrate_stop": {"ru": "Остановить", "en": "Stop"},
    "ui.migrate_dialog.migrate_close": {"ru": "Закрыть", "en": "Close"},
    "ui.migrate_dialog.migrate_progress_files": {"ru": " файл(ов) · ", "en": " file(s) · "},
    "ui.migrate_dialog.migrate_progress_of": {"ru": " из ", "en": " of "},
    "ui.migrate_dialog.migrate_no_target": {"ru": "хранилище не выбрано - переносить некуда", "en": "storage not selected - nowhere to move"},
    "ui.migrate_dialog.migrate_confirm_head": {"ru": "Файлов (", "en": "Files ("},
    "ui.migrate_dialog.migrate_confirm_tail": {"ru": ") будет скопировано в целевое хранилище, оригинал удалится только после проверки контрольной суммы.", "en": ") will be copied to the target storage, the original is deleted only after a checksum check."},
    "ui.migrate_dialog.migrate_confirm_check": {"ru": "Я понимаю и подтверждаю", "en": "I understand and confirm"},
    "ui.migrate_dialog.disk_accept_label": {"ru": "Принять", "en": "Accept"},
    "ui.migrate_dialog.disk_decline_label": {"ru": "Отклонить", "en": "Decline"},
    "ui.migrate_dialog.migrate_pending_state": {"ru": "перенос не прочитан - ход пуст до ответа сервера (poll поле migrate)", "en": "move not read - progress is empty until the server answers (poll field migrate)"},
    "ui.repack_dialog.title": {"ru": "Переупаковка по шаблону", "en": "Repack by template"},
    "ui.repack_dialog.toolbar_label": {"ru": "Переупаковать…", "en": "Repack…"},
    "ui.repack_dialog.area_prefix": {"ru": "Область: ", "en": "Area: "},
    "ui.repack_dialog.template_prefix": {"ru": "шаблон: ", "en": "template: "},
    "ui.repack_dialog.pending": {"ru": "Считаю, что и как переименуется…", "en": "Counting what and how it will be renamed…"},
    "ui.repack_dialog.conflict_note": {"ru": "Конфликты пропускаются: в целевой папке уже лежит чужой файл с таким именем.", "en": "Conflicts are skipped: the target folder already has a foreign file with that name."},
    "ui.repack_dialog.no_meta_note": {"ru": "Без метаданных: этих файлов касается шаблон, но построить путь не из чего - они остаются как есть.", "en": "Without metadata: the template touches these files, but there is nothing to build the path from - they stay as they are."},
    "ui.repack_dialog.hint": {"ru": "Переименование идёт внутри того же хранилища: сайдкар, субтитры и обложка меняют имя вместе с видео, папки создаются сами, пустые убираются. Отмена безопасна. Чтобы уехать на другой диск - «Перенести…».", "en": "Renaming happens inside the same storage: the sidecar, subtitles and cover change name together with the video, folders are created automatically and empty ones are removed. Cancel is safe. To move to another disk - “Move…”."},
    "ui.repack_dialog.fact_rename": {"ru": "Будет переименовано", "en": "Will be renamed"},
    "ui.repack_dialog.fact_unchanged": {"ru": "Уже по шаблону", "en": "Already by template"},
    "ui.repack_dialog.fact_conflicts": {"ru": "Конфликтов имён", "en": "Name conflicts"},
    "ui.repack_dialog.fact_no_meta": {"ru": "Без метаданных", "en": "Without metadata"},
    "ui.repack_dialog.fact_bytes": {"ru": "Объём", "en": "Size"},
    "ui.repack_dialog.start_prefix": {"ru": "Начать (", "en": "Start ("},
    "ui.repack_dialog.stop": {"ru": "Остановить", "en": "Stop"},
    "ui.repack_dialog.close": {"ru": "Закрыть", "en": "Close"},
    "ui.repack_dialog.started_prefix": {"ru": "Переименованию: ", "en": "To rename: "},
    "ui.repack_dialog.progress_suffix": {"ru": " файл(ов)", "en": " file(s)"},
    "ui.repack_dialog.more_prefix": {"ru": "… и ещё ", "en": "… and "},
    "ui.repack_dialog.scope_selected_prefix": {"ru": "выделенные строки: ", "en": "selected rows: "},
    "ui.repack_dialog.scope_channel_prefix": {"ru": "канал «", "en": "channel «"},
    "ui.repack_dialog.scope_playlist_prefix": {"ru": "плейлист «", "en": "playlist «"},
    "ui.repack_dialog.scope_pool": {"ru": "весь Пул", "en": "the whole Pool"},
    "ui.repack_dialog.pending_state": {"ru": "переупаковка не прочитана - ход пуст до ответа сервера (poll поле repack)", "en": "repack not read - progress is empty until the server answers (poll field repack)"},
    "ui.stashroom_connect.bad_address": {"ru": "Адрес сервера не разобран: нужен host:port (например 192.168.1.10:1001)", "en": "Server address not parsed: host:port is needed (for example 192.168.1.10:1001)"},
    "ui.stashroom_connect.bad_pin": {"ru": "Отпечаток сертификата - 64 hex-символа sha256 (при первой привязке поле можно оставить пустым)", "en": "Certificate fingerprint - 64 hex chars of sha256 (on the first pairing the field may stay empty)"},
    "ui.stashroom_connect.code_empty": {"ru": "Одноразовый код пуст - привязка не отправлена", "en": "The one-time code is empty - pairing was not sent"},
    "ui.stashroom_connect.no_read": {"ru": "Сервер выдал ключ без права read: библиотека недоступна - попросите ключ с правом чтения", "en": "The server issued a key without the read right: the library is unavailable - ask for a key with the read right"},
    "ui.stashroom_connect.no_token": {"ru": "Сервер не выдал ключ в ответе привязки", "en": "The server did not issue a key in the pairing answer"},
    "ui.stashroom_connect.pin_declined": {"ru": "Отпечаток не подтверждён: подключение отменено", "en": "Fingerprint not confirmed: connection cancelled"},
    "ui.stashroom_connect.pin_mismatch": {"ru": "Отпечаток сертификата не совпал с пином сервера", "en": "The certificate fingerprint did not match the server pin"},
    "ui.settings.settings_intro": {"ru": "Изменения сохраняются сразу на сервере этой машины. Значение пишется только при изменении; отказ сервера называется его текстом.", "en": "Changes are saved immediately on this machine's server. A value is written only when it changes; a server refusal is named by its text."},
    "ui.settings.settings_search_hint": {"ru": "Поиск по настройкам", "en": "Search in settings"},
    "ui.settings.settings_no_matches": {"ru": "Ничего не найдено: измените запрос", "en": "Nothing found: change the query"},
    "ui.settings.settings_hint_info": {"ru": "Полный текст подсказки", "en": "Full hint text"},
    "ui.settings.settings_main_group": {"ru": "Основное", "en": "Main"},
    "ui.settings.settings_advanced_group": {"ru": "Дополнительно", "en": "Advanced"},
    "ui.settings.legal_aup_text": {"ru": "Участие в mesh - это передача файлов ДРУГИМ ЛИЦАМ в рамках ваших прав (docs/ACCEPTABLE_USE.md).", "en": "Mesh participation means transferring files to OTHER PEOPLE within your rights (docs/ACCEPTABLE_USE.md)."},
    "ui.settings.legal_accept": {"ru": "Принять", "en": "Accept"},
    "ui.settings.mesh_confirm_title": {"ru": "Включить участие в mesh?", "en": "Enable mesh participation?"},
    "ui.settings.mesh_confirm_text": {"ru": "Наружу будут уходить: ваш адрес (когда поднят сервер) и id запрашиваемых видео. Метаданные от участников НЕ принимаются никогда - только файлы, и те проверяются (sha256, структура, стоп-лист «несовпадений»).\n\nС роутера также будет запрошен проброс порта (UPnP) - это меняет настройки роутера; выключается настройкой «Проброс порта через роутер» в этой же секции.\n\nПрограмма один раз разрешит себя в брандмауэр Windows (входящий порт) - без него к вам не смогут подключиться; если понадобятся права администратора, журнал даст готовую команду.\n\nВы отдаёте файлы только тем, кому они нужны, и только в рамках ваших прав (docs/ACCEPTABLE_USE.md).\n\nПродолжить?", "en": "Outward will go: your address (when the server is up) and the ids of requested videos. Metadata from participants is NEVER accepted - only files, and those are checked (sha256, structure, a stop list of “mismatches”).\n\nA port forward (UPnP) will also be requested from the router - this changes the router settings; it is turned off by the “Port forwarding through the router” setting in the same section.\n\nThe program will once allow itself through the Windows firewall (inbound port) - without it nobody can connect to you; if administrator rights are needed, the log will give a ready command.\n\nYou give files only to those who need them and only within your rights (docs/ACCEPTABLE_USE.md).\n\nContinue?"},
    "ui.settings.save_enter_hint": {"ru": "Enter - сохранить значение", "en": "Enter - save the value"},
    "ui.settings.secret_set_label": {"ru": "установлен", "en": "set"},
    "ui.settings.secret_unset_label": {"ru": "не установлен", "en": "not set"},
    "ui.settings.secret_no_value_hint": {"ru": "значение в снимок не уходит: карточка читает признак «установлен» и вписывает новое", "en": "the value does not go into the snapshot: the card reads the “set” flag and types a new one"},
    "ui.tiles.no_thumb_label": {"ru": "нет обложки", "en": "no cover"},
    "ui.tiles.tile_check_aria": {"ru": "Выбрать плитку", "en": "Select tile"},
    "ui.tiles.tile_play_aria": {"ru": "Открыть в плеере", "en": "Open in player"},
    "ui.tiles.view_toggle_aria": {"ru": "Вид библиотеки", "en": "Library view"},
    "ui.tiles.view_list_label": {"ru": "Списком", "en": "As a list"},
    "ui.tiles.view_grid_label": {"ru": "Плиткой с превью", "en": "Tiles with previews"},
    "ui.tiles.size_toggle_aria": {"ru": "Размер плитки", "en": "Tile size"},
    "ui.tiles.size_small_label": {"ru": "Мелкая плитка", "en": "Small tiles"},
    "ui.tiles.size_medium_label": {"ru": "Средняя плитка", "en": "Medium tiles"},
    "ui.tiles.size_large_label": {"ru": "Крупная плитка", "en": "Large tiles"},
    "ui.storages_card.storages_empty": {"ru": "Хранилищ нет. Добавьте папку, в которую будете скачивать и которую будем индексировать.", "en": "No storages. Add a folder you will download to and that we will index."},
    "ui.storages_card.storage_enable_on": {"ru": "включить", "en": "enable"},
    "ui.storages_card.storage_enable_off": {"ru": "отключить", "en": "disable"},
    "ui.storages_card.storage_default": {"ru": "по умолчанию", "en": "default"},
    "ui.storages_card.storage_detach": {"ru": "отвязать", "en": "detach"},
    "ui.storages_card.storage_restore": {"ru": "вернуть", "en": "restore"},
    "ui.storages_card.storage_forget": {"ru": "забыть навсегда", "en": "forget forever"},
    "ui.storages_card.state_available": {"ru": "доступно", "en": "available"},
    "ui.storages_card.state_unavailable": {"ru": "недоступно", "en": "unavailable"},
    "ui.storages_card.state_detached": {"ru": "отвязано", "en": "detached"},
    "ui.storages_card.no_medium": {"ru": "нет носителя", "en": "no medium"},
    "ui.storages_card.free_suffix": {"ru": " свободно", "en": " free"},
    "ui.storages_card.checking": {"ru": "Проверяем…", "en": "Checking…"},
    "ui.storages_card.moved": {"ru": "Переехало файлов: ", "en": "Files moved: "},
    "ui.storages_card.moved_present": {"ru": ", найдено на месте: ", "en": ", found in place: "},
    "ui.storages_card.detached_toast_head": {"ru": "Отвязано «", "en": "Detached «"},
    "ui.storages_card.detached_toast_removed": {"ru": "»: забыто файлов ", "en": "»: files forgotten "},
    "ui.storages_card.kept_trace": {"ru": ", след остался", "en": ", the trace is kept"},
    "ui.storages_card.restored_toast": {"ru": "Возвращено - запустите переиндексацию, чтобы вернуть файлы", "en": "Restored - start reindexing to bring the files back"},
    "ui.storages_card.already_added": {"ru": "Это хранилище уже добавлено", "en": "This storage is already added"},
    "ui.storages_card.added_toast": {"ru": "Хранилище добавлено: ", "en": "Storage added: "},
    "ui.storages_card.restore_prompt_head": {"ru": "Папка уже была в библиотеке как «", "en": "The folder was already in the library as «"},
    "ui.storages_card.restore_prompt_tail": {"ru": "».\n\nВернуть её? Файлы восстановятся при переиндексации, без перекачки.", "en": "».\n\nBring it back? Files will be restored on reindex, without re-downloading."},
    "ui.storages_card.restored_named_tail": {"ru": "» возвращено - запустите переиндексацию", "en": "» restored - start reindexing"},
    "ui.storages_card.moved_prompt_head": {"ru": "Это хранилище «", "en": "This storage is «"},
    "ui.storages_card.moved_prompt_middle": {"ru": "», но раньше оно лежало по другому пути:\n", "en": "», but it used to be at another path:\n"},
    "ui.storages_card.moved_prompt_tail": {"ru": "\n\nУказать новый путь? Файлы перепривяжу, ничего не перекачивая.", "en": "\n\nSet the new path? I will re-link the files without re-downloading anything."},
    "ui.storages_card.forget_prompt": {"ru": "Удалить след папки совсем? Восстановить её после этого получится только обычной переиндексацией.", "en": "Delete the folder trace completely? After that it can be restored only by a normal reindex."},
    "ui.storages_card.detach_prompt_head": {"ru": "Отвязать «", "en": "Detach «"},
    "ui.storages_card.detach_prompt_files": {"ru": "»?\n\nБудет забыто файлов: ", "en": "»?\n\nFiles to forget: "},
    "ui.storages_card.detach_prompt_detached": {"ru": "\nВидео останется без файла («откреплено»): ", "en": "\nVideos left without a file (“detached”): "},
    "ui.storages_card.detach_prompt_local": {"ru": "\nБудут удалены как локальные (без площадочной личности): ", "en": "\nWill be deleted as local (no site identity): "},
    "ui.storages_card.detach_prompt_kept": {"ru": "\nКопия в другом хранилище не пострадает: ", "en": "\nThe copy in another storage is not affected: "},
    "ui.storages_card.detach_prompt_ask": {"ru": "\n\nОтвязать?", "en": "\n\nDetach?"},
    "ui.storages_card.trace_prompt": {"ru": "Оставить след папки?\n\nОК - оставить след: при следующем добавлении я узнаю папку и предложю вернуть её без перекачки.\nОтмена - забыть совсем: не останется ничего, восстановление будет только обычной переиндексацией.", "en": "Keep the folder trace?\n\nOK - keep the trace: on the next add I will recognize the folder and offer to bring it back without re-downloading.\nCancel - forget completely: nothing remains, restoration only by a normal reindex."},
    "ui.storages_card.trace_accept": {"ru": "Оставить след", "en": "Keep trace"},
    "ui.storages_card.trace_decline": {"ru": "Забыть совсем", "en": "Forget completely"},
    "ui.storages_card.forget_accept": {"ru": "Удалить след", "en": "Delete trace"},
    "ui.storages_card.storages_pending": {"ru": "хранилища не прочитаны - список пуст до ответа сервера (цель storages_list)", "en": "storages not read - the list is empty until the server answers (target storages_list)"},
    "ui.library_filter.create_title": {"ru": "Новая медиатека", "en": "New media library"},
    "ui.library_filter.edit_title": {"ru": "Медиатека", "en": "Media library"},
    "ui.library_filter.name_hint": {"ru": "как вкладка в полосе медиатек", "en": "as a tab in the media library bar"},
    "ui.library_filter.media_title": {"ru": "Тип медиа", "en": "Media type"},
    "ui.library_filter.platform_title": {"ru": "Площадка", "en": "Site"},
    "ui.library_filter.storage_title": {"ru": "Хранилище", "en": "Storage"},
    "ui.library_filter.platform_tags_title": {"ru": "Теги площадки", "en": "Site tags"},
    "ui.library_filter.local_tags_title": {"ru": "Локальные теги", "en": "Local tags"},
    "ui.library_filter.local_tags_hint": {"ru": "через запятую: рок, живой", "en": "comma-separated: rock, live"},
    "ui.library_filter.rating_title": {"ru": "Рейтинг не ниже", "en": "Rating at least"},
    "ui.library_filter.watched_title": {"ru": "Просмотрено", "en": "Watched"},
    "ui.library_filter.query_title": {"ru": "Поиск", "en": "Search"},
    "ui.library_filter.query_hint": {"ru": "по названию, каналу, описанию", "en": "by title, channel, description"},
    "ui.library_filter.any": {"ru": "любой", "en": "any"},
    "ui.library_filter.watched_any": {"ru": "любое", "en": "any"},
    "ui.library_filter.watched_yes": {"ru": "просмотрено", "en": "watched"},
    "ui.library_filter.watched_no": {"ru": "не просмотрено", "en": "not watched"},
    "ui.library_filter.save_label": {"ru": "Сохранить", "en": "Save"},
    "ui.library_filter.delete_label": {"ru": "Удалить медиатеку", "en": "Delete the media library"},
    "ui.library_filter.no_platforms": {"ru": "площадок нет", "en": "no sites"},
    "ui.library_filter.no_tags": {"ru": "тегов площадки нет", "en": "no site tags"},
    "ui.library_filter.match_title": {"ru": "Условия верхнего уровня", "en": "Top-level conditions"},
    "ui.library_filter.match_all": {"ru": "И (все)", "en": "AND (all)"},
    "ui.library_filter.match_any": {"ru": "ИЛИ (любое)", "en": "OR (any)"},
    "ui.library_filter.group_title_prefix": {"ru": "Группа ", "en": "Group "},
    "ui.library_filter.group_add_label": {"ru": "Добавить группу", "en": "Add group"},
    "ui.library_filter.group_remove_label": {"ru": "Удалить группу", "en": "Remove group"},
    "ui.library_filter.group_match_title": {"ru": "Условия группы", "en": "Group conditions"},
    "ui.library_filter.preview_prefix": {"ru": "Подходит: ", "en": "Matching: "},
    "ui.library_filter.preview_pending": {"ru": "считаю подходящие строки…", "en": "counting matching rows…"},
    "ui.library_filter.preview_no_count": {"ru": "ответ превью без счётчика total - это не ноль", "en": "preview answer without the total counter - this is not zero"},
    "ui.library_filter.preview_aria_prefix": {"ru": "превью фильтра: ", "en": "filter preview: "},
    "ui.library_filter.no_field_prefix": {"ru": "ответ сервера без поля ", "en": "server answer without the field "},
    "ui.library_filter.other_rules_prefix": {"ru": "правил вне редактора сохранено: ", "en": "rules saved outside the editor: "},
    "ui.library_filter.delete_title_prefix": {"ru": "Удалить медиатеку «", "en": "Delete the media library «"},
    "ui.library_filter.delete_body_prefix": {"ru": "Медиатека - сохранённый фильтр: удаляются только её правила и вкладка, строки видео и файлы на диске НЕ трогаются. Сейчас под фильтр подходит ", "en": "The media library is a saved filter: only its rules and the tab are deleted, video rows and files on disk are NOT touched. Currently the filter matches "},
    "ui.library_filter.delete_check": {"ru": "Подтверждаю: удалить медиатеку (строки и файлы остаются)", "en": "I confirm: delete the media library (rows and files stay)"},
    "ui.library_filter.count_pending": {"ru": "счётчик не прочитан", "en": "counter not read"},
    "ui.library_filter.deleted": {"ru": "Медиатека удалена", "en": "Media library deleted"},
    "ui.library_filter.saved_prefix": {"ru": "Медиатека сохранена: ", "en": "Media library saved: "},
    "ui.library_filter.delete_cancelled": {"ru": "Удаление медиатеки отменено", "en": "Media library deletion cancelled"},
    "ui.bulk_bar.sel_count_prefix": {"ru": "Выбрано: ", "en": "Selected: "},
    "ui.bulk_bar.toolbar_aria": {"ru": "Действия над выбранными", "en": "Actions on selected rows"},
    "ui.bulk_bar.storage_label": {"ru": "Хранилище:", "en": "Storage:"},
    "ui.bulk_bar.mark_label": {"ru": "Пометить…", "en": "Mark…"},
    "ui.bulk_bar.bulk_label": {"ru": "Операции…", "en": "Operations…"},
    "ui.bulk_bar.collect_label": {"ru": "В коллекцию…", "en": "To collection…"},
    "ui.bulk_bar.download_label": {"ru": "Скачать", "en": "Download"},
    "ui.bulk_bar.clear_label": {"ru": "Снять выбор", "en": "Clear selection"},
    "ui.bulk_bar.move_label": {"ru": "Перенести…", "en": "Move…"},
    "ui.bulk_bar.close_label": {"ru": "Закрыть", "en": "Close"},
    "ui.bulk_bar.apply_label": {"ru": "Применить", "en": "Apply"},
    "ui.bulk_bar.reset_label": {"ru": "сбросить", "en": "reset"},
    "ui.bulk_bar.unmark_label": {"ru": "снять отметку", "en": "remove mark"},
    "ui.bulk_bar.folder_add_label": {"ru": "в папку", "en": "to folder"},
    "ui.bulk_bar.folder_remove_label": {"ru": "из папки", "en": "from folder"},
    "ui.bulk_bar.tags_add_label": {"ru": "Теги добавить", "en": "Add tags"},
    "ui.bulk_bar.tags_remove_label": {"ru": "Теги убрать", "en": "Remove tags"},
    "ui.bulk_bar.rating_label": {"ru": "Рейтинг", "en": "Rating"},
    "ui.bulk_bar.folder_label": {"ru": "Папка", "en": "Folder"},
    "ui.bulk_bar.tags_label": {"ru": "Теги", "en": "Tags"},
    "ui.bulk_bar.notes_label": {"ru": "Заметка", "en": "Note"},
    "ui.bulk_bar.watched_label": {"ru": "просмотрено", "en": "watched"},
    "ui.bulk_bar.tags_add_placeholder": {"ru": "через запятую, несколько", "en": "comma-separated, several"},
    "ui.bulk_bar.tags_remove_placeholder": {"ru": "теги, которые надо снять", "en": "tags to remove"},
    "ui.bulk_bar.tags_placeholder": {"ru": "через запятую", "en": "comma-separated"},
    "ui.bulk_bar.mark_prefix": {"ru": "Пометить: ", "en": "Mark: "},
    "ui.bulk_bar.bulk_prefix": {"ru": "Операции: ", "en": "Operations: "},
    "ui.bulk_bar.folder_target_prefix": {"ru": "папка «", "en": "folder «"},
    "ui.bulk_bar.queued_prefix": {"ru": "В очередь: ", "en": "Queued: "},
    "ui.bulk_bar.skip_prefix": {"ru": " · пропущено: ", "en": " · skipped: "},
    "ui.bulk_bar.gone_prefix": {"ru": " · строк в индексе нет: ", "en": " · rows not in the index: "},
    "ui.bulk_bar.tags_line": {"ru": "Теги: ", "en": "Tags: "},
    "ui.bulk_bar.rating_line": {"ru": "Рейтинг ", "en": "Rating "},
    "ui.bulk_bar.marked_prefix": {"ru": "Помечено строк: ", "en": "Rows marked: "},
    "ui.bulk_bar.collect_add_prefix": {"ru": "В папку «", "en": "To folder «"},
    "ui.bulk_bar.collect_remove_prefix": {"ru": "Из папки «", "en": "From folder «"},
    "ui.bulk_bar.from_prefix": {"ru": " из ", "en": " of "},
    "ui.bulk_bar.remove_success_prefix": {"ru": "Убраны строки из индекса: ", "en": "Rows removed from the index: "},
    "ui.bulk_bar.files_kept_note": {"ru": " (файлы на диске не тронуты)", "en": " (files on disk are not touched)"},
    "ui.bulk_bar.delete_cancelled": {"ru": "Удаление отменено", "en": "Deletion cancelled"},
    "ui.bulk_bar.nothing_filled": {"ru": "Ничего не заполнено", "en": "Nothing filled in"},
    "ui.bulk_bar.no_folders_option": {"ru": "папок пока нет", "en": "no folders yet"},
    "ui.bulk_bar.folder_ids_unread": {"ru": "строки папки не прочитаны - цель не отправлена", "en": "folder rows not read - the target was not sent"},
    "ui.bulk_bar.no_storage_text": {"ru": "Не выбрано хранилище - добавьте папку в настройках", "en": "No storage selected - add a folder in settings"},
    "ui.bulk_bar.no_selection_text": {"ru": "Сначала выберите строки или откройте папку", "en": "Select rows or open a folder first"},
    "ui.bulk_bar.no_settings_jump": {"ru": "откройте вкладку «Настройки»", "en": "open the “Settings” tab"},
    "ui.bulk_bar.adult_gate_not_built": {"ru": "диалог 18+ не построен: волна W3 (гейт adult/legal вместе с юр-пунктами) - бэкенд без подтверждения повтор отвергнет", "en": "the 18+ dialog is not built: wave W3 (the adult/legal gate together with the legal items) - without confirmation the backend will refuse the retry"},
    "ui.bulk_bar.mark_hint": {"ru": "Пустые поля не меняются: отмечается только то, что вы заполнили. По тегу ищется поиском в строке поиска.", "en": "Empty fields are not changed: only what you filled in is marked. A tag is found by the search in the search box."},
    "ui.bulk_bar.bulk_hint": {"ru": "Теги - ваши локальные метки (по ним ищется поиск), теги площадки не меняются. «Из папки» снимает связи: строки видео остаются. «Скачать» не берёт строки, где файл уже на месте - они считаются пропуском и видны в сводке с причиной. Группа ограничена по размеру (страховка бэка: одна операция не должна переписывать всю библиотеку), слишком большую он откажет - разбейте на части. Кнопка удаления строк работает только после подтверждения диалога.", "en": "Tags are your local labels (the search finds by them), site tags are not changed. “From folder” removes links: video rows stay. “Download” does not take rows where the file is already in place - they count as skipped and are shown in the summary with the reason. The group is size-limited (a backend safeguard: one operation must not rewrite the whole library); a too-large one will be refused - split it into parts. The row delete button works only after the dialog confirmation."},
    "ui.bulk_bar.remove_confirm_title": {"ru": "Убрать строки из индекса", "en": "Remove rows from the index"},
    "ui.bulk_bar.remove_confirm_head": {"ru": "Строки (", "en": "Rows ("},
    "ui.bulk_bar.remove_confirm_tail": {"ru": ") уйдут из индекса: название, метаданные, пометки и связи с плейлистами/папками. ФАЙЛЫ НА ДИСКЕ НЕ удаляются - они остаются в хранилище, и переиндексация найдёт их заново.\n\nОтменить операцию можно только переиндексацией папок.", "en": ") will leave the index: title, metadata, marks and links to playlists/folders. FILES ON DISK are NOT deleted - they stay in the storage, and reindexing will find them again.\n\nThe operation can be undone only by reindexing folders."},
    "ui.bulk_bar.remove_confirm_check": {"ru": "Я понимаю и подтверждаю", "en": "I understand and confirm"},
    "ui.bulk_bar.accept_label": {"ru": "Принять", "en": "Accept"},
    "ui.bulk_bar.decline_label": {"ru": "Отклонить", "en": "Decline"},
    "ui.library_tree.tree_aria": {"ru": "Область библиотеки", "en": "Library area"},
    "ui.library_tree.tree_pool_label": {"ru": "Пул", "en": "Pool"},
    "ui.library_tree.tree_channels_label": {"ru": "Каналы", "en": "Channels"},
    "ui.library_tree.tree_playlists_label": {"ru": "Плейлисты", "en": "Playlists"},
    "ui.library_tree.tree_collections_label": {"ru": "Коллекции", "en": "Collections"},
    "ui.library_tree.tree_libraries_label": {"ru": "Медиатеки", "en": "Media libraries"},
    "ui.library_tree.tree_no_channels": {"ru": "нет каналов", "en": "no channels"},
    "ui.library_tree.tree_no_playlists": {"ru": "нет плейлистов", "en": "no playlists"},
    "ui.library_tree.tree_no_collections": {"ru": "нет коллекций", "en": "no collections"},
    "ui.library_tree.tree_no_libraries": {"ru": "нет медиатек", "en": "no media libraries"},
    "ui.library_tree.tree_unnamed": {"ru": "Без названия", "en": "Untitled"},
    "ui.library_tree.library_create_label": {"ru": "+ медиатека", "en": "+ media library"},
    "ui.library_tree.library_edit_label": {"ru": "Редактировать", "en": "Edit"},
    "ui.library_tree.libraries_unread": {"ru": "медиатеки не прочитаны - жду ответа сервера (libraries_list)", "en": "media libraries not read - waiting for the server answer (libraries_list)"},
    "ui.library_tree.libraries_refused_prefix": {"ru": "медиатеки не прочитаны: ", "en": "media libraries not read: "},
    "ui.library_tree.actions_aria": {"ru": "Действия библиотеки", "en": "Library actions"},
    "ui.library_tree.tree_unread": {"ru": "дерево не прочитано - жду ответ сервера (poll поле tree)", "en": "tree not read - waiting for the server answer (poll field tree)"},
    "ui.library_tree.tree_field_unread_prefix": {"ru": "поле не прочитано: poll tree.", "en": "field not read: poll tree."},
    "ui.library_tree.collection_title_prefix": {"ru": "Папка «", "en": "Folder «"},
    "ui.library_tree.collection_count_pending": {"ru": "счётчик не прочитан", "en": "counter not read"},
    "ui.library_tree.collection_create_tip": {"ru": "Новая папка (можно из видео разных площадок)", "en": "New folder (videos from different sites can go in)"},
    "ui.library_tree.collection_create_prompt": {"ru": "Имя новой коллекции:", "en": "Name of the new collection:"},
    "ui.library_tree.collection_rename_prompt": {"ru": "Новое имя папки:", "en": "New folder name:"},
    "ui.library_tree.collection_rename_label": {"ru": "Переименовать…", "en": "Rename…"},
    "ui.library_tree.collection_delete_label": {"ru": "Удалить папку", "en": "Delete folder"},
    "ui.library_tree.collection_remove_label": {"ru": "Убрать из папки", "en": "Remove from folder"},
    "ui.library_tree.collection_add_selected": {"ru": "Добавить выбранные", "en": "Add selected"},
    "ui.library_tree.collection_create_accept": {"ru": "Создать", "en": "Create"},
    "ui.library_tree.collection_rename_accept": {"ru": "Переименовать", "en": "Rename"},
    "ui.library_tree.collection_delete_title_prefix": {"ru": "Удалить папку «", "en": "Delete the folder «"},
    "ui.library_tree.collection_delete_body_head": {"ru": "Убираются только связи папки (", "en": "Only the folder links are removed ("},
    "ui.library_tree.collection_delete_body_tail": {"ru": "): строки видео и файлы на диске НЕ трогаются. Папку можно создать снова - «В коллекцию…»\n или «Операции…» вернут связи выбранным строкам.", "en": "): video rows and files on disk are NOT touched. The folder can be created again - “To collection…”\n or “Operations…” will bring the links back to the selected rows."},
    "ui.library_tree.collection_delete_check": {"ru": "Подтверждаю: убрать папку (строки и файлы остаются)", "en": "I confirm: remove the folder (rows and files stay)"},
    "ui.library_tree.collection_added_prefix": {"ru": "Добавлено в папку: ", "en": "Added to the folder: "},
    "ui.library_tree.collection_removed_prefix": {"ru": "Убрано из папки: ", "en": "Removed from the folder: "},
    "ui.library_tree.collection_created_prefix": {"ru": "Коллекция создана: ", "en": "Collection created: "},
    "ui.library_tree.collection_renamed_prefix": {"ru": "Папка переименована: ", "en": "Folder renamed: "},
    "ui.library_tree.collection_deleted": {"ru": "Папка удалена - область снова «Пул»", "en": "Folder deleted - the area is the “Pool” again"},
    "ui.library_tree.collection_delete_cancelled": {"ru": "Удаление папки отменено", "en": "Folder deletion cancelled"},
    "ui.library_tree.collection_no_selection": {"ru": "Сначала выделите строки", "en": "Select rows first"},
    "ui.library_tree.collection_download_all_label": {"ru": "Скачать всё", "en": "Download all"},
    "ui.library_tree.collection_ops_label": {"ru": "Операции…", "en": "Operations…"},
    "ui.library_tree.collection_add_to_label": {"ru": "В коллекцию…", "en": "To collection…"},
    "ui.library_tree.collect_existing_prefix": {"ru": "Существующие папки:", "en": "Existing folders:"},
    "ui.library_tree.collect_prompt_hint": {"ru": "Введите номер или новое имя:", "en": "Enter a number or a new name:"},
    "ui.library_tree.collect_no_folders_hint": {"ru": "Папок пока нет - введите имя новой:", "en": "No folders yet - enter the name of a new one:"},
    "ui.library_tree.collect_unread_prefix": {"ru": "папки не прочитаны: ", "en": "folders not read: "},
    "ui.library_view.crumb_folder_open": {"ru": "Папка «", "en": "Folder «"},
    "ui.library_view.more_actions_label": {"ru": "Ещё действия", "en": "More actions"},
    "ui.library_view.tree_show_label": {"ru": "Показать дерево", "en": "Show tree"},
    "ui.library_view.tree_hide_label": {"ru": "Скрыть дерево", "en": "Hide tree"},
    "ui.library_view.tree_collapse_label": {"ru": "Свернуть дерево", "en": "Collapse tree"},
    "ui.library_view.tree_expand_label": {"ru": "Развернуть дерево", "en": "Expand tree"},
    "ui.library_view.status_filter_title": {"ru": "Фильтр по статусу", "en": "Filter by status"},
    "ui.library_view.status_filter_any": {"ru": "все статусы", "en": "all statuses"},
    "ui.library_view.rating_filter_title": {"ru": "Фильтр по рейтингу", "en": "Filter by rating"},
    "ui.library_view.media_filter_title": {"ru": "Фильтр по типу дорожки", "en": "Filter by track type"},
    "ui.library_view.lib_tags_aria": {"ru": "Фильтр по тегам", "en": "Filter by tags"},
    "ui.library_view.lib_tags_all": {"ru": "все", "en": "all"},
    "ui.library_view.lib_tags_pending": {"ru": "теги библиотеки не прочитаны - жду ответ tags_popular", "en": "library tags not read - waiting for tags_popular"},
    "ui.library_view.people_filter_title": {"ru": "Люди", "en": "People"},
    "ui.library_view.people_filter_any_mode": {"ru": "любой из", "en": "any of"},
    "ui.library_view.people_filter_all_mode": {"ru": "все", "en": "all"},
    "ui.library_view.people_filter_unread": {"ru": "люди не прочитаны - фильтр недоступен", "en": "people not read - the filter is unavailable"},
    "ui.library_view.people_filter_apply": {"ru": "Применить", "en": "Apply"},
    "ui.library_view.people_filter_clear": {"ru": "Очистить", "en": "Clear"},
    "ui.library_view.filter_chip_people": {"ru": "люди: ", "en": "people: "},
    "ui.library_view.library_no_matches": {"ru": "Ничего не найдено.", "en": "Nothing found."},
    "ui.library_view.library_no_matches_hint": {"ru": "Измените фильтр или запрос.", "en": "Change the filter or the query."},
    "ui.library_view.reset_filters_label": {"ru": "Сбросить фильтры", "en": "Reset filters"},
    "ui.library_view.filters_reset_label": {"ru": "Сбросить", "en": "Reset"},
    "ui.library_view.library_pool_empty": {"ru": "Библиотека пуста. Добавьте источник или папку-хранилище", "en": "The library is empty. Add a source or a storage folder"},
    "ui.library_view.rows_unread": {"ru": "список не прочитан - ответ сервера без поля rows", "en": "list not read - server answer without the field rows"},
    "ui.library_view.filters_toggle_label": {"ru": "Фильтры", "en": "Filters"},
    "ui.library_view.filter_chip_status": {"ru": "статус: ", "en": "status: "},
    "ui.library_view.filter_chip_rating": {"ru": "рейтинг: ", "en": "rating: "},
    "ui.library_view.filter_chip_media": {"ru": "тип: ", "en": "type: "},
    "ui.library_view.filter_chip_tag": {"ru": "тег: ", "en": "tag: "},
    "ui.library_view.journal_more_label": {"ru": "Подробнее", "en": "Details"},
    "ui.library_view.journal_less_label": {"ru": "Свернуть", "en": "Collapse"},
    "ui.library_view.stats_unread": {"ru": "счётчики не прочитаны - жду ответ сервера (poll поле stats)", "en": "counters not read - waiting for the server answer (poll field stats)"},
    "ui.library_view.scan_running_prefix": {"ru": "Переиндексация ", "en": "Reindexing "},
    "ui.library_view.scan_not_running": {"ru": "переиндексация уже не идёт", "en": "reindexing is no longer running"},
    "ui.library_view.reindex_confirm_title": {"ru": "Переиндексация", "en": "Reindexing"},
    "ui.library_view.reindex_confirm_scan_text": {"ru": "Переиндексация уже идёт - повторный запуск сервер отклонит. Всё равно запросить?", "en": "Reindexing is already running - the server will refuse a second start. Request anyway?"},
    "ui.library_view.reindex_confirm_queue_head": {"ru": "В очереди ", "en": "In the queue "},
    "ui.library_view.reindex_confirm_queue_tail": {"ru": ": переиндексация может замедлить загрузку. Всё равно запустить?", "en": ": reindexing may slow downloads down. Start anyway?"},
    "ui.library_view.disk_no_selection": {"ru": "Сначала выберите строки", "en": "Select rows first"},
    "ui.library_view.library_empty_text": {"ru": "ничего не подходит", "en": "nothing matches"},
    "ui.library_view.library_filter_prefix": {"ru": "фильтр: ", "en": "filter: "},
    "ui.library_view.library_filter_none": {"ru": "пустой - медиатека показывает все строки", "en": "empty - the media library shows all rows"},
    "ui.library_view.library_filter_unread": {"ru": "не прочитан: libraries_list не ответил", "en": "not read: libraries_list did not answer"},
    "ui.library_view.libraries_no_field": {"ru": "ответ сервера без поля libraries", "en": "server answer without the field libraries"},
    "ui.library_view.columns_button_label": {"ru": "Колонки…", "en": "Columns…"},
    "ui.library_view.columns_menu_aria": {"ru": "Колонки списка", "en": "List columns"},
    "ui.library_view.columns_preset_main": {"ru": "Основные", "en": "Main"},
    "ui.library_view.columns_preset_full": {"ru": "Полные", "en": "Full"},
    "ui.library_view.columns_preset_custom": {"ru": "Свои", "en": "Custom"},
    "ui.library_view.columns_selection_label": {"ru": "Выбор строк", "en": "Row selection"},
    "ui.library_view.columns_locked_hint": {"ru": "не скрывается", "en": "not hideable"},
    "ui.sync_view.sync_title": {"ru": "Источники", "en": "Sources"},
    "ui.sync_view.sync_all": {"ru": "Актуализировать", "en": "Sync all"},
    "ui.sync_view.sync_all_tip": {"ru": "Синк всех источников, затем метаданные видео вне источников", "en": "Sync all sources, then metadata of videos outside sources"},
    "ui.sync_view.sync_stop": {"ru": "Остановить", "en": "Stop"},
    "ui.sync_view.sync_col_source": {"ru": "Источник", "en": "Source"},
    "ui.sync_view.sync_col_kind": {"ru": "Тип", "en": "Type"},
    "ui.sync_view.sync_col_mode": {"ru": "Режим", "en": "Mode"},
    "ui.sync_view.sync_col_where": {"ru": "Куда", "en": "Where to"},
    "ui.sync_view.sync_col_total": {"ru": "Всего", "en": "Total"},
    "ui.sync_view.sync_col_downloaded": {"ru": "Скачано", "en": "Downloaded"},
    "ui.sync_view.sync_col_pending": {"ru": "Ожидает", "en": "Pending"},
    "ui.sync_view.sync_col_last": {"ru": "Последний синк", "en": "Last sync"},
    "ui.sync_view.sources_empty": {"ru": "Источников пока нет.", "en": "No sources yet."},
    "ui.sync_view.sources_empty_hint": {"ru": "Добавьте плейлист или канал кнопкой «Добавить» в шапке.", "en": "Add a playlist or a channel with the “Add” button in the header."},
    "ui.sync_view.mode_full": {"ru": "Полная", "en": "Full"},
    "ui.sync_view.mode_partial": {"ru": "Частичная", "en": "Partial"},
    "ui.sync_view.mode_manual": {"ru": "Ручная", "en": "Manual"},
    "ui.sync_view.source_default_storage": {"ru": "по умолчанию", "en": "default"},
    "ui.sync_view.source_account_prefix": {"ru": "аккаунт: ", "en": "account: "},
    "ui.sync_view.sync_row": {"ru": "Синк", "en": "Sync"},
    "ui.sync_view.sync_row_tip": {"ru": "Синхронизировать только этот источник", "en": "Sync only this source"},
    "ui.sync_view.sync_stage_one": {"ru": "этап 1/2 · источник ", "en": "stage 1/2 · source "},
    "ui.sync_view.sync_stage_two": {"ru": "этап 2/2 · ", "en": "stage 2/2 · "},
    "ui.sync_view.sync_fetch_prefix": {"ru": " · записей ", "en": " · entries "},
    "ui.sync_view.sync_meta_title": {"ru": "Актуализация: метаданные", "en": "Refresh: metadata"},
    "ui.sync_view.sync_errors_prefix": {"ru": "ошибок ", "en": "errors "},
    "ui.sync_view.sync_new_prefix": {"ru": "новых ", "en": "new "},
    "ui.sync_view.sync_done": {"ru": "Синхронизация завершена", "en": "Sync finished"},
    "ui.sync_view.sync_aborted": {"ru": "Синхронизация прервана", "en": "Sync interrupted"},
    "ui.sync_view.sync_summary_sources": {"ru": "источников ", "en": "sources "},
    "ui.sync_view.sync_summary_new": {"ru": " · новых ", "en": " · new "},
    "ui.sync_view.sync_results_title": {"ru": "Итог синхронизации", "en": "Sync result"},
    "ui.sync_view.sync_col_new": {"ru": "Новых", "en": "New"},
    "ui.sync_view.sync_col_known": {"ru": "Уже было", "en": "Already had"},
    "ui.sync_view.sync_col_removed": {"ru": "Убрано", "en": "Removed"},
    "ui.sync_view.sync_col_queued": {"ru": "В очередь", "en": "Queued"},
    "ui.sync_view.sync_col_error": {"ru": "Ошибка", "en": "Error"},
    "ui.sync_view.sync_section_label": {"ru": "Раздел панели синхронизации", "en": "Sync panel section"},
    "ui.sync_view.sync_short_results": {"ru": "Итог", "en": "Result"},
    "ui.sync_view.sync_short_runs": {"ru": "Журнал", "en": "Log"},
    "ui.sync_view.sync_results_empty": {"ru": "Итогов пока нет: прогон ещё не завершался или не вернул строк.", "en": "No results yet: no run has finished or returned rows."},
    "ui.sync_view.sync_queue_not_built": {"ru": "Постановка новых в очередь не построена в этом клиенте: цель sync_queue_new есть на сервере (право queue).", "en": "Queuing new rows is not built in this client: the sync_queue_new target exists on the server (queue right)."},
    "ui.sync_view.runs_title": {"ru": "Журнал запусков", "en": "Run log"},
    "ui.sync_view.runs_col_kind": {"ru": "Запуск", "en": "Run"},
    "ui.sync_view.runs_col_started": {"ru": "Начат", "en": "Started"},
    "ui.sync_view.runs_col_finished": {"ru": "Завершён", "en": "Finished"},
    "ui.sync_view.runs_col_summary": {"ru": "Итог", "en": "Result"},
    "ui.sync_view.runs_empty": {"ru": "Журнал пуст.", "en": "The log is empty."},
    "ui.sync_view.schedule_scan": {"ru": "Автоскан", "en": "Auto scan"},
    "ui.sync_view.schedule_sync": {"ru": "Автосинк", "en": "Auto sync"},
    "ui.sync_view.schedule_off": {"ru": "выключен", "en": "off"},
    "ui.sync_view.schedule_every": {"ru": "каждые ", "en": "every "},
    "ui.sync_view.schedule_minutes": {"ru": " мин", "en": " min"},
    "ui.sync_view.schedule_next": {"ru": " · следующий через ", "en": " · next in "},
    "ui.sync_view.schedule_last": {"ru": " · последний ", "en": " · last "},
    "ui.sync_view.schedule_note": {"ru": "(работает, пока открыто окно; без окна — omnistash.py --sync)", "en": "(runs while the window is open; without the window - omnistash.py --sync)"},
    "ui.sync_view.sync_pending": {"ru": "синхронизация не прочитана - ход пуст до ответа сервера (poll поле sync)", "en": "sync not read - progress is empty until the server answers (poll field sync)"},
    "ui.sync_view.sources_pending": {"ru": "источники не прочитаны - список пуст до ответа сервера (poll поле sources)", "en": "sources not read - the list is empty until the server answers (poll field sources)"},
    "ui.sync_view.runs_pending": {"ru": "журнал запусков не прочитан - список пуст до ответа сервера (poll поле runs)", "en": "runs not read - the list is empty until the server answers (poll field runs)"},
    "ui.catalog_view.mode_channels_label": {"ru": "Новое от каналов", "en": "New from channels"},
    "ui.catalog_view.mode_trending_label": {"ru": "Тренды", "en": "Trending"},
    "ui.catalog_view.kind_unknown_prefix": {"ru": "вид отказа не назван: ", "en": "refusal kind not named: "},
    "ui.catalog_view.not_loaded": {"ru": "Каталог не загружен", "en": "The catalog is not loaded"},
    "ui.catalog_view.cards_empty": {"ru": "Карточек на этой странице нет", "en": "No cards on this page"},
    "ui.catalog_view.cancelled": {"ru": "Загрузка остановлена", "en": "Loading stopped"},
    "ui.catalog_view.blocked_hint": {"ru": "Площадка недоступна из вашей сети: поможет VPN/прокси. Если ссылка известна — вставьте её в «+ Добавить» и запросите файл у участников сети Omnistash.", "en": "The site is unreachable from your network: a VPN/proxy may help. If the link is known - paste it into “+ Add” and request the file from Omnistash network participants."},
    "ui.catalog_view.retry": {"ru": "Повторить", "en": "Retry"},
    "ui.catalog_view.search_button": {"ru": "Поиск по запросу", "en": "Search by query"},
    "ui.catalog_view.rights_pending": {"ru": "права не прочитаны - жду ответ /whoami", "en": "rights not read - waiting for /whoami"},
    "ui.catalog_view.status_pending": {"ru": "ход каталога не прочитан - жду ответ сервера (site_catalog_status)", "en": "catalog progress not read - waiting for the server answer (site_catalog_status)"},
    "ui.catalog_view.no_field_prefix": {"ru": "ответ сервера без поля ", "en": "server answer without the field "},
    "ui.catalog_view.items_no_field": {"ru": "ответ каталога без поля items - список не прочитан", "en": "catalog answer without the field items - the list is not read"},
    "ui.catalog_view.progress_no_field": {"ru": "ответ каталога без поля progress - ход не прочитан", "en": "catalog answer without the field progress - progress is not read"},
    "ui.catalog_view.loading": {"ru": "Загрузка каталога…", "en": "Loading the catalog…"},
    "ui.catalog_view.loading_more": {"ru": "Догружаю страницы…", "en": "Loading more pages…"},
    "ui.catalog_view.loading_sort": {"ru": "Дозагружаю для сортировки…", "en": "Loading more for sorting…"},
    "ui.catalog_view.stage_fallback": {"ru": "Загрузка…", "en": "Loading…"},
    "ui.catalog_view.progress_aria": {"ru": "Прогресс загрузки карточек каталога", "en": "Catalog card loading progress"},
    "ui.catalog_view.progress_of": {"ru": " из ", "en": " of "},
    "ui.catalog_view.cards_prefix": {"ru": " · карточек ", "en": " · cards "},
    "ui.catalog_view.total_unknown": {"ru": "итог неизвестен", "en": "total unknown"},
    "ui.catalog_view.channels_suffix": {"ru": " каналов", "en": " channels"},
    "ui.catalog_view.cards_suffix": {"ru": " карточек", "en": " cards"},
    "ui.catalog_view.pages_prefix": {"ru": "страниц ", "en": "pages "},
    "ui.catalog_view.pages_of": {"ru": " из ", "en": " of "},
    "ui.catalog_view.sort_prefix": {"ru": "сортировка ", "en": "sorting "},
    "ui.catalog_view.sort_all": {"ru": " по списку целиком", "en": " over the whole list"},
    "ui.catalog_view.sort_loaded": {"ru": " по загруженным", "en": " over loaded rows"},
    "ui.catalog_view.partial_channels": {"ru": "не все каналы прочитаны", "en": "not all channels read"},
    "ui.catalog_view.partial_pages": {"ru": "лист остановлен", "en": "the list was stopped"},
    "ui.catalog_view.date_missing": {"ru": "дата не получена", "en": "date not received"},
    "ui.catalog_view.views_missing": {"ru": "просмотры не получены", "en": "views not received"},
    "ui.catalog_view.views_suffix": {"ru": " просмотров", "en": " views"},
    "ui.catalog_view.people_prefix": {"ru": "исполнители: ", "en": "performers: "},
    "ui.catalog_view.in_library": {"ru": "В библиотеке", "en": "In the library"},
    "ui.catalog_view.unavailable": {"ru": "недоступно на площадке", "en": "unavailable on the site"},
    "ui.catalog_view.adding": {"ru": "Добавляю…", "en": "Adding…"},
    "ui.catalog_view.committing": {"ru": "Записываю…", "en": "Saving…"},
    "ui.catalog_view.add_label": {"ru": "+ Добавить", "en": "+ Add"},
    "ui.catalog_view.more_broken": {"ru": "Догрузить остановленный лист", "en": "Load the stopped list"},
    "ui.catalog_view.more_channels_broken": {"ru": "Перечитать каналы", "en": "Re-read channels"},
    "ui.catalog_view.more_capped": {"ru": "Загрузить оставшиеся страницы", "en": "Load the remaining pages"},
    "ui.catalog_view.more_channels": {"ru": "Перечитать каналы заново", "en": "Re-read channels again"},
    "ui.catalog_view.chip_all": {"ru": "все", "en": "all"},
    "ui.catalog_view.all_channels": {"ru": "все каналы", "en": "all channels"},
    "ui.catalog_view.channels_pending": {"ru": "каналы не прочитаны - жду ответ site_catalog_channels", "en": "channels not read - waiting for site_catalog_channels"},
    "ui.catalog_view.channels_title": {"ru": "Каналы", "en": "Channels"},
    "ui.catalog_view.tags_title": {"ru": "Теги", "en": "Tags"},
    "ui.catalog_view.sort_title": {"ru": "Сортировка", "en": "Sorting"},
    "ui.catalog_view.no_url": {"ru": "У карточки нет ссылки", "en": "The card has no link"},
    "ui.catalog_view.failed_toast": {"ru": "Это видео недоступно на площадке (удалено, приватное или geo-ограничение): повтор не поможет", "en": "This video is unavailable on the site (deleted, private or geo-restricted): retrying will not help"},
    "ui.catalog_view.already": {"ru": "Уже в библиотеке", "en": "Already in the library"},
    "ui.catalog_view.add_busy": {"ru": "Добавление уже идёт - дождитесь ответа", "en": "Adding is already running - wait for the answer"},
    "ui.catalog_view.added_queued_prefix": {"ru": "Добавлено, в очереди загрузки ", "en": "Added, in the download queue "},
    "ui.catalog_view.added_manual": {"ru": "Добавлено: метаданные записаны, качаем по кнопке (режим «Ручная» в настройках)", "en": "Added: metadata saved, download by button (the “Manual” mode in settings)"},
    "ui.catalog_view.add_failed": {"ru": "Не получилось", "en": "Did not work"},
    "ui.catalog_view.add_error_prefix": {"ru": "Не удалось добавить: ", "en": "Could not add: "},
    "ui.catalog_view.adult_needs_tab": {"ru": "Подтверждение 18+ принимается в диалоге взрослой вкладки", "en": "18+ confirmation is accepted in the adult tab dialog"},
    "ui.peers_card.overlay_title": {"ru": "Участники", "en": "Participants"},
    "ui.peers_card.close": {"ru": "Закрыть", "en": "Close"},
    "ui.peers_card.loading": {"ru": "Читаю профиль…", "en": "Reading the profile…"},
    "ui.peers_card.profile_error": {"ru": "Не удалось прочитать профиль", "en": "Could not read the profile"},
    "ui.peers_card.nick_label": {"ru": "Мой никнейм", "en": "My nickname"},
    "ui.peers_card.nick_hint": {"ru": "Объявляется в каталоге имён DHT: другие участники, знающие ник, найдут ваш адрес и ключ (списка ваших видео в записи нет). Регистр не важен; старое имя живёт до суток.", "en": "Announced in the DHT name catalog: other participants who know the nickname will find your address and key (the record contains no list of your videos). Case does not matter; the old name lives up to a day."},
    "ui.peers_card.nick_placeholder": {"ru": "например Иван Петров", "en": "for example John Smith"},
    "ui.peers_card.nick_save": {"ru": "Сохранить и объявить", "en": "Save and announce"},
    "ui.peers_card.participation_dht": {"ru": " · участие включено, DHT поднимается…", "en": " · participation is on, DHT is starting…"},
    "ui.peers_card.participation_off": {"ru": " · участие выключено: ник сохранится, но не объявится", "en": " · participation is off: the nickname is saved but not announced"},
    "ui.peers_card.nick_toast": {"ru": "Ник сохранён", "en": "Nickname saved"},
    "ui.peers_card.nick_toast_announced": {"ru": " и объявлен в каталоге", "en": " and announced in the catalog"},
    "ui.peers_card.fp_label": {"ru": "Мой отпечаток ключа", "en": "My key fingerprint"},
    "ui.peers_card.fp_hint": {"ru": "Ник НЕ доказывает личность - её доказывает отпечаток: сверьте его друг с другом при личном общении.", "en": "The nickname does NOT prove identity - the fingerprint does: compare it with each other in person."},
    "ui.peers_card.trust_label": {"ru": "Доверенные устройства", "en": "Trusted devices"},
    "ui.peers_card.trust_hint": {"ru": "Устройство = его ключ. «Подтвердить» - вы сверили отпечаток лично (или по видеосвязи) и ставите отметку сами; отзыв отсекает манифесты и файлы этого устройства при восстановлении. Без отметки ключ - просто запомненный контакт (TOFU).", "en": "A device = its key. “Confirm” means you compared the fingerprint in person (or over video) and set the mark yourself; revocation cuts off that device's manifests and files during restore. Without the mark the key is just a remembered contact (TOFU)."},
    "ui.peers_card.devices_empty": {"ru": "Пока никого: устройства появятся после первого контакта (поиск, проверка адреса, восстановление) или переноса уже запомненных адресов.", "en": "Nobody yet: devices appear after the first contact (search, address check, restore) or after transferring already remembered addresses."},
    "ui.peers_card.badge_verified": {"ru": "подтверждено", "en": "confirmed"},
    "ui.peers_card.badge_revoked": {"ru": "отозвано - манифесты и файлы не принимаем", "en": "revoked - manifests and files are not accepted"},
    "ui.peers_card.badge_tofu": {"ru": "запомнено автоматически (TOFU)", "en": "remembered automatically (TOFU)"},
    "ui.peers_card.health_alive": {"ru": " · жив", "en": " · alive"},
    "ui.peers_card.health_dead": {"ru": " · молчит (проба)", "en": " · silent (probe)"},
    "ui.peers_card.no_name": {"ru": "без имени", "en": "no name"},
    "ui.peers_card.label_button": {"ru": "Имя", "en": "Name"},
    "ui.peers_card.label_placeholder": {"ru": "имя устройства", "en": "device name"},
    "ui.peers_card.verify_button": {"ru": "Отпечаток…", "en": "Fingerprint…"},
    "ui.peers_card.revoke_button": {"ru": "Отозвать доверие…", "en": "Revoke trust…"},
    "ui.peers_card.restore_button": {"ru": "Вернуть доверие", "en": "Restore trust"},
    "ui.peers_card.doctor_button": {"ru": "Диагностика…", "en": "Diagnostics…"},
    "ui.peers_card.forget_button": {"ru": "Забыть", "en": "Forget"},
    "ui.peers_card.verify_question": {"ru": "Вы сверили отпечаток этого устройства лично (или по видеосвязи)?\n\nПодтверждение - ваше решение: программа сама личность доказать не может, она только запомнит отметку.", "en": "Have you compared this device's fingerprint in person (or over video)?\n\nConfirmation is your decision: the program cannot prove identity itself, it only remembers the mark."},
    "ui.peers_card.revoke_question": {"ru": "Отозвать доверие устройству?\n\nЕго манифесты и файлы перестанут приниматься при восстановлении (включая будущие).", "en": "Revoke trust for the device?\n\nIts manifests and files will stop being accepted during restore (including future ones)."},
    "ui.peers_card.forget_question": {"ru": "Забыть устройство совсем?\n\nПри новом контакте оно вернётся как запомненное автоматически (TOFU).", "en": "Forget the device completely?\n\nOn the next contact it will come back as remembered automatically (TOFU)."},
    "ui.peers_card.done_toast": {"ru": "Готово", "en": "Done"},
    "ui.peers_card.report_empty": {"ru": "Отчёт пуст", "en": "The report is empty"},
    "ui.peers_card.ok": {"ru": "ОК", "en": "OK"},
    "ui.peers_card.find_label": {"ru": "Найти участника по нику", "en": "Find a participant by nickname"},
    "ui.peers_card.search_prefix": {"ru": "Поиск точный (DHT не ищет по части ника): собеседник набирает ваш ник ровно - как он сохранён здесь: ", "en": "Search is exact (DHT does not search by part of a nickname): the other person types your nickname exactly - as it is saved here: "},
    "ui.peers_card.search_suffix": {"ru": ". Один ник у разных ключей покажет всех - выбирайте по отпечатку.", "en": ". One nickname on different keys shows all of them - choose by fingerprint."},
    "ui.peers_card.query_placeholder": {"ru": "ник участника", "en": "participant nickname"},
    "ui.peers_card.find_button": {"ru": "Найти", "en": "Find"},
    "ui.peers_card.find_busy_button": {"ru": "Ищу…", "en": "Searching…"},
    "ui.peers_card.search_error": {"ru": "Поиск не удался", "en": "Search failed"},
    "ui.peers_card.search_net_error": {"ru": "Поиск не удался (сеть)", "en": "Search failed (network)"},
    "ui.peers_card.found_no_channel_prefix": {"ru": "DHT нашла адресов: ", "en": "DHT found addresses: "},
    "ui.peers_card.found_no_channel_suffix": {"ru": " - но ни один не прошёл проверку канала (TLS). На машине собеседника проверьте: приложение ЗАПУЩЕНО, версия b0.1.10, порт входящий открыт (строка «Брандмауэр» в журнале), участие включено.", "en": " - but none passed the channel check (TLS). On the other person's machine check: the app is RUNNING, version b0.1.10, the inbound port is open (the “Firewall” line in the log), participation is on."},
    "ui.peers_card.no_addresses": {"ru": "Адресов в сети нет: собеседник, вероятно, не запущен (LAN-адрес живёт в памяти работающего приложения) либо ник не объявлен - у него в этом же диалоге строка «объявлен ник … (приняли N)». Поиск точный: наберите столь же, сколько он сохранил (регистр не важен).", "en": "No addresses on the network: the other person is probably not running (the LAN address lives in the memory of a running app) or the nickname is not announced - they have the line “nickname announced … (accepted N)” in this same dialog. Search is exact: type the same as they saved (case does not matter)."},
    "ui.peers_card.probe_button": {"ru": "Проверить адрес", "en": "Check address"},
    "ui.peers_card.probe_prefix": {"ru": "канал открыт, ключ ", "en": "channel open, key "},
    "ui.peers_card.probe_first_pin": {"ru": " (первый контакт - запомнен)", "en": " (first contact - remembered)"},
    "ui.peers_card.probe_verified": {"ru": " · подтверждён", "en": " · confirmed"},
    "ui.peers_card.probe_revoked": {"ru": " · ДОВЕРИЕ ОТОЗВАНО", "en": " · TRUST REVOKED"},
    "ui.peers_card.pinned": {"ru": " · ключ запомнен", "en": " · key remembered"},
    "ui.peers_card.no_response": {"ru": "нет ответа", "en": "no response"},
    "ui.peers_card.probe_footer": {"ru": "«Проверить адрес» открывает шифрованный канал и сверяет ключ участника - никаких запросов о видео. После проверки адрес работает и в восстановлении файлов.", "en": "“Check address” opens an encrypted channel and compares the participant's key - no requests about videos. After the check the address also works for file restore."},
    "ui.peers_card.status_nodes": {"ru": "узлов в DHT: ", "en": "DHT nodes: "},
    "ui.peers_card.status_external": {"ru": "внешний IP: ", "en": "external IP: "},
    "ui.peers_card.status_ip_unknown": {"ru": "внешний IP: ещё не выучен", "en": "external IP: not learned yet"},
    "ui.peers_card.status_nick_declared": {"ru": "объявлен ник «", "en": "nickname announced «"},
    "ui.peers_card.status_accepted": {"ru": " (приняли ", "en": " (accepted "},
    "ui.peers_card.status_not_accepted": {"ru": " (пока не приняли)", "en": " (not accepted yet)"},
    "ui.peers_card.status_nick_never": {"ru": "ник ещё не объявлялся", "en": "the nickname was not announced yet"},
    "ui.peers_card.status_hello": {"ru": "LAN-приветствий получено: ", "en": "LAN hellos received: "},
    "ui.peers_card.status_hello_none": {"ru": " (соседи по сети не видны)", "en": " (network neighbors are not visible)"},
    "ui.peers_card.status_strict_on": {"ru": "strict: вкл - только подтверждённые устройства", "en": "strict: on - confirmed devices only"},
    "ui.peers_card.status_strict_off": {"ru": "strict: выкл", "en": "strict: off"},
    "ui.peers_card.status_mdns_search": {"ru": "mDNS: ищем, найдено ", "en": "mDNS: searching, found "},
    "ui.peers_card.status_mdns_off": {"ru": "mDNS: выключен", "en": "mDNS: off"},
    "ui.peers_card.status_mdns_missing": {"ru": "mDNS: zeroconf не установлена (pip install zeroconf)", "en": "mDNS: zeroconf is not installed (pip install zeroconf)"},
    "ui.peers_card.catalog_label": {"ru": "Каталоги участников", "en": "Participant catalogs"},
    "ui.peers_card.catalog_hint": {"ru": "Что лежит сейчас у участников (их подписанные снапшоты, зеркало с версиями строк). Восстановление идёт по вашей строке - чужие метаданные не принимаются. ", "en": "What participants have right now (their signed snapshots, a mirror with row versions). Restore goes by your row - other people's metadata is not accepted. "},
    "ui.peers_card.catalog_origins_prefix": {"ru": "Зеркала: ", "en": "Mirrors: "},
    "ui.peers_card.catalog_origins_empty": {"ru": "Пока пусто.", "en": "Nothing yet."},
    "ui.peers_card.catalog_entries_suffix": {"ru": " строк", "en": " rows"},
    "ui.peers_card.catalog_refresh_button": {"ru": "Обновить каталоги", "en": "Refresh catalogs"},
    "ui.peers_card.catalog_query_placeholder": {"ru": "поиск по названию/id", "en": "search by title/id"},
    "ui.peers_card.catalog_search_button": {"ru": "Искать", "en": "Search"},
    "ui.peers_card.catalog_restore_button": {"ru": "Восстановить…", "en": "Restore…"},
    "ui.peers_card.catalog_friend_button": {"ru": "Забрать у друга…", "en": "Fetch from a friend…"},
    "ui.peers_card.catalog_empty_rows": {"ru": "В зеркалах ничего не найдено (обновите каталоги или измените запрос).", "en": "Nothing found in the mirrors (refresh the catalogs or change the query)."},
    "ui.peers_card.catalog_synced_prefix": {"ru": " · синк ", "en": " · sync "},
    "ui.peers_card.catalog_not_mine": {"ru": " · нет в моём индексе", "en": " · not in my index"},
    "ui.peers_card.catalog_refresh_toast": {"ru": "Каталогов обновлено: ", "en": "Catalogs refreshed: "},
    "ui.peers_card.catalog_refresh_net_error": {"ru": "Обновление каталогов не удалось (сеть)", "en": "Catalog refresh failed (network)"},
    "ui.peers_card.catalog_restore_question": {"ru": "Восстановить файл у участника?\n\nПуть привычный: манифесты -> стоп-лист -> перенос -> sha256 -> структура.", "en": "Restore the file from a participant?\n\nThe usual path: manifests -> stop list -> transfer -> sha256 -> structure."},
    "ui.peers_card.catalog_friend_question": {"ru": "Забрать файл у друга по ЕГО строке?\n\nЭто чужая строка: в ваш индекс она НЕ заводится, файл ляжет с пометкой происхождения (origin=friend). Хеш берётся из подписанного манифеста друга и сверяется по sha256 после переноса.", "en": "Fetch a file from a friend by HIS row?\n\nThis is a foreign row: it is NOT added to your index, the file lands with an origin mark (origin=friend). The hash comes from the friend's signed manifest and is checked by sha256 after the transfer."},
    "ui.peers_card.catalog_restore_toast": {"ru": "Запрос у участника запущен: ", "en": "Request to the participant started: "},
    "ui.peers_card.catalog_friend_toast": {"ru": "Забор у друга запущен: ", "en": "Fetch from the friend started: "},
    "ui.peers_card.wormhole_label": {"ru": "Разовая передача по коду", "en": "One-time transfer by code"},
    "ui.peers_card.wormhole_hint": {"ru": "magic-wormhole: файл уходит по короткому коду (например 7-кот-слово-дерево) - без адресов, портов и брандмауэра; код сообщают собеседнику. Установка отдельная, в изолированное окружение (в exe не вшивается). Ход и код - в журнал. ", "en": "magic-wormhole: the file goes by a short code (for example 7-cat-word-tree) - without addresses, ports and firewall; the code is told to the other person. Installation is separate, into an isolated environment (not embedded in the exe). Progress and code - in the log. "},
    "ui.peers_card.wormhole_installed": {"ru": "Установлен.", "en": "Installed."},
    "ui.peers_card.wormhole_not_installed": {"ru": "Не установлен.", "en": "Not installed."},
    "ui.peers_card.wormhole_busy": {"ru": "Идёт установка или передача - ждите сообщения в журнале…", "en": "Installation or transfer is running - wait for a message in the log…"},
    "ui.peers_card.wormhole_setup_button": {"ru": "Установить…", "en": "Install…"},
    "ui.peers_card.wormhole_path_placeholder": {"ru": "путь к файлу", "en": "path to the file"},
    "ui.peers_card.wormhole_send_button": {"ru": "Отправить…", "en": "Send…"},
    "ui.peers_card.wormhole_code_placeholder": {"ru": "7-кот-слово-дерево", "en": "7-cat-word-tree"},
    "ui.peers_card.wormhole_receive_button": {"ru": "Принять…", "en": "Receive…"},
    "ui.peers_card.wormhole_setup_question": {"ru": "Поставить magic-wormhole в отдельное окружение?\n\nПервый раз качает пакеты (минуты); ход - в журнал.", "en": "Install magic-wormhole into an isolated environment?\n\nThe first time it downloads packages (minutes); progress - in the log."},
    "ui.peers_card.wormhole_setup_started": {"ru": "Установка запущена - смотрите журнал", "en": "Installation started - watch the log"},
    "ui.peers_card.wormhole_path_missing": {"ru": "Укажите путь к файлу", "en": "Give the path to the file"},
    "ui.peers_card.wormhole_send_question": {"ru": "Отправить файл по коду wormhole?\n\nКод появится в журнале - передайте его собеседнику.", "en": "Send the file by wormhole code?\n\nThe code will appear in the log - pass it to the other person."},
    "ui.peers_card.wormhole_send_started": {"ru": "Отправка запущена - код в журнале", "en": "Sending started - the code is in the log"},
    "ui.peers_card.wormhole_send_cancelled": {"ru": "Отправка отменена", "en": "Sending cancelled"},
    "ui.peers_card.wormhole_code_missing": {"ru": "Укажите код передачи", "en": "Give the transfer code"},
    "ui.peers_card.wormhole_receive_started": {"ru": "Приём запущен - итог в журнале", "en": "Receiving started - the result is in the log"},
    "ui.add_flow.title": {"ru": "Добавить источник", "en": "Add source"},
    "ui.add_flow.url_label": {"ru": "Ссылка на плейлист, канал или видео", "en": "Link to a playlist, channel or video"},
    "ui.add_flow.url_placeholder": {"ru": "https://youtube.com/playlist?list=… или https://youtube.com/@channel", "en": "https://youtube.com/playlist?list=… or https://youtube.com/@channel"},
    "ui.add_flow.url_hint": {"ru": "Поддерживаются ссылки на плейлист и на канал. Метаданные снимаются до записи в базу, поэтому «Отмена» ничего не стоит.", "en": "Playlist and channel links are supported. Metadata is fetched before writing to the database, so “Cancel” costs nothing."},
    "ui.add_flow.index": {"ru": "Индексировать", "en": "Index"},
    "ui.add_flow.close": {"ru": "Закрыть", "en": "Close"},
    "ui.add_flow.no_url": {"ru": "Вставьте ссылку", "en": "Paste a link"},
    "ui.add_flow.mode_label": {"ru": "Режим синхронизации", "en": "Sync mode"},
    "ui.add_flow.mode_partial": {"ru": "Частичная", "en": "Partial"},
    "ui.add_flow.mode_partial_tip": {"ru": "Новые видео попадают в индекс, контент выбираете вручную", "en": "New videos enter the index, you pick the content manually"},
    "ui.add_flow.mode_full": {"ru": "Полная", "en": "Full"},
    "ui.add_flow.mode_full_tip": {"ru": "Новые видео сразу встают в очередь загрузки", "en": "New videos go straight into the download queue"},
    "ui.add_flow.mode_manual": {"ru": "Ручная", "en": "Manual"},
    "ui.add_flow.mode_manual_tip": {"ru": "Источник обновляется только по вашей кнопке", "en": "The source updates only by your button"},
    "ui.add_flow.storage_label": {"ru": "Куда качать", "en": "Where to download"},
    "ui.add_flow.storage_aria": {"ru": "Хранилище для загрузок этого источника", "en": "Storage for downloads of this source"},
    "ui.add_flow.storage_hint": {"ru": "Выбор запоминается у источника: синхронизация и режим «Полная» будут качать именно сюда.", "en": "The choice is remembered for the source: sync and “Full” mode will download here."},
    "ui.add_flow.storage_none": {"ru": "нет хранилищ - добавьте в настройках", "en": "no storages - add one in settings"},
    "ui.add_flow.storage_no_media": {"ru": " (нет носителя)", "en": " (no medium)"},
    "ui.add_flow.account_aria": {"ru": "Аккаунт для входа на площадку", "en": "Account to sign in on the site"},
    "ui.add_flow.account_none": {"ru": "без аккаунта", "en": "no account"},
    "ui.add_flow.account_hint": {"ru": "Куки аккаунта уходят в синк и загрузку только этого источника.", "en": "The account cookies go to sync and download of this source only."},
    "ui.add_flow.account_empty": {"ru": "Аккаунтов нет: если площадка просит вход («подтвердите, что вы не бот»), войдите в настройках.", "en": "No accounts: if the site asks to sign in (“confirm you are not a bot”), sign in in settings."},
    "ui.add_flow.accounts_unread": {"ru": "аккаунты не прочитаны - жду ответ сервера (poll поле account)", "en": "accounts not read - waiting for the server answer (poll field account)"},
    "ui.add_flow.storages_unread": {"ru": "хранилища не прочитаны - жду ответ сервера (storages_list)", "en": "storages not read - waiting for the server answer (storages_list)"},
    "ui.add_flow.fetch_title": {"ru": "Индексация источника", "en": "Indexing the source"},
    "ui.add_flow.fetch_got": {"ru": "Получаем записи ", "en": "Fetching entries "},
    "ui.add_flow.fetch_then": {"ru": " · затем посчитаем, чего в библиотеке ещё нет", "en": " · then we will count what the library does not have yet"},
    "ui.add_flow.confirm_title": {"ru": "Точно добавить?", "en": "Add for sure?"},
    "ui.add_flow.count_playlist": {"ru": "Плейлист", "en": "Playlist"},
    "ui.add_flow.count_channels": {"ru": "Авторы", "en": "Authors"},
    "ui.add_flow.count_videos": {"ru": "Видео", "en": "Videos"},
    "ui.add_flow.count_links": {"ru": "Связи", "en": "Links"},
    "ui.add_flow.count_skipped": {"ru": "Пропущено", "en": "Skipped"},
    "ui.add_flow.count_dupes": {"ru": "Повторы в списке", "en": "Repeats in the list"},
    "ui.add_flow.note_new": {"ru": "новый", "en": "new"},
    "ui.add_flow.note_exists": {"ru": "уже есть - обновится", "en": "already exists - will be updated"},
    "ui.add_flow.note_new_channels": {"ru": "новых", "en": "new"},
    "ui.add_flow.note_known_channels": {"ru": "новых, ещё ", "en": "new, and "},
    "ui.add_flow.note_in_index": {"ru": " уже в индексе", "en": " already in the index"},
    "ui.add_flow.note_known_videos": {"ru": "новых, уже в библиотеке ", "en": "new, already in the library "},
    "ui.add_flow.note_create": {"ru": "создать", "en": "create"},
    "ui.add_flow.note_linked": {"ru": "создать, уже связано ", "en": "create, already linked "},
    "ui.add_flow.note_skipped": {"ru": "записей недоступно (приватно/удалено)", "en": "entries unavailable (private/deleted)"},
    "ui.add_flow.note_dupes": {"ru": "не будут добавлены", "en": "will not be added"},
    "ui.add_flow.mix_warn": {"ru": "Это микс: YouTube пересобирает его состав почти каждый день.", "en": "This is a mix: YouTube rebuilds its contents almost every day."},
    "ui.add_flow.skipped_warn": {"ru": " записей площадка не отдаёт - они останутся счётчиком, но не станут строками.", "en": " entries are not given by the site - they will stay a counter, not rows."},
    "ui.add_flow.kind_uploads": {"ru": " · загрузки канала", "en": " · channel uploads"},
    "ui.add_flow.kind_playlist": {"ru": " · плейлист", "en": " · playlist"},
    "ui.add_flow.count_suffix": {"ru": " записей", "en": " entries"},
    "ui.add_flow.commit_title": {"ru": "Создание в базе", "en": "Creating in the database"},
    "ui.add_flow.commit_text": {"ru": "Одна транзакция: падение на любой стадии откатит всё, отмена тоже.", "en": "One transaction: a failure at any stage rolls everything back, and so does cancel."},
    "ui.add_flow.stage_ready": {"ru": "готово", "en": "ready"},
    "ui.add_flow.stages_unread": {"ru": "стадии записи не прочитаны - жду ответ сервера (poll поле add_flow.stages)", "en": "write stages not read - waiting for the server answer (poll field add_flow.stages)"},
    "ui.add_flow.done_title": {"ru": "Готово", "en": "Done"},
    "ui.add_flow.done_playlist": {"ru": "Плейлист: ", "en": "Playlist: "},
    "ui.add_flow.done_new": {"ru": "Новых видео: ", "en": "New videos: "},
    "ui.add_flow.done_known": {"ru": "Уже было в библиотеке: ", "en": "Already in the library: "},
    "ui.add_flow.done_links": {"ru": "Связей создано: ", "en": "Links created: "},
    "ui.add_flow.done_storage": {"ru": "Куда качать: ", "en": "Where to download: "},
    "ui.add_flow.done_storage_default": {"ru": "по умолчанию", "en": "default"},
    "ui.add_flow.done_account": {"ru": "Аккаунт: ", "en": "Account: "},
    "ui.add_flow.done_account_none": {"ru": "не привязан", "en": "not attached"},
    "ui.add_flow.done_removed": {"ru": "Убрано из плейлиста: ", "en": "Removed from the playlist: "},
    "ui.add_flow.queued_prefix": {"ru": "В очередь загрузки поставлено: ", "en": "Put into the download queue: "},
    "ui.add_flow.queue_jump_not_built": {"ru": "переход к очереди из диалога не построен: откройте вкладку «Очередь» вручную", "en": "jumping to the queue from the dialog is not built: open the “Queue” tab manually"},
    "ui.add_flow.picker_title": {"ru": "Что скачать сейчас: ", "en": "What to download now: "},
    "ui.add_flow.picker_shown": {"ru": " (показаны первые ", "en": " (showing the first "},
    "ui.add_flow.picker_of": {"ru": " из ", "en": " of "},
    "ui.add_flow.picker_all": {"ru": "Выбрать все", "en": "Select all"},
    "ui.add_flow.picker_later": {"ru": "Позже", "en": "Later"},
    "ui.add_flow.picker_go": {"ru": "Загрузить выбранные", "en": "Download selected"},
    "ui.add_flow.picker_go_count": {"ru": "Загрузить выбранные (", "en": "Download selected ("},
    "ui.add_flow.picker_queued": {"ru": "В очередь поставлено: ", "en": "Queued: "},
    "ui.add_flow.error_title": {"ru": "Не получилось", "en": "Did not work"},
    "ui.add_flow.error_unknown": {"ru": "Неизвестная ошибка", "en": "Unknown error"},
    "ui.add_flow.retry": {"ru": "Попробовать снова", "en": "Try again"},
    "ui.add_flow.mesh": {"ru": "Запросить у участников сети", "en": "Request from network participants"},
    "ui.add_flow.site": {"ru": "Открыть на площадке", "en": "Open on the site"},
    "ui.add_flow.accept": {"ru": "Принять", "en": "Accept"},
    "ui.add_flow.flow_pending": {"ru": "ход добавления не прочитан - жду ответ сервера (poll поле add_flow)", "en": "add progress not read - waiting for the server answer (poll field add_flow)"},
}

_BY_KEY = dict(_TEXTS)


def languages() -> list:
    """[[код, подпись], ...] - choices поля «Язык интерфейса»."""
    return [[code, label] for code, label in LANGS]


def language_ids() -> tuple:
    return tuple(code for code, _ in LANGS)


_BY_LANG = {code for code, _ in LANGS}


def normalize(value) -> str:
    """Значение настройки языка: битое -> дефолт (русский)."""
    return value if value in _BY_LANG else DEFAULT_LANGUAGE


def has(key: str) -> bool:
    """Есть ли подпись в словаре под ключом."""
    return key in _BY_KEY


def t(key: str, language: str = DEFAULT_LANGUAGE) -> str:
    """Подпись по ключу и языку: покрытый ключ - язык, иначе русский.

    Ключ без перевода (и вообще неизвестный ключ) - русская подпись,
    если она в словаре есть; пустая строка для совсем неизвестного
    ключа: UI сам подставит свою русскую строку из разметки.
    """
    entry = _BY_KEY.get(key)
    if entry is None:
        return ""
    lang = normalize(language)
    if lang != DEFAULT_LANGUAGE:
        value = entry.get(lang)
        if value:
            return value
    return entry.get(DEFAULT_LANGUAGE, "")


def ui_texts(language: str = DEFAULT_LANGUAGE) -> dict:
    """Карта подписей для UI: покрытые ключи на языке, остальные - русские.

    Английский вариант, которого в словаре нет, в карту НЕ попадает: UI
    тогда показывает русскую подпись из разметки/кода (fallback), и мы не
    переводим то, чего словарь не покрывает.
    """
    lang = normalize(language)
    out = {}
    for key, entry in _BY_KEY.items():
        if lang == DEFAULT_LANGUAGE:
            out[key] = entry.get(DEFAULT_LANGUAGE, "")
            continue
        value = entry.get(lang)
        if value:
            out[key] = value
    return out


def schema_labels(language: str = DEFAULT_LANGUAGE) -> dict:
    """Перевод подписей карточки настроек: {key: {label, hint}}.

    Для русского языка возвращает пустую карту: карточка и так рисуется
    русскими подписями из схемы (ничего не «переписываем» на русском).
    Поля, которых словарь не покрывает, в карту не попадают - остаются
    подписями из settings_schema (русскими).
    """
    lang = normalize(language)
    if lang == DEFAULT_LANGUAGE:
        return {}
    out = {}
    for key, entry in _BY_KEY.items():
        if not key.startswith("settings."):
            continue
        field = key[len("settings."):]
        if "." not in field:
            continue
        name, part = field.rsplit(".", 1)
        value = entry.get(lang)
        if not value:
            continue
        item = out.setdefault(name, {})
        item[part] = value
    return out


def sections(language: str = DEFAULT_LANGUAGE) -> dict:
    """Перевод названий разделов карточки: {русское_имя: подпись на языке}."""
    lang = normalize(language)
    out = {}
    for key, entry in _BY_KEY.items():
        if not key.startswith("sec."):
            continue
        value = entry.get(lang) or entry.get(DEFAULT_LANGUAGE)
        ru = entry.get(DEFAULT_LANGUAGE, "")
        if value:
            out[ru] = value
    return out


def adult_site_name(language: str = DEFAULT_LANGUAGE) -> str:
    """Нейтральная подпись взрослой площадки (без имени и доменов)."""
    return t("adult.site", language)

