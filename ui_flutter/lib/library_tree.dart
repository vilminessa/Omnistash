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
/// - группа медиатек: сервер отдаёт `tree.libraries` (app/repo.py:1211-1217),
///   но браузерный канон этой ревизии её не рисует - группа построена здесь,
///   подпись «Медиатеки» клиентская (названо в таблицах mirror-стража);
/// - «В коллекцию…» канона (диалог выбора папки, app.js:2908-2942) не
///   построено: добавление идёт в ОТКРЫТУЮ папку прямым `collection_edit`
///   с `add` - выбор папки диалогом назван не построенным;
/// - «Скачать всё» и «Операции…» панели папки канона (index.html:210-213) не
///   построены этим шагом: те же цели панели выделения покрывают их для
///   выбранных строк.
library;

import 'dart:typed_data';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'bulk_bar.dart' show pluralRows, kAcceptLabel, kDeclineLabel;
import 'dialog_trap.dart';
import 'theme.dart';
import 'tiles.dart' show decodeThumbDataUri;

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
const String kCollectionBarNote =
    '«Скачать всё» и «Операции…» папки не построены этим шагом: панель '
    'выделения покрывает их для выбранных строк';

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
  });

  /// Снимок poll.tree; null - ещё не прочитан.
  final Map<String, Object?>? tree;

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

  Widget _group(BuildContext context, String label) {
    final ThemeData theme = Theme.of(context);
    return Padding(
      padding: EdgeInsets.only(
          top: kMetrics.s3, bottom: kMetrics.s1, left: kMetrics.s2),
      child: Text(label,
          style: theme.textTheme.labelSmall?.copyWith(
              color: theme.colorScheme.onSurfaceVariant)),
    );
  }

  Widget _collectionGroup(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Padding(
      padding: EdgeInsets.only(
          top: kMetrics.s3, bottom: kMetrics.s1, right: kMetrics.s2),
      child: Row(
        children: <Widget>[
          Expanded(
            child: Padding(
              padding: EdgeInsets.only(left: kMetrics.s2),
              child: Text(kTreeCollectionsLabel,
                  style: theme.textTheme.labelSmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant)),
            ),
          ),
          Tooltip(
            message: kCollectionCreateTip,
            child: IconButton(
              onPressed: onCreate,
              icon: const Icon(Icons.add),
              visualDensity: VisualDensity.compact,
            ),
          ),
        ],
      ),
    );
  }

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

  Widget _item(
    BuildContext context, {
    required Map<String, Object?> entry,
    required String icon,
    required String label,
    int? total,
    int? done,
    String? error,
    int? channelId,
    bool hasAvatar = false,
  }) {
    final ThemeData theme = Theme.of(context);
    final String themeId = themeIdOf(context);
    final bool active = scopeKey(entry) == scopeKey(scope);
    final String count = (error != null && error.isNotEmpty)
        ? '!'
        : total == null
            ? ''
            : done != null && done != total
                ? '$done/$total'
                : '$total';
    Widget node = Semantics(
      // Стабильный ключ узла: снимок poll приходит новым Map, но элемент
      // узла остаётся тем же - состояние аватара не теряется.
      key: ValueKey<String>('tree-${scopeKey(entry)}'),
      button: true,
      // Эквивалент aria-current канона: отдельного флага в семантике Flutter
      // нет - AT читает «выбрано» (расхождение названо в шапке файла).
      selected: active,
      label: count.isEmpty ? label : '$label, $count',
      // Узел назван целиком, как строка списка (§3.1): подписи детей не
      // дописываются к имени кнопки.
      excludeSemantics: true,
      child: InkWell(
        onTap: () => onScope(Map<String, Object?>.from(entry)),
        child: Container(
          padding: EdgeInsets.symmetric(
              horizontal: kMetrics.s2, vertical: kMetrics.s1),
          decoration: BoxDecoration(
            color: active ? roleColor(themeId, 'selected') : null,
            border: active
                ? Border(
                    left: BorderSide(
                        color: roleColor(themeId, 'accent'),
                        width: kMetrics.focusRingGap))
                : null,
            borderRadius: BorderRadius.circular(kMetrics.r2),
          ),
          child: Row(
            children: <Widget>[
              if (channelId != null && hasAvatar)
                ChannelAvatar(
                  key: ValueKey<String>('channel-avatar-$channelId'),
                  facade: facade,
                  channelId: channelId,
                  access: access,
                )
              else
                Text(icon, style: theme.textTheme.bodySmall),
              SizedBox(width: kMetrics.s2),
              Expanded(
                child: Text(label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.bodySmall),
              ),
              if (count.isNotEmpty)
                Text(count,
                    style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant)),
            ],
          ),
        ),
      ),
    );
    if (error != null && error.isNotEmpty) {
      // Ошибка медиатеки (битый фильтр) - подсказка узла, а не молчание.
      node = Tooltip(message: error, child: node);
    }
    return node;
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
          _item(context,
              entry: scopeOf('pool'),
              icon: kTreePoolIcon,
              label: kTreePoolLabel,
              total: _int(pool['total'])),
          _group(context, kTreeChannelsLabel),
          ..._section(context, snapshot, 'channels', kTreeNoChannels,
              (Map<String, Object?> ch) => _item(context,
                  entry: scopeOf('channel', ch['id']),
                  icon: kTreeChannelIcon,
                  label: _name(ch['title']),
                  total: _int(ch['total']),
                  done: _int(ch['downloaded']),
                  channelId: _int(ch['id']),
                  hasAvatar: _hasAvatar(ch))),
          _group(context, kTreePlaylistsLabel),
          ..._section(context, snapshot, 'playlists', kTreeNoPlaylists,
              (Map<String, Object?> pl) => _item(context,
                  entry: scopeOf('playlist', pl['id']),
                  icon: kTreePlaylistIcon,
                  label: _name(pl['title']),
                  total: _int(pl['total']),
                  done: _int(pl['downloaded']))),
          _collectionGroup(context),
          ..._section(context, snapshot, 'collections', kTreeNoCollections,
              (Map<String, Object?> c) => _item(context,
                  entry: scopeOf('collection', c['id']),
                  icon: kTreeCollectionIcon,
                  label: _name(c['name']),
                  total: _int(c['total']))),
          _group(context, kTreeLibrariesLabel),
          ..._section(context, snapshot, 'libraries', kTreeNoLibraries,
              (Map<String, Object?> lib) => _item(context,
                  entry: scopeOf('library', lib['id']),
                  icon: kTreeLibraryIcon,
                  label: _name(lib['name']),
                  total: _int(lib['count']),
                  error: lib['error'] is String ? lib['error'] as String : null)),
        ],
      );
    }
    return Semantics(
      container: true,
      label: kTreeAria,
      child: SingleChildScrollView(
        padding: EdgeInsets.all(kMetrics.s2),
        child: body,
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
  String _labelOf(Map<String, Object?> lib) {
    final String name = _name(lib['name']);
    final int? total = _int(lib['total']);
    return total == null ? name : '$name · $total';
  }

  /// Строка libraries_list выбранной области: без неё редактор не знает
  /// сохранённого фильтра, и «Редактировать» не показывается (непрочитанное
  /// названо текстом полосы, а не пустой формой).
  Map<String, Object?>? _selectedOf(List<Map<String, Object?>>? items) {
    if (scope['type'] != 'library' || items == null) return null;
    final int? id = _int(scope['id']);
    if (id == null) return null;
    for (final Map<String, Object?> lib in items) {
      if (_int(lib['id']) == id) return lib;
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
              for (final Map<String, Object?> lib in items)
                _chip(context,
                    label: _labelOf(lib),
                    selected: scope['type'] == 'library' &&
                        _int(lib['id']) != null &&
                        _int(lib['id']) == _int(scope['id']),
                    onTap: () => onScope(scopeOf('library', lib['id'])),
                    error: lib['error'] is String
                        ? lib['error'] as String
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
/// заголовок «Папка «имя» · N строк» и операции над папкой.
///
/// Кнопки не гаснут по праву: право подписывает хозяин экрана до вызова и
/// называет отказ текстом (тот же договор access.dart, что у панели
/// выделения) - вызов без права не уходит на сервер молча.
class CollectionBar extends StatelessWidget {
  const CollectionBar({
    super.key,
    required this.title,
    required this.onAddSelected,
    required this.onRemoveSelected,
    required this.onRename,
    required this.onDelete,
  });

  final String title;
  final VoidCallback onAddSelected;
  final VoidCallback onRemoveSelected;
  final VoidCallback onRename;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Container(
      padding: EdgeInsets.symmetric(
          horizontal: kMetrics.s4, vertical: kMetrics.s2),
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainerHigh,
        border: Border(
            bottom: BorderSide(color: theme.colorScheme.outlineVariant)),
      ),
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
          Text(kCollectionBarNote,
              style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant)),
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
