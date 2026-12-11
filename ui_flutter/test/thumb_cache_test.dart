/// Кэш декодированных обложек: повторный data-URI не декодируется заново.
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/thumb_decode.dart';

String _uri(List<int> bytes) =>
    'data:image/png;base64,${base64Encode(bytes)}';

void main() {
  test('повторный decode того же data-URI отдаёт тот же экземпляр', () {
    final String uri = _uri(<int>[1, 2, 3, 4]);
    final Uint8List? first = decodeDataUriBytes(uri);
    final int decodes = thumbDecodeCache.decodes;
    final Uint8List? second = decodeDataUriBytes(uri);
    expect(first, isNotNull);
    expect(identical(first, second), isTrue,
        reason: 'кэш не отдал тот же экземпляр - декод повторился');
    expect(thumbDecodeCache.decodes, decodes,
        reason: 'счётчик декодов вырос на повторном build');
  });

  test('битый URI запоминается отказом и возвращает null', () {
    final ThumbDecodeCache cache = ThumbDecodeCache();
    expect(cache.decode('data:image/png;base64,broken!'), isNull);
    final int decodes = cache.decodes;
    expect(cache.decode('data:image/png;base64,broken!'), isNull);
    expect(cache.decodes, decodes, reason: 'отказ не закэширован');
    expect(cache.decode('not-a-uri'), isNull);
  });

  test('вытеснение по пределу байт и числу', () {
    final ThumbDecodeCache cache = ThumbDecodeCache(capacity: 2, maxBytes: 4);
    cache.decode(_uri(<int>[1, 2]));
    cache.decode(_uri(<int>[3, 4]));
    cache.decode(_uri(<int>[5, 6]));
    expect(cache.size, 2);
    expect(cache.bytes, lessThanOrEqualTo(4));
  });
}