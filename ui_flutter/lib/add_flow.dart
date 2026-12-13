/// Флоу добавления источника (W6): фазы A-D канона.
///
/// Канон - `renderAddFlow`/`bindAdd`/`runAdd`/`addAction`/`openAdd`/`closeAdd`
/// в ui_src/app.js:5387-5742 и разметка оверлея ui_src/index.html:519-530.
/// Серверная сторона - app/api/add.py (add_start/add_confirm/add_close),
/// поле `add_flow` снимка poll (app/api/core.py: poll -> add_flow) и права
/// целей в app/http/scopes.py (add_* и legal_accept - queue).
///
/// Фазы:
///   * idle - форма ссылки, режима синка, хранилища и аккаунта;
///   * fetching - индексация источника, счётчик `fetch.got/total`;
///   * confirm - план со счётчиками, предупреждениями и выбором режима;
///   * committing - стадии записи одной транзакцией (STAGES app/gui.py);
///   * done - итог и пикер частичного режима (enqueue выбранных);
///   * error - текст отказа сервера и подсказки по `error_kind`.
///
/// Гейт 18+ - отказ сервера `adult_confirm` на add_start (app/api/add.py:76-81):
/// диалог «мне есть 18» повторяет канон `legalDialog` (app.js:4787-4808 и
/// 5644-5661), принятие фиксирует `legal_accept {adult, aup}` и повторяет
/// add_start; отказ называет текст словаря toast.adult_denied. Текст отказа
/// сервера не дублируется клиентом (§8).
///
/// Расхождения формы названы:
///   * канон рисует оверлей в общем DOM, здесь - DialogScaffold §3.8 (ловушка
///     Tab, Escape, вход на выход);
///   * режимы - выбираемые строки вместо radio-input (тот же выбор без
///     устаревшего API Radio), подписи и подсказки - ADD_MODES канона;
///   * переход «К очереди» из диалога не построен: вкладка «Очередь» есть,
///     но переключение табов принадлежит tabs.dart, а не этому файлу - это
///     названо клиентской подписью, а не спрятано;
///   * «Запросить у участников сети» проводит `mesh_request_video {url}` под
///     правом mesh - тот же поиск файла у людей, что `mesh_fetch_video` по id
///     в карточке строки; «Открыть на площадке» открывает тот же адрес нативно
///     (open_url - нативная цель, по HTTP её нет).
library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'library_view.dart' show kPollIntervalMs;
import 'player.dart';
import 'theme.dart';
import 'video_card.dart' show defaultStorageId, humanDurationOf;

/// Право целей флоу (app/http/scopes.py: add_start, add_confirm, add_close и
/// legal_accept - queue). Подписывается до запроса (§4).
const String kAddScope = 'queue';

// -- подписи канона: renderAddFlow (app.js:5399-5565) и index.html:519-530 ----

/// Заголовок оверлея и формы (index.html:525, app.js:5552).
const String kAddTitle = 'Добавить источник';
const String kAddUrlLabel = 'Ссылка на плейлист, канал или видео';
const String kAddUrlPlaceholder =
    'https://youtube.com/playlist?list=… или https://youtube.com/@channel';
const String kAddUrlHint =
    'Поддерживаются ссылки на плейлист и на канал. Метаданные снимаются до '
    'записи в базу, поэтому «Отмена» ничего не стоит.';
const String kAddIndex = 'Индексировать';
const String kAddCancel = 'Отмена';
const String kAddClose = 'Закрыть';
const String kAddConfirm = 'Добавить';

/// Подпись пустой ссылки: канон `toast("Вставьте ссылку", true)`
/// (app.js:5637), сервер отвечает тем же текстом (app/api/add.py:41).
const String kAddNoUrl = 'Вставьте ссылку';

/// Режимы синхронизации - `ADD_MODES` канона (app.js:5331-5335): id, подпись
/// и объяснение строкой.
const String kAddModeLabel = 'Режим синхронизации';
const String kAddModePartial = 'Частичная';
const String kAddModePartialTip =
    'Новые видео попадают в индекс, контент выбираете вручную';
const String kAddModeFull = 'Полная';
const String kAddModeFullTip = 'Новые видео сразу встают в очередь загрузки';
const String kAddModeManual = 'Ручная';
const String kAddModeManualTip = 'Источник обновляется только по вашей кнопке';

/// Строки выбора хранилища и аккаунта - `storageRowHtml`/`accountRowHtml`
/// канона (app.js:5337-5370).
const String kAddStorageLabel = 'Куда качать';
const String kAddStorageAria = 'Хранилище для загрузок этого источника';
const String kAddStorageHint =
    'Выбор запоминается у источника: синхронизация и режим «Полная» будут '
    'качать именно сюда.';
const String kAddStorageNone = 'нет хранилищ - добавьте в настройках';
const String kAddStorageNoMedia = ' (нет носителя)';
const String kAddAccountLabel = 'Аккаунт Google';
const String kAddAccountAria = 'Аккаунт для входа на площадку';
const String kAddAccountNone = 'без аккаунта';
const String kAddAccountHint =
    'Куки аккаунта уходят в синк и загрузку только этого источника.';
const String kAddAccountEmpty =
    'Аккаунтов нет: если площадка просит вход («подтвердите, что вы не бот»), '
    'войдите в настройках.';
const String kAddAccountsUnread =
    'аккаунты не прочитаны - жду ответ сервера (poll поле account)';
const String kAddStoragesUnread =
    'хранилища не прочитаны - жду ответ сервера (storages_list)';

// -- фаза A: индексация (app.js:5399-5410) ------------------------------------

const String kAddFetchTitle = 'Индексация источника';
const String kAddFetchGot = 'Получаем записи ';
const String kAddFetchSlash = ' / ';
const String kAddFetchThen = ' · затем посчитаем, чего в библиотеке ещё нет';

// -- фаза B: план (app.js:5412-5453) -------------------------------------------

const String kAddConfirmTitle = 'Точно добавить?';
const String kAddCountPlaylist = 'Плейлист';
const String kAddCountChannels = 'Авторы';
const String kAddCountVideos = 'Видео';
const String kAddCountLinks = 'Связи';
const String kAddCountSkipped = 'Пропущено';
const String kAddCountDupes = 'Повторы в списке';
const String kAddNoteNew = 'новый';
const String kAddNoteExists = 'уже есть - обновится';
const String kAddNoteNewChannels = 'новых';
const String kAddNoteKnownChannels = 'новых, ещё ';
const String kAddNoteInIndex = ' уже в индексе';
const String kAddNoteKnownVideos = 'новых, уже в библиотеке ';
const String kAddNoteCreate = 'создать';
const String kAddNoteLinked = 'создать, уже связано ';
const String kAddNoteSkipped = 'записей недоступно (приватно/удалено)';
const String kAddNoteDupes = 'не будут добавлены';
const String kAddMixWarn =
    'Это микс: YouTube пересобирает его состав почти каждый день.';
const String kAddSkippedWarn =
    ' записей площадка не отдаёт - они останутся счётчиком, но не станут '
    'строками.';
const String kAddKindUploads = ' · загрузки канала';
const String kAddKindPlaylist = ' · плейлист';
const String kAddCountDot = ' · ';
const String kAddCountSuffix = ' записей';

// -- фаза C: стадии записи (app.js:5455-5474) ----------------------------------

const String kAddCommitTitle = 'Создание в базе';
const String kAddCommitText =
    'Одна транзакция: падение на любой стадии откатит всё, отмена тоже.';
const String kAddStageDone = '✓';
const String kAddStageActive = '…';
const String kAddStageWait = '○';
const String kAddStageReady = 'готово';
const String kAddStageSlash = ' / ';
const String kAddStagesUnread =
    'стадии записи не прочитаны - жду ответ сервера (poll поле '
    'add_flow.stages)';

// -- фаза D: итог и пикер (app.js:5476-5526) -----------------------------------

const String kAddDoneTitle = 'Готово';
const String kAddDonePlaylist = 'Плейлист: ';
const String kAddDoneDash = '—';
const String kAddDoneNew = 'Новых видео: ';
const String kAddDoneKnown = 'Уже было в библиотеке: ';
const String kAddDoneLinks = 'Связей создано: ';
const String kAddDoneStorage = 'Куда качать: ';
const String kAddDoneStorageDefault = 'по умолчанию';
const String kAddDoneAccount = 'Аккаунт: ';
const String kAddDoneAccountNone = 'не привязан';
const String kAddDoneRemoved = 'Убрано из плейлиста: ';
const String kAddQueuedPrefix = 'В очередь загрузки поставлено: ';
const String kAddQueuedArrow = ' → ';
const String kAddQueueJumpNotBuilt =
    'переход к очереди из диалога не построен: откройте вкладку «Очередь» '
    'вручную';
const String kAddPickerTitle = 'Что скачать сейчас: ';
const String kAddPickerShown = ' (показаны первые ';
const String kAddPickerOf = ' из ';
const String kAddPickerAll = 'Выбрать все';
const String kAddPickerLater = 'Позже';
const String kAddPickerGo = 'Загрузить выбранные';
const String kAddPickerGoCount = 'Загрузить выбранные (';
const String kAddPickerGoClose = ')';
const String kAddPickerQueued = 'В очередь поставлено: ';

// -- отказ (app.js:5528-5549) --------------------------------------------------

const String kAddErrorTitle = 'Не получилось';
const String kAddErrorUnknown = 'Неизвестная ошибка';
const String kAddRetry = 'Попробовать снова';
const String kAddMesh = 'Запросить у участников сети';
const String kAddSite = 'Открыть на площадке';

// -- гейт 18+ (app.js:5644-5661, legalDialog app.js:4787-4808) -----------------

const String kAddAdultTitle = 'Возрастной контент';
const String kAddAdultText =
    'Эта площадка содержит материалы для взрослых. Подтвердите, что вам есть '
    '18 лет, вы применяете эти материалы только для личного пользования и '
    'несёте ответственность за скачиваемое (docs/ACCEPTABLE_USE.md).';
const String kAddAdultCheck = 'Мне есть 18 лет - подтверждаю';
const String kAddAdultDenied = 'Подтверждение 18+ не получено';
const String kAddAccept = 'Принять';
const String kAddDecline = 'Отмена';

/// Подпись непрочитанного хода: poll ещё не назвал add_flow - форма не
/// выдаётся за «флоу праздный» молчанием (§8).
const String kAddFlowPending =
    'ход добавления не прочитан - жду ответ сервера (poll поле add_flow)';

/// Режимы синхронизации в порядке канона: id, подпись, объяснение.
const List<({String id, String label, String tip})> kAddModes =
    <({String id, String label, String tip})>[
      (id: 'partial', label: kAddModePartial, tip: kAddModePartialTip),
      (id: 'full', label: kAddModeFull, tip: kAddModeFullTip),
      (id: 'manual', label: kAddModeManual, tip: kAddModeManualTip),
    ];

/// Активные хранилища ответа `storages_list`: канон `activeStorages`
/// (ui_src/app.js:3097-3101) фильтрует `status === "active" && enabled` по
/// истинности. Сервер отдаёт `enabled` числом 1/0 (колонка SQLite), поэтому
/// проверка читает обе формы; `video_card.dart:activeStorages` принимает
/// только `true` - расхождение названо, а не повторено.
List<Map<String, Object?>> addActiveStorages(Map<String, Object?> res) {
  final Object? raw = res['storages'];
  if (raw is! List) return const <Map<String, Object?>>[];
  return <Map<String, Object?>>[
    for (final Object? item in raw)
      if (item is Map) Map<String, Object?>.from(item),
  ]
      .where((Map<String, Object?> storage) =>
          storage['status'] == 'active' &&
          (storage['enabled'] == true || storage['enabled'] == 1))
      .toList();
}

/// Процент полосы индексации - формула канона (app.js:5402): без total -
/// 6 (полоса не пустая), иначе округлённая доля полученных записей.
int addFetchPercent(Map<String, Object?>? fetch) {  final Object? got = fetch?['got'];
  final Object? total = fetch?['total'];
  final int gotN = got is num ? got.toInt() : 0;
  final int totalN = total is num ? total.toInt() : 0;
  return totalN > 0 ? (gotN * 100 / totalN).round() : 6;
}

/// Текст полосы индексации - канон app.js:5406-5409.
String addFetchText(Map<String, Object?>? fetch) {
  final Object? got = fetch?['got'];
  final Object? total = fetch?['total'];
  final int gotN = got is num ? got.toInt() : 0;
  final int totalN = total is num ? total.toInt() : 0;
  return totalN > 0
      ? '$kAddFetchGot$gotN$kAddFetchSlash$totalN'
      : '$kAddFetchGot$gotN';
}

/// Строка счётчика плана: подпись, значение и примечание канона countRow.
typedef AddPlanRow = ({String label, int value, String note});

/// Строки плана - `countRow` канона (app.js:5381-5385, 5416-5430): строка
/// печатается, только если значение ненулевое или есть примечание.
List<AddPlanRow> addPlanRows(Map<String, Object?> plan) {
  final Object? raw = plan['counts'];
  final Map<String, Object?> counts = raw is Map
      ? Map<String, Object?>.from(raw)
      : const <String, Object?>{};
  int n(String key) => counts[key] is num ? (counts[key] as num).toInt() : 0;
  final bool exists = plan['exists'] == true;
  final List<AddPlanRow> rows = <AddPlanRow>[
    (
      label: kAddCountPlaylist,
      value: 1,
      note: exists ? kAddNoteExists : kAddNoteNew,
    ),
    (
      label: kAddCountChannels,
      value: n('new_channels'),
      note: n('known_channels') > 0
          ? '$kAddNoteKnownChannels${n('known_channels')}$kAddNoteInIndex'
          : kAddNoteNewChannels,
    ),
    (
      label: kAddCountVideos,
      value: n('new_videos'),
      note: n('known_videos') > 0
          ? '$kAddNoteKnownVideos${n('known_videos')}'
          : kAddNoteNew,
    ),
    (
      label: kAddCountLinks,
      value: n('links_to_create'),
      note: n('links_existing') > 0
          ? '$kAddNoteLinked${n('links_existing')}'
          : kAddNoteCreate,
    ),
    (
      label: kAddCountSkipped,
      value: n('skipped'),
      note: n('skipped') > 0 ? kAddNoteSkipped : '',
    ),
    (
      label: kAddCountDupes,
      value: n('dupes'),
      note: n('dupes') > 0 ? kAddNoteDupes : '',
    ),
  ];
  return <AddPlanRow>[
    for (final AddPlanRow row in rows)
      if (row.value != 0 || row.note.isNotEmpty) row,
  ];
}

/// Предупреждения плана - канон app.js:5432-5440.
List<String> addPlanWarnings(Map<String, Object?> plan) {
  final Object? raw = plan['counts'];
  final Map<String, Object?> counts = raw is Map
      ? Map<String, Object?>.from(raw)
      : const <String, Object?>{};
  final Object? skipped = counts['skipped'];
  final int skippedN = skipped is num ? skipped.toInt() : 0;
  return <String>[
    if (plan['is_mix'] == true) kAddMixWarn,
    if (skippedN > 0) '$skippedN$kAddSkippedWarn',
  ];
}

/// Хвост шапки плана: тип источника и число записей (app.js:5443-5445).
String addPlanKindText(Map<String, Object?> plan) {
  final String kind = plan['kind'] == 'uploads'
      ? kAddKindUploads
      : kAddKindPlaylist;
  final Object? count = plan['item_count'];
  final int countN = count is num ? count.toInt() : 0;
  return countN > 0 ? '$kind$kAddCountDot$countN$kAddCountSuffix' : kind;
}

/// Строки итога фазы D - канон app.js:5480-5490: подпись плейлиста, счётчики
/// записи, куда качать и аккаунт; «убрано» печатается, только если было.
List<String> addResultLines(Map<String, Object?> result) {
  final Object? raw = result['stats'];
  final Map<String, Object?> stats = raw is Map
      ? Map<String, Object?>.from(raw)
      : const <String, Object?>{};
  int n(String key) => stats[key] is num ? (stats[key] as num).toInt() : 0;
  final Object? title = result['title'];
  final Object? storage = result['storage_label'];
  final Object? account = result['account_label'];
  return <String>[
    '$kAddDonePlaylist'
        '${title is String && title.isNotEmpty ? title : kAddDoneDash}',
    '$kAddDoneNew${n('new_videos')}',
    '$kAddDoneKnown${n('known_videos')}',
    '$kAddDoneLinks${n('links_to_create')}',
    '$kAddDoneStorage'
        '${storage is String && storage.isNotEmpty ? storage : kAddDoneStorageDefault}',
    '$kAddDoneAccount'
        '${account is String && account.isNotEmpty ? account : kAddDoneAccountNone}',
    if (n('removed') > 0) '$kAddDoneRemoved${n('removed')}',
  ];
}

/// Подпись кнопки пикера - канон `updatePickCount` (app.js:5616-5626):
/// число выбранных видно на кнопке, до выбора она неактивна.
String addPickerGoLabel(int picked) =>
    picked > 0 ? '$kAddPickerGoCount$picked$kAddPickerGoClose' : kAddPickerGo;

/// Заголовок пикера: всего строк и оговорка про показанные первые, если
/// сервер отдал не все (PICKER_LIMIT app/gui.py).
String addPickerTitleText(int total, int shown) =>
    '$kAddPickerTitle$total'
    '${total > shown ? '$kAddPickerShown$shown$kAddPickerOf$total)' : ''}';

/// Открыть диалог добавления источника: тот же `add-overlay` канона,
/// оформленный DialogScaffold §3.8. Возвращает true, если флоу дошёл до итога
/// или поставил выбранное в очередь - библиотеке стоит перечитать список.
Future<bool?> showAddSourceDialog(
  BuildContext context, {
  required Facade facade,
  required Access access,
  UrlOpener? opener,
  List<Map<String, Object?>> storages = const <Map<String, Object?>>[],
  String storageId = '',
}) {
  return showDialog<bool>(
    context: context,
    barrierColor: veilColor(themeIdOf(context)),
    barrierLabel: 'закрыть добавление источника',
    traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
    requestFocus: false,
    routeSettings: const RouteSettings(name: 'add-source'),
    builder: (BuildContext context) => AddSourceDialog(
      facade: facade,
      access: access,
      opener: opener,
      storages: storages,
      storageId: storageId,
    ),
  );
}

/// Флоу добавления источника: форма и фазы A-D из `add_flow` poll.
class AddSourceDialog extends StatefulWidget {
  const AddSourceDialog({
    super.key,
    required this.facade,
    required this.access,
    this.opener,
    this.storages = const <Map<String, Object?>>[],
    this.storageId = '',
  });

  final Facade facade;

  /// Права ключа: каждая цель флоу подписана до запроса (§4).
  final Access access;

  /// Нативное открытие адреса площадки (`open_url` - цель NATIVE, по HTTP
  /// её нет): кнопка отказа открывает тот же адрес.
  final UrlOpener? opener;

  /// Снимок хранилищ из библиотеки (storages_list): пустой - диалог читает
  /// его сам.
  final List<Map<String, Object?>> storages;
  final String storageId;

  @override
  State<AddSourceDialog> createState() => _AddSourceDialogState();
}

class _AddSourceDialogState extends State<AddSourceDialog> {
  final TextEditingController _url = TextEditingController();
  String _mode = 'partial';
  String _storageId = '';
  List<Map<String, Object?>> _storages = const <Map<String, Object?>>[];
  String _accountId = '';
  List<Map<String, Object?>>? _accounts;

  /// Снимок `add_flow` из poll; null до ответа - [_flowUnread] называет это,
  /// а не выдаёт форму за праздный флоу (§8).
  Map<String, Object?>? _flow;
  bool _flowUnread = true;
  String _notice = '';
  final Set<int> _picked = <int>{};
  Timer? _ticker;
  bool _reading = false;
  int _since = 0;

  @override
  void initState() {
    super.initState();
    _storageId = widget.storageId;
    _storages = widget.storages;
    if (_storages.isEmpty) _loadStorages();
    _readState();
    // Канон опрашивает состояние всегда (`setInterval(tick, POLL_MS)`,
    // app.js:7786): ход флоу меняет сервер, и в простое тоже.
    _ticker = Timer.periodic(
      Duration(milliseconds: kPollIntervalMs),
      (_) => _readState(),
    );
  }

  @override
  void dispose() {
    _ticker?.cancel();
    _url.dispose();
    super.dispose();
  }

  String get _phase =>
      _flow?['phase'] is String ? _flow!['phase'] as String : 'idle';

  void _notify(String text) {
    if (!mounted) return;
    setState(() => _notice = text);
  }

  /// Право подписано до запроса (§4): без него цель не уходит, причина названа.
  bool _gate(String scope) {
    final Access access = widget.access;
    if (!access.has(scope)) {
      _notify(access.denial(scope));
      return false;
    }
    return true;
  }

  /// Снимок того же poll, что у канона: ход добавления и реестр аккаунтов.
  /// Отсутствие поля оставляет прежний снимок - прочитанное не превращается
  /// в пустое (§8).
  Future<void> _readState() async {
    if (_reading) return;
    _reading = true;
    try {
      final Map<String, Object?> res = await widget.facade.call(
        'poll',
        <String, Object?>{'since': _since},
      );
      if (!mounted) return;
      final Object? cursor = res['log_cursor'];
      if (cursor is num) _since = cursor.toInt();
      final Object? flow = res['add_flow'];
      final Object? account = res['account'];
      final List<Map<String, Object?>>? accounts =
          account is Map && account['accounts'] is List
          ? <Map<String, Object?>>[
              for (final Object? item in account['accounts'] as List)
                if (item is Map) Map<String, Object?>.from(item),
            ]
          : null;
      setState(() {
        if (flow is Map) {
          _flow = Map<String, Object?>.from(flow);
          _flowUnread = false;
          final Object? result = _flow!['result'];
          final Object? picker = result is Map ? result['picker'] : null;
          final Set<int> live = <int>{
            if (picker is List)
              for (final Object? item in picker)
                if (item is Map && item['id'] is num)
                  (item['id'] as num).toInt(),
          };
          _picked.removeWhere((int id) => !live.contains(id));
        }
        if (accounts != null) _accounts = accounts;
      });
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    } catch (error) {
      _notify('состояние не прочитано: $error');
    } finally {
      _reading = false;
    }
  }

  /// Хранилища для селекта «Куда качать»: тот же storages_list под read,
  /// что у карточки; отказ называется текстом, пустой список - честной
  /// подписью канона «нет хранилищ - добавьте в настройках».
  Future<void> _loadStorages() async {
    try {
      final Map<String, Object?> res = await widget.facade.call(
        'storages_list',
        null,
      );
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        _notify('хранилища не прочитаны: $refusal');
        return;
      }
      final List<Map<String, Object?>> active = addActiveStorages(res);
      if (!mounted) return;
      setState(() {
        _storages = active;
        final String preferred = defaultStorageId(res, active);
        if (!active.any(
          (Map<String, Object?> s) => '${s['id']}' == _storageId,
        )) {
          _storageId = preferred;
        }
      });
    } on ApiFailure catch (failure) {
      _notify('хранилища не прочитаны: ${failure.reason}');
    } catch (error) {
      _notify('хранилища не прочитаны: $error');
    }
  }

  String? _refusalOf(Map<String, Object?> res) {
    final Object? error = res['error'];
    return error is String && error.isNotEmpty ? error : null;
  }

  /// «Индексировать»: пустая ссылка названа до запроса (канон toast - здесь
  /// строка ответа), иначе add_start с формой экрана.
  Future<void> _run() async {
    if (!_gate(kAddScope)) return;
    final String url = _url.text.trim();
    if (url.isEmpty) {
      _notify(kAddNoUrl);
      return;
    }
    await _start(url);
  }

  /// add_start и гейт 18+: отказ сервера `adult_confirm` (app/api/add.py:76)
  /// спрашивает подтверждение канонным диалогом; принятие фиксирует
  /// legal_accept {adult, aup} (право queue) и повторяет add_start, отказ
  /// называется текстом словаря.
  Future<void> _start(String url) async {
    final Map<String, Object?> payload = <String, Object?>{
      'url': url,
      'mode': _mode,
      'storage_id': _storageId,
      'account_id': _accountId,
    };
    try {
      final Map<String, Object?> res = await widget.facade.call(
        'add_start',
        payload,
      );
      if (res['adult_confirm'] == true) {
        final bool? accepted = await _adultDialog();
        if (accepted != true) {
          _notify(kAddAdultDenied);
          return;
        }
        final Map<String, Object?> legal = await widget.facade.call(
          'legal_accept',
          <String, Object?>{'adult': true, 'aup': true},
        );
        final String? refusal = _refusalOf(legal);
        if (refusal != null) {
          _notify(refusal);
          return;
        }
        await _start(url);
        return;
      }
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        _notify(refusal);
        return;
      }
      await _readState();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    } catch (error) {
      _notify('$error');
    }
  }

  /// Диалог 18+ по §3.8: галка обязательна, «Принять» до неё неактивна,
  /// вход ведёт на отказ (канон legalDialog).
  Future<bool?> _adultDialog() {
    bool checked = false;
    return showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'закрыть подтверждение 18+',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      routeSettings: const RouteSettings(name: 'add-adult'),
      builder: (BuildContext dialogContext) => StatefulBuilder(
        builder: (BuildContext context, StateSetter setDialogState) =>
            DialogScaffold(
              title: kAddAdultTitle,
              exitName: 'decline',
              showExitIcon: false,
              body: (BuildContext context, DialogTrap trap) => <Widget>[
                Text(
                  kAddAdultText,
                  style: Theme.of(context).textTheme.bodyMedium,
                ),
                CheckboxListTile(
                  key: const ValueKey<String>('add-adult-check'),
                  value: checked,
                  controlAffinity: ListTileControlAffinity.leading,
                  contentPadding: EdgeInsets.zero,
                  onChanged: (bool? value) =>
                      setDialogState(() => checked = value ?? false),
                  title: const Text(kAddAdultCheck),
                ),
              ],
              actions: (BuildContext context, DialogTrap trap) => <Widget>[
                FilledButton(
                  focusNode: trap.node('accept'),
                  onPressed: checked
                      ? () => Navigator.pop(context, true)
                      : null,
                  child: const Text(kAddAccept),
                ),
                OutlinedButton(
                  focusNode: trap.node('decline'),
                  onPressed: () => Navigator.pop(context, false),
                  child: const Text(kAddDecline),
                ),
              ],
            ),
      ),
    );
  }

  /// «Добавить» на плане - add_confirm с выбранными режимом, хранилищем и
  /// аккаунтом (канон app.js:5678-5686).
  Future<void> _confirm() async {
    if (!_gate(kAddScope)) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
        'add_confirm',
        <String, Object?>{
          'mode': _mode,
          'storage_id': _storageId,
          'account_id': _accountId,
        },
      );
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        _notify(refusal);
        return;
      }
      await _readState();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    } catch (error) {
      _notify('$error');
    }
  }

  /// Выход/отмена: канон closeAdd шлёт add_close всегда (фаза A поднимает
  /// флаг остановки, фаза C - отмену транзакции) и прячет оверлей. Здесь
  /// диалог закрывается, ответ сервера не выдумывается.
  Future<void> _close() async {
    final bool added = !_flowUnread && _phase == 'done';
    try {
      final Map<String, Object?> res = await widget.facade.call(
        'add_close',
        null,
      );
      final String? refusal = _refusalOf(res);
      if (refusal != null) _notify(refusal);
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    } catch (error) {
      _notify('$error');
    }
    if (mounted) Navigator.of(context).pop(added);
  }

  /// «Попробовать снова» канона (app.js:5687): закрыть прежний флоу и
  /// вернуться к форме, не теряя ссылку.
  Future<void> _retry() async {
    try {
      await widget.facade.call('add_close', null);
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
      return;
    } catch (error) {
      _notify('$error');
      return;
    }
    if (!mounted) return;
    setState(() {
      _flow = null;
      _flowUnread = false;
      _notice = '';
      _picked.clear();
    });
  }

  /// «Открыть на площадке» - нативная цель open_url: адрес с экрана уходит
  /// системному браузеру; отказ открывателя называется.
  Future<void> _openSite() async {
    final String url = '${_flow?['url'] ?? _url.text}'.trim();
    if (url.isEmpty) {
      _notify(kAddNoUrl);
      return;
    }
    final String? failure = await (widget.opener ?? const BrowserOpener()).open(
      url,
    );
    if (failure != null) _notify(failure);
  }

  /// «Запросить у участников сети» - `mesh_request_video {url}` под правом
  /// mesh (app/api/mesh.py; канон app.js:5704-5712): файл ищется у людей,
  /// когда площадка недоступна. Запрос идёт фоном, ответ - подпись диалога.
  Future<void> _meshRequest() async {
    if (!_gate('mesh')) return;
    final String url = '${_flow?['url'] ?? _url.text}'.trim();
    if (url.isEmpty) {
      _notify(kAddNoUrl);
      return;
    }
    try {
      final Map<String, Object?> res = await widget.facade.call(
        'mesh_request_video',
        <String, Object?>{'url': url},
      );
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        _notify(refusal);
        return;
      }
      // Тост канона (app.js:5711): ход запроса виден в журнале.
      _notify('Запрос участникам запущен - ход в журнале');
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    } catch (error) {
      _notify('$error');
    }
  }

  /// Пикер фазы D: enqueue выбранных строк в выбранное хранилище (та же цель
  /// и право queue, что у панели выделения).
  Future<void> _enqueuePicked() async {
    if (!_gate(kAddScope)) return;
    if (_picked.isEmpty) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
        'enqueue',
        <String, Object?>{'ids': _picked.toList(), 'storage_id': _storageId},
      );
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        _notify(refusal);
        return;
      }
      final Object? queued = res['queued'];
      _notify('$kAddPickerQueued${queued is num ? queued.toInt() : 0}');
      if (mounted) Navigator.of(context).pop(true);
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    } catch (error) {
      _notify('$error');
    }
  }

  // -- общие контролы ---------------------------------------------------------

  Widget _muted(BuildContext context, String text) => Text(
    text,
    style: Theme.of(context).textTheme.bodySmall
        ?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant),
  );

  Widget _fieldLabel(BuildContext context, String text) => Padding(
    padding: EdgeInsets.only(top: kMetrics.s3, bottom: kMetrics.s1),
    child: Text(text, style: Theme.of(context).textTheme.labelMedium),
  );

  Widget _modeChoice(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        for (final ({String id, String label, String tip}) mode in kAddModes)
          Semantics(
            inMutuallyExclusiveGroup: true,
            checked: _mode == mode.id,
            label: '${mode.label}: ${mode.tip}',
            child: InkWell(
              onTap: () => setState(() => _mode = mode.id),
              child: Padding(
                padding: EdgeInsets.symmetric(vertical: kMetrics.s1),
                child: Row(
                  children: <Widget>[
                    Icon(
                      _mode == mode.id
                          ? Icons.radio_button_checked
                          : Icons.radio_button_unchecked,
                      color: theme.colorScheme.primary,
                    ),
                    SizedBox(width: kMetrics.s2),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(
                            mode.label,
                            style: theme.textTheme.bodyMedium?.copyWith(
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          Text(
                            mode.tip,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: theme.colorScheme.onSurfaceVariant,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
      ],
    );
  }

  Widget _storageSelect(BuildContext context) {
    if (_storages.isEmpty) {
      return _muted(context, kAddStorageNone);
    }
    final List<String> ids = <String>[
      for (final Map<String, Object?> storage in _storages) '${storage['id']}',
    ];
    return DropdownButton<String>(
      value: ids.contains(_storageId) ? _storageId : ids.first,
      isExpanded: true,
      items: <DropdownMenuItem<String>>[
        for (final Map<String, Object?> storage in _storages)
          DropdownMenuItem<String>(
            value: '${storage['id']}',
            child: Text(
              '${storage['label'] ?? storage['id']}'
              '${storage['available'] == 1 || storage['available'] == true ? '' : kAddStorageNoMedia}',
            ),
          ),
      ],
      onChanged: (String? value) =>
          setState(() => _storageId = value ?? _storageId),
    );
  }

  Widget _accountSelect(BuildContext context) {
    final List<Map<String, Object?>>? accounts = _accounts;
    if (accounts == null) return _muted(context, kAddAccountsUnread);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        DropdownButton<String>(
          value:
              accounts.any(
                (Map<String, Object?> a) => '${a['id']}' == _accountId,
              )
              ? _accountId
              : '',
          isExpanded: true,
          items: <DropdownMenuItem<String>>[
            const DropdownMenuItem<String>(
              value: '',
              child: Text(kAddAccountNone),
            ),
            for (final Map<String, Object?> item in accounts)
              DropdownMenuItem<String>(
                value: '${item['id']}',
                child: Text('${item['label'] ?? item['id']}'),
              ),
          ],
          onChanged: (String? value) =>
              setState(() => _accountId = value ?? ''),
        ),
        _muted(context, accounts.isEmpty ? kAddAccountEmpty : kAddAccountHint),
      ],
    );
  }

  Widget _storageAccountFields(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _fieldLabel(context, kAddStorageLabel),
        Semantics(label: kAddStorageAria, child: _storageSelect(context)),
        _muted(context, kAddStorageHint),
        _fieldLabel(context, kAddAccountLabel),
        Semantics(label: kAddAccountAria, child: _accountSelect(context)),
      ],
    );
  }

  Widget _progressBar(BuildContext context, double? value) =>
      LinearProgressIndicator(
        value: value,
        minHeight: kMetrics.s1,
        backgroundColor: Theme.of(context).colorScheme.surfaceContainerHighest,
      );

  // -- тела фаз ---------------------------------------------------------------

  Widget _formBody(BuildContext context, DialogTrap trap) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        TextField(
          controller: _url,
          focusNode: trap.node('url'),
          decoration: const InputDecoration(
            labelText: kAddUrlLabel,
            hintText: kAddUrlPlaceholder,
          ),
          onSubmitted: (_) => _run(),
        ),
        SizedBox(height: kMetrics.s2),
        _muted(context, kAddUrlHint),
        _fieldLabel(context, kAddModeLabel),
        _modeChoice(context),
        _storageAccountFields(context),
      ],
    );
  }

  Widget _fetchingBody(BuildContext context) {
    final Object? raw = _flow?['fetch'];
    final Map<String, Object?>? fetch = raw is Map
        ? Map<String, Object?>.from(raw)
        : null;
    final int percent = addFetchPercent(fetch);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _muted(context, '${_flow?['url'] ?? _url.text}'),
        SizedBox(height: kMetrics.s2),
        _progressBar(context, percent / 100),
        SizedBox(height: kMetrics.s1),
        Text(addFetchText(fetch)),
        _muted(context, kAddFetchThen),
      ],
    );
  }

  Widget _confirmBody(BuildContext context, DialogTrap trap) {
    final Map<String, Object?> plan = _flow?['plan'] is Map
        ? Map<String, Object?>.from(_flow!['plan'] as Map)
        : const <String, Object?>{};
    final ThemeData theme = Theme.of(context);
    final Object? title = plan['title'];
    final Object? channel = plan['channel'];
    final String head = title is String && title.isNotEmpty
        ? title
        : '${_flow?['url'] ?? _url.text}';
    final List<AddPlanRow> rows = addPlanRows(plan);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(head, style: theme.textTheme.titleSmall),
        _muted(
          context,
          '${channel is String ? channel : ''}'
          '${addPlanKindText(plan)}',
        ),
        SizedBox(height: kMetrics.s2),
        for (final AddPlanRow row in rows)
          Padding(
            padding: EdgeInsets.symmetric(vertical: kMetrics.s1),
            child: Row(
              children: <Widget>[
                Expanded(child: Text(row.label)),
                Text(
                  '${row.value}',
                  style: theme.textTheme.bodyMedium?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
                SizedBox(width: kMetrics.s2),
                Expanded(flex: 2, child: _muted(context, row.note)),
              ],
            ),
          ),
        for (final String warning in addPlanWarnings(plan))
          Padding(
            padding: EdgeInsets.only(top: kMetrics.s1),
            child: Text(
              warning,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.error,
              ),
            ),
          ),
        _fieldLabel(context, kAddModeLabel),
        _modeChoice(context),
        _storageAccountFields(context),
      ],
    );
  }

  Widget _committingBody(BuildContext context) {
    final Object? raw = _flow?['stages'];
    final List<Object?> stages = raw is List ? raw : const <Object?>[];
    final ThemeData theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _muted(context, kAddCommitText),
        SizedBox(height: kMetrics.s2),
        if (raw is! List)
          Text(kAddStagesUnread, style: theme.textTheme.bodySmall)
        else
          for (final Object? item in stages)
            if (item is Map)
              _stageRow(context, Map<String, Object?>.from(item)),
      ],
    );
  }

  Widget _stageRow(BuildContext context, Map<String, Object?> stage) {
    final String state = '${stage['state'] ?? 'wait'}';
    final Object? current = stage['current'];
    final Object? total = stage['total'];
    final int currentN = current is num ? current.toInt() : 0;
    final int totalN = total is num ? total.toInt() : 0;
    final bool hasTotal = totalN > 0;
    final int percent = hasTotal
        ? (currentN * 100 / totalN).round()
        : (state == 'done' ? 100 : 0);
    final String icon = state == 'done'
        ? kAddStageDone
        : state == 'active'
        ? kAddStageActive
        : kAddStageWait;
    final String count = hasTotal
        ? '$currentN$kAddStageSlash$totalN'
        : (state == 'done' ? kAddStageReady : '');
    return Padding(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s1),
      child: Row(
        children: <Widget>[
          Text(icon),
          SizedBox(width: kMetrics.s2),
          Expanded(child: Text('${stage['title'] ?? stage['id'] ?? ''}')),
          Expanded(flex: 2, child: _progressBar(context, percent / 100)),
          SizedBox(width: kMetrics.s2),
          Text(count),
        ],
      ),
    );
  }

  Widget _doneBody(BuildContext context, DialogTrap trap) {
    final Object? raw = _flow?['result'];
    final Map<String, Object?> result = raw is Map
        ? Map<String, Object?>.from(raw)
        : const <String, Object?>{};
    final ThemeData theme = Theme.of(context);
    final List<String> lines = addResultLines(result);
    final Object? queued = result['queued'];
    final Object? storage = result['storage_label'];
    final bool full = result['mode'] == 'full';
    final Object? pickerRaw = result['picker'];
    final List<Map<String, Object?>> picker = pickerRaw is List
        ? <Map<String, Object?>>[
            for (final Object? item in pickerRaw)
              if (item is Map) Map<String, Object?>.from(item),
          ]
        : const <Map<String, Object?>>[];
    final Object? pickerTotalRaw = result['picker_total'];
    final int pickerTotal = pickerTotalRaw is num ? pickerTotalRaw.toInt() : 0;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        for (final String line in lines)
          Padding(
            padding: EdgeInsets.symmetric(vertical: kMetrics.s1),
            child: Text(line),
          ),
        if (full) ...<Widget>[
          SizedBox(height: kMetrics.s2),
          Text(
            '$kAddQueuedPrefix${queued is num ? queued.toInt() : 0}'
            '${storage is String && storage.isNotEmpty ? '$kAddQueuedArrow$storage' : ''}',
            style: theme.textTheme.bodyMedium,
          ),
          _muted(context, kAddQueueJumpNotBuilt),
        ] else if (pickerTotal > 0) ...<Widget>[
          _fieldLabel(context, addPickerTitleText(pickerTotal, picker.length)),
          for (final Map<String, Object?> item in picker)
            if (item['id'] is num)
              CheckboxListTile(
                value: _picked.contains((item['id'] as num).toInt()),
                controlAffinity: ListTileControlAffinity.leading,
                contentPadding: EdgeInsets.zero,
                onChanged: (bool? checked) => setState(() {
                  final int id = (item['id'] as num).toInt();
                  if (checked == true) {
                    _picked.add(id);
                  } else {
                    _picked.remove(id);
                  }
                }),
                title: Text('${item['title'] ?? item['key'] ?? ''}'),
                subtitle: Text(humanDurationOf(item['duration_s'])),
              ),
          SizedBox(height: kMetrics.s2),
          _fieldLabel(context, kAddStorageLabel),
          Semantics(label: kAddStorageAria, child: _storageSelect(context)),
        ],
      ],
    );
  }

  Widget _errorBody(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final Object? error = _flow?['error'];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          error is String && error.isNotEmpty ? error : kAddErrorUnknown,
          style: theme.textTheme.bodyMedium?.copyWith(
            color: theme.colorScheme.error,
          ),
        ),
      ],
    );
  }

  // -- ряд целей --------------------------------------------------------------

  List<Widget> _actions(BuildContext context, DialogTrap trap) {
    if (_flowUnread) {
      // Ход флоу не прочитан: подписывать запуск рано - сервер мог бы назвать
      // «Добавление уже идёт»; выход работает.
      return <Widget>[
        OutlinedButton(
          focusNode: trap.node('cancel'),
          onPressed: _close,
          child: const Text(kAddCancel),
        ),
      ];
    }
    final String phase = _phase;
    switch (phase) {
      case 'fetching':
      case 'committing':
        return <Widget>[
          OutlinedButton(
            focusNode: trap.node('cancel'),
            onPressed: _close,
            child: const Text(kAddCancel),
          ),
        ];
      case 'confirm':
        return <Widget>[
          OutlinedButton(
            focusNode: trap.node('cancel'),
            onPressed: _close,
            child: const Text(kAddCancel),
          ),
          FilledButton(
            focusNode: trap.node('confirm'),
            onPressed: _confirm,
            child: const Text(kAddConfirm),
          ),
        ];
      case 'done':
        final Object? raw = _flow?['result'];
        final Map<String, Object?> result = raw is Map
            ? Map<String, Object?>.from(raw)
            : const <String, Object?>{};
        final Object? pickerTotal = result['picker_total'];
        if (result['mode'] != 'full' && pickerTotal is num && pickerTotal > 0) {
          return <Widget>[
            OutlinedButton(
              focusNode: trap.node('pick-all'),
              onPressed: () => setState(() {
                final Object? picker = result['picker'];
                for (final Object? item
                    in picker is List ? picker : const <Object?>[]) {
                  if (item is Map && item['id'] is num) {
                    _picked.add((item['id'] as num).toInt());
                  }
                }
              }),
              child: const Text(kAddPickerAll),
            ),
            OutlinedButton(
              focusNode: trap.node('later'),
              onPressed: _close,
              child: const Text(kAddPickerLater),
            ),
            FilledButton(
              focusNode: trap.node('pick-go'),
              onPressed: _picked.isEmpty ? null : _enqueuePicked,
              child: Text(addPickerGoLabel(_picked.length)),
            ),
          ];
        }
        return <Widget>[
          FilledButton(
            focusNode: trap.node('close'),
            onPressed: _close,
            child: const Text(kAddClose),
          ),
        ];
      case 'error':
        final String kind = '${_flow?['error_kind'] ?? ''}';
        final bool mesh = kind == 'unavailable' || kind == 'blocked';
        final bool site = mesh || kind == 'bot';
        return <Widget>[
          OutlinedButton(
            focusNode: trap.node('close'),
            onPressed: _close,
            child: const Text(kAddClose),
          ),
          if (mesh)
            OutlinedButton(
              focusNode: trap.node('mesh'),
              onPressed: _meshRequest,
              child: const Text(kAddMesh),
            ),
          if (site)
            OutlinedButton(
              focusNode: trap.node('site'),
              onPressed: _openSite,
              child: const Text(kAddSite),
            ),
          FilledButton(
            focusNode: trap.node('retry'),
            onPressed: _retry,
            child: const Text(kAddRetry),
          ),
        ];
      default:
        return <Widget>[
          OutlinedButton(
            focusNode: trap.node('cancel'),
            onPressed: _close,
            child: const Text(kAddCancel),
          ),
          FilledButton(
            focusNode: trap.node('run'),
            onPressed: _run,
            child: const Text(kAddIndex),
          ),
        ];
    }
  }

  @override
  Widget build(BuildContext context) {
    final String phase = _flowUnread ? '' : _phase;
    final String title = switch (phase) {
      'fetching' => kAddFetchTitle,
      'confirm' => kAddConfirmTitle,
      'committing' => kAddCommitTitle,
      'done' => kAddDoneTitle,
      'error' => kAddErrorTitle,
      _ => kAddTitle,
    };
    return DialogScaffold(
      title: title,
      exitName: 'close',
      onExit: () => unawaited(_close()),
      body: (BuildContext context, DialogTrap trap) {
        if (_flowUnread) {
          return <Widget>[Text(kAddFlowPending)];
        }
        final List<Widget> content;
        switch (phase) {
          case 'fetching':
            content = <Widget>[_fetchingBody(context)];
          case 'confirm':
            content = <Widget>[_confirmBody(context, trap)];
          case 'committing':
            content = <Widget>[_committingBody(context)];
          case 'done':
            content = <Widget>[_doneBody(context, trap)];
          case 'error':
            content = <Widget>[_errorBody(context)];
          default:
            content = <Widget>[_formBody(context, trap)];
        }
        // Ответ действия - живый регион диалога (отказ сервера или сводка).
        return <Widget>[
          ...content,
          if (_notice.isNotEmpty) dialogNotice(context, _notice),
        ];
      },
      actions: _actions,
    );
  }
}
