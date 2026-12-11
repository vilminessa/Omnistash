/// Общий кэш декодированных обложек окна.
///
/// data-URI обложки приходит с сервера строкой base64 (`_thumb_data_uri`,
/// app/gui.py) и декодируется в байты картинки. Один и тот же URI приходит в
/// нескольких местах (плитка, история обложек, аватар канала) и переживает
/// перестройки кадра: без кэша `base64Decode` повторялся бы на каждый build
/// плитки/строки. Кэш один на окно - LRU с двумя пределами: число записей
/// (канонный `THUMB_CACHE_MAX` = 400, app.js:33) и сумма байтов (предел
/// памяти клиента - канон считает только записи).
///
/// Ключ - сам data-URI, без хэша: коллизия хэша показала бы чужую обложку, а
/// строка ключа живёт рядом с байтами (память ограничена вторым пределом).
library;

import 'dart:convert';
import 'dart:typed_data';

/// Число записей кэша - тот же `THUMB_CACHE_MAX` канона (app.js:33), что у
/// `kThumbCacheMax` в tiles.dart (кэш по id). Здесь назван отдельно, потому
/// что этот файл не зависит от tiles.dart (video_card.dart импортирует оба,
/// и обратный импорт замкнул бы круг).
const int kThumbDecodeEntriesMax = 400;

/// Предел памяти декодированных обложек - 32 МиБ.
///
/// Канон держит только число записей; 400 полноразмерных обложек - это
/// десятки мегабайт, поэтому второй предел по сумме байтов. Число - решение
/// клиента (в каноне его нет), mirror-страж сверяет только канонное.
const int kThumbDecodeBytesMax = 32 * 1024 * 1024;

/// LRU декодированных байтов data-URI: свежие в конец, старейшая запись
/// снимается при превышении числа записей или предела памяти. Запоминается и
/// неудачный декод (null): битый URI не декодируется на каждом build.
class ThumbDecodeCache {
  ThumbDecodeCache({
    this.capacity = kThumbDecodeEntriesMax,
    this.maxBytes = kThumbDecodeBytesMax,
  });

  final int capacity;
  final int maxBytes;

  /// Порядок вставки Dart `Map` - тот же LRU, что у `ThumbCache` по id.
  final Map<String, Uint8List?> _entries = <String, Uint8List?>{};
  int _bytes = 0;
  int _decodes = 0;

  int get size => _entries.length;

  /// Сколько байтов картинок держится сейчас (ключи-строки и накладные
  /// расходы списка не в счёт: предел - по байтам изображений).
  int get bytes => _bytes;

  /// Сколько раз base64 реально декодировался: повторный build того же URI
  /// не увеличивает счётчик. Диагностика для тестов и профиля.
  int get decodes => _decodes;

  /// Байты data-URI: попадание в кэш (включая запомненный отказ null) не
  /// декодирует заново. Не data-URI - null без записи в кэш.
  Uint8List? decode(Object? dataUri) {
    if (dataUri is! String || !dataUri.startsWith('data:')) return null;
    final int comma = dataUri.indexOf(';base64,');
    if (comma < 0) return null;
    if (_entries.containsKey(dataUri)) {
      final Uint8List? cached = _entries.remove(dataUri);
      _entries[dataUri] = cached;
      return cached;
    }
    Uint8List? bytes;
    try {
      bytes = base64Decode(dataUri.substring(comma + 8));
    } on FormatException {
      bytes = null;
    }
    _decodes += 1;
    _entries[dataUri] = bytes;
    if (bytes != null) _bytes += bytes.length;
    _evict();
    return bytes;
  }

  void _evict() {
    while (_entries.length > capacity || _bytes > maxBytes) {
      final String oldest = _entries.keys.first;
      final Uint8List? dropped = _entries.remove(oldest);
      if (dropped != null) _bytes -= dropped.length;
      // Список пуст - цикл кончится сам: держать нечего.
    }
  }

  void clear() {
    _entries.clear();
    _bytes = 0;
  }
}

/// Один кэш на окно: плитки, история обложек и аватары делят декод.
final ThumbDecodeCache thumbDecodeCache = ThumbDecodeCache();

/// Байты data-URI без проверки типа картинки - общая часть обложек плитки
/// (`decodeThumbDataUri`, tiles.dart сверяет типы бэкенда) и истории обложек
/// карточки (`thumbBytesOf`, video_card.dart показывает любой снимок).
Uint8List? decodeDataUriBytes(Object? dataUri) => thumbDecodeCache.decode(dataUri);
