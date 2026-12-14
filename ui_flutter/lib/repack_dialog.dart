/// Диалог «Переупаковка по шаблону» (W6): тот же канон, что оверлей
/// `repack-overlay` (ui_src/index.html:556-565), тело `renderRepackBody`
/// (ui_src/app.js:2564-2658) и цели `repack_preview`/`repack_start`/
/// `repack_stop` домена app/api/transfer.py. Форма запроса - `repackRequest`
/// канона (app.js:2542-2546): выделение сильнее области - `{ids: [...]}`,
/// иначе `{scope: {...}}`; сервер разбирает её в `_repack_selection`
/// (app/api/transfer.py:104-117), клиент полей не выдумывает.
///
/// Права: превью - `read`, старт и остановка - `sources`
/// (app/http/scopes.py: repack_preview / repack_start / repack_stop), право
/// подписывается до запроса, отказ сервера называется его текстом (§4, §8).
/// Ход и итог читаются из `poll` полем `repack` - тот же источник, что у
/// канона (app.js:1115-1117), а не придуманные проценты.
///
/// Непрочитанное названо: пока `repack` не пришёл, подпись говорит, что ход
/// пуст до ответа сервера, а не выдаёт пустоту за завершённый прогон (§8).
library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'grid_cells.dart' show humanSizeOf;
import 'library_view.dart' show kPollIntervalMs;
import 'theme.dart';
import 'i18n.dart';

/// Заголовок оверлея канона (ui_src/index.html:560).
const String kRepackTitle = 'Переупаковка по шаблону';

/// Подпись кнопки toolbar канона (ui_src/index.html:128-129).
const String kRepackToolbarLabel = 'Переупаковать…';

/// Строки тела канона (ui_src/app.js:2564-2658).
const String kRepackAreaPrefix = 'Область: ';
const String kRepackTemplatePrefix = 'шаблон: ';
const String kRepackPending = 'Считаю, что и как переименуется…';
const String kRepackConflictNote = 'Конфликты пропускаются: в целевой папке уже '
    'лежит чужой файл с таким именем.';
const String kRepackNoMetaNote = 'Без метаданных: этих файлов касается шаблон, '
    'но построить путь не из чего - они остаются как есть.';
const String kRepackHint = 'Переименование идёт внутри того же хранилища: '
    'сайдкар, субтитры и обложка меняют имя вместе с видео, папки создаются '
    'сами, пустые убираются. Отмена безопасна. Чтобы уехать на другой диск - '
    '«Перенести…».';
const String kRepackFactRename = 'Будет переименовано';
const String kRepackFactUnchanged = 'Уже по шаблону';
const String kRepackFactConflicts = 'Конфликтов имён';
const String kRepackFactNoMeta = 'Без метаданных';
const String kRepackFactBytes = 'Объём';
const String kRepackCancel = 'Отмена';
const String kRepackStartPrefix = 'Начать (';
const String kRepackStop = 'Остановить';
const String kRepackClose = 'Закрыть';
const String kRepackStartedPrefix = 'Переименованию: ';
const String kRepackProgressSuffix = ' файл(ов)';
const String kRepackMorePrefix = '… и ещё ';
const String kRepackScopeSelectedPrefix = 'выделенные строки: ';
const String kRepackScopeChannelPrefix = 'канал «';
const String kRepackScopePlaylistPrefix = 'плейлист «';
const String kRepackScopeSuffix = '»';
const String kRepackScopePool = 'весь Пул';
const String kRepackArrow = '→';

/// Ход не прочитан: подпись называет источник (poll поле repack) и не
/// обещает завершённый прогон (§8).
const String kRepackPendingState = 'переупаковка не прочитана - ход пуст до '
    'ответа сервера (poll поле repack)';

/// Право целей: превью читает, старт/остановка правят (app/http/scopes.py).
const String kRepackScope = 'sources';
const String kRepackReadScope = 'read';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get repackDialogScopeSelectedPrefix => AppI18n.text((l10n) => l10n.uiRepackDialogScopeSelectedPrefix, kRepackScopeSelectedPrefix);
  static String get repackDialogScopeChannelPrefix => AppI18n.text((l10n) => l10n.uiRepackDialogScopeChannelPrefix, kRepackScopeChannelPrefix);
  static String get repackDialogScopePlaylistPrefix => AppI18n.text((l10n) => l10n.uiRepackDialogScopePlaylistPrefix, kRepackScopePlaylistPrefix);
  static String get repackDialogProgressSuffix => AppI18n.text((l10n) => l10n.uiRepackDialogProgressSuffix, kRepackProgressSuffix);
  static String get repackDialogStartedPrefix => AppI18n.text((l10n) => l10n.uiRepackDialogStartedPrefix, kRepackStartedPrefix);
  static String get repackDialogAreaPrefix => AppI18n.text((l10n) => l10n.uiRepackDialogAreaPrefix, kRepackAreaPrefix);
  static String get repackDialogTemplatePrefix => AppI18n.text((l10n) => l10n.uiRepackDialogTemplatePrefix, kRepackTemplatePrefix);
  static String get repackDialogMorePrefix => AppI18n.text((l10n) => l10n.uiRepackDialogMorePrefix, kRepackMorePrefix);
  static String get repackDialogStartPrefix => AppI18n.text((l10n) => l10n.uiRepackDialogStartPrefix, kRepackStartPrefix);
  static String get repackDialogTitle => AppI18n.text((l10n) => l10n.uiRepackDialogTitle, kRepackTitle);
  static String get repackDialogPending => AppI18n.text((l10n) => l10n.uiRepackDialogPending, kRepackPending);
  static String get repackDialogConflictNote => AppI18n.text((l10n) => l10n.uiRepackDialogConflictNote, kRepackConflictNote);
  static String get repackDialogNoMetaNote => AppI18n.text((l10n) => l10n.uiRepackDialogNoMetaNote, kRepackNoMetaNote);
  static String get repackDialogHint => AppI18n.text((l10n) => l10n.uiRepackDialogHint, kRepackHint);
  static String get repackDialogFactRename => AppI18n.text((l10n) => l10n.uiRepackDialogFactRename, kRepackFactRename);
  static String get repackDialogFactUnchanged => AppI18n.text((l10n) => l10n.uiRepackDialogFactUnchanged, kRepackFactUnchanged);
  static String get repackDialogFactConflicts => AppI18n.text((l10n) => l10n.uiRepackDialogFactConflicts, kRepackFactConflicts);
  static String get repackDialogFactNoMeta => AppI18n.text((l10n) => l10n.uiRepackDialogFactNoMeta, kRepackFactNoMeta);
  static String get repackDialogFactBytes => AppI18n.text((l10n) => l10n.uiRepackDialogFactBytes, kRepackFactBytes);
  static String get btnStop => AppI18n.text((l10n) => l10n.btnStop, kRepackCancel);
  static String get repackDialogStop => AppI18n.text((l10n) => l10n.uiRepackDialogStop, kRepackStop);
  static String get repackDialogClose => AppI18n.text((l10n) => l10n.uiRepackDialogClose, kRepackClose);
  static String get repackDialogScopePool => AppI18n.text((l10n) => l10n.uiRepackDialogScopePool, kRepackScopePool);
  static String get repackDialogPendingState => AppI18n.text((l10n) => l10n.uiRepackDialogPendingState, kRepackPendingState);
}

/// Подпись области канона `repackTargetLabel` (app.js:2548-2562): выделение
/// сильнее области, название канала/плейлиста ищется в снимке дерева.
String repackTargetLabel(List<int> selectedIds, Map<String, Object?> scope,
    Map<String, Object?>? tree) {
  if (selectedIds.isNotEmpty) {
    return '${_L10n.repackDialogScopeSelectedPrefix}${selectedIds.length}';
  }
  final String type = '${scope['type'] ?? 'pool'}';
  final Object? id = scope['id'];
  if (type == 'channel') {
    final String title = _treeTitle(tree, 'channels', id);
    return '${_L10n.repackDialogScopeChannelPrefix}$title$kRepackScopeSuffix';
  }
  if (type == 'playlist') {
    final String title = _treeTitle(tree, 'playlists', id);
    return '${_L10n.repackDialogScopePlaylistPrefix}$title$kRepackScopeSuffix';
  }
  return _L10n.repackDialogScopePool;
}

String _treeTitle(Map<String, Object?>? tree, String group, Object? id) {
  final Object? nodes = tree?[group];
  if (nodes is List) {
    for (final Object? node in nodes) {
      if (node is Map && node['id'] == id) return '${node['title'] ?? id}';
    }
  }
  return '$id';
}

/// Тело запроса канона `repackRequest` (app.js:2542-2546): выделение сильнее
/// области. Та же форма уходит в `repack_preview`, `repack_start` и
/// `verify_start` (канон runVerify зовёт repackRequest).
Map<String, Object?> repackRequestFor(
        List<int> selectedIds, Map<String, Object?> scope) =>
    selectedIds.isNotEmpty
        ? <String, Object?>{'ids': selectedIds}
        : <String, Object?>{'scope': scope};

/// Прогон идёт: сервер отдаёт bool, подмена теста - 1 (обе формы, как
/// `running` в снимках poll).
bool repackRunning(Map<String, Object?>? state) =>
    state != null && (state['running'] == true || state['running'] == 1);

/// Подпись хода канона (app.js:2574-2576): «done / total файл(ов)».
String repackProgressText(Map<String, Object?> state) =>
    '${state['done'] ?? 0} / ${state['total'] ?? 0}${_L10n.repackDialogProgressSuffix}';

class RepackDialog extends StatefulWidget {
  const RepackDialog({
    super.key,
    required this.facade,
    required this.access,
    required this.selectedIds,
    required this.scope,
    this.tree,
  });

  final Facade facade;
  final Access access;
  final List<int> selectedIds;
  final Map<String, Object?> scope;
  final Map<String, Object?>? tree;

  @override
  State<RepackDialog> createState() => _RepackDialogState();
}

class _RepackDialogState extends State<RepackDialog> {
  Map<String, Object?>? _preview;
  Map<String, Object?>? _state;
  String? _notice;
  Timer? _ticker;

  Map<String, Object?> _request() =>
      repackRequestFor(widget.selectedIds, widget.scope);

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
      final Object? raw = res['repack'];
      if (raw is Map) {
        setState(() => _state = Map<String, Object?>.from(raw));
      }
      final bool running = repackRunning(_state);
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
    try {
      final Map<String, Object?> res =
          await widget.facade.call('repack_preview', _request());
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

  Future<void> _start() async {
    if (!_gate(kRepackScope)) return;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('repack_start', _request());
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _notice = refusal);
        return;
      }
      setState(() => _notice = '${_L10n.repackDialogStartedPrefix}${res['count'] ?? 0}');
      await _readState();
    } on ApiFailure catch (failure) {
      if (mounted) setState(() => _notice = failure.reason);
    }
  }

  Future<void> _stop() async {
    if (!_gate(kRepackScope)) return;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('repack_stop', null);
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
    final bool running = repackRunning(_state);
    final Object? summary = state['summary'];
    final bool finished = !running && summary is String && summary.isNotEmpty;
    final Map<String, Object?>? preview = _preview;
    final int count = preview?['count'] is num
        ? (preview!['count'] as num).toInt()
        : 0;
    return DialogScaffold(
      title: _L10n.repackDialogTitle,
      exitName: 'exit',
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        if (running) ...<Widget>[
          LinearProgressIndicator(
            value: (state['total'] as num? ?? 0) > 0
                ? (state['done'] as num? ?? 0).toDouble() /
                    (state['total'] as num).toDouble()
                : null,
          ),
          _line(repackProgressText(state)),
          if ('${state['current'] ?? ''}'.isNotEmpty)
            _line('${state['current']}'),
        ] else if (finished) ...<Widget>[
          dialogNotice(context, summary),
          for (final Object? error
              in (state['errors'] as List? ?? const <Object?>[]).take(5))
            _line('$error'),
        ] else ...<Widget>[
          _line('${_L10n.repackDialogAreaPrefix}'
              '${repackTargetLabel(widget.selectedIds, widget.scope, widget.tree)}'),
          _line('${_L10n.repackDialogTemplatePrefix}'
              '${preview?['template'] ?? ''}'),
          if (_state == null) dialogHint(context, _L10n.repackDialogPendingState),
          if (preview == null)
            dialogHint(context, _L10n.repackDialogPending)
          else ...<Widget>[
            _facts(context, <String, Object?>{
              _L10n.repackDialogFactRename: preview['count'] ?? 0,
              _L10n.repackDialogFactUnchanged: preview['unchanged'] ?? 0,
              _L10n.repackDialogFactConflicts: preview['conflict_total'] ?? 0,
              _L10n.repackDialogFactNoMeta: preview['no_meta_total'] ?? 0,
              _L10n.repackDialogFactBytes: humanSizeOf(preview['bytes']),
            }),
            for (final Object? row
                in (preview['rename'] as List? ?? const <Object?>[]))
              if (row is Map)
                Padding(
                  padding: EdgeInsets.only(top: kMetrics.s2),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text('${row['title'] ?? ''}',
                          style: theme.textTheme.bodySmall
                              ?.copyWith(fontWeight: FontWeight.w700)),
                      Text('$kRepackArrow ${row['to'] ?? ''}',
                          style: theme.textTheme.bodySmall),
                      Text('${row['from'] ?? ''}',
                          style: theme.textTheme.bodySmall?.copyWith(
                              color: theme.colorScheme.onSurfaceVariant)),
                    ],
                  ),
                ),
            if ((preview['rename_total'] as num? ?? 0) >
                (preview['rename'] as List? ?? const <Object?>[]).length)
              _line('${_L10n.repackDialogMorePrefix}'
                  '${(preview['rename_total'] as num).toInt() - (preview['rename'] as List).length}'),
            if ((preview['conflict_total'] as num? ?? 0) > 0) ...<Widget>[
              dialogNotice(context, _L10n.repackDialogConflictNote),
              for (final Object? row
                  in (preview['conflicts'] as List? ?? const <Object?>[]))
                if (row is Map) _line('${row['title'] ?? row['path'] ?? ''}'),
            ],
            if ((preview['no_meta_total'] as num? ?? 0) > 0) ...<Widget>[
              dialogNotice(context, _L10n.repackDialogNoMetaNote),
              for (final Object? row
                  in (preview['no_meta'] as List? ?? const <Object?>[]))
                if (row is Map)
                  _line('${row['title'] ?? '?'} — ${row['reason'] ?? ''}'),
            ],
            dialogHint(context, _L10n.repackDialogHint),
          ],
        ],
        if (_notice != null) dialogNotice(context, _notice!),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        if (running)
          OutlinedButton(
            focusNode: trap.node('stop'),
            onPressed: _stop,
            child: Text(_L10n.repackDialogStop),
          )
        else if (finished)
          FilledButton(
            focusNode: trap.node('close'),
            onPressed: () => Navigator.of(context).pop(),
            child: Text(_L10n.repackDialogClose),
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
            child: Text('${_L10n.repackDialogStartPrefix}$count)'),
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
