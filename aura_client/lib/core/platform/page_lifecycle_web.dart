import 'dart:async';
import 'dart:js_interop';

@JS('window')
external _Target get _window;

@JS('document')
external _Document get _document;

extension type _Target(JSObject _) implements JSObject {
  external void addEventListener(String type, JSFunction listener);
  external void removeEventListener(String type, JSFunction listener);
}

extension type _Document(JSObject _) implements _Target {
  external String get visibilityState;
}

/// Emits when the tab turns visible or the browser reports it is back online.
Stream<void> tabResumeSignals() {
  late StreamController<void> controller;
  late JSFunction onVisibility;
  late JSFunction onOnline;
  controller = StreamController<void>.broadcast(
    onListen: () {
      onVisibility = ((JSAny? _) {
        if (_document.visibilityState == 'visible') controller.add(null);
      }).toJS;
      onOnline = ((JSAny? _) => controller.add(null)).toJS;
      _document.addEventListener('visibilitychange', onVisibility);
      _window.addEventListener('online', onOnline);
    },
    onCancel: () {
      _document.removeEventListener('visibilitychange', onVisibility);
      _window.removeEventListener('online', onOnline);
    },
  );
  return controller.stream;
}

/// Runs [callback] when the page is hidden or unloaded. Returns a function that unhooks it.
void Function() onPageHide(void Function() callback) {
  final onHide = ((JSAny? _) => callback()).toJS;
  final onVisibility = ((JSAny? _) {
    if (_document.visibilityState == 'hidden') callback();
  }).toJS;
  _window.addEventListener('pagehide', onHide);
  _document.addEventListener('visibilitychange', onVisibility);
  return () {
    _window.removeEventListener('pagehide', onHide);
    _document.removeEventListener('visibilitychange', onVisibility);
  };
}
