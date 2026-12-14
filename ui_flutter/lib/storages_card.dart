/// Карточка «Хранилища» (W3b, шаг 3): тот же канон, что виджет
/// `storagesHtml` и обработчики `storage_*` из ui_src/app.js (§8): путь
/// пишется текстом, «путь указан» и «папка доступна» решает сервер, мутации
/// виджета требуют право `sources`, чтение списка и предварительный подсчёт
/// отвязки - право `read`.
///
/// Проводника папки у клиента нет (диалог папки удалён с переложением
/// запуска, §2 и §4): поле пути и «Применить путь» - тот же канон для
/// http-клиента, а недоступность проводника названа текстом подсказки
/// схемы, не молчанием.
///
/// Отвязка - два шага по канону: сначала `storage_preview_detach` (сколько
/// будет забыто), затем диалог согласия, затем вопрос про след папки.
/// «отвязать» и «забыть навсегда» разрушительны: вход диалога ведётся на
/// «Отклонить» (§3.8), разрушительная ветка не принимается молча.
///
/// Состояние строится из ответа `storages_list`: до ответа сервера карточка
/// называет «не прочитано» подписью, а не «Хранилищ нет» - пустой список из
/// молчания был бы ложью. После любой записи список перечитывается (тот же
/// `_touch()` бэкенка), а смена хранилища по умолчанию перечитывает снимок
/// настроек (`settings_rev` менялся на сервере).
library;

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'bulk_bar.dart' show kDeclineLabel;
import 'dialog_trap.dart';
import 'grid_cells.dart' show humanSizeOf;
import 'theme.dart';
import 'i18n.dart';

/// Право мутаций виджета (app/http/scopes.py: storage_* = sources).
const String kStorageScope = 'sources';

/// Право чтения списка и предварительного подсчёта (SCOPE_OF read).
const String kStorageReadScope = 'read';

/// Подписи канона (ui_src/app.js: storagesHtml и обработчики storage_*).
/// Часть - значения словаря (`storage.path.*`, `storage.add.label`,
/// `storage.check.label`, `storage.client.note`), остальное - строки канона;
/// сверка ведёт `tools/check_flutter_mirror.py`, клиент не выдумывает слова.
const String kStoragePathLabel = 'Путь папки на сервере';
const String kStoragePathApply = 'Применить путь';
const String kStoragePathNone =
    'путь не указан - сервер ничего не проверяет';
const String kStoragePathTip =
    'диалог папки доступен только на сервере: путь пишется здесь, '
    'доступность проверяет сервер';
const String kStorageAdd = '+ Добавить папку';
const String kStorageCheck = 'Проверить доступность';
const String kStorageClientNote =
    'хранилища правит сервер: путь и доступность читает он, проводник этого '
    'клиента отсутствует';
const String kStoragesEmpty =
    'Хранилищ нет. Добавьте папку, в которую будете скачивать и которую '
    'будем индексировать.';
const String kStorageEnableOn = 'включить';
const String kStorageEnableOff = 'отключить';
const String kStorageDefault = 'по умолчанию';
const String kStorageDetach = 'отвязать';
const String kStorageRestore = 'вернуть';
const String kStorageForget = 'забыть навсегда';
const String kStateAvailable = 'доступно';
const String kStateUnavailable = 'недоступно';
const String kStateDetached = 'отвязано';
const String kNoMedium = 'нет носителя';
const String kFreeSuffix = ' свободно';
const String kNoSize = '—';
const String kChecking = 'Проверяем…';
const String kMoved = 'Переехало файлов: ';
const String kMovedPresent = ', найдено на месте: ';
const String kDetachedToastHead = 'Отвязано «';
const String kDetachedToastRemoved = '»: забыто файлов ';
const String kKeptTrace = ', след остался';
const String kRestoredToast =
    'Возвращено - запустите переиндексацию, чтобы вернуть файлы';
const String kAlreadyAdded = 'Это хранилище уже добавлено';
const String kAddedToast = 'Хранилище добавлено: ';
const String kRestorePromptHead = 'Папка уже была в библиотеке как «';
const String kRestorePromptTail =
    '».\n\nВернуть её? Файлы восстановятся при переиндексации, без перекачки.';
const String kRestoredNamedTail = '» возвращено - запустите переиндексацию';
const String kMovedPromptHead = 'Это хранилище «';
const String kMovedPromptMiddle =
    '», но раньше оно лежало по другому пути:\n';
const String kMovedPromptTail =
    '\n\nУказать новый путь? Файлы перепривяжу, ничего не перекачивая.';
const String kForgetPrompt =
    'Удалить след папки совсем? Восстановить её после этого получится '
    'только обычной переиндексацией.';
const String kDetachPromptHead = 'Отвязать «';
const String kDetachPromptFiles = '»?\n\nБудет забыто файлов: ';
const String kDetachPromptDetached =
    '\nВидео останется без файла («откреплено»): ';
const String kDetachPromptLocal =
    '\nБудут удалены как локальные (без площадочной личности): ';
const String kDetachPromptKept =
    '\nКопия в другом хранилище не пострадает: ';
const String kDetachPromptAsk = '\n\nОтвязать?';
const String kTracePrompt =
    'Оставить след папки?\n\nОК - оставить след: при следующем добавлении '
    'я узнаю папку и предложю вернуть её без перекачки.\nОтмена - забыть '
    'совсем: не останется ничего, восстановление будет только обычной '
    'переиндексацией.';
const String kTraceAccept = 'Оставить след';
const String kTraceDecline = 'Забыть совсем';
const String kForgetAccept = 'Удалить след';

/// Факт карточки, не состояние бэкенда: список пуст до ответа сервера.
/// Текст обязан называть цель чтения (страж сверяет), иначе карточка
/// выглядела бы «Хранилищ нет» из молчания.
const String kStoragesPending =
    'хранилища не прочитаны - список пуст до ответа сервера (цель '
    'storages_list)';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get storagesCardFreeSuffix => AppI18n.text((l10n) => l10n.uiStoragesCardFreeSuffix, kFreeSuffix);
  static String get storagesCardMoved => AppI18n.text((l10n) => l10n.uiStoragesCardMoved, kMoved);
  static String get storagesCardMovedPresent => AppI18n.text((l10n) => l10n.uiStoragesCardMovedPresent, kMovedPresent);
  static String get storagesCardDetachPromptHead => AppI18n.text((l10n) => l10n.uiStoragesCardDetachPromptHead, kDetachPromptHead);
  static String get storagesCardDetachPromptFiles => AppI18n.text((l10n) => l10n.uiStoragesCardDetachPromptFiles, kDetachPromptFiles);
  static String get storagesCardDetachPromptDetached => AppI18n.text((l10n) => l10n.uiStoragesCardDetachPromptDetached, kDetachPromptDetached);
  static String get storagesCardDetachPromptLocal => AppI18n.text((l10n) => l10n.uiStoragesCardDetachPromptLocal, kDetachPromptLocal);
  static String get storagesCardDetachPromptKept => AppI18n.text((l10n) => l10n.uiStoragesCardDetachPromptKept, kDetachPromptKept);
  static String get storagesCardDetachPromptAsk => AppI18n.text((l10n) => l10n.uiStoragesCardDetachPromptAsk, kDetachPromptAsk);
  static String get storagesCardDetachedToastHead => AppI18n.text((l10n) => l10n.uiStoragesCardDetachedToastHead, kDetachedToastHead);
  static String get storagesCardDetachedToastRemoved => AppI18n.text((l10n) => l10n.uiStoragesCardDetachedToastRemoved, kDetachedToastRemoved);
  static String get storagesCardRestorePromptHead => AppI18n.text((l10n) => l10n.uiStoragesCardRestorePromptHead, kRestorePromptHead);
  static String get storagesCardRestorePromptTail => AppI18n.text((l10n) => l10n.uiStoragesCardRestorePromptTail, kRestorePromptTail);
  static String get storagesCardRestoredNamedTail => AppI18n.text((l10n) => l10n.uiStoragesCardRestoredNamedTail, kRestoredNamedTail);
  static String get storagesCardMovedPromptHead => AppI18n.text((l10n) => l10n.uiStoragesCardMovedPromptHead, kMovedPromptHead);
  static String get storagesCardMovedPromptMiddle => AppI18n.text((l10n) => l10n.uiStoragesCardMovedPromptMiddle, kMovedPromptMiddle);
  static String get storagesCardMovedPromptTail => AppI18n.text((l10n) => l10n.uiStoragesCardMovedPromptTail, kMovedPromptTail);
  static String get storagesCardAddedToast => AppI18n.text((l10n) => l10n.uiStoragesCardAddedToast, kAddedToast);
  static String get storagesCardStoragesEmpty => AppI18n.text((l10n) => l10n.uiStoragesCardStoragesEmpty, kStoragesEmpty);
  static String get storageClientNote => AppI18n.text((l10n) => l10n.storageClientNote, kStorageClientNote);
  static String get storagePathLabel => AppI18n.text((l10n) => l10n.storagePathLabel, kStoragePathLabel);
  static String get storagePathApply => AppI18n.text((l10n) => l10n.storagePathApply, kStoragePathApply);
  static String get storagePathNone => AppI18n.text((l10n) => l10n.storagePathNone, kStoragePathNone);
  static String get storagePathTip => AppI18n.text((l10n) => l10n.storagePathTip, kStoragePathTip);
  static String get storageAddLabel => AppI18n.text((l10n) => l10n.storageAddLabel, kStorageAdd);
  static String get storageCheckLabel => AppI18n.text((l10n) => l10n.storageCheckLabel, kStorageCheck);
  static String get storagesCardStorageEnableOn => AppI18n.text((l10n) => l10n.uiStoragesCardStorageEnableOn, kStorageEnableOn);
  static String get storagesCardStorageEnableOff => AppI18n.text((l10n) => l10n.uiStoragesCardStorageEnableOff, kStorageEnableOff);
  static String get storagesCardStorageDefault => AppI18n.text((l10n) => l10n.uiStoragesCardStorageDefault, kStorageDefault);
  static String get storagesCardStorageDetach => AppI18n.text((l10n) => l10n.uiStoragesCardStorageDetach, kStorageDetach);
  static String get storagesCardStorageRestore => AppI18n.text((l10n) => l10n.uiStoragesCardStorageRestore, kStorageRestore);
  static String get storagesCardStorageForget => AppI18n.text((l10n) => l10n.uiStoragesCardStorageForget, kStorageForget);
  static String get storagesCardStateAvailable => AppI18n.text((l10n) => l10n.uiStoragesCardStateAvailable, kStateAvailable);
  static String get storagesCardStateUnavailable => AppI18n.text((l10n) => l10n.uiStoragesCardStateUnavailable, kStateUnavailable);
  static String get storagesCardStateDetached => AppI18n.text((l10n) => l10n.uiStoragesCardStateDetached, kStateDetached);
  static String get storagesCardNoMedium => AppI18n.text((l10n) => l10n.uiStoragesCardNoMedium, kNoMedium);
  static String get storagesCardChecking => AppI18n.text((l10n) => l10n.uiStoragesCardChecking, kChecking);
  static String get storagesCardRestoredToast => AppI18n.text((l10n) => l10n.uiStoragesCardRestoredToast, kRestoredToast);
  static String get storagesCardAlreadyAdded => AppI18n.text((l10n) => l10n.uiStoragesCardAlreadyAdded, kAlreadyAdded);
  static String get storagesCardForgetPrompt => AppI18n.text((l10n) => l10n.uiStoragesCardForgetPrompt, kForgetPrompt);
  static String get storagesCardTracePrompt => AppI18n.text((l10n) => l10n.uiStoragesCardTracePrompt, kTracePrompt);
  static String get storagesCardTraceAccept => AppI18n.text((l10n) => l10n.uiStoragesCardTraceAccept, kTraceAccept);
  static String get storagesCardTraceDecline => AppI18n.text((l10n) => l10n.uiStoragesCardTraceDecline, kTraceDecline);
  static String get storagesCardForgetAccept => AppI18n.text((l10n) => l10n.uiStoragesCardForgetAccept, kForgetAccept);
  static String get storagesCardStoragesPending => AppI18n.text((l10n) => l10n.uiStoragesCardStoragesPending, kStoragesPending);
  static String get bulkBarDeclineLabel => AppI18n.text((l10n) => l10n.uiBulkBarDeclineLabel, kDeclineLabel);
}

/// Мутации карточки (страж сверяет право каждой цели со SCOPE_OF).
const List<String> kStorageWriteTargets = <String>[
  'storage_add', 'storage_check', 'storage_enable', 'storage_set_default',
  'storage_set_path', 'storage_detach', 'storage_restore', 'storage_forget',
];

/// Цели чтения карточки (право read, app/http/scopes.py).
const List<String> kStorageReadTargets = <String>[
  'storages_list', 'storage_preview_detach',
];

/// Истина канона JS: строки sqlite приходят числом (1 и 0), а не bool.
bool _truthy(Object? value) {
  if (value is bool) return value;
  if (value is num) return value != 0;
  if (value is String) return value.isNotEmpty;
  return false;
}

/// Подпись свободного места строки - тот же канон `humanSize` + « свободно».
String storageFreeText(Map<String, Object?> storage) {
  if (storage['status'] != 'active') return _L10n.storagesCardStateDetached;
  if (!_truthy(storage['available'])) return _L10n.storagesCardNoMedium;
  final Object? free = storage['free_bytes'];
  if (!_truthy(free)) return kNoSize;
  return '${humanSizeOf(free)}${_L10n.storagesCardFreeSuffix}';
}

/// Подпись состояния строки: то же, что `title` точки канона.
String storageStateText(Map<String, Object?> storage) {
  if (storage['status'] != 'active') return _L10n.storagesCardStateDetached;
  return _truthy(storage['available']) ? _L10n.storagesCardStateAvailable : _L10n.storagesCardStateUnavailable;
}

class StoragesCard extends StatefulWidget {
  const StoragesCard({
    super.key,
    required this.facade,
    this.onReload,
  });

  final Facade facade;

  /// Перечитать `get_initial`: `default_storage_id` меняется на сервере
  /// (app/gui.py: storage_set_default поднимает `settings_rev`).
  final VoidCallback? onReload;

  @override
  State<StoragesCard> createState() => _StoragesCardState();
}

class _StoragesCardState extends State<StoragesCard> {
  Access? _access;
  List<Map<String, Object?>>? _storages;
  String _defaultId = '';
  String _notice = '';
  final TextEditingController _newPath = TextEditingController();
  final Map<String, TextEditingController> _paths =
      <String, TextEditingController>{};

  @override
  void initState() {
    super.initState();
    widget.facade.access().then((Access access) {
      if (mounted) setState(() => _access = access);
    });
    _read();
  }

  @override
  void dispose() {
    _newPath.dispose();
    for (final TextEditingController editor in _paths.values) {
      editor.dispose();
    }
    super.dispose();
  }

  void _notify(String text) => setState(() => _notice = text);

  /// Чтение списка: право `read` подписано до запроса; отказ внутри 200
  /// назван текстом сервера - молча «ноль хранилищ» не читается как пусто.
  Future<void> _read() async {
    final Access access = _access ?? await widget.facade.access();
    if (!access.has(kStorageReadScope)) {
      _notify(access.denial(kStorageReadScope));
      return;
    }
    try {
      final Map<String, Object?> res =
          await widget.facade.call('storages_list', null);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() {
          _storages = null;
          _notice = refusal;
        });
        return;
      }
      final Object? rows = res['storages'];
      final Object? chosen = res['default_storage_id'];
      setState(() {
        _storages = <Map<String, Object?>>[
          for (final Object? row in (rows is List ? rows : const <Object?>[]))
            if (row is Map) Map<String, Object?>.from(row),
        ];
        _defaultId = chosen is String ? chosen : '';
        _notice = '';
      });
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  /// Гейт мутаций: право `sources` подписано до запроса (§8); отказ назван
  /// текстом словаря, вызов не уходит.
  Future<bool> _gateSources() async {
    final Access access = _access ?? await widget.facade.access();
    if (!access.has(kStorageScope)) {
      _notify(access.denial(kStorageScope));
      return false;
    }
    return true;
  }

  TextEditingController _editor(String id, String path) =>
      _paths.putIfAbsent(id, () => TextEditingController(text: path));

  /// Правый столбик отказа одной цели: текст сервера, не выдуманный ответ.
  bool _refused(Map<String, Object?> res) {
    final Object? refusal = res['error'];
    if (refusal is String && refusal.isNotEmpty) {
      _notify(refusal);
      return true;
    }
    return false;
  }

  Future<void> _toggle(Map<String, Object?> storage) async {
    if (!await _gateSources()) return;
    final bool enabled = _truthy(storage['enabled']);
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'storage_enable',
          <String, Object?>{'id': storage['id'], 'enabled': !enabled});
      if (_refused(res)) return;
      await _read();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  Future<void> _setDefault(Map<String, Object?> storage) async {
    if (!await _gateSources()) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'storage_set_default', <String, Object?>{'id': storage['id']});
      if (_refused(res)) return;
      final Object? chosen = res['default_storage_id'];
      setState(() => _defaultId = chosen is String ? chosen : '');
      await _read();
      widget.onReload?.call();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  Future<void> _applyPath(Map<String, Object?> storage) async {
    final String path = _editor('${storage['id']}', '${storage['path'] ?? ''}')
        .text.trim();
    if (path.isEmpty) {
      // Тот же канон: пустой путь назван причиной до запроса (§8).
      _notify(_L10n.storagePathNone);
      return;
    }
    if (!await _gateSources()) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'storage_set_path', <String, Object?>{'id': storage['id'], 'path': path});
      if (_refused(res)) return;
      // Список перечитывается первым, сводка остаётся подписью после:
      // молча «переехало» без перечитывания зависло бы на старом пути,
      // а перечитывание без сводки выглядело молчанием (канон 5116).
      await _read();
      _notify('${_L10n.storagesCardMoved}${res['files'] ?? 0}${_L10n.storagesCardMovedPresent}${res['present'] ?? 0}');
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  /// Диалог по §3.8: ловушка Tab и Escape, вход ведётся на «-decline» -
  /// разрушительная ветка не принимается по Enter.
  Future<bool> _askDialog({
    required String title,
    required String text,
    required String accept,
    String? decline,
  }) async {
    final bool? result = await showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => DialogScaffold(
        title: title,
        exitName: 'decline',
        showExitIcon: false,
        body: (BuildContext context, DialogTrap trap) => <Widget>[
          Text(text, style: Theme.of(context).textTheme.bodyMedium),
        ],
        actions: (BuildContext context, DialogTrap trap) => <Widget>[
          FilledButton(
            focusNode: trap.node('accept'),
            onPressed: () => Navigator.pop(context, true),
            child: Text(accept),
          ),
          OutlinedButton(
            focusNode: trap.node('decline'),
            onPressed: () => Navigator.pop(context, false),
            child: Text(decline ?? _L10n.bulkBarDeclineLabel),
          ),
        ],
      ),
    );
    return result == true;
  }

  /// Отвязка по канону: подсчёт (право read), диалог с суммой потерь,
  /// вопрос про след папки, потом `storage_detach {id, keep_trace}`.
  Future<void> _detach(Map<String, Object?> storage) async {
    final Access access = _access ?? await widget.facade.access();
    if (!access.has(kStorageReadScope)) {
      _notify(access.denial(kStorageReadScope));
      return;
    }
    final Map<String, Object?> preview;
    try {
      preview = await widget.facade.call(
          'storage_preview_detach', <String, Object?>{'id': storage['id']});
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
      return;
    }
    if (_refused(preview)) return;
    final String label = '${preview['label'] ?? ''}';
    final String summary = '${_L10n.storagesCardDetachPromptHead}$label${_L10n.storagesCardDetachPromptFiles}'
        '${preview['files'] ?? 0}${_L10n.storagesCardDetachPromptDetached}${preview['detached'] ?? 0}'
        '${_L10n.storagesCardDetachPromptLocal}${preview['local_deleted'] ?? 0}'
        '${_L10n.storagesCardDetachPromptKept}${preview['kept_elsewhere'] ?? 0}${_L10n.storagesCardDetachPromptAsk}';
    final bool decided = await _askDialog(
      title: '${_L10n.storagesCardDetachPromptHead}$label${_L10n.storagesCardDetachPromptAsk}',
      text: summary,
      accept: _L10n.storagesCardStorageDetach,
    );
    if (!decided) return;
    final bool keepTrace = await _askDialog(
      title: 'Оставить след папки?',
      text: _L10n.storagesCardTracePrompt,
      accept: _L10n.storagesCardTraceAccept,
      decline: _L10n.storagesCardTraceDecline,
    );
    if (!await _gateSources()) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'storage_detach',
          <String, Object?>{'id': storage['id'], 'keep_trace': keepTrace});
      if (_refused(res)) return;
      final String summary = '${_L10n.storagesCardDetachedToastHead}${res['label'] ?? ''}'
          '${_L10n.storagesCardDetachedToastRemoved}${res['files_removed'] ?? 0}'
          '${_truthy(res['kept_trace']) ? kKeptTrace : ''}';
      await _read();
      _notify(summary);
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  Future<void> _restore(Map<String, Object?> storage) async {
    if (!await _gateSources()) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'storage_restore', <String, Object?>{'id': storage['id']});
      if (_refused(res)) return;
      await _read();
      _notify(_L10n.storagesCardRestoredToast);
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  Future<void> _forget(Map<String, Object?> storage) async {
    final bool decided = await _askDialog(
      title: 'Удалить след папки совсем?',
      text: _L10n.storagesCardForgetPrompt,
      accept: _L10n.storagesCardForgetAccept,
    );
    if (!decided) return;
    if (!await _gateSources()) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'storage_forget', <String, Object?>{'id': storage['id']});
      if (_refused(res)) return;
      await _read();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  /// «Проверить доступность» - проверка идёт фоном на сервере (сеть может
  /// висеть); ход читается из журнала и из перечитывания списка.
  Future<void> _check() async {
    if (!await _gateSources()) return;
    try {
      final Map<String, Object?> res = await widget.facade.call('storage_check', null);
      if (_refused(res)) return;
      _notify(_L10n.storagesCardChecking);
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  /// Добавление папки текстом (проводник удалён с окном, §2, §4): сервер
  /// решает hint - «уже есть», «я эту папку знаю» (отвязанную - вернуть,
  /// переезд - указать новый путь). Тот же канон `addStorageAtPath`.
  Future<void> _add() async {
    final String path = _newPath.text.trim();
    if (path.isEmpty) {
      _notify(_L10n.storagePathNone);
      return;
    }
    if (!await _gateSources()) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'storage_add', <String, Object?>{'path': path});
      if (_refused(res)) return;
      final Object? rawStorage = res['storage'];
      final Map<String, Object?> storage = rawStorage is Map
          ? Map<String, Object?>.from(rawStorage)
          : <String, Object?>{};
      final String label = '${storage['label'] ?? ''}';
      final Object? hint = res['hint'];
      if (hint == 'already') {
        await _read();
        _notify(_L10n.storagesCardAlreadyAdded);
        return;
      }
      if (hint == 'detached' ||
          (hint == 'known_root' && storage['status'] != 'active')) {
        final String prompt =
            '${_L10n.storagesCardRestorePromptHead}$label${_L10n.storagesCardRestorePromptTail}';
        if (!await _askDialog(
            title: prompt, text: prompt, accept: _L10n.storagesCardStorageRestore)) {
          return;
        }
        if (!await _gateSources()) return;
        final Map<String, Object?> back = await widget.facade.call(
            'storage_restore', <String, Object?>{'id': storage['id']});
        if (_refused(back)) return;
        await _read();
        _notify('${_L10n.storagesCardRestorePromptHead}$label${_L10n.storagesCardRestoredNamedTail}');
        return;
      }
      if (hint == 'known_root' && '${storage['path'] ?? ''}' != path) {
        final String prompt = '${_L10n.storagesCardMovedPromptHead}$label${_L10n.storagesCardMovedPromptMiddle}'
            '${storage['path'] ?? ''}${_L10n.storagesCardMovedPromptTail}';
        if (!await _askDialog(
            title: prompt, text: prompt, accept: _L10n.storagePathApply)) {
          return;
        }
        if (!await _gateSources()) return;
        final Map<String, Object?> moved = await widget.facade.call(
            'storage_set_path',
            <String, Object?>{'id': storage['id'], 'path': path});
        if (_refused(moved)) return;
        await _read();
        _notify('${_L10n.storagesCardMoved}${moved['files'] ?? 0}${_L10n.storagesCardMovedPresent}${moved['present'] ?? 0}');
        return;
      }
      await _read();
      _notify('${_L10n.storagesCardAddedToast}$label');
      widget.onReload?.call();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  Widget _noticeLine(BuildContext context, String text) {
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s3),
      child: Semantics(
        liveRegion: true,
        label: text,
        child: Text(text, style: Theme.of(context).textTheme.bodySmall),
      ),
    );
  }

  Widget _dot(BuildContext context, Map<String, Object?> storage) {
    final String themeId = themeIdOf(context);
    final bool active = storage['status'] == 'active';
    final bool available = _truthy(storage['available']);
    final String role = !active ? 'muted' : (available ? 'ok' : 'err');
    return Semantics(
      label: storageStateText(storage),
      child: Container(
        width: kMetrics.s3,
        height: kMetrics.s3,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          // Канон: .storage-dot - заполнение --ok; bad и off - кольцо
          // --err и --muted. Кольцо читается 2 px вместо канонных 1.5 px
          // (расхождение формы названо в ui_flutter/README).
          color: role == 'ok' ? roleColor(themeId, 'ok') : Colors.transparent,
          border: Border.all(
            color: roleColor(themeId, role),
            width: kMetrics.s1,
          ),
        ),
      ),
    );
  }

  Widget _row(BuildContext context, Map<String, Object?> storage) {
    final ThemeData theme = Theme.of(context);
    final bool active = storage['status'] == 'active';
    final String id = '${storage['id']}';
    final List<Widget> actions = <Widget>[];
    if (active) {
      actions.add(RadioGroup<String>(
        // Тот же канон radio «по умолчанию»: выбор решает сервер
        // (storage_set_default), снимок перечитывается; подпись группы
        // читается AT, как `<span>по умолчанию</span>` канона.
        groupValue: _defaultId,
        onChanged: (String? value) => _setDefault(storage),
        child: Semantics(
          label: _L10n.storagesCardStorageDefault,
          child: Radio<String>(value: id),
        ),
      ));
      actions.add(TextButton(
        onPressed: () => _toggle(storage),
        child: Text(_truthy(storage['enabled']) ? _L10n.storagesCardStorageEnableOff : _L10n.storagesCardStorageEnableOn),
      ));
      actions.add(ConstrainedBox(
        constraints: BoxConstraints(minWidth: kMetrics.target * 4),
        child: TextField(
          controller: _editor(id, '${storage['path'] ?? ''}'),
          onSubmitted: (String text) => _applyPath(storage),
          decoration: InputDecoration(
            labelText: _L10n.storagePathLabel,
            hintText: _L10n.storagePathTip,
          ),
        ),
      ));
      actions.add(TextButton(onPressed: () => _applyPath(storage),
          child: Text(_L10n.storagePathApply)));
      actions.add(TextButton(onPressed: () => _detach(storage),
          child: Text(_L10n.storagesCardStorageDetach)));
    } else {
      actions.add(TextButton(onPressed: () => _restore(storage),
          child: Text(_L10n.storagesCardStorageRestore)));
      actions.add(TextButton(onPressed: () => _forget(storage),
          child: Text(_L10n.storagesCardStorageForget)));
    }
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s3),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          // Шапка строки переносится: метка хранилища ужимается под ширину
          // окна и масштаб текста, а состояние и свободное место уходят на
          // следующую строку вместо края (RenderFlex overflow при 600 px и
          // масштабе 2.0). Ширина - вся ширина карточки, поэтому spaceBetween
          // держит прежний вид на широком окне (метка слева, состояние и
          // место справа), а на узком раскладывает по строкам. Точка состояния
          // живёт в одном Row с меткой и не остаётся одна на строке.
          SizedBox(
            width: double.infinity,
            child: Wrap(
              spacing: kMetrics.s2,
              runSpacing: kMetrics.s1,
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: <Widget>[
                    _dot(context, storage),
                    SizedBox(width: kMetrics.s2),
                    Flexible(
                      child: Text('${storage['label'] ?? id}',
                          style: theme.textTheme.bodyMedium),
                    ),
                  ],
                ),
                Wrap(
                  spacing: kMetrics.s2,
                  runSpacing: kMetrics.s1,
                  children: <Widget>[
                    Text(storageStateText(storage),
                        style: theme.textTheme.bodySmall),
                    Text(storageFreeText(storage),
                        style: theme.textTheme.bodySmall),
                  ],
                ),
              ],
            ),
          ),
          Text('${storage['path'] ?? ''}', style: theme.textTheme.bodySmall),
          Wrap(
            spacing: kMetrics.s2,
            runSpacing: kMetrics.s2,
            alignment: WrapAlignment.start,
            children: actions,
          ),
        ],
      ),
    );
  }

  Widget _heading(BuildContext context) {
    final List<Map<String, Object?>>? rows = _storages;
    final String caption = rows == null
        ? (_notice.isNotEmpty ? _notice : _L10n.storagesCardStoragesPending)
        : (rows.isEmpty ? '${_L10n.storagesCardStoragesEmpty} ${_L10n.storageClientNote}' : '');
    if (caption.isEmpty) {
      return const SizedBox.shrink();
    }
    return Semantics(
      // Тот же `role="status" aria-live`: список перестроен после записи,
      // AT читает изменение без фокуса.
      liveRegion: true,
      label: caption,
      child: Text(caption, style: Theme.of(context).textTheme.bodyMedium),
    );
  }

  @override
  Widget build(BuildContext context) {
    final List<Map<String, Object?>>? rows = _storages;
    final List<Widget> children = <Widget>[_heading(context)];
    if (rows != null) {
      children.addAll(<Widget>[
        for (final Map<String, Object?> row in rows) _row(context, row),
      ]);
    }
    children.add(dialogHint(context, _L10n.storagePathTip));
    children.add(Wrap(
      spacing: kMetrics.gapCta,
      runSpacing: kMetrics.s2,
      alignment: WrapAlignment.start,
      children: <Widget>[
        ConstrainedBox(
          constraints: BoxConstraints(minWidth: kMetrics.target * 4),
          child: TextField(
            controller: _newPath,
            onSubmitted: (String text) => _add(),
            decoration: InputDecoration(
              labelText: _L10n.storagePathLabel,
              hintText: _L10n.storagePathLabel.toLowerCase(),
            ),
          ),
        ),
        OutlinedButton(onPressed: _add, child: Text(_L10n.storageAddLabel)),
        OutlinedButton(onPressed: _check, child: Text(_L10n.storageCheckLabel)),
      ],
    ));
    if (_notice.isNotEmpty && rows != null) {
      children.add(_noticeLine(context, _notice));
    }
    return Padding(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s3),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children),
    );
  }
}