import 'dart:js_interop';

import 'pending_window.dart';

@JS('window.open')
external _Window? _open(String url, String target);

extension type _Window(JSObject _) implements JSObject {
  external bool get closed;
  external void close();
  external _Location get location;
}

extension type _Location(JSObject _) implements JSObject {
  external set href(String value);
}

/// Opens a blank tab. Call it synchronously from a click handler, before any `await`. Null when
/// the browser blocked it.
PendingWindow? openPendingWindow() {
  final window = _open('about:blank', '_blank');
  return window == null ? null : _WebPendingWindow(window);
}

class _WebPendingWindow implements PendingWindow {
  _WebPendingWindow(this._window);

  final _Window _window;

  @override
  bool navigate(String url) {
    try {
      if (_window.closed) return false;
      _window.location.href = url;
      return true;
    } catch (_) {
      return false;
    }
  }

  @override
  void close() {
    try {
      _window.close();
    } catch (_) {}
  }
}
