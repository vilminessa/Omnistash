/// Табы окна (W2, шаг 2; W3, шаг 1; W6 - очередь и синхронизация;
/// W6-параллель - взрослая вкладка): Библиотека, Синхронизация, Очередь,
/// Настройки.
///
/// Порядок и подписи - тот же `TAB_RU` в ui_src/app.js:5770 (library, sync,
/// queue, settings). `platform` из того словаря - динамические вкладки
/// площадок (app.js:5958), не часть основной панели; сверку порядка ведёт
/// `tools/check_flutter_mirror.py`, который читает и Dart, и JS.
///
/// Взрослая вкладка (M15, параллель W6): канон держит вкладки площадок
/// отдельной строкой `platform-tabs` рядом с основной панелью
/// (`ui_src/index.html:50`), и `renderPlatformTabs` (app.js:5958-6012)
/// добавляет вкладку площадки только при `!p.adult || state.adultVisible`,
/// где `visible = confirmed && shown` (app/api/legal.py: adult_tab): дата
/// подтверждения «мне есть 18» И флаг показа. Флаг сам по себе доступа не
/// даёт - без даты вкладки нет, а причина названа полосой гейта, а не
/// молчанием. Факт читает и действия проводит оболочка (`app.dart`) под
/// подписанными правами read/queue/server_config (app/http/scopes.py);
/// здесь - только вид: кнопка вкладки, панель с датой и скрытием, диалог не
/// здесь. Экран взрослой площадки - `adult_site.dart` (поиск, каталог,
/// список; нейтральные тексты), он не отменяет гейты 18+ контентных входов.
/// Скрытие возвращает на Библиотеку, как `syncAdultTab` канона
/// (app.js:276-298). Гейты 18+ контентных входов (добавление, каталог
/// площадки, массовая группа) этой вкладкой не ослабляются.
///
/// M3 (аудит UX, единый язык вкладок): основные четыре вкладки - прежний
/// ряд, площадки - вторым рядом чипсами под ним; взрослая площадка - чип в
/// том же ряду с «18+» и подсказкой, отдельной дублирующей кнопки нет. Пока
/// открыта панель площадки, основной ряд не называет ни одну вкладку
/// выбранной (TabBar не рисуется - он всегда держит индекс), а над
/// контентом стоят крошки «Библиотека / <площадка>» («где я»).
///
/// Заглушки называют, какой экран не построен и на какой волне он ложится,
/// а не показывают пустой контент: «журнал пуст» или «очередь пуста» без
/// сервера было бы ложью, и здесь их нет. Все четыре вкладки построены
/// (Библиотека - W2, Настройки - W3, Очередь и Синхронизация - W6),
/// поэтому `kTabStubs` пуст.
///
/// Семантика: `TabBar` сам строит tab-роли (каждая вкладка - `Semantics`
/// с `selected` и `button`, активная читается тестом через flagsCollection),
/// `TabBarView` - панели: эквиваленты `aria` tablist/tab/tabpanel из
/// `ui_src/app.js` (§3.1 DESIGN-UI). Отдельного флага для «не построен»
/// в семантике нет - текст панели называет это словами.

library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'access.dart';
import 'adult_site.dart';
import 'api_client.dart';
import 'i18n.dart';
import 'library_view.dart';
import 'media_access.dart';
import 'platform_tabs.dart';
import 'player.dart';
import 'player_screen.dart';
import 'queue_view.dart';
import 'settings.dart';
import 'sync_view.dart';
import 'theme.dart';

/// Порядок подписей табов - тот же, что значения `TAB_RU` в ui_src/app.js
/// (без динамических вкладок площадок). Сверку ведёт
/// tools/check_flutter_mirror.py.
const List<String> kTabLabels = <String>[
  'Библиотека', 'Синхронизация', 'Очередь', 'Настройки',
];

/// Подпись вкладки для показа: kTabLabels - идентификатор канона (порядок и
/// ключ панели), текст берётся из словаря окна (i18n.dart), ru - fallback.
String tabLabel(BuildContext context, String label) => switch (label) {
  'Библиотека' => t(context, (l10n) => l10n.tabLibrary, label),
  'Синхронизация' => t(context, (l10n) => l10n.tabSync, label),
  'Очередь' => t(context, (l10n) => l10n.tabQueue, label),
  'Настройки' => t(context, (l10n) => l10n.tabSettings, label),
  _ => label,
};

/// Честные заглушки: каждая называет, какой экран не построен, на какой
/// волне ложится и что должно в него войти, а не показывает пустой контент:
/// «журнал пуст» без сервера было бы ложью, и здесь его нет. Все четыре
/// вкладки построены (Библиотека - W2, Настройки - W3, Очередь и
/// Синхронизация - W6), поэтому заглушек нет; пустая карта названа, а не
/// спрятана - страж различает «нет заглушек» и «заглушки потеряны».
const Map<String, String> kTabStubs = <String, String>{};

/// Вкладки, экраны которых построены: заглушки для них были бы ложью.
const List<String> kTabsBuilt = <String>[
  'Библиотека', 'Синхронизация', 'Очередь', 'Настройки',
];

// -- бейдж очереди (W6, паритет-1) --------------------------------------------
// Канон - `renderStats` ui_src/app.js:1215-1231: бейдж `#queue-badge` на
// вкладке «Очередь» из poll.stats. Счётчики шапки рисует библиотека
// (library_view.dart) тем же снимком. Сверку ведёт tools/check_flutter_mirror.py.

/// Бейдж вкладки «Очередь» - `#queue-badge` канона: число в очереди, скрыт
/// при нуле (`badge.hidden = !stats.queued`).
const String kQueueBadgeKey = 'queue-badge';

// -- взрослая вкладка (W6-параллель): вид гейта 18+ ---------------------------

/// Нейтральная подпись взрослой площадки - значение словаря
/// (app/i18n.py: adult.site): ни имени площадки, ни её доменов.
const String kAdultTabLabel = 'Взрослая площадка';

/// Пометка вкладки - канон `esc(name + " 18+")` (ui_src/app.js:5995).
const String kAdultTabSuffix = ' 18+';

/// Короткая пометка панели (app/i18n.py: adult.tab_note).
const String kAdultNote = 'Возрастной контент';

/// Тексты диалога подтверждения - значения словаря (app/i18n.py:
/// dlg.adult.title, dlg.add_adult.text, dlg.adult.check).
const String kAdultDialogTitle = 'Возрастной контент';
const String kAdultDialogText =
    'Эта площадка содержит материалы для взрослых. Подтвердите, '
    'что вам есть 18 лет, вы применяете эти материалы только для '
    'личного пользования и несёте ответственность за скачиваемое '
    '(docs/ACCEPTABLE_USE.md).';
const String kAdultDialogCheck = 'Мне есть 18 лет - подтверждаю';

/// Отказ и причина скрытой вкладки - значения словаря
/// (app/i18n.py: toast.adult_denied, toast.adult_hidden).
const String kAdultDenied = 'Подтверждение 18+ не получено';
const String kAdultHiddenNote = 'Вкладка взрослой площадки скрыта: подтвердите 18+';

/// Кнопки входа в гейт и скрытия: канон прячет вкладку флагом настройки и
/// спрашивает 18+ только из контентных сценариев (add/catalog/bulk) - здесь
/// это единственный вход оболочки, подписи минимальные и нейтральные,
/// названы клиентскими (страж держит их список, §8).
const String kAdultConfirmLabel = 'Подтвердить 18+';
const String kAdultHideLabel = 'Скрыть вкладку';

/// Права целей - из app/http/scopes.py SCOPE_OF: чтение факта и вкладки -
/// read, подтверждение 18+ - queue, показ/скрытие флага вкладки -
/// server_config. Подписываются до запроса (§4) там, где цель вызывается
/// (app.dart).
const String kAdultReadScope = 'read';
const String kAdultAcceptScope = 'queue';
const String kAdultConfigScope = 'server_config';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get platformTabsNoFieldPrefix => AppI18n.text((l10n) => l10n.uiPlatformTabsNoFieldPrefix, kPlatformNoFieldPrefix);
  static String get adultSite => AppI18n.text((l10n) => l10n.adultSite, kAdultTabLabel);
  static String get adultTabNote => AppI18n.text((l10n) => l10n.adultTabNote, kAdultNote);
  static String get toastAdultHidden => AppI18n.text((l10n) => l10n.toastAdultHidden, kAdultHiddenNote);
  static String get tabsConfirmLabel => AppI18n.text((l10n) => l10n.uiTabsConfirmLabel, kAdultConfirmLabel);
  static String get tabsHideLabel => AppI18n.text((l10n) => l10n.uiTabsHideLabel, kAdultHideLabel);
  static String get platformTabsPlatformsPending => AppI18n.text((l10n) => l10n.uiPlatformTabsPlatformsPending, kPlatformsPending);
}

/// Таб-панель окна поверх фасада: первая вкладка - библиотека (W2 шаг 1),
/// «Синхронизация» - источники, расписание, ход синка, итог и журнал из
/// poll (W6), «Очередь» - панель загрузки из poll (W6), «Настройки» -
/// карточка зеркала схемы (W3 шаг 1); взрослая вкладка - только при
/// подтверждении 18+ и флаге.
class OmnistashTabs extends StatefulWidget {
  const OmnistashTabs({
    super.key,
    required this.facade,
    this.settings = const <String, Object?>{},
    this.version = '',
    this.opener,
    this.media,
    this.engineFactory,
    this.onReload,
    this.adultShown = false,
    this.adultVisible = false,
    this.adultConfirmedAt = '',
    this.adultProblem,
    this.adultNotice = '',
    this.legalNotice = '',
    this.onAdultConfirm,
    this.onAdultHide,
  });

  final Facade facade;

  /// Снимок настроек из `get_initial`: состав колонок (гейты `col_*`) и
  /// порядок сортировки (`sort_col`, `sort_dir`) читаются из него; карточка
  /// настроек рисует значения из этого же снимка.
  final Map<String, Object?> settings;

  /// Версия окна из `get_initial` (поле `version`): её показывает «О
  /// программе» в настройках. Пустая - версия не прочитана, и экран скажет
  /// это, а не выдумает номер.
  final String version;

  /// Открытие адресов (страница плеера, площадка) - системный браузер по
  /// умолчанию; тест подменяет его и сверяет URL.
  final UrlOpener? opener;

  /// Байтовые маршруты сервера (медиа, субтитры, обложки, HLS), ключ и пин:
  /// их читает экран плеера. `null` - фасад не умеет отдавать байты, и
  /// библиотека называет это отказом, а не молчанием.
  final MediaAccess? media;

  /// Фабрика движка плеера; `null` - нативный mpv. Тест подменяет её фейком.
  final PlayerEngineFactory? engineFactory;

  /// Перечитать `get_initial` после успешной записи настройки: тема, размер
  /// текста и значения карточки обновляются из снимка сервера.
  final VoidCallback? onReload;

  /// Взрослая вкладка (M15): флаг показа, видимость (оба условия канона),
  /// дата подтверждения, названные причина и отказ, действия подтверждения
  /// и скрытия. Решает и проводит их оболочка (`app.dart`): здесь только
  /// вид, поэтому гейт 18+ не обойти одним флагом.
  final bool adultShown;
  final bool adultVisible;
  final String adultConfirmedAt;
  final String? adultProblem;
  final String adultNotice;

  /// Ответ на принятие правил первого запуска (W6): живёт строкой полосы, а
  /// не тостом, чтобы отказ/благодарность сервера читались и в тесте, и AT.
  final String legalNotice;

  final Future<void> Function()? onAdultConfirm;
  final Future<void> Function()? onAdultHide;

  @override
  State<OmnistashTabs> createState() => _OmnistashTabsState();
}

class _OmnistashTabsState extends State<OmnistashTabs>
    with SingleTickerProviderStateMixin {
  late final TabController _tabs;

  /// Снимок счётчиков окна - поле `stats` ответа poll (канон `renderStats`):
  /// бейдж очереди читает `queued`, счётчики шапки рисует библиотека тем же
  /// снимком. null - ещё не прочитан (§8).
  Map<String, Object?>? _stats;

  /// Причина непрочитанных счётчиков: текст сервера или транспорта.
  String _statsError = '';

  /// Тик счётчиков в полёте - медленный poll не наслаивается сам на себя
  /// (тот же `ticking` канона).
  bool _statsReading = false;
  int _statsSince = 0;
  Timer? _statsPoll;

  /// Вкладка площадки выбрана: панель взрослой площадки видна вместо
  /// TabBarView (канон `switchTab("platform")` прячет прочие панели).
  bool _adultOpen = false;

  /// Права ключа: вкладки площадок и их панель подписывают цели до запроса
  /// (§4). Тот же `/whoami`, что читает библиотека.
  Access? _access;

  /// Площадки из `platforms_list`: только реально пришедшие строки. null -
  /// ответ ещё не пришёл: вкладки не выдаются пустым списком (§8).
  List<PlatformInfo>? _platforms;
  String _platformsStamp = '';
  String? _platformsError;

  /// Запрос platforms_list действительно в полёте: непрочитанное называется,
  /// только пока ждём ответ. При отказе прав причину называет библиотека
  /// (первая вкладка) - текст не двоится.
  bool _platformsWaiting = false;

  /// Открытая панель площадки (id) - вместо TabBarView, как
  /// `switchTab("platform")` канона; пустая - основная панель.
  String _platformOpen = '';

  @override
  void initState() {
    super.initState();
    _tabs = TabController(length: kTabLabels.length, vsync: this);
    _loadAccessAndPlatforms();
    // Счётчики - отдельный тик: бейдж вкладки общий и обязан обновляться
    // независимо от того, какая панель видна (канон держит один poll на всё
    // окно; здесь у каждой панели свой - расхождение формы названо).
    _statsPoll = Timer.periodic(
        Duration(milliseconds: kPollIntervalMs), (_) => _pollStats());
  }

  @override
  void didUpdateWidget(OmnistashTabs oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.facade != oldWidget.facade) {
      // Новый фасад: счётчики прежнего сервера не имеют смысла, курсор
      // журнала тоже - шапка начинается с непрочитанного (§8).
      setState(() {
        _stats = null;
        _statsError = '';
        _statsSince = 0;
      });
      _pollStats();
    }
    if (!widget.adultVisible && _adultOpen) {
      // Вкладка закрылась (скрытие или снятый флаг) - окно возвращается на
      // Библиотеку, а не висит на закрытой панели (канон syncAdultTab,
      // app.js:287-295).
      _adultOpen = false;
      _tabs.index = 0;
    }
    if (widget.adultVisible != oldWidget.adultVisible) {
      // Взрослые площадки появляются/исчезают вместе с вкладкой 18+ (канон
      // фильтра renderPlatformTabs) - список перечитывается.
      _loadPlatforms();
    }
  }

  /// Права один раз: без read цели площадок не подписываются, отказ назван.
  Future<void> _loadAccessAndPlatforms() async {
    Access access;
    try {
      access = await widget.facade.access();
    } catch (error) {
      access = Access(refusal: 'права не прочитаны: $error');
    }
    if (!mounted) return;
    setState(() => _access = access);
    await _loadPlatforms();
  }

  /// Вкладки площадок - `platforms_list` (app/api/catalog.py). Ответ без поля
  /// или с отказом назван, а не показан пустым рядом; тот же список не
  /// перестраивает окно (дедуп канона platTabsJson, app.js:5983-5986).
  Future<void> _loadPlatforms() async {
    final Access? access = _access;
    if (access == null) return;
    if (!access.has(kPlatformReadScope)) {
      // Отказ прав (и непринятый ключ) уже называет библиотека: второй копии
      // текста в строке вкладок не нужно. Список не выдумывается пустым.
      if (_platformsWaiting && mounted) {
        setState(() => _platformsWaiting = false);
      }
      return;
    }
    if (mounted) setState(() => _platformsWaiting = true);
    List<PlatformInfo>? next;
    String? failure;
    try {
      final Map<String, Object?> res =
          await widget.facade.call(kPlatformsListTarget, null);
      final Object? error = res['error'];
      final Object? raw = res['platforms'];
      if (error is String && error.isNotEmpty) {
        failure = error;
      } else if (raw is! List) {
        failure = '${_L10n.platformTabsNoFieldPrefix} platforms';
      } else {
        next = <PlatformInfo>[];
        for (final Object? item in raw) {
          if (item is! Map) continue;
          final PlatformInfo? info =
              PlatformInfo.fromRow(Map<String, Object?>.from(item));
          if (info != null) next.add(info);
        }
      }
    } catch (error) {
      failure = '$error';
    }
    if (!mounted) return;
    final String stamp = next == null
        ? ''
        : next
            .map((PlatformInfo p) => '${p.id}:${p.label}:${p.count}:'
                '${p.hidden}:${p.adult}:${p.catalog}:${p.channels}')
            .join('|');
    if (failure == null && next != null && stamp == _platformsStamp &&
        _platformsError == null) {
      setState(() => _platformsWaiting = false);
      return;
    }
    setState(() {
      _platformsWaiting = false;
      if (failure != null) {
        _platformsError = failure;
        return;
      }
      _platforms = next;
      _platformsStamp = stamp;
      _platformsError = null;
    });
  }

  /// Клик по вкладке площадки - канон openPlatform/activateTab: взрослая
  /// площадка ведёт в гейт 18+ (её экран назван), обычная - в панель.
  void _openPlatform(PlatformInfo platform) {
    setState(() {
      if (platform.adult) {
        _adultOpen = true;
        _platformOpen = '';
      } else {
        _adultOpen = false;
        _platformOpen = platform.id;
      }
    });
  }

  static PlatformInfo? _platformById(List<PlatformInfo> list, String id) {
    for (final PlatformInfo platform in list) {
      if (platform.id == id) return platform;
    }
    return null;
  }

  /// Взрослая площадка из видимого списка: панель получает её для поиска,
  /// каталога и строк. null - ответ не назвал ни одной (панель честно скажет
  /// это, а не нарисует пустой список).
  static PlatformInfo? _adultPlatformOf(List<PlatformInfo> visible) {
    for (final PlatformInfo platform in visible) {
      if (platform.adult) return platform;
    }
    return null;
  }

  @override
  void dispose() {
    _statsPoll?.cancel();
    _tabs.dispose();
    super.dispose();
  }

  /// Тик счётчиков: тот же poll с курсором журнала (журнал читает библиотека,
  /// здесь курсор только чтобы сервер не отдавал записи заново). Ошибка
  /// называется текстом, отсутствие поля stats оставляет прежний снимок -
  /// прочитанное не превращается в пустое (§8).
  Future<void> _pollStats() async {
    if (_statsReading) return;
    _statsReading = true;
    try {
      final Map<String, Object?> res =
          await widget.facade.call('poll', <String, Object?>{'since': _statsSince});
      if (!mounted) return;
      final Object? cursor = res['log_cursor'];
      if (cursor is num) _statsSince = cursor.toInt();
      final Object? failure = res['error'];
      if (failure is String && failure.isNotEmpty) {
        setState(() => _statsError = failure);
        return;
      }
      final Object? stats = res['stats'];
      if (stats is Map) {
        final Map<String, Object?> snapshot = Map<String, Object?>.from(stats);
        if (!sameSnapshot(snapshot, _stats) || _statsError.isNotEmpty) {
          setState(() {
            _stats = snapshot;
            _statsError = '';
          });
        }
      }
    } catch (error) {
      if (mounted) setState(() => _statsError = '$error');
    } finally {
      _statsReading = false;
    }
  }

  /// Число строк в очереди для бейджа: поле `queued` снимка stats (канон
  /// `badge.textContent = stats.queued`); непрочитанное - 0, бейдж скрыт.
  int _queuedCount() {
    final Object? raw = _stats?['queued'];
    return raw is num ? raw.toInt() : 0;
  }

  /// Переход на вкладку настроек: заметки очереди ведут к карточкам
  /// ffmpeg/аккаунтов, которые живут там (канон открывает оверлей/вкладку).
  void _openSettings() => _goMainTab('Настройки');

  /// Возврат на основную вкладку из панели площадки: панель закрывается, и
  /// выбранной становится именно названная вкладка (M3: пока открыта
  /// площадка, основной ряд не держит ложного selected).
  void _goMainTab(String label) {
    setState(() {
      _adultOpen = false;
      _platformOpen = '';
      _tabs.index = kTabLabels.indexOf(label);
    });
  }

  /// Открыть панель взрослой площадки из её чипа: гейт уже решён оболочкой
  /// (adultVisible - дата И флаг), здесь только вид.
  void _openAdult() {
    setState(() {
      _adultOpen = true;
      _platformOpen = '';
    });
  }

  /// Подпись вкладки: у «Очереди» рядом бейдж с числом строк в очереди
  /// (канон `#queue-badge`, renderStats app.js:1227-1229), при нуле его нет.
  Widget _tabContent(BuildContext context, String label) {
    final String text = tabLabel(context, label);
    final int queued = _queuedCount();
    if (label != 'Очередь' || queued <= 0) return Text(text);
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Text(text),
        SizedBox(width: kMetrics.s1),
        _queueBadge(context, queued),
      ],
    );
  }

  /// Бейдж очереди: акцентная пилюля с числом - `.badge` канона
  /// (app.css:594-601: фон accent, подпись on-accent, радиус полный).
  Widget _queueBadge(BuildContext context, int queued) {
    final ThemeData theme = Theme.of(context);
    final String themeId = themeIdOf(context);
    return Container(
      key: const ValueKey<String>(kQueueBadgeKey),
      padding: EdgeInsets.symmetric(horizontal: kMetrics.s1),
      decoration: BoxDecoration(
        color: roleColor(themeId, 'accent'),
        borderRadius: BorderRadius.circular(kMetrics.rFull),
      ),
      child: Text('$queued',
          style: theme.textTheme.labelSmall?.copyWith(
              fontSize: kMetrics.fsCap,
              fontWeight: FontWeight.w700,
              color: roleColor(themeId, 'on-accent'))),
    );
  }

  /// Основной ряд вкладок окна (M3).
  ///
  /// Обычно - прежний TabBar четырёх вкладок. Пока открыта панель площадки,
  /// TabBar не рисуется: он всегда держит выбранный индекс, и «Библиотека»
  /// выглядела бы активной, хотя показана площадка, - ложный selected
  /// («где я»). Ряд остаётся целями возврата, но без выбора: те же подписи
  /// тем же [Tab].
  Widget _mainTabsRow(BuildContext context, {required bool platformOpen}) {
    if (!platformOpen) {
      return TabBar(
        controller: _tabs,
        // Один ряд канона (tablist) не переносится: ряд прокручивается.
        isScrollable: true,
        tabAlignment: TabAlignment.start,
        tabs: <Widget>[
          for (final String label in kTabLabels)
            Tab(child: _tabContent(context, label)),
        ],
      );
    }
    final ThemeData theme = Theme.of(context);
    // Тот же вид подписей, что у TabBar (высота Tab и стиль текста), но без
    // индикатора и цвета выбора: ряд - цели возврата, а не выбранный таб.
    final TextStyle style = (theme.textTheme.titleSmall ?? const TextStyle())
        .copyWith(color: theme.colorScheme.onSurfaceVariant);
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(
        children: <Widget>[
          for (final String label in kTabLabels)
            InkWell(
              key: ValueKey<String>('main:$label'),
              onTap: () => _goMainTab(label),
              child: DefaultTextStyle(
                style: style,
                child: Padding(
                  padding: EdgeInsets.symmetric(horizontal: kMetrics.s4),
                  child: Tab(child: _tabContent(context, label)),
                ),
              ),
            ),
        ],
      ),
    );
  }

  /// Второй ряд окна - площадки (M3): отдельный ряд под основными вкладками.
  ///
  /// Непрочитанное и отказ называются здесь же, а не выдаются пустым рядом
  /// (§8): ошибка - текстом, ожидание - только пока показать ещё нечего.
  /// Взрослая площадка живёт в этом же ряду чипом с «18+» и подсказкой;
  /// отдельной кнопки справа нет (M3), но гейт не ослаблен: чип существует
  /// только при adultVisible (дата И флаг), а панель открывает тот же гейт
  /// оболочки.
  Widget _platformTabsRow(BuildContext context, List<PlatformInfo> visible) {
    final ThemeData theme = Theme.of(context);
    final List<Widget> rows = <Widget>[];
    if (_platformsError != null) {
      rows.add(Padding(
        padding: EdgeInsets.symmetric(horizontal: kMetrics.s4),
        child: Text(_platformsError!,
            style: theme.textTheme.bodySmall
                ?.copyWith(color: theme.colorScheme.error)),
      ));
    }
    if (visible.isNotEmpty || widget.adultVisible) {
      rows.add(Padding(
        padding: EdgeInsets.symmetric(horizontal: kMetrics.s4),
        child: PlatformTabsBar(
          platforms: visible,
          activeId: _adultOpen ? '' : _platformOpen,
          onOpen: _openPlatform,
          adultLabel:
              _L10n.adultSite,
          adultSuffix: kAdultTabSuffix,
          adultVisible: widget.adultVisible,
          adultActive: _adultOpen,
          adultTooltip:
              _L10n.adultTabNote,
          onAdult: _openAdult,
        ),
      ));
    } else if (_platformsError == null && _platformsWaiting) {
      rows.add(Padding(
        padding: EdgeInsets.symmetric(horizontal: kMetrics.s4),
        child: Text(_L10n.platformTabsPlatformsPending, style: theme.textTheme.bodySmall),
      ));
    }
    if (rows.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: rows,
    );
  }

  /// Крошки «Библиотека / <площадка>» над контентом: где я, когда открыта
  /// панель площадки (M3). Подпись площадки - та же, что у её чипа; взрослая
  /// названа нейтрально, без имени и доменов.
  Widget _breadcrumbs(BuildContext context, String label) {
    final ThemeData theme = Theme.of(context);
    return Padding(
      padding: EdgeInsets.symmetric(
          horizontal: kMetrics.s4, vertical: kMetrics.s1),
      child: Align(
        alignment: Alignment.centerLeft,
        child: Text(
          '${tabLabel(context, 'Библиотека')} / $label',
          style: theme.textTheme.bodySmall,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    // Причина скрытой вкладки и отказы называются полосой гейта, а не молча.
    // Полоса живёт только когда человек действительно просил вкладку (флаг):
    // иначе отказ прав читает уже библиотека, и текст не двоится.
    final bool gate = widget.adultShown &&
        (widget.adultProblem != null ||
            widget.adultNotice.isNotEmpty ||
            widget.adultConfirmedAt.isEmpty);
    final String gateText = widget.adultProblem ??
        (widget.adultNotice.isNotEmpty
            ? widget.adultNotice
            : _L10n.toastAdultHidden);
    final panels = <Widget>[
      for (final label in kTabLabels)
        switch (label) {
          'Библиотека' => LibraryHome(
            facade: widget.facade,
            settings: widget.settings,
            opener: widget.opener,
            media: widget.media,
            engineFactory: widget.engineFactory,
            onOpenQueue: () => setState(() {
              _adultOpen = false;
              _platformOpen = '';
              _tabs.index = kTabLabels.indexOf('Очередь');
            }),
          ),
          'Очередь' => QueueHome(
            facade: widget.facade,
            onOpenFfmpeg: _openSettings,
            onOpenAccounts: _openSettings,
            // Пустая очередь ведёт в библиотеку - откуда берутся строки (M4).
            onOpenLibrary: () => _goMainTab('Библиотека'),
          ),
          'Синхронизация' => SyncHome(facade: widget.facade),
          'Настройки' => SettingsHome(
            facade: widget.facade,
            settings: widget.settings,
            version: widget.version,
            opener: widget.opener,
            onReload: widget.onReload,
          ),
          _ => StubPanel(label: label, text: kTabStubs[label]!),
        },
    ];
    // Вкладки площадок фильтруются каноном renderPlatformTabs: контент,
    // не скрыта человеком, взрослая - только при 18+ и флаге.
    final List<PlatformInfo> visible = visiblePlatforms(
        _platforms ?? const <PlatformInfo>[],
        adultVisible: widget.adultVisible);
    final PlatformInfo? openPlatform =
        _platformById(visible, _platformOpen);
    final String adultLabel =
        _L10n.adultSite;
    // Что названо открытым: панель взрослой или площадка. Эффективное
    // состояние - по факту показа, а не по stale id: площадка, исчезнувшая
    // из ответа, не держит основной ряд без выбора.
    final bool platformOpen =
        (_adultOpen && widget.adultVisible) || openPlatform != null;
    final String? openLabel = _adultOpen && widget.adultVisible
        ? adultLabel
        : openPlatform?.label;
    return Scaffold(
      backgroundColor: theme.colorScheme.surfaceContainerLowest,
      body: Column(
        children: <Widget>[
          if (widget.legalNotice.isNotEmpty)
            Padding(
              padding: EdgeInsets.symmetric(
                  horizontal: kMetrics.s4, vertical: kMetrics.s2),
              child: Semantics(
                // Живой регион: ответ на правила читается без фокуса
                // (тот же приём, что _noticeLine в queue_view: подпись
                // снаружи, текст исключён из семантики - иначе AT читал бы
                // его дважды).
                liveRegion: true,
                container: true,
                label: widget.legalNotice,
                child: Semantics(
                  excludeSemantics: true,
                  child: Text(widget.legalNotice,
                      style: theme.textTheme.bodySmall),
                ),
              ),
            ),
          if (gate)
            Padding(
              padding: EdgeInsets.symmetric(
                  horizontal: kMetrics.s4, vertical: kMetrics.s2),
              child: Semantics(
                liveRegion: true,
                child: Row(
                  children: <Widget>[
                    Expanded(
                      child: Text(gateText,
                          style: theme.textTheme.bodySmall),
                    ),
                    if (widget.adultShown && widget.adultConfirmedAt.isEmpty)
                      TextButton(
                        onPressed: widget.onAdultConfirm,
                        child: Text(_L10n.tabsConfirmLabel),
                      ),
                  ],
                ),
              ),
            ),
          // M3: один язык вкладок - основные четыре одним рядом, площадки
          // вторым рядом чипсами под ним (канон держит их в одной строке
          // tablist, ui_src/index.html:50; расхождение раскладки названо в
          // шапке файла). Панель площадки открыта - основной ряд не выбирает.
          _mainTabsRow(context, platformOpen: platformOpen),
          _platformTabsRow(context, visible),
          if (openLabel != null) _breadcrumbs(context, openLabel),
          Expanded(
            child: _adultOpen && widget.adultVisible
                ? AdultSitePanel(
                    facade: widget.facade,
                    platform: _adultPlatformOf(visible),
                    label: adultLabel,
                    note: _L10n.adultTabNote,
                    confirmedAt: widget.adultConfirmedAt,
                    hideLabel: _L10n.tabsHideLabel,
                    problem: widget.adultProblem,
                    onHide: widget.onAdultHide,
                    opener: widget.opener,
                  )
                : openPlatform != null
                    ? PlatformPanel(
                        key: ValueKey<String>(
                            'platform:${openPlatform.id}'),
                        facade: widget.facade,
                        platform: openPlatform,
                        opener: widget.opener,
                      )
                    : TabBarView(controller: _tabs, children: panels),
          ),
        ],
      ),
    );
  }
}

/// Панель unbuilt экрана: текст называет причину и волну, а не молчит.
/// Живым регионом не помечается: содержимое панели не меняется само.
class StubPanel extends StatelessWidget {
  const StubPanel({super.key, required this.label, required this.text});

  final String label;
  final String text;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return SingleChildScrollView(
      child: Padding(
        padding: EdgeInsets.all(kMetrics.s5),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(label, style: theme.textTheme.headlineSmall),
            SizedBox(height: kMetrics.s4),
            Text(text, style: theme.textTheme.bodyMedium),
            SizedBox(height: kMetrics.s3),
            Text('данные этого экрана не показаны: экран не построен',
                style: theme.textTheme.bodySmall),
          ],
        ),
      ),
    );
  }
}
