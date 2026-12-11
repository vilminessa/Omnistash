/// Кэш декодированных обложек: повторный data-URI не декодируется заново.
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/tiles.dart';

String _uri(List<int> bytes) =>
    'data:image/png;base64,${base64Encode(bytes)}';

void main() {
  test('повторный decode того же data-URI отдаёт тот же экземпляр', () {
    final String uri = _uri(<int>[1, 2, 3, 4]);
    final Uint8List? first = decodeThumbDataUri(uri);
    final Uint8List? second = decodeThumbDataUri(uri);
    expect(first, isNotNull);
    expect(identical(first, second), isTrue,
        reason: 'кэш не отдал тот же экземпляр - декод повторился');
  });

  test('битый URI не кэшируется и возвращает null', () {
    expect(decodeThumbDataUri('data:image/png;base64,broken!'), isNull);
    expect(decodeThumbDataUri('not-a-uri'), isNull);
    expect(decodeThumbDataUri('data:application/octet-stream;base64,AA=='),
        isNull);
  });

  test('вытеснение по пределу байт и числу', () {
    final DecodedThumbCache cache = DecodedThumbCache(capacity: 2, maxBytes: 4);
    cache.put('a', Uint8List.fromList(<int>[1, 2]));
    cache.put('b', Uint8List.fromList(<int>[3, 4]));
    cache.put('c', Uint8List.fromList(<int>[5, 6]));
    expect(cache.size, 2);
    expect(cache['a'], isNull, reason: 'старейший не вытеснен');
    expect(cache['c'], isNotNull);
  });
}
