/// Группировка музыкальной медиатеки по артисту и альбому (L1.1, упрощённо).
///
/// Это ПРЕЗЕНТАЦИЯ, а не новые данные: строка списка уже несёт
/// artist/album/track из format_json основного файла (app/repo.py:
/// list_videos, метки - app/audio.py: audio_meta; ключи [kGroupTagKeys]
/// сверяет tools/check_flutter_mirror.py с repo.AUDIO_TAG_KEYS). Здесь
/// загруженные строки раскладываются в заголовки «Артист → Альбом» с числом
/// треков; полного состава группы сервер не отдаёт (COUNT по тегам - не этот
/// шаг), поэтому подпись режима в library_view честно говорит «показано X из
/// Y»: X - загруженные строки, Y - total списка.
///
/// Сериалы решением человека НЕ группируются: заголовков сезона/серии нет, и
/// из строки читаются только три музыкальных ключа. Отсутствие метки -
/// отдельная подпись ([kGroupNoTags]/[kGroupNoAlbum]), а не выдуманное имя
/// артиста (§8).
library;

import 'package:flutter/material.dart';

import 'motion.dart';
import 'theme.dart';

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

/// Подпись объёма: [shown] загруженных строк из [total] всего. Числа
/// раздельные - загруженное не выдаётся за полный состав групп (сервер не
/// отдаёт COUNT по меткам), и подпись читает оба.
String groupLoadedLabel(int shown, int total) {
  return '$kGroupLoadedPrefix$shown$kGroupLoadedMiddle$total$kGroupLoadedSuffix';
}

/// Ключ свёрнутой группы в состоянии экрана: артист и альбом внутри него
/// (альбом одного артиста не сталкивается с одноимённым у другого).
String artistGroupKey(String artist) => 'artist:$artist';
String albumGroupKey(String artist, String album) => 'album:$artist|$album';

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

/// Запись сгруппированного списка: заголовок группы или обычная строка.
sealed class MusicGroupEntry {
  const MusicGroupEntry();
}

/// Заголовок артиста: свёрнутый прячет свои альбомы и треки.
final class MusicArtistHeader extends MusicGroupEntry {
  const MusicArtistHeader({
    required this.artist,
    required this.count,
    required this.expanded,
  });

  final String artist;
  final int count;
  final bool expanded;
}

/// Заголовок альбома под артистом: свёрнутый прячет треки альбома.
final class MusicAlbumHeader extends MusicGroupEntry {
  const MusicAlbumHeader({
    required this.artist,
    required this.album,
    required this.count,
    required this.expanded,
  });

  final String artist;
  final String album;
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
  final Map<String, Map<String, List<int>>> artists =
      <String, Map<String, List<int>>>{};
  for (int index = 0; index < rows.length; index++) {
    final Map<String, Object?> row = rows[index];
    final String artist = groupTagOf(row['artist']) ?? kGroupNoTags;
    final String album = groupTagOf(row['album']) ?? kGroupNoAlbum;
    artists
        .putIfAbsent(artist, () => <String, List<int>>{})
        .putIfAbsent(album, () => <int>[])
        .add(index);
  }
  final List<String> artistNames = artists.keys.toList()
    ..sort((String a, String b) => _compareGroupNames(a, b, kGroupNoTags));
  final List<MusicGroupEntry> entries = <MusicGroupEntry>[];
  for (final String artist in artistNames) {
    final Map<String, List<int>> albums = artists[artist]!;
    final int artistCount = albums.values
        .fold(0, (int sum, List<int> indexes) => sum + indexes.length);
    final bool artistOpen = !collapsed.contains(artistGroupKey(artist));
    entries.add(MusicArtistHeader(
        artist: artist, count: artistCount, expanded: artistOpen));
    if (!artistOpen) continue;
    final List<String> albumNames = albums.keys.toList()
      ..sort((String a, String b) => _compareGroupNames(a, b, kGroupNoAlbum));
    for (final String album in albumNames) {
      final List<int> indexes = albums[album]!;
      final bool albumOpen =
          !collapsed.contains(albumGroupKey(artist, album));
      entries.add(MusicAlbumHeader(
          artist: artist,
          album: album,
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

/// Заголовок группы: строка-кнопка с шевроном, подписью и числом треков.
///
/// Свёрнутость передаётся `expanded` (эквивалент `aria-expanded` канона
/// раскрывающихся групп), тап - [onTap]. Глубина различается отступом и
/// стилем текста, альбом подписан стрелкой «→» под артистом. Число треков -
/// только загруженных: полного состава группы сервер не отдаёт, и подпись
/// режима в library_view это называет.
class MusicGroupHeader extends StatelessWidget {
  const MusicGroupHeader({
    super.key,
    required this.level,
    required this.label,
    required this.count,
    required this.expanded,
    required this.onTap,
  });

  final MusicGroupLevel level;
  final String label;
  final int count;
  final bool expanded;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final bool album = level == MusicGroupLevel.album;
    final String text = album ? '$kGroupAlbumArrow$label' : label;
    final String countText = pluralTracks(count);
    return Semantics(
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
    );
  }
}
