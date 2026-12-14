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
import 'dialog_trap.dart' show DialogScaffold, DialogTrap;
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

/// Подписи карточки канона. Вступление говорит о том, что видит человек:
/// изменения уходят на сервер сразу, без технических имён целей и прав
/// (аудит M2: save_setting/server_config - имена кода, не экрана).
const String kSettingsTitle = 'Настройки';
const String kSettingsIntro =
    'Изменения сохраняются сразу на сервере этой машины. Значение пишется '
    'только при изменении; отказ сервера называется его текстом.';

/// Аудит M2: настройки - master-detail. Слева навигация секций, справа одна
/// открытая секция; на узком окне навигация - выпадающий список сверху.
const String kSettingsSearchHint = 'Поиск по настройкам';
const String kSettingsNoMatches = 'Ничего не найдено: измените запрос';
const String kSettingsHintInfo = 'Полный текст подсказки';
const String kSettingsMainGroup = 'Основное';
const String kSettingsAdvancedGroup = 'Дополнительно';

/// Редкие секции: в группе «Дополнительно» они раскрыты, только если уже
/// настроены (значение отличается от дефолта схемы) или несут ошибку записи;
/// иначе группа свёрнута и открывается человеком.
const Set<String> kSettingsAdvancedSections = <String>{
  'Mesh', 'Доступ по HTTPS', 'Расписание', 'Метаданные API', 'Аккаунт Google',
};

/// Синтетические пункты навигации: у них нет полей схемы - карточка лиц
/// (legal.json, app/legal.py) и экран «О программе» живут вне формы.
const String kSettingsFacesSection = 'faces';
const String kSettingsAboutSection = 'about';

/// Подписи навигации, отличающиеся от имени секции схемы (только
/// представление: ключи зеркала не меняются).
const Map<String, String> kSettingsSectionTitles = <String, String>{
  'Аккаунт Google': 'Аккаунты',
  kSettingsFacesSection: 'Лица',
  kSettingsAboutSection: 'О программе',
};

/// Порядок навигации по аудиту M2: обычное - сверху, редкое - под
/// «Дополнительно», вне формы - лица и «О программе». Секция схемы, которой
/// здесь нет, дописывается в конец своей группы, а не пропадает молча.
const List<String> kSettingsNavOrder = <String>[
  'Библиотека', 'Внешний вид', 'Загрузка',
  'Mesh', 'Доступ по HTTPS', 'Расписание', 'Метаданные API', 'Аккаунт Google',
];

/// Порог master-detail: уже - навигация выпадающим списком сверху (аудит M2:
/// узкое окно). 720 - ширина, при которой рельсу навигации хватает места, а
/// форма поля не сжимается в столбик.
const double kSettingsWideWidth = 720;

/// Ширина колонки формы на широком окне: строка поля не растягивается на
/// весь экран (аудит M2).
const double kSettingsFormWidth = 760;

/// Секции зеркала в порядке первого появления (hidden не считаются): список
/// навигации, независимый от порядка полей.
List<String> _schemaSections() {
  final List<String> out = <String>[];
  for (final entry in kSettingsFields) {
    if (entry['hidden'] == true) continue;
    final String section = entry['section'] as String;
    if (section.isEmpty || out.contains(section)) continue;
    out.add(section);
  }
  return out;
}

/// Секции в порядке аудита M2 плюс всё, чего в нём ещё нет (новая секция
/// схемы не пропадает из навигации молча).
List<String> _orderedSchemaSections() {
  final List<String> sections = _schemaSections();
  return <String>[
    for (final String section in kSettingsNavOrder)
      if (sections.contains(section)) section,
    for (final String section in sections)
      if (!kSettingsNavOrder.contains(section)) section,
  ];
}

/// Порядок страниц master-detail: секции навигации, затем лица и «О
/// программе». По нему же раскладываются страницы правой колонки.
List<String> settingsPageOrder() => <String>[
      ..._orderedSchemaSections(),
      kSettingsFacesSection,
      kSettingsAboutSection,
    ];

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

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get settingsSecretNoValueHint => AppI18n.text((l10n) => l10n.uiSettingsSecretNoValueHint, kSecretNoValueHint);
  static String get tabSettings => AppI18n.text((l10n) => l10n.tabSettings, kSettingsTitle);
  static String get settingsSettingsIntro => AppI18n.text((l10n) => l10n.uiSettingsSettingsIntro, kSettingsIntro);
  static String get settingsSettingsSearchHint => AppI18n.text((l10n) => l10n.uiSettingsSettingsSearchHint, kSettingsSearchHint);
  static String get settingsSettingsNoMatches => AppI18n.text((l10n) => l10n.uiSettingsSettingsNoMatches, kSettingsNoMatches);
  static String get settingsSettingsHintInfo => AppI18n.text((l10n) => l10n.uiSettingsSettingsHintInfo, kSettingsHintInfo);
  static String get settingsSettingsMainGroup => AppI18n.text((l10n) => l10n.uiSettingsSettingsMainGroup, kSettingsMainGroup);
  static String get settingsSettingsAdvancedGroup => AppI18n.text((l10n) => l10n.uiSettingsSettingsAdvancedGroup, kSettingsAdvancedGroup);
  static String get dlgAupTitle => AppI18n.text((l10n) => l10n.dlgAupTitle, kLegalAupTitle);
  static String get settingsLegalAupText => AppI18n.text((l10n) => l10n.uiSettingsLegalAupText, kLegalAupText);
  static String get dlgAupCheck => AppI18n.text((l10n) => l10n.dlgAupCheck, kLegalAupCheck);
  static String get settingsLegalAccept => AppI18n.text((l10n) => l10n.uiSettingsLegalAccept, kLegalAccept);
  static String get btnStop => AppI18n.text((l10n) => l10n.btnStop, kLegalDecline);
  static String get settingsMeshConfirmTitle => AppI18n.text((l10n) => l10n.uiSettingsMeshConfirmTitle, kMeshConfirmTitle);
  static String get settingsMeshConfirmText => AppI18n.text((l10n) => l10n.uiSettingsMeshConfirmText, kMeshConfirmText);
  static String get settingsSaveEnterHint => AppI18n.text((l10n) => l10n.uiSettingsSaveEnterHint, kSaveEnterHint);
}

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
/// app/settings_schema.py (81 поле; hidden и transient помечены флагами).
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
    'key': 'col_media', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Колонка «Тип»',
    'hint': 'Тип дорожки строки: видео или аудио.',
    'default': false,
  },
  <String, Object?>{
    'key': 'col_size', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Колонка «Размер»',
    'hint': 'Размер файла строки на диске.',
    'default': false,
  },
  <String, Object?>{
    'key': 'col_views', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Колонка «Просмотры»',
    'hint': 'Видимость колонок списка; лишние можно выключить здесь.',
    'default': false,
  },
  <String, Object?>{
    'key': 'col_likes', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Колонка «Лайки»',
    'hint': 'Счётчик площадки на момент последнего синка.',
    'default': false,
  },
  <String, Object?>{
    'key': 'col_comments', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Колонка «Комменты»',
    'hint': 'Счётчик площадки на момент последнего синка.',
    'default': false,
  },
  <String, Object?>{
    'key': 'col_sync', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Колонка «Синк»',
    'hint': 'Когда данные строки последний раз обновлялись с площадки.',
    'default': false,
  },
  <String, Object?>{
    'key': 'col_tags', 'type': 'bool', 'section': 'Библиотека',
    'label': 'Колонка «Теги»',
    'hint': 'Жанры/теги площадки у строки; локальные пометки — в карточке '
        'видео.',
    'default': false,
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
  <String, Object?>{
    'key': 'subtitle_asr_engine', 'type': 'choice', 'section': 'Субтитры',
    'label': 'Распознавание речи (ASR)',
    'hint': '«Фейковое» работает всегда: конвейер (аудио -> сегменты -> VTT) '
        'проверяется без моделей. faster-whisper - опциональный пакет (MIT), '
        'ставится отдельно; модель - папка CTranslate2 в subtitle-models.',
    'choices': <List<String>>[
      <String>['fake', 'Фейковое (без модели)'],
      <String>['faster-whisper', 'faster-whisper'],
    ],
    'default': 'fake',
  },
  <String, Object?>{
    'key': 'subtitle_mt_engine', 'type': 'choice', 'section': 'Субтитры',
    'label': 'Перевод субтитров',
    'hint': '«Фейковый» работает всегда. OPUS-MT - реальный перевод: веса '
        'CC-BY 4.0 (Helsinki-NLP), нужен CTranslate2 (ставится отдельно); '
        'модель - папка opus-mt-<src>-<tgt> в subtitle-models.',
    'choices': <List<String>>[
      <String>['fake', 'Фейковый (без модели)'], <String>['opus-mt', 'OPUS-MT'],
    ],
    'default': 'fake',
  },
  <String, Object?>{
    'key': 'subtitle_prefer_lang', 'type': 'str', 'section': 'Субтитры',
    'label': 'Язык дорожки для плеера',
    'hint': 'Код языка дорожки, которую плеер показывает по умолчанию '
        '(например ru). Пусто - первая дорожка файла.',
    'default': '',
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

  /// Поиск и выбор секции (master-detail): запрос фильтрует навигацию и поля
  /// открытой секции; null-выбор - ещё не выбран, показывается первая секция.
  final TextEditingController _search = TextEditingController();
  String _query = '';
  String? _selected;
  /// Явное раскрытие группы «Дополнительно»; null - решает состояние
  /// (настроено / ошибка), заданное человеком перекрывает его.
  bool? _advancedOpen;

  @override
  void initState() {
    super.initState();
    _readAccess();
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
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

  /// Секции зеркала в порядке первого появления: hidden-поля не рисуются и
  /// секцию не заводят. Порядок навигации задаёт [kSettingsNavOrder] -
  /// порядок полей зеркала для чтения не меняется.
  /// Видимые поля одной секции в порядке зеркала: повторяющаяся секция
  /// («Загрузка», «Внешний вид») - одна страница, а не две.
  List<Map<String, Object?>> _fieldsOf(String section) => <Map<String, Object?>>[
        for (final entry in kSettingsFields)
          if (entry['hidden'] != true && entry['section'] == section) entry,
      ];

  String _titleOf(String section) =>
      kSettingsSectionTitles[section] ?? section;

  /// Пункт навигации: подпись секции, подпись поля или ключ схемы
  /// (поиск «по подписям и ключам»).
  bool _matches(Map<String, Object?> entry) {
    final String query = _query.toLowerCase();
    final String label = '${entry['label'] ?? ''}'.toLowerCase();
    final String key = '${entry['key'] ?? ''}'.toLowerCase();
    return label.contains(query) || key.contains(query);
  }

  bool _sectionMatches(String section) {
    if (_query.isEmpty) return true;
    if (_titleOf(section).toLowerCase().contains(_query.toLowerCase())) {
      return true;
    }
    if (section == kSettingsFacesSection || section == kSettingsAboutSection) {
      return false;
    }
    return _fieldsOf(section).any(_matches);
  }

  /// Секция уже настроена: значение снимка/правки отличается от дефолта
  /// схемы (секрет - признаком `*_set`, значение бэкенд не отдаёт).
  bool _sectionConfigured(String section) {
    for (final entry in _fieldsOf(section)) {
      final String key = entry['key'] as String;
      if (widget.settings['${key}_set'] == true) return true;
      if (fieldValue(entry, widget.settings, _overrides) != entry['default']) {
        return true;
      }
    }
    return false;
  }

  /// Секция несёт ошибку записи: отказ поля назван и виден в секции.
  bool _sectionHasError(String section) {
    final Set<String> keys = _fieldsOf(section)
        .map((entry) => entry['key'] as String)
        .toSet();
    return _refusals.keys.any(keys.contains);
  }

  bool get _advancedAutoOpen => kSettingsAdvancedSections.any(
      (section) => _sectionConfigured(section) || _sectionHasError(section));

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
          title: _L10n.dlgAupTitle,
          exitName: 'decline',
          showExitIcon: false,
          body: (BuildContext context, DialogTrap trap) => <Widget>[
            Text(_L10n.settingsLegalAupText,
                style: Theme.of(context).textTheme.bodyMedium),
            CheckboxListTile(
              key: const ValueKey<String>('legal-aup-check'),
              value: checked,
              controlAffinity: ListTileControlAffinity.leading,
              contentPadding: EdgeInsets.zero,
              onChanged: (bool? value) =>
                  setDialogState(() => checked = value ?? false),
              title: Text(_L10n.dlgAupCheck),
            ),
          ],
          actions: (BuildContext context, DialogTrap trap) => <Widget>[
            FilledButton(
                focusNode: trap.node('accept'),
                onPressed: checked
                    ? () => Navigator.pop(context, true)
                    : null,
                child: Text(_L10n.settingsLegalAccept)),
            OutlinedButton(focusNode: trap.node('decline'),
                onPressed: () => Navigator.pop(context, false),
                child: Text(_L10n.btnStop)),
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
        title: _L10n.settingsMeshConfirmTitle,
        exitName: 'decline',
        showExitIcon: false,
        body: (BuildContext context, DialogTrap trap) => <Widget>[
          Text(_L10n.settingsMeshConfirmText,
              style: Theme.of(context).textTheme.bodyMedium),
        ],
        actions: (BuildContext context, DialogTrap trap) => <Widget>[
          FilledButton(focusNode: trap.node('accept'),
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Продолжить')),
          OutlinedButton(focusNode: trap.node('decline'),
              onPressed: () => Navigator.pop(context, false),
              child: Text(_L10n.btnStop)),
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

  /// Форма выбора (аудит M2): сегменты - только 2-3 коротких подписи; длинный
  /// набор (тема, семейство шрифта, перекодировка, привязка, права) - выпадающий
  /// список. Порог подписи 16 знаков: короче строка помещается в сегмент даже
  /// на узком окне с крупным текстом.
  static bool _segmentsFit(List<List<String>> pairs) =>
      pairs.length <= 3 && pairs.every((pair) => pair[1].length <= 16);

  Widget _choiceField(Map<String, Object?> entry) {
    final pairs = (entry['choices'] as List).cast<List<String>>();
    final selected = choiceValue(entry, widget.settings, _overrides);
    final key = entry['key'] as String;
    final note = kFlutterAppliedNotes[key];
    final Widget control = _segmentsFit(pairs)
        ? _segmentChoice(entry, pairs, selected)
        : _dropdownChoice(entry, pairs, selected);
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

  /// Короткий набор: сегменты Material (Row кита не переносится, а группа
  /// сегментов - короткие подписи табов, DESIGN-NEUMORPHISM §4.8). Внутри
  /// секции контрол плоский: тень несёт только карточка секции.
  Widget _segmentChoice(Map<String, Object?> entry, List<List<String>> pairs,
      String selected) {
    return SegmentedButton<String>(
      key: ValueKey<String>('segments-${entry['key']}'),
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
  }

  /// Длинный набор: выпадающий список в вдавленной поверхности кита - та же
  /// форма записи (только при изменении), но подпись не растягивает строку.
  Widget _dropdownChoice(Map<String, Object?> entry, List<List<String>> pairs,
      String selected) {
    return NeumorphicSurface(
      depth: NeumorphicDepth.inset,
      radius: BorderRadius.circular(kMetrics.r2),
      padding: EdgeInsets.symmetric(
          horizontal: kMetrics.s3, vertical: kMetrics.s1),
      border: BorderSide(color: Theme.of(context).colorScheme.outline),
      child: DropdownButtonHideUnderline(
        child: DropdownButton<String>(
          key: ValueKey<String>('choice-${entry['key']}'),
          value: selected,
          isExpanded: true,
          isDense: true,
          focusColor: Colors.transparent,
          items: <DropdownMenuItem<String>>[
            for (final pair in pairs)
              DropdownMenuItem<String>(
                value: pair[0],
                child: Text(pair[1],
                    maxLines: 1, overflow: TextOverflow.ellipsis),
              ),
          ],
          onChanged: (String? next) {
            if (next != null && next != selected) _save(entry, next);
          },
        ),
      ),
    );
  }

  Widget _textField(Map<String, Object?> entry, {bool numeric = false}) {
    final key = entry['key'] as String;
    final controller = _editor(entry);
    final secret = entry['secret'] == true;
    final suffix = <Widget>[
      Text(_L10n.settingsSaveEnterHint, style: Theme.of(context).textTheme.bodySmall),
    ];
    if (secret) {
      final set = widget.settings['${key}_set'] == true;
      suffix.insert(0, Text(
        '${_L10n.settingsSecretNoValueHint}: значение сейчас '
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

  /// Хинт одной строкой: полный текст не теряется - его открывает «i»
  /// (аудит M2: длинная подсказка не растягивает каждое поле на экране).
  Widget _hintLine(Map<String, Object?> entry) {
    final Object? hint = entry['hint'];
    if (hint is! String || hint.isEmpty) return const SizedBox.shrink();
    return Row(
      children: <Widget>[
        Expanded(
          child: Text(hint,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: Theme.of(context).textTheme.bodySmall),
        ),
        SizedBox(width: kMetrics.s1),
        _HintInfo(
          key: ValueKey<String>('hint-info-${entry['key']}'),
          label: entry['label'] as String,
          hint: hint,
        ),
      ],
    );
  }

  /// Заголовок построенного transient-виджета: подпись поля из зеркала и
  /// подсказка схемы - тот же канон `renderField` (label + field-hint над
  /// контролем), молча «без имени поле» не рисуется.
  Widget _widgetHeading(Map<String, Object?> entry) {
    final List<Widget> parts = <Widget>[
      Text(entry['label'] as String, style: Theme.of(context).textTheme.titleMedium),
      SizedBox(height: kMetrics.s2),
      _hintLine(entry),
    ];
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
        _hintLine(entry),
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

  /// Один ряд открытой секции: тот же разбор типа поля, что был у полного
  /// списка, - карточки виджетов по ключу, простые контролы по типу.
  Widget _fieldRow(Map<String, Object?> entry) {
    switch (entry['type'] as String) {
      case 'bool':
        return _boolField(entry);
      case 'choice':
        return _choiceField(entry);
      case 'int':
        return _textField(entry, numeric: true);
      case 'str':
        return _textField(entry);
      case 'serve':
        // Карточка доступа по HTTPS построена на шаге W3b шаг 2
        // (serve_card.dart): состояние слушателя, согласие, ключи и код
        // привязки (§5, §7).
        if (entry['key'] == '_serve_access') {
          return _widgetBlock(entry,
              ServeAccessCard(facade: widget.facade, onReload: widget.onReload));
        }
        return _widgetStub(entry);
      case 'storages':
        // Карточка хранилищ построена на шаге W3b шаг 3
        // (storages_card.dart): путь текстом, доступность решает сервер (§8).
        if (entry['key'] == '_storages') {
          return _widgetBlock(entry,
              StoragesCard(facade: widget.facade, onReload: widget.onReload));
        }
        return _widgetStub(entry);
      case 'action':
        // Установка ffmpeg построена на шаге W3b шаг 4 (ffmpeg_card.dart):
        // состояние из poll, качает человек по кнопке (GPL не вшиваем).
        // Метаданные с площадки построены на шаге W3b шаг 6
        // (refresh_card.dart): ход из poll полем refresh, цели под sources.
        if (entry['key'] == '_ffmpeg') {
          return _widgetBlock(entry, FfmpegCard(facade: widget.facade,
              actionLabel: entry['actionLabel'] as String));
        } else if (entry['key'] == '_refresh_meta') {
          return _widgetBlock(entry, RefreshMetaCard(facade: widget.facade,
              actionLabel: entry['actionLabel'] as String));
        } else if (entry['key'] == '_peers') {
          // Диалог «Участники» построен на шаге W3c шаг 1 (peers_card.dart):
          // профиль, ник, отпечаток, устройства и поиск по нику - тот же
          // канон оверлея; остаточки (SAS, каталоги, wormhole) названы с
          // волной внутри карточки, их цели здесь не проводятся (§8).
          return _widgetBlock(entry, PeersCard(facade: widget.facade,
              actionLabel: entry['actionLabel'] as String));
        }
        return _widgetStub(entry);
      case 'account':
        // Карточка аккаунтов Google и OAuth построена на шаге W3b шаг 5
        // (account_card.dart): список из poll, OAuth в браузере машины
        // сервера, куки содержимым в запросе - окон входа нет (§2).
        if (entry['key'] == '_google_account') {
          return _widgetBlock(entry, AccountCard(facade: widget.facade));
        }
        return _widgetStub(entry);
      default:
        // Тип, которого карточка не понимает, не рисуется молча: он
        // назван, и страж зеркала не пропустит расхождение со схемой.
        return _fieldBlock(entry, Text('тип поля не поддерживается '
            'карточкой: ${entry['type']} - названо, не промолчано'));
    }
  }

  /// Значок пункта навигации: узнаваемая секция, остальные - общий.
  static const Map<String, IconData> _sectionIcons = <String, IconData>{
    'Библиотека': Icons.video_library_outlined,
    'Внешний вид': Icons.palette_outlined,
    'Загрузка': Icons.download_outlined,
    'Mesh': Icons.hub_outlined,
    'Доступ по HTTPS': Icons.lock_outline,
    'Расписание': Icons.schedule_outlined,
    'Метаданные API': Icons.api_outlined,
    'Аккаунт Google': Icons.account_circle_outlined,
    kSettingsFacesSection: Icons.face_outlined,
    kSettingsAboutSection: Icons.info_outline,
  };

  IconData _sectionIcon(String section) =>
      _sectionIcons[section] ?? Icons.settings_outlined;

  Widget _navItem(BuildContext context, String section, String? selected) {
    return _SettingsAction(
      key: ValueKey<String>('settings-nav-$section'),
      icon: _sectionIcon(section),
      label: _titleOf(section),
      selected: section == selected,
      onPressed: () => setState(() => _selected = section),
    );
  }

  /// Заголовок группы: не цель, а имя списка (нажимается только
  /// «Дополнительно» - она раскрывается).
  Widget _groupHeader(BuildContext context, String title) {
    final ThemeData theme = Theme.of(context);
    return Padding(
      padding: EdgeInsets.fromLTRB(
          kMetrics.s3, kMetrics.s3, kMetrics.s3, kMetrics.s1),
      child: Semantics(
        header: true,
        child: Text(title,
            style: theme.textTheme.labelSmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
                fontWeight: FontWeight.w700)),
      ),
    );
  }

  Widget _advancedHeader(BuildContext context, {required bool open}) {
    return _SettingsAction(
      key: const ValueKey<String>('settings-advanced'),
      icon: open ? Icons.expand_less : Icons.expand_more,
      label: _L10n.settingsSettingsAdvancedGroup,
      onPressed: () => setState(() {
        if (open) {
          // Свёрнутая группа не оставляет открытой свою секцию: выбор
          // возвращается к первой обычной.
          final String? current = _selected;
          if (current != null &&
              kSettingsAdvancedSections.contains(current)) {
            _selected = null;
          }
        }
        _advancedOpen = !open;
      }),
    );
  }

  Widget _searchField(BuildContext context) {
    return NeumorphicTextField(
      key: const ValueKey<String>('settings-search'),
      controller: _search,
      hint: _L10n.settingsSettingsSearchHint,
      semanticLabel: _L10n.settingsSettingsSearchHint,
      onChanged: (String value) => setState(() => _query = value.trim()),
    );
  }

  /// Левая колонка широкого окна: поиск и навигация секций.
  Widget _navigationPanel(BuildContext context,
      {required List<String> matches,
      required String? selected,
      required bool advancedOpen}) {
    final List<String> ordered = _orderedSchemaSections();
    final List<String> main = <String>[
      for (final String section in ordered)
        if (!kSettingsAdvancedSections.contains(section)) section,
    ];
    final List<String> advanced = <String>[
      for (final String section in ordered)
        if (kSettingsAdvancedSections.contains(section)) section,
    ];
    final List<String> outside = <String>[
      kSettingsFacesSection, kSettingsAboutSection,
    ];
    return Padding(
      padding: EdgeInsets.fromLTRB(
          kMetrics.s5, 0, kMetrics.s3, kMetrics.s5),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          _searchField(context),
          SizedBox(height: kMetrics.s3),
          Expanded(
            child: SingleChildScrollView(
              key: const ValueKey<String>('settings-nav-scroll'),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  if (main.any(matches.contains)) ...<Widget>[
                    _groupHeader(context, _L10n.settingsSettingsMainGroup),
                    for (final String section in main)
                      if (matches.contains(section))
                        _navItem(context, section, selected),
                  ],
                  if (advanced.any(matches.contains)) ...<Widget>[
                    _advancedHeader(context, open: advancedOpen),
                    if (advancedOpen)
                      for (final String section in advanced)
                        if (matches.contains(section))
                          _navItem(context, section, selected),
                  ],
                  SizedBox(height: kMetrics.s3),
                  Divider(color: Theme.of(context).colorScheme.outlineVariant),
                  for (final String section in outside)
                    if (matches.contains(section))
                      _navItem(context, section, selected),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// Узкое окно: навигация - выпадающий список сверху (аудит M2). Группы
  /// остаются именами-разделителями в списке; «Дополнительно» здесь не
  /// сворачивается - сам список и есть свёрнутое состояние навигации.
  Widget _narrowNavigation(BuildContext context,
      {required List<String> matches, required String? selected}) {
    final ThemeData theme = Theme.of(context);
    final List<String> ordered = _orderedSchemaSections();
    final List<DropdownMenuItem<String>> items = <DropdownMenuItem<String>>[];
    bool advancedHeader = false;
    if (_query.isEmpty) {
      items.add(DropdownMenuItem<String>(
        enabled: false,
        value: '__group_main__',
        child: Text(_L10n.settingsSettingsMainGroup),
      ));
    }
    for (final String section in ordered) {
      if (!matches.contains(section)) continue;
      final bool advanced = kSettingsAdvancedSections.contains(section);
      if (advanced && _query.isEmpty && !advancedHeader) {
        items.add(DropdownMenuItem<String>(
          enabled: false,
          value: '__group_advanced__',
          child: Text(_L10n.settingsSettingsAdvancedGroup),
        ));
        advancedHeader = true;
      }
      items.add(DropdownMenuItem<String>(
        value: section,
        child: Text(_titleOf(section),
            maxLines: 1, overflow: TextOverflow.ellipsis),
      ));
    }
    for (final String section in <String>[
      kSettingsFacesSection, kSettingsAboutSection,
    ]) {
      if (!matches.contains(section)) continue;
      items.add(DropdownMenuItem<String>(
        value: section,
        child: Text(_titleOf(section),
            maxLines: 1, overflow: TextOverflow.ellipsis),
      ));
    }
    return Padding(
      padding: EdgeInsets.fromLTRB(
          kMetrics.s5, 0, kMetrics.s5, kMetrics.s2),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          _searchField(context),
          SizedBox(height: kMetrics.s2),
          NeumorphicSurface(
            depth: NeumorphicDepth.inset,
            radius: BorderRadius.circular(kMetrics.r2),
            padding: EdgeInsets.symmetric(horizontal: kMetrics.s3),
            border: BorderSide(color: theme.colorScheme.outline),
            child: DropdownButtonHideUnderline(
              child: DropdownButton<String>(
                key: const ValueKey<String>('settings-section-dropdown'),
                value: selected,
                isExpanded: true,
                isDense: true,
                focusColor: Colors.transparent,
                hint: Text(_L10n.settingsSettingsNoMatches,
                    maxLines: 1, overflow: TextOverflow.ellipsis),
                items: items,
                onChanged: (String? next) {
                  if (next == null) return;
                  setState(() => _selected = next);
                },
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// Одна страница правой колонки: повторяющаяся секция схемы («Загрузка»,
  /// «Внешний вид») - одна страница, поля в порядке зеркала. [header] кладётся
  /// первой строкой прокрутки - на узком окне шапка живёт здесь, чтобы
  /// навигация сверху не спорила с ней за высоту.
  Widget _detailPage(BuildContext context, String? section,
      {Widget? header}) {
    final ThemeData theme = Theme.of(context);
    final Widget card;
    if (section == null) {
      card = _SettingsSection(title: _L10n.tabSettings, children: <Widget>[
        Text(_L10n.settingsSettingsNoMatches, style: theme.textTheme.bodyMedium),
      ]);
    } else if (section == kSettingsFacesSection) {
      card = _SettingsSection(
        title: _titleOf(section),
        children: <Widget>[FacesCard(facade: widget.facade)],
      );
    } else if (section == kSettingsAboutSection) {
      card = _SettingsSection(
        title: _titleOf(section),
        children: <Widget>[_aboutRow(context)],
      );
    } else {
      final List<Widget> rows = <Widget>[];
      final bool titleMatch = _query.isNotEmpty &&
          _titleOf(section).toLowerCase().contains(_query.toLowerCase());
      for (final entry in _fieldsOf(section)) {
        if (_query.isNotEmpty && !titleMatch && !_matches(entry)) continue;
        if (rows.isNotEmpty) {
          rows.add(Divider(
              height: kMetrics.s2, color: theme.colorScheme.outlineVariant));
        }
        rows.add(_fieldRow(entry));
      }
      if (rows.isEmpty) {
        rows.add(Text(_L10n.settingsSettingsNoMatches, style: theme.textTheme.bodyMedium));
      }
      card = _SettingsSection(title: _titleOf(section), children: rows);
    }
    return SingleChildScrollView(
      key: ValueKey<String>('settings-detail-scroll-${section ?? 'none'}'),
      padding: EdgeInsets.fromLTRB(
          kMetrics.s5, 0, kMetrics.s5, kMetrics.s5),
      child: Align(
        alignment: Alignment.topLeft,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: kSettingsFormWidth),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              if (header != null) ...<Widget>[
                header,
                SizedBox(height: kMetrics.s4),
              ],
              card,
            ],
          ),
        ),
      ),
    );
  }

  /// Скрытая страница держит состояние формы, но не участвует в фокусе,
  /// семантике и анимациях: показана ровно одна секция, остальные ждут.
  Widget _stackPage(BuildContext context, String section,
      {required bool visible, Widget? header}) {
    return Visibility(
      visible: visible,
      // Размер и состояние сохранены: переключение секций не теряет
      // введённое и не пересоздаёт карточки (как было до master-detail,
      // когда все секции жили на одной странице).
      maintainState: true,
      maintainAnimation: true,
      maintainSize: true,
      child: TickerMode(
        enabled: visible,
        child: KeyedSubtree(
          key: ValueKey<String>('settings-page-$section'),
          child: _detailPage(context, section, header: visible ? header : null),
        ),
      ),
    );
  }

  /// Правая колонка: одна открытая секция из [settingsPageOrder]. Скрытые
  /// страницы остаются в дереве (состояние полей и карточек не теряется при
  /// переключении), но не видны, не фокусируются и не читаются AT.
  Widget _detailStack(BuildContext context, String? selected,
      {Widget? header}) {
    final List<String> pages = settingsPageOrder();
    final int index = selected == null ? -1 : pages.indexOf(selected);
    return Stack(
      key: const ValueKey<String>('settings-detail-stack'),
      fit: StackFit.expand,
      children: <Widget>[
        if (selected == null) _detailPage(context, null, header: header),
        for (int i = 0; i < pages.length; i++)
          _stackPage(context, pages[i],
              visible: i == index, header: header),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final List<String> navigation = settingsPageOrder();
    final List<String> matches = <String>[
      for (final String section in navigation)
        if (_sectionMatches(section)) section,
    ];
    // Выбранная секция отфильтрована запросом - открывается первая пара;
    // очистка запроса возвращает прежний выбор.
    final String? selected = _selected != null && matches.contains(_selected)
        ? _selected
        : (matches.isEmpty ? null : matches.first);
    final bool hasError = kSettingsAdvancedSections.any(_sectionHasError);
    final bool advancedSelected =
        selected != null && kSettingsAdvancedSections.contains(selected);
    // Поиск, попавший в редкую секцию, раскрывает группу: иначе найденный
    // пункт остался бы спрятанным под свёрнутым заголовком.
    final bool advancedFound = _query.isNotEmpty &&
        kSettingsAdvancedSections.any(matches.contains);
    final bool advancedOpen = advancedSelected ||
        hasError ||
        advancedFound ||
        (_advancedOpen ?? _advancedAutoOpen);
    return ColoredBox(
      color: _planeColor(context),
      child: LayoutBuilder(
        builder: (BuildContext context, BoxConstraints constraints) {
          final bool wide = constraints.maxWidth >= kSettingsWideWidth;
          final double navWidth =
              (constraints.maxWidth * 0.3).clamp(220.0, 320.0).toDouble();
          final Widget header = Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(_L10n.tabSettings, style: theme.textTheme.headlineMedium),
              SizedBox(height: kMetrics.s2),
              Text(_L10n.settingsSettingsIntro, style: theme.textTheme.bodyMedium),
            ],
          );
          if (wide) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Padding(
                  padding: EdgeInsets.fromLTRB(
                      kMetrics.s5, kMetrics.s5, kMetrics.s5, kMetrics.s3),
                  child: header,
                ),
                Expanded(
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: <Widget>[
                      SizedBox(
                        width: navWidth,
                        child: _navigationPanel(context,
                            matches: matches,
                            selected: selected,
                            advancedOpen: advancedOpen),
                      ),
                      Expanded(child: _detailStack(context, selected)),
                    ],
                  ),
                ),
              ],
            );
          }
          // Узкое окно: список сверху, шапка - первой строкой прокрутки
          // секции: на 600x500 с масштабом 2.0 шапка и навигация вместе уже
          // не влезали в высоту.
          return Column(
            children: <Widget>[
              _narrowNavigation(context, matches: matches, selected: selected),
              Expanded(
                child: _detailStack(context, selected, header: header),
              ),
            ],
          );
        },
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
/// selected - выбранный пункт навигации: заливка и семантика selected, не
/// только тон (аудит M2: master-detail).
class _SettingsAction extends StatefulWidget {
  const _SettingsAction({
    super.key,
    required this.onPressed,
    this.icon,
    required this.label,
    this.trailing,
    this.selected = false,
  });

  final VoidCallback? onPressed;
  final IconData? icon;
  final String label;
  final IconData? trailing;
  final bool selected;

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
        color: widget.selected
            ? scheme.surfaceContainerHighest
            : _pressed
                ? scheme.surfaceContainerHighest
                : _hovered
                    ? scheme.surfaceContainerLow
                    : Colors.transparent,
        borderRadius: BorderRadius.circular(kMetrics.r2),
      ),
      child: Row(
        children: <Widget>[
          if (widget.icon != null) ...<Widget>[
            Icon(widget.icon,
                size: kMetrics.s5,
                color: enabled ? scheme.onSurface : scheme.onSurfaceVariant),
            SizedBox(width: kMetrics.s3),
          ],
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
      selected: widget.selected ? true : null,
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

/// «i» хинта: полный текст подсказки открывается диалогом (аудит M2: хинт -
/// одна строка, полный текст по «i»). Цель kMetrics.targetMin, фокус - то же
/// кольцо, Enter/Space равны нажатию; имя у иконки обязательно.
class _HintInfo extends StatefulWidget {
  const _HintInfo({super.key, required this.label, required this.hint});

  final String label;
  final String hint;

  @override
  State<_HintInfo> createState() => _HintInfoState();
}

class _HintInfoState extends State<_HintInfo> {
  bool _focused = false;

  Future<void> _open() async {
    await showDialog<void>(
      context: context,
      builder: (BuildContext dialogContext) => DialogScaffold(
        title: widget.label,
        exitName: 'close',
        body: (BuildContext context, DialogTrap trap) => <Widget>[
          Text(widget.hint, style: Theme.of(context).textTheme.bodyMedium),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final ColorScheme scheme = Theme.of(context).colorScheme;
    return Semantics(
      button: true,
      label: _L10n.settingsSettingsHintInfo,
      child: Tooltip(
        message: _L10n.settingsSettingsHintInfo,
        excludeFromSemantics: true,
        child: Focus(
          canRequestFocus: true,
          onFocusChange: (bool focused) => setState(() => _focused = focused),
          onKeyEvent: (FocusNode node, KeyEvent event) {
            if (event is! KeyDownEvent) return KeyEventResult.ignored;
            final LogicalKeyboardKey key = event.logicalKey;
            if (key != LogicalKeyboardKey.enter &&
                key != LogicalKeyboardKey.space) {
              return KeyEventResult.ignored;
            }
            _open();
            return KeyEventResult.handled;
          },
          child: MouseRegion(
            cursor: SystemMouseCursors.click,
            child: GestureDetector(
              onTap: _open,
              child: _settingsFocusRing(
                context,
                SizedBox(
                  width: kMetrics.targetMin,
                  height: kMetrics.targetMin,
                  child: Icon(Icons.info_outline,
                      size: kMetrics.s4, color: scheme.onSurfaceVariant),
                ),
                focused: _focused,
                radius: kMetrics.rFull,
              ),
            ),
          ),
        ),
      ),
    );
  }
}
