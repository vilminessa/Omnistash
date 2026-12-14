/// Вкладка «Синхронизация» (W6): панель источников как в браузерном клиенте.
///
/// Канон - `ui_src/index.html:238-298` (панель, кнопки, расписание, полоса
/// хода, таблицы источников, итога и журнала) и `renderSources`/`renderRuns`/
/// `renderSync`/`renderSchedule` (`ui_src/app.js:2389-2411`, `3973-4132`).
/// Источник состояния - тот же снимок `poll`, что у браузера
/// (app/api/core.py: poll): `sources` - строки `repo.sources` (title,
/// remote_id, kind_label, sync_mode, storage_label, account_label, total,
/// downloaded, pending, last_synced_at), `runs` - журнал `repo.runs`,
/// `sync` - ход актуализации (running, index, total, current, fetch, stage,
/// results, new_total, queued, error, meta_active, meta), `schedule` -
/// сроки автоскана/автосинка (interval, next_in, last).
///
/// Цели - `sync_start` (все источники или `{source_id}` одного) и
/// `sync_stop` из `app/api/queue_sync.py` под правом `sources`
/// (app/http/scopes.py): право подписывается до запроса (§4), отказ сервера
/// показывается его текстом (§8), клиент причин не выдумывает.
library;

import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'library_view.dart' show kPollIntervalMs;
import 'theme.dart';
import 'video_card.dart' show shortTimeOf;
import 'i18n.dart';

/// Право целей панели (app/http/scopes.py: sync_start и sync_stop - sources).
const String kSyncScope = 'sources';

// -- подписи панели: index.html:238-298 и renderSources/renderSync app.js ----

/// Заголовок панели и кнопки актуализации (index.html:242-246).
const String kSyncTitle = 'Источники';
const String kSyncAll = 'Актуализировать';
const String kSyncAllTip =
    'Синк всех источников, затем метаданные видео вне источников';
const String kSyncStop = 'Остановить';

/// Шапка таблицы источников (index.html:264-266).
const String kSyncColSource = 'Источник';
const String kSyncColKind = 'Тип';
const String kSyncColMode = 'Режим';
const String kSyncColWhere = 'Куда';
const String kSyncColTotal = 'Всего';
const String kSyncColDownloaded = 'Скачано';
const String kSyncColPending = 'Ожидает';
const String kSyncColLast = 'Последний синк';

/// Прочитанный пустой список источников (index.html:270-271).
const String kSourcesEmpty = 'Источников пока нет.';
const String kSourcesEmptyHint =
    'Добавьте плейлист или канал кнопкой «Добавить» в шапке.';

/// Режим синка источника - словарь `modeLabel` канона (app.js:3998-4000).
const String kModeFull = 'Полная';
const String kModePartial = 'Частичная';
const String kModeManual = 'Ручная';

/// Назначение источника (renderSources app.js:3984-3987): хранилище или
/// честное «по умолчанию» и подпись аккаунта.
const String kSourceDefaultStorage = 'по умолчанию';
const String kSourceAccountPrefix = 'аккаунт: ';

/// Кнопка строки - синк одного источника (app.js:3992-3993).
const String kSyncRow = 'Синк';
const String kSyncRowTip = 'Синхронизировать только этот источник';

/// Ход актуализации (renderSync app.js:4066-4112): заголовок без текущего
/// источника - «…» канона, этапы 1/2 и 2/2, записи выборки и подписи этапов
/// записи.
const String kSyncFallbackTitle = '…';
const String kSyncStageOne = 'этап 1/2 · источник ';
const String kSyncStageTwo = 'этап 2/2 · ';
const String kSyncFetchPrefix = ' · записей ';
const String kSyncMetaTitle = 'Актуализация: метаданные';
const String kSyncErrorsPrefix = 'ошибок ';
const String kSyncNewPrefix = 'новых ';
const String kSyncDone = 'Синхронизация завершена';
const String kSyncAborted = 'Синхронизация прервана';
const String kSyncSummarySources = 'источников ';
const String kSyncSummaryNew = ' · новых ';

/// Подписи этапов записи - `STAGE_TITLES` канона (app.js:4056-4057).
const Map<String, String> kSyncStages = <String, String>{
  'playlist': 'Плейлист',
  'channels': 'Авторы',
  'videos': 'Видео',
  'links': 'Связи',
};

/// Итог синхронизации (index.html:274-288).
const String kSyncResultsTitle = 'Итог синхронизации';
const String kSyncColNew = 'Новых';
const String kSyncColKnown = 'Уже было';
const String kSyncColRemoved = 'Убрано';
const String kSyncColQueued = 'В очередь';
const String kSyncColError = 'Ошибка';

// -- разделы панели (M4, аудит UX): три таблицы канона не стоят подряд --------

/// Сегмент разделов: источники, итог и журнал переключаются, а не идут
/// столбцом (аудит UX M4). Подписи короткие - это навигация, а не заголовки
/// таблиц; «Источники» - заголовок панели [kSyncTitle].
const String kSyncSectionLabel = 'Раздел панели синхронизации';
const String kSyncShortResults = 'Итог';
const String kSyncShortRuns = 'Журнал';
const String kSyncSectionSources = 'sources';
const String kSyncSectionResults = 'results';
const String kSyncSectionRuns = 'runs';

/// Прочитанный пустой итог: прогон не возвращал строк - это ответ, а не
/// молчание, и он назван (пустая таблица выглядела бы поломанной).
const String kSyncResultsEmpty =
    'Итогов пока нет: прогон ещё не завершался или не вернул строк.';

/// Порог двухстрочной строки источника (M4): на узком окне восемь колонок
/// таблицы сжимаются до нечитаемых - строка переносится в две: имя и кнопка,
/// ниже сведения. Ширина - окно минус отступы панели, не окно целиком.
const double kSyncNarrowWidth = 640;

/// Кнопка «Поставить новые в очередь» (index.html:280): цель
/// `sync_queue_new` есть на сервере (app/api/queue_sync.py, право queue),
/// но кнопки в панели Flutter ещё нет. Подпись называет это, а не прячет
/// остаток канона молча.
const String kSyncQueueNotBuilt =
    'Постановка новых в очередь не построена в этом клиенте: цель '
    'sync_queue_new есть на сервере (право queue).';

/// Журнал запусков (index.html:290-297).
const String kRunsTitle = 'Журнал запусков';
const String kRunsColKind = 'Запуск';
const String kRunsColStarted = 'Начат';
const String kRunsColFinished = 'Завершён';
const String kRunsColSummary = 'Итог';
const String kRunsEmpty = 'Журнал пуст.';
const String kRunsStatsDash = '—';

/// Строка расписания (renderSchedule app.js:2389-2411).
const String kScheduleScan = 'Автоскан';
const String kScheduleSync = 'Автосинк';
const String kScheduleOff = 'выключен';
const String kScheduleEvery = 'каждые ';
const String kScheduleMinutes = ' мин';
const String kScheduleNext = ' · следующий через ';
const String kScheduleLast = ' · последний ';
const String kScheduleNote =
    '(работает, пока открыто окно; без окна — omnistash.py --sync)';

/// Разделители канона: « · » между частями, « / » между числами и «: »
/// после имени задачи. Не тексты состояния - сверяются как строки канона.
const String kSyncDot = ' · ';
const String kSyncSlash = ' / ';
const String kScheduleColon = ': ';
const String kScheduleJoin = ' · ';

/// Непрочитанные снимки: poll ещё не ответил - подпись называет источник
/// чтения, а не притворяется пустым списком или пустым журналом (§8).
const String kSyncPending =
    'синхронизация не прочитана - ход пуст до ответа сервера (poll поле sync)';
const String kSourcesPending =
    'источники не прочитаны - список пуст до ответа сервера (poll поле sources)';
const String kRunsPending =
    'журнал запусков не прочитан - список пуст до ответа сервера (poll поле '
    'runs)';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get syncViewScheduleOff => AppI18n.text((l10n) => l10n.uiSyncViewScheduleOff, kScheduleOff);
  static String get syncViewScheduleEvery => AppI18n.text((l10n) => l10n.uiSyncViewScheduleEvery, kScheduleEvery);
  static String get syncViewScheduleMinutes => AppI18n.text((l10n) => l10n.uiSyncViewScheduleMinutes, kScheduleMinutes);
  static String get syncViewScheduleNext => AppI18n.text((l10n) => l10n.uiSyncViewScheduleNext, kScheduleNext);
  static String get syncViewScheduleLast => AppI18n.text((l10n) => l10n.uiSyncViewScheduleLast, kScheduleLast);
  static String get syncViewScheduleNote => AppI18n.text((l10n) => l10n.uiSyncViewScheduleNote, kScheduleNote);
  static String get syncViewSyncStageTwo => AppI18n.text((l10n) => l10n.uiSyncViewSyncStageTwo, kSyncStageTwo);
  static String get syncViewSyncErrorsPrefix => AppI18n.text((l10n) => l10n.uiSyncViewSyncErrorsPrefix, kSyncErrorsPrefix);
  static String get syncViewSyncStageOne => AppI18n.text((l10n) => l10n.uiSyncViewSyncStageOne, kSyncStageOne);
  static String get syncViewSyncFetchPrefix => AppI18n.text((l10n) => l10n.uiSyncViewSyncFetchPrefix, kSyncFetchPrefix);
  static String get syncViewSyncNewPrefix => AppI18n.text((l10n) => l10n.uiSyncViewSyncNewPrefix, kSyncNewPrefix);
  static String get syncViewSyncSummarySources => AppI18n.text((l10n) => l10n.uiSyncViewSyncSummarySources, kSyncSummarySources);
  static String get syncViewSyncSummaryNew => AppI18n.text((l10n) => l10n.uiSyncViewSyncSummaryNew, kSyncSummaryNew);
  static String get syncViewSourceAccountPrefix => AppI18n.text((l10n) => l10n.uiSyncViewSourceAccountPrefix, kSourceAccountPrefix);
  static String get syncViewSyncColTotal => AppI18n.text((l10n) => l10n.uiSyncViewSyncColTotal, kSyncColTotal);
  static String get syncViewSyncColDownloaded => AppI18n.text((l10n) => l10n.uiSyncViewSyncColDownloaded, kSyncColDownloaded);
  static String get syncViewSyncColPending => AppI18n.text((l10n) => l10n.uiSyncViewSyncColPending, kSyncColPending);
  static String get syncViewSyncRow => AppI18n.text((l10n) => l10n.uiSyncViewSyncRow, kSyncRow);
  static String get syncViewSyncColLast => AppI18n.text((l10n) => l10n.uiSyncViewSyncColLast, kSyncColLast);
  static String get syncViewSyncTitle => AppI18n.text((l10n) => l10n.uiSyncViewSyncTitle, kSyncTitle);
  static String get syncViewSyncAll => AppI18n.text((l10n) => l10n.uiSyncViewSyncAll, kSyncAll);
  static String get syncViewSyncAllTip => AppI18n.text((l10n) => l10n.uiSyncViewSyncAllTip, kSyncAllTip);
  static String get syncViewSyncStop => AppI18n.text((l10n) => l10n.uiSyncViewSyncStop, kSyncStop);
  static String get syncViewSyncColSource => AppI18n.text((l10n) => l10n.uiSyncViewSyncColSource, kSyncColSource);
  static String get syncViewSyncColKind => AppI18n.text((l10n) => l10n.uiSyncViewSyncColKind, kSyncColKind);
  static String get syncViewSyncColMode => AppI18n.text((l10n) => l10n.uiSyncViewSyncColMode, kSyncColMode);
  static String get syncViewSyncColWhere => AppI18n.text((l10n) => l10n.uiSyncViewSyncColWhere, kSyncColWhere);
  static String get syncViewSourcesEmpty => AppI18n.text((l10n) => l10n.uiSyncViewSourcesEmpty, kSourcesEmpty);
  static String get syncViewSourcesEmptyHint => AppI18n.text((l10n) => l10n.uiSyncViewSourcesEmptyHint, kSourcesEmptyHint);
  static String get syncViewModeFull => AppI18n.text((l10n) => l10n.uiSyncViewModeFull, kModeFull);
  static String get syncViewModePartial => AppI18n.text((l10n) => l10n.uiSyncViewModePartial, kModePartial);
  static String get syncViewModeManual => AppI18n.text((l10n) => l10n.uiSyncViewModeManual, kModeManual);
  static String get syncViewSourceDefaultStorage => AppI18n.text((l10n) => l10n.uiSyncViewSourceDefaultStorage, kSourceDefaultStorage);
  static String get syncViewSyncRowTip => AppI18n.text((l10n) => l10n.uiSyncViewSyncRowTip, kSyncRowTip);
  static String get syncViewSyncMetaTitle => AppI18n.text((l10n) => l10n.uiSyncViewSyncMetaTitle, kSyncMetaTitle);
  static String get syncViewSyncDone => AppI18n.text((l10n) => l10n.uiSyncViewSyncDone, kSyncDone);
  static String get syncViewSyncAborted => AppI18n.text((l10n) => l10n.uiSyncViewSyncAborted, kSyncAborted);
  static String get syncViewSyncResultsTitle => AppI18n.text((l10n) => l10n.uiSyncViewSyncResultsTitle, kSyncResultsTitle);
  static String get syncViewSyncColNew => AppI18n.text((l10n) => l10n.uiSyncViewSyncColNew, kSyncColNew);
  static String get syncViewSyncColKnown => AppI18n.text((l10n) => l10n.uiSyncViewSyncColKnown, kSyncColKnown);
  static String get syncViewSyncColRemoved => AppI18n.text((l10n) => l10n.uiSyncViewSyncColRemoved, kSyncColRemoved);
  static String get syncViewSyncColQueued => AppI18n.text((l10n) => l10n.uiSyncViewSyncColQueued, kSyncColQueued);
  static String get syncViewSyncColError => AppI18n.text((l10n) => l10n.uiSyncViewSyncColError, kSyncColError);
  static String get syncViewSyncSectionLabel => AppI18n.text((l10n) => l10n.uiSyncViewSyncSectionLabel, kSyncSectionLabel);
  static String get syncViewSyncShortResults => AppI18n.text((l10n) => l10n.uiSyncViewSyncShortResults, kSyncShortResults);
  static String get syncViewSyncShortRuns => AppI18n.text((l10n) => l10n.uiSyncViewSyncShortRuns, kSyncShortRuns);
  static String get syncViewSyncResultsEmpty => AppI18n.text((l10n) => l10n.uiSyncViewSyncResultsEmpty, kSyncResultsEmpty);
  static String get syncViewSyncQueueNotBuilt => AppI18n.text((l10n) => l10n.uiSyncViewSyncQueueNotBuilt, kSyncQueueNotBuilt);
  static String get syncViewRunsTitle => AppI18n.text((l10n) => l10n.uiSyncViewRunsTitle, kRunsTitle);
  static String get syncViewRunsColKind => AppI18n.text((l10n) => l10n.uiSyncViewRunsColKind, kRunsColKind);
  static String get syncViewRunsColStarted => AppI18n.text((l10n) => l10n.uiSyncViewRunsColStarted, kRunsColStarted);
  static String get syncViewRunsColFinished => AppI18n.text((l10n) => l10n.uiSyncViewRunsColFinished, kRunsColFinished);
  static String get syncViewRunsColSummary => AppI18n.text((l10n) => l10n.uiSyncViewRunsColSummary, kRunsColSummary);
  static String get syncViewRunsEmpty => AppI18n.text((l10n) => l10n.uiSyncViewRunsEmpty, kRunsEmpty);
  static String get syncViewSyncPending => AppI18n.text((l10n) => l10n.uiSyncViewSyncPending, kSyncPending);
  static String get syncViewSourcesPending => AppI18n.text((l10n) => l10n.uiSyncViewSourcesPending, kSourcesPending);
  static String get syncViewRunsPending => AppI18n.text((l10n) => l10n.uiSyncViewRunsPending, kRunsPending);
}

/// Режим синка источника - словарь канона; неизвестный режим называется как
/// есть (канон печатает `mode` без словаря).
String syncModeLabel(Object? mode) {
  if (mode == 'full') return _L10n.syncViewModeFull;
  if (mode == 'partial') return _L10n.syncViewModePartial;
  if (mode == 'manual') return _L10n.syncViewModeManual;
  return mode is String ? mode : '';
}

/// Строка расписания одной задачи - часть `renderSchedule` канона
/// (app.js:2395-2406): интервал, срок в минутах и последний запуск.
String schedulePartText(String name, Object? entry) {
  final Map<String, Object?> slot = entry is Map
      ? Map<String, Object?>.from(entry)
      : const <String, Object?>{};
  final Object? interval = slot['interval'];
  if (interval is! num || interval == 0) {
    return '$name$kScheduleColon${_L10n.syncViewScheduleOff}';
  }
  final StringBuffer text = StringBuffer(
      '$name$kScheduleColon${_L10n.syncViewScheduleEvery}$interval${_L10n.syncViewScheduleMinutes}');
  final Object? next = slot['next_in'];
  if (next is num) {
    // «12:00» читается как время - канон показывает минуты (app.js:2400-2401).
    final int minutes = math.max(1, (next / 60).round());
    text.write('${_L10n.syncViewScheduleNext}$minutes${_L10n.syncViewScheduleMinutes}');
  }
  final Object? last = slot['last'];
  if (last is String && last.isNotEmpty) {
    text.write('${_L10n.syncViewScheduleLast}${shortTimeOf(last)}');
  }
  return text.toString();
}

/// Вся строка расписания: автоскан · автосинк и пометка «пока окно открыто»
/// (app.js:2407-2410); непрочитанное расписание - пустая строка, а не
/// «выключено» из молчания.
String scheduleLineText(Object? schedule) {
  if (schedule is! Map) return '';
  final Map<String, Object?> sched = Map<String, Object?>.from(schedule);
  return '${schedulePartText(kScheduleScan, sched['scan'])}$kScheduleJoin'
      '${schedulePartText(kScheduleSync, sched['sync'])} ${_L10n.syncViewScheduleNote}';
}

/// Заголовок полосы хода (renderSync app.js:4068-4074, 4090, 4106): после
/// прогона - «Синхронизация завершена/прервана», на втором этапе -
/// «Актуализация: метаданные», иначе текущий источник (пустой - «…», как
/// канон `sync.current || "…"`).
String syncTitleText(Map<String, Object?> sync) {
  final bool running = sync['running'] == true || sync['running'] == 1;
  if (!running) {
    final Object? error = sync['error'];
    return error != null && '$error'.isNotEmpty ? _L10n.syncViewSyncAborted : _L10n.syncViewSyncDone;
  }
  final Object? meta = sync['meta'];
  if (sync['meta_active'] == true && meta is Map) return _L10n.syncViewSyncMetaTitle;
  final Object? current = sync['current'];
  return current is String && current.isNotEmpty
      ? current
      : kSyncFallbackTitle;
}

/// Подпись хода - этап, источник, записи и этап записи (app.js:4075-4077,
/// 4091-4099); второй этап считает метаданные видео вне источников, после
/// прогона - только текст ошибки сервера (app.js:4107), без хвоста этапа.
String syncSubText(Map<String, Object?> sync) {
  final bool running = sync['running'] == true || sync['running'] == 1;
  if (!running) {
    final Object? error = sync['error'];
    return error == null ? '' : '$error';
  }
  final Object? meta = sync['meta'];
  if (sync['meta_active'] == true && meta is Map) {
    final Map<String, Object?> m = Map<String, Object?>.from(meta);
    final Object? current = m['current'];
    final Object? errors = m['errors'];
    return '${_L10n.syncViewSyncStageTwo}${m['done'] ?? 0}$kSyncSlash${m['total'] ?? 0}'
        '${current is String && current.isNotEmpty ? '$kSyncDot$current' : ''}'
        '${errors is num && errors > 0 ? '$kSyncDot${_L10n.syncViewSyncErrorsPrefix}$errors' : ''}';
  }
  final Object? index = sync['index'];
  final Object? total = sync['total'];
  final int shownIndex = math.max(index is num ? index.toInt() : 0, 1);
  final StringBuffer text = StringBuffer('${_L10n.syncViewSyncStageOne}$shownIndex'
      '$kSyncSlash${total is num && total > 0 ? total : 1}');
  final Object? fetch = sync['fetch'];
  if (fetch is Map && fetch['total'] is num && (fetch['total'] as num) != 0) {
    text.write('${_L10n.syncViewSyncFetchPrefix}${fetch['got'] ?? 0}'
        '$kSyncSlash${fetch['total']}');
  }
  final Object? stage = sync['stage'];
  if (stage is Map) {
    final String? title = kSyncStages['${stage['id'] ?? ''}'];
    if (title != null) {
      text.write('$kSyncDot$title');
      final Object? stageTotal = stage['total'];
      if (stageTotal is num && stageTotal > 0) {
        text.write(' ${stage['current'] ?? 0}$kSyncSlash$stageTotal');
      }
    }
  }
  return text.toString();
}

/// Счётчики полосы: во время хода - «новых N» (app.js:4101-4102), на этапе
/// 2/2 пусто (app.js:4078: числа этапа 1 про источники, а не метаданные),
/// после - «источников X / Y · новых Z» (app.js:4108-4109); пустое не
/// печатается.
String syncCountersText(Map<String, Object?> sync, int results) {
  final bool running = sync['running'] == true || sync['running'] == 1;
  if (running) {
    final Object? meta = sync['meta'];
    if (sync['meta_active'] == true && meta is Map) return '';
    return results > 0 ? '${_L10n.syncViewSyncNewPrefix}${sync['new_total'] ?? 0}' : '';
  }
  if (results == 0) return '';
  final Object? total = sync['total'];
  return '${_L10n.syncViewSyncSummarySources}$results$kSyncSlash'
      '${total is num && total > 0 ? total : results}'
      '${_L10n.syncViewSyncSummaryNew}${sync['new_total'] ?? 0}';
}

/// Доля полосы - тот же расчёт, что канон (app.js:4072, 4081-4088): на этапе
/// 2/2 - метаданные, иначе записи этапа выборки, этап записи, номер источника.
double syncProgressValue(Map<String, Object?> sync) {
  final bool running = sync['running'] == true || sync['running'] == 1;
  final Object? results = sync['results'];
  // Завершённый прогон с итогом - полоса полная (канон app.js:4104-4105);
  // во время хода доля считается по этапу, как app.js:4081-4088.
  if (!running && results is List && results.isNotEmpty) return 1.0;
  // Этап 2/2: полоса считается из meta.done/meta.total (app.js:4071-4073),
  // иначе остались бы счётчики источника с этапа 1.
  final Object? meta = sync['meta'];
  if (sync['meta_active'] == true && meta is Map) {
    final Map<String, Object?> m = Map<String, Object?>.from(meta);
    final Object? total = m['total'];
    final Object? done = m['done'];
    if (total is! num || total <= 0) return 0.0;
    final num part = done is num ? done : 0;
    return (part / total).clamp(0.0, 1.0).toDouble();
  }
  double percent = 0;
  final Object? fetch = sync['fetch'];
  if (fetch is Map && fetch['total'] is num && (fetch['total'] as num) > 0) {
    final num got = fetch['got'] is num ? fetch['got'] as num : 0;
    percent = got * 100 / (fetch['total'] as num);
  } else {
    final Object? stage = sync['stage'];
    if (stage is Map && stage['total'] is num && (stage['total'] as num) > 0) {
      final num current = stage['current'] is num ? stage['current'] as num : 0;
      percent = current * 100 / (stage['total'] as num);
    } else {
      final Object? total = sync['total'];
      if (total is num && total > 0) {
        final Object? index = sync['index'];
        percent = math.max(0, (index is num ? index : 0) - 1) * 100 / total;
      }
    }
  }
  return (percent / 100).clamp(0.0, 1.0).toDouble();
}

/// Сводка одного запуска журнала: `k: v, ...` или прочерк канона
/// (renderRuns app.js:4007-4010).
String runSummaryText(Map<String, Object?> run) {
  final Object? stats = run['stats'];
  if (stats is! Map || stats.isEmpty) return kRunsStatsDash;
  final Map<Object?, Object?> data = Map<Object?, Object?>.from(stats);
  return data.entries
      .map((MapEntry<Object?, Object?> item) => '${item.key}: ${item.value}')
      .join(', ');
}

/// Строки снимка poll: не-List - поле не прочитано (null); не-Map элемент -
/// часть ответа отброшена, и снимок тоже считается непрочитанным, а не
/// пустым списком (§8: пустота не выдаётся за ответ).
List<Map<String, Object?>>? _snapshotRows(Object? value) {
  if (value is! List) return null;
  final List<Map<String, Object?>> rows = <Map<String, Object?>>[
    for (final Object? item in value)
      if (item is Map) Map<String, Object?>.from(item),
  ];
  return rows.length == value.length ? rows : null;
}

/// Вкладка «Синхронизация» поверх фасада: источники, расписание, ход, итог и
/// журнал - из poll; действия - под подписанным правом sources (шапка файла).
class SyncHome extends StatefulWidget {
  const SyncHome({super.key, required this.facade});

  final Facade facade;

  @override
  State<SyncHome> createState() => _SyncHomeState();
}

class _SyncHomeState extends State<SyncHome> {
  Access? _access;

  /// Снимок poll: строки источников, журнал, ход синка и расписание.
  /// null - поле ещё не прочитано, и панель это называет, а не показывает
  /// пустоту (§8).
  List<Map<String, Object?>>? _sources;
  List<Map<String, Object?>>? _runs;
  Map<String, Object?>? _sync;
  Map<String, Object?>? _schedule;

  String _notice = '';
  Timer? _ticker;

  /// Открытый раздел панели (M4): источники по умолчанию, итог и журнал - по
  /// сегменту. Одна таблица за раз вместо трёх подряд.
  String _section = kSyncSectionSources;

  /// Тик в полёте (канон `ticking`, app.js:1025-1027): медленный poll не
  /// наслаивается сам на себя.
  bool _reading = false;

  /// Курсор журнала из ответа poll (канон `state.since`, app.js:1038):
  /// следующий тик просит записи после него, а не весь журнал.
  int _since = 0;

  @override
  void initState() {
    super.initState();
    widget.facade.access().then((Access access) {
      if (mounted) setState(() => _access = access);
    });
    _readState();
    // Канон опрашивает состояние всегда (`setInterval(tick, POLL_MS)`,
    // app.js:7786): ход синка меняет сервер, и в простое тоже.
    _ticker = Timer.periodic(
        Duration(milliseconds: kPollIntervalMs), (_) => _readState());
  }

  @override
  void dispose() {
    _ticker?.cancel();
    super.dispose();
  }

  void _notify(String text) {
    if (!mounted) return;
    setState(() => _notice = text);
  }

  /// Снимок состояния тем же `poll`, что у канона (app.js:1048-1066 зовёт
  /// renderSources/renderRuns/renderSync/renderSchedule на каждом тике).
  /// Курсор журнала (канон `state.since = snap.log_cursor`, app.js:1038)
  /// живёт в состоянии: каждый тик просит только новые записи, а не весь
  /// журнал с нуля.
  Future<void> _readState() async {
    if (_reading) return;
    _reading = true;
    try {
      final Map<String, Object?> res = await widget.facade
          .call('poll', <String, Object?>{'since': _since});
      if (!mounted) return;
      final Object? cursor = res['log_cursor'];
      if (cursor is num) _since = cursor.toInt();
      final Object? sources = res['sources'];
      final Object? runs = res['runs'];
      final Object? sync = res['sync'];
      final Object? schedule = res['schedule'];
      setState(() {
        _sources = _snapshotRows(sources);
        _runs = _snapshotRows(runs);
        _sync = sync is Map ? Map<String, Object?>.from(sync) : null;
        _schedule =
            schedule is Map ? Map<String, Object?>.from(schedule) : null;
      });
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    } finally {
      _reading = false;
    }
  }

  /// Право подписано до запроса (§4): синк правит источники и библиотеку.
  Future<bool> _gate() async {
    final Access access = _access ?? await widget.facade.access();
    if (!access.has(kSyncScope)) {
      _notify(access.denial(kSyncScope));
      return false;
    }
    return true;
  }

  /// «Актуализировать» - `sync_start` без аргумента (канон app.js:7681-7685:
  /// все источники, затем метаданные).
  Future<void> _start() async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('sync_start', null);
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

  /// «Остановить» - `sync_stop` (канон app.js:7687: остановка между
  /// источниками, чанками и на этапе 2).
  Future<void> _stop() async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('sync_stop', null);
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

  /// Синк одной строки - та же цель с `{source_id}` (канон app.js:7689-7699).
  Future<void> _startSource(int id) async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res = await widget.facade
          .call('sync_start', <String, Object?>{'source_id': id});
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
      padding: EdgeInsets.only(top: kMetrics.s3),
      child: Semantics(
        // Живой регион: ответ на действие читается без фокуса (как в
        // queue_view: подпись снаружи, текст не читается AT дважды).
        liveRegion: true,
        container: true,
        label: text,
        child: Semantics(
          excludeSemantics: true,
          child: Text(text, style: Theme.of(context).textTheme.bodySmall),
        ),
      ),
    );
  }

  // -- источники ------------------------------------------------------------

  Widget _cellHeader(ThemeData theme, String text, {int flex = 1}) {
    return Expanded(
      flex: flex,
      child: Text(text, style: theme.textTheme.labelSmall),
    );
  }

  Widget _sourcesSection(ThemeData theme) {
    // Узкое окно: восемь колонок таблицы сжимаются до нечитаемых - строка
    // источника переносится в две (M4). Порог - ширина панели, не окна.
    return LayoutBuilder(
      builder: (BuildContext context, BoxConstraints constraints) {
        final bool narrow = constraints.maxWidth < kSyncNarrowWidth;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            if (!narrow)
              Row(
                children: <Widget>[
                  _cellHeader(theme, _L10n.syncViewSyncColSource, flex: 4),
                  _cellHeader(theme, _L10n.syncViewSyncColKind, flex: 2),
                  _cellHeader(theme, _L10n.syncViewSyncColMode, flex: 2),
                  _cellHeader(theme, _L10n.syncViewSyncColWhere, flex: 3),
                  _cellHeader(theme, _L10n.syncViewSyncColTotal),
                  _cellHeader(theme, _L10n.syncViewSyncColDownloaded),
                  _cellHeader(theme, _L10n.syncViewSyncColPending),
                  _cellHeader(theme, _L10n.syncViewSyncColLast, flex: 2),
                ],
              ),
            ..._sourcesBody(theme, narrow: narrow),
          ],
        );
      },
    );
  }

  /// Строки источников или честное непрочитанное/пустое - общее для широкой
  /// таблицы и двухстрочного узкого вида.
  List<Widget> _sourcesBody(ThemeData theme, {required bool narrow}) {
    final List<Map<String, Object?>>? rows = _sources;
    if (rows == null) {
      return <Widget>[
        Padding(
          padding: EdgeInsets.only(top: kMetrics.s3),
          child: Text(_L10n.syncViewSourcesPending, style: theme.textTheme.bodyMedium),
        ),
      ];
    }
    if (rows.isEmpty) {
      return <Widget>[
        Padding(
          padding: EdgeInsets.only(top: kMetrics.s3),
          child: Text(_L10n.syncViewSourcesEmpty, style: theme.textTheme.bodyMedium),
        ),
        Text(_L10n.syncViewSourcesEmptyHint, style: theme.textTheme.bodySmall),
      ];
    }
    return <Widget>[
      for (final Map<String, Object?> src in rows)
        narrow ? _sourceRowNarrow(theme, src) : _sourceRow(theme, src),
    ];
  }

  String _sourceName(Map<String, Object?> src) {
    final Object? title = src['title'];
    return title is String && title.isNotEmpty
        ? title
        : '${src['remote_id'] ?? ''}';
  }

  /// Двухстрочная строка источника для узкого окна (M4): первая строка -
  /// имя, тип, режим и кнопка; вторая - куда, счётчики и последний синк с
  /// подписями колонок (в узком виде шапки нет, и числа без подписей были бы
  /// немыми). Значения - те же поля repo.sources, что в таблице.
  Widget _sourceRowNarrow(ThemeData theme, Map<String, Object?> src) {
    final Object? id = src['id'];
    final Object? kind = src['kind_label'];
    final Object? storage = src['storage_label'];
    final Object? account = src['account_label'];
    final TextStyle? small = theme.textTheme.bodySmall;
    final String name = _sourceName(src);
    final String mode = syncModeLabel(src['sync_mode']);
    final String where = storage is String && storage.isNotEmpty
        ? storage
        : _L10n.syncViewSourceDefaultStorage;
    final String accountText = account is String && account.isNotEmpty
        ? '$kSyncDot${_L10n.syncViewSourceAccountPrefix}$account'
        : '';
    final String counters = '${_L10n.syncViewSyncColTotal} ${src['total'] ?? 0}'
        '$kSyncDot${_L10n.syncViewSyncColDownloaded} ${src['downloaded'] ?? 0}'
        '$kSyncDot${_L10n.syncViewSyncColPending} ${src['pending'] ?? 0}';
    return Container(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s2),
      decoration: BoxDecoration(
        border: Border(
            bottom: BorderSide(color: theme.colorScheme.outlineVariant)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            children: <Widget>[
              Expanded(
                child: Text(
                  <String>[
                    name,
                    if (kind is String && kind.isNotEmpty) kind,
                    if (mode.isNotEmpty) mode,
                  ].join(kSyncDot),
                ),
              ),
              Semantics(
                label: '${_L10n.syncViewSyncRow}: $name',
                button: true,
                child: Tooltip(
                  message: _L10n.syncViewSyncRowTip,
                  child: TextButton(
                    onPressed: id is num ? () => _startSource(id.toInt()) : null,
                    child: Text(_L10n.syncViewSyncRow),
                  ),
                ),
              ),
            ],
          ),
          Text(
            '$where$accountText$kSyncDot$counters'
            '$kSyncDot${_L10n.syncViewSyncColLast} ${shortTimeOf(src['last_synced_at'])}',
            style: small,
          ),
        ],
      ),
    );
  }

  Widget _sourceRow(ThemeData theme, Map<String, Object?> src) {
    final Object? id = src['id'];
    final Object? storage = src['storage_label'];
    final Object? account = src['account_label'];
    final String name = _sourceName(src);
    final TextStyle? small = theme.textTheme.bodySmall;
    return Container(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s2),
      decoration: BoxDecoration(
        border: Border(
            bottom: BorderSide(color: theme.colorScheme.outlineVariant)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Expanded(flex: 4, child: Text(name)),
          Expanded(
              flex: 2, child: Text('${src['kind_label'] ?? ''}', style: small)),
          Expanded(
            flex: 2,
            child: Text(syncModeLabel(src['sync_mode']), style: small),
          ),
          Expanded(
            flex: 3,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  storage is String && storage.isNotEmpty
                      ? storage
                      : _L10n.syncViewSourceDefaultStorage,
                  style: small,
                ),
                if (account is String && account.isNotEmpty)
                  Text('${_L10n.syncViewSourceAccountPrefix}$account', style: small),
              ],
            ),
          ),
          Expanded(
            child: Text('${src['total'] ?? 0}', style: small,
                textAlign: TextAlign.right),
          ),
          Expanded(
            child: Text('${src['downloaded'] ?? 0}', style: small,
                textAlign: TextAlign.right),
          ),
          Expanded(
            child: Text('${src['pending'] ?? 0}', style: small,
                textAlign: TextAlign.right),
          ),
          Expanded(
            flex: 2,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(shortTimeOf(src['last_synced_at']), style: small),
                Semantics(
                  // Кнопка строки называет источник: одно «Синк» не отличает
                  // строки в списке AT.
                  label: '${_L10n.syncViewSyncRow}: $name',
                  button: true,
                  child: Tooltip(
                    message: _L10n.syncViewSyncRowTip,
                    child: TextButton(
                      onPressed:
                          id is num ? () => _startSource(id.toInt()) : null,
                      child: Text(_L10n.syncViewSyncRow),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  // -- ход, итог и журнал ---------------------------------------------------

  Widget _progress(ThemeData theme, Map<String, Object?> sync, int results) {
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s4),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Wrap(
            spacing: kMetrics.s3,
            runSpacing: kMetrics.s1,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Text(syncTitleText(sync), style: theme.textTheme.titleMedium),
              Text(syncSubText(sync), style: theme.textTheme.bodySmall),
            ],
          ),
          SizedBox(height: kMetrics.s2),
          // Полоса только показывает долю: числа читаются текстом ниже (§8).
          LinearProgressIndicator(value: syncProgressValue(sync)),
          SizedBox(height: kMetrics.s2),
          Text(syncCountersText(sync, results), style: theme.textTheme.bodySmall),
        ],
      ),
    );
  }

  Widget _resultsTable(ThemeData theme, List<Map<String, Object?>> rows) {
    final TextStyle? small = theme.textTheme.bodySmall;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        SizedBox(height: kMetrics.s4),
        Text(_L10n.syncViewSyncResultsTitle, style: theme.textTheme.titleMedium),
        Row(
          children: <Widget>[
            _cellHeader(theme, _L10n.syncViewSyncColSource, flex: 3),
            _cellHeader(theme, _L10n.syncViewSyncColMode, flex: 2),
            _cellHeader(theme, _L10n.syncViewSyncColNew),
            _cellHeader(theme, _L10n.syncViewSyncColKnown),
            _cellHeader(theme, _L10n.syncViewSyncColRemoved),
            _cellHeader(theme, _L10n.syncViewSyncColQueued),
            _cellHeader(theme, _L10n.syncViewSyncColError, flex: 3),
          ],
        ),
        for (final Map<String, Object?> entry in rows)
          Padding(
            padding: EdgeInsets.symmetric(vertical: kMetrics.s1),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Expanded(flex: 3, child: Text('${entry['title'] ?? ''}', style: small)),
                Expanded(
                    flex: 2,
                    child: Text(syncModeLabel(entry['mode']), style: small)),
                Expanded(child: Text('${entry['new'] ?? 0}', style: small)),
                Expanded(child: Text('${entry['known'] ?? 0}', style: small)),
                Expanded(child: Text('${entry['removed'] ?? 0}', style: small)),
                Expanded(child: Text('${entry['queued'] ?? 0}', style: small)),
                Expanded(
                  flex: 3,
                  child: Text('${entry['error'] ?? ''}', style: small),
                ),
              ],
            ),
          ),
        SizedBox(height: kMetrics.s2),
        Text(_L10n.syncViewSyncQueueNotBuilt, style: small),
      ],
    );
  }

  Widget _runsTable(ThemeData theme) {
    final List<Map<String, Object?>>? rows = _runs;
    final TextStyle? small = theme.textTheme.bodySmall;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(_L10n.syncViewRunsTitle, style: theme.textTheme.titleMedium),
        Row(
          children: <Widget>[
            _cellHeader(theme, _L10n.syncViewRunsColKind, flex: 2),
            _cellHeader(theme, _L10n.syncViewRunsColStarted, flex: 2),
            _cellHeader(theme, _L10n.syncViewRunsColFinished, flex: 2),
            _cellHeader(theme, _L10n.syncViewRunsColSummary, flex: 5),
          ],
        ),
        if (rows == null)
          Padding(
            padding: EdgeInsets.only(top: kMetrics.s2),
            child: Text(_L10n.syncViewRunsPending, style: theme.textTheme.bodyMedium),
          )
        else if (rows.isEmpty)
          Padding(
            padding: EdgeInsets.only(top: kMetrics.s2),
            child: Text(_L10n.syncViewRunsEmpty, style: theme.textTheme.bodyMedium),
          )
        else
          for (final Map<String, Object?> run in rows)
            Padding(
              padding: EdgeInsets.symmetric(vertical: kMetrics.s1),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Expanded(flex: 2, child: Text('${run['kind'] ?? ''}', style: small)),
                  Expanded(
                      flex: 2,
                      child: Text(shortTimeOf(run['started_at']), style: small)),
                  Expanded(
                      flex: 2,
                      child: Text(shortTimeOf(run['finished_at']), style: small)),
                  Expanded(
                      flex: 5, child: Text(runSummaryText(run), style: small)),
                ],
              ),
            ),
      ],
    );
  }

  /// Сегмент разделов панели (M4): одна таблица за раз вместо трёх подряд.
  /// Ключи у подписей - тесты целят в сегмент, а не в одноимённую шапку
  /// таблицы («Итог» есть и колонкой журнала).
  Widget _sectionBar() {
    return Semantics(
      label: _L10n.syncViewSyncSectionLabel,
      child: SegmentedButton<String>(
        showSelectedIcon: false,
        segments: <ButtonSegment<String>>[
          ButtonSegment<String>(
            value: kSyncSectionSources,
            label: Text(_L10n.syncViewSyncTitle,
                key: ValueKey<String>('sync-seg-sources')),
          ),
          ButtonSegment<String>(
            value: kSyncSectionResults,
            label: Text(_L10n.syncViewSyncShortResults,
                key: ValueKey<String>('sync-seg-results')),
          ),
          ButtonSegment<String>(
            value: kSyncSectionRuns,
            label: Text(_L10n.syncViewSyncShortRuns,
                key: ValueKey<String>('sync-seg-runs')),
          ),
        ],
        selected: <String>{_section},
        onSelectionChanged: (Set<String> values) =>
            setState(() => _section = values.first),
      ),
    );
  }

  /// Содержимое выбранного раздела: непрочитанный ход назван и здесь, а не
  /// выдан за пустой итог (§8).
  Widget _sectionContent(
      ThemeData theme, List<Map<String, Object?>> results) {
    if (_section == kSyncSectionResults) {
      if (_sync == null) {
        return Text(_L10n.syncViewSyncPending, style: theme.textTheme.bodyMedium);
      }
      return results.isEmpty
          ? Text(_L10n.syncViewSyncResultsEmpty, style: theme.textTheme.bodyMedium)
          : _resultsTable(theme, results);
    }
    if (_section == kSyncSectionRuns) return _runsTable(theme);
    return _sourcesSection(theme);
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final Map<String, Object?> sync = _sync ?? const <String, Object?>{};
    final bool running = sync['running'] == true || sync['running'] == 1;
    final Object? rawResults = sync['results'];
    final List<Map<String, Object?>> results = rawResults is List
        ? <Map<String, Object?>>[
            for (final Object? item in rawResults)
              if (item is Map) Map<String, Object?>.from(item),
          ]
        : const <Map<String, Object?>>[];
    final String scheduleLine = scheduleLineText(_schedule);
    return SingleChildScrollView(
      child: Padding(
        padding: EdgeInsets.all(kMetrics.s5),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Wrap(
              spacing: kMetrics.gapCta,
              runSpacing: kMetrics.s2,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                Text(_L10n.syncViewSyncTitle, style: theme.textTheme.headlineSmall),
                // Кнопки отражают ход синка (канон hidden по running,
                // app.js:4061-4062): пока идёт - только остановка.
                if (!running)
                  Tooltip(
                    message: _L10n.syncViewSyncAllTip,
                    child: FilledButton(
                        onPressed: _start, child: Text(_L10n.syncViewSyncAll)),
                  ),
                if (running)
                  OutlinedButton(
                      onPressed: _stop, child: Text(_L10n.syncViewSyncStop)),
              ],
            ),
            if (scheduleLine.isNotEmpty) ...<Widget>[
              SizedBox(height: kMetrics.s2),
              Text(scheduleLine, style: theme.textTheme.bodySmall),
            ],
            if (_sync == null)
              Padding(
                padding: EdgeInsets.only(top: kMetrics.s3),
                child: Text(_L10n.syncViewSyncPending, style: theme.textTheme.bodyMedium),
              )
            else if (running || results.isNotEmpty)
              _progress(theme, sync, results.length),
            if (_notice.isNotEmpty) _noticeLine(context, _notice),
            SizedBox(height: kMetrics.s4),
            _sectionBar(),
            SizedBox(height: kMetrics.s3),
            _sectionContent(theme, results),
            SizedBox(height: kMetrics.s5),
          ],
        ),
      ),
    );
  }
}
