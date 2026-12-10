/// Узкий доступ к байтовым маршрутам сервера: адреса медиа, субтитров,
/// обложек и HLS-плейлиста плюс ключ и пин, которыми они открываются.
///
/// Реализация - `ApiClient` (тот же адрес, ключ и пин, что у фасада):
/// экран плеера не тянет весь `Facade`, ему нужны только адреса байтов и
/// реквизиты доверия. Пути - те же, что у сервера (app/http/server.py,
/// app/http/media.py, app/http/hls.py): `/media/<file_id>` и
/// `/subs/<file_id>` - байты дорожки и субтитров под `watch`,
/// `/thumb/<video_id>` - обложка под `read`, `/hls/<video_id>/index.m3u8` -
/// HLS-плейлист под `watch`.
///
/// Секреты: [token] и [certSha256] - секреты (SEC-3). Реализация обязана не
/// печатать их в `toString` и не класть в тексты отказов; [host] и [port] -
/// адрес слушателя, они не секрет.
library;

/// Доступ к байтовым маршрутам сервера и реквизитам доверия.
abstract interface class MediaAccess {
  /// Адрес байтов дорожки: `GET /media/<file_id>` (Range, право `watch`).
  Uri mediaUrl(int fileId);

  /// Адрес HLS-плейлиста: `GET /hls/<video_id>/index.m3u8` (право `watch`).
  Uri hlsUrl(int videoId);

  /// Адрес субтитров: `GET /subs/<file_id>` (VTT или SRT на лету, `watch`).
  Uri subsUrl(int fileId);

  /// Адрес обложки: `GET /thumb/<video_id>` (ETag, право `read`).
  Uri thumbUrl(int videoId);

  /// Предъявляемый ключ доступа; значение не печатается (SEC-3).
  String get token;

  /// sha256 DER сертификата слушателя для пина TLS; `null` - доверие CA.
  /// Значение не печатается (SEC-3).
  String? get certSha256;

  /// Адрес слушателя (не секрет).
  String get host;

  /// Порт слушателя (не секрет).
  int get port;
}
