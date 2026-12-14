/// Карточка видео (W2, шаг 3): диалог поверх цели `get_video`.

/// Канон карточки - `openDetail` в ui_src/app.js:3571-3716: порядок подписей
/// kv, форма значений и действия по статусу. Данные читает та же цель фасада
/// (`app/gui.py: get_video` -> `app/repo.py: video_detail`), проводка та же
/// (`Facade.call`). tools/check_flutter_mirror.py сверяет список подписей,
/// списки статусов, права действий против `app/http/scopes.py` и путь
/// `/watch/<id>` против ui_src/app.js и app/http/server.py - расхождение
/// называется текстом, а не молчит.
///
/// Диалог строится по APG Dialog (Modal) и docs/DESIGN-UI.md §3.8:
///   * имя - `Semantics(label:)` контейнера (эквивалент `aria-labelledby`
///     в разметке браузера: узел имени в Flutter нет, имя кладётся на контейнер);
///   * `aria-modal` - барьер маршрута: `DialogRoute` с `barrierDismissible`,
///     затемнение --veil из реестра тем (theme.dart: veilColor);
///   * ловушка Tab - граница focus-scope маршрута: `traversalEdgeBehavior:
///     TraversalEdgeBehavior.closedLoop` (в этом SDK публичного `FocusTrap`
///     нет - `focus_trap.dart` не экспортируется, найдено чтением
///     packages/flutter/lib/widgets.dart), поэтому обход замыкается внутри
///     карточки и не уходит в затемнённый список;
///   * вход - дефолт не-разрушительный: фокус получает выход (`ui_src/app.js:
///     dialogEnter` ставит `[id$="-decline"]/[id$="-later"]`, иначе `-close`);
///     у карточки отказа нет, выход - крестик, это названо расхождением;
///   * Escape - закрывает карточку (в браузере `dialogExit` по Escape, здесь
///     `Focus.onKeyEvent` на границе содержимого: публичного обработчика
///     Escape в маршрутах этого SDK нет);
///   * возврат фокуса на инициатора - вызывающий код после `await showDialog`
///     просит фокус на узле строки (`ui_src/app.js: dialogLeave`), и узел
///     обязан быть ещё attached (строка могла исчезнуть из окна прокрутки).
///
/// Что здесь НЕ построено и названо причиной (не пустой экран и не молчание):
///   * точная раскладка kv `170px + 1fr` и фиксированная ширина карточки
///     720px канона - форма названа расхождением: здесь доля 1:3 и ширина
///     маршрута минус insetPadding (числа вне токен-шкалы не переносятся);
///   * AT-активация (`Semantics(onTap:)`) в flutter_test не симулируется -
///     это названо в тесте, а не выдано за проверку.
///
/// Стек диалогов: карточка - маршрут, подтверждение отзыва ложится поверх
/// вторым маршрутом (канон legalDialog над detail-overlay, app.js:4825-4831),
/// Escape закрывает верхний и возвращает к карточке; библиотека ведёт счётчик
/// открытых карточек, а не флаг «одна за раз».
///
/// Нативные цели окна (W6) построены в native.dart: «Открыть папку» работает
/// с локальным файлом напрямую, без сервера
/// (`app/http/scopes.py: NATIVE` держит open_folder/open_file/open_url ради
/// честного 403 устаревшим клиентам). «Открыть» ведёт во встроенный плеер
/// Choreia: карточка закрывается с итогом [VideoCardOutcome.play], а маршрут
/// плеера открывает вызвавший экран - route не вкладывается в диалог.
library;

import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'i18n.dart';
import 'player.dart';
import 'theme.dart';
import 'thumb_decode.dart';

/// Итог карточки: «Открыть» просит экран встроенного плеера.
///
/// Плеер открывает вызвавший экран (`library_view.dart`) после закрытия
/// карточки: маршрут не вкладывается в диалог, а карточка остаётся только
/// диалогом данных.
enum VideoCardOutcome { play }

/// Подписи kv карточки - тот же порядок, что `add(...)` в `openDetail`
/// (ui_src/app.js:3571-3656). Сверка ведёт tools/check_flutter_mirror.py:
/// список обязан совпасть с порядком JS за вычетом подписей из
/// `kCardFieldsNotBuilt` (они названы волной).
const List<String> kCardLabels = <String>[
  'Статус',
  'Тип',
  'Ключ',
  'Канал',
  'Опубликовано',
  'Длительность',
  'Просмотров',
  'Лайков',
  'Комментариев',
  'Синк данных',
  'Mesh',
  'Провенанс mesh',
  'Длительность файла',
  'Метки файла',
  'Битрейт',
  'Частота',
  'Каналы',
  'Кодекс',
  'Исполнитель',
  'Альбом',
  'Жанр',
  'Дата релиза',
  'Номер трека',
  'Тег читан из',
  'Обложка',
  'Происхождение',
  'URL',
  'Первый раз замечено',
  'Скачано',
  'Обновлено',
  'Плейлисты',
  'Файлы',
];

/// Подписи канона, которые Flutter не рисует: остатков нет - все поля
/// `openDetail` построены. Пустая карта названа, а не спрятана: страж
/// различает «нет остатков» и «карта потеряна».
const Map<String, String> kCardFieldsNotBuilt = <String, String>{};

/// Статусы по действиям - те же списки, что `indexOf(data.status)` в
/// `openDetail` (ui_src/app.js:3663-3692). Сверку ведёт mirror-страж.
const List<String> kDownloadStatuses =
    <String>['known', 'failed', 'missing', 'detached'];
const List<String> kQueueStatuses = <String>['queued', 'downloading'];
const List<String> kPlayableStatuses = <String>['downloaded', 'unavailable'];
const List<String> kMeshStatuses = <String>[
  'known', 'failed', 'missing', 'detached', 'unavailable',
];

/// Действия карточки, построенные сейчас: подпись -> право канона и цель
/// фасада (`''` - цель не ходит по HTTP: адрес открывает системный браузер,
/// нативную цель выполняет окно, встроенный плеер ведёт маршрут экрана).
/// Право сверяется с `app/http/scopes.py` стражем: клиент не выдумывает,
/// какое право требует цель, а читает то же, что подписывает браузер
/// (`data-need="queue"`, `data-need="watch"`). «Открыть» называет
/// маршрутное право `watch` канона (байты /media, /subs и /hls страницы
/// плеера, media.py): кнопка закрывает карточку и открывает встроенный плеер,
/// а право на байты подписывает сам плеер до запроса. «Открыть папку» -
/// нативная цель `open_folder`, права ключа у неё нет.
const List<({String label, String scope, String target})> kCardActions =
    <({String label, String scope, String target})>[
  (label: 'Скачать', scope: 'queue', target: 'enqueue'),
  // «К очереди» переключает вкладку, а не шлёт цель: право queue канон
  // подписывает на кнопке (data-need="queue"), проводка - колбэк окна.
  (label: 'К очереди', scope: 'queue', target: ''),
  (label: 'Открыть', scope: 'watch', target: ''),
  (label: 'Открыть папку', scope: '', target: ''),
  // Mesh-цели: запрос файлу, остановка запроса и отзыв негодной копии.
  (label: 'Остановить запрос', scope: 'mesh', target: 'mesh_fetch_stop'),
  (label: 'Запросить у участников', scope: 'mesh', target: 'mesh_fetch_video'),
  (label: 'Файл оказался не тем?', scope: 'mesh', target: 'mesh_reject'),
  (label: 'Открыть на площадке', scope: '', target: ''),
];

/// Действия канона, не построенные: остатков нет - все кнопки ряда
/// построены. Пустая карта названа, а не спрятана.
const Map<String, String> kCardActionsNotBuilt = <String, String>{};

/// Блоки канона, построенные карточкой: имена из ui_src/app.js
/// (`detailThumbHtml` - обложка из get_thumb, `detailMarksHtml` - редактор
/// пометок под правом mark, `raw_json` - разобранные метаданные площадки).
/// Mirror-страж сверяет эту карту с [kCardBlocksNotBuilt]: блок либо
/// построен, либо назван остатком с волной - не оба сразу.
const List<String> kCardBlocksBuilt = <String>[
  'detailThumbHtml', 'detailMarksHtml', 'raw_json',
];

/// Блоки канона, не построенные: пусто - все три блока построены (W6).
/// Вернувшийся остаток обязан назвать волну (§8), иначе страж откажет.
const Map<String, String> kCardBlocksNotBuilt = <String, String>{};

/// Строка хранилищ, когда их нет - тот же текст, что `storageOptionsHtml`
/// (ui_src/app.js:3091). Сверяется стражем с JS.
const String kNoStoragesText = 'нет хранилищ - добавьте в настройках';
/// Метка недоступного носителя в списке хранилищ - тот же текст, что
/// `storageOptionsHtml` (ui_src/app.js:3095).
const String kNoMediaText = ' (нет носителя)';
/// Ответ на «Скачать» - тот же текст, что обработчик `data-detail="download"`
/// (ui_src/app.js:3886).
const String kEnqueuedText = 'В очередь поставлено: ';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get videoCardNoMediaText => AppI18n.text((l10n) => l10n.uiVideoCardNoMediaText, kNoMediaText);
  static String get videoCardEnqueuedText => AppI18n.text((l10n) => l10n.uiVideoCardEnqueuedText, kEnqueuedText);
  static String get videoCardNoStoragesText => AppI18n.text((l10n) => l10n.uiVideoCardNoStoragesText, kNoStoragesText);
}

/// Тип дорожки - та же пара подписей, что `openDetail` (audio -> «аудио»).
String mediaKindLabel(Object? kind) =>
    kind == 'audio' ? 'аудио' : 'видео';

/// Дата выхода: `shortDate` в ui_src/app.js:945 - первые 10 символов iso,
/// пустое значение - «—» (не выдумываем дату).
String shortDateOf(Object? iso) {
  if (iso is! String || iso.isEmpty) return '—';
  return iso.length > 10 ? iso.substring(0, 10) : iso;
}

/// Момент события: `shortTime` в ui_src/app.js:949 - «T» на пробел, первые
/// 16 символов; пустое - «—».
String shortTimeOf(Object? iso) {
  if (iso is! String || iso.isEmpty) return '—';
  final text = iso.replaceFirst('T', ' ');
  return text.length > 16 ? text.substring(0, 16) : text;
}

/// Длительность: `humanDuration` в ui_src/app.js:917 - часы добавляются
/// только когда они есть, минуты пишутся без дополнения, секунды
/// дополняются до двух знаков; дробные секунды округляются до целых (иначе
/// строка выглядела бы «4:14.300000000000011»).
String humanDurationOf(Object? seconds) {
  if (seconds is! num || seconds.isNaN || seconds < 0) return '—';
  final total = seconds.floor();
  final hours = total ~/ 3600;
  final minutes = (total % 3600) ~/ 60;
  final rest = total % 60;
  // Дополнение до двух знаков - та же `pad` из ui_src/app.js:925.
  String pad(int value) => value.toString().padLeft(2, '0');
  return hours > 0
      ? '$hours:${pad(minutes)}:${pad(rest)}'
      : '$minutes:${pad(rest)}';
}

/// Счётчик: `Number(x).toLocaleString("ru-RU")` (ui_src/app.js:3588-3592) -
/// разряды через разделитель. Здесь обычный пробел вместо неразрывного NBSP:
/// названо расхождением (intl не в зависимостях, рантайм ничего не грузит).
String countOf(Object? value) {
  if (value == null) return '';
  final number = value is num ? value.toInt() : int.tryParse(value.toString());
  if (number == null) return value.toString();
  final digits = number.abs().toString();
  final grouped = <String>[];
  for (int start = digits.length; start > 0; start -= 3) {
    grouped.insert(0, digits.substring(start > 3 ? start - 3 : 0, start));
  }
  return '${number < 0 ? '-' : ''}${grouped.join(' ')}';
}

/// Запись `files` из `video_detail` (app/repo.py: SELECT id, kind, path, ...).
String fileLine(Map<String, Object?> file) {
  final kind = file['kind'] is String ? file['kind'] as String : 'файл';
  final path = file['path'] is String ? file['path'] as String : 'путь не назван';
  return '$kind: $path${file['missing'] == true ? ' [пропал]' : ''}';
}

/// Запись плейлиста-источника: `title (убран)` или `title #position`
/// (ui_src/app.js:3651-3653).
String playlistLine(Map<String, Object?> playlist) {
  final title = playlist['title'] is String ? playlist['title'] as String : 'без названия';
  return playlist['removed_at'] != null
      ? '$title (убран)'
      : '$title #${playlist['position'] ?? ''}';
}

/// Метки аудио-файла из `files[].format_json` - тот же путь, что
/// `audioFileInfo` в ui_src/app.js:3750: берётся первый файл kind=video с
/// `media == "audio"`, чужой JSON молча пропускается (не наш случай),
/// ключи читает app/audio.py (`meta["probe"]`, `tags_scheme`, ...).
Map<String, Object?>? audioMetaOf(List<Map<String, Object?>> files) {
  for (final file in files) {
    if (file['kind'] != 'video') continue;
    final raw = file['format_json'];
    if (raw is! String || raw.isEmpty) continue;
    try {
      final meta = jsonDecode(raw);
      if (meta is Map<String, Object?> && meta['media'] == 'audio') return meta;
    } on Object {
      // Чужой формат: не наш случай - молча идём к следующему файлу, как JS.
      continue;
    }
  }
  return null;
}

/// Пара подпись/значение карточки; пустое значение не кладётся - тот же
/// `add(label, value)` из ui_src/app.js:3577 (null/undefined/'' пропускаются).
typedef CardField = ({String label, String value});

/// Mesh-копия строки: файл kind=video с `source: "mesh"` в format_json -
/// тот же `meshFileInfo` канона (ui_src/app.js:3773-3786). Чужой JSON
/// пропускается молча (не наш формат), как в каноне.
typedef MeshFileInfo = ({Map<String, Object?> file, Map<String, Object?> meta});

MeshFileInfo? meshFileInfoOf(List<Map<String, Object?>> files) {
  for (final Map<String, Object?> file in files) {
    if (file['kind'] != 'video') continue;
    final Object? raw = file['format_json'];
    if (raw is! String || raw.isEmpty) continue;
    try {
      final Object? meta = jsonDecode(raw);
      if (meta is Map<String, Object?> && meta['source'] == 'mesh') {
        return (file: file, meta: meta);
      }
    } on Object {
      // Чужой формат: не наш случай - молча идём к следующему файлу, как JS.
      continue;
    }
  }
  return null;
}

/// Подпись происхождения mesh-копии - тот же текст, что openDetail
/// (ui_src/app.js:3640-3649): уровень приёма, подтверждения, синк узла и
/// пометка о репутации носителя.
String meshProvenanceOf(Map<String, Object?> meta) {
  final Object? level = meta['level'];
  String prov = level is String && level.isNotEmpty ? level : 'mesh-копия';
  final Object? consensus = meta['consensus'];
  if (consensus is num && consensus > 0) prov += ', подтверждений $consensus';
  final Object? synced = meta['peer_synced_at'];
  if (synced is String && synced.isNotEmpty) {
    prov += ', синк узла ${shortTimeOf(synced)}';
  }
  final Object? offenses = meta['peer_offenses'];
  if (offenses is num && offenses > 0) {
    prov += ' ⚠ носитель уже приносил несовпадения: $offenses';
  }
  return prov;
}

/// Состояние mesh-запроса ЭТОЙ строки из poll (канон `state.mesh`,
/// app.js:3632-3636): поле показывается только для того же id; '' - нет
/// состояния (не выдумываем «идёт» или «готово»).
String meshStateOf(Map<String, Object?> data, Map<String, Object?>? mesh) {
  if (mesh == null) return '';
  final Object? videoId = mesh['video_id'];
  final Object? id = data['id'];
  if (videoId is! num || id is! num || videoId.toInt() != id.toInt()) return '';
  if (mesh['running'] == true) return 'идёт запрос к участникам…';
  final Object? summary = mesh['summary'];
  return summary is String ? summary : '';
}

/// Байты data-URI обложки: ответ get_thumb (`_thumb_data_uri`,
/// app/gui.py) - base64 после `;base64,`; null - не картинка или битый
/// ответ (заглушка называется, а не молчит). Декод идёт через общий LRU окна
/// (thumb_decode.dart): перестройка строки истории не декодирует снимок
/// заново.
Uint8List? thumbBytesOf(Object? dataUri) => decodeDataUriBytes(dataUri);

/// Поля карточки по канону `openDetail`, в том же порядке.
List<CardField> cardFieldsOf(Map<String, Object?> data,
    {Map<String, Object?>? mesh}) {
  final files = (data['files'] as List?)?.cast<Map<String, Object?>>()
      ?? const <Map<String, Object?>>[];
  final playlists = (data['playlists'] as List?)?.cast<Map<String, Object?>>()
      ?? const <Map<String, Object?>>[];
  final fields = <CardField>[
    (label: 'Статус', value: data['status_label'] is String
        ? data['status_label'] as String
        : (data['status'] is String ? data['status'] as String : '')),
    (label: 'Тип', value: mediaKindLabel(data['media_kind'])),
    (label: 'Ключ', value: data['key'] is String ? data['key'] as String : ''),
    (label: 'Канал', value: data['channel'] is String ? data['channel'] as String : ''),
    (label: 'Опубликовано', value: shortDateOf(data['uploaded_at'])),
    (label: 'Длительность', value: data['duration_s'] == null
        ? '' : humanDurationOf(data['duration_s'])),
    (label: 'Просмотров', value: countOf(data['view_count'])),
    (label: 'Лайков', value: countOf(data['like_count'])),
    (label: 'Комментариев', value: countOf(data['comment_count'])),
    (label: 'Синк данных', value: _timeOrNull(data['synced_at'])),
  ];
  // Mesh: состояние запроса этой строки и провенанс mesh-копии - тот же
  // порядок, что openDetail (app.js:3632-3649).
  final String meshState = meshStateOf(data, mesh);
  if (meshState.isNotEmpty) fields.add((label: 'Mesh', value: meshState));
  final MeshFileInfo? meshInfo = meshFileInfoOf(files);
  if (meshInfo != null) {
    fields.add(
        (label: 'Провенанс mesh', value: meshProvenanceOf(meshInfo.meta)));
  }
  final audio = audioMetaOf(files);
  if (audio != null) {
    fields.add((label: 'Длительность файла',
        value: audio['duration_s'] == null
            ? 'не получена' : humanDurationOf(audio['duration_s'])));
    if (audio['probe'] != 'ffprobe') {
      fields.add((label: 'Метки файла',
          value: audio['probe_note'] is String
              ? audio['probe_note'] as String : 'не получены'));
    } else {
      final bitrate = audio['bitrate_bps'];
      if (bitrate is num && bitrate > 0) {
        fields.add((label: 'Битрейт', value: '${(bitrate / 1000).round()} кбит/с'));
      }
      final rate = audio['sample_rate_hz'];
      if (rate is num && rate > 0) {
        // Та же форма, что ui_src/app.js:3628: Гц -> кГц с одним знаком.
        fields.add((label: 'Частота',
            value: '${((rate / 100).round() / 10).toStringAsFixed(1)} кГц'));
      }
      if (audio['channels'] != null) {
        fields.add((label: 'Каналы', value: '${audio['channels']}'));
      }
      if (audio['codec'] is String) {
        fields.add((label: 'Кодекс', value: audio['codec'] as String));
      }
    }
    for (final entry in <String>[
      'artist', 'album', 'genre', 'date', 'track', 'tags_scheme',
    ]) {
      final value = audio[entry];
      if (value == null) continue;
      fields.add((label: _audioLabel(entry), value: '$value'));
    }
    final cover = files.firstWhere(
        (file) => file['kind'] == 'thumbnail' && file['missing'] != true,
        orElse: () => <String, Object?>{});
    fields.add((label: 'Обложка', value: cover.isEmpty
        ? 'не получена (в теге файла её нет)' : 'из тега файла'));
  }
  fields.add((label: 'Происхождение',
      value: data['origin'] is String ? data['origin'] as String : ''));
  fields.add((label: 'URL',
      value: data['webpage_url'] is String ? data['webpage_url'] as String : ''));
  fields.add((label: 'Первый раз замечено', value: _timeOrNull(data['first_seen_at'])));
  fields.add((label: 'Скачано', value: _timeOrNull(data['downloaded_at'])));
  fields.add((label: 'Обновлено', value: _timeOrNull(data['updated_at'])));
  fields.add((label: 'Плейлисты',
      value: playlists.map(playlistLine).join(', ')));
  fields.add((label: 'Файлы', value: files.map(fileLine).join('\n')));
  return fields.where((field) => field.value.isNotEmpty).toList();
}

/// Подпись поля аудио-файла - те же имена, что `add(...)` в JS (порядок
/// artist/album/genre/date/track/tags_scheme тот же).
String _audioLabel(String key) {
  switch (key) {
    case 'artist':
      return 'Исполнитель';
    case 'album':
      return 'Альбом';
    case 'genre':
      return 'Жанр';
    case 'date':
      return 'Дата релиза';
    case 'track':
      return 'Номер трека';
    default:
      return 'Тег читан из';
  }
}

/// Момент события для kv: пустое значение не кладётся (пустая строка `add`
/// пропускает, «—» кладётся только когда дата есть).
String _timeOrNull(Object? iso) =>
    iso == null ? '' : shortTimeOf(iso);

/// Путь первой целой локальной дорожки - тот же фильтр, что `openDetail`
/// (ui_src/app.js:3677: kind=video и не пропал) и `_video_file` прежнего
/// окна (app/gui.py: первая целая дорожка из files). null - открывать
/// нечего, и это называется, а не молчит.
String? localVideoPath(Map<String, Object?> data) {
  final files = (data['files'] as List?)?.cast<Map<String, Object?>>()
      ?? const <Map<String, Object?>>[];
  for (final file in files) {
    if (file['kind'] != 'video' || file['missing'] == true) continue;
    final path = file['path'];
    if (path is String && path.isNotEmpty) return path;
  }
  return null;
}

/// Есть ли локальная дорожка, которую можно смотреть - тот же фильтр, что
/// `openDetail` (ui_src/app.js:3677): kind=video и не пропал.
bool localVideoFile(Map<String, Object?> data) => localVideoPath(data) != null;

/// Хранилище включено: сервер отдаёт колонку SQLite числом 1/0, а снимок
/// настроек - bool. Канон `activeStorages` (ui_src/app.js:3070) читает
/// истинность значения, поэтому принимаются обе формы: `true`/1 включают,
/// `false`/0 выключают. Одна форма молча теряла бы хранилище.
bool storageEnabled(Object? value) =>
    value == true || (value is num && value != 0);

/// Хранилища из `storages_list` (app/gui.py: storages_list): активные и
/// включённые - тот же `activeStorages` (ui_src/app.js:3070).
List<Map<String, Object?>> activeStorages(Map<String, Object?> res) {
  final storages = (res['storages'] as List?)?.cast<Map<String, Object?>>()
      ?? const <Map<String, Object?>>[];
  return storages
      .where((storage) =>
          storage['status'] == 'active' && storageEnabled(storage['enabled']))
      .toList();
}

/// Выбранное хранилище: default из ответа, иначе первое активное - тот же
/// `defaultStorageId` (ui_src/app.js:3076).
String defaultStorageId(Map<String, Object?> res, List<Map<String, Object?>> active) {
  final chosen = res['default_storage_id'];
  if (chosen is String && active.any((storage) => storage['id'] == chosen)) {
    return chosen;
  }
  return active.isEmpty ? '' : '${active.first['id']}';
}

/// Подпись хранилища в селекте - `storageOptionsHtml` (ui_src/app.js:3095).
String storageLabel(Map<String, Object?> storage) {
  final label = storage['label'] is String ? storage['label'] as String : 'без названия';
  return storage['available'] == true ? label : '$label${_L10n.videoCardNoMediaText}';
}

/// Диалог истории обложек/аватаров: `get_avatar_history {kind, id}` под
/// правом `read`. Запрос уходит только при открытии диалога (конструктор -
/// по нажатию, не в карточке). Ответ - `{ok: true, items}` (новые первыми,
/// не больше 20) либо `{ok: false, reason}`; отказ транспорта тоже назван
/// причиной. Пустая история не рисует пустой экран: подпись говорит, что
/// снимков нет.
class AvatarHistoryDialog extends StatefulWidget {
  const AvatarHistoryDialog({
    super.key,
    required this.facade,
    required this.access,
    required this.kind,
    required this.id,
  });

  final Facade facade;
  final Access access;

  /// [kAvatarHistoryVideo] или [kAvatarHistoryChannel].
  final String kind;
  final int id;

  @override
  State<AvatarHistoryDialog> createState() => _AvatarHistoryDialogState();
}

class _AvatarHistoryDialogState extends State<AvatarHistoryDialog> {
  bool _loading = true;
  String? _error;
  List<Map<String, Object?>> _items = const <Map<String, Object?>>[];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    if (!widget.access.has('read')) {
      // До первого кадра: setState не нужен, поля читает первый build.
      _loading = false;
      _error = widget.access.denial('read');
      return;
    }
    try {
      final Map<String, Object?> res =
          await widget.facade.getAvatarHistory(widget.kind, widget.id);
      if (!mounted) return;
      final Object? reason = res['reason'];
      final Object? raw = res['items'];
      final List<Map<String, Object?>>? items = raw is List
          ? raw
              .whereType<Map>()
              .map((Map item) => Map<String, Object?>.from(item))
              .toList(growable: false)
          : null;
      setState(() {
        _loading = false;
        if (res['ok'] != true) {
          _error = reason is String && reason.isNotEmpty
              ? reason
              : t(context, (l10n) => l10n.detailAvatarHistoryNoReason,
                  'ответ без причины');
        } else if (items == null) {
          _error = t(context, (l10n) => l10n.detailAvatarHistoryBadItems,
              'ответ без списка снимков');
        } else {
          _items = items;
          _error = null;
        }
      });
    } on ApiFailure catch (failure) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = failure.reason;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = '$error';
      });
    }
  }

  String _title(BuildContext context) {
    final String base = widget.kind == kAvatarHistoryChannel
        ? t(context, (l10n) => l10n.detailAvatarHistoryChannel,
            'История аватара')
        : t(context, (l10n) => l10n.detailAvatarHistory, 'История обложек');
    return _items.isEmpty ? base : '$base (${_items.length})';
  }

  Widget _body(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    if (_loading) {
      return Text(
          t(context, (l10n) => l10n.detailAvatarHistoryLoading,
              'История загружается…'),
          style: theme.textTheme.bodySmall);
    }
    if (_error != null) {
      final String prefix = t(context,
          (l10n) => l10n.detailAvatarHistoryRefused, 'История не прочитана');
      return Text('$prefix: $_error',
          style: theme.textTheme.bodySmall
              ?.copyWith(color: theme.colorScheme.error));
    }
    if (_items.isEmpty) {
      return Text(
          t(context, (l10n) => l10n.detailAvatarHistoryEmpty,
              'История пуста: сохранённых снимков нет'),
          style: theme.textTheme.bodySmall);
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        for (int index = 0; index < _items.length; index++)
          _historyRow(context, _items[index], current: index == 0),
      ],
    );
  }

  /// Снимок истории: картинка data-URI, дата захвата и источник. Новый
  /// снимок - текущая обложка, остальные - прошлые.
  Widget _historyRow(BuildContext context, Map<String, Object?> entry,
      {required bool current}) {
    final ThemeData theme = Theme.of(context);
    final Uint8List? bytes = thumbBytesOf(entry['data']);
    final String source =
        entry['source_url'] is String ? entry['source_url'] as String : '';
    // Снимок истории не декодирует полный кадр в ячейку 48 px: размер ячейки в
    // физических пикселях (логический размер × dpr), число не хардкодится.
    final int px =
        (kMetrics.s6 * 2 * MediaQuery.devicePixelRatioOf(context)).round();
    return Padding(
      padding: EdgeInsets.only(bottom: kMetrics.s3),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          SizedBox(
            width: kMetrics.s6 * 2,
            height: kMetrics.s6 * 2,
            child: bytes == null
                ? Text(
                    t(context,
                        (l10n) => l10n.detailAvatarHistoryImageBroken,
                        'снимок не разобран'),
                    style: theme.textTheme.bodySmall)
                : Image.memory(bytes,
                    fit: BoxFit.cover,
                    gaplessPlayback: true,
                    cacheWidth: px,
                    cacheHeight: px),
          ),
          SizedBox(width: kMetrics.s3),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                    current
                        ? t(context,
                            (l10n) => l10n.detailAvatarHistoryCurrent,
                            'текущая обложка')
                        : t(context, (l10n) => l10n.detailAvatarHistoryPast,
                            'прошлая обложка'),
                    style: theme.textTheme.titleSmall),
                Text(
                    '${t(context, (l10n) => l10n.detailAvatarHistoryCaptured, 'захвачено')}: '
                    '${shortTimeOf(entry['captured_at'])}',
                    style: theme.textTheme.bodySmall),
                if (source.isNotEmpty)
                  Text(
                      '${t(context, (l10n) => l10n.detailAvatarHistorySource, 'источник')}: '
                      '$source',
                      style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis),
              ],
            ),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return DialogScaffold(
      title: _title(context),
      exitName: 'exit',
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        _body(context),
      ],
    );
  }
}

/// Карточка видео: поля из `get_video`, действия по статусу, диалог §3.8.
class VideoCardDialog extends StatefulWidget {
  const VideoCardDialog({
    super.key,
    required this.facade,
    required this.videoId,
    required this.access,
    required this.opener,
    this.mesh,
    this.meshEnabled = false,
    this.onOpenQueue,
    this.onChanged,
  });

  final Facade facade;
  final int videoId;

  /// Права ключа (GET /whoami): цель подписывается до запроса, отсутствие
  /// права называется текстом.
  final Access access;

  /// Системный браузер для страницы плеера и адреса площадки.
  final UrlOpener opener;

  /// Снимок mesh из poll (app/api/core.py: poll -> mesh): состояние запроса
  /// строки и кнопка «Остановить/Запросить». `null` - состояния нет, поле
  /// Mesh не выдумывается.
  final Map<String, Object?>? mesh;

  /// Участие в mesh включено настройкой (`mesh_enabled`): без него кнопки
  /// запроса канон не рисует (app.js:3728).
  final bool meshEnabled;

  /// Переход на вкладку очереди (канон `switchTab("queue")`): вкладки живут
  /// выше карточки, поэтому действие передаётся колбэком.
  final VoidCallback? onOpenQueue;

  /// Строка изменилась (пометки, отзыв mesh-копии): библиотека за карточкой
  /// перечитывает загруженные страницы (канон renderGrid после сводки).
  final VoidCallback? onChanged;

  @override
  State<VideoCardDialog> createState() => VideoCardDialogState();
}

class VideoCardDialogState extends State<VideoCardDialog> {
  Map<String, Object?>? _data;
  bool _loading = true;
  String? _error;
  String? _notice;
  List<Map<String, Object?>> _storages = const <Map<String, Object?>>[];
  String _storageId = '';

  // Блоки канона поверх kv: обложка (get_thumb), пометки и raw_json.
  Uint8List? _thumbBytes;
  String? _thumbNote;
  bool _thumbWaiting = false;

  // Пометки строки: значения из get_video и правки человека до «Сохранить».
  int _rating = 0;
  bool _ratingTouched = false;
  bool _watched = false;
  bool _watchedTouched = false;
  final TextEditingController _tags = TextEditingController();
  final TextEditingController _notes = TextEditingController();

  // Снимок mesh из poll: после запроса/остановки перечитывается, чтобы
  // кнопка и поле Mesh говорили состояние сервера, а не память клиента.
  Map<String, Object?>? _mesh;

  // Узлы фокуса контролов карточки: вход - на выход (§3.8), обход - внутри
  // маршрута (closedLoop), возврат - на инициатора (делает вызывающий код).
  final FocusNode _exitNode = FocusNode();
  final FocusNode _historyNode = FocusNode();
  final FocusNode _storageNode = FocusNode();
  final FocusNode _downloadNode = FocusNode();
  final FocusNode _queueNode = FocusNode();
  final FocusNode _playNode = FocusNode();
  final FocusNode _folderNode = FocusNode();
  final FocusNode _meshRequestNode = FocusNode();
  final FocusNode _meshStopNode = FocusNode();
  final FocusNode _rejectNode = FocusNode();
  final FocusNode _sourceNode = FocusNode();
  final FocusNode _watchedNode = FocusNode();
  final FocusNode _tagsNode = FocusNode();
  final FocusNode _notesNode = FocusNode();
  final FocusNode _saveMarksNode = FocusNode();
  final List<FocusNode> _ratingNodes =
      List<FocusNode>.generate(5, (_) => FocusNode());

  /// Узлы, которые реально смонтированы в текущем состоянии карточки, в
  /// порядке обхода (DOM-порядок канона): выход, ряд действий, редактор
  /// пометок.
  List<FocusNode> focusOrder() {
    final order = <FocusNode>[_exitNode];
    order.add(_historyNode);
    if (_downloadVisible) order.add(_storageNode);
    if (_downloadVisible) order.add(_downloadNode);
    if (_queueVisible) order.add(_queueNode);
    if (_playVisible) order.add(_playNode);
    if (_playVisible) order.add(_folderNode);
    if (_meshActionVisible) {
      order.add(_meshRunning ? _meshStopNode : _meshRequestNode);
    }
    if (_rejectVisible) order.add(_rejectNode);
    if (_sourceVisible) order.add(_sourceNode);
    order.addAll(_ratingNodes);
    order.add(_watchedNode);
    order.add(_tagsNode);
    order.add(_notesNode);
    order.add(_saveMarksNode);
    return order;
  }

  @visibleForTesting
  String? get noticeForTest => _notice;

  bool get _downloadVisible {
    final status = _data?['status'];
    return status is String && kDownloadStatuses.contains(status);
  }

  bool get _queueVisible {
    final status = _data?['status'];
    return status is String && kQueueStatuses.contains(status);
  }

  bool get _playVisible {
    final status = _data?['status'];
    return status is String && kPlayableStatuses.contains(status)
        && localVideoFile(_data!);
  }

  bool get _sourceVisible {
    final Object? url = _data?['webpage_url'];
    return url is String && url.isNotEmpty;
  }

  /// Идёт ли mesh-запрос (канон `state.mesh.running`, app.js:3731): от него
  /// зависит подпись кнопки «Остановить»/«Запросить».
  bool get _meshRunning => _mesh?['running'] == true;

  bool get _meshActionVisible {
    final status = _data?['status'];
    return widget.meshEnabled &&
        status is String &&
        kMeshStatuses.contains(status);
  }

  MeshFileInfo? get _meshInfo {
    final files = (_data?['files'] as List?)
            ?.cast<Map<String, Object?>>() ??
        const <Map<String, Object?>>[];
    return meshFileInfoOf(files);
  }

  bool get _rejectVisible {
    final MeshFileInfo? info = _meshInfo;
    return _data?['status'] == 'downloaded' &&
        info != null &&
        info.file['missing'] != true;
  }

  /// Запись состояния после await: карточку могли закрыть, пока шёл ответ, -
  /// setState на снятом состоянии бросает. Все await-ветки идут через него.
  void _apply(VoidCallback change) {
    if (!mounted) return;
    setState(change);
  }

  /// Состояние фокуса выхода: кладётся в семантику явно (кнопка Material не
  /// аннотирует `focused` на узле с нашей подписью - найдено фактом прогона),
  /// чтобы AT объявил, что вход диалога - не-разрушительный выход (§3.8).
  bool _exitFocused = false;

  /// Состояние Shift для обратного обхода: у `KeyEvent` в этом SDK нет
  /// `isShiftPressed`/`modifiers` (найдено flutter analyze), поэтому
  /// модификатор ведётся локально по down/up событийам контрольных клавиш.
  bool _shiftDown = false;

  /// Ловушка Tab (§3.8, APG Dialog (Modal)): обход замыкается внутри
  /// карточки. Граница focus-scope маршрута с `closedLoop` в этом SDK
  /// фокус не возвращает: после последнего контрола primaryFocus становится
  /// null (найдено фактом прогона теста), поэтому порядок ведётся явно по
  /// списку `focusOrder()`. Если фокус ушёл в открытое меню селекта (его
  /// узла нет в списке), событие отдаётся framework: меню листается само.
  KeyEventResult _handleDialogKey(FocusNode node, KeyEvent event) {
    final key = event.logicalKey;
    if (key == LogicalKeyboardKey.shiftLeft || key == LogicalKeyboardKey.shiftRight) {
      _shiftDown = event is KeyDownEvent;
      return KeyEventResult.ignored;
    }
    if (event is! KeyDownEvent) return KeyEventResult.ignored;
    if (key == LogicalKeyboardKey.escape) {
      _close();
      return KeyEventResult.handled;
    }
    if (key != LogicalKeyboardKey.tab) return KeyEventResult.ignored;
    final order = focusOrder();
    final current = FocusManager.instance.primaryFocus;
    if (order.isEmpty || current == null || !order.contains(current)) {
      return KeyEventResult.ignored;
    }
    final index = order.indexOf(current);
    final next = _shiftDown
        ? (index - 1 + order.length) % order.length
        : (index + 1) % order.length;
    order[next].requestFocus();
    return KeyEventResult.handled;
  }

  @override
  void initState() {
    super.initState();
    _mesh = widget.mesh;
    _load();
    // Состояние фокуса выхода: IconButton в этом SDK не принимает
    // onFocusChange (найдено flutter analyze), поэтому слушатель на узле -
    // тот же приём, что FocusNode.addListener в самом Flutter.
    _exitNode.addListener(() => setState(() => _exitFocused = _exitNode.hasFocus));
  }

  @override
  void dispose() {
    _exitNode.dispose();
    _historyNode.dispose();
    _storageNode.dispose();
    _downloadNode.dispose();
    _queueNode.dispose();
    _playNode.dispose();
    _folderNode.dispose();
    _meshRequestNode.dispose();
    _meshStopNode.dispose();
    _rejectNode.dispose();
    _sourceNode.dispose();
    _watchedNode.dispose();
    _tagsNode.dispose();
    _notesNode.dispose();
    _saveMarksNode.dispose();
    for (final FocusNode node in _ratingNodes) {
      node.dispose();
    }
    _tags.dispose();
    _notes.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final res = await widget.facade.call('get_video', widget.videoId);
      final refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _apply(() {
          _error = refusal;
          _loading = false;
        });
        return;
      }
      _apply(() {
        _data = res;
        _loading = false;
        _error = null;
        _marksFromData(res);
      });
      await _loadStorages();
      await _loadThumb();
    } on ApiFailure catch (failure) {
      // get_video на отсутствующее видео отдаёт null (app/gui.py ->
      // repo.video_detail -> None): это «не найдено», и оно называется.
      _apply(() {
        _error = 'карточка не прочитана: ${failure.reason}';
        _loading = false;
      });
    } catch (error) {
      // Любая другая ошибка тоже снимает «загружается…»: иначе карточка
      // висела бы в загрузке с названным отказом рядом.
      _apply(() {
        _error = 'карточка не прочитана: $error';
        _loading = false;
      });
    }
  }

  /// Хранилища для «Скачать»: цель под скоупом read; отказ называется и
  /// select остаётся с честной подписью, а не пустым списком.
  Future<void> _loadStorages() async {
    if (!_downloadVisible) return;
    try {
      final res = await widget.facade.call('storages_list', null);
      final refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _apply(() => _notice = 'хранилища не прочитаны: $refusal');
        return;
      }
      _apply(() {
        _storages = activeStorages(res);
        _storageId = defaultStorageId(res, _storages);
      });
    } on ApiFailure catch (failure) {
      _apply(() => _notice = 'хранилища не прочитаны: ${failure.reason}');
    } catch (error) {
      _apply(() => _notice = 'хранилища не прочитаны: $error');
    }
  }

  /// «Скачать» карточки: ОДНА строка в очередь тем же `enqueue`, что панель
  /// выделения. Канон после успеха скрывает оверлей и идёт на вкладку
  /// очереди (`switchTab("queue")`, ui_src/app.js:3887-3888); здесь сводка
  /// называется на месте, а вкладку переключает отдельная цель «К очереди» -
  /// расхождение формы названо (без колбэка окна переход некуда вести).
  Future<void> _download() async {
    if (!widget.access.has('queue')) {
      setState(() => _notice = widget.access.denial('queue'));
      return;
    }
    try {
      final res = await widget.facade.call('enqueue', <String, Object?>{
        'ids': <int>[widget.videoId],
        'storage_id': _storageId,
      });
      final refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _apply(() => _notice = refusal);
        return;
      }
      _apply(() => _notice = '${_L10n.videoCardEnqueuedText}${res['queued'] ?? 0}');
    } on ApiFailure catch (failure) {
      _apply(() => _notice = failure.reason);
    } catch (error) {
      _apply(() => _notice = 'очередь не приняла строку: $error');
    }
  }

  /// «Открыть» - встроенный плеер Choreia: карточка закрывается с итогом
  /// [VideoCardOutcome.play], маршрут плеера открывает вызвавший экран
  /// (не диалог). Прежний переход на страницу сервера `/watch/<id>` остаётся
  /// запасным выходом внутри плеера («Открыть в браузере»).
  void _openPlayer() {
    Navigator.of(context).pop(VideoCardOutcome.play);
  }

  /// «Открыть папку» - проводник с выделенным файлом (`open_folder`), та же
  /// нативная цель окна. Отказ проводника называется текстом.
  Future<void> _openFolder() async {
    final path = _localPathOrName();
    if (path == null) return;
    final failure = await widget.opener.openFolder(path);
    _apply(() => _notice = failure ?? 'папка открыта: $path');
  }

  /// Путь локальной дорожки или названный отказ: общая проверка обеих
  /// нативных целей.
  String? _localPathOrName() {
    final path = _data == null ? null : localVideoPath(_data!);
    if (path == null) {
      setState(() => _notice = 'файл не назван - открывать нечего');
    }
    return path;
  }

  Future<void> _openSource() async {
    final url = _data?['webpage_url'];
    if (url is! String || url.isEmpty) {
      setState(() => _notice = 'адрес площадки не назван - открывать нечего');
      return;
    }
    final failure = await widget.opener.open(url);
    _apply(() => _notice = failure ?? 'площадка открыта: $url');
  }

  // -- блоки канона: обложка, пометки, mesh, очередь ---------------------------

  /// Обложка строки: `get_thumb {id}` под правом read - тот же `loadThumb`
  /// канона (ui_src/app.js:3855-3869; app/gui.py отдаёт data-URI или причину).
  /// Отказ сервера и неразобранный URI названы, а не оставлены пустым местом.
  Future<void> _loadThumb() async {
    if (!widget.access.has('read')) {
      _apply(() => _thumbNote = widget.access.denial('read'));
      return;
    }
    _apply(() => _thumbWaiting = true);
    try {
      final res = await widget.facade
          .call('get_thumb', <String, Object?>{'id': widget.videoId});
      _apply(() {
        _thumbWaiting = false;
        final Uint8List? bytes =
            res['ok'] == true ? thumbBytesOf(res['data']) : null;
        if (bytes != null) {
          _thumbBytes = bytes;
          _thumbNote = null;
        } else {
          final Object? reason = res['reason'];
          _thumbNote = reason is String && reason.isNotEmpty
              ? reason
              : res['ok'] == true
                  ? 'обложка не разобрана: ответ не data-URI картинки'
                  : 'обложки нет';
        }
      });
    } on ApiFailure catch (failure) {
      _apply(() {
        _thumbWaiting = false;
        _thumbNote = 'обложка не прочитана: ${failure.reason}';
      });
    } catch (error) {
      _apply(() {
        _thumbWaiting = false;
        _thumbNote = 'обложка не прочитана: $error';
      });
    }
  }

  /// История обложек: диалог открывается по нажатию и только тогда
  /// спрашивает `get_avatar_history {kind, id}` - карточка не грузит историю
  /// заранее. После закрытия фокус возвращается на кнопку (§3.8).
  Future<void> _openHistory() async {
    await showDialog<void>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'закрыть историю',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      routeSettings: const RouteSettings(name: 'avatar-history'),
      builder: (context) => AvatarHistoryDialog(
        facade: widget.facade,
        access: widget.access,
        kind: kAvatarHistoryVideo,
        id: widget.videoId,
      ),
    );
    if (!mounted) return;
    _historyNode.requestFocus();
  }

  /// Значения пометок из get_video в редактор - поля `detailMarksHtml` и
  /// `detailFields` канона (app.js:3814-3833, 3871-3884).
  void _marksFromData(Map<String, Object?> data) {
    final Object? rating = data['user_rating'];
    final int value = rating is num ? rating.toInt() : 0;
    _rating = value < 0 ? 0 : (value > 5 ? 5 : value);
    _ratingTouched = false;
    _watched = data['watched_at'] != null;
    _watchedTouched = false;
    _tags.text = data['user_tags'] is String ? data['user_tags'] as String : '';
    _notes.text = data['notes'] is String ? data['notes'] as String : '';
  }

  /// Звезда рейтинга: повторный клик по той же снимает оценку
  /// (`bindStars` app.js:3835-3853).
  void _pickRating(int star) {
    setState(() {
      _rating = _rating == star ? 0 : star;
      _ratingTouched = true;
    });
  }

  /// «Сохранить пометки» - `save_fields {ids, fields}` под правом mark
  /// (канон `detailFields` шлёт только тронутые поля; пустые теги/заметка не
  /// шлются - очистка ими не выражается, как и в браузере).
  Future<void> _saveMarks() async {
    if (!widget.access.has('mark')) {
      _apply(() => _notice = widget.access.denial('mark'));
      return;
    }
    final Map<String, Object?> fields = <String, Object?>{};
    if (_ratingTouched) fields['user_rating'] = _rating;
    if (_watchedTouched) fields['watched'] = _watched;
    if (_tags.text.trim().isNotEmpty) fields['user_tags'] = _tags.text.trim();
    if (_notes.text.trim().isNotEmpty) fields['notes'] = _notes.text.trim();
    if (fields.isEmpty) {
      _apply(() => _notice = 'Ничего не изменено');
      return;
    }
    try {
      final res = await widget.facade.call('save_fields', <String, Object?>{
        'ids': <int>[widget.videoId],
        'fields': fields,
      });
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _apply(() => _notice = refusal);
        return;
      }
      _apply(() => _notice = 'Пометки сохранены');
      await _load();
      widget.onChanged?.call();
    } on ApiFailure catch (failure) {
      _apply(() => _notice = failure.reason);
    } catch (error) {
      _apply(() => _notice = 'пометки не записались: $error');
    }
  }

  /// Снимок mesh после действия: кнопка и поле Mesh читают состояние
  /// сервера (канон перечитывает карточку после запроса, app.js:3944).
  Future<void> _refreshMesh() async {
    if (!widget.access.has('read')) return;
    try {
      final res = await widget.facade.call('poll', <String, Object?>{'since': 0});
      final Object? mesh = res['mesh'];
      if (mesh is Map) {
        _apply(() => _mesh = Map<String, Object?>.from(mesh));
      }
    } on ApiFailure catch (failure) {
      _apply(() => _notice = 'состояние mesh не прочитано: ${failure.reason}');
    } catch (error) {
      _apply(() => _notice = 'состояние mesh не прочитано: $error');
    }
  }

  /// «Запросить у участников» - `mesh_fetch_video {id}` под правом mesh.
  Future<void> _meshRequest() async {
    if (!widget.access.has('mesh')) {
      _apply(() => _notice = widget.access.denial('mesh'));
      return;
    }
    try {
      final res = await widget.facade.call(
          'mesh_fetch_video', <String, Object?>{'id': widget.videoId});
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _apply(() => _notice = refusal);
        return;
      }
      _apply(() => _notice = 'Запрос к участникам запущен');
      await _refreshMesh();
    } on ApiFailure catch (failure) {
      _apply(() => _notice = failure.reason);
    } catch (error) {
      _apply(() => _notice = 'запрос не запустился: $error');
    }
  }

  /// «Остановить запрос» - `mesh_fetch_stop` под правом mesh; `ok:false`
  /// значит, что запрос уже не идёт, и это называется, а не молчит.
  Future<void> _meshStop() async {
    if (!widget.access.has('mesh')) {
      _apply(() => _notice = widget.access.denial('mesh'));
      return;
    }
    try {
      final res = await widget.facade.call('mesh_fetch_stop', null);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _apply(() => _notice = refusal);
        return;
      }
      _apply(() => _notice = res['ok'] == true
          ? 'Запрос остановлен'
          : 'Запрос уже не идёт');
      await _refreshMesh();
    } on ApiFailure catch (failure) {
      _apply(() => _notice = failure.reason);
    } catch (error) {
      _apply(() => _notice = 'остановка не прошла: $error');
    }
  }

  /// «Файл оказался не тем?» - отзыв mesh-копии: разрушительный диалог
  /// (канон legalDialog над detail-overlay, app.js:3957-3977) и цель
  /// `mesh_reject {id}` под правом mesh. Хеш уходит в стоп-лист, файл
  /// удаляется, строка перечитывается и библиотека обновляется.
  Future<void> _rejectMeshCopy() async {
    if (!widget.access.has('mesh')) {
      _apply(() => _notice = widget.access.denial('mesh'));
      return;
    }
    final MeshFileInfo? info = _meshInfo;
    if (info == null) {
      _apply(() => _notice = 'Это не mesh-копия - отзывать нечего');
      return;
    }
    final bool? confirmed = await _confirmReject(info);
    if (confirmed != true) {
      _apply(() => _notice = 'Отзыв файла отменён');
      return;
    }
    try {
      final res = await widget.facade
          .call('mesh_reject', <String, Object?>{'id': widget.videoId});
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _apply(() => _notice = refusal);
        return;
      }
      _apply(() => _notice = res['removed'] == true
          ? 'Отозвано: хеш в стоп-листе, файл удалён'
          : 'Отозвано, но файл удалить не удалось (см. журнал)');
      await _load();
      widget.onChanged?.call();
    } on ApiFailure catch (failure) {
      _apply(() => _notice = failure.reason);
    } catch (error) {
      _apply(() => _notice = 'отзыв не прошёл: $error');
    }
  }

  /// Подтверждение отзыва - второй диалог поверх карточки (стек §3.8:
  /// канон открывает legalDialog над detail-overlay): галка не нужна, но вход
  /// на «Отклонить» и Escape возвращают отказ.
  Future<bool?> _confirmReject(MeshFileInfo info) {
    final String path =
        info.file['path'] is String ? info.file['path'] as String : '';
    return showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'закрыть подтверждение отзыва',
      requestFocus: false,
      routeSettings: const RouteSettings(name: 'mesh-reject-confirm'),
      builder: (BuildContext dialogContext) => DialogScaffold(
        title: 'Отозвать mesh-копию?',
        exitName: 'decline',
        showExitIcon: false,
        onExit: () => Navigator.of(dialogContext).pop(false),
        body: (BuildContext context, DialogTrap trap) => <Widget>[
          Text('Отозвать этот файл?\n\n'
              '• его хеш уйдёт в стоп-лист - манифесты с ним программа '
              'больше не примет;\n'
              '• сам файл удаляется с диска;\n'
              '• строка станет «упавшей» - «Повторить» пойдёт с площадки.\n\n'
              'Файл: ${path.isEmpty ? 'путь не назван' : path}'),
        ],
        actions: (BuildContext context, DialogTrap trap) => <Widget>[
          TextButton(
            focusNode: trap.node('cancel'),
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Отклонить'),
          ),
          FilledButton(
            focusNode: trap.node('accept'),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Подтверждаю: отозвать файл'),
          ),
        ],
      ),
    );
  }

  /// «К очереди» - канон `switchTab("queue")`: карточка закрывается, вкладку
  /// переключает окно (колбэк); без колбэка переход назван отказом.
  void _openQueue() {
    Navigator.of(context).pop();
    final VoidCallback? open = widget.onOpenQueue;
    if (open == null) return;
    open();
  }

  void _close() => Navigator.of(context).pop();

  Widget _actions(BuildContext context) {
    // Подписи целей здесь литералами, а канон хранит их в `kCardActions`
    // (общий список сверяет страж): дублирование подписей названо, это не
    // блокирующая находка - ряд строится по состоянию, а не по списку.
    final buttons = <Widget>[
      if (_downloadVisible) _storageSelect(context),
      if (_downloadVisible) FilledButton(
        focusNode: _downloadNode,
        onPressed: _download,
        child: Text(kCardActions.first.label),
      ),
      if (_queueVisible) TextButton(
        focusNode: _queueNode,
        onPressed: _openQueue,
        child: const Text('К очереди'),
      ),
      if (_playVisible) TextButton(
        focusNode: _playNode,
        onPressed: _openPlayer,
        child: const Text('Открыть'),
      ),
      if (_playVisible) TextButton(
        focusNode: _folderNode,
        onPressed: _openFolder,
        child: const Text('Открыть папку'),
      ),
      if (_meshActionVisible)
        TextButton(
          focusNode: _meshRunning ? _meshStopNode : _meshRequestNode,
          onPressed: _meshRunning ? _meshStop : _meshRequest,
          child: Text(_meshRunning ? 'Остановить запрос' : 'Запросить у участников'),
        ),
      if (_rejectVisible) TextButton(
        focusNode: _rejectNode,
        onPressed: _rejectMeshCopy,
        child: const Text('Файл оказался не тем?'),
      ),
      if (_sourceVisible) OutlinedButton(
        focusNode: _sourceNode,
        onPressed: _openSource,
        child: const Text('Открыть на площадке'),
      ),
    ];
    if (buttons.isEmpty) {
      return Text('действий для этого статуса нет: качать нечего, '
          'файла на диске нет', style: Theme.of(context).textTheme.bodySmall);
    }
    return Wrap(
      spacing: kMetrics.gapCta,
      runSpacing: kMetrics.s2,
      alignment: WrapAlignment.end,
      children: buttons,
    );
  }

  Widget _storageSelect(BuildContext context) {
    if (_storages.isEmpty) {
      return Semantics(
        label: _L10n.videoCardNoStoragesText,
        child: Text(_L10n.videoCardNoStoragesText, style: Theme.of(context).textTheme.bodySmall),
      );
    }
    return DropdownButton<String>(
      focusNode: _storageNode,
      // Значение по умолчанию то же, что `defaultStorageId`: выбранный id из
      // ответа или первое активное хранилище.
      value: _storages.any((storage) => '${storage['id']}' == _storageId)
          ? _storageId
          : '${_storages.first['id']}',
      items: <DropdownMenuItem<String>>[
        for (final storage in _storages)
          DropdownMenuItem<String>(
            value: '${storage['id']}',
            child: Text(storageLabel(storage)),
          ),
      ],
      onChanged: (value) => setState(() => _storageId = value ?? ''),
    );
  }

  Widget _fields(BuildContext context) {
    final theme = Theme.of(context);
    final fields = cardFieldsOf(_data!, mesh: _mesh);
    // Ряды kv: доля подписи к значению (1:3). В CSS это 170px + 1fr, и
    // 170px лежит вне токен-шкалы - здесь доля, названная расхождением.
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        for (final field in fields)
          Padding(
            padding: EdgeInsets.only(bottom: kMetrics.s3),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Expanded(
                  // Подпись - muted, как `.kv dt`; значение - с tabular
                  // цифрами, как `.kv dd { font-variant-numeric: var(--nums) }`.
                  flex: 1,
                  child: Text(field.label,
                      style: theme.textTheme.bodySmall?.copyWith(
                          fontFeatures: const <FontFeature>[
                            FontFeature.tabularFigures(),
                          ])),
                ),
                Expanded(
                  flex: 3,
                  child: Text(field.value,
                      style: theme.textTheme.bodySmall?.copyWith(
                          fontFeatures: const <FontFeature>[
                            FontFeature.tabularFigures(),
                          ]),
                      // Длинный путь файла и URL не должны вылезать за
                      // карточку: перенос, как `.kv dd { word-break }`.
                      softWrap: true),
                ),
              ],
            ),
          ),
      ],
    );
  }

  /// Обложка строки (канон detailThumbHtml + loadThumb): картинка из
  /// `get_thumb`, ожидание и причина отказа названы.
  ///
  /// Размер - как `.detail-thumb img { width: 100%; height: auto }` в
  /// app.css: ширина карточки, высота по пропорции картинки. Числа высоты
  /// нет: канон его не задаёт.
  Widget _thumbBlock(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    if (_thumbWaiting) {
      return Padding(
        padding: EdgeInsets.only(bottom: kMetrics.s3),
        child: Text('обложка…', style: theme.textTheme.bodySmall),
      );
    }
    if (_thumbBytes != null) {
      return Padding(
        padding: EdgeInsets.only(bottom: kMetrics.s3),
        child: Align(
          alignment: Alignment.centerLeft,
          child: Image.memory(_thumbBytes!, width: double.infinity,
              fit: BoxFit.contain, semanticLabel: 'обложка'),
        ),
      );
    }
    return Padding(
      padding: EdgeInsets.only(bottom: kMetrics.s3),
      child: Text(_thumbNote ?? 'обложки нет',
          style: theme.textTheme.bodySmall
              ?.copyWith(color: theme.colorScheme.onSurfaceVariant)),
    );
  }

  /// Кнопка истории обложек: сама история не грузится, пока диалог не открыт
  /// ([_openHistory]). Подпись переводится словарём окна.
  Widget _coverHistory(BuildContext context) {
    return Padding(
      padding: EdgeInsets.only(bottom: kMetrics.s3),
      child: Align(
        alignment: Alignment.centerLeft,
        child: OutlinedButton.icon(
          key: const ValueKey<String>('cover-history'),
          focusNode: _historyNode,
          onPressed: _openHistory,
          icon: const Icon(Icons.history),
          label: Text(t(context, (l10n) => l10n.detailAvatarHistory,
              'История обложек')),
        ),
      ),
    );
  }

  /// Редактор пометок строки (канон detailMarksHtml + detailFields):
  /// рейтинг звёздами (повтор снимает), «просмотрено», локальные теги,
  /// заметка и «Сохранить пометки» под правом mark.
  Widget _marks(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Divider(color: theme.colorScheme.outlineVariant),
        SizedBox(height: kMetrics.s2),
        Text('Пометки', style: theme.textTheme.titleSmall),
        SizedBox(height: kMetrics.s2),
        Wrap(
          spacing: kMetrics.s2,
          runSpacing: kMetrics.s2,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: <Widget>[
            Text('Рейтинг', style: theme.textTheme.bodySmall),
            for (int star = 1; star <= 5; star++)
              IconButton(
                focusNode: _ratingNodes[star - 1],
                tooltip: '$star',
                visualDensity: VisualDensity.compact,
                onPressed: () => _pickRating(star),
                icon: Icon(
                    star <= _rating ? Icons.star : Icons.star_border,
                    size: 18),
              ),
            Text('повторный клик по звезде снимает оценку',
                style: theme.textTheme.bodySmall),
          ],
        ),
        Row(
          children: <Widget>[
            Checkbox(
              focusNode: _watchedNode,
              value: _watched,
              onChanged: (bool? value) => setState(() {
                _watched = value ?? false;
                _watchedTouched = true;
              }),
            ),
            Text('просмотрено', style: theme.textTheme.bodySmall),
          ],
        ),
        TextField(
          focusNode: _tagsNode,
          controller: _tags,
          decoration: const InputDecoration(
            labelText: 'Теги (через запятую)',
            hintText: 'живое, избранное',
            isDense: true,
          ),
        ),
        SizedBox(height: kMetrics.s2),
        TextField(
          focusNode: _notesNode,
          controller: _notes,
          maxLines: 2,
          decoration: const InputDecoration(labelText: 'Заметка', isDense: true),
        ),
        SizedBox(height: kMetrics.s2),
        Align(
          alignment: Alignment.centerRight,
          child: FilledButton(
            focusNode: _saveMarksNode,
            onPressed: _saveMarks,
            child: const Text('Сохранить пометки'),
          ),
        ),
      ],
    );
  }

  /// Полные метаданные площадки (канон raw): разобранный `raw_json` карточки
  /// или честная подпись, что он пуст до синхронизации/загрузки.
  Widget _rawBlock(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final Object? raw = _data?['raw'];
    final Map<String, Object?> map =
        raw is Map ? Map<String, Object?>.from(raw) : const <String, Object?>{};
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Divider(color: theme.colorScheme.outlineVariant),
        Text('raw_json (полные метаданные площадки)',
            style: theme.textTheme.bodySmall
                ?.copyWith(color: theme.colorScheme.onSurfaceVariant)),
        SizedBox(height: kMetrics.s2),
        if (map.isEmpty)
          Text('raw_json пока пуст: карточка заполнится после синхронизации '
              'или загрузки.', style: theme.textTheme.bodySmall)
        else
          Container(
            width: double.infinity,
            constraints: const BoxConstraints(maxHeight: 240),
            color: theme.colorScheme.surfaceContainerHigh,
            padding: EdgeInsets.all(kMetrics.s2),
            child: SingleChildScrollView(
              child: SelectableText(
                const JsonEncoder.withIndent(' ').convert(map),
                style: theme.textTheme.bodySmall,
              ),
            ),
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final title = _data?['title'] is String ? _data!['title'] as String : '';
    return Dialog(
      // Ширина карточки в CSS - min(720px, 100%): 720px лежит вне
      // токен-шкалы, поэтому здесь ширина по содержимому до доступной
      // ширины маршрута минус insetPadding (--s-6 = padding оверлея).
      // Форма названа расхождением.
      backgroundColor: theme.colorScheme.surface,
      insetPadding: EdgeInsets.all(kMetrics.s6),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(kMetrics.r4),
        side: BorderSide(color: theme.colorScheme.outlineVariant),
      ),
      child: Semantics(
        // Имя диалога: в браузере `aria-labelledby="detail-title"` (ui_src/
        // index.html:509-513) - имя карточки это её заголовок, поэтому здесь
        // label контейнера = title, а не «Карточка видео: ...» (иначе AT
        // объявлял бы имя, которого в окне нет).
        container: true,
        label: title.isEmpty ? 'Без названия' : title,
        child: Focus(
          // Escape закрывает карточку - выход по §3.8; публичного
          // обработчика Escape в маршрутах этого SDK нет (найдено чтением
          // widgets.dart), поэтому handler на границе содержимого. Тот же
          // handler ведёт Tab по кругу (ловушка фокуса).
          onKeyEvent: _handleDialogKey,
          child: ConstrainedBox(
            // 86vh в CSS - доля высоты окна; здесь доступная высота маршрута
            // минус insetPadding (форма названа расхождением).
            constraints: BoxConstraints(
              maxHeight: MediaQuery.sizeOf(context).height - kMetrics.s6 * 2,
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                Padding(
                  // .card-head 12px 14px: 12px = s4, 14px вне шкалы - s5.
                  padding: EdgeInsets.symmetric(
                      horizontal: kMetrics.s4, vertical: kMetrics.s5),
                  child: Row(
                    children: <Widget>[
                      Expanded(
                        child: Semantics(
                          header: true,
                          child: Text(title.isEmpty ? 'Без названия' : title,
                              style: theme.textTheme.titleMedium?.copyWith(
                                  fontWeight: FontWeight.w700),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis),
                        ),
                      ),
                      Semantics(
                        // Имя выхода: `aria-label="Закрыть"` у `#detail-close`
                        // (ui_src/index.html:513) - то же имя здесь.
                        label: 'Закрыть',
                        button: true,
                        focused: _exitFocused,
                        child: IconButton(
                          focusNode: _exitNode,
                          // Вход диалога - на выход: не-разрушительный дефолт
                          // §3.8 (браузер делает то же в dialogEnter, выбирая
                          // -decline/-later, иначе -close). `autofocus` ведёт
                          // framework: showDialog выставлен requestFocus: false,
                          // чтобы маршрут не фокусировал первый контрол сам.
                          autofocus: true,
                          onPressed: _close,
                          icon: const Icon(Icons.close),
                          tooltip: 'Закрыть',
                        ),
                      ),
                    ],
                  ),
                ),
                Divider(color: theme.colorScheme.outlineVariant),
                Flexible(
                  child: SingleChildScrollView(
                    padding: EdgeInsets.all(kMetrics.s5),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        if (_loading)
                          Text('карточка загружается…',
                              style: theme.textTheme.bodySmall),
                        if (_error != null)
                          Text('Отказ: $_error',
                              style: theme.textTheme.bodySmall?.copyWith(
                                  color: theme.colorScheme.error)),
                        if (!_loading && _error == null && _data != null) ...[
                          _thumbBlock(context),
                          _coverHistory(context),
                          Padding(
                            padding: EdgeInsets.only(bottom: kMetrics.s3),
                            child: _actions(context),
                          ),
                          _fields(context),
                          _marks(context),
                          _rawBlock(context),
                        ],
                        if (_notice != null)
                          Padding(
                            padding: EdgeInsets.only(top: kMetrics.s3),
                            child: Semantics(
                              // Живый регион: ответ на действие читается
                              // без фокуса (эквивалент aria-live у тоста).
                              liveRegion: true,
                              container: true,
                              label: 'ответ действия: $_notice',
                              child: Semantics(
                                excludeSemantics: true,
                                child: Text(_notice!,
                                    style: theme.textTheme.bodySmall?.copyWith(
                                        color: theme.colorScheme.error)),
                              ),
                            ),
                          ),
                      ],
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
}
