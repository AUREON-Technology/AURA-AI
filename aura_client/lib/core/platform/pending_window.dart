/// A browser window opened inside a click, navigated once the address is known (audit W-14).
///
/// A browser only lets a page open a window from a user's click, and the permission lapses after a
/// few seconds and does not survive an `await` on every browser (Safari refuses outright). A button
/// that has to ask the server for the address first would therefore have its `window.open` blocked
/// or silently dropped. [openPendingWindow] is called synchronously in the click handler, opens a
/// blank window then, and [PendingWindow.navigate] points it at the address afterwards.
///
/// Only the web has one: everywhere else [openPendingWindow] returns null and the caller falls
/// back to its ordinary launcher.
library;

export 'pending_window_stub.dart' if (dart.library.js_interop) 'pending_window_web.dart';

/// A window already opened by the page; see [openPendingWindow].
abstract class PendingWindow {
  /// Points the window at [url]. False when the window was closed meanwhile or the browser would
  /// not navigate it.
  bool navigate(String url);

  /// Closes the blank window (the address never arrived).
  void close();
}
