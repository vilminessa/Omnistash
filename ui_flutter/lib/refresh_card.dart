/// Карточка «Метаданные с площадки» (W3b, шаг 6): тот же канон, что
/// поле-кнопка `refresh-meta`, span `data-refresh-state` и панель хода
/// `renderRefresh` из ui_src/app.js; цели `refresh_meta_start` и
/// `refresh_meta_stop` под правом `sources` (app/http/scopes.py), право
/// подписывается до запроса (§4). Ход читается из `poll` полем `refresh` -
/// тот же источник, что у канона; карточка не выдумывает проценты и не
/// молчит после отказа бэкенка (§8). Обновление не трогает файлы: меняются
/// только колонки строки (лайки, комменты, даты, обложки), поэтому диалога
/// подтверждения нет - тот же канон (прямая кнопка).
library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'library_view.dart' show kPollIntervalMs;
import 'theme.dart';
import 'i18n.dart';

/// Право целей (app/http/scopes.py: refresh_meta_start и refresh_meta_stop).
const String kRefreshScope = 'sources';

/// Подпись поля во время обхода (app.js:1307-1308).
const String kRefreshRunningPrefix = 'идёт ';
const String kRefreshSlash = ' / ';

/// Подпись хода панели очереди (app.js:1291-1294): те же строки канона,
/// карточка показывает их под подписью поля (панель очереди в Flutter ещё
/// не построена - названо в README шага).
const String kRefreshProgressPrefix = 'Метаданные ';
const String kRefreshDot = ' · ';
const String kRefreshErrorsPrefix = 'ошибок ';

/// Кнопка остановки (index.html:152) и сводка запуска (app.js:5033).
const String kRefreshStop = 'Остановить';
const String kRefreshToastPrefix = 'Обновление метаданных: ';
const String kRefreshToastSuffix = ' видео';

/// Факт карточки, не состояние бэкенда: ход пуст до ответа сервера. Текст
/// обязан называть источник чтения (страж сверяет), иначе пустота
/// выглядела бы завершённым прогоном (§8).
const String kRefreshPending =
    'метаданные не прочитаны - ход прогона пуст до ответа сервера (poll '
    'поле refresh)';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get refreshCardRunningPrefix => AppI18n.text((l10n) => l10n.uiRefreshCardRunningPrefix, kRefreshRunningPrefix);
  static String get refreshCardProgressPrefix => AppI18n.text((l10n) => l10n.uiRefreshCardProgressPrefix, kRefreshProgressPrefix);
  static String get refreshCardErrorsPrefix => AppI18n.text((l10n) => l10n.uiRefreshCardErrorsPrefix, kRefreshErrorsPrefix);
  static String get refreshCardToastPrefix => AppI18n.text((l10n) => l10n.uiRefreshCardToastPrefix, kRefreshToastPrefix);
  static String get refreshCardToastSuffix => AppI18n.text((l10n) => l10n.uiRefreshCardToastSuffix, kRefreshToastSuffix);
  static String get refreshCardStop => AppI18n.text((l10n) => l10n.uiRefreshCardStop, kRefreshStop);
  static String get refreshCardPending => AppI18n.text((l10n) => l10n.uiRefreshCardPending, kRefreshPending);
}

/// Сводка после обхода приходит текстом бэкенка (app/gui.py: summary),
/// карточка печатает её как есть и не придумывает «готово» из молчания.
String refreshStateText(Map<String, Object?> refresh) {
  final bool running = refresh['running'] == true || refresh['running'] == 1;
  if (running) {
    return '${_L10n.refreshCardRunningPrefix}${refresh['done'] ?? 0}$kRefreshSlash'
        '${refresh['total'] ?? 0}';
  }
  final Object? summary = refresh['summary'];
  return summary is String ? summary : '';
}

/// Подпись хода по канону панели очереди: счётчики, текущая строка и
/// ошибки - только то, что называет сервер (app.js:1291-1294).
String refreshProgressText(Map<String, Object?> refresh) {
  final String base = '${_L10n.refreshCardProgressPrefix}${refresh['done'] ?? 0}'
      '$kRefreshSlash${refresh['total'] ?? 0}';
  final Object? current = refresh['current'];
  final Object? errors = refresh['errors'];
  final String withCurrent =
      (current is String && current.isNotEmpty) ? '$base$kRefreshDot$current' : base;
  final bool hasErrors = (errors is num && errors > 0) || errors == true;
  return hasErrors ? '$withCurrent$kRefreshDot${_L10n.refreshCardErrorsPrefix}$errors'
      : withCurrent;
}

class RefreshMetaCard extends StatefulWidget {
  const RefreshMetaCard({
    super.key,
    required this.facade,
    required this.actionLabel,
  });

  final Facade facade;

  /// Подпись кнопки из схемы (`action_label` поля `_refresh_meta`) -
  /// карточка печатает её, а не придумывает имя действия.
  final String actionLabel;

  @override
  State<RefreshMetaCard> createState() => _RefreshMetaCardState();
}

class _RefreshMetaCardState extends State<RefreshMetaCard> {
  Access? _access;

  /// Снимок `refresh` из poll (running, done, total, current, errors,
  /// summary) - тот же источник, что у канона (app.js:1115); null - ход
  /// не прочитан.
  Map<String, Object?>? _refresh;
  String _notice = '';
  Timer? _ticker;

  @override
  void initState() {
    super.initState();
    widget.facade.access().then((Access access) {
      if (mounted) setState(() => _access = access);
    });
    _readState();
  }

  @override
  void dispose() {
    _ticker?.cancel();
    super.dispose();
  }

  void _notify(String text) => setState(() => _notice = text);

  /// Ход читается тем же опросом, что журнал (канон: poll каждые 500 мс);
  /// пока обход идёт, карточка перечитывает его таймером, иначе «идёт 0 / 5»
  /// висело бы на старом снимке навсегда.
  Future<void> _readState() async {
    try {
      final Map<String, Object?> res =
          await widget.facade.call('poll', <String, Object?>{'since': 0});
      final Object? refresh = res['refresh'];
      if (refresh is Map) {
        setState(() => _refresh = Map<String, Object?>.from(refresh));
      }
      final bool running =
          _refresh != null &&
          (_refresh!['running'] == true || _refresh!['running'] == 1);
      if (running && _ticker == null) {
        _ticker = Timer.periodic(
            Duration(milliseconds: kPollIntervalMs), (_) => _readState());
      } else if (!running && _ticker != null) {
        _ticker!.cancel();
        _ticker = null;
      }
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  /// Право подписано до запроса (§4): обход правит строки библиотеки.
  Future<bool> _gate() async {
    final Access access = _access ?? await widget.facade.access();
    if (!access.has(kRefreshScope)) {
      _notify(access.denial(kRefreshScope));
      return false;
    }
    return true;
  }

  /// Запуск по прямой кнопке (тот же канон data-action="refresh-meta"):
  /// сводка называет число видео текстом ответа сервера; отказ бэкенка
  /// (busy, синк, «нечего обновлять») показан как есть, не молча (§8).
  Future<void> _start() async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('refresh_meta_start', null);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _notify(refusal);
        return;
      }
      _notify('${_L10n.refreshCardToastPrefix}${res['total'] ?? 0}${_L10n.refreshCardToastSuffix}');
      await _readState();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  /// Остановка обхода (тот же канон refresh_stop_btn): цель без тела,
  /// уже освежённые строки остаются (app/gui.py: refresh_meta_stop).
  /// Ответ ok:false без текста - канон не тостует; состояние перечитывается
  /// опросом, сводка бэкенка называет остановку.
  Future<void> _stop() async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('refresh_meta_stop', null);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _notify(refusal);
        return;
      }
      await _readState();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  Widget _noticeLine(BuildContext context, String text) {
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s2),
      child: Semantics(
        liveRegion: true,
        label: text,
        child: Text(text, style: Theme.of(context).textTheme.bodySmall),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final Map<String, Object?> data = _refresh ?? <String, Object?>{};
    final bool running = data['running'] == true || data['running'] == 1;
    final String state = _refresh == null
        ? _L10n.refreshCardPending
        : refreshStateText(data);
    final double? pct = running && (data['total'] as num? ?? 0) > 0
        ? ((data['done'] as num? ?? 0).toDouble() /
            (data['total'] as num).toDouble())
        : null;
    final List<Widget> children = <Widget>[
      Wrap(
        spacing: kMetrics.gapCta,
        runSpacing: kMetrics.s2,
        alignment: WrapAlignment.start,
        children: <Widget>[
          OutlinedButton(onPressed: _start, child: Text(widget.actionLabel)),
          // Состояние поля по канону span: «идёт N / M» во время обхода,
          // сводка бэкенка после; молча «кнопка есть» не описывает прогон.
          Semantics(
            liveRegion: true,
            label: state,
            child: Text(state, style: Theme.of(context).textTheme.bodySmall),
          ),
          if (running)
            TextButton(onPressed: _stop, child: Text(_L10n.refreshCardStop)),
        ],
      ),
      if (running)
        Padding(
          padding: EdgeInsets.only(top: kMetrics.s2),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              // Полоса хода из тех же чисел poll, что канонная scan-fill;
              // число читается текстом (§8), полоса только показывает долю.
              LinearProgressIndicator(value: pct),
              Semantics(
                liveRegion: true,
                label: refreshProgressText(data),
                child: Text(refreshProgressText(data),
                    style: Theme.of(context).textTheme.bodySmall),
              ),
            ],
          ),
        ),
      if (_notice.isNotEmpty) _noticeLine(context, _notice),
    ];
    return Padding(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s3),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children),
    );
  }
}
