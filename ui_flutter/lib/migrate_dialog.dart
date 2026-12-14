/// Диалог «Перенос в другое хранилище» (W6): тот же канон, что оверлей
/// `migrate-overlay` (ui_src/index.html:567-576), тело `renderMigrateBody`
/// (ui_src/app.js:2418-2522) и цели `migrate_preview`/`migrate_start`/
/// `migrate_stop` домена app/api/transfer.py. Форма запроса - канон
/// `refreshMigratePreview`/`bindMigrate` (app.js:2373-2381, 2509-2511):
/// `{video_ids: [...], target_storage_id}`; сервер читает ровно эти ключи
/// (`_video_ids` и `_storage_or_error`, app/api/transfer.py:19-47).
///
/// Цель выбирается из `storages_list` - тот же `storageOptionsHtml`
/// (app.js:3115-3127): подпись хранилища плюс « (нет носителя)», без
/// хранилищ - канонный текст «нет хранилищ - добавьте в настройках».
///
/// Права: превью - `read`, старт и остановка - `sources`
/// (app/http/scopes.py), право подписывается до запроса (§4). Старт
/// разрушительный (оригинал удаляется после проверки копии), поэтому он идёт
/// через диалог §3.8 с именем операции, числом файлов и галкой; вход - на
/// отказ, «Принять» до галки неактивна. Ход и итог - `poll` полем `migrate`
/// (app.js:1111-1113, app/api/core.py:123-124), непрочитанное названо (§8).
library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'grid_cells.dart' show humanSizeOf;
import 'library_view.dart' show kPollIntervalMs;
import 'theme.dart';
import 'video_card.dart' show kNoStoragesText, storageLabel;
import 'i18n.dart';

/// Заголовок оверлея канона (ui_src/index.html:571).
const String kMigrateTitle = 'Перенос в другое хранилище';

/// Подпись кнопки панели выделения канона (ui_src/index.html:188-189).
const String kMigrateToolbarLabel = 'Перенести…';

/// Строки тела канона (ui_src/app.js:2418-2522).
const String kMigrateTargetLabel = 'Перенести в:';
const String kMigratePending = 'Считаю, что и сколько переедет…';
const String kMigrateFactFiles = 'Файлов';
const String kMigrateFactBytes = 'Объём';
const String kMigrateFactConflicts = 'Конфликтов имён';
const String kMigrateFactAlready = 'Уже на месте';
const String kMigrateFactMissing = 'Не найдено на диске';
const String kMigrateConflictNote = 'Конфликты пропускаются: в цели уже лежит '
    'файл с тем же именем, но другим содержимым.';
const String kMigrateMissingNote = 'Этих файлов больше нет: их перенести '
    'некуда, следующий скан отметит их как пропавшие.';
const String kMigrateHint = 'Копия проверяется контрольной суммой, оригинал '
    'удаляется последним - только после успешной проверки. Остановку можно '
    'нажать в любой момент.';
const String kMigrateCancel = 'Отмена';
const String kMigrateStartPrefix = 'Начать перенос (';
const String kMigrateStop = 'Остановить';
const String kMigrateClose = 'Закрыть';
const String kMigrateArrowJoin = '  →  ';
const String kMigrateProgressFiles = ' файл(ов) · ';
const String kMigrateProgressOf = ' из ';
const String kMigrateNoTarget = 'хранилище не выбрано - переносить некуда';

/// Подтверждение разрушительного шага (§3.8): имя операции, N файлов и
/// галка; вход ведётся на «Отклонить», «Принять» до галки неактивна.
const String kMigrateConfirmHead = 'Файлов (';
const String kMigrateConfirmTail = ') будет скопировано в целевое хранилище, '
    'оригинал удалится только после проверки контрольной суммы.';
const String kMigrateConfirmCheck = 'Я понимаю и подтверждаю';
const String kDiskAcceptLabel = 'Принять';
const String kDiskDeclineLabel = 'Отклонить';

/// Ход не прочитан: подпись называет источник (poll поле migrate) и не
/// обещает завершённый прогон (§8).
const String kMigratePendingState = 'перенос не прочитан - ход пуст до '
    'ответа сервера (poll поле migrate)';

/// Право целей: превью читает, старт/остановка правят (app/http/scopes.py).
const String kMigrateScope = 'sources';
const String kMigrateReadScope = 'read';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get videoCardNoStoragesText => AppI18n.text((l10n) => l10n.uiVideoCardNoStoragesText, kNoStoragesText);
  static String get migrateDialogMigrateProgressFiles => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateProgressFiles, kMigrateProgressFiles);
  static String get migrateDialogMigrateProgressOf => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateProgressOf, kMigrateProgressOf);
  static String get migrateDialogMigrateStartPrefix => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateStartPrefix, kMigrateStartPrefix);
  static String get migrateDialogMigrateTitle => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateTitle, kMigrateTitle);
  static String get migrateDialogMigrateTargetLabel => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateTargetLabel, kMigrateTargetLabel);
  static String get migrateDialogMigratePending => AppI18n.text((l10n) => l10n.uiMigrateDialogMigratePending, kMigratePending);
  static String get migrateDialogMigrateFactFiles => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateFactFiles, kMigrateFactFiles);
  static String get migrateDialogMigrateFactBytes => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateFactBytes, kMigrateFactBytes);
  static String get migrateDialogMigrateFactConflicts => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateFactConflicts, kMigrateFactConflicts);
  static String get migrateDialogMigrateFactAlready => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateFactAlready, kMigrateFactAlready);
  static String get migrateDialogMigrateFactMissing => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateFactMissing, kMigrateFactMissing);
  static String get migrateDialogMigrateConflictNote => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateConflictNote, kMigrateConflictNote);
  static String get migrateDialogMigrateMissingNote => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateMissingNote, kMigrateMissingNote);
  static String get migrateDialogMigrateHint => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateHint, kMigrateHint);
  static String get btnStop => AppI18n.text((l10n) => l10n.btnStop, kMigrateCancel);
  static String get migrateDialogMigrateStop => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateStop, kMigrateStop);
  static String get migrateDialogMigrateClose => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateClose, kMigrateClose);
  static String get migrateDialogMigrateNoTarget => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateNoTarget, kMigrateNoTarget);
  static String get migrateDialogMigrateConfirmHead => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateConfirmHead, kMigrateConfirmHead);
  static String get migrateDialogMigrateConfirmTail => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateConfirmTail, kMigrateConfirmTail);
  static String get migrateDialogMigrateConfirmCheck => AppI18n.text((l10n) => l10n.uiMigrateDialogMigrateConfirmCheck, kMigrateConfirmCheck);
  static String get migrateDialogDiskAcceptLabel => AppI18n.text((l10n) => l10n.uiMigrateDialogDiskAcceptLabel, kDiskAcceptLabel);
  static String get migrateDialogDiskDeclineLabel => AppI18n.text((l10n) => l10n.uiMigrateDialogDiskDeclineLabel, kDiskDeclineLabel);
  static String get migrateDialogMigratePendingState => AppI18n.text((l10n) => l10n.uiMigrateDialogMigratePendingState, kMigratePendingState);
}

/// Прогон идёт: сервер отдаёт bool, подмена теста - 1.
bool migrateRunning(Map<String, Object?>? state) =>
    state != null && (state['running'] == true || state['running'] == 1);

/// Подпись хода канона (app.js:2430-2432): «done / total файл(ов) ·
/// humanSize(bytes_done) из humanSize(bytes_total)».
String migrateProgressText(Map<String, Object?> state) =>
    '${state['done'] ?? 0} / ${state['total'] ?? 0}${_L10n.migrateDialogMigrateProgressFiles}'
    '${humanSizeOf(state['bytes_done'])}'
    '${_L10n.migrateDialogMigrateProgressOf}${humanSizeOf(state['bytes_total'])}';

class MigrateDialog extends StatefulWidget {
  const MigrateDialog({
    super.key,
    required this.facade,
    required this.access,
    required this.selectedIds,
    required this.storages,
    required this.initialStorageId,
  });

  final Facade facade;
  final Access access;
  final List<int> selectedIds;
  final List<Map<String, Object?>> storages;
  final String initialStorageId;

  @override
  State<MigrateDialog> createState() => _MigrateDialogState();
}

class _MigrateDialogState extends State<MigrateDialog> {
  late String _target = widget.initialStorageId.isNotEmpty
      ? widget.initialStorageId
      : (widget.storages.isEmpty ? '' : '${widget.storages.first['id']}');
  Map<String, Object?>? _preview;
  Map<String, Object?>? _state;
  String? _notice;
  Timer? _ticker;

  @override
  void initState() {
    super.initState();
    _readState();
    _loadPreview();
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
      final Object? raw = res['migrate'];
      if (raw is Map) {
        setState(() => _state = Map<String, Object?>.from(raw));
      }
      final bool running = migrateRunning(_state);
      if (running && _ticker == null) {
        _ticker = Timer.periodic(
            Duration(milliseconds: kPollIntervalMs), (_) => _readState());
      } else if (!running && _ticker != null) {
        _ticker!.cancel();
        _ticker = null;
      }
    } on ApiFailure catch (failure) {
      if (mounted) setState(() => _notice = failure.reason);
    }
  }

  Future<void> _loadPreview() async {
    if (_target.isEmpty) return;
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'migrate_preview', <String, Object?>{
        'video_ids': widget.selectedIds,
        'target_storage_id': _target,
      });
      if (!mounted) return;
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        // Отказ не меняет состояние: прежнее превью и ход остаются.
        setState(() => _notice = refusal);
        return;
      }
      setState(() => _preview = res);
    } on ApiFailure catch (failure) {
      if (mounted) setState(() => _notice = failure.reason);
    }
  }

  bool _gate(String scope) {
    if (widget.access.has(scope)) return true;
    setState(() => _notice = widget.access.denial(scope));
    return false;
  }

  /// Выбор цели: тот же `change` селекта канона (app.js:2496-2501) - превью
  /// сбрасывается и считается заново под новую цель.
  void _chooseTarget(String? value) {
    if (value == null) return;
    setState(() {
      _target = value;
      _preview = null;
    });
    _loadPreview();
  }

  Future<void> _start() async {
    if (!_gate(kMigrateScope)) return;
    final int count = _preview?['count'] is num
        ? (_preview!['count'] as num).toInt()
        : 0;
    if (count <= 0) return;
    final bool? accepted = await showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'отклонить перенос',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      routeSettings: const RouteSettings(name: 'confirm-migrate'),
      builder: (BuildContext context) => DiskConfirmDialog(
        title: _L10n.migrateDialogMigrateTitle,
        head: _L10n.migrateDialogMigrateConfirmHead,
        label: '$count',
        tail: _L10n.migrateDialogMigrateConfirmTail,
        checkLabel: _L10n.migrateDialogMigrateConfirmCheck,
      ),
    );
    if (accepted != true) return;
    if (!mounted) return;
    await _send('migrate_start', <String, Object?>{
      'video_ids': widget.selectedIds,
      'target_storage_id': _target,
    });
  }

  Future<void> _stop() async {
    if (!_gate(kMigrateScope)) return;
    await _send('migrate_stop', null);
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

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final Map<String, Object?> state = _state ?? <String, Object?>{};
    final bool running = migrateRunning(_state);
    final Object? summary = state['summary'];
    final bool finished = !running && summary is String && summary.isNotEmpty;
    final Map<String, Object?>? preview = _preview;
    final int count =
        preview?['count'] is num ? (preview!['count'] as num).toInt() : 0;
    final List<DropdownMenuItem<String>> items = <DropdownMenuItem<String>>[
      if (widget.storages.isEmpty)
        DropdownMenuItem<String>(
            value: '', child: Text(_L10n.videoCardNoStoragesText))
      else
        for (final Map<String, Object?> storage in widget.storages)
          DropdownMenuItem<String>(
              value: '${storage['id']}',
              child: Text(storageLabel(storage))),
    ];
    final String chosen =
        widget.storages.any((Map<String, Object?> s) => '${s['id']}' == _target)
            ? _target
            : (widget.storages.isEmpty ? '' : '${widget.storages.first['id']}');
    return DialogScaffold(
      title: _L10n.migrateDialogMigrateTitle,
      exitName: 'exit',
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        if (running) ...<Widget>[
          LinearProgressIndicator(
            value: (state['bytes_total'] as num? ?? 0) > 0
                ? (state['bytes_done'] as num? ?? 0).toDouble() /
                    (state['bytes_total'] as num).toDouble()
                : null,
          ),
          _line(migrateProgressText(state)),
          if ('${state['current'] ?? ''}'.isNotEmpty)
            _line('${state['current']}'),
        ] else if (finished) ...<Widget>[
          dialogNotice(context, summary),
          for (final Object? error
              in (state['errors'] as List? ?? const <Object?>[]).take(5))
            _line('$error'),
        ] else ...<Widget>[
          Row(
            children: <Widget>[
              Text(_L10n.migrateDialogMigrateTargetLabel,
                  style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant)),
              SizedBox(width: kMetrics.s2),
              DropdownButton<String>(
                focusNode: trap.node('target'),
                value: chosen,
                items: items,
                onChanged: _chooseTarget,
              ),
            ],
          ),
          if (_state == null) dialogHint(context, _L10n.migrateDialogMigratePendingState),
          if (_target.isEmpty)
            dialogHint(context, _L10n.migrateDialogMigrateNoTarget)
          else if (preview == null)
            dialogHint(context, _L10n.migrateDialogMigratePending)
          else ...<Widget>[
            _facts(context, <String, Object?>{
              _L10n.migrateDialogMigrateFactFiles: preview['count'] ?? 0,
              _L10n.migrateDialogMigrateFactBytes: humanSizeOf(preview['bytes']),
              _L10n.migrateDialogMigrateFactConflicts: preview['conflict_total'] ?? 0,
              _L10n.migrateDialogMigrateFactAlready: preview['already'] ?? 0,
              _L10n.migrateDialogMigrateFactMissing: preview['missing_total'] ?? 0,
            }),
            if ((preview['conflict_total'] as num? ?? 0) > 0) ...<Widget>[
              dialogNotice(context, _L10n.migrateDialogMigrateConflictNote),
              for (final Object? row
                  in (preview['conflicts'] as List? ?? const <Object?>[]))
                if (row is Map)
                  _line('${row['path'] ?? ''}$kMigrateArrowJoin'
                      '${row['target'] ?? ''}'),
            ],
            if ((preview['missing_total'] as num? ?? 0) > 0) ...<Widget>[
              dialogNotice(context, _L10n.migrateDialogMigrateMissingNote),
              for (final Object? row
                  in (preview['missing'] as List? ?? const <Object?>[]))
                if (row is Map) _line('${row['path'] ?? ''}'),
            ],
            dialogHint(context, _L10n.migrateDialogMigrateHint),
          ],
        ],
        if (_notice != null) dialogNotice(context, _notice!),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        if (running)
          OutlinedButton(
            focusNode: trap.node('stop'),
            onPressed: _stop,
            child: Text(_L10n.migrateDialogMigrateStop),
          )
        else if (finished)
          FilledButton(
            focusNode: trap.node('close'),
            onPressed: () => Navigator.of(context).pop(),
            child: Text(_L10n.migrateDialogMigrateClose),
          )
        else ...<Widget>[
          OutlinedButton(
            focusNode: trap.node('close'),
            onPressed: () => Navigator.of(context).pop(),
            child: Text(_L10n.btnStop),
          ),
          FilledButton(
            focusNode: trap.node('start'),
            onPressed: preview != null && count > 0 ? _start : null,
            child: Text('${_L10n.migrateDialogMigrateStartPrefix}$count)'),
          ),
        ],
      ],
    );
  }

  Widget _line(String text) => Padding(
        padding: EdgeInsets.only(top: kMetrics.s2),
        child: Text(text, style: Theme.of(context).textTheme.bodySmall),
      );

  Widget _facts(BuildContext context, Map<String, Object?> facts) {
    final ThemeData theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        for (final MapEntry<String, Object?> entry in facts.entries)
          Padding(
            padding: EdgeInsets.only(top: kMetrics.s1),
            child: Row(
              children: <Widget>[
                Expanded(
                  child: Text(entry.key,
                      style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant)),
                ),
                Text('${entry.value}', style: theme.textTheme.bodySmall),
              ],
            ),
          ),
      ],
    );
  }
}

/// Диалог подтверждения разрушительного шага (§3.8, механизм
/// `DialogScaffold`): имя операции - заголовок, N - в тексте, галка
/// подтверждения обязательна, вход - на «Отклонить» (не-разрушительный
/// дефолт), Escape - отказ, «Принять» до галки неактивна (тот же канон
/// `legal-accept` disabled, index.html:624). Возвращает true только после
/// явной галки и «Принять».
class DiskConfirmDialog extends StatefulWidget {
  const DiskConfirmDialog({
    super.key,
    required this.title,
    required this.head,
    required this.label,
    required this.tail,
    required this.checkLabel,
  });

  final String title;
  final String head;
  final String label;
  final String tail;
  final String checkLabel;

  @override
  State<DiskConfirmDialog> createState() => _DiskConfirmDialogState();
}

class _DiskConfirmDialogState extends State<DiskConfirmDialog> {
  bool _checked = false;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return DialogScaffold(
      title: widget.title,
      exitName: 'decline',
      showExitIcon: false,
      onExit: () => Navigator.of(context).pop(false),
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        Text('${widget.head}${widget.label}${widget.tail}',
            style: theme.textTheme.bodySmall),
        SizedBox(height: kMetrics.s3),
        Wrap(
          spacing: kMetrics.s2,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: <Widget>[
            Semantics(
              label: widget.checkLabel,
              checked: _checked,
              child: Checkbox(
                focusNode: trap.node('check'),
                value: _checked,
                onChanged: (bool? value) =>
                    setState(() => _checked = value ?? false),
              ),
            ),
            Semantics(
              excludeSemantics: true,
              child: Text(widget.checkLabel, style: theme.textTheme.bodySmall),
            ),
          ],
        ),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        FilledButton(
          focusNode: trap.node('accept'),
          onPressed: _checked ? () => Navigator.of(context).pop(true) : null,
          child: Text(_L10n.migrateDialogDiskAcceptLabel),
        ),
        OutlinedButton(
          focusNode: trap.node('decline'),
          onPressed: () => Navigator.of(context).pop(false),
          child: Text(_L10n.migrateDialogDiskDeclineLabel),
        ),
      ],
    );
  }
}
