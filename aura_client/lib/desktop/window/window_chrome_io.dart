/// Window management for the Windows and Linux IDE, through `window_manager`.
///
/// The operating system's close button is held back (`setPreventClose`) so that closing goes
/// through [WindowChrome.close] and unsaved buffers are backed up first. Everything here keeps
/// one rule: a window must never be left that cannot be closed or was never shown. The runner
/// shows the window on the first frame; this never hides it.
library;

import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:window_manager/window_manager.dart';

import '../../core/platform/aura_platform.dart';
import 'window_chrome.dart';
import 'window_chrome_stub.dart' show SystemWindowChrome, exitApp;

/// How long one call to the window plugin may take before it counts as failed.
const Duration _kPluginLimit = Duration(seconds: 2);

/// What the chrome asks of the window plugin, so a test can stand in for it.
abstract class WindowPlugin {
  Future<void> ensureInitialized();

  /// [handler] runs when the system asks the window to close; `null` stops that.
  void setCloseHandler(void Function()? handler);

  /// While `true`, a system close request only calls the close handler.
  Future<void> setPreventClose(bool prevent);

  Future<void> setTitleBarHidden(bool hidden);
  Future<void> minimize();
  Future<bool> isMaximized();
  Future<void> maximize();
  Future<void> unmaximize();

  /// Closes the window whatever [setPreventClose] says.
  Future<void> destroy();
}

class _WindowManagerPlugin with WindowListener implements WindowPlugin {
  void Function()? _onClose;

  @override
  void onWindowClose() => _onClose?.call();

  @override
  Future<void> ensureInitialized() => windowManager.ensureInitialized();

  @override
  void setCloseHandler(void Function()? handler) {
    _onClose = handler;
    windowManager.removeListener(this);
    if (handler != null) windowManager.addListener(this);
  }

  @override
  Future<void> setPreventClose(bool prevent) => windowManager.setPreventClose(prevent);

  @override
  Future<void> setTitleBarHidden(bool hidden) => windowManager.setTitleBarStyle(
        hidden ? TitleBarStyle.hidden : TitleBarStyle.normal,
        windowButtonVisibility: !hidden,
      );

  @override
  Future<void> minimize() => windowManager.minimize();

  @override
  Future<bool> isMaximized() => windowManager.isMaximized();

  @override
  Future<void> maximize() => windowManager.maximize();

  @override
  Future<void> unmaximize() => windowManager.unmaximize();

  @override
  Future<void> destroy() => windowManager.destroy();
}

class _ManagedWindowChrome implements WindowChrome {
  _ManagedWindowChrome(this._plugin, {required this.isCustom});

  final WindowPlugin _plugin;

  @override
  final bool isCustom;

  /// The close in progress. Kept once it has closed the window: the system can send another
  /// close request from inside `destroy` (Linux does).
  Future<void>? _closing;

  @override
  Future<void> minimize() => _button(_plugin.minimize);

  @override
  Future<void> toggleMaximize() => _button(
        () async => await _plugin.isMaximized() ? _plugin.unmaximize() : _plugin.maximize(),
      );

  Future<void> _button(Future<void> Function() action) async {
    try {
      await action();
    } catch (error) {
      debugPrint('[WindowChrome] window command failed: $error');
    }
  }

  @override
  Future<void> close(Future<void> Function() beforeClose) => _closing ??= _close(beforeClose);

  Future<void> _close(Future<void> Function() beforeClose) async {
    await runBeforeClose(beforeClose);
    try {
      await _plugin.destroy().timeout(_kPluginLimit);
    } catch (error) {
      debugPrint('[WindowChrome] could not destroy the window, exiting instead: $error');
      // Give the system close button back before trying the other way out, and let a later
      // request try again if that fails too.
      unawaited(Future.sync(() => _plugin.setPreventClose(false)).catchError((Object _) {}));
      _closing = null;
      await exitApp();
    }
  }

  @override
  Widget dragArea({required Widget child}) => isCustom ? DragToMoveArea(child: child) : child;

  /// With the title bar hidden, the plugin's `WM_NCCALCSIZE` handling (windows/
  /// window_manager_plugin.cpp) keeps an 8 px non-client border on the left, right and bottom,
  /// where Windows still resizes the window, but starts the client area at the window's top edge
  /// (Windows 11; 1 px on Windows 10), so the top edge and its corners no longer resize. A thin
  /// strip there asks the window to resize from that edge.
  @override
  Widget resizeArea({required Widget child}) => isCustom
      ? DragToResizeArea(
          resizeEdgeSize: kTopResizeEdge,
          enableResizeEdges: const [ResizeEdge.topLeft, ResizeEdge.top, ResizeEdge.topRight],
          child: child,
        )
      : child;
}

/// How tall the top resize strip is: enough to find with the mouse, too little to cover a control.
@visibleForTesting
const double kTopResizeEdge = 4;

/// Takes over closing the IDE window and, with [hideSystemTitleBar], hides the system title
/// bar. [beforeClose] is what the system's close button runs before the window closes.
///
/// Never throws: anything that fails or takes too long undoes what was done and returns the
/// system window.
Future<WindowChrome> initWindowChrome({
  Future<void> Function()? beforeClose,
  bool hideSystemTitleBar = false,
  @visibleForTesting WindowPlugin? plugin,
}) async {
  if (!isDesktopIde) return const SystemWindowChrome();
  WindowPlugin? window;
  try {
    final used = window = plugin ?? _WindowManagerPlugin();
    final chrome = _ManagedWindowChrome(used, isCustom: hideSystemTitleBar);
    await used.ensureInitialized().timeout(_kPluginLimit);
    // The handler first: a window that is held open must have something to close it.
    used.setCloseHandler(() => unawaited(chrome.close(beforeClose ?? () async {})));
    await used.setPreventClose(true).timeout(_kPluginLimit);
    if (hideSystemTitleBar) await used.setTitleBarHidden(true).timeout(_kPluginLimit);
    return chrome;
  } catch (error) {
    debugPrint('[WindowChrome] keeping the system window: $error');
    if (window != null) _release(window, restoreTitleBar: hideSystemTitleBar);
    return const SystemWindowChrome();
  }
}

/// Undoes a half-finished setup. Not awaited, so a plugin that hangs cannot delay startup. The
/// close handler is removed only once the window is known to close by itself again; until then
/// it is the way the window closes.
void _release(WindowPlugin window, {required bool restoreTitleBar}) {
  if (restoreTitleBar) {
    unawaited(Future.sync(() => window.setTitleBarHidden(false)).catchError((Object _) {}));
  }
  unawaited(
    Future.sync(() => window.setPreventClose(false))
        .then((_) => window.setCloseHandler(null))
        .catchError((Object _) {}),
  );
}
