// SPDX-License-Identifier: MIT

import 'package:flutter/services.dart';

import 'choreia_platform.dart';

/// [ChoreiaPlatform] implementation backed by the native plugin channel.
///
/// This class is internal to the package; hosts depend on [ChoreiaPlatform].
class MethodChannelChoreiaPlatform implements ChoreiaPlatform {
  /// Creates the seam, optionally with an injected [channel] for tests.
  MethodChannelChoreiaPlatform({MethodChannel? channel})
    : _channel = channel ?? const MethodChannel('choreia');

  final MethodChannel _channel;

  @override
  Future<String?> platformVersion() {
    return _channel.invokeMethod<String>('getPlatformVersion');
  }
}
