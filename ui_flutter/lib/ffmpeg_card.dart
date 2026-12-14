/// Карточка «FFmpeg» (W3b, шаг 4): тот же канон, что поле-кнопка
/// `ffmpeg-install`, `renderFfmpegState` и оверлей `renderFfmpegBody` из
/// ui_src/app.js. ffmpeg - внешний инструмент под GPL: Omnistash его не
/// вшивает и не распространяет, качает человек по явной кнопке (§3.7
/// согласие на скачивание), установка правит сервер - право `server_config`
/// подписывается до запроса (§4, §8).
///
/// Состояние читается из `poll` (поле `ffmpeg`: found, path, running, phase,
/// pct, error, encoders, degraded) - тот же источник, что у браузерного
/// клиента; ход установки comes из того же снимка, карточка не выдумывает
/// проценты. Диалог - non-destructive: вход ведётся на «Закрыть» (§3.8),
/// скачивание по Enter не начинается.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'library_view.dart' show kPollIntervalMs;
import 'theme.dart';
import 'i18n.dart';

/// Право установки (app/http/scopes.py: ffmpeg_start и ffmpeg_stop).
const String kFfmpegScope = 'server_config';

/// Состояние строки канона (app.js:1791-1792).
const String kFfmpegFound = 'найден: ';
const String kFfmpegDownloading = 'скачивается ';
const String kFfmpegPercent = '%';
const String kFfmpegAbsent = 'не установлен';

/// Фазы установки - тот же словарь, что `phases` канона (app.js:2175-2177).
const Map<String, String> kFfmpegPhases = <String, String>{
  'start': 'начинаем',
  'download': 'скачиваем',
  'extract': 'распаковываем',
  'verify': 'проверяем',
  'done': 'готово',
};

/// Живая пометка поля перекодировки (app.js:4261-4263).
const String kTranscodeAbsentNote =
    'ffmpeg не найден - перекодировка недоступна. ';
const String kInstallFromNote = 'Установить ffmpeg';

/// Кнопки и сводки оверлея (app.js:2168-2194, 1804; заголовок -
/// index.html:593 «Установка FFmpeg»).
const String kFfmpegTitle = 'Установка FFmpeg';
const String kFfmpegStop = 'Остановить';
const String kFfmpegRetry = 'Повторить';
const String kFfmpegClose = 'Закрыть';
const String kFfmpegCancel = 'Отмена';
const String kFfmpegInstall = 'Скачать FFmpeg';
const String kFfmpegInstalled = 'FFmpeg установлен';
const String kFfmpegFailed = 'Не удалось: ';
const String kFfmpegDot = ' · ';

/// Шапка оверлея: те же слова канона без HTML-разметки (<b> и <code>
/// канон несёт для выделения; AT читает текст без тегов).
const String kFfmpegHead =
    'Склейка видео и аудио, метаданные, субтитры внутрь файла и '
    'перекодировка требуют ffmpeg - внешнего инструмента под GPL.';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get ffmpegCardFfmpegFound => AppI18n.text((l10n) => l10n.uiFfmpegCardFfmpegFound, kFfmpegFound);
  static String get ffmpegCardFfmpegDownloading => AppI18n.text((l10n) => l10n.uiFfmpegCardFfmpegDownloading, kFfmpegDownloading);
  static String get ffmpegCardFfmpegFailed => AppI18n.text((l10n) => l10n.uiFfmpegCardFfmpegFailed, kFfmpegFailed);
  static String get ffmpegCardTranscodeAbsentNote => AppI18n.text((l10n) => l10n.uiFfmpegCardTranscodeAbsentNote, kTranscodeAbsentNote);
  static String get ffmpegCardInstallFromNote => AppI18n.text((l10n) => l10n.uiFfmpegCardInstallFromNote, kInstallFromNote);
  static String get ffmpegCardFfmpegAbsent => AppI18n.text((l10n) => l10n.uiFfmpegCardFfmpegAbsent, kFfmpegAbsent);
  static String get ffmpegCardFfmpegTitle => AppI18n.text((l10n) => l10n.uiFfmpegCardFfmpegTitle, kFfmpegTitle);
  static String get ffmpegCardFfmpegStop => AppI18n.text((l10n) => l10n.uiFfmpegCardFfmpegStop, kFfmpegStop);
  static String get ffmpegCardFfmpegRetry => AppI18n.text((l10n) => l10n.uiFfmpegCardFfmpegRetry, kFfmpegRetry);
  static String get ffmpegCardFfmpegClose => AppI18n.text((l10n) => l10n.uiFfmpegCardFfmpegClose, kFfmpegClose);
  static String get ffmpegCardFfmpegCancel => AppI18n.text((l10n) => l10n.uiFfmpegCardFfmpegCancel, kFfmpegCancel);
  static String get ffmpegCardFfmpegInstall => AppI18n.text((l10n) => l10n.uiFfmpegCardFfmpegInstall, kFfmpegInstall);
  static String get ffmpegCardFfmpegInstalled => AppI18n.text((l10n) => l10n.uiFfmpegCardFfmpegInstalled, kFfmpegInstalled);
  static String get ffmpegCardFfmpegHead => AppI18n.text((l10n) => l10n.uiFfmpegCardFfmpegHead, kFfmpegHead);
  static String get ffmpegCardFfmpegGplNote => AppI18n.text((l10n) => l10n.uiFfmpegCardFfmpegGplNote, kFfmpegGplNote);
}
const String kFfmpegGplNote =
    'Omnistash его не содержит и не распространяет: вы скачиваете его сами '
    'с gyan.dev (при недоступности - зеркало BtbN на GitHub). Файлы встают '
    r'в %LOCALAPPDATA%\Omnistash\bin'
    ' (порядка 100 МБ на диске), удаляются простым удалением этой папки. '
    'Без ffmpeg всё остальное работает: качаются готовые потоки, просто '
    'без склейки.';

/// Фрагменты канонных текстов (части, разделённые разметкой): страж сверяет
/// каждый фрагмент со склеенным источником app.js и собирает из них подпись.
const Map<String, List<String>> kFfmpegCanonFragments = <String, List<String>>{
  'kFfmpegHead': <String>[
    'Склейка видео и аудио, метаданные, субтитры ',
    'внутрь файла',
    ' и перекодировка требуют ',
    'ffmpeg',
    ' - внешнего инструмента под GPL.',
  ],
  'kFfmpegGplNote': <String>[
    'Omnistash его не содержит и не распространяет: вы скачиваете его сами '
        'с gyan.dev (при недоступности - зеркало BtbN на GitHub). Файлы '
        'встают в ',
    r'%LOCALAPPDATA%\Omnistash\bin',
    ' (порядка 100 МБ на диске), удаляются простым удалением этой папки. '
    'Без ffmpeg всё остальное работает: качаются готовые потоки, просто '
    'без склейки.',
  ],
};

/// Подпись состояния по канону (renderFfmpegState): найден, скачивается N%
/// или не установлен - третьего состояния карточка не выдумывает.
String ffmpegStateText(Map<String, Object?> ff) {
  if (ff['found'] == true || ff['found'] == 1) {
    return '${_L10n.ffmpegCardFfmpegFound}${ff['path'] ?? ''}';
  }
  if (ff['running'] == true || ff['running'] == 1) {
    return '${_L10n.ffmpegCardFfmpegDownloading}${ff['pct'] ?? 0}$kFfmpegPercent';
  }
  return _L10n.ffmpegCardFfmpegAbsent;
}

/// Подпись фазы хода по канону; неизвестная фаза называется как есть
/// (канон печатает phase, если его нет в словаре - молчания нет).
String ffmpegPhaseText(Map<String, Object?> ff) {
  final Object? phase = ff['phase'];
  if (phase is String && kFfmpegPhases.containsKey(phase)) {
    return kFfmpegPhases[phase]!;
  }
  return phase is String ? phase : '';
}

class FfmpegCard extends StatefulWidget {
  const FfmpegCard({
    super.key,
    required this.facade,
    required this.actionLabel,
  });

  final Facade facade;

  /// Подпись кнопки из схемы (`action_label` поля `_ffmpeg`) - карточка
  /// печатает её, а не придумывает имя действия.
  final String actionLabel;

  @override
  State<FfmpegCard> createState() => _FfmpegCardState();
}

class _FfmpegCardState extends State<FfmpegCard> {
  Access? _access;
  Map<String, Object?>? _ff;
  String _notice = '';
  bool _wasRunning = false;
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

  /// Снимок ffmpeg из `poll` - тот же источник, что у канона (app.js:1117);
  /// поле читается после записи, чтобы ход установки был виден.
  Future<void> _readState() async {
    try {
      final Map<String, Object?> res =
          await widget.facade.call('poll', <String, Object?>{'since': 0});
      final Object? ff = res['ffmpeg'];
      if (ff is Map) {
        setState(() => _ff = Map<String, Object?>.from(ff));
      } else {
        setState(() => _ff = <String, Object?>{});
      }
      final bool running = _ff!['running'] == true || _ff!['running'] == 1;
      // Канон закрывает оверлей сам по done и называет успех (app.js:1801-1804):
      // молча «найден» после «скачивается 100%» был бы потерей события.
      if (_wasRunning && !running && (_ff!['found'] == true || _ff!['found'] == 1)) {
        _notify(_L10n.ffmpegCardFfmpegInstalled);
      }
      _wasRunning = running;
      if (running && _ticker == null) {
        // Ход читается тем же опросом, что журнал (канон: poll каждые 500 мс).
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

  /// Право подписано до запроса (§4): установка правит сервер.
  Future<bool> _gate() async {
    final Access access = _access ?? await widget.facade.access();
    if (!access.has(kFfmpegScope)) {
      _notify(access.denial(kFfmpegScope));
      return false;
    }
    return true;
  }

  Future<void> _start() async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res = await widget.facade.call('ffmpeg_start', null);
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

  Future<void> _stop() async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res = await widget.facade.call('ffmpeg_stop', null);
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

  /// Оверлей канона: шапка про GPL, ход установки и кнопки по состоянию.
  Future<void> _openOverlay() async {
    await _readState();
    if (!mounted) {
      return;
    }
    final Map<String, Object?> ff = _ff ?? <String, Object?>{};
    await showDialog<void>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => DialogScaffold(
        title: _L10n.ffmpegCardFfmpegTitle,
        exitName: 'close',
        showExitIcon: true,
        body: (BuildContext context, DialogTrap trap) => <Widget>[
          Text(_L10n.ffmpegCardFfmpegHead, style: Theme.of(context).textTheme.bodyMedium),
          SizedBox(height: kMetrics.s3),
          Text(_L10n.ffmpegCardFfmpegGplNote, style: Theme.of(context).textTheme.bodySmall),
          _overlayProgress(context, trap, ff),
        ],
        actions: (BuildContext context, DialogTrap trap) => <Widget>[
          ..._overlayActions(context, trap, ff),
        ],
      ),
    );
    // Диалог живёт в route: состояние перечитывается после закрытия,
    // иначе «скачивается 0%» осталось бы на экране сервера навсегда.
    await _readState();
  }

  Widget _overlayProgress(BuildContext context, DialogTrap trap,
      Map<String, Object?> ff) {
    final ThemeData theme = Theme.of(context);
    if (ff['found'] == true || ff['found'] == 1) {
      return Padding(
        padding: EdgeInsets.only(top: kMetrics.s3),
        child: Semantics(liveRegion: true,
            label: ffmpegStateText(ff),
            child: Text(ffmpegStateText(ff), style: theme.textTheme.bodyMedium)),
      );
    }
    if (ff['running'] == true || ff['running'] == 1) {
      final double pct = (ff['pct'] as num? ?? 0).toDouble();
      final String text = '${ffmpegPhaseText(ff)}$kFfmpegDot ${pct.round()}$kFfmpegPercent';
      return Padding(
        padding: EdgeInsets.only(top: kMetrics.s3),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            // Полоса хода канона (.scan-fill по проценту): число читается
            // текстом, полоса только показывает долю (§8).
            LinearProgressIndicator(value: pct / 100.0),
            Semantics(liveRegion: true, label: text,
                child: Text(text, style: theme.textTheme.bodySmall)),
          ],
        ),
      );
    }
    final Object? error = ff['error'];
    if (error is String && error.isNotEmpty) {
      final String text = '${_L10n.ffmpegCardFfmpegFailed}$error';
      return Padding(
        padding: EdgeInsets.only(top: kMetrics.s3),
        child: Semantics(liveRegion: true, label: text,
            child: Text(text, style: theme.textTheme.bodyMedium)),
      );
    }
    return const SizedBox.shrink();
  }

  List<Widget> _overlayActions(BuildContext context, DialogTrap trap,
      Map<String, Object?> ff) {
    final bool found = ff['found'] == true || ff['found'] == 1;
    final bool running = ff['running'] == true || ff['running'] == 1;
    final Object? error = ff['error'];
    final bool failed = error is String && error.isNotEmpty;
    if (found) {
      return <Widget>[
        OutlinedButton(focusNode: trap.node('close'),
            onPressed: () => Navigator.pop(context), child: Text(_L10n.ffmpegCardFfmpegClose)),
      ];
    }
    if (running) {
      return <Widget>[
        OutlinedButton(focusNode: trap.node('stop'), onPressed: () {
          Navigator.pop(context);
          _stop();
        }, child: Text(_L10n.ffmpegCardFfmpegStop)),
      ];
    }
    if (failed) {
      return <Widget>[
        OutlinedButton(focusNode: trap.node('close'),
            onPressed: () => Navigator.pop(context), child: Text(_L10n.ffmpegCardFfmpegClose)),
        // «Повторить» - тот же канон data-ffmpeg="install": диалог закрывается
        // и цель уходит (ход виден под кнопкой карточки).
        FilledButton(focusNode: trap.node('install'), onPressed: () {
          Navigator.pop(context);
          _start();
        }, child: Text(_L10n.ffmpegCardFfmpegRetry)),
      ];
    }
    return <Widget>[
      OutlinedButton(focusNode: trap.node('close'),
          onPressed: () => Navigator.pop(context), child: Text(_L10n.ffmpegCardFfmpegCancel)),
      FilledButton(focusNode: trap.node('install'), onPressed: () {
        Navigator.pop(context);
        _start();
      }, child: Text(_L10n.ffmpegCardFfmpegInstall)),
    ];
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
    final Map<String, Object?> ff = _ff ?? <String, Object?>{};
    final bool found = ff['found'] == true || ff['found'] == 1;
    final bool running = ff['running'] == true || ff['running'] == 1;
    final List<Widget> children = <Widget>[
      Wrap(
        spacing: kMetrics.gapCta,
        runSpacing: kMetrics.s2,
        alignment: WrapAlignment.start,
        children: <Widget>[
          OutlinedButton(onPressed: _openOverlay, child: Text(widget.actionLabel)),
          // Состояние читается текстом (канон span): найден, скачается N%
          // или не установлен - молча «кнопка есть» не описывает сервер.
          Semantics(
            liveRegion: true,
            label: ffmpegStateText(ff),
            child: Text(ffmpegStateText(ff),
                style: Theme.of(context).textTheme.bodySmall),
          ),
          if (running)
            Semantics(
              label: ffmpegPhaseText(ff),
              child: Text(ffmpegPhaseText(ff),
                  style: Theme.of(context).textTheme.bodySmall),
            ),
        ],
      ),
      if (!found)
        Semantics(
          // Тот же канон data-transcode-note: перекодировки без ffmpeg нет.
          liveRegion: true,
          label: '${_L10n.ffmpegCardTranscodeAbsentNote}${_L10n.ffmpegCardInstallFromNote}',
          child: Wrap(
            spacing: kMetrics.s2,
            runSpacing: kMetrics.s2,
            children: <Widget>[
              Text(_L10n.ffmpegCardTranscodeAbsentNote, style: Theme.of(context).textTheme.bodySmall),
              TextButton(onPressed: _openOverlay, child: Text(_L10n.ffmpegCardInstallFromNote)),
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