/// Взрослая площадка (W6): панель того же состава, что обычная панель
/// площадки, с гейтом 18+ и нейтральными публичными текстами.
///
/// Канон - `openPlatform` (ui_src/app.js:5895-5972): для взрослой площадки
/// подпись заменяется нейтральной («Взрослая площадка»), подсказка поиска
/// говорит «Поиск на площадке…» (`t("ph.site")`), а библиотека и каталог -
/// те же цели `list_videos` / `tags_popular` / `site_catalog*` с тем же
/// правом read (app/http/scopes.py). Доступ к панели решает гейт вкладки:
/// датированное подтверждение 18+ (`legal_state`) И флаг показа
/// (`adult_tab`) - один флаг не открывает (app/api/legal.py: adult_tab,
/// S-E1). Панель не отменяет гейты 18+ контентных входов: добавление и
/// каталог подписывают queue/legal_accept так же, как обычная площадка.
///
/// Имя и домены площадки не попадают ни в один публичный текст: заголовок,
/// подсказка поиска и каталог получают нейтральную подпись, внутренний id
/// остаётся аргументом целей. Непрочитанное не выдаётся за пустое (§8):
/// ответ без поля назван, отказ сервера - его текстом.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'access.dart';
import 'add_flow.dart';
import 'api_client.dart';
import 'catalog_view.dart';
import 'i18n.dart';
import 'platform_tabs.dart';
import 'player.dart';
import 'theme.dart';
import 'video_card.dart'
    show activeStorages, defaultStorageId, humanDurationOf, shortDateOf;

// -- права и цели (app/http/scopes.py) ---------------------------------------

const String kAdultReadScope = 'read';
const String kAdultAddScope = 'queue';

const String kAdultListTarget = 'list_videos';
const String kAdultTagsTarget = 'tags_popular';
const String kAdultStoragesTarget = 'storages_list';
const String kAdultAddTarget = 'add_start';

/// Цели чтения панели - все под read (SCOPE_OF).
const List<String> kAdultReadTargets = <String>[
  kAdultListTarget,
  kAdultTagsTarget,
  kAdultStoragesTarget,
];

// -- числа канона (те же, что у обычной панели) --------------------------------

/// Страница строк площадки - `limit: 100` phLoad (ui_src/app.js:6049).
const int kAdultPageLimit = 100;

/// Лимит чипсов тегов - `{limit: 40}` phTags (ui_src/app.js:6095).
const int kAdultTagsLimit = 40;

/// Задержка поиска - `setTimeout(..., 300)` bindPh (ui_src/app.js:6892-6895).
const int kAdultSearchDebounceMs = 300;

// -- подписи канона ----------------------------------------------------------

/// Подсказка поиска взрослой площадки - `t("ph.site", "Поиск на площадке…")`
/// (app.js:5905-5911): нейтрально, без имени площадки.
const String kAdultSearchHint = 'Поиск на площадке…';

const String kAdultViewLibrary = 'Библиотека';
const String kAdultViewCatalog = 'Каталог';
const String kAdultViewTitle = 'Режим просмотра площадки';
const String kAdultAdd = '+ Добавить';
const String kAdultAddTip = 'Добавить видео/канал/плейлист этой площадки';

/// Сортировка библиотеки площадки - тот же `ph-sort` (index.html:391-397).
const List<String> kAdultSorts = <String>[
  'date:desc', 'date:asc', 'views:desc', 'title:asc', 'tag:asc',
];
const Map<String, String> kAdultSortLabels = <String, String>{
  'date:desc': 'по дате (новые)',
  'date:asc': 'по дате (старые)',
  'views:desc': 'по просмотрам',
  'title:asc': 'по названию',
  'tag:asc': 'по тегу (алфавит)',
};

/// Пустая библиотека площадки - текст канона phRender (app.js:6087-6088).
const String kAdultEmpty =
    'Пока пусто: добавьте видео/канал/плейлист ссылкой кнопкой «+ Добавить» '
    '— они появятся здесь.';

/// Непрочитанное названо источником, а не пустотой (§8).
const String kAdultRowsPending =
    'список не прочитан - ответ без поля rows/total (list_videos)';
const String kAdultTagsPending =
    'теги площадки не прочитаны - жду ответ tags_popular';
const String kAdultRightsPending = 'права не прочитаны - жду ответ /whoami';
const String kAdultNoFieldPrefix = 'ответ сервера без поля ';
const String kAdultCountPrefix = 'найдено: ';
const String kAdultTotalPending = 'счётчик не прочитан';
const String kAdultLoading = 'загружаю строки площадки…';
const String kAdultMore = 'Показать ещё';
const String kAdultDash = '—';
const String kAdultDot = ' · ';
const String kAdultTagsAll = 'все';
const String kAdultTagsTitle = 'Фильтр по тегам';
const String kAdultSortTitle = 'Сортировка';

/// Площадка не пришла в `platforms_list`: строки открывать не по чему, и это
/// называется, а не рисуется пустым списком.
const String kAdultPlatformMissing =
    'взрослая площадка не названа ответом platforms_list - открывать нечего';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get adultSiteNoFieldPrefix => AppI18n.text((l10n) => l10n.uiAdultSiteNoFieldPrefix, kAdultNoFieldPrefix);
  static String get adultSiteCountPrefix => AppI18n.text((l10n) => l10n.uiAdultSiteCountPrefix, kAdultCountPrefix);
  static String get phSite => AppI18n.text((l10n) => l10n.phSite, kAdultSearchHint);
  static String get tabLibrary => AppI18n.text((l10n) => l10n.tabLibrary, kAdultViewLibrary);
  static String get adultSiteViewCatalog => AppI18n.text((l10n) => l10n.uiAdultSiteViewCatalog, kAdultViewCatalog);
  static String get adultSiteViewTitle => AppI18n.text((l10n) => l10n.uiAdultSiteViewTitle, kAdultViewTitle);
  static String get adultSiteAdd => AppI18n.text((l10n) => l10n.uiAdultSiteAdd, kAdultAdd);
  static String get adultSiteAddTip => AppI18n.text((l10n) => l10n.uiAdultSiteAddTip, kAdultAddTip);
  static String get adultSiteEmpty => AppI18n.text((l10n) => l10n.uiAdultSiteEmpty, kAdultEmpty);
  static String get adultSiteRowsPending => AppI18n.text((l10n) => l10n.uiAdultSiteRowsPending, kAdultRowsPending);
  static String get adultSiteTagsPending => AppI18n.text((l10n) => l10n.uiAdultSiteTagsPending, kAdultTagsPending);
  static String get adultSiteRightsPending => AppI18n.text((l10n) => l10n.uiAdultSiteRightsPending, kAdultRightsPending);
  static String get adultSiteTotalPending => AppI18n.text((l10n) => l10n.uiAdultSiteTotalPending, kAdultTotalPending);
  static String get adultSiteLoading => AppI18n.text((l10n) => l10n.uiAdultSiteLoading, kAdultLoading);
  static String get adultSiteMore => AppI18n.text((l10n) => l10n.uiAdultSiteMore, kAdultMore);
  static String get adultSiteTagsAll => AppI18n.text((l10n) => l10n.uiAdultSiteTagsAll, kAdultTagsAll);
  static String get adultSiteTagsTitle => AppI18n.text((l10n) => l10n.uiAdultSiteTagsTitle, kAdultTagsTitle);
  static String get adultSiteSortTitle => AppI18n.text((l10n) => l10n.uiAdultSiteSortTitle, kAdultSortTitle);
  static String get adultSitePlatformMissing => AppI18n.text((l10n) => l10n.uiAdultSitePlatformMissing, kAdultPlatformMissing);
}

/// Заголовок панели: нейтральная подпись и пометка возраста (канон
/// `shown + " · 18+"`, app.js:5903-5904).
String adultPanelTitle(String label) => '$label · 18+';

/// Панель взрослой площадки: заголовок с гейтом, поиск/каталог/список по
/// образцу обычной панели площадки.
class AdultSitePanel extends StatefulWidget {
  const AdultSitePanel({
    super.key,
    required this.facade,
    required this.label,
    required this.note,
    required this.confirmedAt,
    required this.hideLabel,
    this.platform,
    this.problem,
    this.onHide,
    this.opener,
  });

  final Facade facade;

  /// Нейтральная подпись площадки (словарь `adult.site`): ни имени, ни
  /// доменов.
  final String label;

  /// Короткая пометка возраста (словарь `adult.tab_note`).
  final String note;

  /// Дата подтверждения 18+ из `legal_state` - гейт датирован, а не «галка».
  final String confirmedAt;

  final String hideLabel;
  final PlatformInfo? platform;
  final String? problem;
  final Future<void> Function()? onHide;
  final UrlOpener? opener;

  @override
  State<AdultSitePanel> createState() => _AdultSitePanelState();
}

class _AdultSitePanelState extends State<AdultSitePanel> {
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
    final String? denial = _denial(kAdultReadScope);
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
    if (access == null) return _L10n.adultSiteRightsPending;
    return access.has(scope) ? null : access.denial(scope);
  }

  Future<void> _loadStorages() async {
    try {
      final Map<String, Object?> res =
          await widget.facade.call(kAdultStoragesTarget, null);
      if (!mounted) return;
      final Object? error = res['error'];
      if (error is String && error.isNotEmpty) {
        setState(() => _storagesError = error);
        return;
      }
      if (res['storages'] is! List) {
        setState(() => _storagesError = '${_L10n.adultSiteNoFieldPrefix} storages');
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

  /// Теги площадки: та же цель `tags_popular` с `platform` и лимитом 40;
  /// отказ и отсутствие поля названы.
  Future<void> _loadTags() async {
    final String? denial = _denial(kAdultReadScope);
    if (denial != null) {
      if (mounted) setState(() => _tagsError = denial);
      return;
    }
    try {
      final Map<String, Object?> res = await widget.facade.call(
          kAdultTagsTarget,
          <String, Object?>{
            'platform': widget.platform?.id ?? '',
            'limit': kAdultTagsLimit,
          });
      if (!mounted) return;
      final Object? error = res['error'];
      if (error is String && error.isNotEmpty) {
        setState(() => _tagsError = error);
        return;
      }
      final Object? raw = res['tags'];
      if (raw is! List) {
        setState(() => _tagsError = '${_L10n.adultSiteNoFieldPrefix} tags');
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

  /// Первая страница - канон `phLoad(reset)`: строки сбрасываются, счётчик
  /// приходит ответом (не выдумывается нулём).
  Future<void> _loadFirst() async {
    final String? denial = _denial(kAdultReadScope);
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

  /// Догрузка - канон ph-more: offset = уже показанные строки.
  Future<void> _loadMore() async {
    final List<Map<String, Object?>> rows =
        _rows ?? const <Map<String, Object?>>[];
    final String? denial = _denial(kAdultReadScope);
    if (denial != null) {
      if (mounted) setState(() => _notice = denial);
      return;
    }
    setState(() => _loading = true);
    await _request(rows.length, reset: false);
  }

  Future<void> _request(int offset, {required bool reset}) async {
    final String? platformId = widget.platform?.id;
    if (platformId == null) {
      setState(() {
        _loading = false;
        _listError = _L10n.adultSitePlatformMissing;
      });
      return;
    }
    final List<String> parts = _sort.split(':');
    try {
      final Map<String, Object?> res =
          await widget.facade.call(kAdultListTarget, <String, Object?>{
        'platform': platformId,
        'query': _query,
        'tag': _tag,
        'order': <String, Object?>{
          'col': parts.first,
          'dir': parts.length > 1 ? parts[1] : 'desc',
        },
        'offset': offset,
        'limit': kAdultPageLimit,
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
    _debounce =
        Timer(Duration(milliseconds: kAdultSearchDebounceMs), () {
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

  /// «+ Добавить» - та же воронка, что у обычной площадки: диалог источника
  /// под подписанными правами, хранилища прочитаны заранее.
  Future<void> _openAdd() async {
    final String? denial = _denial(kAdultAddScope);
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
      access: _access ?? Access(refusal: _L10n.adultSiteRightsPending),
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
            : _muted(context, _L10n.adultSiteTagsPending),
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
            label: _L10n.adultSiteTagsTitle,
            child: ChoiceChip(
              label: Text(_L10n.adultSiteTagsAll),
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

  Widget _libraryRows(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final List<Map<String, Object?>> rows =
        _rows ?? <Map<String, Object?>>[];
    final int? total = _total;
    final String count = total == null
        ? (rows.isEmpty ? '' : _L10n.adultSiteTotalPending)
        : '${_L10n.adultSiteCountPrefix}$total';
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
                    ? _L10n.adultSiteLoading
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
                final String channel = '${row['channel'] ?? ''}'.isEmpty
                    ? kAdultDash
                    : '${row['channel']}';
                final String duration = row['duration_s'] == null
                    ? kAdultDash
                    : humanDurationOf(row['duration_s']);
                final String date = shortDateOf(row['uploaded_at']);
                final String views = row['view_count'] == null
                    ? kAdultDash
                    : '${row['view_count']}';
                return ListTile(
                  dense: true,
                  title: Text(title),
                  subtitle: Text(
                      '$channel$kAdultDot$duration$kAdultDot$date'
                      '$kAdultDot$views'),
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
                    ? _muted(context, _L10n.adultSiteLoading)
                    : _total == null
                        ? _muted(context, _L10n.adultSiteRowsPending)
                        : _muted(context, _L10n.adultSiteEmpty),
          ),
        if (rows.isNotEmpty && (total == null || rows.length < total))
          Padding(
            padding: EdgeInsets.all(kMetrics.s2),
            child: Center(
              child: OutlinedButton(
                onPressed: _loading ? null : _loadMore,
                child: Text(_L10n.adultSiteMore),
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
        Padding(
          padding: EdgeInsets.all(kMetrics.s2),
          child: TextField(
            controller: _search,
            decoration: InputDecoration(
              hintText: _L10n.phSite,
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
        Padding(
          padding: EdgeInsets.symmetric(horizontal: kMetrics.s2),
          child: Wrap(
            spacing: kMetrics.s2,
            runSpacing: kMetrics.s2,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Semantics(
                label: _L10n.adultSiteSortTitle,
                child: DropdownButton<String>(
                  value: _sort,
                  items: <DropdownMenuItem<String>>[
                    for (final String value in kAdultSorts)
                      DropdownMenuItem<String>(
                          value: value,
                          child: Text(kAdultSortLabels[value] ?? value)),
                  ],
                  onChanged: _setSort,
                ),
              ),
            ],
          ),
        ),
        _tagChips(context),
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

  Widget _body(BuildContext context) {
    final PlatformInfo platform = widget.platform!;
    final bool hasCatalog = platform.catalog;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Padding(
          padding: EdgeInsets.all(kMetrics.s2),
          child: Row(
            children: <Widget>[
              if (hasCatalog) ...<Widget>[
                Semantics(
                  label: _L10n.adultSiteViewTitle,
                  child: SegmentedButton<String>(
                    segments: <ButtonSegment<String>>[
                      ButtonSegment<String>(
                          value: 'library', label: Text(_L10n.tabLibrary)),
                      ButtonSegment<String>(
                          value: 'catalog', label: Text(_L10n.adultSiteViewCatalog)),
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
                SizedBox(width: kMetrics.s2),
              ],
              Tooltip(
                message: _L10n.adultSiteAddTip,
                child: OutlinedButton(
                  onPressed: _openAdd,
                  child: Text(_L10n.adultSiteAdd),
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
                  platform: platform.id,
                  platformLabel: widget.label,
                  hasChannels: platform.channels,
                )
              else
                const SizedBox.shrink(),
            ],
          ),
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Padding(
          padding: EdgeInsets.fromLTRB(
              kMetrics.s4, kMetrics.s2, kMetrics.s4, kMetrics.s2),
          child: Row(
            children: <Widget>[
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(adultPanelTitle(widget.label),
                        style: theme.textTheme.titleLarge),
                    SizedBox(height: kMetrics.s1),
                    Text('${widget.note} · ${widget.confirmedAt}',
                        style: theme.textTheme.bodySmall),
                    if (widget.problem != null)
                      Text(widget.problem!,
                          style: theme.textTheme.bodySmall
                              ?.copyWith(color: theme.colorScheme.error)),
                  ],
                ),
              ),
              OutlinedButton(
                onPressed: widget.onHide,
                child: Text(widget.hideLabel),
              ),
            ],
          ),
        ),
        Divider(color: theme.colorScheme.outlineVariant),
        Expanded(
          child: widget.platform == null
              ? Padding(
                  padding: EdgeInsets.all(kMetrics.s4),
                  child: _muted(context, _L10n.adultSitePlatformMissing),
                )
              : _body(context),
        ),
      ],
    );
  }
}
