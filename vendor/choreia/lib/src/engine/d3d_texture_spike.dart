// SPDX-License-Identifier: MIT

import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

/// Internal spike API: a Flutter external texture backed by a shared D3D11
/// texture rendered by the Windows plugin.
///
/// This is a proof of the GPU-surface path (DXGI shared handle) and is not part
/// of the stable player API: it will be replaced by the real video surface.
class D3dTextureSpike {
  D3dTextureSpike._(this.textureId);

  /// The channel served by the native plugin.
  static const MethodChannel _channel = MethodChannel('choreia');

  /// Identifier of the registered Flutter external texture.
  final int textureId;

  bool _disposed = false;

  /// Asks the native plugin to create and register the texture.
  ///
  /// Returns `null` when the platform has no texture registrar or the D3D11
  /// resources could not be created.
  static Future<D3dTextureSpike?> create() async {
    final int? textureId =
        await _channel.invokeMethod<int>('createD3dTextureSpike');
    if (textureId == null || textureId < 0) {
      return null;
    }
    return D3dTextureSpike._(textureId);
  }

  /// Native frame counters, or `null` when the texture is gone.
  Future<Map<String, int>?> stats() async {
    if (_disposed) {
      return null;
    }
    final Map<Object?, Object?>? raw =
        await _channel.invokeMethod<Map<Object?, Object?>>(
      'getD3dTextureSpikeStats',
    );
    if (raw == null) {
      return null;
    }
    return <String, int>{
      for (final MapEntry<Object?, Object?> entry in raw.entries)
        if (entry.key is String && entry.value is int)
          entry.key! as String: entry.value! as int,
    };
  }

  /// Unregisters the texture and releases the native D3D11 resources.
  ///
  /// Safe to call more than once.
  Future<void> dispose() async {
    if (_disposed) {
      return;
    }
    _disposed = true;
    await _channel.invokeMethod<void>('disposeD3dTextureSpike');
  }
}

/// Widget that displays the D3D11 spike texture with a small frame counter
/// overlay.
class D3dTextureSpikeView extends StatefulWidget {
  const D3dTextureSpikeView({super.key});

  @override
  State<D3dTextureSpikeView> createState() => _D3dTextureSpikeViewState();
}

class _D3dTextureSpikeViewState extends State<D3dTextureSpikeView> {
  static const Duration _statsInterval = Duration(seconds: 1);

  D3dTextureSpike? _spike;
  Timer? _statsTimer;
  String _status = 'Creating D3D texture...';
  double? _fps;
  int _lastRenderedFrames = 0;
  int _lastCopiedFrames = 0;

  @override
  void initState() {
    super.initState();
    unawaited(_create());
  }

  Future<void> _create() async {
    D3dTextureSpike? spike;
    String status;
    try {
      spike = await D3dTextureSpike.create();
      status = spike == null
          ? 'D3D texture unavailable'
          : 'D3D11 shared texture ${spike.textureId}';
    } on PlatformException catch (error) {
      spike = null;
      status = 'D3D texture failed: ${error.message}';
    } on MissingPluginException {
      spike = null;
      status = 'D3D texture unavailable: plugin not loaded';
    }
    if (!mounted) {
      await spike?.dispose();
      return;
    }
    setState(() {
      _spike = spike;
      _status = status;
    });
    if (spike != null) {
      _statsTimer = Timer.periodic(_statsInterval, (_) {
        unawaited(_updateStats());
      });
    }
  }

  Future<void> _updateStats() async {
    final D3dTextureSpike? spike = _spike;
    if (spike == null) {
      return;
    }
    final Map<String, int>? stats = await spike.stats();
    if (!mounted || _spike != spike || stats == null) {
      return;
    }
    final int renderedFrames = stats['renderedFrames'] ?? 0;
    final int copiedFrames = stats['copiedFrames'] ?? 0;
    final double fps = (renderedFrames - _lastRenderedFrames) /
        _statsInterval.inMilliseconds *
        1000;
    debugPrint(
      '[D3dTextureSpike] fps=${fps.toStringAsFixed(1)} '
      'rendered=$renderedFrames copied=$copiedFrames',
    );
    setState(() {
      _fps = fps;
      _lastRenderedFrames = renderedFrames;
      _lastCopiedFrames = copiedFrames;
    });
  }

  @override
  void dispose() {
    _statsTimer?.cancel();
    _statsTimer = null;
    final D3dTextureSpike? spike = _spike;
    _spike = null;
    if (spike != null) {
      unawaited(spike.dispose());
    }
    super.dispose();
  }

  String get _overlayLabel {
    final double? fps = _fps;
    final String fpsText = fps == null ? 'fps: ...' : 'fps: ${fps.toStringAsFixed(1)}';
    return '$fpsText | copies: $_lastCopiedFrames';
  }

  @override
  Widget build(BuildContext context) {
    final D3dTextureSpike? spike = _spike;
    return AspectRatio(
      aspectRatio: 16 / 9,
      child: spike == null
          ? ColoredBox(
              color: const Color(0xFF202020),
              child: Center(
                child: Text(
                  _status,
                  style: const TextStyle(
                    color: Color(0xFFFFFFFF),
                    fontSize: 14,
                  ),
                ),
              ),
            )
          : Stack(
              fit: StackFit.expand,
              children: <Widget>[
                Texture(textureId: spike.textureId),
                Positioned(
                  left: 8,
                  top: 8,
                  child: Text(
                    _overlayLabel,
                    style: const TextStyle(
                      color: Color(0xFFFFFFFF),
                      fontSize: 12,
                      backgroundColor: Color(0x80000000),
                    ),
                  ),
                ),
              ],
            ),
    );
  }
}
