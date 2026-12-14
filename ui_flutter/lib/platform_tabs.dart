/// Вкладки площадок и панель площадки (W6, Ш1.7).
///
/// Канон - `ui_src/app.js:5884-6100` (`openPlatform`, `renderPlatformTabs`,
/// `phLoad`/`phRender`/`phTagsRender`/`phTags`) и `ui_src/index.html:364-458`
/// (панель `panel-platform`, сегмент «Библиотека/Каталог», поиск, сортировка,
/// чипсы тегов, таблица строк). Источник вкладок - `platforms_list`
/// (app/api/catalog.py): реестр площадок с count/hidden/adult/catalog/
/// channels; источник библиотеки площадки - `list_videos` с аргументами
/// `platform`/`query`/`tag`/`order`/`offset`/`limit` (app/repo.py); чипсы
/// тегов - `tags_popular {platform, limit}`.
///
/// Показываются только реально пришедшие площадки с контентом - тот же
/// фильтр канона `p.count > 0 && !p.hidden && (!p.adult || adultVisible)`
/// (взрослая - только при подтверждённом 18+ И флаге вкладки). Список без
/// ответа или без поля `platforms` назван непрочитанным, а не пустым (§8).
///
/// Права подписываются до запроса (§4): чтение - read, добавление источника
/// (`add_start`) - queue (app/http/scopes.py); отказ сервера показывается
/// его текстом (§8), клиент причин не выдумывает.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'access.dart';
import 'add_flow.dart';
import 'api_client.dart';
import 'catalog_view.dart';
import 'library_view.dart'
    show kFiltersCollapseGlyph, kFiltersExpandGlyph;
import 'player.dart';
import 'theme.dart';
import 'i18n.dart';
import 'video_card.dart'
    show humanDurationOf, shortDateOf, activeStorages, defaultStorageId;

// -- права и цели (app/http/scopes.py) ---------------------------------------

const String kPlatformReadScope = 'read';
const String kPlatformAddScope = 'queue';

const String kPlatformsListTarget = 'platforms_list';
const String kPlatformListTarget = 'list_videos';
const String kPlatformTagsTarget = 'tags_popular';
const String kPlatformAddTarget = 'add_start';
const String kPlatformStoragesTarget = 'storages_list';

/// Цели чтения панели площадки - все под read (SCOPE_OF).
const List<String> kPlatformReadTargets = <String>[
  kPlatformsListTarget,
  kPlatformListTarget,
  kPlatformTagsTarget,
  kPlatformStoragesTarget,
];

// -- числа канона (сверяет tools/check_flutter_mirror.py) ---------------------

/// Страница строк площадки - `limit: 100` phLoad (ui_src/app.js:6049).
const int kPlatformPageLimit = 100;

/// Лимит чипсов тегов - `{limit: 40}` phTags (ui_src/app.js:6095).
const int kPlatformTagsLimit = 40;

/// Задержка поиска - `setTimeout(..., 300)` bindPh (ui_src/app.js:6892-6895).
const int kPlatformSearchDebounceMs = 300;

// -- подписи канона ----------------------------------------------------------

const String kPlatformViewLibrary = 'Библиотека';
const String kPlatformViewCatalog = 'Каталог';
const String kPlatformViewTitle = 'Режим просмотра площадки';

const String kPlatformAdd = '+ Добавить';
const String kPlatformAddTip =
    'Добавить видео/канал/плейлист этой площадки';

/// Сортировка библиотеки площадки - `ph-sort` index.html:391-397.
const List<String> kPlatformSorts = <String>[
  'date:desc', 'date:asc', 'views:desc', 'title:asc', 'tag:asc',
];
const Map<String, String> kPlatformSortLabels = <String, String>{
  'date:desc': 'по дате (новые)',
  'date:asc': 'по дате (старые)',
  'views:desc': 'по просмотрам',
  'title:asc': 'по названию',
  'tag:asc': 'по тегу (алфавит)',
};

/// Пустая библиотека площадки - текст канона phRender (app.js:6076-6077).
const String kPlatformEmpty =
    'Пока пусто: добавьте видео/канал/плейлист ссылкой кнопкой «+ Добавить» '
    '— они появятся здесь.';

/// Непрочитанное названо источником, а не пустотой (§8).
const String kPlatformsPending =
    'площадки не прочитаны - жду ответ platforms_list';
const String kPlatformRowsPending =
    'список не прочитан - ответ без поля rows/total (list_videos)';
const String kPlatformTagsPending =
    'теги площадки не прочитаны - жду ответ tags_popular';
const String kPlatformNoFieldPrefix = 'ответ сервера без поля ';
const String kPlatformRightsPending = 'права не прочитаны - жду ответ /whoami';

const String kPlatformCountPrefix = 'найдено: ';
const String kPlatformTotalPending = 'счётчик не прочитан';
const String kPlatformLoading = 'загружаю строки площадки…';
const String kPlatformMore = 'Показать ещё';
const String kPlatformDash = '—';
const String kPlatformDot = ' · ';
const String kPlatformTagsAll = 'все';
const String kPlatformTagsTitle = 'Фильтр по тегам';
const String kPlatformSortTitle = 'Сортировка';
const String kPlatformSearchPrefix = 'Поиск на ';
const String kPlatformSearchSuffix = '…';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get platformTabsSearchPrefix => AppI18n.text((l10n) => l10n.uiPlatformTabsSearchPrefix, kPlatformSearchPrefix);
  static String get platformTabsNoFieldPrefix => AppI18n.text((l10n) => l10n.uiPlatformTabsNoFieldPrefix, kPlatformNoFieldPrefix);
  static String get platformTabsTagsTitle => AppI18n.text((l10n) => l10n.uiPlatformTabsTagsTitle, kPlatformTagsTitle);
  static String get platformTabsCountPrefix => AppI18n.text((l10n) => l10n.uiPlatformTabsCountPrefix, kPlatformCountPrefix);
  static String get tabLibrary => AppI18n.text((l10n) => l10n.tabLibrary, kPlatformViewLibrary);
  static String get platformTabsViewCatalog => AppI18n.text((l10n) => l10n.uiPlatformTabsViewCatalog, kPlatformViewCatalog);
  static String get platformTabsViewTitle => AppI18n.text((l10n) => l10n.uiPlatformTabsViewTitle, kPlatformViewTitle);
  static String get platformTabsAdd => AppI18n.text((l10n) => l10n.uiPlatformTabsAdd, kPlatformAdd);
  static String get platformTabsAddTip => AppI18n.text((l10n) => l10n.uiPlatformTabsAddTip, kPlatformAddTip);
  static String get platformTabsEmpty => AppI18n.text((l10n) => l10n.uiPlatformTabsEmpty, kPlatformEmpty);
  static String get platformTabsRowsPending => AppI18n.text((l10n) => l10n.uiPlatformTabsRowsPending, kPlatformRowsPending);
  static String get platformTabsTagsPending => AppI18n.text((l10n) => l10n.uiPlatformTabsTagsPending, kPlatformTagsPending);
  static String get platformTabsRightsPending => AppI18n.text((l10n) => l10n.uiPlatformTabsRightsPending, kPlatformRightsPending);
  static String get platformTabsTotalPending => AppI18n.text((l10n) => l10n.uiPlatformTabsTotalPending, kPlatformTotalPending);
  static String get platformTabsLoading => AppI18n.text((l10n) => l10n.uiPlatformTabsLoading, kPlatformLoading);
  static String get platformTabsMore => AppI18n.text((l10n) => l10n.uiPlatformTabsMore, kPlatformMore);
  static String get platformTabsTagsAll => AppI18n.text((l10n) => l10n.uiPlatformTabsTagsAll, kPlatformTagsAll);
  static String get platformTabsSortTitle => AppI18n.text((l10n) => l10n.uiPlatformTabsSortTitle, kPlatformSortTitle);
}

/// Подсказка поиска - канон openPlatform (app.js:5894-5896): имя площадки
/// подставляется до показа панели.
String platformSearchHint(String label) =>
    '${_L10n.platformTabsSearchPrefix}$label$kPlatformSearchSuffix';

/// Строка площадки из `platforms_list` (app/api/catalog.py: id/label/adult/
/// count/hidden/catalog/channels).
class PlatformInfo {
  const PlatformInfo({
    required this.id,
    required this.label,
    this.adult = false,
    this.count = 0,
    this.hidden = false,
    this.catalog = false,
    this.channels = false,
  });

  final String id;
  final String label;
  final bool adult;
  final int count;
  final bool hidden;
  final bool catalog;
  final bool channels;

  /// Строка ответа -> площадка; без id строка пропускается (её не назвать).
  static PlatformInfo? fromRow(Map<String, Object?> row) {
    final Object? id = row['id'];
    if (id is! String || id.isEmpty) return null;
    final Object? label = row['label'];
    final Object? count = row['count'];
    return PlatformInfo(
      id: id,
      label: label is String && label.isNotEmpty ? label : id,
      adult: row['adult'] == true,
      count: count is num ? count.toInt() : 0,
      hidden: row['hidden'] == true,
      catalog: row['catalog'] == true,
      channels: row['channels'] == true,
    );
  }
}

/// Фильтр канона renderPlatformTabs (app.js:5979-5982): только площадки с
/// контентом, не скрытые человеком, взрослые - только при 18+ и флаге.
List<PlatformInfo> visiblePlatforms(List<PlatformInfo> all,
    {required bool adultVisible}) {
  return <PlatformInfo>[
    for (final PlatformInfo p in all)
      if (p.count > 0 && !p.hidden && (!p.adult || adultVisible)) p,
  ];
}

/// Второй ряд окна: площадки чипсами под основным рядом вкладок (M3).
///
/// Состав и порядок - канон `renderPlatformTabs` (ui_src/app.js:5979-6016):
/// площадки с контентом, не скрытые, взрослая - только при 18+ и флаге
/// (фильтр `visiblePlatforms` выше). Ряд отдельный, а не TextButton в строке
/// основной панели: один визуальный язык вкладок (M3, аудит UX). Взрослая
/// площадка подписана нейтрально (`adultLabel` + ` 18+`) и несёт подсказку
/// [adultTooltip]; отдельной дублирующей кнопки справа нет - вход в её панель
/// один. Если взрослая не пришла в `platforms_list`, её чип всё равно стоит
/// при [adultVisible]: иначе подтверждённый человек потерял бы панель. Гейт
/// 18+ решает не этот ряд, а tabs.dart: чип существует только при дате
/// подтверждения И флаге показа, а открывает панель тот же гейт оболочки.
class PlatformTabsBar extends StatelessWidget {
  const PlatformTabsBar({
    super.key,
    required this.platforms,
    required this.activeId,
    required this.onOpen,
    required this.adultLabel,
    required this.adultSuffix,
    required this.adultVisible,
    required this.adultActive,
    required this.adultTooltip,
    required this.onAdult,
  });

  /// Видимые площадки (уже отфильтрованные `visiblePlatforms`), в порядке
  /// ответа `platforms_list`.
  final List<PlatformInfo> platforms;

  /// Открытая площадка: её чип назван выбранным. Пусто при открытой
  /// взрослой - её выбор несёт [adultActive].
  final String activeId;

  final ValueChanged<PlatformInfo> onOpen;

  /// Нейтральная подпись взрослой площадки (словарь `adult.site`): ни
  /// имени, ни доменов.
  final String adultLabel;

  /// Пометка возраста - канон `esc(name + " 18+")` (app.js:6016).
  final String adultSuffix;

  /// Гейт 18+ пройден (дата подтверждения И флаг показа): чип взрослой
  /// существует только тогда - один флаг его не открывает.
  final bool adultVisible;

  /// Открыта панель взрослой площадки.
  final bool adultActive;

  /// Подсказка чипа взрослой - словарь `adult.tab_note` (канон `title`).
  final String adultTooltip;

  /// Открыть панель взрослой, когда её нет в списке площадок.
  final VoidCallback onAdult;

  @override
  Widget build(BuildContext context) {
    final bool hasAdult = platforms.any((PlatformInfo p) => p.adult);
    if (platforms.isEmpty && !adultVisible) return const SizedBox.shrink();
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(
        children: <Widget>[
          for (final PlatformInfo platform in platforms)
            Padding(
              padding: EdgeInsets.only(right: kMetrics.s2),
              child: _chip(
                key: ValueKey<String>('pf:${platform.id}'),
                label: platform.adult
                    ? '$adultLabel$adultSuffix'
                    : platform.label,
                selected:
                    platform.adult ? adultActive : platform.id == activeId,
                tooltip: platform.adult ? adultTooltip : '',
                onPressed: () => onOpen(platform),
              ),
            ),
          if (adultVisible && !hasAdult)
            _chip(
              key: const ValueKey<String>('pf:adult'),
              label: '$adultLabel$adultSuffix',
              selected: adultActive,
              tooltip: adultTooltip,
              onPressed: onAdult,
            ),
        ],
      ),
    );
  }

  /// Чип вкладки: выбор читается по `selected` (эквивалент aria-selected
  /// таба), подсказка - только у взрослой (канон `title`). Галочку выбора не
  /// рисуем: это вкладка, а не фильтр.
  Widget _chip({
    required Key key,
    required String label,
    required bool selected,
    required String tooltip,
    required VoidCallback onPressed,
  }) {
    final Widget chip = ChoiceChip(
      key: key,
      label: Text(label),
      selected: selected,
      showCheckmark: false,
      // Ряд вторичный: компактная плотность держит высоту окна под главным
      // рядом вкладок (малое окно + крупный текст не отнимается у панели).
      visualDensity: VisualDensity.compact,
      materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
      onSelected: (_) => onPressed(),
    );
    return tooltip.isEmpty ? chip : Tooltip(message: tooltip, child: chip);
  }
}

/// Панель одной площадки: сегмент «Библиотека/Каталог», поиск, сортировка,
/// чипсы тегов (и каналов - в каталоге), пагинация и прогресс.
class PlatformPanel extends StatefulWidget {
  const PlatformPanel({
    super.key,
    required this.facade,
    required this.platform,
    this.opener,
  });

  final Facade facade;
  final PlatformInfo platform;
  final UrlOpener? opener;

  @override
  State<PlatformPanel> createState() => _PlatformPanelState();
}

class _PlatformPanelState extends State<PlatformPanel> {
  Access? _access;
  final TextEditingController _search = TextEditingController();
  Timer? _debounce;

  String _view = 'library';
  bool _catalogVisited = false;
  String _query = '';
  String _tag = '';
  String _sort = 'date:desc';

  List<Map<String, Object?>>? _rows;
  int? _total;
  String _listError = '';
  bool _loading = false;

  List<Map<String, Object?>>? _tags;
  String _tagsError = '';

  /// Секция чипсов тегов свёрнута/раскрыта (M4): по умолчанию свёрнута,
  /// чтобы ряд чипсов не отнимал окно у списка; выбранный тег держит её
  /// раскрытой - активный фильтр не прячется.
  bool _tagsOpen = false;

  List<Map<String, Object?>> _storages = const <Map<String, Object?>>[];
  String _storageId = '';
  String _storagesError = '';

  String _notice = '';

  @override
  void initState() {
    super.initState();
    _boot();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _search.dispose();
    super.dispose();
  }

  Future<void> _boot() async {
    Access access;
    try {
      access = await widget.facade.access();
    } catch (error) {
      access = Access(refusal: 'права не прочитаны: $error');
    }
    if (!mounted) return;
    setState(() => _access = access);
    final String? denial = _denial(kPlatformReadScope);
    if (denial != null) {
      setState(() {
        _listError = denial;
        // Списки того же права не называются «жду ответ»: запроса не будет.
        _tagsError = denial;
        _storagesError = denial;
      });
      return;
    }
    await _loadStorages();
    if (!mounted) return;
    await _loadTags();
    if (!mounted) return;
    await _loadFirst();
  }

  String? _denial(String scope) {
    final Access? access = _access;
    if (access == null) return _L10n.platformTabsRightsPending;
    return access.has(scope) ? null : access.denial(scope);
  }

  Future<void> _loadStorages() async {
    try {
      final Map<String, Object?> res =
          await widget.facade.call(kPlatformStoragesTarget, null);
      if (!mounted) return;
      final Object? error = res['error'];
      if (error is String && error.isNotEmpty) {
        setState(() => _storagesError = error);
        return;
      }
      if (res['storages'] is! List) {
        setState(() => _storagesError = '${_L10n.platformTabsNoFieldPrefix} storages');
        return;
      }
      final List<Map<String, Object?>> active = activeStorages(res);
      setState(() {
        _storages = active;
        _storageId = defaultStorageId(res, active);
        _storagesError = '';
      });
    } catch (error) {
      if (mounted) setState(() => _storagesError = '$error');
    }
  }

  /// Теги площадки: та же цель `tags_popular`, что у полосы библиотеки, с
  /// `platform` и канонным лимитом 40; отказ и отсутствие поля названы.
  Future<void> _loadTags() async {
    final String? denial = _denial(kPlatformReadScope);
    if (denial != null) {
      if (mounted) setState(() => _tagsError = denial);
      return;
    }
    try {
      final Map<String, Object?> res = await widget.facade.call(
          kPlatformTagsTarget,
          <String, Object?>{
            'platform': widget.platform.id,
            'limit': kPlatformTagsLimit,
          });
      if (!mounted) return;
      final Object? error = res['error'];
      if (error is String && error.isNotEmpty) {
        setState(() => _tagsError = error);
        return;
      }
      final Object? raw = res['tags'];
      if (raw is! List) {
        setState(() => _tagsError = '${_L10n.platformTabsNoFieldPrefix} tags');
        return;
      }
      setState(() {
        _tags = <Map<String, Object?>>[
          for (final Object? item in raw)
            if (item is Map) Map<String, Object?>.from(item),
        ];
        _tagsError = '';
      });
    } catch (error) {
      if (mounted) setState(() => _tagsError = '$error');
    }
  }

  /// Первая страница - канон phLoad(reset) (app.js:6040-6055): строки
  /// сбрасываются, счётчик приходит ответом (не выдумывается нулём).
  Future<void> _loadFirst() async {
    final String? denial = _denial(kPlatformReadScope);
    if (denial != null) {
      if (mounted) setState(() => _listError = denial);
      return;
    }
    setState(() {
      _rows = const <Map<String, Object?>>[];
      _total = null;
      _loading = true;
      _listError = '';
    });
    await _request(0, reset: true);
  }

  /// Догрузка - канон ph-more (app.js:6901-6904): offset = уже показанные
  /// строки, а не номер страницы; ответ сервера дописывается.
  Future<void> _loadMore() async {
    final List<Map<String, Object?>> rows = _rows ?? const <Map<String, Object?>>[];
    final String? denial = _denial(kPlatformReadScope);
    if (denial != null) {
      if (mounted) setState(() => _notice = denial);
      return;
    }
    setState(() => _loading = true);
    await _request(rows.length, reset: false);
  }

  Future<void> _request(int offset, {required bool reset}) async {
    final List<String> parts = _sort.split(':');
    try {
      final Map<String, Object?> res =
          await widget.facade.call(kPlatformListTarget, <String, Object?>{
        'platform': widget.platform.id,
        'query': _query,
        'tag': _tag,
        'order': <String, Object?>{
          'col': parts.first,
          'dir': parts.length > 1 ? parts[1] : 'desc',
        },
        'offset': offset,
        'limit': kPlatformPageLimit,
      });
      if (!mounted) return;
      final Object? error = res['error'];
      if (error is String && error.isNotEmpty) {
        setState(() {
          _loading = false;
          _listError = error;
        });
        return;
      }
      final Object? raw = res['rows'];
      final Object? total = res['total'];
      setState(() {
        _loading = false;
        _listError = '';
        if (raw is List) {
          final List<Map<String, Object?>> page = <Map<String, Object?>>[
            for (final Object? item in raw)
              if (item is Map) Map<String, Object?>.from(item),
          ];
          _rows = reset
              ? page
              : <Map<String, Object?>>[...?_rows, ...page];
        }
        if (total is num) _total = total.toInt();
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _listError = '$error';
      });
    }
  }

  void _searchChanged(String raw) {
    _debounce?.cancel();
    _debounce = Timer(
        Duration(milliseconds: kPlatformSearchDebounceMs), () {
      _query = raw.trim();
      _loadFirst();
    });
  }

  void _pickTag(String slug) {
    _tag = slug;
    _loadFirst();
  }

  void _setSort(String? value) {
    if (value == null) return;
    setState(() => _sort = value);
    _loadFirst();
  }

  /// «+ Добавить» - та же воронка, что у библиотеки: диалог источника под
  /// подписанными правами, хранилища прочитаны заранее (пустой список из
  /// молчания не выдаётся - отказ хранилищ назван).
  Future<void> _openAdd() async {
    final String? denial = _denial(kPlatformAddScope);
    if (denial != null) {
      setState(() => _notice = denial);
      return;
    }
    if (_storagesError.isNotEmpty) {
      setState(() => _notice = _storagesError);
      return;
    }
    final bool? added = await showAddSourceDialog(
      context,
      facade: widget.facade,
      access: _access ?? Access(refusal: _L10n.platformTabsRightsPending),
      opener: widget.opener,
      storages: _storages,
      storageId: _storageId,
    );
    if (!mounted || added != true) return;
    await _loadFirst();
    await _loadTags();
  }

  Widget _muted(BuildContext context, String text) {
    final ThemeData theme = Theme.of(context);
    return Text(text,
        style: theme.textTheme.bodySmall
            ?.copyWith(color: theme.colorScheme.onSurfaceVariant));
  }

  Widget _errorText(BuildContext context, String text) {
    final ThemeData theme = Theme.of(context);
    return Text(text,
        style: theme.textTheme.bodySmall
            ?.copyWith(color: theme.colorScheme.error));
  }

  Widget _tagChips(BuildContext context) {
    final List<Map<String, Object?>>? tags = _tags;
    if (tags == null) {
      return Padding(
        padding: EdgeInsets.symmetric(horizontal: kMetrics.s2),
        child: _tagsError.isNotEmpty
            ? _errorText(context, _tagsError)
            : _muted(context, _L10n.platformTabsTagsPending),
      );
    }
    return Padding(
      padding: EdgeInsets.symmetric(horizontal: kMetrics.s2),
      child: Wrap(
        spacing: kMetrics.s2,
        runSpacing: kMetrics.s2,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: <Widget>[
          Semantics(
            label: _L10n.platformTabsTagsTitle,
            child: ChoiceChip(
              label: Text(_L10n.platformTabsTagsAll),
              selected: _tag.isEmpty,
              onSelected: (_) => _pickTag(''),
            ),
          ),
          for (final Map<String, Object?> tag in tags)
            ChoiceChip(
              label: Text('${tag['name'] ?? tag['slug'] ?? ''}'
                  '${tag['n'] is num ? ' (${(tag['n'] as num).toInt()})' : ''}'),
              selected: _tag == '${tag['slug'] ?? ''}',
              onSelected: (_) => _pickTag('${tag['slug'] ?? ''}'),
            ),
        ],
      ),
    );
  }

  /// Сворачиваемая секция чипсов тегов (M4): заголовок-кнопка с бейджем
  /// (число чипсов), чипсы - под ним. Пока список не прочитан (или отказ),
  /// секции нет - строка состояния видна всегда, свёрнутая секция спрятала бы
  /// причину.
  Widget _tagSection(BuildContext context) {
    final List<Map<String, Object?>>? tags = _tags;
    if (tags == null) return _tagChips(context);
    final bool open = _tagsOpen || _tag.isNotEmpty;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Padding(
          padding: EdgeInsets.symmetric(horizontal: kMetrics.s2),
          child: TextButton(
            key: const ValueKey<String>('platform-tags-toggle'),
            onPressed: () => setState(() => _tagsOpen = !_tagsOpen),
            child: Text('${_L10n.platformTabsTagsTitle} (${tags.length}) '
                '${open ? kFiltersCollapseGlyph : kFiltersExpandGlyph}'),
          ),
        ),
        if (open) _tagChips(context),
      ],
    );
  }

  Widget _libraryRows(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final List<Map<String, Object?>> rows =
        _rows ?? <Map<String, Object?>>[];
    final int? total = _total;
    final String count = total == null
        ? (rows.isEmpty ? '' : _L10n.platformTabsTotalPending)
        : '${_L10n.platformTabsCountPrefix}$total';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Padding(
          padding: EdgeInsets.symmetric(
              horizontal: kMetrics.s2, vertical: kMetrics.s1),
          child: Text(
            _listError.isNotEmpty
                ? _listError
                : _loading && rows.isEmpty
                    ? _L10n.platformTabsLoading
                    : count,
            style: _listError.isNotEmpty
                ? theme.textTheme.bodySmall
                    ?.copyWith(color: theme.colorScheme.error)
                : theme.textTheme.bodySmall,
          ),
        ),
        if (rows.isNotEmpty)
          Expanded(
            child: ListView.builder(
              itemCount: rows.length,
              itemBuilder: (BuildContext context, int index) {
                final Map<String, Object?> row = rows[index];
                final String title =
                    '${row['title'] ?? row['key'] ?? row['id'] ?? ''}';
                final String channel =
                    '${row['channel'] ?? ''}'.isEmpty ? kPlatformDash : '${row['channel']}';
                final String duration = row['duration_s'] == null
                    ? kPlatformDash
                    : humanDurationOf(row['duration_s']);
                final String date = shortDateOf(row['uploaded_at']);
                final String views =
                    row['view_count'] == null ? kPlatformDash : '${row['view_count']}';
                return ListTile(
                  dense: true,
                  title: Text(title),
                  subtitle: Text(
                      '$channel$kPlatformDot$duration$kPlatformDot$date'
                      '$kPlatformDot$views'),
                );
              },
            ),
          )
        else
          Padding(
            padding: EdgeInsets.all(kMetrics.s3),
            child: _listError.isNotEmpty
                ? _errorText(context, _listError)
                : _loading
                    ? _muted(context, _L10n.platformTabsLoading)
                    : _total == null
                        ? _muted(context, _L10n.platformTabsRowsPending)
                        : _muted(context, _L10n.platformTabsEmpty),
          ),
        if (rows.isNotEmpty && (total == null || rows.length < total))
          Padding(
            padding: EdgeInsets.all(kMetrics.s2),
            child: Center(
              child: OutlinedButton(
                onPressed: _loading ? null : _loadMore,
                child: Text(_L10n.platformTabsMore),
              ),
            ),
          ),
      ],
    );
  }

  Widget _library(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        // Поиск видим всегда, сортировка рядом (M4): одна строка вместо
        // трёх полос подряд; поле поиска тянется, сортировка держит свою
        // ширину.
        Padding(
          padding: EdgeInsets.symmetric(
              horizontal: kMetrics.s2, vertical: kMetrics.s1),
          child: Row(
            children: <Widget>[
              Expanded(
                child: TextField(
                  controller: _search,
                  decoration: InputDecoration(
                    hintText: platformSearchHint(widget.platform.label),
                    isDense: true,
                  ),
                  onChanged: _searchChanged,
                  onSubmitted: (String value) {
                    _debounce?.cancel();
                    _query = value.trim();
                    _loadFirst();
                  },
                ),
              ),
              SizedBox(width: kMetrics.s2),
              Semantics(
                label: _L10n.platformTabsSortTitle,
                child: DropdownButton<String>(
                  value: _sort,
                  isDense: true,
                  items: <DropdownMenuItem<String>>[
                    for (final String value in kPlatformSorts)
                      DropdownMenuItem<String>(
                          value: value,
                          child: Text(kPlatformSortLabels[value] ?? value)),
                  ],
                  onChanged: _setSort,
                ),
              ),
            ],
          ),
        ),
        _tagSection(context),
        if (_notice.isNotEmpty)
          Padding(
            padding: EdgeInsets.symmetric(
                horizontal: kMetrics.s2, vertical: kMetrics.s1),
            child: Semantics(
              liveRegion: true,
              child: _muted(context, _notice),
            ),
          ),
        Expanded(child: _libraryRows(context)),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final bool hasCatalog = widget.platform.catalog;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        // Одна шапка панели (M4): название, сегмент вида и «Добавить» в
        // одном ряду; на узком окне Wrap переносит их, а не обрезает.
        Padding(
          padding: EdgeInsets.all(kMetrics.s2),
          child: Wrap(
            spacing: kMetrics.s2,
            runSpacing: kMetrics.s2,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Text(widget.platform.label,
                  style: theme.textTheme.titleLarge),
              if (hasCatalog)
                Semantics(
                  label: _L10n.platformTabsViewTitle,
                  child: SegmentedButton<String>(
                    segments: <ButtonSegment<String>>[
                      ButtonSegment<String>(
                          value: 'library',
                          label: Text(_L10n.tabLibrary)),
                      ButtonSegment<String>(
                          value: 'catalog', label: Text(_L10n.platformTabsViewCatalog)),
                    ],
                    selected: <String>{_view},
                    onSelectionChanged: (Set<String> values) {
                      setState(() {
                        _view = values.first;
                        if (_view == 'catalog') _catalogVisited = true;
                      });
                    },
                  ),
                ),
              Tooltip(
                message: _L10n.platformTabsAddTip,
                child: OutlinedButton(
                  onPressed: _openAdd,
                  child: Text(_L10n.platformTabsAdd),
                ),
              ),
            ],
          ),
        ),
        Expanded(
          child: IndexedStack(
            index: _view == 'library' ? 0 : 1,
            children: <Widget>[
              _library(context),
              if (_catalogVisited)
                CatalogView(
                  facade: widget.facade,
                  platform: widget.platform.id,
                  platformLabel: widget.platform.label,
                  hasChannels: widget.platform.channels,
                )
              else
                const SizedBox.shrink(),
            ],
          ),
        ),
      ],
    );
  }
}
