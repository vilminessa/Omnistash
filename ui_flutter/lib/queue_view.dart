/// Вкладка «Очередь» (W6): панель очереди загрузки как в браузерном клиенте.
///
/// Канон - `ui_src/index.html:300-356` (панель, кнопки, заметки, полоса хода,
/// таблица строк) и `renderQueue`/`renderDl` (`ui_src/app.js:4017-4168`).
/// Источник состояния - тот же снимок `poll`, что у браузера: `queue` -
/// строки `repo.queue_rows` (id, key, title, status, status_label,
/// last_error), `dl` - снимок воркера `DownloadWorker.state` (running, done,
/// failed, attempted, current, bot_hint), `ffmpeg` - пометка деградации без
/// ffmpeg (found/degraded/running), `account` - реестр аккаунтов (подсказка
/// «не бот» гаснет, когда аккаунт привязан).
///
/// Цели - только существующие методы `app/api/queue_sync.py` (QueueSyncMixin)
/// и `enqueue` для повтора одной строки: `queue_start`, `queue_stop`,
/// `queue_retry {attempt_chain}`. Все они под правом `queue`
/// (app/http/scopes.py), право подписывается до запроса (§4); отказ сервера
/// показывается его текстом (§8), клиент причин не выдумывает.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'grid_cells.dart' show humanSizeOf, roleOfStatus, statusLabelOf;
import 'library_view.dart' show kPollIntervalMs;
import 'motion.dart';
import 'neumorphism.dart';
import 'theme.dart';
import 'video_card.dart' show humanDurationOf;
import 'i18n.dart';

/// Право всех целей панели (app/http/scopes.py: queue_start, queue_stop,
/// queue_retry и enqueue - queue).
const String kQueueScope = 'queue';

// -- подписи панели: index.html:300-356 и renderQueue/renderDl app.js ---------

/// Заголовок панели и кнопки воркера (index.html:304-308).
const String kQueueTitle = 'Очередь загрузки';
const String kQueueStart = 'Запустить';
const String kQueueStop = 'Остановить';

/// Кнопка повтора упавших; число доклеивается каноном
/// (`t(...) + " (" + failed + ")"`, app.js:4143-4144).
const String kQueueRetry = 'Повторить упавшие';

/// Флаг «другая дорога» и его подсказка - значения i18n (M13):
/// queue.chain.label/tip/on/off (app/i18n.py).
const String kQueueChain = 'Попробовать другую дорогу';
const String kQueueChainTip =
    'Для упавших строк: забыть дорогу, которая выиграла, и прогнать '
    'цепочку дорог выкачки заново. Сеть пользователя не меняется - '
    'обход DPI не трогается.';
const String kQueueChainOn = 'другая дорога прогоняется заново';
const String kQueueChainOff = 'прежная выигравшая дорога площадки';

/// Шапка таблицы строк (index.html:351).
const String kQueueColStatus = 'Статус';
const String kQueueColTitle = 'Название';
const String kQueueColKey = 'Ключ';

/// Пустая очередь - текст канона (index.html:354): это прочитанный пустой
/// список, а не молчание.
const String kQueueEmpty = 'Очередь пуста.';

/// Пустая очередь (M4): канон молчит после «Очередь пуста.», человек ищет,
/// откуда взять строки. Подсказка называет вход, кнопка ведёт в библиотеку;
/// экран вне оболочки вкладок (переход невозможен) - это названо, а не
/// спрятано мёртвой кнопкой.
const String kQueueEmptyHint =
    'Строки появляются из библиотеки: скачайте видео там или из карточки.';
const String kQueueToLibrary = 'Открыть библиотеку';
const String kQueueNoLibraryLink =
    'Переход в библиотеку недоступен: экран открыт вне оболочки вкладок.';

/// Непрочитанная очередь: poll ещё не ответил - подпись называет источник,
/// а не притворяется пустой очередью (§8).
const String kQueuePending =
    'очередь не прочитана - жду ответ сервера (poll поле queue)';

/// Строка очереди: прочерк канона на пустое название и повтор этой строки
/// (`row.title || "—"`, `data-retry`, app.js:4034-4035).
const String kQueueRowFallback = '—';
const String kQueueRowRetry = 'повторить эту';

/// Полоса хода: заголовок без current у канона - «…», счётчики
/// `скачано N · ошибок M · в этой сессии K` (app.js:4157-4167), процент,
/// скорость (`humanSpeed` = humanSize + «/с», app.js:4052) и ETA.
const String kQueueDlFallbackTitle = '…';
const String kQueueDonePrefix = 'скачано ';
const String kQueueFailedPrefix = ' · ошибок ';
const String kQueueAttemptedPrefix = ' · в этой сессии ';
const String kQueueEtaPrefix = ' · осталось ';
const String kQueueSpeedSuffix = '/с';
const String kQueueDot = ' · ';

/// Сводки ответов целей: повтор упавших (app.js:7674-7677) и повтор строки
/// (app.js:4045-4046). Тексты отказа сервера клиент не дублирует.
const String kQueueRetriedPrefix = 'В очередь возвращено: ';
const String kQueueRequeuedPrefix = 'В очередь снова: ';
const String kQueueRequeueFailed = 'Не удалось поставить в очередь';

/// Заметки панели (index.html:318-336): тихая деградация без ffmpeg и
/// подсказка про вход («подтвердите, что вы не бот», kind=bot) - гаснут
/// кнопкой «Скрыть» и сами, когда причина ушла.
const String kQueueFfmpegNote =
    'ffmpeg не найден: склейка, метаданные и субтитры в файл, '
    'перекодировка - недоступны.';
const String kQueueFfmpegInstall = 'Установить ffmpeg';
const String kQueueBotNote =
    'Площадка просила войти в аккаунт («подтвердите, что вы не бот») - '
    'настройте аккаунт Google.';
const String kQueueAccountSetup = 'Настроить аккаунт';
const String kQueueHide = 'Скрыть';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get queueRetryLabel => AppI18n.text((l10n) => l10n.queueRetryLabel, kQueueRetry);
  static String get queueViewSpeedSuffix => AppI18n.text((l10n) => l10n.uiQueueViewSpeedSuffix, kQueueSpeedSuffix);
  static String get queueViewEtaPrefix => AppI18n.text((l10n) => l10n.uiQueueViewEtaPrefix, kQueueEtaPrefix);
  static String get queueViewDonePrefix => AppI18n.text((l10n) => l10n.uiQueueViewDonePrefix, kQueueDonePrefix);
  static String get queueViewFailedPrefix => AppI18n.text((l10n) => l10n.uiQueueViewFailedPrefix, kQueueFailedPrefix);
  static String get queueViewAttemptedPrefix => AppI18n.text((l10n) => l10n.uiQueueViewAttemptedPrefix, kQueueAttemptedPrefix);
  static String get queueViewRetriedPrefix => AppI18n.text((l10n) => l10n.uiQueueViewRetriedPrefix, kQueueRetriedPrefix);
  static String get queueViewRequeuedPrefix => AppI18n.text((l10n) => l10n.uiQueueViewRequeuedPrefix, kQueueRequeuedPrefix);
  static String get queueViewTitle => AppI18n.text((l10n) => l10n.uiQueueViewTitle, kQueueTitle);
  static String get queueViewStart => AppI18n.text((l10n) => l10n.uiQueueViewStart, kQueueStart);
  static String get queueViewStop => AppI18n.text((l10n) => l10n.uiQueueViewStop, kQueueStop);
  static String get queueChainLabel => AppI18n.text((l10n) => l10n.queueChainLabel, kQueueChain);
  static String get queueChainTip => AppI18n.text((l10n) => l10n.queueChainTip, kQueueChainTip);
  static String get queueChainOn => AppI18n.text((l10n) => l10n.queueChainOn, kQueueChainOn);
  static String get queueChainOff => AppI18n.text((l10n) => l10n.queueChainOff, kQueueChainOff);
  static String get colStatus => AppI18n.text((l10n) => l10n.colStatus, kQueueColStatus);
  static String get colTitle => AppI18n.text((l10n) => l10n.colTitle, kQueueColTitle);
  static String get queueViewColKey => AppI18n.text((l10n) => l10n.uiQueueViewColKey, kQueueColKey);
  static String get queueViewEmpty => AppI18n.text((l10n) => l10n.uiQueueViewEmpty, kQueueEmpty);
  static String get queueViewEmptyHint => AppI18n.text((l10n) => l10n.uiQueueViewEmptyHint, kQueueEmptyHint);
  static String get queueViewToLibrary => AppI18n.text((l10n) => l10n.uiQueueViewToLibrary, kQueueToLibrary);
  static String get queueViewNoLibraryLink => AppI18n.text((l10n) => l10n.uiQueueViewNoLibraryLink, kQueueNoLibraryLink);
  static String get queueViewPending => AppI18n.text((l10n) => l10n.uiQueueViewPending, kQueuePending);
  static String get queueViewRowRetry => AppI18n.text((l10n) => l10n.uiQueueViewRowRetry, kQueueRowRetry);
  static String get queueViewRequeueFailed => AppI18n.text((l10n) => l10n.uiQueueViewRequeueFailed, kQueueRequeueFailed);
  static String get queueViewFfmpegNote => AppI18n.text((l10n) => l10n.uiQueueViewFfmpegNote, kQueueFfmpegNote);
  static String get queueViewFfmpegInstall => AppI18n.text((l10n) => l10n.uiQueueViewFfmpegInstall, kQueueFfmpegInstall);
  static String get queueViewBotNote => AppI18n.text((l10n) => l10n.uiQueueViewBotNote, kQueueBotNote);
  static String get queueViewAccountSetup => AppI18n.text((l10n) => l10n.uiQueueViewAccountSetup, kQueueAccountSetup);
  static String get queueViewHide => AppI18n.text((l10n) => l10n.uiQueueViewHide, kQueueHide);
}

/// Подписи кнопки повтора с числом упавших - та же форма, что канон.
String queueRetryLabel(int failed) => '${_L10n.queueRetryLabel} ($failed)';

/// Подпись полосы хода: процент, скорость и остаток - только то, что
/// назвал сервер (канон app.js:4161-4164).
String queueProgressText(Map<String, Object?> current) {
  // Канон renderDl печатает ход только при current (`current ? ... : ""`,
  // app.js:4161-4164): пустой снимок не обещает «0%» - это выглядело бы
  // измеренным нулём, а не отсутствием данных.
  if (current.isEmpty) return '';
  final Object? rawPercent = current['percent'];
  final num percent = rawPercent is num ? rawPercent : 0;
  final Object? speed = current['speed'];
  final Object? eta = current['eta'];
  final String speedText = speed is num && speed > 0
      ? '$kQueueDot${humanSizeOf(speed)}${_L10n.queueViewSpeedSuffix}'
      : '';
  final String etaText = eta is num && eta > 0
      ? '${_L10n.queueViewEtaPrefix}${humanDurationOf(eta)}'
      : '';
  return '$percent%$speedText$etaText';
}

/// Счётчики воркера: `скачано N · ошибок M` и сессия, если она была
/// (канон app.js:4165-4167 - нулевая сессия не печатается).
String queueCountersText(Map<String, Object?> dl) {
  final Object done = dl['done'] ?? 0;
  final Object failed = dl['failed'] ?? 0;
  final Object attempted = dl['attempted'] ?? 0;
  final String base = '${_L10n.queueViewDonePrefix}$done${_L10n.queueViewFailedPrefix}$failed';
  return attempted is num && attempted > 0
      ? '$base${_L10n.queueViewAttemptedPrefix}$attempted'
      : base;
}

/// Вкладка «Очередь» поверх фасада: строки и ход - из poll, действия -
/// под подписанным правом queue (см. шапку файла).
class QueueHome extends StatefulWidget {
  const QueueHome({
    super.key,
    required this.facade,
    this.onOpenFfmpeg,
    this.onOpenAccounts,
    this.onOpenLibrary,
  });

  final Facade facade;

  /// Переход к карточкам настроек: канон ведёт «Установить ffmpeg» в оверлей
  /// установки, а «Настроить аккаунт» - на вкладку настроек; в Flutter обе
  /// карточки живут на вкладке «Настройки», поэтому кнопка называет переход,
  /// а не рисуется мёртвой.
  final VoidCallback? onOpenFfmpeg;
  final VoidCallback? onOpenAccounts;

  /// Переход в библиотеку из пустой очереди (M4). null - экран открыт вне
  /// оболочки вкладок, и пустая очередь это называет, а не держит мёртвую
  /// кнопку.
  final VoidCallback? onOpenLibrary;

  @override
  State<QueueHome> createState() => _QueueHomeState();
}

class _QueueHomeState extends State<QueueHome> {
  Access? _access;

  /// Снимок poll: `dl` воркера, строки `queue`, поле `ffmpeg` и аккаунты.
  /// null - poll ещё не ответил, и панель это называет.
  Map<String, Object?>? _dl;
  List<Map<String, Object?>>? _queue;
  Map<String, Object?> _ffmpeg = const <String, Object?>{};
  int _accounts = 0;

  String _notice = '';
  bool _chain = false;
  bool _ffmpegDismissed = false;
  bool _botDismissed = false;
  Timer? _ticker;

  /// Тик в полёте (`ticking` канона, app.js:1025-1027): медленный poll не
  /// наслаивается сам на себя.
  bool _reading = false;

  @override
  void initState() {
    super.initState();
    widget.facade.access().then((Access access) {
      if (mounted) setState(() => _access = access);
    });
    _readState();
    // Канон опрашивает состояние всегда: `setInterval(tick, POLL_MS)`
    // (ui_src/app.js:7786) - и в простое тоже: очередь меняет сервер и
    // другая вкладка, а не только нажатие здесь. Тик после действия и
    // возврата на вкладку поэтому не теряется: таймер не останавливается
    // вместе с воркером.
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

  /// Снимок состояния тем же `poll`, что у канона (app.js:1061 зовёт
  /// renderQueue/renderDl на каждом тике). Пока воркер идёт, ход
  /// перечитывается канонным интервалом; в простое - тоже (канон
  /// `setInterval(tick, POLL_MS)`), поле читается после записи, чтобы
  /// счётчики не висели на старом снимке.
  Future<void> _readState() async {
    // Канон `ticking`: тик не наслаивается. Цена guard'а: немедленное
    // перечитывание после действия (`_start` -> `_readState`), совпавшее с
    // тиком в полёте, проглатывается - снимок придёт следующим тиком
    // таймера (опрос постоянный), не позже kPollIntervalMs.
    if (_reading) return;
    _reading = true;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('poll', <String, Object?>{'since': 0});
      if (!mounted) return;
      final Object? dl = res['dl'];
      final Object? queue = res['queue'];
      final Object? ffmpeg = res['ffmpeg'];
      final Object? account = res['account'];
      setState(() {
        _dl = dl is Map ? Map<String, Object?>.from(dl) : null;
        _queue = queue is List
            ? <Map<String, Object?>>[
                for (final Object? item in queue)
                  if (item is Map) Map<String, Object?>.from(item),
              ]
            : null;
        _ffmpeg = ffmpeg is Map
            ? Map<String, Object?>.from(ffmpeg)
            : const <String, Object?>{};
        _accounts = account is Map && account['accounts'] is List
            ? (account['accounts'] as List).length
            : 0;
        if (_ffmpeg['found'] == true || _ffmpeg['found'] == 1) {
          _ffmpegDismissed = false; // канон: найден - пометка снова возможна
        }
      });
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    } finally {
      _reading = false;
    }
  }

  /// Право подписано до запроса (§4): очередь качает и меняет строки.
  Future<bool> _gate() async {
    final Access access = _access ?? await widget.facade.access();
    if (!access.has(kQueueScope)) {
      _notify(access.denial(kQueueScope));
      return false;
    }
    return true;
  }

  Future<void> _start() async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('queue_start', null);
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
      final Map<String, Object?> res =
          await widget.facade.call('queue_stop', null);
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

  /// «Повторить упавшие»: attempt_chain - флаг «другая дорога» (M13); сводка
  /// называет, какая дорога прогоняется, из ответа сервера, не из флага.
  Future<void> _retryFailed() async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res = await widget.facade
          .call('queue_retry', <String, Object?>{'attempt_chain': _chain});
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _notify(refusal);
        return;
      }
      final Object retried = res['retried'] ?? 0;
      final String road = res['attempt_chain'] == true
          ? _L10n.queueChainOn
          : _L10n.queueChainOff;
      _notify('${_L10n.queueViewRetriedPrefix}$retried$kQueueDot$road');
      await _readState();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  /// Повтор одной строки - та же цель канона `enqueue {ids:[id]}` без
  /// storage_id (хранилище остаётся прежним, coalesce в enqueue).
  Future<void> _retryRow(int id) async {
    if (!await _gate()) return;
    try {
      final Map<String, Object?> res = await widget.facade
          .call('enqueue', <String, Object?>{'ids': <int>[id]});
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _notify(refusal);
        return;
      }
      final Object? queued = res['queued'];
      _notify(queued is num && queued > 0
          ? '${_L10n.queueViewRequeuedPrefix}$queued'
          : _L10n.queueViewRequeueFailed);
      await _readState();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    }
  }

  Widget _noticeLine(BuildContext context, String text) {
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s3),
      child: Semantics(
        // Живой регион: ответ на действие читается без фокуса. Подпись
        // снаружи, текст исключён из семантики - иначе AT объявил бы его
        // дважды (тот же приём, что video_card.dart и library_view.dart).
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

  Widget _noteBox(
    BuildContext context, {
    required String text,
    String? actionLabel,
    VoidCallback? onAction,
    required VoidCallback onHide,
  }) {
    final ThemeData theme = Theme.of(context);
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s3),
      child: Container(
        width: double.infinity,
        padding: EdgeInsets.all(kMetrics.s3),
        decoration: BoxDecoration(
          color: theme.colorScheme.surface,
          border: Border.all(color: theme.colorScheme.outlineVariant),
          borderRadius: BorderRadius.circular(kMetrics.r3),
        ),
        child: Wrap(
          spacing: kMetrics.gapCta,
          runSpacing: kMetrics.s2,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: <Widget>[
            Text(text, style: theme.textTheme.bodySmall),
            if (actionLabel != null && onAction != null)
              NeumorphicButton(onPressed: onAction, label: actionLabel),
            NeumorphicButton(onPressed: onHide, label: _L10n.queueViewHide),
          ],
        ),
      ),
    );
  }

  Widget _progress(ThemeData theme, Map<String, Object?> current) {
    final Object? title = current['title'];
    final Object? stage = current['stage'];
    final Object? rawPercent = current['percent'];
    final double percent = rawPercent is num ? rawPercent.toDouble() : 0.0;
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
              Text(
                title is String && title.isNotEmpty
                    ? title
                    : kQueueDlFallbackTitle,
                style: theme.textTheme.titleMedium,
              ),
              if (stage is String && stage.isNotEmpty)
                Text(stage, style: theme.textTheme.bodySmall),
            ],
          ),
          SizedBox(height: kMetrics.s2),
          // Полоса только показывает долю: число читается текстом ниже (§8).
          // Материал кита - вдавленный жёлоб и заполнение accent; появление
          // короткое, reduced motion даёт Duration.zero (motion.dart).
          MotionFade(
            duration: MotionName.fast,
            curve: MotionCurve.decelerate,
            child: NeumorphicProgress(
              value: (percent / 100).clamp(0.0, 1.0).toDouble(),
              height: kMetrics.s2,
            ),
          ),
          SizedBox(height: kMetrics.s1),
          Text(queueProgressText(current), style: theme.textTheme.bodySmall),
        ],
      ),
    );
  }

  /// Счётчики одной строкой и действия рядом с ошибкой (M4): «скачано ·
  /// ошибок · сессия» - один Text канона (app.js:4165-4167), ошибка воркера -
  /// сразу за ним, повтор упавших и флаг «другая дорога» - там же, а не в
  /// шапке панели. Ошибки нет - действия стоят у счётчиков, которые её
  /// называют числом.
  Widget _countersLine(ThemeData theme, Map<String, Object?> dl, int failed) {
    final Object? error = dl['error'];
    final String errorText = error is String ? error : '';
    final TextStyle? small = theme.textTheme.bodySmall;
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s2),
      child: Wrap(
        spacing: kMetrics.gapCta,
        runSpacing: kMetrics.s1,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: <Widget>[
          Text(queueCountersText(dl), style: small),
          if (errorText.isNotEmpty)
            Text(errorText,
                style: small?.copyWith(color: theme.colorScheme.error)),
          if (failed > 0)
            NeumorphicButton(
                onPressed: _retryFailed, label: queueRetryLabel(failed)),
          // Флаг живёт вместе с кнопкой повтора: упавших нет - решения не о
          // чём спрашивать (канон queue-chain-wrap, app.js:4147-4148).
          if (failed > 0)
            Row(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                Checkbox(
                  value: _chain,
                  onChanged: (bool? value) =>
                      setState(() => _chain = value ?? false),
                ),
                // Подпись переносится: на узком окне с крупным текстом ряд
                // иначе шире Wrap (RenderFlex overflow, факт
                // adaptive_layout_test).
                Flexible(
                  child: Tooltip(
                    message: _L10n.queueChainTip,
                    child: Text(_L10n.queueChainLabel),
                  ),
                ),
              ],
            ),
        ],
      ),
    );
  }

  Widget _tableHead(ThemeData theme) {
    final TextStyle? style = theme.textTheme.labelSmall;
    // Шапка таблицы - плоскость: только разделитель канона, без пары теней.
    return DecoratedBox(
      key: const ValueKey<String>('queue-head-plane'),
      decoration: BoxDecoration(
        border:
            Border(bottom: BorderSide(color: theme.colorScheme.outlineVariant)),
      ),
      child: Padding(
        padding: EdgeInsets.symmetric(
            horizontal: kMetrics.s3, vertical: kMetrics.s2),
        child: Row(
          children: <Widget>[
            Expanded(flex: 2, child: Text(_L10n.colStatus, style: style)),
            Expanded(flex: 5, child: Text(_L10n.colTitle, style: style)),
            Expanded(flex: 3, child: Text(_L10n.queueViewColKey, style: style)),
          ],
        ),
      ),
    );
  }

  Widget _table(ThemeData theme, int? activeId) {
    final List<Map<String, Object?>>? rows = _queue;
    // Семантика таблицы канона (role=table/row/cell, index.html:349-356):
    // здесь Row/Column без Table-роли - эквивалент для AT не назван без
    // AT-прогона, это названный разрыв, а не молчание.
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _tableHead(theme),
        SizedBox(height: kMetrics.s2),
        if (rows == null)
          Text(_L10n.queueViewPending, style: theme.textTheme.bodyMedium)
        else if (rows.isEmpty)
          _emptyState(theme)
        else
          for (final Map<String, Object?> row in rows)
            _QueueRow(
              key: ValueKey<String>('queue-row-${row['id']}'),
              row: row,
              // Выбора строк в очереди нет: selected - строка текущей
              // загрузки, единственное устойчивое «выбранное» состояние
              // региона. Статус и подпись остаются носителями смысла.
              selected: activeId != null &&
                  row['id'] is num &&
                  (row['id'] as num).toInt() == activeId,
              onRetry: _retryRow,
            ),
      ],
    );
  }

  /// Пустая очередь (M4): текст канона, подсказка входа и переход в
  /// библиотеку. Перехода нет - экран это называет, а не рисует мёртвую
  /// кнопку.
  Widget _emptyState(ThemeData theme) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(_L10n.queueViewEmpty, style: theme.textTheme.bodyMedium),
        SizedBox(height: kMetrics.s1),
        Text(_L10n.queueViewEmptyHint, style: theme.textTheme.bodySmall),
        SizedBox(height: kMetrics.s1),
        if (widget.onOpenLibrary != null)
          TextButton(
            key: const ValueKey<String>('queue-open-library'),
            onPressed: widget.onOpenLibrary,
            child: Text(_L10n.queueViewToLibrary),
          )
        else
          Text(_L10n.queueViewNoLibraryLink, style: theme.textTheme.bodySmall),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final Map<String, Object?> dl = _dl ?? const <String, Object?>{};
    final Object? running = dl['running'];
    final bool active = running == true || running == 1;
    final Object? current = dl['current'];
    final Map<String, Object?> currentMap = current is Map
        ? Map<String, Object?>.from(current)
        : const <String, Object?>{};
    final Object? currentId = currentMap['id'];
    final int? activeId = currentId is num ? currentId.toInt() : null;
    final Object? rawFailed = dl['failed'];
    final int failed = rawFailed is num ? rawFailed.toInt() : 0;
    final Map<String, Object?> ff = _ffmpeg;
    final bool ffmpegFound = ff['found'] == true || ff['found'] == 1;
    final bool ffmpegRunning = ff['running'] == true || ff['running'] == 1;
    final bool ffmpegDegraded = ff['degraded'] == true || ff['degraded'] == 1;
    final bool showFfmpegNote =
        ffmpegDegraded && !ffmpegFound && !ffmpegRunning && !_ffmpegDismissed;
    final bool botHint = dl['bot_hint'] == true || dl['bot_hint'] == 1;
    final bool showBotNote = botHint && _accounts == 0 && !_botDismissed;
    return SingleChildScrollView(
      child: Padding(
        padding: EdgeInsets.all(kMetrics.s5),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            // Сводка и действия - одна выпуклая плоскость региона. Внутри -
            // плоские заметки и вдавленная полоса хода, а не ещё одна тень.
            MotionSlide(
              duration: MotionName.fast,
              child: NeumorphicSurface(
                key: const ValueKey<String>('queue-summary-surface'),
                depth: NeumorphicDepth.raised,
                radius: BorderRadius.circular(kMetrics.r3),
                padding: EdgeInsets.all(kMetrics.s4),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Wrap(
                      spacing: kMetrics.gapCta,
                      runSpacing: kMetrics.s2,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: <Widget>[
                        Text(_L10n.queueViewTitle,
                            style: theme.textTheme.headlineSmall),
                        // Кнопки отражают состояние воркера: пока идёт - только
                        // стоп (канон hidden по running, app.js:4138-4139).
                        if (!active)
                          NeumorphicButton(
                              onPressed: _start, label: _L10n.queueViewStart),
                        if (active)
                          NeumorphicButton(
                              onPressed: _stop, label: _L10n.queueViewStop),
                      ],
                    ),
                    if (showFfmpegNote)
                      MotionFade(
                        duration: MotionName.fast,
                        curve: MotionCurve.decelerate,
                        child: _noteBox(
                          context,
                          text: _L10n.queueViewFfmpegNote,
                          actionLabel: widget.onOpenFfmpeg == null
                              ? null
                              : _L10n.queueViewFfmpegInstall,
                          onAction: widget.onOpenFfmpeg,
                          onHide: () =>
                              setState(() => _ffmpegDismissed = true),
                        ),
                      ),
                    if (showBotNote)
                      MotionFade(
                        duration: MotionName.fast,
                        curve: MotionCurve.decelerate,
                        child: _noteBox(
                          context,
                          text: _L10n.queueViewBotNote,
                          actionLabel: widget.onOpenAccounts == null
                              ? null
                              : _L10n.queueViewAccountSetup,
                          onAction: widget.onOpenAccounts,
                          onHide: () => setState(() => _botDismissed = true),
                        ),
                      ),
                    if (active || current != null)
                      MotionSlide(
                        duration: MotionName.fast,
                        child: _progress(theme, currentMap),
                      ),
                    if (_dl != null && dl.isNotEmpty)
                      _countersLine(theme, dl, failed),
                    if (_notice.isNotEmpty)
                      MotionFade(
                        duration: MotionName.fast,
                        curve: MotionCurve.decelerate,
                        child: _noticeLine(context, _notice),
                      ),
                  ],
                ),
              ),
            ),
            SizedBox(height: kMetrics.s4),
            _table(theme, activeId),
          ],
        ),
      ),
    );
  }
}

/// Строка очереди - плоская, как `.row` канона: разделитель, hover/selected
/// заливки теми же ролями, что у таблицы библиотеки, и ни одной пары теней.
/// Тень на каждой строке - paint-цена и визуальный шум (DESIGN-NEOMORPHISM
/// §1.3, §5.7); глубину региона несёт выпуклая сводка выше.
class _QueueRow extends StatefulWidget {
  const _QueueRow({
    super.key,
    required this.row,
    required this.selected,
    required this.onRetry,
  });

  final Map<String, Object?> row;
  final bool selected;
  final void Function(int id) onRetry;

  @override
  State<_QueueRow> createState() => _QueueRowState();
}

class _QueueRowState extends State<_QueueRow> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final String themeId = themeIdOf(context);
    final Object? status = widget.row['status'];
    final String statusText = status is String ? status : '';
    final Object? title = widget.row['title'];
    final Object? reason = widget.row['last_error'];
    final Object? key = widget.row['key'];
    final Object? id = widget.row['id'];
    final int? rowId = id is num ? id.toInt() : null;
    final bool canRetry = statusText == 'failed' && rowId != null;
    final String rowKey = rowId?.toString() ?? widget.row.hashCode.toString();
    // Покой прозрачен: строка лежит на плоскости панели. Выбор приоритетнее
    // наведения - тот же порядок, что `.row.selected` перед `.row:hover`.
    final Color fill = widget.selected
        ? roleColor(themeId, 'selected')
        : _hovered
            ? roleColor(themeId, 'hover')
            : Colors.transparent;
    return MouseRegion(
      onEnter: (_) {
        if (_hovered) return;
        setState(() => _hovered = true);
      },
      onExit: (_) {
        if (!_hovered) return;
        setState(() => _hovered = false);
      },
      child: AnimatedContainer(
        key: ValueKey<String>('queue-row-surface-$rowKey'),
        // Отклик строки - только заливка, короткая длительность шкалы; при
        // reduced motion motionOf отдаёт Duration.zero.
        duration: motionOf(context, MotionName.fast),
        curve: motionCurve(MotionCurve.standard),
        padding: EdgeInsets.symmetric(
            horizontal: kMetrics.s3, vertical: kMetrics.s2),
        decoration: BoxDecoration(
          color: fill,
          border: Border(
            bottom: BorderSide(color: theme.colorScheme.outlineVariant),
          ),
        ),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Expanded(
              flex: 2,
              child: Text(
                statusLabelOf(widget.row),
                style: theme.textTheme.bodySmall?.copyWith(
                    color: roleColor(themeId, roleOfStatus(statusText))),
              ),
            ),
            Expanded(
              flex: 5,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(title is String && title.isNotEmpty
                      ? title
                      : kQueueRowFallback),
                  if (reason is String && reason.isNotEmpty)
                    // Причина падения живёт в строке, а не только в журнале
                    // (канон row-reason, app.js:4022-4027).
                    Text(reason, style: theme.textTheme.bodySmall),
                ],
              ),
            ),
            Expanded(
              flex: 3,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(key is String ? key : '',
                      style: theme.textTheme.bodySmall),
                  if (canRetry)
                    // Плотная строка: ссылка остаётся плоской, без тени
                    // кнопки на каждой строке (DESIGN-NEOMORPHISM §4.2).
                    TextButton(
                      // canRetry уже сузил rowId до int (status failed и id
                      // есть) - повторный `!` ничего не доказывает.
                      onPressed: () => widget.onRetry(rowId),
                      child: Text(_L10n.queueViewRowRetry),
                    ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
