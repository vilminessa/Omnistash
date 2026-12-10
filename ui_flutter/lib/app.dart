/// OmnistashApp (W2): Flutter-окно поверх живого фасада `--serve`
/// (запуск окна к серверу - omnistash.py --dev-window, debug.bat [1]).
///
/// Тема и размер текста читаются из настройки бэкенда (`get_initial` ->
/// `settings.theme`, `settings.font_size`, app/gui.py: get_initial), поэтому
/// браузерная страница клиента и Flutter-окно красятся одной выбранной
/// палитрой - выбор
/// человека «две темы, выбор в настройках» (docs/FLUTTER-TRANSITION.md §W1).
/// Снимок настроек целиком передаётся вкладкам: состав колонок (гейты
/// `col_*`) и сохранённый порядок (`sort_col`, `sort_dir`) читаются из него,
/// как `syncSortAndCols` в ui_src/app.js:3273. Битое значение настройки
/// возвращается дефолтом (theme.dart: normalizeThemeId и границы
/// kFontBounds), молчания нет: отказ называет текст сервера.
///
/// Взрослая вкладка (M15, параллель W6): факт «мне есть 18» читается здесь
/// из legal_state под правом read (подпись до запроса, §4), флаг показа -
/// из снимка show_adult_tab; вкладка видна только при обоих условиях
/// (app/api/legal.py: adult_tab) - флаг сам по себе доступа не даёт.
/// Подтверждение - датированный факт legal_accept {adult, aup} под queue
/// (app/legal.py пишет дату один раз), показ/скрытие флага -
/// adult_tab_show/hide под server_config (app/http/scopes.py); отказ
/// сервера назван текстом, а не молчанием.
///
/// Если фасад не передан (адрес, ключ и пин не в окружении), экран называет
/// причину и не показывает пустой список: слушатель не поднят, а не «данных
/// нет».

library;

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'media_access.dart';
import 'player.dart';
import 'player_screen.dart';
import 'settings.dart';
import 'tabs.dart';
import 'theme.dart';

class OmnistashApp extends StatefulWidget {
  const OmnistashApp({
    super.key,
    required this.facade,
    this.opener,
    this.media,
    this.engineFactory,
  });

  /// Реальный транспорт к `--serve` или подмена в тесте (Facade).
  final Facade? facade;

  /// Открытие адресов карточки (страница плеера, площадка). По умолчанию -
  /// системный браузер; тест подменяет его, чтобы прогон не запускал cmd.
  final UrlOpener? opener;

  /// Байтовые маршруты сервера для экрана плеера. `null` - берётся фасад,
  /// если он их умеет (production `ApiClient` умеет); тест подменяет.
  final MediaAccess? media;

  /// Фабрика движка плеера; `null` - нативный mpv, тест подменяет фейком.
  final PlayerEngineFactory? engineFactory;

  @override
  State<OmnistashApp> createState() => _OmnistashAppState();
}

class _OmnistashAppState extends State<OmnistashApp> {
  String _themeId = kDefaultThemeId;
  double? _fontSizePx;
  String? _error;
  Map<String, Object?> _settings = const <String, Object?>{};
  Access? _access;
  String _adultConfirmedAt = '';
  String? _adultProblem;
  bool? _adultShownOverride;
  String _adultNotice = '';

  /// Ключ навигатора: диалог 18+ открывается из состояния, которое строит
  /// MaterialApp, то есть ВЫШЕ него - свой context не видит Overlay, поэтому
  /// showDialog получает контекст навигатора (факт прогона: «No Navigator»).
  final GlobalKey<NavigatorState> _navigator = GlobalKey<NavigatorState>();

  /// Флаг вкладки: снимок настроек, поверх - ответ adult_tab_show/hide
  /// (сервер возвращает свежий флаг, перечитывать снимок не нужно).
  bool get _adultShown =>
      _adultShownOverride ?? _settings['show_adult_tab'] == true;

  /// Оба условия канона (app/api/legal.py: adult_tab): датированный факт
  /// «мне есть 18» И флаг. Один флаг вкладку не открывает.
  bool get _adultVisible => _adultConfirmedAt.isNotEmpty && _adultShown;

  @override
  void initState() {
    super.initState();
    if (widget.facade != null) {
      _loadSettings();
      _readAdult();
    }
  }

  /// Новый фасад (тест подменяет транспорт, в production-окне фасад не
  /// меняется): снимок настроек и факт 18+ перечитываются - они обязаны
  /// соответствовать тому бэкенду, к которому ходит экран.
  @override
  void didUpdateWidget(OmnistashApp oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.facade != oldWidget.facade) {
      _adultShownOverride = null;
      _loadSettings();
      _readAdult();
    }
  }

  Future<void> _loadSettings() async {
    final facade = widget.facade;
    if (facade == null) return;
    try {
      final res = await facade.call('get_initial', null);
      final refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _error = refusal);
        return;
      }
      final settings = res['settings'];
      final theme = settings is Map ? settings['theme'] : null;
      final size = settings is Map ? settings['font_size'] : null;
      final next = settings is Map<String, Object?>
          ? settings
          : const <String, Object?>{};
      setState(() {
        _themeId = normalizeThemeId(theme is String ? theme : null);
        _fontSizePx = size is num ? size.toDouble() : null;
        // Смена флага снимком сервера отменяет прошлый ответ show/hide.
        if (next['show_adult_tab'] != _settings['show_adult_tab']) {
          _adultShownOverride = null;
        }
        _settings = next;
        _error = null;
      });
    } catch (error) {
      setState(() => _error = 'настройки не прочитаны: $error');
    }
  }

  /// Факт 18+ из legal_state под правом read, подписанным до запроса (§4).
  /// Отказ или исключение названы текстом (§8).
  Future<void> _readAdult() async {
    final facade = widget.facade;
    if (facade == null) return;
    final Access access = await facade.access();
    if (!mounted) return;
    if (!access.has(kAdultReadScope)) {
      setState(() {
        _access = access;
        _adultProblem = access.denial(kAdultReadScope);
      });
      return;
    }
    try {
      final Map<String, Object?> res = await facade.call('legal_state', null);
      if (!mounted) return;
      final Object? refusal = res['error'];
      setState(() {
        _access = access;
        _adultConfirmedAt = '${res['adult_ok'] ?? ''}';
        _adultProblem =
            refusal is String && refusal.isNotEmpty ? refusal : null;
      });
    } on Object catch (error) {
      if (!mounted) return;
      setState(() => _adultProblem = 'согласия не прочитаны: $error');
    }
  }

  /// Подтверждение 18+: явный диалог (галка до «Принять», вход на отказ,
  /// §3.8) -> legal_accept {adult, aup} (право queue) -> adult_tab_show
  /// (право server_config). Факт датируется и хранится на сервере
  /// (app/legal.py): вкладка появляется только по нему.
  Future<void> _confirmAdult() async {
    final facade = widget.facade;
    final Access? access = _access;
    if (facade == null) return;
    if (access == null) {
      setState(() => _adultProblem =
          'права ключа ещё не прочитаны - подтверждение не отправляется');
      return;
    }
    if (!access.has(kAdultAcceptScope)) {
      setState(() => _adultProblem = access.denial(kAdultAcceptScope));
      return;
    }
    final bool? confirmed = await _adultDialog();
    if (confirmed != true) {
      setState(() => _adultNotice = kAdultDenied);
      return;
    }
    try {
      // Канон фиксирует оба факта одним явным принятием (adult + aup):
      // подтверждение 18+ не отменяет принятия правил.
      final Map<String, Object?> res = await facade.call('legal_accept',
          <String, Object?>{'adult': true, 'aup': true});
      if (!mounted) return;
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _adultProblem = refusal);
        return;
      }
    } on Object catch (error) {
      if (!mounted) return;
      setState(() => _adultProblem = 'подтверждение не записалось: $error');
      return;
    }
    if (!access.has(kAdultConfigScope)) {
      setState(() => _adultProblem = access.denial(kAdultConfigScope));
      return;
    }
    try {
      final Map<String, Object?> shown =
          await facade.call('adult_tab_show', null);
      if (!mounted) return;
      final Object? refusal = shown['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _adultProblem = refusal);
        return;
      }
      setState(() {
        _adultShownOverride = true;
        _adultProblem = null;
        _adultNotice = '';
      });
      await _readAdult();
      await _loadSettings();
    } on Object catch (error) {
      if (!mounted) return;
      setState(() => _adultProblem = 'вкладка не открылась: $error');
    }
  }

  /// Скрытие вкладки (adult_tab_hide, право server_config): подтверждение
  /// 18+ остаётся фактом, флаг выключается - вкладка исчезает, окно
  /// возвращается на Библиотеку (канон syncAdultTab).
  Future<void> _hideAdult() async {
    final facade = widget.facade;
    final Access? access = _access;
    if (facade == null) return;
    if (access == null) {
      setState(() => _adultProblem =
          'права ключа ещё не прочитаны - скрытие не отправляется');
      return;
    }
    if (!access.has(kAdultConfigScope)) {
      setState(() => _adultProblem = access.denial(kAdultConfigScope));
      return;
    }
    try {
      final Map<String, Object?> res =
          await facade.call('adult_tab_hide', null);
      if (!mounted) return;
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _adultProblem = refusal);
        return;
      }
      setState(() {
        _adultShownOverride = false;
        _adultProblem = null;
        _adultNotice = '';
      });
      await _loadSettings();
    } on Object catch (error) {
      if (!mounted) return;
      setState(() => _adultProblem = 'скрытие не прошло: $error');
    }
  }

  /// Диалог 18+ по §3.8: галка обязательна, «Принять» до неё неактивна,
  /// вход ведёт на отказ.
  Future<bool?> _adultDialog() {
    bool checked = false;
    return showDialog<bool>(
      context: _navigator.currentContext ?? context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => StatefulBuilder(
        builder: (BuildContext context, StateSetter setDialogState) =>
            DialogScaffold(
          title: kAdultDialogTitle,
          exitName: 'decline',
          showExitIcon: false,
          body: (BuildContext context, DialogTrap trap) => <Widget>[
            Text(kAdultDialogText,
                style: Theme.of(context).textTheme.bodyMedium),
            CheckboxListTile(
              key: const ValueKey<String>('adult-check'),
              value: checked,
              controlAffinity: ListTileControlAffinity.leading,
              contentPadding: EdgeInsets.zero,
              onChanged: (bool? value) =>
                  setDialogState(() => checked = value ?? false),
              title: const Text(kAdultDialogCheck),
            ),
          ],
          actions: (BuildContext context, DialogTrap trap) => <Widget>[
            FilledButton(
                focusNode: trap.node('accept'),
                onPressed: checked
                    ? () => Navigator.pop(context, true)
                    : null,
                child: const Text(kLegalAccept)),
            OutlinedButton(
                focusNode: trap.node('decline'),
                onPressed: () => Navigator.pop(context, false),
                child: const Text(kLegalDecline)),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = buildTheme(_themeId, fontSizePx: _fontSizePx);
    final facade = widget.facade;
    // Production-фасад (`ApiClient`) сам отдаёт байтовые маршруты: доступ к
    // медиа не дублируется в проводке окна. Тест подменяет его отдельно.
    final MediaAccess? media =
        widget.media ?? (facade is MediaAccess ? facade as MediaAccess : null);
    return MaterialApp(
      title: 'Omnistash',
      navigatorKey: _navigator,
      debugShowCheckedModeBanner: false,
      theme: theme,
      home: facade == null
          ? _NoServerHome(themeId: _themeId, error: _error)
          : OmnistashTabs(
              facade: facade,
              media: media,
              engineFactory: widget.engineFactory,
              settings: _settings,
              // Карточка строки (W2, шаг 3) открывает адрес: системный
              // браузер поверх того же `--serve`, новых зависимостей нет.
              opener: widget.opener ?? const BrowserOpener(),
              // Карточка настроек (W3, шаг 1) после успешной записи
              // перечитывает снимок: тема и размер текста обновляются.
              onReload: _loadSettings,
              // Взрослая вкладка (M15): видимость - оба условия канона,
              // действия подтверждения и скрытия проводятся здесь под
              // подписанными правами.
              adultShown: _adultShown,
              adultVisible: _adultVisible,
              adultConfirmedAt: _adultConfirmedAt,
              adultProblem: _adultProblem,
              adultNotice: _adultNotice,
              onAdultConfirm: _confirmAdult,
              onAdultHide: _hideAdult,
            ),
    );
  }
}

/// Честный экран без слушателя: называет, чего не хватает, а не молчит.
class _NoServerHome extends StatelessWidget {
  const _NoServerHome({required this.themeId, this.error});

  final String themeId;
  final String? error;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final text = error == null
        ? 'Сервер не запущен: слушатель не поднят (--serve без serve_enabled '
            'не поднимает его вовсе; окно к серверу - omnistash.py --dev-window '
            'из debug.bat [1]), адрес, ключ и пин не '
            'переданы в окружении (OMNISTASH_API_URL, OMNISTASH_API_TOKEN, '
            'OMNISTASH_API_CERT_SHA256). Данные библиотеки не показаны - это '
            'отсутствие сервера, а не пустая библиотека.'
        : 'Сервер отвечает отказом: $error';
    return Scaffold(
      backgroundColor: theme.colorScheme.surfaceContainerLowest,
      body: Center(
        child: Semantics(
          liveRegion: true,
          label: text,
          child: Padding(
            padding: EdgeInsets.all(kMetrics.s5),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text('Omnistash', style: theme.textTheme.headlineSmall),
                SizedBox(height: kMetrics.s4),
                Text(text, style: theme.textTheme.bodyMedium),
                SizedBox(height: kMetrics.s3),
                Text('тема: ${themeLabel(themeId)}',
                    style: theme.textTheme.bodySmall),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
