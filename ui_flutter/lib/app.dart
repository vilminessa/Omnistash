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
/// Первый запуск (W6): тот же legal_state решает, спрашивать ли глобальные
/// правила - диалог §3.8 с обязательной галкой (Escape и крестик - отказ без
/// записи), принятие - legal_accept {aup, first_send} под queue и больше не
/// повторяется. Пустой прочитанный storages_list поднимает оверлей «Где
/// хранить видео?»: путь пишется текстом (проводника у клиента нет, §2),
/// «Добавить папку» - storage_add {path} под sources, «Настроить позже»
/// скрывает оверлей до конца сессии; непрочитанный список не выдаётся за
/// пустой.
///
/// Если фасад не передан (адрес, ключ и пин не в окружении), экран называет
/// причину и не показывает пустой список: слушатель не поднят, а не «данных
/// нет».

library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'embedded_player.dart';
import 'dialog_trap.dart';
import 'first_run.dart';
import 'i18n.dart';
import 'media_access.dart';
import 'player.dart';
import 'player_screen.dart';
import 'settings.dart';
import 'shortcuts.dart';
import 'storages_card.dart'
    show
        kAlreadyAdded,
        kMovedPromptHead,
        kMovedPromptMiddle,
        kMovedPromptTail,
        kRestorePromptHead,
        kRestorePromptTail;
import 'tabs.dart';
import 'theme.dart';

/// Сколько живёт ответ первого запуска над табами: тот же срок тоста канона
/// (3800 мс, ui_src/app.js:997-1007) - сообщение не остаётся навсегда.
const int kLegalNoticeMs = 3800;

/// Экран без сервера: человеку нужен ярлык, а не список переменных
/// окружения.
const String kNoServerMessage =
    'Сервер не запущен: запустите ярлык Omnistash - он поднимет сервер и '
    'откроет это окно.';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get appNoServerMessage => AppI18n.text((l10n) => l10n.uiAppNoServerMessage, kNoServerMessage);
  static String get dlgAdultTitle => AppI18n.text((l10n) => l10n.dlgAdultTitle, kAdultDialogTitle);
  static String get dlgAddAdultText => AppI18n.text((l10n) => l10n.dlgAddAdultText, kAdultDialogText);
  static String get dlgAdultCheck => AppI18n.text((l10n) => l10n.dlgAdultCheck, kAdultDialogCheck);
  static String get toastAdultDenied => AppI18n.text((l10n) => l10n.toastAdultDenied, kAdultDenied);
  static String get firstRunAupAccepted => AppI18n.text((l10n) => l10n.uiFirstRunAupAccepted, kAupAccepted);
  static String get firstRunAupDenied => AppI18n.text((l10n) => l10n.uiFirstRunAupDenied, kAupDenied);
  static String get firstRunAupRightsPending => AppI18n.text((l10n) => l10n.uiFirstRunAupRightsPending, kAupRightsPending);
  static String get settingsLegalAccept => AppI18n.text((l10n) => l10n.uiSettingsLegalAccept, kLegalAccept);
  static String get btnStop => AppI18n.text((l10n) => l10n.btnStop, kLegalDecline);
  static String get storagesCardRestorePromptHead => AppI18n.text((l10n) => l10n.uiStoragesCardRestorePromptHead, kRestorePromptHead);
  static String get storagesCardRestorePromptTail => AppI18n.text((l10n) => l10n.uiStoragesCardRestorePromptTail, kRestorePromptTail);
  static String get storagesCardMovedPromptHead => AppI18n.text((l10n) => l10n.uiStoragesCardMovedPromptHead, kMovedPromptHead);
  static String get storagesCardMovedPromptMiddle => AppI18n.text((l10n) => l10n.uiStoragesCardMovedPromptMiddle, kMovedPromptMiddle);
  static String get storagesCardMovedPromptTail => AppI18n.text((l10n) => l10n.uiStoragesCardMovedPromptTail, kMovedPromptTail);
  static String get storagesCardAlreadyAdded => AppI18n.text((l10n) => l10n.uiStoragesCardAlreadyAdded, kAlreadyAdded);
}

class OmnistashApp extends StatefulWidget {
  const OmnistashApp({
    super.key,
    required this.facade,
    this.startupProblem,
    this.opener,
    this.media,
    this.engineFactory,
  });

  /// Реальный транспорт к `--serve` или подмена в тесте (Facade).
  final Facade? facade;

  /// Почему подключения нет (файл подключения не найден/не разобран):
  /// экран без сервера показывает это вместо общего текста.
  final String? startupProblem;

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

  /// Версия из get_initial (app/api/core.py: version = app.__version__) -
  /// один источник, второго места нет; пустая - экран «О программе» честно
  /// скажет «не прочитана», а не выдумает номер.
  String _appVersion = '';
  String? _error;
  Map<String, Object?> _settings = const <String, Object?>{};
  Access? _access;
  String _adultConfirmedAt = '';
  String? _adultProblem;
  bool? _adultShownOverride;
  String _adultNotice = '';

  /// Первый запуск (W6): дата принятия правил из legal_state ('' = не
  /// приняты), вопрос уже задан, первое хранилище (null - не прочитано) и
  /// скрытие оверлея на сессию.
  String _aupAcceptedAt = '';
  bool _aupAsked = false;
  List<Map<String, Object?>>? _storages;
  bool _storagesDismissed = false;
  bool _wizardShown = false;
  String _legalNotice = '';

  /// Срок показа ответа первого запуска (канон тоста): каждое новое
  /// сообщение перезапускает отсчёт, пустое - снимает.
  Timer? _legalTimer;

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
      _boot();
    }
  }

  /// Старт окна (W6): настройки, факты согласий и список хранилищ читаются
  /// по порядку, и первый запуск спрашивает правила, затем первое
  /// хранилище (канон boot `bindSettings` + `updateWizard`). Диалоги идут
  /// последовательно, чтобы не лечь друг на друга.
  Future<void> _boot() async {
    await _loadSettings();
    await _readLegal(prompts: true);
    await _readStorages(prompts: true);
  }

  @override
  void dispose() {
    _legalTimer?.cancel();
    super.dispose();
  }

  /// Ответ первого запуска над табами: живёт как тост канона - новое
  /// сообщение заменяет прежнее, срок (kLegalNoticeMs) убирает его, поэтому
  /// «Правила приняты» не висит над вкладками до конца сессии.
  void _notice(String text) {
    if (!mounted) return;
    _legalTimer?.cancel();
    _legalTimer = text.isEmpty
        ? null
        : Timer(const Duration(milliseconds: kLegalNoticeMs), () {
            if (mounted) setState(() => _legalNotice = '');
          });
    setState(() => _legalNotice = text);
  }

  /// Новый фасад (тест подменяет транспорт, в production-окне фасад не
  /// меняется): снимок настроек и факт 18+ перечитываются - они обязаны
  /// соответствовать тому бэкенду, к которому ходит экран. Стартовые
  /// вопросы (правила, хранилище) повторно не показываются: они уже заданы
  /// в этой сессии.
  @override
  void didUpdateWidget(OmnistashApp oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.facade != oldWidget.facade) {
      _adultShownOverride = null;
      _loadSettings();
      _readLegal();
    }
  }

  Future<void> _loadSettings() async {
    final facade = widget.facade;
    if (facade == null) return;
    try {
      final res = await facade.call('get_initial', null);
      if (!mounted) return;
      final refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _error = refusal);
        return;
      }
      final settings = res['settings'];
      final version = res['version'];
      final theme = settings is Map ? settings['theme'] : null;
      final size = settings is Map ? settings['font_size'] : null;
      final next = settings is Map<String, Object?>
          ? settings
          : const <String, Object?>{};
      setState(() {
        if (version is String) _appVersion = version;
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
      if (!mounted) return;
      setState(() => _error = 'настройки не прочитаны: $error');
    }
  }

  /// Факты согласий из legal_state под правом read, подписанным до запроса
  /// (§4): дата 18+ и принятие правил (aup_accepted_at). Отказ или
  /// исключение названы текстом (§8); `prompts` - старт окна спрашивает
  /// правила, если они не приняты.
  Future<void> _readLegal({bool prompts = false}) async {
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
      final Object? aup = res['aup_accepted_at'];
      setState(() {
        _access = access;
        _adultConfirmedAt = '${res['adult_ok'] ?? ''}';
        _aupAcceptedAt = aup is String ? aup : '';
        _adultProblem =
            refusal is String && refusal.isNotEmpty ? refusal : null;
      });
      if (prompts && _aupAcceptedAt.isEmpty && _adultProblem == null) {
        await _askAup();
      }
    } on Object catch (error) {
      if (!mounted) return;
      setState(() => _adultProblem = 'согласия не прочитаны: $error');
    }
  }

  /// Диалог правил первого запуска (канон app.js:4905-4925): один раз за
  /// сессию; отказ ничего не пишет, принятие идёт через [_acceptAup].
  Future<void> _askAup() async {
    if (_aupAsked) return;
    final BuildContext? dialogContext = _navigator.currentContext;
    // Контекста нет - вопрос не задан: флаг ставится только после проверки,
    // иначе диалог потерялся бы навсегда (окно ещё не построено).
    if (dialogContext == null) return;
    _aupAsked = true;
    final bool? accepted = await showAupDialog(dialogContext);
    if (!mounted) return;
    if (accepted != true) {
      _notice(_L10n.firstRunAupDenied);
      return;
    }
    await _acceptAup();
  }

  /// Принятие правил: legal_accept {aup, first_send} под правом queue
  /// (app/http/scopes.py; app/legal.py пишет дату один раз). Право
  /// подписано до запроса, отказ сервера назван его текстом.
  Future<void> _acceptAup() async {
    final facade = widget.facade;
    final Access? access = _access;
    if (facade == null) return;
    if (access == null || !access.has(kAupScope)) {
      _notice(access?.denial(kAupScope) ?? _L10n.firstRunAupRightsPending);
      return;
    }
    try {
      final Map<String, Object?> res = await facade.call(
          'legal_accept', <String, Object?>{'aup': true, 'first_send': true});
      if (!mounted) return;
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _notice(refusal);
        return;
      }
      final Object? acceptedAt = res['aup_accepted_at'];
      if (acceptedAt is String && acceptedAt.isNotEmpty) {
        setState(() => _aupAcceptedAt = acceptedAt);
      }
      _notice(_L10n.firstRunAupAccepted);
    } on ApiFailure catch (failure) {
      if (!mounted) return;
      _notice(failure.reason);
    }
  }

  /// Список хранилищ под правом read (подписан до запроса, §4):
  /// непрочитанный список не выдаётся за пустой - оверлей первого
  /// хранилища спрашивается только по прочитанному пустому списку (§8).
  Future<void> _readStorages({bool prompts = false}) async {
    final facade = widget.facade;
    if (facade == null) return;
    final Access access = _access ?? await facade.access();
    if (!mounted) return;
    // Отказ права читает библиотека своим статусом - второй строкой над
    // табами он читался бы дважды; отказ сервера ниже называется здесь.
    if (!access.has(kWizardReadScope)) return;
    try {
      final Map<String, Object?> res =
          await facade.call('storages_list', null);
      if (!mounted) return;
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _storages = null);
        _notice(refusal);
        return;
      }
      final Object? rows = res['storages'];
      // Ответ без поля storages (или с отброшенными строками) - не пустой
      // список: оверлей «Где хранить видео?» по нему не поднимается (§8).
      List<Map<String, Object?>>? parsed;
      if (rows is List) {
        final List<Map<String, Object?>> items = <Map<String, Object?>>[
          for (final Object? row in rows)
            if (row is Map) Map<String, Object?>.from(row),
        ];
        if (items.length == rows.length) parsed = items;
      }
      setState(() => _storages = parsed);
      if (prompts && parsed != null) await _maybeWizard();
    } on ApiFailure catch (failure) {
      if (!mounted) return;
      setState(() => _storages = null);
      _notice(failure.reason);
    }
  }

  /// Оверлей «Где хранить видео?» - только если список прочитан и пуст
  /// (канон `updateWizard`: пусто и не скрыт на сессию). «Настроить позже»
  /// больше не показывает его в этой сессии.
  Future<void> _maybeWizard() async {
    final List<Map<String, Object?>>? rows = _storages;
    if (_wizardShown || _storagesDismissed || rows == null || rows.isNotEmpty) {
      return;
    }
    final BuildContext? dialogContext = _navigator.currentContext;
    if (dialogContext == null) return;
    _wizardShown = true;
    final String? added = await showStorageWizard(dialogContext,
        add: _addStorage);
    if (!mounted) return;
    if (added == null) {
      setState(() => _storagesDismissed = true);
    } else {
      await _readStorages();
    }
  }

  /// Добавление папки из оверлея: storage_add {path} под правом sources
  /// (app/http/scopes.py). Возвращает текст отказа или null. Hint сервера -
  /// не успех: папка не добавлена, и оверлей остаётся с названной причиной
  /// (канон app.js:5228-5260 спрашивает «Вернуть её?»/«Указать новый
  /// путь?»; полноценный диалог живёт в карточке хранилищ).
  Future<String?> _addStorage(String path) async {
    final facade = widget.facade;
    final Access? access = _access;
    if (facade == null) return _L10n.firstRunAupRightsPending;
    if (access == null || !access.has(kWizardScope)) {
      return access?.denial(kWizardScope) ?? _L10n.firstRunAupRightsPending;
    }
    try {
      final Map<String, Object?> res = await facade.call(
          'storage_add', <String, Object?>{'path': path});
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) return refusal;
      final Object? hint = res['hint'];
      if (hint is String && hint.isNotEmpty) {
        final Object? rawStorage = res['storage'];
        final Map<String, Object?> storage = rawStorage is Map
            ? Map<String, Object?>.from(rawStorage)
            : const <String, Object?>{};
        final String label = '${storage['label'] ?? ''}';
        if (hint == 'already') return _L10n.storagesCardAlreadyAdded;
        if (hint == 'detached' ||
            (hint == 'known_root' && storage['status'] != 'active')) {
          // Отвязанную папку сервер узнал: вернуть её можно в карточке
          // хранилищ - здесь честный отказ, а не «добавлено».
          return '${_L10n.storagesCardRestorePromptHead}$label${_L10n.storagesCardRestorePromptTail}';
        }
        if (hint == 'known_root') {
          final String old = '${storage['path'] ?? ''}';
          if (old.isNotEmpty && old != path) {
            return '${_L10n.storagesCardMovedPromptHead}$label${_L10n.storagesCardMovedPromptMiddle}$old'
                '${_L10n.storagesCardMovedPromptTail}';
          }
          return _L10n.storagesCardAlreadyAdded;
        }
        return 'Папка не добавлена: $hint';
      }
      return null;
    } on ApiFailure catch (failure) {
      return failure.reason;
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
      setState(() => _adultNotice = _L10n.toastAdultDenied);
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
      await _readLegal();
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
          title: _L10n.dlgAdultTitle,
          exitName: 'decline',
          showExitIcon: false,
          body: (BuildContext context, DialogTrap trap) => <Widget>[
            Text(_L10n.dlgAddAdultText,
                style: Theme.of(context).textTheme.bodyMedium),
            CheckboxListTile(
              key: const ValueKey<String>('adult-check'),
              value: checked,
              controlAffinity: ListTileControlAffinity.leading,
              contentPadding: EdgeInsets.zero,
              onChanged: (bool? value) =>
                  setDialogState(() => checked = value ?? false),
              title: Text(_L10n.dlgAdultCheck),
            ),
          ],
          actions: (BuildContext context, DialogTrap trap) => <Widget>[
            FilledButton(
                focusNode: trap.node('accept'),
                onPressed: checked
                    ? () => Navigator.pop(context, true)
                    : null,
                child: Text(_L10n.settingsLegalAccept)),
            OutlinedButton(
                focusNode: trap.node('decline'),
                onPressed: () => Navigator.pop(context, false),
                child: Text(_L10n.btnStop)),
          ],
        ),
      ),
    );
  }

  /// Глобальные команды оболочки: `?` открывает шпаргалку (§5.3). Открытый
  /// маршрут (карточка, плеер, диалог) её не получает - шпаргалка не
  /// наслаивается на диалог, у которого свой Esc. Остальные команды ведёт
  /// библиотека (свой ShortcutCommands в library_view.dart).
  bool _globalCommand(AppCommand command) {
    if (command != AppCommand.help) return false;
    final NavigatorState? navigator = _navigator.currentState;
    final BuildContext? dialogContext = _navigator.currentContext;
    if (navigator == null || dialogContext == null || navigator.canPop()) {
      return false;
    }
    unawaited(showShortcutHelp(dialogContext));
    return true;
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
      // Язык окна - настройка сервера `language` (settings.dart): ru - дефолт,
      // en - второй язык. Делегаты gen_l10n дают подписи AppLocalizations;
      // L10nBinder ниже выставляет текущий словарь коду без BuildContext.
      locale: localeOfSettings(_settings),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: L10nBinder(
        // Командный слой окна (§5.3, shortcuts.dart): шпаргалка по `?`
        // доступна поверх вкладок; остальные команды ведут экраны ниже
        // (библиотека встраивает свой слой).
        child: ShortcutCommands(
          onCommand: _globalCommand,
          child: facade == null
              ? _NoServerHome(themeId: _themeId, error: _error,
                  problem: widget.startupProblem)
              : OmnistashTabs(
                  facade: facade,
                  version: _appVersion,
                  media: media,
                  engineFactory: widget.engineFactory,
                  settings: _settings,
                  // Карточка строки (W2, шаг 3) открывает адрес: адрес НАШЕГО
                  // сервера (`/watch/<id>`) идёт во встроенный плеер Choreia
                  // (W4), внешний адрес площадки - в системный браузер, как
                  // раньше. Без HTTP-фасада (mock-окно) opener остаётся
                  // браузерным.
                  opener: widget.opener ??
                      EmbeddedPlayerOpener(
                        navigator: _navigator,
                        client: facade is ApiClient ? facade : null,
                      ),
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
                  legalNotice: _legalNotice,
                ),
        ),
      ),
    );
  }
}

/// Честный экран без слушателя: называет, чего не хватает, а не молчит.
class _NoServerHome extends StatelessWidget {
  const _NoServerHome({required this.themeId, this.error, this.problem});

  final String themeId;
  final String? error;
  final String? problem;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final text = error != null
        ? 'Сервер отвечает отказом: $error'
        : (problem != null && problem!.isNotEmpty
            ? problem!
            : _L10n.appNoServerMessage);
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
