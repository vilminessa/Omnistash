/// Файл сессии Stashroom (W3d): профиль `%APPDATA%\Stashroom`, конверт с
/// запечатанным ключом, атомарная запись и названные отказы.
///
/// DPAPI в тесте подменён кодеком (прогон не зависит от учётной записи
/// Windows): проверяется проводка файла и что ключ не лежит открытым
/// текстом. Сам DPAPI-вызов - production-путь `DpapiSecretCodec`.

library;

import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/stashroom_connect.dart';

/// Обратимый кодек-подмена: байты в обратном порядке (DPAPI в тесте не
/// вызывается).
class ReversingCodec implements SecretCodec {
  const ReversingCodec();

  @override
  Uint8List protect(Uint8List plain) =>
      Uint8List.fromList(plain.reversed.toList());

  @override
  Uint8List unprotect(Uint8List sealed) {
    if (sealed.isEmpty) throw StateError('пустой запечатанный блок');
    return Uint8List.fromList(sealed.reversed.toList());
  }
}

void main() {
  late Directory dir;

  setUp(() {
    dir = Directory.systemTemp.createTempSync('stashroom-store-');
  });
  tearDown(() {
    if (dir.existsSync()) dir.deleteSync(recursive: true);
  });

  String sessionFile() =>
      '${dir.path}${Platform.pathSeparator}$kStashroomSessionFile';

  StashroomSession session() => const StashroomSession(
        endpoint: StashroomEndpoint(host: '192.168.1.10', port: 1001),
        pin: 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
        token: 'секрет-ключ-клиента',
      );

  test('профиль клиента читается из APPDATA, а не из LOCALAPPDATA', () {
    final String? path = stashroomSessionPath(<String, String>{
      'APPDATA': r'C:\Users\x\AppData\Roaming',
      'LOCALAPPDATA': r'C:\Users\x\AppData\Local',
    });
    expect(path, r'C:\Users\x\AppData\Roaming\Stashroom\session.json');
    expect(path, isNot(contains('Omnistash')));

    expect(stashroomProfileDir(<String, String>{
      'LOCALAPPDATA': r'C:\Users\x\AppData\Local',
    }), isNull, reason: 'профиль угадан по чужой переменной');
  });

  test('сессия переживает запись и чтение, ключ не лежит открытым', () {
    final store =
        FileStashroomStore(path: sessionFile(), codec: const ReversingCodec());
    store.save(session());

    final String raw = File(sessionFile()).readAsStringSync();
    expect(raw, isNot(contains('секрет-ключ-клиента')),
        reason: 'ключ записан открытым текстом');
    expect(raw, contains('sealed'));

    final StashroomLoad load = store.load();
    expect(load.problem, isEmpty);
    expect(load.session!.token, 'секрет-ключ-клиента');
    expect(load.session!.pin, session().pin);
    expect(load.session!.endpoint.authority, '192.168.1.10:1001');
  });

  test('нет файла - нет сессии и нет ошибки (первый запуск)', () {
    final store =
        FileStashroomStore(path: sessionFile(), codec: const ReversingCodec());
    final StashroomLoad load = store.load();
    expect(load.session, isNull);
    expect(load.problem, isEmpty);
  });

  test('битый файл назван, а не проглочен', () {
    File(sessionFile()).writeAsStringSync('{не json');
    final store =
        FileStashroomStore(path: sessionFile(), codec: const ReversingCodec());
    final StashroomLoad load = store.load();
    expect(load.session, isNull);
    expect(load.problem, contains('не прочитан'));
  });

  test('нечитаемый кодеком конверт назван', () {
    File(sessionFile()).writeAsStringSync(
        jsonEncode(<String, Object?>{'version': 1, 'sealed': ''}));
    final store =
        FileStashroomStore(path: sessionFile(), codec: const ReversingCodec());
    final StashroomLoad load = store.load();
    expect(load.session, isNull);
    expect(load.problem, contains('повреждён'));
  });

  test('clear стирает файл ключа', () {
    final store =
        FileStashroomStore(path: sessionFile(), codec: const ReversingCodec());
    store.save(session());
    expect(File(sessionFile()).existsSync(), isTrue);
    store.clear();
    expect(File(sessionFile()).existsSync(), isFalse);
  });

  test('нет профиля - сохранение названо отказом, не молчанием', () {
    final store =
        FileStashroomStore(path: null, codec: const ReversingCodec());
    expect(() => store.save(session()), throwsA(isA<StashroomStorageError>()));
    expect(store.load().problem, contains('APPDATA'));
  });

  // Настоящий DPAPI (учётная запись Windows): проверяется, что FFI-обвязка
  // crypt32 действительно запечатывает и распечатывает. На не-Windows
  // проверка пропускается: DPAPI там нет, и кодек называет это отказом.
  test('DPAPI: ключ запечатан и распечатан учётной записью', () {
    const DpapiSecretCodec codec = DpapiSecretCodec();
    final Uint8List plain = Uint8List.fromList(utf8.encode('секрет-ключ'));
    final Uint8List sealed = codec.protect(plain);
    expect(sealed, isNot(equals(plain)));
    expect(codec.unprotect(sealed), plain);
  }, skip: !Platform.isWindows);
}
