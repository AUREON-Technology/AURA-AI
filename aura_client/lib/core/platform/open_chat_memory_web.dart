import 'dart:js_interop';

const _key = 'aura.open_chat';

@JS('window')
external _Window get _window;

@JS('document')
external _Document get _document;

extension type _Window(JSObject _) implements JSObject {
  external _Storage get sessionStorage;
  external _Performance get performance;
}

extension type _Document(JSObject _) implements JSObject {
  external JSBoolean? get wasDiscarded;
}

extension type _Storage(JSObject _) implements JSObject {
  external String? getItem(String key);
  external void setItem(String key, String value);
}

extension type _Performance(JSObject _) implements JSObject {
  external JSArray<_NavigationEntry> getEntriesByType(String type);
}

extension type _NavigationEntry(JSObject _) implements JSObject {
  external String? get type;
}

bool _isReload() {
  if (_document.wasDiscarded?.toDart ?? false) return true;
  final entries = _window.performance.getEntriesByType('navigation').toDart;
  return entries.isNotEmpty && entries.first.type == 'reload';
}

/// Storage can be blocked by the browser's settings, and then reading it throws: the page starts
/// on a new chat rather than not at all.
String? chatOfReloadedPage() {
  try {
    if (!_isReload()) return null;
    final id = _window.sessionStorage.getItem(_key);
    return id == null || id.isEmpty ? null : id;
  } catch (_) {
    return null;
  }
}

void rememberOpenChat(String id) {
  try {
    _window.sessionStorage.setItem(_key, id);
  } catch (_) {
    // A refresh then starts a new chat.
  }
}
