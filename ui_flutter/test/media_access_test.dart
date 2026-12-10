import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/api_client.dart';
import 'package:omnistash_ui/media_access.dart';

/// Ключ и пин - секреты (SEC-3): тест сверяет, что они не печатаются.
const String _token = 'ключ-секрет-42';
final String _pin = List<String>.filled(32, 'ab').join();

ApiClient _client() => ApiClient(
      host: '127.0.0.1',
      port: 1001,
      token: _token,
      certSha256: _pin,
    );

void main() {
  test('ApiClient реализует MediaAccess и строит адреса байтовых маршрутов', () {
    final MediaAccess access = _client();
    // Те же пути, что у сервера: media.py (/media, /subs, /thumb) и hls.py
    // (/hls/<id>/index.m3u8).
    expect(access.mediaUrl(12), Uri.parse('https://127.0.0.1:1001/media/12'));
    expect(access.hlsUrl(7),
        Uri.parse('https://127.0.0.1:1001/hls/7/index.m3u8'));
    expect(access.subsUrl(3), Uri.parse('https://127.0.0.1:1001/subs/3'));
    expect(access.thumbUrl(7), Uri.parse('https://127.0.0.1:1001/thumb/7'));
    expect(access.host, '127.0.0.1');
    expect(access.port, 1001);
    expect(access.token, _token);
    expect(access.certSha256, _pin);
  });

  test('ключ после привязки читается из того же поля (adoptToken)', () {
    final ApiClient client = _client();
    client.adoptToken('выданный-ключ');
    expect((client as MediaAccess).token, 'выданный-ключ',
        reason: 'плеер прочитал бы старый ключ после успешной привязки');
  });

  test('toString не печатает ключ и пин (§8, SEC-3)', () {
    final String text = _client().toString();
    expect(text, isNot(contains(_token)),
        reason: 'ключ доступа попал в строку объекта - он утечёт в лог');
    expect(text, isNot(contains(_pin)),
        reason: 'пин сертификата попал в строку объекта - он утечёт в лог');
    expect(text, contains('127.0.0.1:1001'),
        reason: 'строка не называет адрес, ради которого существует клиент');
  });
}
