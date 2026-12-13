/// Настройки окна (W3, шаг 1): зеркало app/settings_schema.py в Dart.
///
/// Браузерная страница держит своё зеркало (`var schema` в ui_src/app.js,
/// сверяемое tests/test_ui_settings_mirror.py), Flutter держит этот список -
/// тот же канон: ключ, тип, секция, подпись, список значений, границы,
/// значения по умолчанию. Сверку ведёт tools/check_flutter_mirror.py: поле,
/// которого нет в зеркале, человек не увидит ни в одном клиенте; поле,
/// которого нет в схеме, не рисуется вовсе. Подсказки (hint) в зеркале
/// сокращаются намеренно - их смысл человек читает в карточке, тексты hint
/// страж не сверяет (тот же договор, что в test_ui_settings_mirror.py).
///
/// Скрытые поля (`hidden`) в зеркале есть, но не рисуются: бэкенд их окну
/// не присылает как виджет (`settings_schema.schema()` их исключает);
/// transient-виджеты (хранилища, аккаунт, участники, доступ по HTTPS,
/// кнопки ffmpeg и метаданных) не рисуются как поля настроек - они названы
/// карточками-заглушками с волной (`kSettingsWidgetsNotBuilt`: построенный
/// экран молча выглядел бы полным).
///
/// Проводка: `save_setting` с `{key, value}` (тот же контракт фасада, что у
/// браузерного клиента), право `server_config` подписывается до запроса
/// (GET /whoami + access.dart): без права цель не отправляется, отказ
/// называется текстом, а не молчанием. Значение пишется только при изменении
/// (тот же канон app.js: одинаковый вызов не writes настройку). Отказ
/// сервера (внутри 200 или 403 транспортом) показывается текстом сервера -
/// клиент не выдумывает причин.
///
/// Секретные ключи (bot_token, data_api_key) в снимке не имеют значения:
/// `settings.as_public` кладёт пустую строку и признак `*_set` - карточка
/// читает признак и называет «установлен / не установлен» (те же слова
/// бэкенда), значение не показывает и не выдумывает.
///
/// Тема, размер текста, множитель, семейство и язык - настройки сервера:
/// Flutter-окно это окно серверной машины, запись через save_setting честна;
/// браузерные клиенты держат свои предпочтения локально (localStorage,
/// docs/SERVER-CLIENT.md §8). Что Flutter-окно из этих полей уже применяет, а
/// что ложится позже - названо текстом под полем (kFlutterAppliedNotes),
/// молчания нет.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'about_screen.dart';
import 'access.dart';
import 'account_card.dart';
import 'api_client.dart';
import 'dialog_trap.dart' show DialogScaffold, DialogTrap, dialogHint;
import 'faces_card.dart';
import 'ffmpeg_card.dart';
import 'i18n.dart';
import 'motion.dart';
import 'neumorphism.dart';
import 'peers_card.dart';
import 'player.dart' show UrlOpener;
import 'refresh_card.dart';
import 'serve_card.dart';
import 'storages_card.dart';
import 'theme.dart';

/// Право записи настроек (app/http/scopes.py: SCOPE_OF save_setting).
const String kSettingsScope = 'server_config';

/// Подписи карточки канона.
const String kSettingsTitle = 'Настройки';
const String kSettingsIntro =
    'Карточка настроек сервера: окно на этой машине пишет настройки через '
    'save_setting (право server_config), сервер решает право и границы. '
    'Значение пишется только при изменении; отказ называется текстом сервера.';

/// Юр-гейт включения mesh (канон ui_src/app.js:4977-5018): включать
/// участие можно только после явного согласия с правилами.
const String kLegalAupTitle = 'Правила использования';
const String kLegalAupText =
    'Участие в mesh - это передача файлов ДРУГИМ ЛИЦАМ в рамках ваших '
    'прав (docs/ACCEPTABLE_USE.md).';
const String kLegalAupCheck = 'Правила использования приняты';
const String kLegalAccept = 'Принять';
const String kLegalDecline = 'Отмена';
const String kMeshConfirmTitle = 'Включить участие в mesh?';
const String kMeshConfirmText =
    'Наружу будут уходить: ваш адрес (когда поднят сервер) и id '
    'запрашиваемых видео. Метаданные от участников НЕ принимаются никогда - '
    'только файлы, и те проверяются (sha256, структура, стоп-лист '
    '«несовпадений»).\n\n'
    'С роутера также будет запрошен проброс порта (UPnP) - это меняет '
    'настройки роутера; выключается настройкой «Проброс порта через роутер» '
    'в этой же секции.\n\n'
    'Программа один раз разрешит себя в брандмауэр Windows (входящий порт) - '
    'без него к вам не смогут подключиться; если понадобятся права '
    'администратора, журнал даст готовую команду.\n\n'
    'Вы отдаёте файлы только тем, кому они нужны, и только в рамках ваших '
    'прав (docs/ACCEPTABLE_USE.md).\n\nПродолжить?';
const String kSaveEnterHint = 'Enter - сохранить значение';
const String kSecretSetLabel = 'установлен';
const String kSecretUnsetLabel = 'не установлен';
const String kSecretNoValueHint =
    'значение в снимок не уходит: карточка читает признак «установлен» и '
    'вписывает новое';

/// Что Flutter-окно применяет из этих полей сейчас, а что ложится позже.
/// Факты, названные текстом под полем (не молчание и не выдуманный эффект).
const Map<String, String> kFlutterAppliedNotes = <String, String>{
  'font_scale': 'множитель размера Flutter-окно ещё не применяет: форма '
      'текстов окна ложится позже на волне W3; браузерная страница клиента '
      'множитель читает',
  'font_family': 'семейство шрифта Flutter-окно ещё не применяет: форма '
      'текстов окна ложится позже на волне W3; браузерная страница читает '
      'семейство из стека системы',
  'language': 'язык применяется и к окну Flutter: подписи, покрытые словарём '
      '(lib/i18n.dart, AppLocalizations), читаются на выбранном языке, '
      'непокрытые остаются русскими',
};

/// Построенные виджеты карточки (страж сверяет: transient-ключи схемы =
/// построенные виджеты + названные заглушки, ничего не пропущено молча).
/// Доступ по HTTPS построен на шаге W3b шаг 2 (`serve_card.dart`),
/// хранилища - на шаге W3b шаг 3 (`storages_card.dart`), установка ffmpeg -
/// на шаге W3b шаг 4 (`ffmpeg_card.dart`), аккаунты Google и OAuth - на
/// шаге W3b шаг 5 (`account_card.dart`), метаданные с площадки - на шаге
/// W3b шаг 6 (`refresh_card.dart`), участники - на шаге W3c шаг 1
/// (`peers_card.dart`); остаточки диалога участников названы внутри
/// карточки с волной (`kPeerBlocksNotBuilt`).
const Set<String> kSettingsWidgetsBuilt = <String>{
  '_serve_access', '_storages', '_ffmpeg', '_google_account', '_refresh_meta',
  '_peers',
};

/// Заглушки transient-виджетов: каждый называет, что должно войти в
/// карточку и на какой волне (страж сверяет ключи со схемой и требует
/// «волна W\d» в тексте - молча «не построено» выглядело бы полным экраном).
/// Все transient-виджеты схемы построены: список пуст и это названо -
/// молча «пустой список» выглядел бы потерей ключей сверки.
const Map<String, String> kSettingsWidgetsNotBuilt = <String, String>{};

/// Зеркало схемы - порядок, ключи и формы те же, что FIELDS в
/// app/settings_schema.py (72 поля; hidden и transient помечены флагами).
const List<Map<String, Object?>> kSettingsFields = <Map<String, Object?>>[
  <String, Object?>{
    'key': '_storages', 'type': 'storages', 'section': 'Библиотека',
    'label': 'Хранилища', 'transient': true,
    'hint': 'Папки, которые индексируются и в которые можно качать. Каждое '
        'можно отключить, отвязать (забыть) или указать путь заново.',
  },
  <String, Object?>{
    'key': 'default_storage_id', 'type': 'str', 'section': '', 'label': '',
    'hidden': true, 'default': '',
  },
  <String, Object?>{
    'key': 'default_sync_mode', 'type': 'choice', 'section': 'Библиотека',
    'label': 'Режим синхронизации по умолчанию',
    'hint': 'Что делать с видео, которых ещё нет в библиотеке: «Полная» — '
        'качать сразу, «Частичная» — только метаданные, «Ручная» — обновлять '
        'лишь по кнопке.',
    'choices': <List<String>>[
      <String>['partial', 'Частичная'], <String>['full', 'Полная'],
      <String>['manual', 'Ручная'],
    ],
    'default': 'partial',
  },
  <String, Object?>{
    'key': 'sync_depth', 'type': 'choice', 'section': 'Библиотека',
    'label': 'Глубина синка',
    'hint': '«Полная» — по запросу на каждое видео (лайки, комменты, даты, '
        'описание, обложка), медленнее и ближе к анти-боту. «Быстрая» — '
        'только то, что есть в списке, одним запросом на чанк.',
    'choices': <List<String>>[
      <String>['full', 'Полная (лайки, комменты, даты)'],
      <String>['fast', 'Быстрая (только список)'],
    ],
    'default': 'full',
  },
  <String, Object?>{
    'key': 'keep_sidecar', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Сохранять post.json рядом с файлом', 'hidden': true,
    'default': true,
  },
  <String, Object?>{
    'key': 'sidecar_mode', 'type': 'choice', 'section': 'Библиотека',
    'label': 'Метаданные рядом с видео',
    'hint': '«Всё в видео» — обложка и метаданные вшиваются в mp4, сведения '
        'папки лежат в одном .omnistash.json. «Файлы рядом» — post.json и '
        'обложка отдельными файлами. Оба формата читаются сканом; встраивание '
        'требует ffmpeg.',
    'choices': <List<String>>[
      <String>['embed', 'Всё в видео (+ .omnistash.json на папку)'],
      <String>['files', 'Файлы рядом с видео (post.json, обложка)'],
    ],
    'default': 'embed',
  },
  <String, Object?>{
    'key': 'save_thumb', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Сохранять обложку рядом с файлом',
    'hint': 'URL обложек площадок протухают — локальная копия остаётся с '
        'библиотекой.',
    'default': true,
  },
  <String, Object?>{
    'key': 'compute_hash', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Считать хеш при скане',
    'hint': 'Нужен, чтобы находить перемещённые файлы и дубли; выключите на '
        'большой библиотеке — скан станет быстрее.',
    'default': true,
  },
  <String, Object?>{
    'key': 'view_mode', 'type': 'choice', 'section': 'Библиотека',
    'label': 'Вид библиотеки',
    'hint': 'Список — строки; плитка — обложки из локальных файлов.',
    'choices': <List<String>>[
      <String>['list', 'Список'], <String>['grid', 'Плитка с превью'],
    ],
    'default': 'list',
  },
  <String, Object?>{
    'key': 'tile_size', 'type': 'choice', 'section': 'Библиотека',
    'label': 'Размер плитки',
    'hint': 'Действует в режиме «Плитка»: сколько колонок поместится, '
        'решает ширина окна.',
    'choices': <List<String>>[
      <String>['small', 'Мелкая'], <String>['medium', 'Средняя'],
      <String>['large', 'Крупная'],
    ],
    'default': 'medium',
  },
  <String, Object?>{
    'key': 'col_views', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Колонка «Просмотры»',
    'hint': 'Видимость колонок списка; лишние можно выключить здесь.',
    'default': true,
  },
  <String, Object?>{
    'key': 'col_likes', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Колонка «Лайки»',
    'hint': 'Счётчик площадки на момент последнего синка.',
    'default': true,
  },
  <String, Object?>{
    'key': 'col_comments', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Колонка «Комменты»',
    'hint': 'Счётчик площадки на момент последнего синка.',
    'default': true,
  },
  <String, Object?>{
    'key': 'col_sync', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Колонка «Синк»',
    'hint': 'Когда данные строки последний раз обновлялись с площадки.',
    'default': true,
  },
  <String, Object?>{
    'key': 'col_tags', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Колонка «Теги»',
    'hint': 'Жанры/теги площадки у строки; локальные пометки — в карточке '
        'видео.',
    'default': true,
  },
  <String, Object?>{
    'key': 'show_audio', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Показывать аудио',
    'hint': 'Аудио-файлы в библиотеке наравне с видео; очередь аудио сама не '
        'качает — скачивание делает человек по кнопке.',
    'default': true,
  },
  <String, Object?>{
    'key': 'tabs_hidden', 'type': 'str', 'section': '', 'label': '',
    'hidden': true, 'default': '',
  },
  <String, Object?>{
    'key': '_refresh_meta', 'type': 'action', 'section': 'Библиотека',
    'label': 'Метаданные с площадки', 'transient': true,
    'action': 'refresh-meta', 'actionLabel': 'Обновить метаданные…',
    'hint': 'Подтянуть лайки, комменты, даты и обложки по известным видео '
        'без перекачки файлов.',
  },
  <String, Object?>{
    'key': 'sort_col', 'type': 'str', 'section': '', 'label': '',
    'hidden': true, 'default': '',
  },
  <String, Object?>{
    'key': 'sort_dir', 'type': 'str', 'section': '', 'label': '',
    'hidden': true, 'default': 'desc',
  },
  <String, Object?>{
    'key': 'output_template', 'type': 'str', 'section': 'Загрузка',
    'label': 'Шаблон имени и пути',
    'hint': 'Синтаксис yt-dlp. Часть [%(id)s] в имени обязательна: по ID '
        'файлы узнаются в индексе.',
    'default': '%(channel)s/%(upload_date)s - %(title)s [%(id)s].%(ext)s',
  },
  <String, Object?>{
    'key': 'quality', 'type': 'choice', 'section': 'Загрузка',
    'label': 'Качество',
    'hint': '«Исходное» берёт максимально доступное, «Высокое» ограничивает '
        'размер без заметной потери.',
    'choices': <List<String>>[
      <String>['best', 'Исходное'], <String>['high', 'Высокое'],
      <String>['mid', 'Среднее'], <String>['low', 'Низкое'],
    ],
    'default': 'high',
  },
  <String, Object?>{
    'key': 'subtitles', 'type': 'choice', 'section': 'Загрузка',
    'label': 'Субтитры',
    'choices': <List<String>>[
      <String>['none', 'Не качать'], <String>['ru', 'Русские'],
      <String>['en', 'Английские'], <String>['all', 'Все'],
    ],
    'default': 'none',
  },
  <String, Object?>{
    'key': 'transcode', 'type': 'choice', 'section': 'Загрузка',
    'label': 'Перекодировка',
    'hint': 'Перекодировать скачанное в HEVC (H.265). Требует ffmpeg '
        '(см. ниже); какие кодировщики есть — спрашивается у ffmpeg.',
    'choices': <List<String>>[
      <String>['none', 'Не перекодировать'],
      <String>['libx265', 'HEVC (x265, программный)'],
      <String>['nvenc', 'HEVC NVIDIA NVENC'],
      <String>['amf', 'HEVC AMD AMF'],
      <String>['qsv', 'HEVC Intel QSV'],
    ],
    'default': 'none',
  },
  <String, Object?>{
    'key': '_ffmpeg', 'type': 'action', 'section': 'Загрузка',
    'label': 'FFmpeg', 'transient': true,
    'action': 'ffmpeg-install', 'actionLabel': 'Скачать ffmpeg',
    'hint': 'Склейка, метаданные, субтитры в файл и перекодировка требуют '
        'ffmpeg. Мы его НЕ вшиваем (GPL): ставите сами кнопкой — сборка '
        'gyan.dev, встаёт в %LOCALAPPDATA%\\Omnistash\\bin.',
  },
  <String, Object?>{
    'key': 'browser_cookies', 'type': 'choice', 'section': 'Аккаунт Google',
    'label': 'Куки из браузера (без копий)',
    'hint': 'yt-dlp читает куки браузера напрямую — копий у нас не '
        'появляется. Firefox работает; Chrome/Edge v127+ шифруют куки '
        '(App-Bound Encryption). Привязанный аккаунт важнее этого режима.',
    'choices': <List<String>>[
      <String>['none', 'Не использовать'], <String>['firefox', 'Firefox'],
      <String>['edge', 'Edge (не работает в v127+)'],
      <String>['chrome', 'Chrome (не работает в v127+)'],
      <String>['brave', 'Brave (не работает в v127+)'],
    ],
    'default': 'none',
  },
  <String, Object?>{
    'key': '_google_account', 'type': 'account', 'section': 'Аккаунт Google',
    'label': 'Вход в Google', 'transient': true,
    'hint': 'Вход OAuth поднимает страницу подтверждения в системном '
        'браузере машины сервера (PKCE, client_secret нигде); второй путь — '
        'содержимое cookies.txt в запросе. Окон входа больше нет (§2).',
  },
  <String, Object?>{
    'key': 'google_account_label', 'type': 'str', 'section': '', 'label': '',
    'hidden': true, 'default': '',
  },
  <String, Object?>{
    'key': 'google_account_since', 'type': 'str', 'section': '', 'label': '',
    'hidden': true, 'default': '',
  },
  <String, Object?>{
    'key': 'delay_ms', 'type': 'int', 'section': 'Загрузка',
    'label': 'Пауза между запросами, мс',
    'hint': 'Меньше — быстрее, но площадка может начать резать поток.',
    'min': 0, 'max': 60000, 'default': 500,
  },
  <String, Object?>{
    'key': 'retries', 'type': 'int', 'section': 'Загрузка',
    'label': 'Повторов при сбое', 'min': 0, 'max': 20, 'default': 3,
  },
  <String, Object?>{
    'key': 'resume_queue', 'type': 'bool', 'section': 'Загрузка',
    'label': 'Продолжать очередь при запуске',
    'hint': 'Запуск приложения — и строки, которые стояли в очереди, поехали '
        'дальше сами. Выключите, если хотите запускать загрузку только '
        'вручную.',
    'default': true,
  },
  <String, Object?>{
    'key': 'impersonate', 'type': 'choice', 'section': 'Загрузка',
    'label': 'Имитация браузера (TLS-отпечаток)',
    'hint': 'Анти-бот проверяет браузер по отпечатку TLS. Требует '
        'curl_cffi — если её нет, журнал называет причину. «Выкл» — обычный '
        'отпечаток Python.',
    'choices': <List<String>>[
      <String>['chrome', 'Chrome'], <String>['firefox', 'Firefox'],
      <String>['edge', 'Edge'], <String>['off', 'Выкл'],
    ],
    'default': 'chrome',
  },
  <String, Object?>{
    'key': 'cookies_file', 'type': 'str', 'section': 'Загрузка',
    'label': 'Куки из файла (cookies.txt)',
    'hint': 'Путь к файлу кук Netscape-формата. Пусто — брать куки из '
        'настройки «Куки из браузера».',
    'default': '',
  },
  <String, Object?>{
    'key': 'bypass_enabled', 'type': 'bool', 'section': 'Загрузка',
    'label': 'Дороги выкачки при отказе площадки',
    'hint': 'Площадка отказала — конечный набор дорог в фиксированном '
        'порядке (куки, имитация, зеркало домена, подтверждение «не бот», '
        'HLS-формат, качество ниже). Это про запрос к площадке: обход DPI и '
        'настройки вашей сети не включаются и не выключаются.',
    'default': true,
  },
  <String, Object?>{
    'key': 'bypass_max_attempts', 'type': 'int', 'section': 'Загрузка',
    'label': 'Дорог при отказе, максимум',
    'hint': 'Сколько дорог прогоняем на один запрос (1 = только обычный).',
    'min': 1, 'max': 12, 'default': 4,
  },
  <String, Object?>{
    'key': 'bot_token_enabled', 'type': 'bool', 'section': 'Загрузка',
    'label': 'Подтверждение «не бот» из профиля',
    'hint': 'Сохраняем visitor-info / токен / подтверждающие cookie в '
        'профиле (DPAPI) и повторяем выкачку с ним. Обход DPI не '
        'используется.',
    'default': true,
  },
  <String, Object?>{
    'key': 'bot_token', 'type': 'str', 'section': 'Загрузка',
    'label': 'Токен подтверждения (если есть)',
    'hint': 'Пусто — брать сохранённое в профиле; вписанное сохраняется '
        'шифрованием DPAPI. Значение не уходит участникам сети и не '
        'пишется в журнал.',
    'secret': true, 'default': '',
  },
  <String, Object?>{
    'key': 'mesh_enabled', 'type': 'bool', 'section': 'Mesh',
    'label': 'Помогать участникам (и получать от них)',
    'hint': 'Наружу уходят ваш адрес (когда сервер поднят) и id '
        'запрашиваемых видео; соединение шифруется (TLS, аттестация ключа '
        'участника). Метаданные от участников не берутся никогда. По '
        'умолчанию выключено.',
    'default': false,
  },
  <String, Object?>{
    'key': 'mesh_strict', 'type': 'bool', 'section': 'Mesh',
    'label': 'Только подтверждённые устройства (strict)',
    'hint': 'Манифесты и файлы — только от устройств с подтверждённым '
        'ключом (сверка отпечатка или 12 слов, диалог «Участники»). '
        'Включается автоматически при первом подтверждённом устройстве.',
    'default': false,
  },
  <String, Object?>{
    'key': 'mesh_peers', 'type': 'str', 'section': 'Mesh',
    'label': 'Адреса участников',
    'hint': 'Через запятую: ip:port. DHT ищет участников и без списка '
        '(если включено участие).',
    'default': '',
  },
  <String, Object?>{
    'key': 'mesh_port', 'type': 'int', 'section': 'Mesh',
    'label': 'Порт своего mesh-сервера',
    'hint': 'Сервер поднимается при включённом участии и отдаёт только '
        'проверенные файлы. DPI-утилиты перехватывают 1024-65535 и 80/443: '
        'держите порт вне зоны (рекомендуем 444-1023, по умолчанию 1000).',
    'min': 100, 'max': 65535, 'default': 1000,
  },
  <String, Object?>{
    'key': 'mesh_upnp', 'type': 'bool', 'section': 'Mesh',
    'label': 'Проброс порта через роутер (UPnP)',
    'hint': 'Роутер откроет ваш порт наружу (TCP и UDP - меняет настройки '
        'роутера). Внешний адрес берётся у роутера, сторонним сервисам '
        'ничего не уходит. Не вышло - участникам доступна только LAN.',
    'default': true,
  },
  <String, Object?>{
    'key': 'mesh_encrypt', 'type': 'bool', 'section': 'Mesh',
    'label': 'Шифровать перенос под свой ключ',
    'hint': 'Канал и так шифрован TLS; эта опция шифрует файл блоками по '
        '128 КБ под ваш ключ (Ed25519 -> X25519). По умолчанию выключено.',
    'default': false,
  },
  <String, Object?>{
    'key': 'mesh_mdns', 'type': 'bool', 'section': 'Mesh',
    'label': 'Искать участников в сети (mDNS)',
    'hint': 'Объявление в локальной сети (как принтеры). Требует zeroconf '
        '(ставится отдельно, LGPL - в exe не вшивается); без неё работают '
        'приветствие, DHT и ручные адреса.',
    'default': true,
  },
  <String, Object?>{
    'key': 'mesh_nick', 'type': 'str', 'section': 'Mesh',
    'label': 'Ваш никнейм',
    'hint': 'Объявляется в DHT-каталоге имён (в записи нет списка ваших '
        'видео). 2-32 символа: буквы, цифры, пробел, дефис, '
        'подчёркивание. Пусто = не объявляться.',
    'default': '',
  },
  <String, Object?>{
    'key': 'mesh_max_mb', 'type': 'int', 'section': 'Mesh',
    'label': 'Лимит размера файла, МиБ',
    'hint': 'Сколько максимум отдавать и принимать одним файлом. 0 - без '
        'лимита; отказ «файл больше лимита» виден в журнале.',
    'min': 0, 'max': 10240, 'default': 10,
  },
  <String, Object?>{
    'key': 'mesh_rate_mbit', 'type': 'int', 'section': 'Mesh',
    'label': 'Ограничение скорости, Мбит/с',
    'hint': 'Отдача и приём не быстрее этого. 0 - без ограничения; итог - '
        'медленнее из двух сторон.',
    'min': 0, 'max': 10000, 'default': 10,
  },
  <String, Object?>{
    'key': 'relay_enabled', 'type': 'bool', 'section': 'Mesh',
    'label': 'Ретрансляция (relay) включена',
    'hint': 'Помогать друзьям без доступа к площадке по их запросу. Только '
        'после принятия правил использования (AUP); запрос можно отклонить, '
        'квоты ограничивают расход.',
    'default': false,
  },
  <String, Object?>{
    'key': 'relay_daily_mb', 'type': 'int', 'section': 'Mesh',
    'label': 'Relay: объём в сутки, МиБ',
    'hint': 'Максимум одному запросчику за UTC-сутки. 0 - закрыто.',
    'min': 0, 'max': 102400, 'default': 1024,
  },
  <String, Object?>{
    'key': 'relay_daily_files', 'type': 'int', 'section': 'Mesh',
    'label': 'Relay: файлов в сутки',
    'hint': 'Максимум файлов одному запросчику за UTC-сутки. 0 - закрыто.',
    'min': 0, 'max': 1000, 'default': 10,
  },
  <String, Object?>{
    'key': 'relay_monthly_mb', 'type': 'int', 'section': 'Mesh',
    'label': 'Relay: месячный потолок, МиБ',
    'hint': 'Необязательная страховка на месяц. 0 - без месячного потолка.',
    'min': 0, 'max': 1048576, 'default': 20480,
  },
  <String, Object?>{
    'key': '_peers', 'type': 'action', 'section': 'Mesh',
    'label': 'Участники', 'transient': true,
    'action': 'peer-dialog', 'actionLabel': 'Профиль и поиск участников…',
    'hint': 'Мой никнейм и отпечаток ключа, поиск участников по нику и '
        'проверка адреса.',
  },
  <String, Object?>{
    'key': 'serve_enabled', 'type': 'bool', 'section': 'Доступ по HTTPS',
    'label': 'Доступ по HTTPS (--serve)',
    'hint': 'Тот же процесс Omnistash поднимает HTTPS-слушатель (headless): '
        'браузер-клиент читает ту же библиотеку и ту же очередь, база и '
        'хранилища остаются у сервера. По умолчанию выключено; каждое '
        'обращение пишется в журнал аудита.',
    'default': false,
  },
  <String, Object?>{
    'key': 'serve_bind', 'type': 'choice', 'section': 'Доступ по HTTPS',
    'label': 'Куда привязать слушатель',
    'hint': 'По умолчанию «только этот компьютер» (127.0.0.1). LAN, '
        'Tailscale и обычный порт требуют явного согласия «что уходит '
        'наружу» (его принимает человек у сервера, §7); без согласия '
        'слушатель остаётся на этом компьютере. Обычный порт кроме '
        'согласия требует allowlist. Держите порт вне зоны перехвата DPI '
        '(1024-65535 и 80/443).',
    'choices': <List<String>>[
      <String>['loopback', 'Только этот компьютер (127.0.0.1)'],
      <String>['lan', 'Сеть этого компьютера (LAN)'],
      <String>['tailscale', 'Адрес Tailscale'],
      <String>['wildcard', 'Обычный порт (0.0.0.0) + allowlist'],
    ],
    'default': 'loopback',
  },
  <String, Object?>{
    'key': 'serve_expose_consent', 'type': 'bool', 'section': '', 'label': '',
    'hidden': true, 'default': false,
  },
  <String, Object?>{
    'key': 'serve_allowlist', 'type': 'str', 'section': 'Доступ по HTTPS',
    'label': 'Allowlist адресов (IP или CIDR)',
    'hint': 'Через запятую или пробел: для обычного порта (0.0.0.0) '
        'обязателен, без списка слушатель не поднимается. Битый элемент '
        'назван причиной. Loopback-клиент всегда свой; право решают скоупы '
        'на ключе.',
    'default': '',
  },
  <String, Object?>{
    'key': 'serve_pair_scope', 'type': 'choice', 'section': 'Доступ по HTTPS',
    'label': 'Права, которые выдаёт привязка',
    'hint': 'Код привязки выдаёт ключ с пресетом прав. Права решает '
        'сервер; клиент их только читает (GET /whoami).',
    'choices': <List<String>>[
      <String>['viewer', 'Читатель и плеер (read+watch)'],
      <String>['editor', 'Читатель, закачка и пометки'],
      <String>['operator', 'Оператор: все скоупы, кроме нативного окна'],
    ],
    'default': 'viewer',
  },
  <String, Object?>{
    'key': 'serve_pair_minutes', 'type': 'int', 'section': 'Доступ по HTTPS',
    'label': 'Срок кода привязки, минут',
    'hint': 'Код одноразовый и живёт это время; истёкший код отказан '
        'подписью. После 5 неверных попыток с одного адреса перебор '
        'затормозен. Число ключей ограничено (MAX_TOKENS).',
    'min': 1, 'max': 120, 'default': 3,
  },
  <String, Object?>{
    'key': 'serve_port', 'type': 'int', 'section': 'Доступ по HTTPS',
    'label': 'Порт HTTP-сервера клиента',
    'hint': 'TLS, адрес стабилен между перезапусками; при занятости '
        'слушатель не поднимется, причина - в журнале. Держите порт вне '
        'зоны перехвата DPI: рекомендуем 444-1023, по умолчанию 1001 '
        '(рядом с mesh 1000).',
    'min': 100, 'max': 65535, 'default': 1001,
  },
  <String, Object?>{
    'key': 'serve_rate_mbit', 'type': 'int', 'section': 'Доступ по HTTPS',
    'label': 'Ограничение отдачи клиенту, Мбит/с',
    'hint': 'Отдача клиенту не быстрее этого. 0 - без ограничения; тот же '
        'ограничитель, что у mesh-сервера.',
    'min': 0, 'max': 10000, 'default': 10,
  },
  <String, Object?>{
    'key': 'serve_watchers_max', 'type': 'int', 'section': 'Доступ по HTTPS',
    'label': 'Одновременных зрителей, максимум',
    'hint': 'Сколько клиентов играют одновременно; сверх лимита - честный '
        'отказ «сервер ограничил отдачу». 0 - без лимита; право на байты - '
        'скоуп watch, лимит считается на сервере.',
    'min': 0, 'max': 64, 'default': 4,
  },
  <String, Object?>{
    'key': 'serve_hls_transcode', 'type': 'bool', 'section': 'Доступ по HTTPS',
    'label': 'Перекодировать видео для браузера',
    'hint': 'Ре-encode HEVC/VP9/AV1 жрёт CPU и качество: по умолчанию '
        'выключено, отказ называет кодек.',
    'default': false,
  },
  <String, Object?>{
    'key': '_serve_access', 'type': 'serve', 'section': 'Доступ по HTTPS',
    'label': 'Состояние, согласие и ключи доступа', 'transient': true,
    'hint': 'Показывает, поднят ли слушатель, куда слушает и что согласие '
        'говорит про наружу; здесь же согласие «что уходит наружу» и код '
        'привязки - их решает человек у сервера (процесс или loopback с '
        'server_config). Список ключей: метки и скоупы, значений токенов '
        'нет; ключ можно отозвать.',
  },
  <String, Object?>{
    'key': 'scan_interval_min', 'type': 'int', 'section': 'Расписание',
    'label': 'Автоскан каждые, мин',
    'hint': 'Переиндексация хранилищ. 0 - выключено. Работает, пока жив '
        'процесс сервера; для запуска без процесса есть omnistash.py --sync '
        'под планировщик Windows.',
    'min': 0, 'max': 1440, 'default': 0,
  },
  <String, Object?>{
    'key': 'sync_interval_min', 'type': 'int', 'section': 'Расписание',
    'label': 'Автосинк каждые, мин',
    'hint': 'Переснапшот источников и применение diff. 0 - выключено. Новые '
        'видео в очередь попадут только в режиме «Полная».',
    'min': 0, 'max': 1440, 'default': 0,
  },
  <String, Object?>{
    'key': 'theme', 'type': 'choice', 'section': 'Внешний вид',
    'label': 'Тема',
    'hint': 'Палитра через один источник (app/themes.py): тёмная по '
        'умолчанию, светлая, бренд, контрастная, своя. Битое значение '
        'возвращается дефолтной темой.',
    'choices': <List<String>>[
      <String>['dark', 'Тёмная'], <String>['light', 'Светлая'],
      <String>['coolors', 'Бренд'], <String>['contrast', 'Контрастная'],
      <String>['custom', 'Своя'],
    ],
    'default': 'dark',
  },
  <String, Object?>{
    'key': 'app_version', 'type': 'str', 'section': '', 'label': '',
    'hidden': true, 'default': '',
  },
  <String, Object?>{
    'key': 'oauth_client_id', 'type': 'str', 'section': 'Аккаунт Google',
    'label': 'OAuth client_id (вход без куки-окна)',
    'hint': 'Публичный client_id desktop-приложения (installed app). '
        'Подтверждение входа - PKCE: client_secret нигде не хранится. '
        'Консоль должна принимать redirect «http://127.0.0.1:порт/». '
        'Пусто - вход не настроен.',
    'default': '',
  },
  <String, Object?>{
    'key': 'data_api_key', 'type': 'str', 'section': 'Метаданные API',
    'label': 'Ключ Data API (необязателен)',
    'hint': 'API-ключ для YouTube Data API v3 (videos.list - 1 unit квоты '
        'на запрос). Пусто - использовать OAuth-вход или скрейп. Значение '
        'не уходит участникам сети и не пишется в журнал.',
    'secret': true, 'default': '',
  },
  <String, Object?>{
    'key': 'data_api_enabled', 'type': 'bool', 'section': 'Метаданные API',
    'label': 'Метаданные через Data API',
    'hint': 'Брать метаданные одиночного видео из Data API v3 по ключу или '
        'OAuth-входу; при исчерпании квоты - честный откат на скрейп. '
        'По умолчанию выключено.',
    'default': false,
  },
  <String, Object?>{
    'key': 'font_size', 'type': 'int', 'section': 'Внешний вид',
    'label': 'Размер шрифта, пикселов',
    'hint': 'Базовый размер текста (по умолчанию 13); высота строк списка '
        'растёт вместе с текстом.',
    'min': 10, 'max': 22, 'default': 13,
  },
  <String, Object?>{
    'key': 'font_scale', 'type': 'int', 'section': 'Внешний вид',
    'label': 'Множитель размера текста',
    'hint': 'Умножает базовый размер в процентах (100 = как задан, '
        '120 = крупнее на 20%).',
    'min': 100, 'max': 200, 'default': 100,
  },
  <String, Object?>{
    'key': 'font_family', 'type': 'choice', 'section': 'Внешний вид',
    'label': 'Семейство шрифта',
    'hint': 'Системные стек-семейства: ничего не скачивается и не '
        'вшивается - только то, что есть в системе.',
    'choices': <List<String>>[
      <String>['system', 'Системный (Segoe UI)'],
      <String>['sans', 'Гравитический (Arial)'],
      <String>['serif', 'Серабный (Georgia)'],
      <String>['mono', 'Моноширинный (Consolas)'],
    ],
    'default': 'system',
  },
  <String, Object?>{
    'key': 'language', 'type': 'choice', 'section': 'Внешний вид',
    'label': 'Язык интерфейса',
    'hint': 'Русский по умолчанию, английский - второй язык. Подписи, '
        'которых словарь (app/i18n.py) не покрывает, остаются русскими.',
    'choices': <List<String>>[
      <String>['ru', 'Русский'], <String>['en', 'English'],
    ],
    'default': 'ru',
  },
  <String, Object?>{
    'key': 'show_adult_tab', 'type': 'bool', 'section': 'Внешний вид',
    'label': 'Показывать вкладку взрослой площадки',
    'hint': 'По умолчанию выключено. Вкладка появляется после явного '
        'подтверждения 18+ (гейт решается на сервере); флаг не обходит '
        'гейты 18+: без подтверждения доступа нет.',
    'default': false,
  },
];

/// Значение поля: снимок бэкенда, локально изменённое значение, дефолт схемы.
Object? fieldValue(Map<String, Object?> entry, Map<String, Object?> settings,
    Map<String, Object?> overrides) {
  final key = entry['key'] as String;
  if (overrides.containsKey(key)) return overrides[key];
  final got = settings[key];
  if (got != null) return got;
  return entry['default'];
}

/// Строка choice: битое значение возвращается дефолтом (тот же приём, что
/// themes.normalize: битая настройка не «серый экран», а дефолт).
String choiceValue(Map<String, Object?> entry, Map<String, Object?> settings,
    Map<String, Object?> overrides) {
  final ids = (entry['choices'] as List).map((p) => (p as List)[0]);
  final got = fieldValue(entry, settings, overrides);
  if (got is String && ids.contains(got)) return got;
  return entry['default'] as String;
}

bool boolValue(Map<String, Object?> entry, Map<String, Object?> settings,
    Map<String, Object?> overrides) =>
    fieldValue(entry, settings, overrides) == true;

int intValue(Map<String, Object?> entry, Map<String, Object?> settings,
    Map<String, Object?> overrides) {
  final got = fieldValue(entry, settings, overrides);
  return got is num ? got.toInt() : entry['default'] as int;
}

String stringValue(Map<String, Object?> entry, Map<String, Object?> settings,
    Map<String, Object?> overrides) {
  final got = fieldValue(entry, settings, overrides);
  return got is String ? got : entry['default'] as String;
}

/// Карточка настроек поверх фасада: право читается до запроса, записи -
/// только при изменении, отказ - текстом сервера.
class SettingsHome extends StatefulWidget {
  const SettingsHome({
    super.key,
    required this.facade,
    this.settings = const <String, Object?>{},
    this.version = '',
    this.opener,
    this.onReload,
  });

  final Facade facade;
  final Map<String, Object?> settings;

  /// Версия из `get_initial` для экрана «О программе» (пустая - не
  /// прочитана).
  final String version;

  /// Открытие адреса исходника в «О программе» тем же открывателем, что
  /// адреса карточек; null - ссылка остаётся текстом.
  final UrlOpener? opener;

  /// После успешной записи: родитель перечитывает get_initial (тема,
  /// размер текста и остальные значения снимка обновляются).
  final VoidCallback? onReload;

  @override
  State<SettingsHome> createState() => _SettingsHomeState();
}

class _SettingsHomeState extends State<SettingsHome> {
  Access? _access;
  String? _accessProblem;
  final Map<String, Object?> _overrides = <String, Object?>{};
  final Map<String, String> _refusals = <String, String>{};
  final Map<String, TextEditingController> _editors =
      <String, TextEditingController>{};

  @override
  void initState() {
    super.initState();
    _readAccess();
  }

  @override
  void didUpdateWidget(SettingsHome oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.facade != oldWidget.facade) _readAccess();
  }

  Future<void> _readAccess() async {
    final access = await widget.facade.access();
    setState(() {
      _access = access;
      _accessProblem = access.refusal;
    });
  }

  TextEditingController _editor(Map<String, Object?> entry) {
    final key = entry['key'] as String;
    final controller = _editors.putIfAbsent(
        key, () => TextEditingController(
            text: entry['type'] == 'int'
                ? '${intValue(entry, widget.settings, _overrides)}'
                : stringValue(entry, widget.settings, _overrides)));
    return controller;
  }

  /// Запись настройки: право подписано до запроса; значение только при
  /// изменении; отказ сервера (внутри 200 или транспортом) назван текстом.
  Future<void> _save(Map<String, Object?> entry, Object? value) async {
    final key = entry['key'] as String;
    final access = _access;
    if (access == null) {
      setState(() => _refusals[key] = _accessProblem ??
          'права ключа ещё не прочитаны - запись не отправляется');
      return;
    }
    if (!access.has(kSettingsScope)) {
      setState(() => _refusals[key] = access.denial(kSettingsScope));
      return;
    }
    try {
      final res = await widget.facade.call('save_setting',
          <String, Object?>{'key': key, 'value': value});
      final refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _refusals[key] = refusal);
        return;
      }
      setState(() {
        _overrides[key] = value;
        _refusals.remove(key);
      });
      widget.onReload?.call();
    } on Object catch (error) {
      setState(() => _refusals[key] = 'запись не прошла: $error');
    }
  }

  /// Юр-гейт включения mesh (канон app.js:4977-5018): без принятых правил
  /// переключатель остаётся выключенным - сначала AUP, потом подтверждение
  /// того, что уходит наружу. Отказ на любом шаге возвращает выключатель.
  Future<void> _meshGate(Map<String, Object?> entry) async {
    final String key = entry['key'] as String;
    Map<String, Object?> legal;
    try {
      legal = await widget.facade.call('legal_state', null);
    } on Object catch (error) {
      setState(() {
        _refusals[key] = 'не удалось прочитать согласия: $error';
        _overrides[key] = false;
      });
      return;
    }
    if ('${legal['aup_accepted_at'] ?? ''}'.isEmpty) {
      final bool? accepted = await _legalDialog();
      if (accepted != true) {
        setState(() => _overrides[key] = false);
        return;
      }
      try {
        await widget.facade.call('legal_accept',
            <String, Object?>{'aup': true, 'first_send': true});
      } on Object catch (error) {
        setState(() {
          _refusals[key] = 'согласие не записалось: $error';
          _overrides[key] = false;
        });
        return;
      }
    }
    final bool? proceed = await _meshConfirm();
    if (proceed != true) {
      setState(() => _overrides[key] = false);
      return;
    }
    await _save(entry, true);
  }

  /// Диалог правил: галка обязательна, вход ведёт на отказ (§3.8).
  Future<bool?> _legalDialog() {
    bool checked = false;
    return showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => StatefulBuilder(
        builder: (BuildContext context, StateSetter setDialogState) =>
            DialogScaffold(
          title: kLegalAupTitle,
          exitName: 'decline',
          showExitIcon: false,
          body: (BuildContext context, DialogTrap trap) => <Widget>[
            Text(kLegalAupText,
                style: Theme.of(context).textTheme.bodyMedium),
            CheckboxListTile(
              key: const ValueKey<String>('legal-aup-check'),
              value: checked,
              controlAffinity: ListTileControlAffinity.leading,
              contentPadding: EdgeInsets.zero,
              onChanged: (bool? value) =>
                  setDialogState(() => checked = value ?? false),
              title: const Text(kLegalAupCheck),
            ),
          ],
          actions: (BuildContext context, DialogTrap trap) => <Widget>[
            FilledButton(
                focusNode: trap.node('accept'),
                onPressed: checked
                    ? () => Navigator.pop(context, true)
                    : null,
                child: const Text(kLegalAccept)),
            OutlinedButton(focusNode: trap.node('decline'),
                onPressed: () => Navigator.pop(context, false),
                child: const Text(kLegalDecline)),
          ],
        ),
      ),
    );
  }

  /// Подтверждение включения: что уходит наружу и что меняется на машине.
  Future<bool?> _meshConfirm() {
    return showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => DialogScaffold(
        title: kMeshConfirmTitle,
        exitName: 'decline',
        showExitIcon: false,
        body: (BuildContext context, DialogTrap trap) => <Widget>[
          Text(kMeshConfirmText,
              style: Theme.of(context).textTheme.bodyMedium),
        ],
        actions: (BuildContext context, DialogTrap trap) => <Widget>[
          FilledButton(focusNode: trap.node('accept'),
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Продолжить')),
          OutlinedButton(focusNode: trap.node('decline'),
              onPressed: () => Navigator.pop(context, false),
              child: const Text(kLegalDecline)),
        ],
      ),
    );
  }

  Widget _boolField(Map<String, Object?> entry) {
    final value = boolValue(entry, widget.settings, _overrides);
    final String label = entry['label'] as String;
    return _fieldBlock(entry, Row(
      children: <Widget>[
        Expanded(
          child: Semantics(
            label: label,
            child: Text(label,
                style: Theme.of(context).textTheme.bodyMedium),
          ),
        ),
        NeumorphicSwitch(
          key: ValueKey<String>('switch-${entry['key']}'),
          value: value,
          semanticLabel: label,
          onChanged: (next) => entry['key'] == 'mesh_enabled' && next
              ? _meshGate(entry)
              : _save(entry, next),
        ),
      ],
    ), inlineLabel: true);
  }

  Widget _choiceField(Map<String, Object?> entry) {
    final pairs = (entry['choices'] as List).cast<List<String>>();
    final selected = choiceValue(entry, widget.settings, _overrides);
    final key = entry['key'] as String;
    final note = kFlutterAppliedNotes[key];
    // Сегменты выбора остаются Material: группа кита рассчитана на короткие
    // подписи табов, а подписи choice длинные - Row кита не переносится и
    // переполняет строку (DESIGN-NEUMORPHISM §4.8). Внутри секции контрол
    // плоский: тень несёт только карточка секции.
    final control = SegmentedButton<String>(
      showSelectedIcon: false,
      segments: <ButtonSegment<String>>[
        for (final pair in pairs)
          ButtonSegment<String>(value: pair[0], label: Text(pair[1])),
      ],
      selected: <String>{selected},
      onSelectionChanged: (next) {
        // Сегменты взаимоисключающие: один value; повтор того же значения
        // настройку не пишет (канон app.js: только при изменении).
        if (next.length == 1 && next.first != selected) _save(entry, next.first);
      },
    );
    if (note == null) return _fieldBlock(entry, control);
    return _fieldBlock(entry, Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        control,
        SizedBox(height: kMetrics.s2),
        Text(note, style: Theme.of(context).textTheme.bodySmall),
      ],
    ));
  }

  Widget _textField(Map<String, Object?> entry, {bool numeric = false}) {
    final key = entry['key'] as String;
    final controller = _editor(entry);
    final secret = entry['secret'] == true;
    final suffix = <Widget>[
      Text(kSaveEnterHint, style: Theme.of(context).textTheme.bodySmall),
    ];
    if (secret) {
      final set = widget.settings['${key}_set'] == true;
      suffix.insert(0, Text(
        '$kSecretNoValueHint: значение сейчас '
        '${set ? kSecretSetLabel : kSecretUnsetLabel}',
        style: Theme.of(context).textTheme.bodySmall,
      ));
    }
    final note = kFlutterAppliedNotes[key];
    if (note != null) suffix.add(Text(note, style: Theme.of(context).textTheme.bodySmall));
    return _fieldBlock(entry, Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        NeumorphicTextField(
          // Стабильный ключ поля: тесты находят поле по ключу схемы, а не
          // индексом - карточки виджетов (доступ, хранилища) добавляют свои
          // поля, и индекс съезжает молча.
          key: ValueKey<String>('field-$key'),
          controller: controller,
          keyboardType: numeric ? TextInputType.number : TextInputType.text,
          obscureText: secret,
          semanticLabel: entry['label'] as String,
          onSubmitted: (text) {
            if (numeric) {
              final parsed = int.tryParse(text.trim());
              if (parsed == null) {
                // Числа принимает только цифровой ввод (нижнее правило
                // поля): пустое поле названо причиной, а не молчит.
                setState(() => _refusals[key] =
                    'не число - запись не отправляется (пустое поле или '
                    'битый текст)');
                return;
              }
              if (parsed == intValue(entry, widget.settings, _overrides)) return;
              _save(entry, parsed);
              return;
            }
            if (text == stringValue(entry, widget.settings, _overrides)) return;
            _save(entry, text);
          },
        ),
        SizedBox(height: kMetrics.s2),
        ...suffix,
      ],
    ));
  }

  /// Заголовок построенного transient-виджета: подпись поля из зеркала и
  /// подсказка схемы - тот же канон `renderField` (label + field-hint над
  /// контролем), молча «без имени поле» не рисуется.
  Widget _widgetHeading(Map<String, Object?> entry) {
    final Object? hint = entry['hint'];
    final List<Widget> parts = <Widget>[
      Text(entry['label'] as String, style: Theme.of(context).textTheme.titleMedium),
      SizedBox(height: kMetrics.s2),
    ];
    if (hint is String && hint.isNotEmpty) {
      parts.add(dialogHint(context, hint));
    }
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s3),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: parts),
    );
  }

  Widget _widgetStub(Map<String, Object?> entry) {
    final key = entry['key'] as String;
    final text = kSettingsWidgetsNotBuilt[key]!;
    return Padding(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s3),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(entry['label'] as String,
              style: Theme.of(context).textTheme.titleMedium),
          SizedBox(height: kMetrics.s2),
          Semantics(
            liveRegion: true,
            label: text,
            child: Text(text, style: Theme.of(context).textTheme.bodySmall),
          ),
        ],
      ),
    );
  }

  Widget _fieldBlock(Map<String, Object?> entry, Widget control,
      {bool inlineLabel = false}) {
    final key = entry['key'] as String;
    final refusal = _refusals[key];
    final hint = entry['hint'];
    final children = <Widget>[
      if (!inlineLabel) ...<Widget>[
        Text(entry['label'] as String,
            style: Theme.of(context).textTheme.titleSmall),
        SizedBox(height: kMetrics.s2),
      ],
      control,
      if (hint is String && hint.isNotEmpty) ...<Widget>[
        SizedBox(height: kMetrics.s2),
        Text(hint, style: Theme.of(context).textTheme.bodySmall),
      ],
      if (refusal != null) ...<Widget>[
        SizedBox(height: kMetrics.s2),
        Semantics(
          liveRegion: true,
          label: refusal,
          child: Text(refusal,
              style: TextStyle(color: Theme.of(context).colorScheme.error)),
        ),
      ],
    ];
    return Padding(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s3),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start,
          children: children),
    );
  }

  /// Блок transient-виджета: заголовок поля из зеркала и сама карточка -
  /// один ряд секции, разделитель не разрезает заголовок и карточку.
  Widget _widgetBlock(Map<String, Object?> entry, Widget card) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[_widgetHeading(entry), card],
    );
  }

  /// «О программе» - отдельный экран (about_screen.dart): версия, лицензия,
  /// исходник и полные тексты, которые окно несёт само.
  void _openAbout() {
    Navigator.of(context).push(MaterialPageRoute<void>(
      builder: (BuildContext context) => AboutScreen(
        version: widget.version,
        opener: widget.opener,
      ),
    ));
  }

  /// Плоскость экрана: одна на экран, материал считается от неё
  /// (DESIGN-NEUMORPHISM §2.1). Тёмные темы - surface, светлые - bg.
  Color _planeColor(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return theme.brightness == Brightness.dark
        ? theme.colorScheme.surface
        : theme.colorScheme.surfaceContainerLowest;
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final ColorScheme scheme = theme.colorScheme;
    final List<Widget> sections = <Widget>[];
    List<Widget> rows = <Widget>[];
    String? section;

    // Секция закрывается на смене имени: порядок полей зеркала не меняется,
    // а повторяющиеся секции остаются двумя карточками, как были двумя
    // заголовками.
    void flush() {
      if (section == null || rows.isEmpty) return;
      sections.add(_SettingsSection(title: section, children: rows));
      rows = <Widget>[];
    }

    // Ряд внутри секции плоский: разделитель --line, а не ещё одна тень.
    void addRow(Widget row) {
      if (rows.isNotEmpty) {
        rows.add(Divider(height: kMetrics.s2, color: scheme.outlineVariant));
      }
      rows.add(row);
    }

    for (final entry in kSettingsFields) {
      if (entry['hidden'] == true) continue;
      final entrySection = entry['section'] as String;
      if (entrySection != section) {
        flush();
        section = entrySection;
      }
      switch (entry['type'] as String) {
        case 'bool':
          addRow(_boolField(entry));
        case 'choice':
          addRow(_choiceField(entry));
        case 'int':
          addRow(_textField(entry, numeric: true));
        case 'str':
          addRow(_textField(entry));
        case 'serve':
          // Карточка доступа по HTTPS построена на шаге W3b шаг 2
          // (serve_card.dart): состояние слушателя, согласие, ключи и код
          // привязки (§5, §7).
          if (entry['key'] == '_serve_access') {
            addRow(_widgetBlock(entry,
                ServeAccessCard(facade: widget.facade, onReload: widget.onReload)));
          } else {
            addRow(_widgetStub(entry));
          }
          break;
        case 'storages':
          // Карточка хранилищ построена на шаге W3b шаг 3
          // (storages_card.dart): путь текстом, доступность решает сервер (§8).
          if (entry['key'] == '_storages') {
            addRow(_widgetBlock(entry,
                StoragesCard(facade: widget.facade, onReload: widget.onReload)));
          } else {
            addRow(_widgetStub(entry));
          }
          break;
        case 'action':
          // Установка ffmpeg построена на шаге W3b шаг 4 (ffmpeg_card.dart):
          // состояние из poll, качает человек по кнопке (GPL не вшиваем).
          // Метаданные с площадки построены на шаге W3b шаг 6
          // (refresh_card.dart): ход из poll полем refresh, цели под sources.
          if (entry['key'] == '_ffmpeg') {
            addRow(_widgetBlock(entry, FfmpegCard(facade: widget.facade,
                actionLabel: entry['actionLabel'] as String)));
          } else if (entry['key'] == '_refresh_meta') {
            addRow(_widgetBlock(entry, RefreshMetaCard(facade: widget.facade,
                actionLabel: entry['actionLabel'] as String)));
          } else if (entry['key'] == '_peers') {
            // Диалог «Участники» построен на шаге W3c шаг 1 (peers_card.dart):
            // профиль, ник, отпечаток, устройства и поиск по нику - тот же
            // канон оверлея; остаточки (SAS, каталоги, wormhole) названы с
            // волной внутри карточки, их цели здесь не проводятся (§8).
            addRow(_widgetBlock(entry, PeersCard(facade: widget.facade,
                actionLabel: entry['actionLabel'] as String)));
          } else {
            addRow(_widgetStub(entry));
          }
          break;
        case 'account':
          // Карточка аккаунтов Google и OAuth построена на шаге W3b шаг 5
          // (account_card.dart): список из poll, OAuth в браузере машины
          // сервера, куки содержимым в запросе - окон входа нет (§2).
          if (entry['key'] == '_google_account') {
            addRow(_widgetBlock(entry, AccountCard(facade: widget.facade)));
          } else {
            addRow(_widgetStub(entry));
          }
          break;
        default:
          // Тип, которого карточка не понимает, не рисуется молча: он
          // назван, и страж зеркала не пропустит расхождение со схемой.
          addRow(_fieldBlock(entry, Text('тип поля не поддерживается '
              'карточкой: ${entry['type']} - названо, не промолчано')));
      }
    }
    flush();
    // Лица (Ф8) - отдельная секция после зеркала: согласие на биометрию и
    // переключатель живут в legal.json, а не в форме настроек (app/legal.py),
    // поэтому поля схемы у неё нет; карточка сама читает состояние и ничего
    // не включает без явного нажатия.
    sections.add(_SettingsSection(
      title: t(context, (AppLocalizations l10n) => l10n.facesTitle,
          kFacesTitle),
      children: <Widget>[FacesCard(facade: widget.facade)],
    ));
    sections.add(_SettingsSection(
      title: t(context,
          (AppLocalizations l10n) => l10n.aboutTitle, 'О программе'),
      children: <Widget>[_aboutRow(context)],
    ));
    return ColoredBox(
      color: _planeColor(context),
      child: SingleChildScrollView(
        padding: EdgeInsets.all(kMetrics.s5),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(kSettingsTitle, style: theme.textTheme.headlineMedium),
            SizedBox(height: kMetrics.s3),
            Text(kSettingsIntro, style: theme.textTheme.bodyMedium),
            SizedBox(height: kMetrics.s4),
            for (int index = 0; index < sections.length; index++) ...<Widget>[
              if (index > 0) SizedBox(height: kMetrics.s4),
              sections[index],
            ],
          ],
        ),
      ),
    );
  }

  /// «О программе» - плоский ряд-переход: hover/pressed заливают строку,
  /// фокус рисует кольцо --focus снаружи, Enter/Space равны нажатию.
  Widget _aboutRow(BuildContext context) {
    return _SettingsAction(
      key: const ValueKey<String>('open-about'),
      icon: Icons.info_outline,
      label: t(context,
          (AppLocalizations l10n) => l10n.aboutOpen, 'О программе и лицензии'),
      trailing: Icons.chevron_right,
      onPressed: _openAbout,
    );
  }
}

/// Секция экрана: выпуклая поверхность кита, внутри - плоские ряды.
/// В контрастном режиме тень выключается, а граница секции остаётся
/// (DESIGN-NEUMORPHISM §5.6).
class _SettingsSection extends StatelessWidget {
  const _SettingsSection({required this.title, required this.children});

  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final EdgeInsetsGeometry padding = EdgeInsets.all(kMetrics.s4);
    final Widget content = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(title, style: theme.textTheme.headlineSmall),
        SizedBox(height: kMetrics.s2),
        ...children,
      ],
    );
    if (!MediaQuery.highContrastOf(context)) {
      return NeumorphicCard(padding: padding, child: content);
    }
    return Container(
      padding: padding,
      decoration: BoxDecoration(
        color: theme.colorScheme.surface,
        borderRadius: BorderRadius.circular(kMetrics.r3),
        border: Border.all(color: theme.colorScheme.outline),
      ),
      child: content,
    );
  }
}

/// Плоский ряд-действие внутри секции: hover --surface-2, pressed --widget,
/// фокус - кольцо --focus, клавиатура Enter/Space, disabled не фокусируется.
class _SettingsAction extends StatefulWidget {
  const _SettingsAction({
    super.key,
    required this.onPressed,
    required this.icon,
    required this.label,
    this.trailing,
  });

  final VoidCallback? onPressed;
  final IconData icon;
  final String label;
  final IconData? trailing;

  @override
  State<_SettingsAction> createState() => _SettingsActionState();
}

class _SettingsActionState extends State<_SettingsAction> {
  bool _focused = false;
  bool _pressed = false;
  bool _hovered = false;

  bool get _enabled => widget.onPressed != null;

  void _setPressed(bool pressed) {
    if (!_enabled || _pressed == pressed) return;
    setState(() => _pressed = pressed);
  }

  void _setHovered(bool hovered) {
    if (!_enabled || _hovered == hovered) return;
    setState(() => _hovered = hovered);
  }

  void _setFocused(bool focused) {
    if (_focused == focused) return;
    setState(() {
      _focused = focused;
      // Фокус ушёл во время нажатия - pressed не залипает.
      if (!focused) _pressed = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final ColorScheme scheme = theme.colorScheme;
    final bool enabled = _enabled;
    final Widget content = AnimatedContainer(
      duration: motionOf(context, MotionName.fast),
      curve: kMetrics.easeProductive,
      padding: EdgeInsets.symmetric(
          horizontal: kMetrics.s3, vertical: kMetrics.s3),
      decoration: BoxDecoration(
        color: _pressed
            ? scheme.surfaceContainerHighest
            : _hovered
                ? scheme.surfaceContainerLow
                : Colors.transparent,
        borderRadius: BorderRadius.circular(kMetrics.r2),
      ),
      child: Row(
        children: <Widget>[
          Icon(widget.icon,
              size: kMetrics.s5,
              color: enabled ? scheme.onSurface : scheme.onSurfaceVariant),
          SizedBox(width: kMetrics.s3),
          Expanded(
            // Подпись переносится, а не обрезается многоточием: на узком
            // окне с крупным текстом (600 px, масштаб 2.0) однострочный
            // ряд терял половину имени перехода.
            child: Text(widget.label,
                style: theme.textTheme.bodyLarge?.copyWith(
                    color:
                        enabled ? scheme.onSurface : scheme.onSurfaceVariant)),
          ),
          if (widget.trailing != null)
            Icon(widget.trailing,
                size: kMetrics.s5, color: scheme.onSurfaceVariant),
        ],
      ),
    );
    return Semantics(
      button: true,
      enabled: enabled,
      child: Focus(
        canRequestFocus: enabled,
        onFocusChange: _setFocused,
        onKeyEvent: (FocusNode node, KeyEvent event) {
          if (!enabled) return KeyEventResult.ignored;
          final LogicalKeyboardKey key = event.logicalKey;
          if (key != LogicalKeyboardKey.enter &&
              key != LogicalKeyboardKey.space) {
            return KeyEventResult.ignored;
          }
          if (event is KeyDownEvent) {
            _setPressed(true);
            widget.onPressed!();
            return KeyEventResult.handled;
          }
          if (event is KeyUpEvent) {
            _setPressed(false);
            return KeyEventResult.handled;
          }
          return KeyEventResult.ignored;
        },
        child: MouseRegion(
          cursor: enabled
              ? SystemMouseCursors.click
              : SystemMouseCursors.basic,
          onEnter: (_) => _setHovered(true),
          onExit: (_) => _setHovered(false),
          child: GestureDetector(
            onTap: widget.onPressed,
            onTapDown: enabled ? (_) => _setPressed(true) : null,
            onTapUp: enabled ? (_) => _setPressed(false) : null,
            onTapCancel: enabled ? () => _setPressed(false) : null,
            child: _settingsFocusRing(context, content,
                focused: enabled && _focused, radius: kMetrics.r2),
          ),
        ),
      ),
    );
  }
}

/// Кольцо фокуса ряда: зазор и граница из [focusRing], тот же ключ, что у
/// кита: тест ищет один вид кольца. Помощник кита приватный, поэтому форма
/// повторена здесь (DESIGN-NEUMORPHISM §5.2: кольцо снаружи, не вместо тени).
Widget _settingsFocusRing(BuildContext context, Widget child,
    {required bool focused, required double radius}) {
  if (!focused) return child;
  final ({Color gap, Color ring, double gapWidth, double ringWidth}) focus =
      focusRing(themeIdOf(context));
  return Container(
    key: const ValueKey<String>(kNeumorphicFocusRingKey),
    padding: EdgeInsets.all(focus.gapWidth),
    decoration: BoxDecoration(
      borderRadius: BorderRadius.circular(radius + focus.gapWidth),
      border: Border.all(color: focus.ring, width: focus.ringWidth),
    ),
    child: child,
  );
}
