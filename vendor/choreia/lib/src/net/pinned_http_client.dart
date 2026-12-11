// SPDX-License-Identifier: MIT

import 'dart:io';
import 'dart:typed_data';

import 'package:crypto/crypto.dart' as crypto;

import '../api/errors.dart';

/// Named refusal: the peer certificate does not match the configured pin.
///
/// Carries no certificate, fingerprint or pin text, so it is safe to surface
/// and to log (SEC-3).
final class PinMismatchException implements Exception {
  const PinMismatchException();

  @override
  String toString() => 'PinMismatchException';
}

/// Parses a hex sha256 DER pin (64 hex characters) into its 32 bytes.
///
/// Returns `null` when [pin] is not exactly 64 hex characters; the caller
/// turns that into the named `pin_format` refusal. Case-insensitive, matching
/// [MediaSource.normalizedCertSha256].
Uint8List? parsePinHex(String pin) {
  final String text = pin.trim().toLowerCase();
  if (text.length != 64 || !_pinPattern.hasMatch(text)) {
    return null;
  }
  final Uint8List out = Uint8List(32);
  for (int i = 0; i < 32; i++) {
    out[i] = int.parse(text.substring(i * 2, i * 2 + 2), radix: 16);
  }
  return out;
}

/// Whether the sha256 of [der] equals [expected].
///
/// The comparison reuses `Digest.==` from package:crypto, which accumulates
/// the XOR of every byte without an early exit (constant time), instead of
/// comparing hex strings.
bool pinMatchesDer(Uint8List der, Uint8List expected) {
  return crypto.sha256.convert(der) == crypto.Digest(expected);
}

/// Creates an [HttpClient] that trusts the system CA store, or - when
/// [certSha256] is given - only a certificate whose sha256 DER digest matches
/// the pin (IF-4, SEC-4).
///
/// Two barriers are installed for a pin:
///
/// 1. `badCertificateCallback` checks the DER digest of unverifiable
///    certificates;
/// 2. `connectionFactory` performs the TLS handshake itself and verifies
///    `peerCertificate` afterwards. This closes the hole of barrier 1: for a
///    CA-valid certificate the callback is never invoked, but the pin is
///    still checked before the client sends one byte of the request.
///
/// A mismatch throws [PinMismatchException]. Throws [ChoreiaError] with code
/// `pin_format` when [certSha256] is not 64 hex characters. The pin and the
/// certificate fingerprint are never logged (SEC-3).
HttpClient createPinnedHttpClient({String? certSha256}) {
  final HttpClient client = HttpClient();
  if (certSha256 == null) {
    return client;
  }
  final Uint8List? expected = parsePinHex(certSha256);
  if (expected == null) {
    client.close(force: true);
    throw ChoreiaError(
      kind: ChoreiaErrorKind.internal,
      code: 'pin_format',
      message: 'certSha256: expected 64 hex characters of a sha256 DER digest',
    );
  }
  client.badCertificateCallback =
      (X509Certificate certificate, String host, int port) {
        return pinMatchesDer(certificate.der, expected);
      };
  client.connectionFactory = (Uri url, String? proxyHost, int? proxyPort) {
    return _pinnedConnection(url, proxyHost, proxyPort, expected);
  };
  return client;
}

/// TLS connection with a pin check before the request is written.
///
/// The handshake callback applies the pin (barrier 1) and the certificate is
/// re-checked after the handshake (barrier 2) so a CA-valid certificate is
/// also covered. On mismatch the socket is destroyed and
/// [PinMismatchException] is thrown; nothing about the certificate or the pin
/// is included in the error.
Future<ConnectionTask<Socket>> _pinnedConnection(
  Uri url,
  String? proxyHost,
  int? proxyPort,
  Uint8List expected,
) async {
  if (proxyHost != null || proxyPort != null) {
    throw const SocketException(
      'a certificate pin does not support proxy connections',
    );
  }
  bool pinRejected = false;
  final ConnectionTask<SecureSocket> task = await SecureSocket.startConnect(
    url.host,
    url.port,
    onBadCertificate: (X509Certificate certificate) {
      final bool matches = pinMatchesDer(certificate.der, expected);
      if (!matches) {
        pinRejected = true;
      }
      return matches;
    },
  );
  try {
    final SecureSocket socket = await task.socket;
    final X509Certificate? certificate = socket.peerCertificate;
    if (certificate == null || !pinMatchesDer(certificate.der, expected)) {
      socket.destroy();
      throw const PinMismatchException();
    }
    return task;
  } on PinMismatchException {
    rethrow;
  } on HandshakeException {
    if (pinRejected) {
      throw const PinMismatchException();
    }
    rethrow;
  }
}

final RegExp _pinPattern = RegExp(r'^[0-9a-f]{64}$');
