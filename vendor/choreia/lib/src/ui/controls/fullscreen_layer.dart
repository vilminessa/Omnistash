// SPDX-License-Identifier: MIT

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../l10n/choreia_strings.dart';
import '../theme/choreia_motion.dart';
import '../theme/choreia_theme.dart';

/// Intent that closes the fullscreen layer (Esc).
final class _DismissFullscreenIntent extends Intent {
  const _DismissFullscreenIntent();
}

/// Fullscreen layer inside the host window (FR-7, A11Y-1).
///
/// No second window and no route: when [open] is true the [fullscreenChild]
/// is inserted into the host [Overlay] (the root overlay by default), covering
/// the application window. Focus is trapped inside the layer while it is
/// open - a [FocusScope] with an autofocused entry point and a closed-loop
/// [FocusTraversalGroup], so Tab and Shift+Tab cycle within the layer and
/// never reach the host controls behind it - and Esc (plus the close button)
/// calls [onClose]. The rest of the application's semantics are blocked while
/// the layer is open.
///
/// When [open] is false the layer renders [child] untouched and nothing else.
class FullscreenLayer extends StatefulWidget {
  /// Creates a fullscreen layer.
  const FullscreenLayer({
    super.key,
    required this.open,
    required this.onClose,
    required this.tokens,
    required this.strings,
    required this.motion,
    required this.child,
    required this.fullscreenChild,
  });

  /// Whether the layer is shown.
  final bool open;

  /// Called by Esc and the close button.
  final VoidCallback onClose;

  /// Host theme tokens for the layer chrome.
  final ChoreiaThemeTokens tokens;

  /// Localized captions.
  final ChoreiaStrings strings;

  /// Motion tokens for the reveal transition.
  final ChoreiaMotion motion;

  /// Content rendered in place while the layer is closed.
  final Widget child;

  /// Content rendered in the overlay while the layer is open.
  final Widget fullscreenChild;

  @override
  State<FullscreenLayer> createState() => _FullscreenLayerState();
}

class _FullscreenLayerState extends State<FullscreenLayer> {
  final OverlayPortalController _portal = OverlayPortalController(
    debugLabel: 'Choreia fullscreen',
  );

  @override
  void initState() {
    super.initState();
    if (widget.open) {
      _scheduleSync();
    }
  }

  @override
  void didUpdateWidget(FullscreenLayer oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.open != oldWidget.open) {
      _scheduleSync();
    }
  }

  /// Shows or hides the overlay after the current frame.
  ///
  /// [OverlayPortalController.show] marks the overlay dirty, which is not
  /// allowed during build, so the toggle waits for the frame to finish.
  void _scheduleSync() {
    WidgetsBinding.instance.addPostFrameCallback((Duration _) {
      if (!mounted) {
        return;
      }
      if (widget.open) {
        if (!_portal.isShowing) {
          _portal.show();
        }
      } else if (_portal.isShowing) {
        _portal.hide();
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    return OverlayPortal(
      controller: _portal,
      overlayChildBuilder: _buildOverlay,
      child: widget.child,
    );
  }

  Widget _buildOverlay(BuildContext context) {
    final ChoreiaThemeTokens tokens = widget.tokens;
    final ChoreiaMotion motion = widget.motion;
    return BlockSemantics(
      child: Material(
        color: tokens.surface,
        child: Shortcuts(
          shortcuts: const <ShortcutActivator, Intent>{
            SingleActivator(LogicalKeyboardKey.escape):
                _DismissFullscreenIntent(),
          },
          child: Actions(
            actions: <Type, Action<Intent>>{
              _DismissFullscreenIntent:
                  CallbackAction<_DismissFullscreenIntent>(
                    onInvoke: (_DismissFullscreenIntent intent) {
                      widget.onClose();
                      return null;
                    },
                  ),
            },
            child: FocusTraversalGroup(
              policy: ReadingOrderTraversalPolicy(),
              child: FocusScope(
                autofocus: true,
                child: TweenAnimationBuilder<double>(
                  tween: Tween<double>(begin: 0, end: 1),
                  duration: motion.medium,
                  curve: motion.standardCurve,
                  builder: (BuildContext context, double opacity, Widget? _) {
                    return Opacity(
                      opacity: opacity,
                      child: Stack(
                        fit: StackFit.expand,
                        children: <Widget>[
                          widget.fullscreenChild,
                          Positioned(
                            top: tokens.radiusSmall,
                            right: tokens.radiusSmall,
                            child: IconButton(
                              tooltip: widget.strings.close,
                              onPressed: widget.onClose,
                              icon: Icon(Icons.fullscreen_exit),
                              color: tokens.text,
                            ),
                          ),
                        ],
                      ),
                    );
                  },
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
