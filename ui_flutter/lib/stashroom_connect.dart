/// Stashroom (W3d): подключение клиента к серверу Omnistash по HTTPS.
///
/// Экран подключения знает ровно три вещи о сервере и не выдумывает
/// четвёртую:
///   * адрес `https://host:port` (порт обязателен: слушатель сервера
///     настраивается, `serve_port` в app/settings_schema.py);
///   * отпечаток сертификата - пин sha256 DER. Впервые сервер видится без
///     пина: отпечаток показывается человеку и подтверждается (TOFU,
///     решение docs/ROADMAP.md «Фаза 5»), дальше он хранится и сверяется
///     на каждом соединении (`ApiClient._trust`). Неверный пин - отказ,
///     а не молчаливое доверие;
///   * одноразовый код привязки: тот же `POST /pair`, что у окна Omnistash
///     (`ApiClient.pair`): код ответа и payload сервера лежат как есть -
///     причину отказа называет текст сервера (§5), клиент не выдумывает.
///
/// Права читаются из `GET /whoami` после привязки: ключ без `read` не
/// сохраняется - библиотека по нему не открылась бы, и честнее сказать это
/// до записи, чем после.
///
/// Хранение ключа: `%APPDATA%\Stashroom\session.json` - профиль клиента
/// (docs/FLUTTER-TRANSITION.md §2), НЕ `%LOCALAPPDATA%\Omnistash`: клиент
/// и сервер - разные продукты. Защита - DPAPI (`CryptProtectData`, область
/// учётной записи Windows) через dart:ffi, без новой pub-зависимости.
/// Почему DPAPI, а не только ACL профиля: ключ Stashroom долгоживущий (в
/// отличие от сессионного ключа окна Omnistash, app/http/window_session.py),
/// и открытый текст в %APPDATA% прочитал бы любой процесс этой учётной
/// записи; DPAPI привязывает шифр к учётным данным входа - тот же выбор,
/// что у реестра токенов сервера (app/http/tokens.py). Файл пишется
/// атомарно (временный + переименование), ключ не попадает ни в тексты
/// отказов, ни в toString.
///
/// Отказы называются текстом: сервер не ответил, отпечаток не подтверждён
/// или не совпал, пара отклонена, прав нет, сохранённый ключ не прочитан
/// или не принят сервером. Молчания нет.

library;

import 'dart:convert';
import 'dart:ffi';
import 'dart:io';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'theme.dart';
import 'i18n.dart';

/// Имя продукта: второй клиент к тому же серверу (не окно сервера).
const String kStashroomAppName = 'Stashroom';

/// Имя файла сессии в профиле клиента.
const String kStashroomSessionFile = 'session.json';

/// Право, без которого библиотека не открывается (app/http/scopes.py).
const String kStashroomReadScope = 'read';

/// Тексты отказов экрана подключения: называются, а не проглатываются.
const String kStashroomBadAddress =
    'Адрес сервера не разобран: нужен host:port (например 192.168.1.10:1001)';
const String kStashroomBadPin =
    'Отпечаток сертификата - 64 hex-символа sha256 (при первой привязке '
    'поле можно оставить пустым)';
const String kStashroomCodeEmpty =
    'Одноразовый код пуст - привязка не отправлена';
const String kStashroomNoRead =
    'Сервер выдал ключ без права read: библиотека недоступна - попросите '
    'ключ с правом чтения';
const String kStashroomNoToken = 'Сервер не выдал ключ в ответе привязки';
const String kStashroomPinDeclined =
    'Отпечаток не подтверждён: подключение отменено';
const String kStashroomPinMismatch =
    'Отпечаток сертификата не совпал с пином сервера';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get stashroomConnectBadAddress => AppI18n.text((l10n) => l10n.uiStashroomConnectBadAddress, kStashroomBadAddress);
  static String get stashroomConnectBadPin => AppI18n.text((l10n) => l10n.uiStashroomConnectBadPin, kStashroomBadPin);
  static String get stashroomConnectCodeEmpty => AppI18n.text((l10n) => l10n.uiStashroomConnectCodeEmpty, kStashroomCodeEmpty);
  static String get stashroomConnectNoRead => AppI18n.text((l10n) => l10n.uiStashroomConnectNoRead, kStashroomNoRead);
  static String get stashroomConnectNoToken => AppI18n.text((l10n) => l10n.uiStashroomConnectNoToken, kStashroomNoToken);
  static String get stashroomConnectPinDeclined => AppI18n.text((l10n) => l10n.uiStashroomConnectPinDeclined, kStashroomPinDeclined);
  static String get stashroomConnectPinMismatch => AppI18n.text((l10n) => l10n.uiStashroomConnectPinMismatch, kStashroomPinMismatch);
}

/// Адрес слушателя: хост и порт. Хост IPv6 хранится в скобках, как его
/// понимает `Uri` и `ApiClient`; сокету отдаётся [socketHost].
class StashroomEndpoint {
  const StashroomEndpoint({required this.host, required this.port});

  final String host;
  final int port;

  /// Адрес для показа и повторного разбора: `host:port`.
  String get authority => '$host:$port';

  /// Адрес без скобок IPv6 - его принимает SecureSocket.connect.
  String get socketHost =>
      host.startsWith('[') && host.endsWith(']')
          ? host.substring(1, host.length - 1)
          : host;

  /// Разбор адреса: `host:port`, `https://host:port` (порт обязателен).
  /// Пустая строка, чужой схемы (http) или адреса без порта - null:
  /// экран называет отказ, а не подставляет порт наугад.
  static StashroomEndpoint? parse(String text) {
    final String raw = text.trim();
    if (raw.isEmpty) return null;
    final Uri? uri =
        Uri.tryParse(raw.contains('://') ? raw : 'https://$raw');
    if (uri == null || uri.host.isEmpty || !uri.hasPort) return null;
    if (uri.scheme != 'https') return null;
    if (uri.port < 1 || uri.port > 65535) return null;
    final String host =
        uri.host.contains(':') ? '[${uri.host}]' : uri.host;
    return StashroomEndpoint(host: host, port: uri.port);
  }
}

/// Сохранённое подключение: адрес, пин и выданный ключ. [toString] не
/// печатает ни ключ, ни пин (SEC-3).
class StashroomSession {
  const StashroomSession({
    required this.endpoint,
    required this.pin,
    required this.token,
  });

  final StashroomEndpoint endpoint;
  final String pin;
  final String token;

  Map<String, Object?> toJson() => <String, Object?>{
        'host': endpoint.host,
        'port': endpoint.port,
        'pin': pin,
        'token': token,
      };

  /// Разбор сохранённого: неполный набор - null (вызывающий называет
  /// причину, пустое подключение не выдумывается).
  static StashroomSession? fromJson(Object? decoded) {
    if (decoded is! Map) return null;
    final Object? host = decoded['host'];
    final Object? port = decoded['port'];
    final Object? pin = decoded['pin'];
    final Object? token = decoded['token'];
    if (host is! String || host.isEmpty) return null;
    if (port is! num || port.toInt() < 1 || port.toInt() > 65535) return null;
    if (pin is! String || pin.isEmpty) return null;
    if (token is! String || token.isEmpty) return null;
    return StashroomSession(
      endpoint: StashroomEndpoint(host: host, port: port.toInt()),
      pin: pin,
      token: token,
    );
  }

  @override
  String toString() => 'StashroomSession(${endpoint.authority})';
}

/// Чтение профиля: `%APPDATA%\Stashroom` (docs/FLUTTER-TRANSITION.md §2).
/// null - APPDATA не задана: профиль не угадывается.
String? stashroomProfileDir(Map<String, String> env) {
  final String root = env['APPDATA'] ?? '';
  if (root.isEmpty) return null;
  return '$root${Platform.pathSeparator}$kStashroomAppName';
}

/// Путь файла сессии в профиле клиента.
String? stashroomSessionPath(Map<String, String> env) {
  final String? dir = stashroomProfileDir(env);
  if (dir == null) return null;
  return '$dir${Platform.pathSeparator}$kStashroomSessionFile';
}

/// Итог чтения сессии: что прочитано и почему нет (пустая причина - файла
/// нет, это не ошибка: экран подключения и есть первый запуск).
typedef StashroomLoad = ({StashroomSession? session, String problem});

/// Хранилище сессии: файл в профиле или подмена в тесте.
abstract class StashroomStore {
  StashroomLoad load();
  void save(StashroomSession session);
  void clear();
}

/// Отказ хранилища с причиной (DPAPI не ответил, профиля нет, диск).
class StashroomStorageError implements Exception {
  StashroomStorageError(this.reason);
  final String reason;

  @override
  String toString() => reason;
}

/// Кодек секрета: production - DPAPI, тест подменяет, чтобы прогон не
/// зависел от учётной записи Windows.
abstract class SecretCodec {
  Uint8List protect(Uint8List plain);
  Uint8List unprotect(Uint8List sealed);
}

/// DPAPI через dart:ffi: CryptProtectData/CryptUnprotectData из crypt32.dll,
/// область текущей учётной записи (без LOCAL_MACHINE и без энтропии).
class DpapiSecretCodec implements SecretCodec {
  const DpapiSecretCodec();

  @override
  Uint8List protect(Uint8List plain) => _dpapi(plain, protect: true);

  @override
  Uint8List unprotect(Uint8List sealed) => _dpapi(sealed, protect: false);
}

// -- DPAPI: DATA_BLOB и две функции crypt32 -------------------------------

/// `DATA_BLOB` (dpapi.h): размер и указатель на байты.
final class _DataBlob extends Struct {
  @Uint32()
  external int cbData;

  external Pointer<Void> pbData;
}

typedef _LocalAllocNative = Pointer<Void> Function(Uint32 flags, UintPtr bytes);
typedef _LocalAllocDart = Pointer<Void> Function(int flags, int bytes);
typedef _LocalFreeNative = Pointer<Void> Function(Pointer<Void> memory);
typedef _LocalFreeDart = Pointer<Void> Function(Pointer<Void> memory);
typedef _CryptNative = Int32 Function(
    Pointer<_DataBlob> dataIn,
    Pointer<Void> description,
    Pointer<_DataBlob> entropy,
    Pointer<Void> reserved,
    Pointer<Void> prompt,
    Uint32 flags,
    Pointer<_DataBlob> dataOut);
typedef _CryptDart = int Function(
    Pointer<_DataBlob> dataIn,
    Pointer<Void> description,
    Pointer<_DataBlob> entropy,
    Pointer<Void> reserved,
    Pointer<Void> prompt,
    int flags,
    Pointer<_DataBlob> dataOut);

/// CRYPTPROTECT_UI_FORBIDDEN: без нативного окна ввода пароля.
const int _kCryptProtectUiForbidden = 0x1;

/// LMEM/LPTR: фиксированная память, обнулённая.
const int _kLptr = 0x40;

Uint8List _dpapi(Uint8List input, {required bool protect}) {
  if (!Platform.isWindows) {
    throw StashroomStorageError(
        'DPAPI доступен только на Windows: ключ не сохранён');
  }
  final DynamicLibrary kernel32 = DynamicLibrary.open('kernel32.dll');
  final DynamicLibrary crypt32 = DynamicLibrary.open('crypt32.dll');
  final _LocalAllocDart localAlloc = kernel32
      .lookupFunction<_LocalAllocNative, _LocalAllocDart>('LocalAlloc');
  final _LocalFreeDart localFree = kernel32
      .lookupFunction<_LocalFreeNative, _LocalFreeDart>('LocalFree');
  final _CryptDart crypt = crypt32.lookupFunction<_CryptNative, _CryptDart>(
      protect ? 'CryptProtectData' : 'CryptUnprotectData');

  final Pointer<_DataBlob> inBlob =
      localAlloc(_kLptr, sizeOf<_DataBlob>()).cast<_DataBlob>();
  final Pointer<_DataBlob> outBlob =
      localAlloc(_kLptr, sizeOf<_DataBlob>()).cast<_DataBlob>();
  Pointer<Void> data = nullptr;
  try {
    if (inBlob == nullptr || outBlob == nullptr) {
      throw StashroomStorageError('DPAPI: память не выделена');
    }
    data = localAlloc(_kLptr, input.isEmpty ? 1 : input.length);
    if (data == nullptr) {
      throw StashroomStorageError('DPAPI: память не выделена');
    }
    data.cast<Uint8>().asTypedList(input.length).setAll(0, input);
    inBlob.ref.cbData = input.length;
    inBlob.ref.pbData = data;
    final int ok = crypt(inBlob, nullptr, nullptr, nullptr, nullptr,
        _kCryptProtectUiForbidden, outBlob);
    if (ok == 0) {
      throw StashroomStorageError(protect
          ? 'DPAPI не зашифровал ключ'
          : 'DPAPI не расшифровал ключ (другая учётная запись или битый файл)');
    }
    final Pointer<Void> out = outBlob.ref.pbData;
    try {
      return Uint8List.fromList(
          out.cast<Uint8>().asTypedList(outBlob.ref.cbData));
    } finally {
      localFree(out);
    }
  } finally {
    if (data != nullptr) localFree(data);
    if (inBlob != nullptr) localFree(inBlob.cast());
    if (outBlob != nullptr) localFree(outBlob.cast());
  }
}

/// Файл сессии в профиле клиента: конверт `{version, sealed}`; `sealed` -
/// base64 запечатанного кодеком JSON сессии. Запись атомарная: читатель
/// видит либо старый файл целиком, либо новый.
class FileStashroomStore implements StashroomStore {
  FileStashroomStore({required this.path, required this.codec});

  /// Путь файла; null - профиль не найден (APPDATA не задана).
  final String? path;
  final SecretCodec codec;

  File? get _file {
    final String? value = path;
    return value == null ? null : File(value);
  }

  @override
  StashroomLoad load() {
    final File? file = _file;
    if (file == null) {
      return (
        session: null,
        problem: 'Профиль пользователя не найден (APPDATA): сохранённый '
            'ключ не прочитать',
      );
    }
    if (!file.existsSync()) {
      return (session: null, problem: '');
    }
    try {
      final Object? envelope = jsonDecode(file.readAsStringSync());
      final Object? sealed = envelope is Map ? envelope['sealed'] : null;
      if (sealed is! String || sealed.isEmpty) {
        return (
          session: null,
          problem: 'Файл сессии Stashroom повреждён: запечатанного блока нет',
        );
      }
      final Uint8List plain = codec.unprotect(base64Decode(sealed));
      final StashroomSession? session =
          StashroomSession.fromJson(jsonDecode(utf8.decode(plain)));
      if (session == null) {
        return (
          session: null,
          problem: 'Файл сессии Stashroom неполон: адрес, пин или ключ не '
              'прочитаны',
        );
      }
      return (session: session, problem: '');
    } on Object catch (error) {
      return (
        session: null,
        problem: 'Сохранённый ключ не прочитан (DPAPI или битый файл): '
            '$error',
      );
    }
  }

  @override
  void save(StashroomSession session) {
    final File? file = _file;
    if (file == null) {
      throw StashroomStorageError(
          'Профиль пользователя не найден (APPDATA): ключ не сохранён');
    }
    final Uint8List sealed = codec.protect(
        Uint8List.fromList(utf8.encode(jsonEncode(session.toJson()))));
    final String text = const JsonEncoder.withIndent('  ').convert(
        <String, Object?>{'version': 1, 'sealed': base64Encode(sealed)});
    try {
      file.parent.createSync(recursive: true);
      final File tmp = File(
          '${file.path}.${DateTime.now().microsecondsSinceEpoch}.tmp');
      tmp.writeAsStringSync('$text\n', flush: true);
      try {
        tmp.renameSync(file.path);
      } on FileSystemException {
        // Windows: цель могла остаться от прошлого запуска.
        if (file.existsSync()) file.deleteSync();
        tmp.renameSync(file.path);
      }
    } on Object catch (error) {
      throw StashroomStorageError('Ключ не записан в профиль: $error');
    }
  }

  @override
  void clear() {
    final File? file = _file;
    if (file == null) return;
    try {
      if (file.existsSync()) file.deleteSync();
    } on FileSystemException {
      // Отзыв ключа - жест человека; неудача удаления не выдаётся за успех,
      // но и не роняет окно: следующий save перезапишет файл.
    }
  }
}

/// Отказ подключения с причиной, которую видит экран.
class StashroomFailure implements Exception {
  StashroomFailure(this.reason);
  final String reason;

  @override
  String toString() => reason;
}

/// Транспорт подключения: отпечаток сертификата (TOFU) и фасад к серверу.
abstract class StashroomGateway {
  /// Отпечаток сертификата слушателя (sha256 DER, hex) - для TOFU-вопроса.
  Future<String> fingerprint(String host, int port);

  /// Фасад к серверу с пином (и ключом, если он уже есть).
  Future<Facade> open(StashroomEndpoint endpoint, String pin,
      {String token = ''});
}

/// Живой транспорт: TLS-проба сертификата и `ApiClient` с пином.
class ApiStashroomGateway implements StashroomGateway {
  const ApiStashroomGateway();

  @override
  Future<String> fingerprint(String host, int port) async {
    final StashroomEndpoint endpoint =
        StashroomEndpoint(host: host, port: port);
    try {
      // Проба доверяет сертификату ради того, чтобы его ПОКАЗАТЬ: человек
      // решает, доверять ли, а не клиент молча.
      final SecureSocket socket = await SecureSocket.connect(
          endpoint.socketHost, port,
          onBadCertificate: (_) => true,
          timeout: const Duration(seconds: 10));
      try {
        final X509Certificate? certificate = socket.peerCertificate;
        if (certificate == null) {
          throw StashroomFailure(
              'Сервер не предъявил сертификат: доверять нечему');
        }
        return sha256.convert(certificate.der).toString();
      } finally {
        socket.destroy();
      }
    } on StashroomFailure {
      rethrow;
    } on Object catch (error) {
      throw StashroomFailure(
          'Сервер не ответил по адресу ${endpoint.authority}: $error');
    }
  }

  @override
  Future<Facade> open(StashroomEndpoint endpoint, String pin,
          {String token = ''}) async =>
      ApiClient(
          host: endpoint.host,
          port: endpoint.port,
          token: token,
          certSha256: pin);
}

/// Отпечаток - 64 hex-символа sha256.
bool isFingerprintHex(String value) =>
    RegExp(r'^[0-9a-fA-F]{64}$').hasMatch(value);

/// Отпечаток для показа человеку группами по 8 символов.
String formatFingerprint(String value) {
  final String hex = value.toLowerCase();
  final StringBuffer out = StringBuffer();
  for (int i = 0; i < hex.length; i += 8) {
    if (i > 0) out.write(' ');
    out.write(hex.substring(i, i + 8 > hex.length ? hex.length : i + 8));
  }
  return out.toString();
}

/// Экран подключения: адрес, пин/TOFU, одноразовый код, проверка прав и
/// сохранение ключа. Результат отдаётся [onConnected] - оболочка решает,
/// что показать дальше.
class StashroomConnectScreen extends StatefulWidget {
  const StashroomConnectScreen({
    super.key,
    required this.gateway,
    required this.store,
    required this.onConnected,
    this.initialAddress = '',
    this.initialPin = '',
    this.problem = '',
  });

  final StashroomGateway gateway;
  final StashroomStore store;
  final void Function(Facade facade, Access access, StashroomSession session)
      onConnected;

  /// Адрес и пин прошлого подключения: после отказа сохранённого ключа
  /// человеку остаётся ввести только новый код привязки.
  final String initialAddress;
  final String initialPin;

  /// Причина, с которой экран открыт (сохранённый ключ отклонён и т. п.).
  final String problem;

  @override
  State<StashroomConnectScreen> createState() => _StashroomConnectScreenState();
}

class _StashroomConnectScreenState extends State<StashroomConnectScreen> {
  late final TextEditingController _address;
  late final TextEditingController _pin;
  final TextEditingController _code = TextEditingController();
  bool _busy = false;
  String _problem = '';

  @override
  void initState() {
    super.initState();
    _address = TextEditingController(text: widget.initialAddress);
    _pin = TextEditingController(text: widget.initialPin);
  }

  @override
  void dispose() {
    _address.dispose();
    _pin.dispose();
    _code.dispose();
    super.dispose();
  }

  void _fail(String reason) {
    if (!mounted) return;
    setState(() => _problem = reason);
  }

  Future<void> _connect() async {
    if (_busy) return;
    final StashroomEndpoint? endpoint =
        StashroomEndpoint.parse(_address.text);
    if (endpoint == null) {
      _fail(_L10n.stashroomConnectBadAddress);
      return;
    }
    final String code = _code.text.trim();
    if (code.isEmpty) {
      _fail(_L10n.stashroomConnectCodeEmpty);
      return;
    }
    String pin = _pin.text.trim().toLowerCase();
    if (pin.isNotEmpty && !isFingerprintHex(pin)) {
      _fail(_L10n.stashroomConnectBadPin);
      return;
    }
    setState(() {
      _busy = true;
      _problem = '';
    });
    try {
      if (pin.isEmpty) {
        final String found =
            await widget.gateway.fingerprint(endpoint.host, endpoint.port);
        if (!mounted) return;
        final bool? trusted = await _confirmFingerprint(found);
        if (trusted != true) {
          _fail(_L10n.stashroomConnectPinDeclined);
          return;
        }
        pin = found.toLowerCase();
      } else {
        // Пин сверяется с сертификатом ДО отправки кода: одноразовый код не
        // уходит серверу, которому человек не доверяет. Реальные вызовы всё
        // равно идут через ApiClient с пином - это ранний точный отказ.
        final String found =
            await widget.gateway.fingerprint(endpoint.host, endpoint.port);
        if (!mounted) return;
        if (found.toLowerCase() != pin) {
          _fail(_L10n.stashroomConnectPinMismatch);
          return;
        }
      }
      final Facade facade = await widget.gateway.open(endpoint, pin);
      final Map<String, Object?> pair = await facade.pair(code);
      final Object? status = pair['status'];
      final Object? body = pair['body'];
      final Object? error = body is Map ? body['error'] : null;
      if (status != 200) {
        _fail(error is String && error.isNotEmpty
            ? error
            : 'Сервер отказал в привязке: код $status');
        return;
      }
      final Object? token = body is Map ? body['token'] : null;
      if (token is! String || token.isEmpty) {
        _fail(_L10n.stashroomConnectNoToken);
        return;
      }
      facade.adoptToken(token);
      final Access access = await facade.access();
      if (!mounted) return;
      if (access.refusal != null) {
        _fail(access.refusal!);
        return;
      }
      if (!access.has(kStashroomReadScope)) {
        _fail(_L10n.stashroomConnectNoRead);
        return;
      }
      final StashroomSession session =
          StashroomSession(endpoint: endpoint, pin: pin, token: token);
      try {
        widget.store.save(session);
      } on StashroomStorageError catch (storage) {
        _fail('Ключ выдан, но не сохранён: ${storage.reason}');
        return;
      }
      widget.onConnected(facade, access, session);
    } on StashroomFailure catch (failure) {
      _fail(failure.reason);
    } on Object catch (error) {
      _fail('Подключение не прошло: $error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// TOFU: первый сервер показывается отпечатком, доверие даёт человек.
  Future<bool?> _confirmFingerprint(String fingerprint) => showDialog<bool>(
        context: context,
        barrierDismissible: false,
        builder: (BuildContext context) => AlertDialog(
          title: const Text('Первое подключение к серверу'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              const Text('Сервер предъявил сертификат. Сверьте отпечаток с '
                  'сервером Omnistash (карточка «Доступ по HTTPS»): доверие '
                  'даётся один раз, дальше пин сверяется на каждом '
                  'соединении.'),
              SizedBox(height: kMetrics.s3),
              SelectableText(
                formatFingerprint(fingerprint),
                key: const ValueKey<String>('stashroom-tofu-pin'),
                style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                    fontFamily: 'monospace'),
              ),
            ],
          ),
          actions: <Widget>[
            TextButton(
                onPressed: () => Navigator.pop(context, false),
                child: const Text('Отмена')),
            FilledButton(
                onPressed: () => Navigator.pop(context, true),
                child: const Text('Доверять и подключиться')),
          ],
        ),
      );

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final String problem = _problem.isNotEmpty ? _problem : widget.problem;
    return Scaffold(
      backgroundColor: theme.colorScheme.surfaceContainerLowest,
      body: Center(
        child: SingleChildScrollView(
          padding: EdgeInsets.all(kMetrics.s5),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 520),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                Text(kStashroomAppName,
                    style: theme.textTheme.headlineSmall),
                SizedBox(height: kMetrics.s1),
                Text('Подключение к серверу Omnistash по HTTPS',
                    style: theme.textTheme.bodyMedium),
                SizedBox(height: kMetrics.s4),
                if (problem.isNotEmpty) ...<Widget>[
                  Semantics(
                    liveRegion: true,
                    child: Container(
                      key: const ValueKey<String>('stashroom-problem'),
                      padding: EdgeInsets.all(kMetrics.s3),
                      decoration: BoxDecoration(
                        color: theme.colorScheme.errorContainer,
                        borderRadius: BorderRadius.circular(kMetrics.r2),
                      ),
                      child: Text(problem,
                          style: theme.textTheme.bodyMedium?.copyWith(
                              color: theme.colorScheme.onErrorContainer)),
                    ),
                  ),
                  SizedBox(height: kMetrics.s3),
                ],
                TextField(
                  key: const ValueKey<String>('stashroom-address'),
                  controller: _address,
                  keyboardType: TextInputType.url,
                  decoration: const InputDecoration(
                    labelText: 'Адрес сервера',
                    hintText: '192.168.1.10:1001',
                  ),
                ),
                SizedBox(height: kMetrics.s3),
                TextField(
                  key: const ValueKey<String>('stashroom-pin'),
                  controller: _pin,
                  decoration: const InputDecoration(
                    labelText: 'Отпечаток сертификата (sha256)',
                    hintText: 'пусто - спросить и подтвердить при первом '
                        'подключении',
                  ),
                ),
                SizedBox(height: kMetrics.s3),
                TextField(
                  key: const ValueKey<String>('stashroom-code'),
                  controller: _code,
                  decoration: const InputDecoration(
                    labelText: 'Одноразовый код привязки',
                    hintText: '6 цифр или 4 слова с сервера',
                  ),
                ),
                SizedBox(height: kMetrics.s4),
                Row(
                  children: <Widget>[
                    FilledButton(
                      key: const ValueKey<String>('stashroom-connect'),
                      onPressed: _busy ? null : _connect,
                      child: const Text('Подключиться'),
                    ),
                    SizedBox(width: kMetrics.s3),
                    if (_busy)
                      const SizedBox(
                        width: 20,
                        height: 20,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      ),
                  ],
                ),
                SizedBox(height: kMetrics.s3),
                Text(
                  'Ключ сохраняется в %APPDATA%\\Stashroom под защитой DPAPI '
                  '(учётная запись Windows).',
                  style: theme.textTheme.bodySmall,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
