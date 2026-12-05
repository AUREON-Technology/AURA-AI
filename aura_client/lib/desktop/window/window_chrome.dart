/// The desktop IDE's window: minimise, maximise, drag and close, with or without a title bar
/// the app draws itself.
///
/// Window management is only ever an addition. When it is unavailable (web, phone, a plugin
/// that fails to start) the system window stays exactly as the runner made it.
library;

import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'window_chrome_stub.dart' show SystemWindowChrome;

// `initWindowChrome()` returns the platform's window. It never throws.
export 'window_chrome_stub.dart' if (dart.library.io) 'window_chrome_io.dart' show initWindowChrome;

/// Whether the app draws its own title bar, and so hides the system one. Off until the IDE has
/// a title bar with window buttons and a drag area: hiding the system bar before that would
/// leave no way to move or close the window with the mouse.
const bool kDrawsOwnTitleBar = false;

/// How long closing waits for [WindowChrome.close]'s `beforeClose` before closing anyway.
const Duration kBeforeCloseLimit = Duration(seconds: 2);

abstract class WindowChrome {
  /// Whether the system title bar is hidden and the app must draw the title and window buttons.
  /// `false`: the system title bar stays.
  bool get isCustom;

  Future<void> minimize();

  /// Maximises the window, or restores a maximised one.
  Future<void> toggleMaximize();

  /// Runs [beforeClose], for at most [kBeforeCloseLimit], then closes the app. It closes even
  /// when [beforeClose] fails.
  Future<void> close(Future<void> Function() beforeClose);

  /// [child] as the part of a custom title bar that moves the window. Unchanged when the system
  /// title bar stays.
  Widget dragArea({required Widget child});
}

/// Runs [beforeClose] so that nothing it does can keep the window open.
Future<void> runBeforeClose(Future<void> Function() beforeClose) async {
  try {
    await beforeClose().timeout(kBeforeCloseLimit);
  } catch (error) {
    debugPrint('[WindowChrome] closing without finishing the work before close: $error');
  }
}

/// The window of this run, overridden in `main()` with what `initWindowChrome` returned.
final windowChromeProvider = Provider<WindowChrome>((ref) => const SystemWindowChrome());
