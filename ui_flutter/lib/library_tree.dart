/// Дерево библиотеки и панель папки (W6).
///
/// Канон: `renderTree`/`updateCollectionBar`/`bindCollections` в ui_src/app.js
/// (2805-2984), `col-bar` в ui_src/index.html (204-216), снимок `poll.tree` -
/// app/api/core.py: poll -> repo.tree (app/repo.py:1171-1221), права целей -
/// app/http/scopes.py (collection_create/rename/delete/edit - sources).
///
/// Область списка - тот же `state.scope` канона (`{"type": ..., "id": ...}`,
/// app.js:44): выбор узла отдаётся хозяину экрана, и `list_videos` получает её
/// аргументом `scope` (app/repo.py: list_videos).
///
/// Расхождения формы названы, а не подменены:
/// - `aria-current` канона (index.html:879-880): в семантике Flutter такого
///   флага нет - текущая область передаётся `Semantics.selected`;
/// - дерево живёт компактной полосой над списком (канон держит его боковой
///   колонкой `.tree`, app.css:553-560): список не теряет ни ширину, ни
///   раскладку строк на узком окне; полоса ограничена [kTreePanelMaxHeight]
///   и прокручивается сама;
/// - группа медиатек: сервер отдаёт `tree.libraries` только узлами навигации
///   (id/name/preset - app/repo.py: tree), а счётчики и ошибки фильтра - из
///   libraries_list (полоса чипсов, единственный источник COUNT); браузерный
///   канон этой ревизии группу не рисует - она построена здесь, подпись
///   «Медиатеки» клиентская (названо в таблицах mirror-стража);
/// - «В коллекцию…» канона (диалог выбора папки, app.js:2908-2942)
///   построена диалогом [CollectionPickDialog]: список папок и поле «номер
///   или новое имя» - номер берёт существующую, иное имя создаёт новую,
///   затем `collection_edit {id, add}`;
/// - «Скачать всё» и «Операции…» панели папки канона (index.html:210-213)
///   построены: выкачка идёт `bulk_download` с `{collection_id, storage_id}`
///   (сервер сам разворачивает папку в строки - app/api/bulk.py), операции -
///   тем же `BulkDialog` с папкой-целью.
library;

import 'dart:typed_data';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'bulk_bar.dart'
    show pluralRows, kAcceptLabel, kDeclineLabel, kStorageLabel;
import 'dialog_trap.dart';
import 'motion.dart';
import 'neumorphism.dart';
import 'theme.dart';
import 'tiles.dart' show decodeThumbDataUri;
import 'video_card.dart' show kNoStoragesText, storageLabel;

/// Ключ дерева в снимке poll: app/api/core.py: poll -> heavy["tree"].
const String kTreeKey = 'tree';

/// Подпись навигации дерева: `aria-label="Область библиотеки"` (index.html:91).
const String kTreeAria = 'Область библиотеки';

/// Типы областей в том порядке, в котором их принимает сервер:
/// `scope` app/repo.py: list_videos (pool - дефолт без ветки, дальше ветки
/// if/elif в порядке исходника).
const List<String> kScopeTypes = <String>[
  'pool', 'channel', 'playlist', 'collection', 'library',
];

/// Ключи снимка `repo.tree` (app/repo.py: tree): pool, channels, playlists,
/// playlists_all, collections, libraries.
const List<String> kTreeKeys = <String>[
  'pool', 'channels', 'playlists', 'playlists_all', 'collections', 'libraries',
];

/// Подписи групп и узлов - строки `renderTree` (ui_src/app.js:2805-2842).
const String kTreePoolLabel = 'Пул';
const String kTreeChannelsLabel = 'Каналы';
const String kTreePlaylistsLabel = 'Плейлисты';
const String kTreeCollectionsLabel = 'Коллекции';
const String kTreeLibrariesLabel = 'Медиатеки';
const String kTreeNoChannels = 'нет каналов';
const String kTreeNoPlaylists = 'нет плейлистов';
const String kTreeNoCollections = 'нет коллекций';
const String kTreeNoLibraries = 'нет медиатек';
const String kTreeUnnamed = 'Без названия';

/// Глифы узлов - те же, что `item(...)` канона (📥 ▶ ☰ 📁); у медиатек канона
/// нет - глиф выбран клиентом (названо в шапке файла).
const String kTreePoolIcon = '📥';
const String kTreeChannelIcon = '▶';
const String kTreePlaylistIcon = '☰';
const String kTreeCollectionIcon = '📁';
const String kTreeLibraryIcon = '📚';

/// Размер круглого аватара канала: 24 px (kMetrics.s6) - верх задания
/// 20-24, строка дерева выше не растёт.
const double kTreeAvatarSize = 24;

/// Полоса медиатек над списком - быстрый переход в область медиатеки.
/// Канон этой ревизии её не рисует (медиатеки в браузере - только узлы
/// дерева), поэтому подписи полосы клиентские и названы в таблицах
/// mirror-стража. «Все» снимает фильтр медиатеки (область пула), чипс
/// медиатеки открывает её scope - тот же `state.scope`, что у дерева,
/// поэтому полоса и дерево не расходятся.
const String kChipsAria = 'Медиатеки';
const String kChipsAll = 'Все';

/// Цели полосы: «+ медиатека» открывает редактор новой медиатеки,
/// «Редактировать» - фильтр выбранной (у канона полосы нет; подписи
/// клиентские и названы в таблицах mirror-стража).
const String kChipsCreate = '+ медиатека';
const String kChipsEdit = 'Редактировать';

/// Непрочитанный список медиатек называет источник и не притворяется пустым
/// (§8); отказ сервера печатается его текстом после префикса.
const String kLibrariesUnread =
    'медиатеки не прочитаны - жду ответа сервера (libraries_list)';
const String kLibrariesRefusedPrefix = 'медиатеки не прочитаны: ';

/// Непрочитанное дерево называет источник и не притворяется пустыми группами
/// (§8: молчание не читается ответом).
const String kTreeUnread =
    'дерево не прочитано - жду ответ сервера (poll поле tree)';

/// Поле группы, которого нет в снимке: тоже непрочитанное, а не «нет строк».
const String kTreeFieldUnreadPrefix = 'поле не прочитано: poll tree.';

/// Высота полосы дерева: канон не задаёт числа (сайдбар тянется по окну),
/// это мера клиента для компактной полосы с собственной прокруткой.
const double kTreePanelMaxHeight = 220;

/// Право операций папки: app/http/scopes.py - SCOPE_OF collection_create/
/// collection_rename/collection_delete/collection_edit = sources.
const String kCollectionScope = 'sources';

/// Цели панели папки - методы app/api/library.py.
const List<String> kCollectionTargets = <String>[
  'collection_create', 'collection_rename', 'collection_delete',
  'collection_edit',
];

/// Подписи панели папки и диалогов: строки ui_src/app.js и ui_src/index.html
/// (сверяются mirror-стражем), клиентские подписи названы там же.
const String kCollectionTitlePrefix = 'Папка «';
const String kCollectionTitleSuffix = '» · ';
const String kCollectionCountPending = 'счётчик не прочитан';
const String kCollectionCreateTip = 'Новая папка (можно из видео разных площадок)';
const String kCollectionCreatePrompt = 'Имя новой коллекции:';
const String kCollectionRenamePrompt = 'Новое имя папки:';
const String kCollectionRenameLabel = 'Переименовать…';
const String kCollectionDeleteLabel = 'Удалить папку';
const String kCollectionRemoveLabel = 'Убрать из папки';
const String kCollectionAddSelected = 'Добавить выбранные';
const String kCollectionCreateAccept = 'Создать';
const String kCollectionRenameAccept = 'Переименовать';
const String kCollectionDeleteTitlePrefix = 'Удалить папку «';
const String kCollectionDeleteTitleSuffix = '»?';
const String kCollectionDeleteBodyHead = 'Убираются только связи папки (';
const String kCollectionDeleteBodyTail =
    '): строки видео и файлы на диске НЕ трогаются. Папку можно создать '
    'снова - «В коллекцию…»\nили «Операции…» вернут связи выбранным строкам.';
const String kCollectionDeleteCheck =
    'Подтверждаю: убрать папку (строки и файлы остаются)';
const String kCollectionAddedPrefix = 'Добавлено в папку: ';
const String kCollectionRemovedPrefix = 'Убрано из папки: ';
const String kCollectionCreatedPrefix = 'Коллекция создана: ';
const String kCollectionRenamedPrefix = 'Папка переименована: ';
const String kCollectionDeleted = 'Папка удалена - область снова «Пул»';
const String kCollectionDeleteCancelled = 'Удаление папки отменено';
const String kCollectionNoSelection = 'Сначала выделите строки';

/// Цели панели папки - строки `col-bar` (ui_src/index.html:210-215) и
/// `sel-collect` (180-181), сверяются mirror-стражем.
const String kCollectionDownloadAllLabel = 'Скачать всё';
const String kCollectionOpsLabel = 'Операции…';
const String kCollectionAddToLabel = 'В коллекцию…';

/// Диалог выбора папки - тот же prompt канона `collectAdd`
/// (ui_src/app.js:2932-2936): список существующих папок строкой
/// «N) имя (строк)» и поле «номер или новое имя».
const String kCollectExistingPrefix = 'Существующие папки:';
const String kCollectPromptHint = 'Введите номер или новое имя:';
const String kCollectNoFoldersHint = 'Папок пока нет - введите имя новой:';

/// Клиентские подписи диалога выбора папки (у prompt канона их нет):
/// кнопка добавления и отказ чтения списка - текст сервера после префикса.
const String kCollectPickAccept = 'Добавить';
const String kCollectUnreadPrefix = 'папки не прочитаны: ';

/// Ключ области для сверки: канон сравнивает `JSON.stringify(state.scope)`
/// (ui_src/app.js:2808), здесь тип и id строкой - полей у области два и
/// порядок ключей не важен.
String scopeKey(Map<String, Object?> scope) =>
    '${scope['type'] ?? ''}:${scope['id'] ?? ''}';

/// Область из типа и id - та же форма, что `state.scope` канона: id только у
/// конкретной области (пул живёт без id).
Map<String, Object?> scopeOf(String type, [Object? id]) =>
    <String, Object?>{'type': type, 'id': ?id};

int? _int(Object? value) => value is num ? value.toInt() : null;

Map<String, Object?>? _map(Object? raw) =>
    raw is Map ? Map<String, Object?>.from(raw) : null;

String _name(Object? raw) =>
    raw is String && raw.isNotEmpty ? raw : kTreeUnnamed;

/// Поле строки канала в repo.tree: у профиля есть аватар (контракт с
/// бэкендом `has_avatar`). Имя поля живёт здесь, а не разбросано по дереву.
bool _hasAvatar(Map<String, Object?> channel) => channel['has_avatar'] == true;

/// Дерево областей библиотеки: пул, каналы (площадки), плейлисты, коллекции
/// (папки) и медиатеки - ровно то, что отдаёт `poll.tree`.
///
/// Непрочитанное дерево (`tree == null`) называется текстом; отсутствующее
/// поле группы - тоже непрочитанное, а не «нет строк»; пустая группа
/// называется канонной подписью. Выбор узла отдаётся [onScope].
class LibraryTree extends StatelessWidget {
  const LibraryTree({
    super.key,
    required this.tree,
    required this.scope,
    required this.onScope,
    required this.onCreate,
    required this.facade,
    this.access,
    this.libraries,
  });

  /// Снимок poll.tree; null - ещё не прочитан.
  final Map<String, Object?>? tree;

  /// Строки `libraries_list` (id, name, total, error) - единственный источник
  /// счётчиков и ошибок медиатек: дерево отдаёт только узлы навигации
  /// (id/name/preset). null - ответ ещё не прочитан: счётчик не выдумывается
  /// нулём (§8).
  final List<Map<String, Object?>>? libraries;

  /// Текущая область списка (канон `state.scope`) - активный узел.
  final Map<String, Object?> scope;

  final ValueChanged<Map<String, Object?>> onScope;

  /// «+» заголовка коллекций: создать папку (право sources подписывает
  /// хозяин экрана до вызова).
  final VoidCallback onCreate;

  /// Фасад окна: аватары каналов спрашиваются той же целью
  /// (`get_channel_avatar`), что и остальные данные.
  final Facade facade;

  /// Права ключа: аватар читается под правом read; null - права ещё не
  /// прочитаны, и аватар ждёт, оставаясь глифом.
  final Access? access;

  Widget _muted(BuildContext context, String text) {
    final ThemeData theme = Theme.of(context);
    return Padding(
      padding: EdgeInsets.symmetric(
          horizontal: kMetrics.s2, vertical: kMetrics.s1),
      child: Text(text,
          style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.onSurfaceVariant)),
    );
  }

  /// Строка libraries_list узла медиатеки: счётчик и ошибка фильтра живут
  /// только там (дерево - навигация без COUNT); неизвестный id - null, и
  /// счётчик не выдумывается нулём.
  Map<String, Object?>? _libraryRow(int? id) {
    final List<Map<String, Object?>>? rows = libraries;
    if (rows == null || id == null) return null;
    for (final Map<String, Object?> row in rows) {
      if (_int(row['id']) == id) return row;
    }
    return null;
  }

  /// Узлы группы: отсутствующее поле названо непрочитанным, пустой список -
  /// канонной подписью «нет …», иначе по узлу на строку.
  List<Widget> _section(
    BuildContext context,
    Map<String, Object?> snapshot,
    String key,
    String emptyText,
    Widget Function(Map<String, Object?> node) item,
  ) {
    final Object? raw = snapshot[key];
    if (raw is! List) {
      return <Widget>[_muted(context, '$kTreeFieldUnreadPrefix$key')];
    }
    if (raw.isEmpty) return <Widget>[_muted(context, emptyText)];
    return <Widget>[
      for (final Object? node in raw)
        if (node is Map) item(Map<String, Object?>.from(node)),
    ];
  }

  Widget _item({
    required Map<String, Object?> entry,
    required String icon,
    required String label,
    int? total,
    int? done,
    String? error,
    int? channelId,
    bool hasAvatar = false,
  }) {
    final String count = (error != null && error.isNotEmpty)
        ? '!'
        : total == null
            ? ''
            : done != null && done != total
                ? '$done/$total'
                : '$total';
    return _TreeRow(
      // Стабильный ключ узла: снимок poll приходит новым Map, но элемент
      // узла остаётся тем же - состояние аватара не теряется.
      key: ValueKey<String>('tree-${scopeKey(entry)}'),
      entry: entry,
      icon: icon,
      label: label,
      count: count,
      active: scopeKey(entry) == scopeKey(scope),
      error: error,
      channelId: channelId,
      hasAvatar: hasAvatar,
      facade: facade,
      access: access,
      onScope: onScope,
    );
  }

  @override
  Widget build(BuildContext context) {
    final Map<String, Object?>? snapshot = tree;
    final Widget body;
    if (snapshot == null) {
      body = _muted(context, kTreeUnread);
    } else {
      final Map<String, Object?> pool =
          _map(snapshot['pool']) ?? const <String, Object?>{};
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          _item(
              entry: scopeOf('pool'),
              icon: kTreePoolIcon,
              label: kTreePoolLabel,
              total: _int(pool['total'])),
          _TreeGroup(
            key: const ValueKey<String>('tree-group-channels'),
            label: kTreeChannelsLabel,
            children: _section(context, snapshot, 'channels', kTreeNoChannels,
                (Map<String, Object?> ch) => _item(
                    entry: scopeOf('channel', ch['id']),
                    icon: kTreeChannelIcon,
                    label: _name(ch['title']),
                    total: _int(ch['total']),
                    done: _int(ch['downloaded']),
                    channelId: _int(ch['id']),
                    hasAvatar: _hasAvatar(ch))),
          ),
          _TreeGroup(
            key: const ValueKey<String>('tree-group-playlists'),
            label: kTreePlaylistsLabel,
            children: _section(context, snapshot, 'playlists', kTreeNoPlaylists,
                (Map<String, Object?> pl) => _item(
                    entry: scopeOf('playlist', pl['id']),
                    icon: kTreePlaylistIcon,
                    label: _name(pl['title']),
                    total: _int(pl['total']),
                    done: _int(pl['downloaded']))),
          ),
          _TreeGroup(
            key: const ValueKey<String>('tree-group-collections'),
            label: kTreeCollectionsLabel,
            // «+» живёт в заголовке группы и остаётся доступным свёрнутой:
            // создание папки не зависит от раскрытия списка. Это контрол кита
            // (своя выпуклая поверхность и состояния), а не Material-иконка:
            // чернила Material под непрозрачной плоскостью не видны.
            trailing: NeumorphicIconButton(
              icon: Icons.add,
              label: kCollectionCreateTip,
              onTap: onCreate,
            ),
            children: _section(
                context, snapshot, 'collections', kTreeNoCollections,
                (Map<String, Object?> c) => _item(
                    entry: scopeOf('collection', c['id']),
                    icon: kTreeCollectionIcon,
                    label: _name(c['name']),
                    total: _int(c['total']))),
          ),
          _TreeGroup(
            key: const ValueKey<String>('tree-group-libraries'),
            label: kTreeLibrariesLabel,
            children: _section(context, snapshot, 'libraries', kTreeNoLibraries,
                (Map<String, Object?> lib) {
              // Узел читает только навигацию (id/name); счётчик и ошибка
              // фильтра - строка libraries_list, а не снимок дерева.
              final Map<String, Object?>? row = _libraryRow(_int(lib['id']));
              final Object? error = row?['error'];
              return _item(
                  entry: scopeOf('library', lib['id']),
                  icon: kTreeLibraryIcon,
                  label: _name(lib['name']),
                  total: _int(row?['total']),
                  error: error is String ? error : null);
            }),
          ),
        ],
      );
    }
    return Semantics(
      container: true,
      label: kTreeAria,
      // Одна плоскость на всю панель: тень держит сама панель, а не каждая
      // строка (docs/DESIGN-NEOMORPHISM.md §5.7 - тень на 120 строках дорога).
      child: NeumorphicSurface(
        depth: NeumorphicDepth.raised,
        radius: BorderRadius.circular(kMetrics.r3),
        child: SingleChildScrollView(
          padding: EdgeInsets.all(kMetrics.s2),
          child: body,
        ),
      ),
    );
  }
}

/// Кольцо фокуса строки/заголовка: зазор --bg и кольцо --focus снаружи, как
/// у контролов кита (`_withFocusRing` в neumorphism.dart). Место под кольцо
/// занято всегда - фокус не двигает раскладку и не «прыгает» по строкам.
Widget _focusRing(BuildContext context, Widget child,
    {required bool focused, required double radius, Key? ringKey}) {
  final ({Color gap, Color ring, double gapWidth, double ringWidth}) focus =
      focusRing(themeIdOf(context));
  return Container(
    key: ringKey,
    padding: EdgeInsets.all(focus.gapWidth),
    decoration: focused
        ? BoxDecoration(
            color: focus.gap,
            borderRadius: BorderRadius.circular(radius + focus.gapWidth),
            border: Border.all(color: focus.ring, width: focus.ringWidth),
          )
        : null,
    child: child,
  );
}

/// Строка дерева: плоская (без тени), как строка таблицы
/// (docs/DESIGN-NEOMORPHISM.md §1.3) - состояния несут фон, граница и кольцо,
/// а не глубина. hover и selected меняют заливку, фокус рисует двухцветное
/// кольцо снаружи (§5.2); тень на сотнях строк не появляется вообще.
///
/// Аватар канала живёт в [ChannelAvatar] со своим ключом: состояния строки
/// не трогают его кэш, а стабильный ключ `tree-<область>` держит элемент
/// между тиками poll.
class _TreeRow extends StatefulWidget {
  const _TreeRow({
    super.key,
    required this.entry,
    required this.icon,
    required this.label,
    required this.count,
    required this.active,
    required this.facade,
    required this.access,
    required this.onScope,
    this.error,
    this.channelId,
    this.hasAvatar = false,
  });

  final Map<String, Object?> entry;
  final String icon;
  final String label;
  final String count;
  final bool active;
  final Facade facade;
  final Access? access;
  final ValueChanged<Map<String, Object?>> onScope;
  final String? error;
  final int? channelId;
  final bool hasAvatar;

  @override
  State<_TreeRow> createState() => _TreeRowState();
}

class _TreeRowState extends State<_TreeRow> {
  final FocusNode _focus = FocusNode();
  bool _hovered = false;
  bool _focused = false;

  @override
  void dispose() {
    _focus.dispose();
    super.dispose();
  }

  void _open() => widget.onScope(Map<String, Object?>.from(widget.entry));

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final String themeId = themeIdOf(context);
    final BorderRadius radius = BorderRadius.circular(kMetrics.r1);
    final Color? fill = widget.active
        ? roleColor(themeId, 'selected')
        : _hovered
            ? roleColor(themeId, 'hover')
            : null;
    Widget row = Semantics(
      button: true,
      // Эквивалент aria-current канона: отдельного флага в семантике Flutter
      // нет - AT читает «выбрано» (расхождение названо в шапке файла).
      selected: widget.active,
      label:
          widget.count.isEmpty ? widget.label : '${widget.label}, ${widget.count}',
      // Узел назван целиком, как строка списка (§3.1): подписи детей не
      // дописываются к имени кнопки.
      excludeSemantics: true,
      onTap: _open,
      child: InkWell(
        focusNode: _focus,
        onTap: _open,
        onHover: (bool hovered) {
          if (_hovered == hovered) return;
          setState(() => _hovered = hovered);
        },
        onFocusChange: (bool focused) {
          if (_focused == focused) return;
          setState(() => _focused = focused);
        },
        hoverColor: Colors.transparent,
        focusColor: Colors.transparent,
        highlightColor: Colors.transparent,
        borderRadius: radius,
        child: Container(
          padding: EdgeInsets.symmetric(
              horizontal: kMetrics.s2, vertical: kMetrics.s1),
          decoration: BoxDecoration(
            color: fill,
            border: widget.active
                ? Border(
                    left: BorderSide(
                        color: roleColor(themeId, 'accent'),
                        width: kMetrics.focusRingGap))
                : null,
            borderRadius: radius,
          ),
          child: Row(
            children: <Widget>[
              if (widget.channelId != null && widget.hasAvatar)
                ChannelAvatar(
                  key: ValueKey<String>(
                      'channel-avatar-${widget.channelId}'),
                  facade: widget.facade,
                  channelId: widget.channelId!,
                  access: widget.access,
                )
              else
                Text(widget.icon, style: theme.textTheme.bodySmall),
              SizedBox(width: kMetrics.s2),
              Expanded(
                child: Text(widget.label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.bodySmall),
              ),
              if (widget.count.isNotEmpty)
                Text(widget.count,
                    style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant)),
            ],
          ),
        ),
      ),
    );
    row = _focusRing(context, row,
        focused: _focused,
        radius: kMetrics.r1,
        ringKey: ValueKey<String>('tree-focus-${scopeKey(widget.entry)}'));
    final String? error = widget.error;
    if (error != null && error.isNotEmpty) {
      // Ошибка медиатеки (битый фильтр) - подсказка узла, а не молчание.
      row = Tooltip(message: error, child: row);
    }
    return row;
  }
}

/// Порог анимации раскрытия: короткие группы - анимированно, длинные -
/// мгновенно (docs/DESIGN-MOTION.md §3.2: «длиннее ~20 строк»).
const int _kTreeAnimateRows = 20;

/// Группа дерева: заголовок - неоморфная секция, содержимое - AnimatedSize.
///
/// Заголовок вдавлен, когда группа раскрыта (это открытая секция с
/// содержимым), и выпуклый, когда свёрнута (снова цель, а не секция).
/// Смена глубины мгновенна: пара теней подменяется, а не интерполируется
/// (docs/DESIGN-MOTION.md §3.8). Анимируются только высота содержимого и
/// поворот шеврона; при reduced motion длительность - ноль, конечное
/// состояние наступает в одном кадре.
///
/// Содержимое свёрнутой группы остаётся в дереве (Offstage): State строк и
/// кэш аватара не теряются при сворачивании, но скрытое не рисуется, не
/// принимает ввод и не читается AT. ExcludeFocus убирает его из обхода Tab.
class _TreeGroup extends StatefulWidget {
  const _TreeGroup({
    super.key,
    required this.label,
    required this.children,
    this.trailing,
  });

  final String label;
  final List<Widget> children;
  final Widget? trailing;

  @override
  State<_TreeGroup> createState() => _TreeGroupState();
}

class _TreeGroupState extends State<_TreeGroup> {
  bool _expanded = true;
  bool _hovered = false;
  bool _focused = false;
  final FocusNode _focus = FocusNode();

  @override
  void dispose() {
    _focus.dispose();
    super.dispose();
  }

  void _toggle() => setState(() => _expanded = !_expanded);

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final String themeId = themeIdOf(context);
    final BorderRadius radius = BorderRadius.circular(kMetrics.r2);
    final Widget toggle = Semantics(
      button: true,
      expanded: _expanded,
      label: widget.label,
      excludeSemantics: true,
      onTap: _toggle,
      child: InkWell(
        focusNode: _focus,
        onTap: _toggle,
        onHover: (bool hovered) {
          if (_hovered == hovered) return;
          setState(() => _hovered = hovered);
        },
        onFocusChange: (bool focused) {
          if (_focused == focused) return;
          setState(() => _focused = focused);
        },
        hoverColor: Colors.transparent,
        focusColor: Colors.transparent,
        highlightColor: Colors.transparent,
        borderRadius: radius,
        child: Padding(
          padding: EdgeInsets.symmetric(
              horizontal: kMetrics.s2, vertical: kMetrics.s1),
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: kMetrics.targetMin),
            child: Row(
              children: <Widget>[
                AnimatedRotation(
                  turns: _expanded ? 0 : -0.25,
                  duration: motionOf(context, MotionName.fast),
                  curve: motionCurve(MotionCurve.standard),
                  child: Icon(Icons.expand_more,
                      size: kMetrics.s4,
                      color: theme.colorScheme.onSurfaceVariant),
                ),
                SizedBox(width: kMetrics.s1),
                Expanded(
                  child: Text(widget.label,
                      style: theme.textTheme.labelSmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant)),
                ),
              ],
            ),
          ),
        ),
      ),
    );
    Widget header = NeumorphicSurface(
      depth: _expanded ? NeumorphicDepth.inset : NeumorphicDepth.raised,
      radius: radius,
      color: _hovered ? roleColor(themeId, 'hover') : null,
      child: Row(
        children: <Widget>[
          Expanded(child: toggle),
          if (widget.trailing != null) widget.trailing!,
        ],
      ),
    );
    header = _focusRing(context, header,
        focused: _focused, radius: kMetrics.r2);
    // Длинная группа раскрывается без анимации высоты: кадр не тратится на
    // layout всего списка (docs/DESIGN-MOTION.md §3.2). Нулевая длительность
    // (reduced motion) тоже обходится без AnimatedSize: его контроллер не
    // должен перезапускаться из performLayout.
    final Duration reveal = widget.children.length > _kTreeAnimateRows
        ? Duration.zero
        : motionOf(context, MotionName.medium);
    Widget content = ExcludeFocus(
      excluding: !_expanded,
      child: Offstage(
        offstage: !_expanded,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: widget.children,
        ),
      ),
    );
    if (reveal > Duration.zero) {
      content = AnimatedSize(
        duration: reveal,
        curve: motionCurve(MotionCurve.emphasized),
        alignment: Alignment.topCenter,
        child: content,
      );
    }
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s2),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          header,
          content,
        ],
      ),
    );
  }
}

/// Круглый аватар канала из профиля: `get_channel_avatar {channel_id}` под
/// правом read. Запрос уходит только когда repo.tree назвал `has_avatar`
/// ([_hasAvatar]); ответ кэшируется на время жизни виджета (как обложки), а
/// отказ фасада и битый data-URI молча откатываются на глиф
/// [kTreeChannelIcon] - строка дерева остаётся целой, без красного экрана.
class ChannelAvatar extends StatefulWidget {
  const ChannelAvatar({
    super.key,
    required this.facade,
    required this.channelId,
    this.access,
    this.size = kTreeAvatarSize,
  });

  final Facade facade;
  final int channelId;

  /// Права ключа; null - ещё не прочитаны, аватар ждёт и остаётся глифом.
  final Access? access;

  final double size;

  @override
  State<ChannelAvatar> createState() => _ChannelAvatarState();
}

class _ChannelAvatarState extends State<ChannelAvatar> {
  Uint8List? _bytes;

  /// Ответ уже спрошен (успех или отказ) - второй запрос на то же дерево не
  /// уходит: кэш живёт, пока живёт строка.
  bool _asked = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant ChannelAvatar oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.channelId != widget.channelId) {
      _bytes = null;
      _asked = false;
      _load();
    } else if (!_asked && widget.access?.has('read') == true) {
      // Права прочитались позже первого кадра - догоняем один раз.
      _load();
    }
  }

  Future<void> _load() async {
    if (_asked || widget.access?.has('read') != true) return;
    _asked = true;
    try {
      final Map<String, Object?> res =
          await widget.facade.getChannelAvatar(widget.channelId);
      if (!mounted || res['ok'] != true) return;
      final Uint8List? bytes = decodeThumbDataUri(res['data']);
      if (bytes != null) setState(() => _bytes = bytes);
    } on Object {
      // Отказ фасада - тихий откат на глиф, без сообщения в строке.
    }
  }

  Widget _glyph(BuildContext context) => SizedBox(
        width: widget.size,
        height: widget.size,
        child: Center(
          child: Text(kTreeChannelIcon,
              style: Theme.of(context).textTheme.bodySmall),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final Uint8List? bytes = _bytes;
    if (bytes == null) return _glyph(context);
    // Аватар не декодирует полный кадр профиля: размер ячейки в физических
    // пикселях (логический размер × dpr), число не хардкодится.
    final int px = (widget.size * MediaQuery.devicePixelRatioOf(context)).round();
    return ClipOval(
      child: Image.memory(
        bytes,
        width: widget.size,
        height: widget.size,
        fit: BoxFit.cover,
        gaplessPlayback: true,
        cacheWidth: px,
        cacheHeight: px,
        errorBuilder: (_, _, _) => _glyph(context),
      ),
    );
  }
}

/// Полоса медиатек: «Все» и по чипсу на медиатеку из `libraries_list`.
///
/// Счётчик чипса - `total` строки (тот же COUNT фильтра, что отдаёт
/// libraries_list); ошибка фильтра медиатеки названа подсказкой, как у узла
/// дерева. Выбранный чипс - текущая область списка ([scope]): выбор в дереве
/// подсвечивает чипс, выбор чипса подсвечивает узел дерева.
class LibraryChips extends StatelessWidget {
  const LibraryChips({
    super.key,
    required this.libraries,
    required this.unread,
    required this.scope,
    required this.onScope,
    required this.onCreate,
    required this.onEdit,
  });

  /// Строки `libraries_list` (id, name, total, filter) или null - ответ ещё
  /// не прочитан (или отказ назван в [unread]).
  final List<Map<String, Object?>>? libraries;

  /// Причина отказа чтения `libraries_list` (текст сервера или названная
  /// причина); null - отказа нет, список ещё в пути.
  final String? unread;

  /// Текущая область списка - активный чипс.
  final Map<String, Object?> scope;

  final ValueChanged<Map<String, Object?>> onScope;

  /// «+ медиатека»: открыть редактор новой медиатеки (право `sources`
  /// подписывает хозяин экрана до цели).
  final VoidCallback onCreate;

  /// «Редактировать» выбранной медиатеки: строка libraries_list выбранной
  /// области отдаётся редактору (id, имя, сохранённый фильтр).
  final ValueChanged<Map<String, Object?>> onEdit;

  Widget _chip(
    BuildContext context, {
    required String label,
    required bool selected,
    required VoidCallback onTap,
    String? error,
  }) {
    final String themeId = themeIdOf(context);
    Widget chip = ChoiceChip(
      label: Text(label),
      selected: selected,
      // Та же роль выбранного, что у узла дерева: полоса и дерево
      // подсвечивают одну область одним цветом темы.
      selectedColor: roleColor(themeId, 'selected'),
      onSelected: (_) => onTap(),
      visualDensity: VisualDensity.compact,
    );
    if (error != null && error.isNotEmpty) {
      chip = Tooltip(message: error, child: chip);
    }
    return chip;
  }

  /// Подпись чипса: имя и счётчик строк; счётчика нет - только имя (ноль не
  /// выдумывается, §8).
  String _labelOf(Map<String, Object?> row) {
    final String name = _name(row['name']);
    final int? total = _int(row['total']);
    return total == null ? name : '$name · $total';
  }

  /// Строка libraries_list выбранной области: без неё редактор не знает
  /// сохранённого фильтра, и «Редактировать» не показывается (непрочитанное
  /// названо текстом полосы, а не пустой формой).
  Map<String, Object?>? _selectedOf(List<Map<String, Object?>>? items) {
    if (scope['type'] != 'library' || items == null) return null;
    final int? id = _int(scope['id']);
    if (id == null) return null;
    for (final Map<String, Object?> row in items) {
      if (_int(row['id']) == id) return row;
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final List<Map<String, Object?>>? items = libraries;
    final String? reason = unread;
    final Map<String, Object?>? selected = _selectedOf(items);
    return Semantics(
      container: true,
      label: kChipsAria,
      child: Padding(
        padding: EdgeInsets.symmetric(
            horizontal: kMetrics.s4, vertical: kMetrics.s1),
        child: Wrap(
          spacing: kMetrics.s2,
          runSpacing: kMetrics.s2,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: <Widget>[
            _chip(context,
                label: kChipsAll,
                selected: scope['type'] == 'pool',
                onTap: () => onScope(scopeOf('pool'))),
            if (items != null)
              for (final Map<String, Object?> row in items)
                _chip(context,
                    label: _labelOf(row),
                    selected: scope['type'] == 'library' &&
                        _int(row['id']) != null &&
                        _int(row['id']) == _int(scope['id']),
                    onTap: () => onScope(scopeOf('library', row['id'])),
                    error: row['error'] is String
                        ? row['error'] as String
                        : null)
            else
              Text(
                  reason == null
                      ? kLibrariesUnread
                      : '$kLibrariesRefusedPrefix$reason',
                  style: theme.textTheme.bodySmall?.copyWith(
                      color: reason == null
                          ? theme.colorScheme.onSurfaceVariant
                          : theme.colorScheme.error)),
            ActionChip(
              label: const Text(kChipsCreate),
              onPressed: onCreate,
              visualDensity: VisualDensity.compact,
            ),
            if (selected != null)
              ActionChip(
                label: const Text(kChipsEdit),
                onPressed: () => onEdit(selected),
                visualDensity: VisualDensity.compact,
              ),
          ],
        ),
      ),
    );
  }
}

/// Панель открытой папки (канон `col-bar` + папочные цели `sel-bar`):
/// заголовок «Папка «имя» · N строк», хранилище выкачки и операции над
/// папкой - канонный ряд `col-bar` («Скачать всё», «Операции…», «Убрать из
/// папки») плюс «В коллекцию…» и формы панели выделения.
///
/// Кнопки не гаснут по праву: право подписывает хозяин экрана до вызова и
/// называет отказ текстом (тот же договор access.dart, что у панели
/// выделения) - вызов без права не уходит на сервер молча.
class CollectionBar extends StatelessWidget {
  const CollectionBar({
    super.key,
    required this.title,
    required this.storages,
    required this.storageId,
    required this.onStorage,
    required this.onDownloadAll,
    required this.onBulk,
    required this.onCollect,
    required this.onAddSelected,
    required this.onRemoveSelected,
    required this.onRename,
    required this.onDelete,
  });

  final String title;

  /// Хранилища выкачки папки - тот же `storages_list`, что у панели
  /// выделения (`col-storage` канона index.html:206-208).
  final List<Map<String, Object?>> storages;
  final String storageId;
  final ValueChanged<String?> onStorage;

  final VoidCallback onDownloadAll;
  final VoidCallback onBulk;
  final VoidCallback onCollect;
  final VoidCallback onAddSelected;
  final VoidCallback onRemoveSelected;
  final VoidCallback onRename;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final List<DropdownMenuItem<String>> items = <DropdownMenuItem<String>>[
      if (storages.isEmpty)
        const DropdownMenuItem<String>(value: '', child: Text(kNoStoragesText))
      else
        for (final Map<String, Object?> storage in storages)
          DropdownMenuItem<String>(
              value: '${storage['id']}', child: Text(storageLabel(storage))),
    ];
    final String chosen =
        storages.any((Map<String, Object?> s) => '${s['id']}' == storageId)
            ? storageId
            : (storages.isEmpty ? '' : '${storages.first['id']}');
    return NeumorphicSurface(
      depth: NeumorphicDepth.raised,
      radius: BorderRadius.circular(kMetrics.r3),
      padding: EdgeInsets.symmetric(
          horizontal: kMetrics.s4, vertical: kMetrics.s2),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Semantics(
            header: true,
            child: Text(title, style: theme.textTheme.titleSmall),
          ),
          SizedBox(height: kMetrics.s2),
          Wrap(
            spacing: kMetrics.s2,
            runSpacing: kMetrics.s2,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Text(kStorageLabel,
                  style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant)),
              SizedBox(
                width: kMetrics.tileMin,
                child: DropdownButton<String>(
                  isExpanded: true,
                  value: chosen,
                  items: items,
                  onChanged: onStorage,
                ),
              ),
            ],
          ),
          SizedBox(height: kMetrics.s2),
          // Кнопки лежат на непрозрачной плоскости кита: прозрачный Material
          // возвращает им видимый hover/pressed - чернила рисуются выше
          // заливки поверхности, а не под ней.
          Material(
            type: MaterialType.transparency,
            child: Wrap(
              spacing: kMetrics.s2,
              runSpacing: kMetrics.s2,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                FilledButton(
                  onPressed: onDownloadAll,
                  child: const Text(kCollectionDownloadAllLabel),
                ),
                TextButton(
                  onPressed: onBulk,
                  child: const Text(kCollectionOpsLabel),
                ),
                TextButton(
                  onPressed: onCollect,
                  child: const Text(kCollectionAddToLabel),
                ),
                TextButton(
                  onPressed: onAddSelected,
                  child: const Text(kCollectionAddSelected),
                ),
                TextButton(
                  onPressed: onRemoveSelected,
                  child: const Text(kCollectionRemoveLabel),
                ),
                TextButton(
                  onPressed: onRename,
                  child: const Text(kCollectionRenameLabel),
                ),
                TextButton(
                  style: TextButton.styleFrom(
                      foregroundColor: theme.colorScheme.error),
                  onPressed: onDelete,
                  child: const Text(kCollectionDeleteLabel),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Диалог имени папки (канон prompt «Имя новой коллекции:»/«Новое имя
/// папки:»): пустое имя не отправляется - канон возвращается до вызова.
class CollectionNameDialog extends StatefulWidget {
  const CollectionNameDialog({
    super.key,
    required this.title,
    required this.acceptLabel,
  });

  final String title;
  final String acceptLabel;

  @override
  State<CollectionNameDialog> createState() => _CollectionNameDialogState();
}

class _CollectionNameDialogState extends State<CollectionNameDialog> {
  final TextEditingController _text = TextEditingController();

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  void _submit() {
    final String value = _text.text.trim();
    // Канон prompt: пустое имя не шлётся (`if (!name || !name.trim()) return;`).
    if (value.isEmpty) return;
    Navigator.of(context).pop(value);
  }

  @override
  Widget build(BuildContext context) {
    return DialogScaffold(
      title: widget.title,
      exitName: 'decline',
      showExitIcon: false,
      onExit: () => Navigator.of(context).pop(),
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        TextField(
          controller: _text,
          autofocus: true,
          focusNode: trap.node('name'),
          onSubmitted: (_) => _submit(),
          decoration: const InputDecoration(border: OutlineInputBorder()),
        ),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        FilledButton(
          focusNode: trap.node('accept'),
          onPressed: _submit,
          child: Text(widget.acceptLabel),
        ),
        OutlinedButton(
          focusNode: trap.node('decline'),
          onPressed: () => Navigator.of(context).pop(),
          child: const Text(kDeclineLabel),
        ),
      ],
    );
  }
}

/// Диалог выбора папки для «В коллекцию…» - тот же prompt канона
/// `collectAdd` (ui_src/app.js:2927-2956): список папок «N) имя (строк)» и
/// поле «номер или новое имя». Возвращает введённый текст; caller решает,
/// номер это или имя новой папки (канон разрешает ответ против того же
/// списка). Непрочитанный список назван текстом сервера, а не «папок пока
/// нет» (§8): создать новую папку можно и без списка.
class CollectionPickDialog extends StatefulWidget {
  const CollectionPickDialog({super.key, required this.collections, this.unread});

  /// Строки `collections_list` (id, name, total) или null - ответ не
  /// прочитан (причина в [unread]).
  final List<Map<String, Object?>>? collections;

  /// Причина непрочитанного списка: текст сервера или названный отказ права.
  final String? unread;

  @override
  State<CollectionPickDialog> createState() => _CollectionPickDialogState();
}

class _CollectionPickDialogState extends State<CollectionPickDialog> {
  final TextEditingController _answer = TextEditingController();

  @override
  void dispose() {
    _answer.dispose();
    super.dispose();
  }

  void _submit() {
    final String value = _answer.text.trim();
    // Пустой ответ канон не отправляет (проверка `!answer.trim()` до вызова).
    if (value.isEmpty) return;
    Navigator.of(context).pop(value);
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final List<Map<String, Object?>>? list = widget.collections;
    final String hint = list == null
        ? kCollectionCreatePrompt
        : list.isEmpty
            ? kCollectNoFoldersHint
            : kCollectPromptHint;
    return DialogScaffold(
      title: kCollectionAddToLabel,
      exitName: 'decline',
      showExitIcon: false,
      onExit: () => Navigator.of(context).pop(),
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        if (list == null)
          Text('$kCollectUnreadPrefix${widget.unread ?? ''}',
              style: theme.textTheme.bodySmall
                  ?.copyWith(color: theme.colorScheme.error))
        else if (list.isEmpty)
          Text(kCollectNoFoldersHint, style: theme.textTheme.bodySmall)
        else ...<Widget>[
          Text(kCollectExistingPrefix, style: theme.textTheme.bodySmall),
          for (int i = 0; i < list.length; i++)
            Text(
              '${i + 1}) ${list[i]['name'] ?? kTreeUnnamed} '
              '(${list[i]['total'] ?? 0})',
              style: theme.textTheme.bodySmall,
            ),
        ],
        SizedBox(height: kMetrics.s3),
        TextField(
          controller: _answer,
          autofocus: true,
          focusNode: trap.node('name'),
          onSubmitted: (_) => _submit(),
          decoration: InputDecoration(
              border: const OutlineInputBorder(), hintText: hint),
        ),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        FilledButton(
          focusNode: trap.node('accept'),
          onPressed: _submit,
          child: const Text(kCollectPickAccept),
        ),
        OutlinedButton(
          focusNode: trap.node('decline'),
          onPressed: () => Navigator.of(context).pop(),
          child: const Text(kDeclineLabel),
        ),
      ],
    );
  }
}

/// Разрушительный диалог удаления папки по механизму §3.8 (`legalDialog`
/// канона app.js:2969-2975): заголовок и тело называют имя и N связей,
/// галка подтверждения, «Принять» до галки неактивна, вход - «Отклонить».
class CollectionDeleteDialog extends StatefulWidget {
  const CollectionDeleteDialog({
    super.key,
    required this.name,
    this.total,
  });

  final String name;

  /// Связей в папке (tree total); null - снимок не прочитан: N не
  /// выдумывается нулём (§8).
  final int? total;

  @override
  State<CollectionDeleteDialog> createState() => _CollectionDeleteDialogState();
}

class _CollectionDeleteDialogState extends State<CollectionDeleteDialog> {
  bool _checked = false;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final String count = widget.total == null
        ? kCollectionCountPending
        : pluralRows(widget.total!);
    return DialogScaffold(
      title: '$kCollectionDeleteTitlePrefix${widget.name}'
          '$kCollectionDeleteTitleSuffix',
      exitName: 'decline',
      showExitIcon: false,
      onExit: () => Navigator.of(context).pop(false),
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        Text('$kCollectionDeleteBodyHead$count$kCollectionDeleteBodyTail',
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
              child: Text(kCollectionDeleteCheck,
                  style: theme.textTheme.bodySmall),
            ),
          ],
        ),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        FilledButton(
          focusNode: trap.node('accept'),
          onPressed: _checked ? () => Navigator.of(context).pop(true) : null,
          child: const Text(kAcceptLabel),
        ),
        OutlinedButton(
          focusNode: trap.node('decline'),
          onPressed: () => Navigator.of(context).pop(false),
          child: const Text(kDeclineLabel),
        ),
      ],
    );
  }
}
