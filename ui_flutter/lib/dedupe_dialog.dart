/// Диалог «Сверка и дубликаты» (W6): тот же канон, что оверлей
/// `dedupe-overlay` (ui_src/index.html:578-587), тела `renderVerify`
/// (ui_src/app.js:1338-1371), `dedupeHtml` (app.js:2699-2748) и
/// `bindDedupe` (app.js:2750-2803), плюс цели домена app/api/verify.py:
/// `verify_start`/`verify_stop` (форма запроса - тот же `repackRequest`,
/// app.js:2542-2546), `repair_broken`, `duplicates` и `dedupe_resolve`.
///
/// Права (app/http/scopes.py): проверка и разбор копий - `sources`, ремонт
/// битых - `queue`, список дубликатов - `read`; право подписывается до
/// запроса (§4), отказ сервера называется его текстом (§8).
///
/// Ход проверки читается из `poll` поля `verify` (app.js:1101-1110,
/// app/api/core.py:126-128); ход и итог не выдумываются. Непрочитанное
/// названо источником, пустой список копий не выдаётся за «копий нет» до
/// ответа сервера (§8).
///
/// Разрушительный шаг (удаление копий с диска) идёт через диалог §3.8
/// `DiskConfirmDialog` (migrate_dialog.dart): имя операции, N файлов, галка,
/// вход - на отказ; отказ бэкенда оставляет диалог и выбор как были.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'grid_cells.dart' show humanSizeOf;
import 'library_view.dart' show kPollIntervalMs;
import 'migrate_dialog.dart' show DiskConfirmDialog;
import 'repack_dialog.dart' show repackRequestFor;
import 'theme.dart';
import 'i18n.dart';

/// Заголовок оверлея канона (ui_src/index.html:582).
const String kDedupeTitle = 'Сверка и дубликаты';

/// Подпись кнопки toolbar канона (ui_src/index.html:130-131).
const String kDedupeToolbarLabel = 'Дубликаты';

// -- проверка целостности (канон renderVerify, app.js:1338-1371) --------------

/// Кнопка проверки и её идущая форма (app.js:1344-1345).
const String kVerifyButton = 'Целостность';
const String kVerifyStopLabel = 'Остановить проверку';
const String kVerifyProgressPrefix = 'Проверка ';
const String kVerifyProgressDot = ' · ';
const String kVerifyRepairPrefix = 'Перекачать битые (';
const String kVerifyRepairSuffix = ')';
const String kVerifyHide = 'Скрыть';
const String kVerifyHashMismatch = ' - хеш не совпал';
const String kVerifyQueuedPrefix = 'В очередь поставлено: ';

/// Ход проверки не прочитан: подпись называет источник (poll поле verify) и
/// не обещает ни прогона, ни пустого итога (§8).
const String kVerifyPendingState = 'проверка не прочитана - состояние пусто до '
    'ответа сервера (poll поле verify)';

/// Право проверки и разбора копий - sources, ремонт битых - queue
/// (app/http/scopes.py: verify_start/verify_stop/dedupe_resolve/repair_broken).
const String kVerifyScope = 'sources';
const String kRepairScope = 'queue';

// -- дубликаты и возможные переезды (канон dedupeHtml, app.js:2699-2748) --------

const String kDedupeMovesPrefix = 'Возможные переезды (';
const String kDedupeMovesHint = 'Файл совпал по хешу с записью, которая '
    'указывает на недоступное хранилище: проверить нечем, поэтому я не стал '
    'гадать. Скажите, что произошло.';
const String kDedupeMoveKeep = 'Переехал';
const String kDedupeMoveCopy = 'Это копия';
const String kDedupeFromPrefix = 'запись была в: ';
const String kDedupeFromUnknown = 'неизвестном месте';
const String kDedupeGroupsPrefix = 'Дубликаты (';
const String kDedupeGroupsMiddle = ' групп, ';
const String kDedupeGroupsSuffix = ' файлов)';
const String kDedupeHint = 'Оставьте одну копию - остальные будут удалены с '
    'диска вместе с их сайдкарами.';
const String kDedupeKeepSelected = 'Оставить выбранную';
const String kDedupeEmpty = 'Копий не найдено: у каждого видео на диске '
    'лежит одна копия.';
const String kDedupeKeptPrefix = 'Оставлена копия: ';
const String kDedupePartialSuffix = ' (часть не удалилась)';
const String kDedupeCopyToast = 'Принято: пара остаётся в разделе «Дубликаты»';
const String kDedupeChooseKeep = 'Выберите, какую копию оставить';
const String kDedupeSectionTitle = 'Дубликаты';

/// Подтверждение удаления копий (§3.8): заголовок - вопрос канона
/// (app.js:2789), тело называет оставляемый путь и число удаляемых файлов.
const String kDedupeConfirmTitle = 'Удалить остальные копии с диска?';
const String kDedupeConfirmHead = 'Останется: ';
const String kDedupeConfirmCountPrefix = '. Будет удалено файлов: ';
const String kDedupeConfirmCheck = 'Я понимаю и подтверждаю';

/// Список копий не прочитан: подпись называет источник (цель duplicates) и
/// не выдаёт молчание за пустой список (§8).
const String kDuplicatesPending = 'дубликаты не прочитаны - список пуст до '
    'ответа сервера (цель duplicates)';

/// Ответ без поля `groups`: это непрочитанное, а не «копий нет» (§8).
const String kDuplicatesNoField = 'ответ сервера без поля groups';

/// Право чтения списка копий (app/http/scopes.py: duplicates - read).
const String kDedupeReadScope = 'read';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get dedupeDialogVerifyProgressPrefix => AppI18n.text((l10n) => l10n.uiDedupeDialogVerifyProgressPrefix, kVerifyProgressPrefix);
  static String get dedupeDialogVerifyQueuedPrefix => AppI18n.text((l10n) => l10n.uiDedupeDialogVerifyQueuedPrefix, kVerifyQueuedPrefix);
  static String get dedupeDialogDedupeKeptPrefix => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeKeptPrefix, kDedupeKeptPrefix);
  static String get dedupeDialogDedupeConfirmCountPrefix => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeConfirmCountPrefix, kDedupeConfirmCountPrefix);
  static String get dedupeDialogVerifyHashMismatch => AppI18n.text((l10n) => l10n.uiDedupeDialogVerifyHashMismatch, kVerifyHashMismatch);
  static String get dedupeDialogVerifyRepairPrefix => AppI18n.text((l10n) => l10n.uiDedupeDialogVerifyRepairPrefix, kVerifyRepairPrefix);
  static String get dedupeDialogDedupeSectionTitle => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeSectionTitle, kDedupeSectionTitle);
  static String get dedupeDialogDedupeGroupsMiddle => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeGroupsMiddle, kDedupeGroupsMiddle);
  static String get dedupeDialogDedupeGroupsSuffix => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeGroupsSuffix, kDedupeGroupsSuffix);
  static String get dedupeDialogDedupeMovesPrefix => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeMovesPrefix, kDedupeMovesPrefix);
  static String get dedupeDialogDedupeFromPrefix => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeFromPrefix, kDedupeFromPrefix);
  static String get dedupeDialogDedupeTitle => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeTitle, kDedupeTitle);
  static String get dedupeDialogVerifyButton => AppI18n.text((l10n) => l10n.uiDedupeDialogVerifyButton, kVerifyButton);
  static String get dedupeDialogVerifyStopLabel => AppI18n.text((l10n) => l10n.uiDedupeDialogVerifyStopLabel, kVerifyStopLabel);
  static String get dedupeDialogVerifyHide => AppI18n.text((l10n) => l10n.uiDedupeDialogVerifyHide, kVerifyHide);
  static String get dedupeDialogVerifyPendingState => AppI18n.text((l10n) => l10n.uiDedupeDialogVerifyPendingState, kVerifyPendingState);
  static String get dedupeDialogDedupeMovesHint => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeMovesHint, kDedupeMovesHint);
  static String get dedupeDialogDedupeMoveKeep => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeMoveKeep, kDedupeMoveKeep);
  static String get dedupeDialogDedupeMoveCopy => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeMoveCopy, kDedupeMoveCopy);
  static String get dedupeDialogDedupeHint => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeHint, kDedupeHint);
  static String get dedupeDialogDedupeKeepSelected => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeKeepSelected, kDedupeKeepSelected);
  static String get dedupeDialogDedupeEmpty => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeEmpty, kDedupeEmpty);
  static String get dedupeDialogDedupeCopyToast => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeCopyToast, kDedupeCopyToast);
  static String get dedupeDialogDedupeChooseKeep => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeChooseKeep, kDedupeChooseKeep);
  static String get dedupeDialogDedupeConfirmTitle => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeConfirmTitle, kDedupeConfirmTitle);
  static String get dedupeDialogDedupeConfirmHead => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeConfirmHead, kDedupeConfirmHead);
  static String get dedupeDialogDedupeConfirmCheck => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeConfirmCheck, kDedupeConfirmCheck);
  static String get dedupeDialogDuplicatesPending => AppI18n.text((l10n) => l10n.uiDedupeDialogDuplicatesPending, kDuplicatesPending);
  static String get dedupeDialogDuplicatesNoField => AppI18n.text((l10n) => l10n.uiDedupeDialogDuplicatesNoField, kDuplicatesNoField);
  static String get dedupeDialogDedupeFromUnknown => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupeFromUnknown, kDedupeFromUnknown);
  static String get dedupeDialogDedupePartialSuffix => AppI18n.text((l10n) => l10n.uiDedupeDialogDedupePartialSuffix, kDedupePartialSuffix);
}

/// Проверка идёт: сервер отдаёт bool, подмена теста - 1.
bool verifyRunning(Map<String, Object?>? state) =>
    state != null && (state['running'] == true || state['running'] == 1);

/// Подпись хода канона (app.js:1350-1351): «Проверка done / total · current».
String verifyProgressText(Map<String, Object?> state) {
  final String base = '${_L10n.dedupeDialogVerifyProgressPrefix}${state['done'] ?? 0}'
      ' / ${state['total'] ?? 0}';
  final Object? current = state['current'];
  return current is String && current.isNotEmpty
      ? '$base$kVerifyProgressDot$current'
      : base;
}

class DedupeDialog extends StatefulWidget {
  const DedupeDialog({
    super.key,
    required this.facade,
    required this.access,
    required this.selectedIds,
    required this.scope,
    this.scan,
    this.autoVerify = false,
  });

  final Facade facade;
  final Access access;
  final List<int> selectedIds;
  final Map<String, Object?> scope;

  /// Снимок `scan` из poll: возможные переезды (`possible_moves`) и счётчики
  /// сверки - тот же источник, что `state.scan` канона (app.js:2687-2690).
  final Map<String, Object?>? scan;

  /// Открыт кнопкой «Целостность» канона - проверка начинается сразу
  /// (`runVerify`, app.js:7373).
  final bool autoVerify;

  @override
  State<DedupeDialog> createState() => _DedupeDialogState();
}

class _DedupeDialogState extends State<DedupeDialog> {
  Map<String, Object?>? _verify;
  Map<String, Object?>? _duplicates;
  String? _duplicatesError;
  String? _notice;
  bool _verifyHidden = false;
  bool _autoStarted = false;
  Timer? _ticker;

  /// Разобранные «возможные переезды» - тот же `state.dedupeResolved`
  /// канона (app.js:63): строка больше не напоминает о себе до
  /// пересканирования.
  final Set<String> _resolved = <String>{};

  /// Какую копию группы оставить: video_id -> file_id (канон - radio с
  /// первой выбранной по умолчанию, app.js:2732-2735).
  final Map<int, int> _keep = <int, int>{};

  Map<String, Object?> _request() =>
      repackRequestFor(widget.selectedIds, widget.scope);

  @override
  void initState() {
    super.initState();
    _readState();
    _loadDuplicates();
  }

  @override
  void dispose() {
    _ticker?.cancel();
    super.dispose();
  }

  Future<void> _readState() async {
    try {
      final Map<String, Object?> res =
          await widget.facade.call('poll', <String, Object?>{'since': 0});
      if (!mounted) return;
      final Object? raw = res['verify'];
      if (raw is Map) {
        setState(() => _verify = Map<String, Object?>.from(raw));
      }
      final bool running = verifyRunning(_verify);
      if (running && _ticker == null) {
        _ticker = Timer.periodic(
            Duration(milliseconds: kPollIntervalMs), (_) => _readState());
      } else if (!running && _ticker != null) {
        _ticker!.cancel();
        _ticker = null;
      }
      if (widget.autoVerify && !_autoStarted && _verify != null && !running) {
        _autoStarted = true;
        await _startVerify();
      }
    } on ApiFailure catch (failure) {
      if (mounted) setState(() => _notice = failure.reason);
    }
  }

  Future<void> _loadDuplicates() async {
    if (!widget.access.has(kDedupeReadScope)) {
      setState(() => _duplicatesError =
          widget.access.denial(kDedupeReadScope));
      return;
    }
    try {
      final Map<String, Object?> res =
          await widget.facade.call('duplicates', null);
      if (!mounted) return;
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _duplicatesError = refusal);
        return;
      }
      if (res['groups'] is! List) {
        // Молчание сервера - непрочитанное, а не «копий нет» (§8).
        setState(() => _duplicatesError = _L10n.dedupeDialogDuplicatesNoField);
        return;
      }
      setState(() {
        _duplicates = res;
        _duplicatesError = null;
      });
    } on ApiFailure catch (failure) {
      if (mounted) setState(() => _duplicatesError = failure.reason);
    }
  }

  bool _gate(String scope) {
    if (widget.access.has(scope)) return true;
    setState(() => _notice = widget.access.denial(scope));
    return false;
  }

  Future<void> _startVerify() async {
    if (!_gate(kVerifyScope)) return;
    await _send('verify_start', _request());
  }

  Future<void> _stopVerify() async {
    if (!_gate(kVerifyScope)) return;
    await _send('verify_stop', null);
  }

  Future<void> _repairBroken() async {
    if (!_gate(kRepairScope)) return;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('repair_broken', null);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _notice = refusal);
        return;
      }
      setState(() => _notice = '${_L10n.dedupeDialogVerifyQueuedPrefix}${res['queued'] ?? 0}');
    } on ApiFailure catch (failure) {
      if (mounted) setState(() => _notice = failure.reason);
    }
  }

  Future<void> _send(String name, Object? request) async {
    try {
      final Map<String, Object?> res =
          await widget.facade.call(name, request);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _notice = refusal);
        return;
      }
      await _readState();
    } on ApiFailure catch (failure) {
      if (mounted) setState(() => _notice = failure.reason);
    }
  }

  /// «Переехал»: оставить новый путь, строку старого убрать - та же цель и
  /// тело, что канон (app.js:2754-2766: `{video_id, keep_path}`).
  Future<void> _resolveMove(Map<String, Object?> move) async {
    if (!_gate(kVerifyScope)) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'dedupe_resolve', <String, Object?>{
        'video_id': move['video_id'],
        'keep_path': move['path'],
      });
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _notice = refusal);
        return;
      }
      setState(() {
        _resolved.add('${move['path']}');
        _notice = '${_L10n.dedupeDialogDedupeKeptPrefix}${res['kept'] ?? ''}';
      });
      await _loadDuplicates();
    } on ApiFailure catch (failure) {
      if (mounted) setState(() => _notice = failure.reason);
    }
  }

  /// «Это копия» канона: пара остаётся в разделе «Дубликаты», строка
  /// скрывается до пересканирования (app.js:2768-2779) - диск не трогается.
  void _acceptCopy(Map<String, Object?> move) {
    setState(() {
      _resolved.add('${move['path']}');
      _notice = _L10n.dedupeDialogDedupeCopyToast;
    });
  }

  /// «Оставить выбранную»: разрушительный шаг идёт через диалог §3.8 с
  /// именем и N удаляемых файлов; только галка включает «Принять».
  Future<void> _resolveGroup(Map<String, Object?> group) async {
    if (!_gate(kVerifyScope)) return;
    final int videoId = (group['video_id'] as num?)?.toInt() ?? 0;
    final List<Object?> files = group['files'] as List? ?? const <Object?>[];
    final int keepId = _keep[videoId] ??
        (files.isNotEmpty && files.first is Map
            ? ((files.first as Map)['id'] as num?)?.toInt() ?? 0
            : 0);
    if (keepId == 0) {
      setState(() => _notice = _L10n.dedupeDialogDedupeChooseKeep);
      return;
    }
    String keepPath = '';
    for (final Object? file in files) {
      if (file is Map && (file['id'] as num?)?.toInt() == keepId) {
        keepPath = '${file['path'] ?? ''}';
      }
    }
    final int removed = files.isEmpty ? 0 : files.length - 1;
    final bool? accepted = await showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'отклонить удаление копий',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      routeSettings: const RouteSettings(name: 'confirm-dedupe'),
      builder: (BuildContext context) => DiskConfirmDialog(
        title: _L10n.dedupeDialogDedupeConfirmTitle,
        head: _L10n.dedupeDialogDedupeConfirmHead,
        label: keepPath,
        tail: '${_L10n.dedupeDialogDedupeConfirmCountPrefix}$removed',
        checkLabel: _L10n.dedupeDialogDedupeConfirmCheck,
      ),
    );
    if (accepted != true || !mounted) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'dedupe_resolve', <String, Object?>{
        'video_id': videoId,
        'keep_file_id': keepId,
      });
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _notice = refusal);
        return;
      }
      final bool errors = (res['errors'] as List? ?? const <Object?>[]).isNotEmpty;
      setState(() => _notice = '${_L10n.dedupeDialogDedupeKeptPrefix}${res['kept'] ?? ''}'
          '${errors ? _L10n.dedupeDialogDedupePartialSuffix : ''}');
      await _loadDuplicates();
    } on ApiFailure catch (failure) {
      if (mounted) setState(() => _notice = failure.reason);
    }
  }

  /// Значение снимка дубликатов, если он прочитан и право чтения есть;
  /// иначе null - подпись назовёт непрочитанное (§8).
  Object? _dupValue(String key) {
    final Map<String, Object?>? data = _duplicates;
    if (data == null || !widget.access.has(kDedupeReadScope)) return null;
    return data[key];
  }

  List<Map<String, Object?>> _moves() {    final Object? raw = widget.scan?['possible_moves'];
    if (raw is! List) return <Map<String, Object?>>[];
    return <Map<String, Object?>>[
      for (final Object? item in raw)
        if (item is Map && !_resolved.contains('${item['path']}'))
          Map<String, Object?>.from(item),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final Map<String, Object?> verify = _verify ?? <String, Object?>{};
    final bool running = verifyRunning(_verify);
    final Object? summary = verify['summary'];
    final String? summaryText =
        summary is String && summary.isNotEmpty ? summary : null;
    final bool finished = !running && summaryText != null;
    final int brokenTotal =
        (verify['broken_total'] as num?)?.toInt() ?? 0;
    final List<Map<String, Object?>> groups =
        (widget.access.has(kDedupeReadScope)
            ? (_duplicates?['groups'] as List? ?? const <Object?>[])
            : const <Object?>[])
        .whereType<Map>()
        .map((Map<Object?, Object?> item) => Map<String, Object?>.from(item))
        .toList();
    final List<Map<String, Object?>> moves = _moves();
    final Object? copiesRaw = _dupValue('count');
    final int copies = copiesRaw is num ? copiesRaw.toInt() : 0;
    final Object? filesRaw = _dupValue('files');
    final int files = filesRaw is num ? filesRaw.toInt() : 0;
    return DialogScaffold(
      title: _L10n.dedupeDialogDedupeTitle,
      exitName: 'exit',
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        if (running) ...<Widget>[
          SizedBox(height: kMetrics.s2),
          LinearProgressIndicator(
            value: (verify['total'] as num? ?? 0) > 0
                ? (verify['done'] as num? ?? 0).toDouble() /
                    (verify['total'] as num).toDouble()
                : null,
          ),
          _line(verifyProgressText(verify)),
        ],
        if (_verify == null)
          dialogHint(context, _L10n.dedupeDialogVerifyPendingState)
        else if (!running && !_verifyHidden && finished) ...<Widget>[
          _line(summaryText),
          for (final Object? row
              in (verify['broken'] as List? ?? const <Object?>[]).take(20))
            if (row is Map)
              _line('${row['title'] ?? row['path'] ?? ''}${_L10n.dedupeDialogVerifyHashMismatch}'),
          if (brokenTotal > 0)
            Padding(
              padding: EdgeInsets.only(top: kMetrics.s2),
              child: Wrap(
                spacing: kMetrics.s2,
                children: <Widget>[
                  OutlinedButton(
                    focusNode: trap.node('repair'),
                    onPressed: _repairBroken,
                    child: Text('${_L10n.dedupeDialogVerifyRepairPrefix}$brokenTotal'
                        '$kVerifyRepairSuffix'),
                  ),
                  TextButton(
                    focusNode: trap.node('hide'),
                    onPressed: () => setState(() => _verifyHidden = true),
                    child: Text(_L10n.dedupeDialogVerifyHide),
                  ),
                ],
              ),
            ),
        ],
        Row(
          children: <Widget>[
            OutlinedButton(
              focusNode: trap.node('verify'),
              onPressed: running ? _stopVerify : _startVerify,
              child: Text(running ? _L10n.dedupeDialogVerifyStopLabel : _L10n.dedupeDialogVerifyButton),
            ),
          ],
        ),
        Divider(color: theme.colorScheme.outlineVariant),
        if (copies > 0)
          Semantics(
            header: true,
            child: Text(
                '${_L10n.dedupeDialogDedupeSectionTitle} '
                '($copies${_L10n.dedupeDialogDedupeGroupsMiddle}$files${_L10n.dedupeDialogDedupeGroupsSuffix})',
                style: theme.textTheme.titleSmall),
          ),
        if (moves.isNotEmpty) ...<Widget>[
          _line('${_L10n.dedupeDialogDedupeMovesPrefix}${moves.length})'),
          dialogHint(context, _L10n.dedupeDialogDedupeMovesHint),
          for (final Map<String, Object?> move in moves)
            Padding(
              padding: EdgeInsets.only(top: kMetrics.s2),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text('${move['title'] ?? move['path'] ?? ''}',
                      style: theme.textTheme.bodySmall),
                  Text('${move['path'] ?? ''}',
                      style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant)),
                  Text('${_L10n.dedupeDialogDedupeFromPrefix}'
                      '${move['from'] ?? _L10n.dedupeDialogDedupeFromUnknown}',
                      style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant)),
                  Wrap(
                    spacing: kMetrics.s2,
                    children: <Widget>[
                      OutlinedButton(
                        onPressed: () => _resolveMove(move),
                        child: Text(_L10n.dedupeDialogDedupeMoveKeep),
                      ),
                      TextButton(
                        onPressed: () => _acceptCopy(move),
                        child: Text(_L10n.dedupeDialogDedupeMoveCopy),
                      ),
                    ],
                  ),
                ],
              ),
            ),
        ],
        if (_duplicatesError != null)
          dialogNotice(context, _duplicatesError!)
        else if (_duplicates == null)
          dialogHint(context, _L10n.dedupeDialogDuplicatesPending)
        else ...<Widget>[
          if (copies > 0) dialogHint(context, _L10n.dedupeDialogDedupeHint),
          for (final Map<String, Object?> group in groups)
            _group(context, group),
          if (copies == 0 && moves.isEmpty)
            dialogHint(context, _L10n.dedupeDialogDedupeEmpty),
        ],
        if (_notice != null) dialogNotice(context, _notice!),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        OutlinedButton(
          focusNode: trap.node('close'),
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Закрыть'),
        ),
      ],
    );
  }

  Widget _group(BuildContext context, Map<String, Object?> group) {
    final ThemeData theme = Theme.of(context);
    final int videoId = (group['video_id'] as num?)?.toInt() ?? 0;
    final List<Object?> files = group['files'] as List? ?? const <Object?>[];
    final int keepId = _keep[videoId] ??
        (files.isNotEmpty && files.first is Map
            ? ((files.first as Map)['id'] as num?)?.toInt() ?? 0
            : 0);
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s3),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text('${group['title'] ?? group['key'] ?? ''}',
              style: theme.textTheme.bodyMedium),
          for (final Object? file in files)
            if (file is Map)
              Semantics(
                // Копия выбирается строкой: канонный radio перенесён
                // строкой с флагом selected (форма названа расхождением,
                // радиогруппа Flutter в этом SDK раздувала память теста).
                button: true,
                selected: (file['id'] as num?)?.toInt() == keepId,
                label: '${file['path'] ?? ''}',
                child: InkWell(
                  onTap: () => setState(() =>
                      _keep[videoId] = (file['id'] as num?)?.toInt() ?? 0),
                  child: Padding(
                    padding: EdgeInsets.symmetric(vertical: kMetrics.s1),
                    child: Row(
                      children: <Widget>[
                        Icon(
                          (file['id'] as num?)?.toInt() == keepId
                              ? Icons.radio_button_checked
                              : Icons.radio_button_unchecked,
                          color: theme.colorScheme.primary,
                        ),
                        SizedBox(width: kMetrics.s2),
                        Expanded(
                          child: Text('${file['path'] ?? ''}',
                              style: theme.textTheme.bodySmall),
                        ),
                        Text('${humanSizeOf(file['size'])}'
                            '${file['storage'] != null ? ' · ${file['storage']}' : ''}',
                            style: theme.textTheme.bodySmall?.copyWith(
                                color: theme.colorScheme.onSurfaceVariant)),
                      ],
                    ),
                  ),
                ),
              ),
          Padding(
            padding: EdgeInsets.only(top: kMetrics.s2),
            child: OutlinedButton(
              onPressed: () => _resolveGroup(group),
              child: Text(_L10n.dedupeDialogDedupeKeepSelected),
            ),
          ),
        ],
      ),
    );
  }

  Widget _line(String text) => Padding(
        padding: EdgeInsets.only(top: kMetrics.s2),
        child: Text(text, style: Theme.of(context).textTheme.bodySmall),
      );
}
