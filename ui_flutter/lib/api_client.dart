import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';

import 'access.dart';
import 'i18n.dart';
import 'media_access.dart';

/// Транспорт W0: тот же контракт, что у браузерного клиента
/// (docs/SERVER-CLIENT.md §4): `POST /api/<имя>`, тело `[аргумент]`
/// (`{}` когда аргумента нет), заголовок `Bearer <токен>`.
/// Скоупы решает сервер; здесь клиент только называет цель и читает
/// честный отказ с причиной.
/// Клиент HTTP-фасада `--serve`: POST /api/<имя>, Bearer, доверие по пину.
///
/// Проводка повторяет браузерный клиент (ui_src/app.js:547) и серверный
/// разбор тела (app/http/server.py: _body): `{}` когда аргумента нет,
/// `[аргумент]` когда есть. Скоупы решает сервер, клиент только называет
/// цель; отказ скоупа приходит текстом ответа и показывается как причина.
/// Адреса «у этой машины» - зеркало `LOOPBACK_HOSTS` из ui_src/app.js:459 и
/// `server_side()` из app/http/context.py: человек у сервера (§5, §7) -
/// процесс сервера или HTTP с loopback этой машины с правом server_config.
/// Чужий адрес - не он: цели кода привязки и согласия с ним не отправляются,
/// отказ называется текстом бэкенда (i18n http.pair_code_local,
/// http.expose_consent), молчания нет.
const List<String> kLoopbackHosts = <String>['127.0.0.1', 'localhost', '::1', '[::1]'];

/// Ответ, который клиент не разобрал как JSON - тот же текст бэкенда
/// (i18n http.bad_json), что подставляет браузерный клиент (app.js:699).
const String kBadJsonText = 'сервер ответил не JSON';

abstract class Facade {
  /// Вызвать цель фасада. `arg == null` - цель без аргумента (тело `{}`).
  Future<Map<String, Object?>> call(String name, Object? arg);

  /// Права предъявленного ключа (GET /whoami, ui_src/app.js: fetchAccess:816).
  /// Клиент подписывает недоступные цели до запроса: карточка знает, что
  /// «Открыть» требует `watch`, и называет отсутствие права текстом, а не
  /// получает 403 на /media молча.
  Future<Access> access();

  /// Адрес страницы воспроизведения `/watch/<id>` (тот же путь, что
  /// `playVideo` в ui_src/app.js в HTTP-режиме). Подмена фасада в тесте
  /// обязан называть тот же путь - сверка ведёт mirror-страж.
  String watchUrl(int videoId);

  /// Человек у сервера (§5, §7) - зеркало `serverSideUi()` из
  /// ui_src/app.js:646: HTTP этой машины с loopback-адресом и правом
  /// `server_config`. Подмена фасада обязан называть то же значение -
  /// сверку ведёт mirror-страж.
  bool serverSideUi(Access access);

  /// HTTP-режим клиента (зеркало `httpMode()` app.js:489): поле кода
  /// привязки показано только у http-клиента; mock-окно - не он.
  bool get httpMode;

  /// Принять выданный ключ после `/pair` (тот же приём, что localStorage у
  /// браузерного клиента app.js:711); mock-подмена записывает принятое.
  void adoptToken(String value);

  /// Привязка по одноразовому коду: `POST /pair` без ключа (тот же канон
  /// `pairThisBrowser` app.js:4657 - тело `[{code}]`, Bearer не ставится:
  /// код и есть получение права). Ответ лежит как `{status, body}`: код
  /// ответа и payload сервера - причина называется текстом сервера
  /// (истёкший, битый, использованный код и тормоз перебора с `retry_in`),
  /// клиент не выдумывает форму (§5).
  Future<Map<String, Object?>> pair(String code);
}

/// Виды истории аватарок в контракте `get_avatar_history`: обложка строки
/// видео и аватар канала.
const String kAvatarHistoryVideo = 'video';
const String kAvatarHistoryChannel = 'channel';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get httpPairing => AppI18n.text((l10n) => l10n.httpPairing, kUnpairedText);
}

/// Типизированные обёртки целей фасада: та же проводка [Facade.call], но
/// аргумент назван полем, а не собран на месте вызова.
extension FacadeTargets on Facade {
  /// Аватар канала: `get_channel_avatar {channel_id}` под правом `read`
  /// (app/http/scopes.py). Ответ - та же форма, что у `get_thumb`:
  /// `{ok: true, data: data-URI}` либо `{ok: false, reason}`. Окно рисует
  /// только data-URI картинки, а отказ молча откатывает на глиф.
  Future<Map<String, Object?>> getChannelAvatar(int channelId) =>
      call('get_channel_avatar', <String, Object?>{'channel_id': channelId});

  /// История аватарок: `get_avatar_history {kind, id}` под правом `read`.
  /// [kind] - [kAvatarHistoryVideo] (обложки строки) или
  /// [kAvatarHistoryChannel] (аватар канала), [id] - id строки/канала.
  /// Ответ: `{ok: true, items: [{captured_at, source_url, data}]}` (не
  /// больше 20, новые первыми) либо `{ok: false, reason}`. Окно спрашивает
  /// историю только когда её диалог открыт, и рисует data-URI снимков;
  /// отказ называется причиной.
  Future<Map<String, Object?>> getAvatarHistory(String kind, int id) =>
      call('get_avatar_history', <String, Object?>{'kind': kind, 'id': id});
}

class ApiClient implements Facade, MediaAccess {
  ApiClient({
    required this.host,
    required this.port,
    required this.token,
    required this.certSha256,
  });

  /// Адрес слушателя; [MediaAccess.host] - тот же адрес для байтовых
  /// маршрутов.
  @override
  final String host;

  /// Порт слушателя ([MediaAccess.port]).
  @override
  final int port;

  /// Текущий ключ: после успешной привязки `/pair` клиент принимает
  /// выданный токен (тот же приём, что `localStorage.setItem("omnistash.token")`
  /// app.js:711), дальнейшие вызовы идут с ним; значение не печатается.
  /// [MediaAccess.token] читает то же поле.
  @override
  String token;

  @override
  void adoptToken(String value) => token = value;

  /// sha256 DER-сертификата слушателя. Для W0 это пин конкретного
  /// mock-сервера; в W3 пин меняется на отпечаток SPKI (эфемерный
  /// сертификат сервера рождается заново на каждый запуск, поэтому
  /// DER-пин годится только для одного прогона). [MediaAccess.certSha256] -
  /// тот же пин.
  @override
  final String certSha256;

  @override
  Future<Map<String, Object?>> call(String name, Object? arg) async {
    final client = HttpClient()..badCertificateCallback = _trust;
    try {
      // Проводка как у браузерного клиента (ui_src/app.js:547): `{}` когда
      // аргумента нет, `[аргумент]` когда есть - сервер различает формы
      // (app/http/server.py: _body) и вызов без аргумента не падает.
      final encoded = arg == null ? '{}' : jsonEncode([arg]);
      final uri = Uri.parse('https://$host:$port/api/$name');
      // openUrl, а не open: open строит http-URI, TLS-канал не открывается.
      final request = await client.openUrl('POST', uri);
      request.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
      request.headers.contentType = ContentType.json;
      final bodyBytes = utf8.encode(encoded);
      request.headers.contentLength = bodyBytes.length;
      request.add(bodyBytes);
      final response = await request.close();
      final text = await utf8.decoder.bind(response).join();
      if (response.statusCode != 200) {
        throw ApiFailure(name, 'сервер ответил ${response.statusCode}: '
            '${_clip(text)}');
      }
      final decoded = jsonDecode(text);
      if (decoded == null) {
        // get_video на отсутствующее видео отдаёт null (app/gui.py ->
        // repo.video_detail -> None): это «не найдено», и оно называется
        // текстом, а не показывается пустой карточкой. Браузер молча
        // выходит (app.js: if (!data) return), Flutter называет причину.
        throw ApiFailure(name, 'ответ null - данных нет (цель не вернула объект)');
      }
      if (decoded is! Map<String, Object?>) {
        throw ApiFailure(name, 'ответ не объект JSON: ${_clip(text)}');
      }
      return decoded;
    } on ApiFailure {
      rethrow;
    } catch (error) {
      throw ApiFailure(name, 'канал не открыт: $error');
    } finally {
      client.close();
    }
  }

  /// GET /whoami: скоупы предъявленного ключа (app/http/server.py:
  /// _serve_whoami). 401 называет причину привязки текстом из словаря бэкенда
  /// (i18n http.pairing), а не пустой список прав: пустой список без причины
  /// означал бы «доступ есть, но никакой».
  @override
  Future<Access> access() async {
    final client = HttpClient()..badCertificateCallback = _trust;
    try {
      final uri = Uri.parse('https://$host:$port/whoami');
      final request = await client.openUrl('GET', uri);
      request.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
      final response = await request.close();
      final text = await utf8.decoder.bind(response).join();
      if (response.statusCode == 401) {
        return Access(refusal: _L10n.httpPairing);
      }
      if (response.statusCode != 200) {
        return Access(refusal: 'сервер ответил ${response.statusCode}: '
            '${_clip(text)}');
      }
      final decoded = jsonDecode(text);
      if (decoded is! Map<String, Object?>) {
        return Access(refusal: 'whoami ответил не JSON: ${_clip(text)}');
      }
      final error = decoded['error'];
      if (error is String && error.isNotEmpty) {
        return Access(refusal: error);
      }
      final scopes = (decoded['scopes'] as List?)?.cast<String>()
          ?? const <String>[];
      return Access(scopes: scopes);
    } on Object catch (error) {
      // Канал не открыт: права не прочитаны, и это называется текстом.
      return Access(refusal: 'права не прочитаны: $error');
    } finally {
      client.close();
    }
  }

  /// Адрес страницы воспроизведения - тот же путь, что у браузерного клиента
  /// в HTTP-режиме (ui_src/app.js: playVideo -> location.href =
  /// httpBaseUrl() + "/watch/" + id; сервер принимает его в server.py:
  /// path.startswith("/watch/")). Право на байты внутри страницы решает
  /// сервер по ключу; здесь клиент называет отсутствие `watch` до перехода.
  @override
  String watchUrl(int videoId) => 'https://$host:$port/watch/$videoId';

  // -- MediaAccess: байтовые маршруты того же слушателя -----------------------

  /// `GET /media/<file_id>`: байты дорожки (app/http/media.py: send_media).
  @override
  Uri mediaUrl(int fileId) => Uri.parse('https://$host:$port/media/$fileId');

  /// `GET /hls/<video_id>/index.m3u8`: плейлист из кеша сервера
  /// (app/http/hls.py: PLAYLIST_NAME).
  @override
  Uri hlsUrl(int videoId) =>
      Uri.parse('https://$host:$port/hls/$videoId/index.m3u8');

  /// `GET /subs/<file_id>`: субтитры (VTT как есть, SRT конвертируется).
  @override
  Uri subsUrl(int fileId) => Uri.parse('https://$host:$port/subs/$fileId');

  /// `GET /thumb/<video_id>`: обложка с ETag (app/http/media.py).
  @override
  Uri thumbUrl(int videoId) => Uri.parse('https://$host:$port/thumb/$videoId');

  /// Строка называет только адрес: ключ и пин - секреты и не печатаются
  /// (SEC-3, тот же договор, что у MediaSource и ChoreiaError).
  @override
  String toString() => 'ApiClient($host:$port)';

  /// Человек у сервера (§5, §7): адрес этой машины и право `server_config` -
  /// тот же класс доверия, что `server_side()` в app/http/context.py. У окна
  /// dev-запуска адрес loopback по построению: слушатель поднят на 127.0.0.1
  /// (app/gui.py run/--dev-window пишет serve_bind=loopback до старта).
  @override
  bool serverSideUi(Access access) =>
      kLoopbackHosts.contains(host) && access.has('server_config');

  /// Окно ходит к живому слушателю - http-режим всегда (мост окна удалён с
  /// переложением запуска; страница клиента и Flutter-окно работают по HTTP).
  @override
  bool get httpMode => true;

  /// POST /pair без Bearer - проводка та же, что pairThisBrowser (app.js:4657):
  /// тело `[{code}]`; код ответа и payload сервера лежат как есть - причину
  /// отказа называет текст сервера (§5), здесь ничего не выдумывается.
  @override
  Future<Map<String, Object?>> pair(String code) async {
    final client = HttpClient()..badCertificateCallback = _trust;
    try {
      final uri = Uri.parse('https://$host:$port/pair');
      final request = await client.openUrl('POST', uri);
      request.headers.contentType = ContentType.json;
      final bodyBytes = utf8.encode(jsonEncode(<Map<String, Object?>>[
        <String, Object?>{'code': code},
      ]));
      request.headers.contentLength = bodyBytes.length;
      request.add(bodyBytes);
      final response = await request.close();
      final text = await utf8.decoder.bind(response).join();
      final decoded = text.isEmpty ? null : jsonDecode(text);
      if (decoded is Map<String, Object?>) {
        return <String, Object?>{'status': response.statusCode, 'body': decoded};
      }
      // Ответ не разобран: причина названа текстом бэкенда (http.bad_json),
      // а не молчанием и не выдуманным «привязка не прошла».
      return <String, Object?>{
        'status': response.statusCode,
        'body': <String, Object?>{
          'error': '${AppI18n.text((l10n) => l10n.httpBadJson, kBadJsonText)}: '
              '${_clip(text)}', 'code': 'bad_json',
        },
      };
    } on Object catch (error) {
      throw ApiFailure('pair', 'канал не открыт: $error');
    } finally {
      client.close();
    }
  }

  /// Доверие по пину: сертификат принимается только если его DER совпал
  /// с закрепленным sha256. Иначе отказ называется причиной, а не молчит.
  bool _trust(X509Certificate certificate, String host, int port) {
    final der = _derFromPem(certificate.pem);
    if (der == null) {
      stderr.writeln('TLS: сертификат не разобран из PEM - отказ');
      return false;
    }
    final digest = sha256.convert(der).toString();
    if (digest != certSha256) {
      stderr.writeln('TLS: отпечаток сертификата $digest не совпал с '
          'пином $certSha256 - отказ');
      return false;
    }
    return true;
  }
}

class ApiFailure implements Exception {
  ApiFailure(this.target, this.reason);
  final String target;
  final String reason;

  @override
  String toString() => '$target: $reason';
}

List<int>? _derFromPem(String pem) {
  final lines = pem.split('\n');
  final start = lines.indexOf('-----BEGIN CERTIFICATE-----');
  final end = lines.indexOf('-----END CERTIFICATE-----');
  if (start < 0 || end <= start) return null;
  final body = lines.sublist(start + 1, end).map((l) => l.trim()).join();
  try {
    return base64.decode(body);
  } catch (error) {
    return null;
  }
}

String _clip(String text, [int max = 180]) =>
    text.length <= max ? text : text.substring(0, max);
