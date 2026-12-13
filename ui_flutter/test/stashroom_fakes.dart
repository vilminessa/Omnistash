/// Подмены для widget-тестов Stashroom (W3d): свой локальный фейк фасада,
/// шлюза и хранилища - общий `fake_facade.dart` не трогается.
///
/// Фейк фасада отвечает формой сервера: `/pair` - код ответа и payload
/// (`{ok, paired, token, scopes}` либо текст отказа), `/whoami` - права
/// (`Access`), `list_videos` - пустые строки, прочие цели - пустой объект
/// (библиотека называет непрочитанное, как §8). Записывается проводка:
/// коды привязки, принятые ключи, имена целей - тест сверяет запросы
/// клиента, а не «по ощущению».
///
/// Фейк шлюза - граница TLS: он сверяет пин с ожидаемым (неверный пин -
/// отказ канала) и возвращает фасад. Живого сокета в тесте нет.

library;

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/api_client.dart';
import 'package:omnistash_ui/stashroom_connect.dart';

/// Пин сервера в тестах: 64 hex-символа (sha256).
const String kFakePin = 'aaaaaaaaaaaaaaaa'
    'aaaaaaaaaaaaaaaa'
    'aaaaaaaaaaaaaaaa'
    'aaaaaaaaaaaaaaaa';

/// Другой пин - для проверки отказа неверного отпечатка.
const String kOtherPin = 'bbbbbbbbbbbbbbbb'
    'bbbbbbbbbbbbbbbb'
    'bbbbbbbbbbbbbbbb'
    'bbbbbbbbbbbbbbbb';

/// Ключ, который выдаёт фейк пары по умолчанию.
const String kFakeIssuedToken = 'мок-выданный-ключ';

/// Хранилище сессии в памяти: записывает сохранение и стирание.
class FakeStashroomStore implements StashroomStore {
  FakeStashroomStore([this.session]);

  StashroomSession? session;
  String loadProblem = '';
  final List<StashroomSession> saved = <StashroomSession>[];
  int clears = 0;

  @override
  StashroomLoad load() => (session: session, problem: loadProblem);

  @override
  void save(StashroomSession value) {
    session = value;
    saved.add(value);
  }

  @override
  void clear() {
    session = null;
    clears += 1;
  }
}

/// Шлюз без сети: сверяет пин и отдаёт готовый фасад.
class FakeStashroomGateway implements StashroomGateway {
  FakeStashroomGateway({
    this.pin = kFakePin,
    this.facade,
    this.fingerprintProblem,
    this.openProblem,
  });

  final String pin;
  final Facade? facade;

  /// Отказ пробы сертификата («сервер не ответил») и отказ открытия канала.
  final String? fingerprintProblem;
  final String? openProblem;

  final List<String> probes = <String>[];
  final List<String> opens = <String>[];

  @override
  Future<String> fingerprint(String host, int port) async {
    probes.add('$host:$port');
    if (fingerprintProblem != null) {
      throw StashroomFailure(fingerprintProblem!);
    }
    return pin;
  }

  @override
  Future<Facade> open(StashroomEndpoint endpoint, String pin,
      {String token = ''}) async {
    opens.add('${endpoint.authority}|$pin|$token');
    if (openProblem != null) throw StashroomFailure(openProblem!);
    if (pin != this.pin) throw StashroomFailure(kStashroomPinMismatch);
    return facade!;
  }
}

/// Локальный фейк фасада Stashroom - без общего `fake_facade.dart`.
class FakeStashroomFacade implements Facade {
  FakeStashroomFacade({
    this.scopes = const <String>['read', 'watch'],
    this.accessRefusal,
    this.pairStatus = 200,
    Map<String, Object?>? pairBody,
    this.host = 'fake.test',
    this.port = 1001,
  }) : pairBody = pairBody ??
            <String, Object?>{
              'ok': true,
              'paired': true,
              'token': kFakeIssuedToken,
              'scopes': <String>['read', 'watch'],
            };

  final String host;
  final int port;
  final List<String> scopes;
  final String? accessRefusal;
  final int pairStatus;
  final Map<String, Object?> pairBody;

  final List<String> calls = <String>[];
  final List<String> pairCodes = <String>[];
  final List<String> adopted = <String>[];
  String token = '';

  @override
  Future<Map<String, Object?>> call(String name, Object? arg) async {
    calls.add(name);
    if (name == 'list_videos') {
      return <String, Object?>{
        'rows': const <Object?>[],
        'total': 0,
      };
    }
    return <String, Object?>{};
  }

  @override
  Future<Access> access() async {
    calls.add('whoami');
    return Access(scopes: scopes, refusal: accessRefusal);
  }

  @override
  void adoptToken(String value) {
    token = value;
    adopted.add(value);
  }

  @override
  Future<Map<String, Object?>> pair(String code) async {
    pairCodes.add(code);
    return <String, Object?>{'status': pairStatus, 'body': pairBody};
  }

  @override
  bool get httpMode => true;

  @override
  bool serverSideUi(Access access) => false;

  @override
  String watchUrl(int videoId) => 'https://$host:$port/watch/$videoId';
}
