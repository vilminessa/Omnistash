/// Группировка музыкальной медиатеки по артисту и альбому (L1.1) и действия
/// заголовка группы (L1.5: «выбрать группу», «В коллекцию…»).
///
/// Это ПРЕЗЕНТАЦИЯ, а не новые данные: строка списка уже несёт
/// artist/album/track из format_json основного файла (app/repo.py:
/// list_videos, метки - app/audio.py: audio_meta; ключи [kGroupTagKeys]
/// сверяет tools/check_flutter_mirror.py с repo.AUDIO_TAG_KEYS). Здесь
/// загруженные строки раскладываются в заголовки «Артист → Альбом» с числом
/// треков.
///
/// Состав группы шире загруженной страницы: id строк разрешает СЕРВЕР
/// (`collection_edit add_group` + контекст списка, app/api/library.py ->
/// repo.group_ids), окно не угадывает их по загруженному. «Выбрать группу»
/// читает страницы того же `list_videos` до `total` и сверяет строки теми же
/// метками ([rowInGroup]) - как `_folderRowIds` для папки. Счётчик
/// заголовка честен: пока список не догружен, он подписан «≥ N»
/// ([kGroupPartialPrefix]), а не выдан полным составом группы.
///
/// Сериалы решением человека НЕ группируются: заголовков сезона/серии нет, и
/// из строки читаются только три музыкальных ключа. Отсутствие метки -
/// отдельная подпись ([kGroupNoTags]/[kGroupNoAlbum]), а не выдуманное имя
/// артиста (§8).
library;

import 'package:flutter/material.dart';

import 'motion.dart';
import 'theme.dart';
import 'i18n.dart';

/// Ключи строки, по которым строится группировка: те же метки, что
/// app/repo.py: AUDIO_TAG_KEYS (artist/album/track). Сезон/серия сюда не
/// входят - сериалы не группируются.
const List<String> kGroupTagKeys = <String>['artist', 'album', 'track'];

/// Подписи отсутствующей метки: пустое имя не превращается в артиста «» (§8).
const String kGroupNoTags = 'без тегов';
const String kGroupNoAlbum = 'без альбома';

/// Стрелка альбома под артистом: заголовок читается «Артист → Альбом».
const String kGroupAlbumArrow = '→ ';

/// Переключатель режима и честная подпись объёма: группа считает только
/// загруженные строки, и это названо, а не выдано полным составом.
const String kGroupToggleLabel = 'Артист → Альбом';
const String kGroupLoadedPrefix = 'показано ';
const String kGroupLoadedMiddle = ' из ';
const String kGroupLoadedSuffix = ' строк - группы собраны по загруженному';

/// Действия заголовка группы (L1.5). «В коллекцию…» - та же подпись канона,
/// что цель панели выделения (kCollectLabel в bulk_bar.dart; строка
/// повторена здесь, как kMoveLabel, и обе сверяются с каноном).
const String kGroupSelectLabel = 'выбрать группу';
const String kGroupCollectLabel = 'В коллекцию…';
const String kGroupActionsLabel = 'действия группы';

/// Счётчик заголовка при недогруженном списке: «≥ N» - группа может быть
/// шире, и число не выдано полным составом.
const String kGroupPartialPrefix = '≥ ';

/// Сводки действий группы: выбор называет число строк, добавление в папку -
/// сколько связей встало и сколько строк было в группе (повтор идемпотентен:
/// 0 добавлено при том же составе - связи уже стояли).
const String kGroupSelectedPrefix = 'Выбрано строк группы: ';
const String kGroupRowsSuffix = ' строк группы';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get groupHeadersLoadedPrefix => AppI18n.text((l10n) => l10n.uiGroupHeadersLoadedPrefix, kGroupLoadedPrefix);
  static String get groupHeadersLoadedMiddle => AppI18n.text((l10n) => l10n.uiGroupHeadersLoadedMiddle, kGroupLoadedMiddle);
  static String get groupHeadersLoadedSuffix => AppI18n.text((l10n) => l10n.uiGroupHeadersLoadedSuffix, kGroupLoadedSuffix);
  static String get groupHeadersNoTags => AppI18n.text((l10n) => l10n.uiGroupHeadersNoTags, kGroupNoTags);
  static String get groupHeadersNoAlbum => AppI18n.text((l10n) => l10n.uiGroupHeadersNoAlbum, kGroupNoAlbum);
  static String get groupHeadersSelectLabel => AppI18n.text((l10n) => l10n.uiGroupHeadersSelectLabel, kGroupSelectLabel);
  static String get groupHeadersCollectLabel => AppI18n.text((l10n) => l10n.uiGroupHeadersCollectLabel, kGroupCollectLabel);
  static String get groupHeadersActionsLabel => AppI18n.text((l10n) => l10n.uiGroupHeadersActionsLabel, kGroupActionsLabel);
}

/// Подпись объёма: [shown] загруженных строк из [total] всего. Числа
/// раздельные - загруженное не выдаётся за полный состав групп (сервер не
/// отдаёт COUNT по меткам для подписи списка), и подпись читает оба.
String groupLoadedLabel(int shown, int total) {
  return '${_L10n.groupHeadersLoadedPrefix}$shown${_L10n.groupHeadersLoadedMiddle}$total${_L10n.groupHeadersLoadedSuffix}';
}

/// Ключ свёрнутой группы в состоянии экрана: СЫРЫЕ метки (артист и альбом
/// внутри него), а не подписи - артист с именем «без тегов» не сталкивается
/// с группой без метки, и альбом одного артиста не сталкивается с
/// одноимённым у другого.
String artistGroupKey(String? artist) => 'artist:${artist ?? ''}';
String albumGroupKey(String? artist, String? album) =>
    'album:${artist ?? ''}|${album ?? ''}';

/// Метка строки: пустая строка и не строка - отсутствие метки (null);
/// пробелы вокруг имени не считаются частью имени. Принимает уже прочитанное
/// значение поля, поэтому вызовы называют ключ строки явно: `row['artist']`.
String? groupTagOf(Object? raw) {
  if (raw is! String) return null;
  final String text = raw.trim();
  return text.isEmpty ? null : text;
}

/// Номер трека из метки: ведущее целое ('3', '03/12'), иначе null -
/// нечисловой трек не выдумывает порядок и остаётся в порядке сервера.
int? trackNumberOf(String? track) {
  if (track == null) return null;
  final RegExpMatch? match = RegExp(r'^\d+').firstMatch(track);
  return match == null ? null : int.tryParse(match.group(0)!);
}

/// Число треков по-русски: 1 трек, 2 трека, 5 треков.
String pluralTracks(int count) {
  final int mod10 = count.abs() % 10;
  final int mod100 = count.abs() % 100;
  if (mod10 == 1 && mod100 != 11) return '$count трек';
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) {
    return '$count трека';
  }
  return '$count треков';
}

/// Уровень заголовка: артист (верхний) или альбом (под ним).
enum MusicGroupLevel { artist, album }

/// Ссылка на группу для серверного резолва (collection_edit add_group):
/// уровень и СЫРЫЕ метки строки. null - метки нет; подпись «без тегов» -
/// текст окна и именем артиста на сервер не уходит.
final class MusicGroupRef {
  const MusicGroupRef(this.level, this.artist, this.album);

  final MusicGroupLevel level;
  final String? artist;
  final String? album;

  /// Тело `add_group`: ключи читает app/api/library.py collection_edit.
  Map<String, Object?> toJson() => <String, Object?>{
        'level': level.name,
        'artist': artist,
        'album': album,
      };
}

/// Строка входит в группу: сверка СЫРЫХ меток с той же нормализацией, что
/// [groupTagOf] (пробелы вокруг имени не часть имени, null - метки нет).
/// Уровень артиста альбом не смотрит - все его альбомы.
bool rowInGroup(Map<String, Object?> row, MusicGroupLevel level,
    String? artist, String? album) {
  if (groupTagOf(row['artist']) != artist) return false;
  if (level == MusicGroupLevel.album && groupTagOf(row['album']) != album) {
    return false;
  }
  return true;
}

/// Запись сгруппированного списка: заголовок группы или обычная строка.
sealed class MusicGroupEntry {
  const MusicGroupEntry();
}

/// Заголовок артиста: свёрнутый прячет свои альбомы и треки. [tag] - сырая
/// метка (null - её нет) для серверного резолва группы.
final class MusicArtistHeader extends MusicGroupEntry {
  const MusicArtistHeader({
    required this.artist,
    required this.tag,
    required this.count,
    required this.expanded,
  });

  final String artist;
  final String? tag;
  final int count;
  final bool expanded;
}

/// Заголовок альбома под артистом: свёрнутый прячет треки альбома. Сырые
/// метки [artistTag]/[albumTag] - идентичность группы, подписи - текст окна.
final class MusicAlbumHeader extends MusicGroupEntry {
  const MusicAlbumHeader({
    required this.artist,
    required this.artistTag,
    required this.album,
    required this.albumTag,
    required this.count,
    required this.expanded,
  });

  final String artist;
  final String? artistTag;
  final String album;
  final String? albumTag;
  final int count;
  final bool expanded;
}

/// Строка списка: индекс в исходном [rows] - фокус, выбор и карточка живут
/// по id строки, а не по месту в группе.
final class MusicTrackEntry extends MusicGroupEntry {
  const MusicTrackEntry(this.index);

  final int index;
}

/// Сравнение имён групп: алфавит без регистра, подпись «без …» - последней
/// (строка без метки не встаёт в начало алфавита выдуманным именем).
int _compareGroupNames(String a, String b, String last) {
  if (a == last && b != last) return 1;
  if (b == last && a != last) return -1;
  return a.toLowerCase().compareTo(b.toLowerCase());
}

/// Плоский список записей сгруппированного списка: артисты по алфавиту,
/// альбомы внутри - по алфавиту, треки - по номеру (без номера - в порядке
/// сервера). [collapsed] держит свёрнутые группы ключами
/// [artistGroupKey]/[albumGroupKey]; свёрнутая группа прячет содержимое, но
/// продолжает считать его в счётчике заголовка.
List<MusicGroupEntry> buildMusicGroups(
  List<Map<String, Object?>> rows, {
  Set<String> collapsed = const <String>{},
}) {
  final Map<String?, Map<String?, List<int>>> artists =
      <String?, Map<String?, List<int>>>{};
  for (int index = 0; index < rows.length; index++) {
    final Map<String, Object?> row = rows[index];
    final String? artistTag = groupTagOf(row['artist']);
    final String? albumTag = groupTagOf(row['album']);
    artists
        .putIfAbsent(artistTag, () => <String?, List<int>>{})
        .putIfAbsent(albumTag, () => <int>[])
        .add(index);
  }
  final List<String?> artistTags = artists.keys.toList()
    ..sort((String? a, String? b) => _compareGroupNames(
        a ?? _L10n.groupHeadersNoTags, b ?? _L10n.groupHeadersNoTags, _L10n.groupHeadersNoTags));
  final List<MusicGroupEntry> entries = <MusicGroupEntry>[];
  for (final String? artistTag in artistTags) {
    final String artist = artistTag ?? _L10n.groupHeadersNoTags;
    final Map<String?, List<int>> albums = artists[artistTag]!;
    final int artistCount = albums.values
        .fold(0, (int sum, List<int> indexes) => sum + indexes.length);
    final bool artistOpen = !collapsed.contains(artistGroupKey(artistTag));
    entries.add(MusicArtistHeader(
        artist: artist,
        tag: artistTag,
        count: artistCount,
        expanded: artistOpen));
    if (!artistOpen) continue;
    final List<String?> albumTags = albums.keys.toList()
      ..sort((String? a, String? b) => _compareGroupNames(
          a ?? _L10n.groupHeadersNoAlbum, b ?? _L10n.groupHeadersNoAlbum, _L10n.groupHeadersNoAlbum));
    for (final String? albumTag in albumTags) {
      final String album = albumTag ?? _L10n.groupHeadersNoAlbum;
      final List<int> indexes = albums[albumTag]!;
      final bool albumOpen =
          !collapsed.contains(albumGroupKey(artistTag, albumTag));
      entries.add(MusicAlbumHeader(
          artist: artist,
          artistTag: artistTag,
          album: album,
          albumTag: albumTag,
          count: indexes.length,
          expanded: albumOpen));
      if (!albumOpen) continue;
      // Номер трека - порядок альбома; равные и безымянные держат порядок
      // сервера (индекс исходного списка), чтобы страницы не перемешивались.
      final List<int> ordered = List<int>.of(indexes)
        ..sort((int a, int b) {
          final int? ta = trackNumberOf(groupTagOf(rows[a]['track']));
          final int? tb = trackNumberOf(groupTagOf(rows[b]['track']));
          if (ta == null && tb == null) return a.compareTo(b);
          if (ta == null) return 1;
          if (tb == null) return -1;
          final int byTrack = ta.compareTo(tb);
          return byTrack != 0 ? byTrack : a.compareTo(b);
        });
      for (final int index in ordered) {
        entries.add(MusicTrackEntry(index));
      }
    }
  }
  return entries;
}

/// Действие заголовка группы: отметить её строки или положить их в папку.
enum MusicGroupAction { select, collect }

/// Заголовок группы: строка-кнопка с шевроном, подписью, числом треков и
/// меню действий («выбрать группу», «В коллекцию…»).
///
/// Свёрнутость передаётся `expanded` (эквивалент `aria-expanded` канона
/// раскрывающихся групп), тап - [onTap]. Глубина различается отступом и
/// стилем текста, альбом подписан стрелкой «→» под артистом. Число треков -
/// загруженных; при недогруженном списке счётчик подписан «≥ N» ([partial]),
/// полный состав группы разрешает сервер по действию [onCollect].
class MusicGroupHeader extends StatelessWidget {
  const MusicGroupHeader({
    super.key,
    required this.level,
    required this.label,
    required this.count,
    required this.expanded,
    required this.onTap,
    required this.onSelect,
    required this.onCollect,
    required this.partial,
  });

  final MusicGroupLevel level;
  final String label;
  final int count;
  final bool expanded;
  final VoidCallback onTap;

  /// Отметить строки группы (все страницы списка, а не загруженную).
  final VoidCallback onSelect;

  /// Положить группу в папку: id разрешает сервер по `add_group`.
  final VoidCallback onCollect;

  /// Список не догружен: счётчик - «≥ N», а не полный состав.
  final bool partial;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final bool album = level == MusicGroupLevel.album;
    final String text = album ? '$kGroupAlbumArrow$label' : label;
    final String countText =
        '${partial ? kGroupPartialPrefix : ''}${pluralTracks(count)}';
    return Row(
      children: <Widget>[
        Expanded(
          child: Semantics(
            button: true,
            expanded: expanded,
            label: '$text, $countText',
            excludeSemantics: true,
            onTap: onTap,
            child: InkWell(
              onTap: onTap,
              child: Padding(
                padding: EdgeInsets.only(
                  left: album ? kMetrics.s6 : kMetrics.s2,
                  right: kMetrics.s2,
                  top: kMetrics.s1,
                  bottom: kMetrics.s1,
                ),
                child: ConstrainedBox(
                  constraints: BoxConstraints(minHeight: kMetrics.targetMin),
                  child: Row(
                    children: <Widget>[
                      AnimatedRotation(
                        turns: expanded ? 0 : -0.25,
                        duration: motionOf(context, MotionName.fast),
                        curve: motionCurve(MotionCurve.standard),
                        child: Icon(Icons.expand_more,
                            size: kMetrics.s4,
                            color: theme.colorScheme.onSurfaceVariant),
                      ),
                      SizedBox(width: kMetrics.s1),
                      Expanded(
                        child: Text(text,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: album
                                ? theme.textTheme.bodySmall
                                : theme.textTheme.labelLarge),
                      ),
                      Text(countText,
                          style: theme.textTheme.bodySmall?.copyWith(
                              color: theme.colorScheme.onSurfaceVariant)),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
        PopupMenuButton<MusicGroupAction>(
          tooltip: _L10n.groupHeadersActionsLabel,
          iconSize: kMetrics.s4,
          icon: Icon(Icons.more_vert,
              size: kMetrics.s4, color: theme.colorScheme.onSurfaceVariant),
          onSelected: (MusicGroupAction action) {
            if (action == MusicGroupAction.select) {
              onSelect();
            } else {
              onCollect();
            }
          },
          itemBuilder: (BuildContext context) => <PopupMenuEntry<MusicGroupAction>>[
                PopupMenuItem<MusicGroupAction>(
                    value: MusicGroupAction.select,
                    child: Text(_L10n.groupHeadersSelectLabel)),
                PopupMenuItem<MusicGroupAction>(
                    value: MusicGroupAction.collect,
                    child: Text(_L10n.groupHeadersCollectLabel)),
              ],
        ),
      ],
    );
  }
}
