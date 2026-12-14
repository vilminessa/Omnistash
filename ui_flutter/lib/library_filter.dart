/// Редактор фильтра медиатеки (Б6c): диалог создания/правки и удаления.
///
/// Спецификация фильтра - единственный компилятор app/library_filters.py
/// (поля FIELD_SPECS, операторы OPERATORS, версия 2: вложенные И/ИЛИ).
/// Клиент фильтр НЕ исполняет: «Подходит: N» считает сервер целью
/// `library_preview` (app/api/libraries.py -> repo.library_preview), и отказ
/// его компилятора показывается ЕГО текстом - клиент причину не угадывает.
/// Сохранение и удаление - `library_create`/`library_edit`/`library_delete`
/// (удаление только с `confirm: true`; app/api/libraries.py отражает это
/// отказом без галки).
///
/// Схема v2 (app/library_filters.py): верхний уровень и каждая группа несут
/// свой match all/any, правила и группы соединяются им; группа вкладывается
/// в группу до MAX_DEPTH уровней (предел и лимиты - константы компилятора,
/// клиент их не повторяет: отказ называет сервер). Пустая группа нейтральна,
/// поэтому добавленная, но ещё не заполненная группа не меняет превью.
///
/// Канон UI этой ревизии редактор не рисует: в ui_src/app.js медиатеки есть
/// только областью списка, поэтому подписи редактора клиентские и перечислены
/// в таблицах mirror-стража (tools/check_flutter_mirror.py). Тексты, которые
/// канон всё же держит (подписи статусов `statusLabel`, порядок
/// `STATUS_ORDER`, подписи типов дорожки `repo.MEDIA_LABELS`), повторяются
/// здесь и сверяются стражем с источником - не выдуманы.
///
/// Форма правил:
/// - одно правило на поле в узле: значения одного правила сервер соединяет
///   через ИЛИ, правила - через match узла (app/library_filters.py). Поэтому
///   несколько выбранных тегов площадки - одно правило
///   `platform_tag in [...]`, а не набор правил: семантика сервера сохранена;
/// - правила, которые редактор не строит (channel, playlist, collection,
///   даты, `has_file`, правила с `not`, второе правило того же поля),
///   сохраняются как есть и возвращаются в том же порядке - сохранение
///   медиатеки не теряет фильтра, которого редактор не понимает; то же для
///   группы с match вне all/any - она возвращается как пришла;
/// - значения читаются только из спецификации: редактор ничего не
///   досчитывает на клиенте.
///
/// Непрочитанное не выдаётся за пустое (§8): ожидание превью названо, ответ
/// без `total` - непрочитанным счётчиком (не нулём), отказ сервера - его
/// текстом; списки площадок и тегов без поля тоже названы, а не пусты.
///
/// Права подписываются ДО запроса (§4): превью, площадки и теги - `read`,
/// создание/правка/удаление - `sources` (app/http/scopes.py). Без права
/// цель не уходит на сервер, причина называется текстом i18n `http.scope`.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'bulk_bar.dart' show kAcceptLabel, kDeclineLabel, pluralRows;
import 'dialog_trap.dart';
import 'theme.dart';
import 'video_card.dart' show kNoStoragesText, storageLabel;
import 'i18n.dart';

// -- спецификация фильтра (app/library_filters.py) ---------------------------

/// Версия и режимы спецификации - app/library_filters.py: SPEC_VERSION и
/// MATCH_MODES (v2 - вложенные И/ИЛИ). Страж сверяет.
const int kSpecVersion = 2;
const String kSpecMatch = 'all';
const String kSpecMatchAny = 'any';

/// Поля, которые строит редактор, и оператор каждого - белый список
/// FIELD_SPECS: имя поля и оператор уходят серверу, а не в SQL (страж
/// сверяет пары с app/library_filters.py).
const Map<String, String> kFilterOps = <String, String>{
  'media_type': 'in',
  'platform': 'in',
  'storage': 'in',
  'status': 'in',
  'platform_tag': 'in',
  'user_tag': 'contains',
  'rating_min': 'gte',
  'watched': 'eq',
  'query': 'match',
};

/// Цели редактора: чтение - `read`, запись и удаление - `sources`
/// (app/http/scopes.py).
const String kFilterReadScope = 'read';
const String kFilterWriteScope = 'sources';
const String kLibraryPreviewTarget = 'library_preview';
const String kLibraryCreateTarget = 'library_create';
const String kLibraryEditTarget = 'library_edit';
const String kLibraryDeleteTarget = 'library_delete';
const String kTagsPopularTarget = 'tags_popular';
const String kPlatformsListTarget = 'platforms_list';

/// Коалесинг превью: правка чипса/текста не шлёт запрос на каждое нажатие -
/// один вызов через срок (число клиента, в каноне редактора нет).
const int kPreviewDebounceMs = 400;

/// Лимит тегов площадки - тот же `{limit: 40}`, что зовёт канон
/// (`renderLibTags`/`phTags`, ui_src/app.js:6021,6095).
const int kTagsPopularLimit = 40;

/// Тип дорожки: значения - app/library_filters.py MEDIA_TYPES, подписи -
/// app/repo.py MEDIA_LABELS (страж сверяет оба).
const List<String> kMediaTypeOrder = <String>['video', 'audio', 'image'];
const Map<String, String> kMediaTypeLabels = <String, String>{
  'video': 'видео',
  'audio': 'аудио',
  'image': 'изображение',
};

/// Статусы строки: порядок канона `STATUS_ORDER` и подписи `statusLabel`
/// (ui_src/app.js:38-39,1234-1241), страж сверяет.
const List<String> kStatusOrder = <String>[
  'known', 'queued', 'downloading', 'downloaded', 'failed', 'missing',
  'unavailable',
];
const Map<String, String> kStatusLabels = <String, String>{
  'known': 'в индексе',
  'queued': 'в очереди',
  'downloading': 'качается',
  'downloaded': 'скачано',
  'failed': 'ошибка',
  'missing': 'файл пропал',
  'unavailable': 'удалено на площадке',
};

/// Значения `watched` - app/library_filters.py WATCHED_VALUES.
const List<String> kWatchedValues = <String>['any', 'yes', 'no'];

/// Шкала рейтинга - пять звёзд канона (`starButtons` app.js:3794-3801).
const List<int> kRatingValues = <int>[1, 2, 3, 4, 5];

// -- подписи диалога (клиентские: канон редактор не рисует) -------------------

const String kFilterCreateTitle = 'Новая медиатека';
const String kFilterEditTitle = 'Медиатека';
const String kFilterNameLabel = 'Название';
const String kFilterNameHint = 'как вкладка в полосе медиатек';
const String kFilterMediaTitle = 'Тип медиа';
const String kFilterPlatformTitle = 'Площадка';
const String kFilterStorageTitle = 'Хранилище';
const String kFilterStatusTitle = 'Статус';
const String kFilterPlatformTagsTitle = 'Теги площадки';
const String kFilterLocalTagsTitle = 'Локальные теги';
const String kFilterLocalTagsHint = 'через запятую: рок, живой';
const String kFilterRatingTitle = 'Рейтинг не ниже';
const String kFilterWatchedTitle = 'Просмотрено';
const String kFilterQueryTitle = 'Поиск';
const String kFilterQueryHint = 'по названию, каналу, описанию';
const String kFilterAny = 'любой';
const String kFilterWatchedAny = 'любое';
const String kFilterWatchedYes = 'просмотрено';
const String kFilterWatchedNo = 'не просмотрено';
const String kFilterSaveLabel = 'Сохранить';
const String kFilterCancelLabel = 'Отмена';
const String kFilterDeleteLabel = 'Удалить медиатеку';
const String kFilterNoPlatforms = 'площадок нет';
const String kFilterNoTags = 'тегов площадки нет';

// -- группы условий (v2: вложенные И/ИЛИ) ------------------------------------
// Канон редактор не рисует (см. шапку): подписи клиентские, страж знает их по
// имени. Match-режимы - значения компилятора (MATCH_MODES), страж сверяет.
const String kFilterMatchTitle = 'Условия верхнего уровня';
const String kFilterMatchAll = 'И (все)';
const String kFilterMatchAny = 'ИЛИ (любое)';
const String kFilterGroupTitlePrefix = 'Группа ';
const String kFilterGroupAddLabel = 'Добавить группу';
const String kFilterGroupRemoveLabel = 'Удалить группу';
const String kFilterGroupMatchTitle = 'Условия группы';

/// Непрочитанное превью: ожидание названо, ответ без счётчика - не ноль.
const String kFilterPreviewPrefix = 'Подходит: ';
const String kFilterPreviewPending = 'считаю подходящие строки…';
const String kFilterPreviewNoCount =
    'ответ превью без счётчика total - это не ноль';
const String kFilterPreviewAriaPrefix = 'превью фильтра: ';

/// Ответ цели без нужного поля - непрочитанный, а не пустой список (§8).
const String kFilterNoFieldPrefix = 'ответ сервера без поля ';

/// Правила вне редактора сохранены как есть: человек видит, что фильтр
/// сложнее формы, и сохранение их не теряет.
const String kFilterOtherRulesPrefix = 'правил вне редактора сохранено: ';

/// Удаление: диалог называет медиатеку и N подходящих строк (§3.7), цель
/// уходит только с галкой (`confirm: true`).
const String kFilterDeleteTitlePrefix = 'Удалить медиатеку «';
const String kFilterDeleteTitleSuffix = '»?';
const String kFilterDeleteBodyPrefix =
    'Медиатека - сохранённый фильтр: удаляются только её правила и вкладка, '
    'строки видео и файлы на диске НЕ трогаются. Сейчас под фильтр подходит ';
const String kFilterDeleteBodyTail = '.';
const String kFilterDeleteCheck =
    'Подтверждаю: удалить медиатеку (строки и файлы остаются)';
const String kFilterCountPending = 'счётчик не прочитан';
const String kFilterDeleted = 'Медиатека удалена';
const String kFilterSavedPrefix = 'Медиатека сохранена: ';
const String kFilterDeleteCancelled = 'Удаление медиатеки отменено';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get videoCardNoStoragesText => AppI18n.text((l10n) => l10n.uiVideoCardNoStoragesText, kNoStoragesText);
  static String get libraryFilterNoFieldPrefix => AppI18n.text((l10n) => l10n.uiLibraryFilterNoFieldPrefix, kFilterNoFieldPrefix);
  static String get libraryFilterPreviewPrefix => AppI18n.text((l10n) => l10n.uiLibraryFilterPreviewPrefix, kFilterPreviewPrefix);
  static String get libraryFilterPreviewAriaPrefix => AppI18n.text((l10n) => l10n.uiLibraryFilterPreviewAriaPrefix, kFilterPreviewAriaPrefix);
  static String get libraryFilterGroupTitlePrefix => AppI18n.text((l10n) => l10n.uiLibraryFilterGroupTitlePrefix, kFilterGroupTitlePrefix);
  static String get libraryFilterOtherRulesPrefix => AppI18n.text((l10n) => l10n.uiLibraryFilterOtherRulesPrefix, kFilterOtherRulesPrefix);
  static String get libraryFilterDeleteTitlePrefix => AppI18n.text((l10n) => l10n.uiLibraryFilterDeleteTitlePrefix, kFilterDeleteTitlePrefix);
  static String get libraryFilterDeleteBodyPrefix => AppI18n.text((l10n) => l10n.uiLibraryFilterDeleteBodyPrefix, kFilterDeleteBodyPrefix);
  static String get libraryFilterCreateTitle => AppI18n.text((l10n) => l10n.uiLibraryFilterCreateTitle, kFilterCreateTitle);
  static String get libraryFilterEditTitle => AppI18n.text((l10n) => l10n.uiLibraryFilterEditTitle, kFilterEditTitle);
  static String get colTitle => AppI18n.text((l10n) => l10n.colTitle, kFilterNameLabel);
  static String get libraryFilterNameHint => AppI18n.text((l10n) => l10n.uiLibraryFilterNameHint, kFilterNameHint);
  static String get libraryFilterMediaTitle => AppI18n.text((l10n) => l10n.uiLibraryFilterMediaTitle, kFilterMediaTitle);
  static String get libraryFilterPlatformTitle => AppI18n.text((l10n) => l10n.uiLibraryFilterPlatformTitle, kFilterPlatformTitle);
  static String get libraryFilterStorageTitle => AppI18n.text((l10n) => l10n.uiLibraryFilterStorageTitle, kFilterStorageTitle);
  static String get colStatus => AppI18n.text((l10n) => l10n.colStatus, kFilterStatusTitle);
  static String get libraryFilterPlatformTagsTitle => AppI18n.text((l10n) => l10n.uiLibraryFilterPlatformTagsTitle, kFilterPlatformTagsTitle);
  static String get libraryFilterLocalTagsTitle => AppI18n.text((l10n) => l10n.uiLibraryFilterLocalTagsTitle, kFilterLocalTagsTitle);
  static String get libraryFilterLocalTagsHint => AppI18n.text((l10n) => l10n.uiLibraryFilterLocalTagsHint, kFilterLocalTagsHint);
  static String get libraryFilterRatingTitle => AppI18n.text((l10n) => l10n.uiLibraryFilterRatingTitle, kFilterRatingTitle);
  static String get libraryFilterWatchedTitle => AppI18n.text((l10n) => l10n.uiLibraryFilterWatchedTitle, kFilterWatchedTitle);
  static String get libraryFilterQueryTitle => AppI18n.text((l10n) => l10n.uiLibraryFilterQueryTitle, kFilterQueryTitle);
  static String get libraryFilterQueryHint => AppI18n.text((l10n) => l10n.uiLibraryFilterQueryHint, kFilterQueryHint);
  static String get libraryFilterAny => AppI18n.text((l10n) => l10n.uiLibraryFilterAny, kFilterAny);
  static String get libraryFilterWatchedAny => AppI18n.text((l10n) => l10n.uiLibraryFilterWatchedAny, kFilterWatchedAny);
  static String get libraryFilterWatchedYes => AppI18n.text((l10n) => l10n.uiLibraryFilterWatchedYes, kFilterWatchedYes);
  static String get libraryFilterWatchedNo => AppI18n.text((l10n) => l10n.uiLibraryFilterWatchedNo, kFilterWatchedNo);
  static String get libraryFilterSaveLabel => AppI18n.text((l10n) => l10n.uiLibraryFilterSaveLabel, kFilterSaveLabel);
  static String get btnStop => AppI18n.text((l10n) => l10n.btnStop, kFilterCancelLabel);
  static String get libraryFilterDeleteLabel => AppI18n.text((l10n) => l10n.uiLibraryFilterDeleteLabel, kFilterDeleteLabel);
  static String get libraryFilterNoPlatforms => AppI18n.text((l10n) => l10n.uiLibraryFilterNoPlatforms, kFilterNoPlatforms);
  static String get libraryFilterNoTags => AppI18n.text((l10n) => l10n.uiLibraryFilterNoTags, kFilterNoTags);
  static String get libraryFilterMatchTitle => AppI18n.text((l10n) => l10n.uiLibraryFilterMatchTitle, kFilterMatchTitle);
  static String get libraryFilterMatchAll => AppI18n.text((l10n) => l10n.uiLibraryFilterMatchAll, kFilterMatchAll);
  static String get libraryFilterMatchAny => AppI18n.text((l10n) => l10n.uiLibraryFilterMatchAny, kFilterMatchAny);
  static String get libraryFilterGroupAddLabel => AppI18n.text((l10n) => l10n.uiLibraryFilterGroupAddLabel, kFilterGroupAddLabel);
  static String get libraryFilterGroupRemoveLabel => AppI18n.text((l10n) => l10n.uiLibraryFilterGroupRemoveLabel, kFilterGroupRemoveLabel);
  static String get libraryFilterGroupMatchTitle => AppI18n.text((l10n) => l10n.uiLibraryFilterGroupMatchTitle, kFilterGroupMatchTitle);
  static String get libraryFilterPreviewPending => AppI18n.text((l10n) => l10n.uiLibraryFilterPreviewPending, kFilterPreviewPending);
  static String get libraryFilterPreviewNoCount => AppI18n.text((l10n) => l10n.uiLibraryFilterPreviewNoCount, kFilterPreviewNoCount);
  static String get libraryFilterDeleteCheck => AppI18n.text((l10n) => l10n.uiLibraryFilterDeleteCheck, kFilterDeleteCheck);
  static String get libraryFilterCountPending => AppI18n.text((l10n) => l10n.uiLibraryFilterCountPending, kFilterCountPending);
  static String get libraryFilterDeleteCancelled => AppI18n.text((l10n) => l10n.uiLibraryFilterDeleteCancelled, kFilterDeleteCancelled);
  static String get bulkBarAcceptLabel => AppI18n.text((l10n) => l10n.uiBulkBarAcceptLabel, kAcceptLabel);
  static String get bulkBarDeclineLabel => AppI18n.text((l10n) => l10n.uiBulkBarDeclineLabel, kDeclineLabel);
}

/// Отказ фасада лежит в ответе 200 полем `error` (тот же канон, что у папок):
/// причина называется текстом сервера.
String? _refusalOf(Map<String, Object?> res) {
  final Object? error = res['error'];
  return error is String && error.isNotEmpty ? error : null;
}

/// Строка таблицы из ответа фасада: не-объекты пропускаются, а не падают.
List<Map<String, Object?>> _rowsOf(Object? raw) => <Map<String, Object?>>[
      if (raw is List)
        for (final Object? item in raw)
          if (item is Map) Map<String, Object?>.from(item),
    ];

/// Теги «через запятую»: пустые куски не становятся тегом.
List<String> splitTags(String raw) => <String>[
      for (final String part in raw.split(','))
        if (part.trim().isNotEmpty) part.trim(),
    ];

/// Узел формы: правила одного уровня (верхний уровень или группа).
///
/// Поля - по одному правилу на поле (так строит редактор); [otherRules] -
/// правила уровня, которых форма не понимает, - сохраняются как пришли.
class LibraryFilterNode {
  LibraryFilterNode({this.match = kSpecMatch});

  /// Режим соединения правил и групп узла - app/library_filters.py
  /// MATCH_MODES: 'all' (И) или 'any' (ИЛИ).
  String match;

  final Set<String> mediaTypes = <String>{};
  final Set<String> platforms = <String>{};
  final Set<String> storages = <String>{};
  final Set<String> statuses = <String>{};
  final Set<String> platformTags = <String>{};
  final Set<String> localTags = <String>{};
  int? ratingMin;
  String watched = 'any';
  String query = '';

  /// Правила, которые форма не строит: сохраняются как пришли.
  final List<Object?> otherRules = <Object?>[];

  int get otherRuleCount => otherRules.length;

  /// Прочитать список правил уровня в форму; непонятные - в [otherRules].
  void readRules(Object? raw) {
    if (raw is! List) return;
    final Set<String> seen = <String>{};
    for (final Object? item in raw) {
      if (item is! Map) {
        otherRules.add(item);
        continue;
      }
      final Map<String, Object?> rule = Map<String, Object?>.from(item);
      final Object? field = rule['field'];
      final Object? values = rule['values'];
      final List<Object?> list =
          values is List ? List<Object?>.from(values) : const <Object?>[];
      final String op = '${rule['op'] ?? ''}';
      // `not` редактор не строит: инверсия правила осталась бы за формой и
      // сохранение подменило бы её положительной - правило идёт как есть.
      final bool editable = rule['not'] != true &&
          field is String &&
          seen.add(field) &&
          _take(field, op, list);
      if (!editable) otherRules.add(rule);
    }
  }

  bool _take(String field, String op, List<Object?> values) {
    switch (field) {
      case 'media_type':
        if (op != 'in') return false;
        mediaTypes.addAll(values.whereType<String>());
        return true;
      case 'platform':
        if (op != 'in') return false;
        platforms.addAll(values.whereType<String>());
        return true;
      case 'storage':
        if (op != 'in') return false;
        storages.addAll(values.whereType<String>());
        return true;
      case 'status':
        if (op != 'in') return false;
        statuses.addAll(values.whereType<String>());
        return true;
      case 'platform_tag':
        if (op != 'in') return false;
        platformTags.addAll(values.whereType<String>());
        return true;
      case 'user_tag':
        if (op != 'contains') return false;
        localTags.addAll(values.whereType<String>());
        return true;
      case 'rating_min':
        final Object? first = values.length == 1 ? values.first : null;
        if (op != 'gte' || first is! num) return false;
        ratingMin = first.toInt();
        return true;
      case 'watched':
        final Object? first = values.length == 1 ? values.first : null;
        if (op != 'eq' || first is! String ||
            !kWatchedValues.contains(first)) {
          return false;
        }
        watched = first;
        return true;
      case 'query':
        final Object? first = values.length == 1 ? values.first : null;
        if (op != 'match' || first is! String) return false;
        query = first;
        return true;
    }
    return false;
  }

  List<Object?> _sorted(Set<String> values) =>
      values.toList()..sort();

  /// Правила уровня: по правилу на заполненное поле, затем чужие как пришли.
  List<Object?> buildRules() {
    final List<Object?> rules = <Object?>[];
    void add(String field, List<Object?> values) {
      if (values.isEmpty) return;
      rules.add(<String, Object?>{
        'field': field,
        'op': kFilterOps[field],
        'values': values,
      });
    }

    add('media_type', _sorted(mediaTypes));
    add('platform', _sorted(platforms));
    add('storage', _sorted(storages));
    add('status', _sorted(statuses));
    add('platform_tag', _sorted(platformTags));
    add('user_tag', _sorted(localTags));
    if (ratingMin != null) add('rating_min', <Object?>[ratingMin]);
    if (watched != 'any') add('watched', <Object?>[watched]);
    final String text = query.trim();
    if (text.isNotEmpty) add('query', <Object?>[text]);
    rules.addAll(otherRules);
    return rules;
  }
}

/// Состояние редактора: верхний уровень (match и [root]) и группы.
///
/// Спецификация читается `fromSpec` и пишется `toSpec`; ни одно значение
/// не вычисляется на клиенте - это только форма запроса к серверу.
class LibraryFilterState {
  LibraryFilterState();

  /// Прочитать сохранённый фильтр медиатеки (Map из libraries_list).
  /// Чужие правила и группы сохраняются как есть и вернутся из [toSpec]:
  /// редактор не теряет фильтра, которого не понимает.
  factory LibraryFilterState.fromSpec(Object? raw) {
    final LibraryFilterState state = LibraryFilterState();
    if (raw is! Map) return state;
    state.match = raw['match'] == kSpecMatchAny ? kSpecMatchAny : kSpecMatch;
    state.root.readRules(raw['rules']);
    final Object? groups = raw['groups'];
    if (groups is! List) return state;
    for (final Object? item in groups) {
      if (item is! Map) {
        state.otherGroups.add(item);
        continue;
      }
      final Object? rawMatch = item['match'] ?? kSpecMatch;
      if (rawMatch != kSpecMatch && rawMatch != kSpecMatchAny) {
        // Группу с незнакомым match не подменяем на all: сохранение
        // вернуло бы другой фильтр.
        state.otherGroups.add(item);
        continue;
      }
      if (item.containsKey('groups')) {
        // Вложенные группы форма не рисует: группа вернётся как пришла,
        // сохранение не срежет вложенность.
        state.otherGroups.add(item);
        continue;
      }
      final LibraryFilterNode node = LibraryFilterNode(
          match: rawMatch == kSpecMatchAny ? kSpecMatchAny : kSpecMatch);
      node.readRules(item['rules']);
      state.groups.add(node);
    }
    return state;
  }

  /// Режим верхнего уровня - 'all' (И) или 'any' (ИЛИ).
  String match = kSpecMatch;

  /// Верхний уровень формы: правила вне групп.
  final LibraryFilterNode root = LibraryFilterNode();

  /// Группы условий: у каждой свой match и правила.
  final List<LibraryFilterNode> groups = <LibraryFilterNode>[];

  /// Группы, которых форма не понимает: сохраняются как пришли.
  final List<Object?> otherGroups = <Object?>[];

  // Поля верхнего уровня - прежний API формы: это поля корневого узла.
  Set<String> get mediaTypes => root.mediaTypes;
  Set<String> get platforms => root.platforms;
  Set<String> get storages => root.storages;
  Set<String> get statuses => root.statuses;
  Set<String> get platformTags => root.platformTags;
  Set<String> get localTags => root.localTags;
  int? get ratingMin => root.ratingMin;
  set ratingMin(int? value) => root.ratingMin = value;
  String get watched => root.watched;
  set watched(String value) => root.watched = value;
  String get query => root.query;
  set query(String value) => root.query = value;
  List<Object?> get otherRules => root.otherRules;

  int get otherRuleCount =>
      root.otherRuleCount +
      groups.fold<int>(0, (int sum, LibraryFilterNode g) => sum + g.otherRuleCount);

  /// Спецификация для сервера (v2): version, match верхнего уровня, правила
  /// корня и группы - каждая со своим match и правилами. Пустая группа
  /// сохраняется: сервер считает её нейтральной, а редактор не теряет
  /// добавленную, но ещё не заполненную.
  Map<String, Object?> toSpec() {
    final List<Object?> groupSpecs = <Object?>[
      for (final LibraryFilterNode group in groups)
        <String, Object?>{
          'match': group.match,
          'rules': group.buildRules(),
        },
      ...otherGroups,
    ];
    return <String, Object?>{
      'version': kSpecVersion,
      'match': match,
      'rules': root.buildRules(),
      if (groupSpecs.isNotEmpty) 'groups': groupSpecs,
    };
  }
}

/// Итог диалога: сохранено (создано/изменено) или удалено.
enum LibraryFilterAction { saved, deleted }

class LibraryFilterOutcome {
  const LibraryFilterOutcome.saved({this.id, this.name = ''})
      : action = LibraryFilterAction.saved;

  const LibraryFilterOutcome.deleted({this.id})
      : action = LibraryFilterAction.deleted,
        name = '';

  final LibraryFilterAction action;

  /// id медиатеки: у сохранения - новый или прежний, у удаления - удалённый.
  final int? id;
  final String name;
}

/// Диалог создания/правки медиатеки: форма фильтра, живое превью сервера и
/// сохранение с его же валидацией (отказ остаётся в форме текстом).
class LibraryFilterDialog extends StatefulWidget {
  const LibraryFilterDialog({
    super.key,
    required this.facade,
    required this.access,
    this.library,
    this.storages = const <Map<String, Object?>>[],
  });

  final Facade facade;
  final Access access;

  /// Строка libraries_list (id, name, filter, total) - null: новая.
  final Map<String, Object?>? library;

  /// Хранилища из `storages_list` (владелец экрана уже прочитал их под
  /// `read`): секция хранилища - тот же список, что панель скачивания.
  final List<Map<String, Object?>> storages;

  @override
  State<LibraryFilterDialog> createState() => _LibraryFilterDialogState();
}

class _LibraryFilterDialogState extends State<LibraryFilterDialog> {
  late final TextEditingController _name;
  late final TextEditingController _localTags;
  late final TextEditingController _query;
  late LibraryFilterState _filter;
  Timer? _debounce;

  /// Номер запроса превью: ответ старого запроса не затирает новый результат
  /// (правка во время ответа не показывает чужое число).
  int _previewSeq = 0;
  int? _previewTotal;
  String? _previewError;

  String? _notice;
  bool _busy = false;

  List<Map<String, Object?>> _platforms = const <Map<String, Object?>>[];
  List<Map<String, Object?>> _tags = const <Map<String, Object?>>[];
  String? _platformsError;
  String? _tagsError;

  @override
  void initState() {
    super.initState();
    _filter = LibraryFilterState.fromSpec(widget.library?['filter']);
    final Object? name = widget.library?['name'];
    _name = TextEditingController(text: name is String ? name : '');
    _localTags =
        TextEditingController(text: _filter.localTags.join(', '));
    _query = TextEditingController(text: _filter.query);
    _loadOptions();
    // Открытие диалога сразу показывает счётчик: ждать правки нечего.
    _runPreview();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _name.dispose();
    _localTags.dispose();
    _query.dispose();
    super.dispose();
  }

  /// Площадки и теги площадки - цели `read`: право подписано до запроса,
  /// без него отказ называется в секциях, а списки не выдаются пустыми.
  Future<void> _loadOptions() async {
    if (!widget.access.has(kFilterReadScope)) {
      final String denial = widget.access.denial(kFilterReadScope);
      setState(() {
        _platformsError = denial;
        _tagsError = denial;
      });
      return;
    }
    await Future.wait<void>(<Future<void>>[_loadPlatforms(), _loadTags()]);
  }

  Future<void> _loadPlatforms() async {
    try {
      final Map<String, Object?> res =
          await widget.facade.call(kPlatformsListTarget, null);
      if (!mounted) return;
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        setState(() => _platformsError = refusal);
        return;
      }
      if (res['platforms'] is! List) {
        setState(() => _platformsError = '${_L10n.libraryFilterNoFieldPrefix} platforms');
        return;
      }
      setState(() {
        _platforms = _rowsOf(res['platforms']);
        _platformsError = null;
      });
    } catch (error) {
      if (mounted) setState(() => _platformsError = '$error');
    }
  }

  Future<void> _loadTags() async {
    try {
      final Map<String, Object?> res = await widget.facade.call(
          kTagsPopularTarget, <String, Object?>{'limit': kTagsPopularLimit});
      if (!mounted) return;
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        setState(() => _tagsError = refusal);
        return;
      }
      if (res['tags'] is! List) {
        setState(() => _tagsError = '${_L10n.libraryFilterNoFieldPrefix} tags');
        return;
      }
      setState(() {
        _tags = _rowsOf(res['tags']);
        _tagsError = null;
      });
    } catch (error) {
      if (mounted) setState(() => _tagsError = '$error');
    }
  }

  /// Правка формы: прежний счётчик снимается сразу (старое число не
  /// выдаётся за новое), запрос коалесится сроком [kPreviewDebounceMs].
  void _changed([VoidCallback? change]) {
    // Ответ уже ушедшего запроса тоже становится старым: форма изменилась, и
    // его число нельзя показывать как текущее (seq растёт и здесь, не только
    // в _runPreview).
    _previewSeq += 1;
    setState(() {
      change?.call();
      _previewTotal = null;
      _previewError = null;
    });
    _debounce?.cancel();
    _debounce = Timer(
        Duration(milliseconds: kPreviewDebounceMs), _runPreview);
  }

  /// Превью - только сервер: фильтр собирается формой и уходит в
  /// `library_preview`; отказ компилятора показывается его текстом, ответ
  /// без `total` - непрочитанным счётчиком, не нулём (§8).
  Future<void> _runPreview() async {
    final int seq = ++_previewSeq;
    if (!widget.access.has(kFilterReadScope)) {
      setState(() => _previewError = widget.access.denial(kFilterReadScope));
      return;
    }
    try {
      final Map<String, Object?> res = await widget.facade.call(
          kLibraryPreviewTarget,
          <String, Object?>{'filter': _filter.toSpec()});
      if (!mounted || seq != _previewSeq) return;
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        setState(() {
          _previewError = refusal;
          _previewTotal = null;
        });
        return;
      }
      final Object? total = res['total'];
      setState(() {
        if (total is num) {
          _previewTotal = total.toInt();
          _previewError = null;
        } else {
          _previewTotal = null;
          _previewError = _L10n.libraryFilterPreviewNoCount;
        }
      });
    } catch (error) {
      if (!mounted || seq != _previewSeq) return;
      setState(() {
        _previewError = '$error';
        _previewTotal = null;
      });
    }
  }

  /// Сохранение: право `sources` подписано до запроса; сервер - валидатор
  /// (пустое имя, дубль, плохое правило), его отказ остаётся в форме
  /// текстом и диалог не закрывается.
  Future<void> _save() async {
    if (_busy) return;
    if (!widget.access.has(kFilterWriteScope)) {
      setState(() => _notice = widget.access.denial(kFilterWriteScope));
      return;
    }
    setState(() {
      _busy = true;
      _notice = null;
    });
    final String name = _name.text.trim();
    final Map<String, Object?> filter = _filter.toSpec();
    final Map<String, Object?>? library = widget.library;
    try {
      final Map<String, Object?> res = library == null
          ? await widget.facade.call(kLibraryCreateTarget,
              <String, Object?>{'name': name, 'filter': filter})
          : await widget.facade.call(kLibraryEditTarget, <String, Object?>{
              'id': library['id'],
              'name': name,
              'filter': filter,
            });
      if (!mounted) return;
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        setState(() {
          _notice = refusal;
          _busy = false;
        });
        return;
      }
      final Object? id = library == null ? res['id'] : library['id'];
      Navigator.of(context).pop(LibraryFilterOutcome.saved(
          id: id is num ? id.toInt() : null, name: name));
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _notice = '$error';
        _busy = false;
      });
    }
  }

  /// Удаление: разрушительный диалог §3.7/§3.8 называет медиатеку и N
  /// (последнее превью, иначе счётчик libraries_list, иначе «не прочитан»);
  /// цель уходит только после галки и всегда с `confirm: true`.
  Future<void> _delete() async {
    final Map<String, Object?>? library = widget.library;
    if (library == null || _busy) return;
    if (!widget.access.has(kFilterWriteScope)) {
      setState(() => _notice = widget.access.denial(kFilterWriteScope));
      return;
    }
    final Object? listed = library['total'];
    final int? total = _previewTotal ??
        (listed is num ? listed.toInt() : null);
    final Object? rawName = library['name'];
    final bool? ok = await showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'закрыть диалог удаления медиатеки',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      routeSettings: const RouteSettings(name: 'library-delete'),
      builder: (BuildContext context) => LibraryDeleteDialog(
        name: rawName is String && rawName.isNotEmpty ? rawName : '${library['id']}',
        total: total,
      ),
    );
    if (ok != true) {
      if (mounted) setState(() => _notice = _L10n.libraryFilterDeleteCancelled);
      return;
    }
    if (!mounted) return;
    setState(() {
      _busy = true;
      _notice = null;
    });
    try {
      final Map<String, Object?> res = await widget.facade.call(
          kLibraryDeleteTarget,
          <String, Object?>{'id': library['id'], 'confirm': true});
      if (!mounted) return;
      final String? refusal = _refusalOf(res);
      if (refusal != null) {
        setState(() {
          _notice = refusal;
          _busy = false;
        });
        return;
      }
      final Object? id = library['id'];
      Navigator.of(context).pop(LibraryFilterOutcome.deleted(
          id: id is num ? id.toInt() : null));
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _notice = '$error';
        _busy = false;
      });
    }
  }

  Widget _section(BuildContext context, String title, Widget child,
      {String? hint}) {
    final ThemeData theme = Theme.of(context);
    return Padding(
      padding: EdgeInsets.only(bottom: kMetrics.s3),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(title, style: theme.textTheme.labelMedium),
          if (hint != null)
            Text(hint,
                style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.onSurfaceVariant)),
          SizedBox(height: kMetrics.s1),
          child,
        ],
      ),
    );
  }

  Widget _muted(BuildContext context, String text) {
    final ThemeData theme = Theme.of(context);
    return Text(text,
        style: theme.textTheme.bodySmall?.copyWith(
            color: theme.colorScheme.onSurfaceVariant));
  }

  Widget _errorText(BuildContext context, String text) {
    final ThemeData theme = Theme.of(context);
    return Text(text,
        style: theme.textTheme.bodySmall?.copyWith(
            color: theme.colorScheme.error));
  }

  /// Ряд чипсов-значений одного поля: выбранное значение уходит в правило.
  Widget _chipGroup(
    BuildContext context, {
    required List<({String value, String label})> options,
    required Set<String> chosen,
    required void Function(String value, bool selected) onSelected,
    String? emptyText,
  }) {
    if (options.isEmpty) {
      return emptyText == null
          ? const SizedBox.shrink()
          : _muted(context, emptyText);
    }
    return Wrap(
      spacing: kMetrics.s2,
      runSpacing: kMetrics.s2,
      children: <Widget>[
        for (final ({String value, String label}) option in options)
          FilterChip(
            label: Text(option.label),
            selected: chosen.contains(option.value),
            onSelected: (bool on) => onSelected(option.value, on),
          ),
      ],
    );
  }

  Widget _previewLine(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final String? error = _previewError;
    final int? total = _previewTotal;
    final String text = error ??
        (total != null ? '${_L10n.libraryFilterPreviewPrefix}$total' : _L10n.libraryFilterPreviewPending);
    return Semantics(
      liveRegion: true,
      container: true,
      label: '${_L10n.libraryFilterPreviewAriaPrefix}$text',
      child: Semantics(
        excludeSemantics: true,
        child: Text(text,
            style: theme.textTheme.bodyMedium?.copyWith(
                color: error != null
                    ? theme.colorScheme.error
                    : theme.colorScheme.onSurface)),
      ),
    );
  }

  List<({String value, String label})> _platformOptions() =>
      <({String value, String label})>[
        for (final Map<String, Object?> item in _platforms)
          if (item['id'] != null)
            (
              value: '${item['id']}',
              label: item['label'] is String && (item['label'] as String).isNotEmpty
                  ? item['label'] as String
                  : '${item['id']}',
            ),
      ];

  List<({String value, String label})> _storageOptions() =>
      <({String value, String label})>[
        for (final Map<String, Object?> item in widget.storages)
          if (item['id'] != null)
            (value: '${item['id']}', label: storageLabel(item)),
      ];

  List<({String value, String label})> _tagOptions() =>
      <({String value, String label})>[
        for (final Map<String, Object?> item in _tags)
          if (item['slug'] is String)
            (
              value: item['slug'] as String,
              label: '${item['name'] ?? item['slug']}'
                  '${item['n'] is num ? ' (${(item['n'] as num).toInt()})' : ''}',
            ),
      ];

  /// Переключатель match узла: И (все) / ИЛИ (любое) - значения компилятора
  /// (app/library_filters.py MATCH_MODES).
  Widget _matchChips(String current, ValueChanged<String> onChanged) {
    return Wrap(
      spacing: kMetrics.s2,
      runSpacing: kMetrics.s2,
      children: <Widget>[
        ChoiceChip(
          label: Text(_L10n.libraryFilterMatchAll),
          selected: current == kSpecMatch,
          onSelected: (_) => onChanged(kSpecMatch),
        ),
        ChoiceChip(
          label: Text(_L10n.libraryFilterMatchAny),
          selected: current == kSpecMatchAny,
          onSelected: (_) => onChanged(kSpecMatchAny),
        ),
      ],
    );
  }

  /// Секция чипсов одного поля: выбранное уходит в правило узла.
  Widget _chipSection(
    BuildContext context,
    String title,
    List<({String value, String label})> options,
    Set<String> chosen, {
    String? emptyText,
    String? errorText,
  }) {
    return _section(
      context,
      title,
      errorText != null
          ? _errorText(context, errorText)
          : _chipGroup(
              context,
              options: options,
              chosen: chosen,
              emptyText: emptyText,
              onSelected: (String value, bool on) => _changed(() {
                if (on) {
                  chosen.add(value);
                } else {
                  chosen.remove(value);
                }
              }),
            ),
    );
  }

  Widget _ratingChips(LibraryFilterNode node) => Wrap(
        spacing: kMetrics.s2,
        runSpacing: kMetrics.s2,
        children: <Widget>[
          ChoiceChip(
            label: Text(_L10n.libraryFilterAny),
            selected: node.ratingMin == null,
            onSelected: (_) => _changed(() => node.ratingMin = null),
          ),
          for (final int value in kRatingValues)
            ChoiceChip(
              label: Text('$value'),
              selected: node.ratingMin == value,
              onSelected: (_) => _changed(() =>
                  node.ratingMin = node.ratingMin == value ? null : value),
            ),
        ],
      );

  Widget _watchedChips(LibraryFilterNode node) => Wrap(
        spacing: kMetrics.s2,
        runSpacing: kMetrics.s2,
        children: <Widget>[
          for (final String value in kWatchedValues)
            ChoiceChip(
              label: Text(switch (value) {
                'yes' => _L10n.libraryFilterWatchedYes,
                'no' => _L10n.libraryFilterWatchedNo,
                _ => _L10n.libraryFilterWatchedAny,
              }),
              selected: node.watched == value,
              onSelected: (_) => _changed(() => node.watched = value),
            ),
        ],
      );

  /// Поля одного узла (верхний уровень или группа) - те же правила формы.
  /// Свободный текст верхнего уровня держит контроллеры диалога, у группы -
  /// TextFormField: поля групп не правятся извне, а ключ узла держит текст
  /// при перестройке и сдвиге после удаления группы.
  List<Widget> _nodeSections(
    BuildContext context,
    LibraryFilterNode node,
    DialogTrap trap, {
    required bool root,
  }) {
    return <Widget>[
      _chipSection(
        context,
        _L10n.libraryFilterMediaTitle,
        <({String value, String label})>[
          for (final String value in kMediaTypeOrder)
            (value: value, label: kMediaTypeLabels[value] ?? value),
        ],
        node.mediaTypes,
      ),
      _chipSection(context, _L10n.libraryFilterPlatformTitle, _platformOptions(),
          node.platforms,
          emptyText: _L10n.libraryFilterNoPlatforms, errorText: _platformsError),
      _chipSection(context, _L10n.libraryFilterStorageTitle, _storageOptions(),
          node.storages, emptyText: _L10n.videoCardNoStoragesText),
      _chipSection(
        context,
        _L10n.colStatus,
        <({String value, String label})>[
          for (final String value in kStatusOrder)
            (value: value, label: kStatusLabels[value] ?? value),
        ],
        node.statuses,
      ),
      _chipSection(context, _L10n.libraryFilterPlatformTagsTitle, _tagOptions(),
          node.platformTags,
          emptyText: _L10n.libraryFilterNoTags, errorText: _tagsError),
      _section(
        context,
        _L10n.libraryFilterLocalTagsTitle,
        root
            ? TextField(
                key: const Key('library-filter-local-tags'),
                controller: _localTags,
                focusNode: trap.node('localTags'),
                decoration: InputDecoration(
                  hintText: _L10n.libraryFilterLocalTagsHint,
                  border: const OutlineInputBorder(),
                ),
                onChanged: (String raw) => _changed(() {
                  node.localTags
                    ..clear()
                    ..addAll(splitTags(raw));
                }),
              )
            : TextFormField(
                key: ObjectKey((node, 'local-tags')),
                initialValue: node.localTags.join(', '),
                decoration: InputDecoration(
                  hintText: _L10n.libraryFilterLocalTagsHint,
                  border: const OutlineInputBorder(),
                ),
                onChanged: (String raw) => _changed(() {
                  node.localTags
                    ..clear()
                    ..addAll(splitTags(raw));
                }),
              ),
      ),
      _section(context, _L10n.libraryFilterRatingTitle, _ratingChips(node)),
      _section(context, _L10n.libraryFilterWatchedTitle, _watchedChips(node)),
      _section(
        context,
        _L10n.libraryFilterQueryTitle,
        root
            ? TextField(
                key: const Key('library-filter-query'),
                controller: _query,
                focusNode: trap.node('query'),
                decoration: InputDecoration(
                  hintText: _L10n.libraryFilterQueryHint,
                  border: const OutlineInputBorder(),
                ),
                onChanged: (String value) =>
                    _changed(() => node.query = value),
              )
            : TextFormField(
                key: ObjectKey((node, 'query')),
                initialValue: node.query,
                decoration: InputDecoration(
                  hintText: _L10n.libraryFilterQueryHint,
                  border: const OutlineInputBorder(),
                ),
                onChanged: (String value) =>
                    _changed(() => node.query = value),
              ),
      ),
    ];
  }

  /// Карточка группы: заголовок, её match, удаление и те же секции полей.
  Widget _groupCard(BuildContext context, int index,
      LibraryFilterNode group, DialogTrap trap) {
    final ThemeData theme = Theme.of(context);
    return Container(
      key: ValueKey<String>('library-filter-group-$index'),
      margin: EdgeInsets.only(bottom: kMetrics.s3),
      padding: EdgeInsets.all(kMetrics.s2),
      decoration: BoxDecoration(
        border: Border.all(color: theme.colorScheme.outlineVariant),
        borderRadius: BorderRadius.circular(kMetrics.r2),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            children: <Widget>[
              Expanded(
                child: Text('${_L10n.libraryFilterGroupTitlePrefix}${index + 1}',
                    style: theme.textTheme.labelLarge),
              ),
              IconButton(
                tooltip: _L10n.libraryFilterGroupRemoveLabel,
                onPressed: () =>
                    _changed(() => _filter.groups.remove(group)),
                icon: const Icon(Icons.delete_outline),
              ),
            ],
          ),
          _section(
            context,
            _L10n.libraryFilterGroupMatchTitle,
            _matchChips(group.match,
                (String value) => _changed(() => group.match = value)),
          ),
          ..._nodeSections(context, group, trap, root: false),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final bool editing = widget.library != null;
    return DialogScaffold(
        title: editing ? _L10n.libraryFilterEditTitle : _L10n.libraryFilterCreateTitle,
        exitName: 'decline',
        showExitIcon: false,
        onExit: () => Navigator.of(context).pop(),
        body: (BuildContext context, DialogTrap trap) => <Widget>[
          TextField(
            key: const Key('library-filter-name'),
            controller: _name,
            focusNode: trap.node('name'),
            decoration: InputDecoration(
              labelText: _L10n.colTitle,
              hintText: _L10n.libraryFilterNameHint,
              border: const OutlineInputBorder(),
            ),
          ),
          SizedBox(height: kMetrics.s3),
          _previewLine(context),
          if (_filter.otherRuleCount > 0)
            Padding(
              padding: EdgeInsets.only(top: kMetrics.s1),
              child: _muted(context,
                  '${_L10n.libraryFilterOtherRulesPrefix}${_filter.otherRuleCount}'),
            ),
          Divider(color: theme.colorScheme.outlineVariant),
          _section(
            context,
            _L10n.libraryFilterMatchTitle,
            _matchChips(
              _filter.match,
              (String value) => _changed(() => _filter.match = value),
            ),
          ),
          ..._nodeSections(context, _filter.root, trap, root: true),
          for (int index = 0; index < _filter.groups.length; index++)
            _groupCard(context, index, _filter.groups[index], trap),
          Align(
            alignment: Alignment.centerLeft,
            child: OutlinedButton.icon(
              onPressed: () =>
                  _changed(() => _filter.groups.add(LibraryFilterNode())),
              icon: const Icon(Icons.add),
              label: Text(_L10n.libraryFilterGroupAddLabel),
            ),
          ),
          SizedBox(height: kMetrics.s3),
          if (_notice != null) dialogNotice(context, _notice!),
        ],
        actions: (BuildContext context, DialogTrap trap) => <Widget>[
          if (editing)
            OutlinedButton(
              focusNode: trap.node('delete'),
              style: OutlinedButton.styleFrom(
                  foregroundColor: theme.colorScheme.error),
              onPressed: _busy ? null : _delete,
              child: Text(_L10n.libraryFilterDeleteLabel),
            ),
          FilledButton(
            focusNode: trap.node('accept'),
            onPressed: _busy ? null : _save,
            child: Text(_L10n.libraryFilterSaveLabel),
          ),
          OutlinedButton(
            focusNode: trap.node('decline'),
            onPressed: () => Navigator.of(context).pop(),
            child: Text(_L10n.btnStop),
          ),
        ],
    );
  }
}

/// Разрушительный диалог удаления медиатеки по механизму §3.8: заголовок и
/// тело называют имя и N подходящих строк, галка обязательна, «Принять» до
/// неё неактивна, вход - «Отклонить».
class LibraryDeleteDialog extends StatefulWidget {
  const LibraryDeleteDialog({super.key, required this.name, this.total});

  final String name;

  /// Сколько строк подходит фильтру; null - счётчик не прочитан, N не
  /// выдумывается нулём (§8).
  final int? total;

  @override
  State<LibraryDeleteDialog> createState() => _LibraryDeleteDialogState();
}

class _LibraryDeleteDialogState extends State<LibraryDeleteDialog> {
  bool _checked = false;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final String count = widget.total == null
        ? _L10n.libraryFilterCountPending
        : pluralRows(widget.total!);
    return DialogScaffold(
      title: '${_L10n.libraryFilterDeleteTitlePrefix}${widget.name}'
          '$kFilterDeleteTitleSuffix',
      exitName: 'decline',
      showExitIcon: false,
      onExit: () => Navigator.of(context).pop(false),
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        Text('${_L10n.libraryFilterDeleteBodyPrefix}$count$kFilterDeleteBodyTail',
            style: theme.textTheme.bodySmall),
        SizedBox(height: kMetrics.s3),
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Checkbox(
              value: _checked,
              focusNode: trap.node('check'),
              onChanged: (bool? value) =>
                  setState(() => _checked = value ?? false),
            ),
            Expanded(
              child: Text(_L10n.libraryFilterDeleteCheck,
                  style: theme.textTheme.bodySmall),
            ),
          ],
        ),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        FilledButton(
          focusNode: trap.node('accept'),
          onPressed: _checked ? () => Navigator.of(context).pop(true) : null,
          child: Text(_L10n.bulkBarAcceptLabel),
        ),
        OutlinedButton(
          focusNode: trap.node('decline'),
          onPressed: () => Navigator.of(context).pop(false),
          child: Text(_L10n.bulkBarDeclineLabel),
        ),
      ],
    );
  }
}
