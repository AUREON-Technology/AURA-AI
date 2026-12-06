import 'dart:async';
import 'dart:convert';
import 'dart:js_interop';

import 'package:flutter/foundation.dart';

import 'tab_coordinator.dart';

@JS('navigator.locks')
external _LockManager? get _locks;

@JS('BroadcastChannel')
external JSFunction? get _broadcastChannelCtor;

@JS('document.visibilityState')
external String get _visibilityState;

@JS('window.addEventListener')
external void _addWindowListener(String type, JSFunction listener);

@JS('document.addEventListener')
external void _addDocumentListener(String type, JSFunction listener);

extension type _LockManager(JSObject _) implements JSObject {
  external JSPromise<JSAny?> request(String name, JSFunction callback);

  @JS('request')
  external JSPromise<JSAny?> requestWith(String name, JSObject options, JSFunction callback);

  external JSPromise<JSObject> query();
}

extension type _Channel._(JSObject _) implements JSObject {
  external factory _Channel(String name);
  external void postMessage(JSAny? message);
  external set onmessage(JSFunction? handler);
}

extension type _MessageEvent(JSObject _) implements JSObject {
  external JSAny? get data;
}

extension type _LockInfo(JSObject _) implements JSObject {
  external String? get name;
}

extension type _LockSnapshot(JSObject _) implements JSObject {
  external JSArray<JSObject>? get held;
}

/// Web Locks for mutual exclusion, a `BroadcastChannel` for messages, `visibilitychange` and
/// `focus` for "look again". Each piece degrades to [LocalTabCoordinator]'s behaviour when the
/// browser lacks it (a sandboxed frame, an old browser): then two tabs are back to the pre-W-02
/// situation, no worse.
TabCoordinator createPlatformTabCoordinator() => _WebTabCoordinator();

class _WebTabCoordinator implements TabCoordinator {
  _WebTabCoordinator() {
    _holdPresence();
    _openChannel();
    _watchVisibility();
  }

  static const _channelName = 'aura-tabs';
  static const _presenceLock = 'aura-tab-alive';

  final _local = LocalLocks();
  final _messages = StreamController<TabMessage>.broadcast();
  final _visible = StreamController<void>.broadcast();
  final String _id = _randomId();
  _Channel? _channel;

  static String _randomId() =>
      DateTime.now().microsecondsSinceEpoch.toRadixString(36) + identityHashCode(Object()).toRadixString(36);

  _LockManager? get _manager {
    try {
      return _locks;
    } catch (_) {
      return null;
    }
  }

  /// A shared lock this tab holds for as long as it lives: [otherTabCount] counts its holders.
  void _holdPresence() {
    try {
      final manager = _manager;
      if (manager == null) return;
      final options = {'mode': 'shared'}.jsify() as JSObject;
      final hold = ((JSAny? _) => Completer<JSAny?>().future.toJS).toJS;
      manager.requestWith(_presenceLock, options, hold).toDart.catchError((Object _) => null);
    } catch (e) {
      debugPrint('[TabCoordinator] presence lock unavailable: $e');
    }
  }

  void _openChannel() {
    try {
      if (_broadcastChannelCtor == null) return;
      final channel = _Channel(_channelName);
      channel.onmessage = ((_MessageEvent event) {
        try {
          final raw = event.data.dartify();
          if (raw is! Map || raw['from'] == _id) return;
          final message = TabMessage.fromJson(jsonDecode(raw['body'] as String));
          if (message != null) _messages.add(message);
        } catch (_) {}
      }).toJS;
      _channel = channel;
    } catch (e) {
      debugPrint('[TabCoordinator] BroadcastChannel unavailable: $e');
    }
  }

  void _watchVisibility() {
    try {
      _addDocumentListener('visibilitychange', (() {
        if (_visibilityState == 'visible') _visible.add(null);
      }).toJS);
      _addWindowListener('focus', (() => _visible.add(null)).toJS);
    } catch (_) {}
  }

  @override
  Future<T> withLock<T>(String name, Future<T> Function() action) {
    final manager = _manager;
    if (manager == null) return _local.run(name, action);
    final result = Completer<T>();
    Future<JSAny?> granted() async {
      try {
        result.complete(await action());
      } catch (e, s) {
        result.completeError(e, s);
      }
      return null;
    }

    try {
      final callback = ((JSAny? _) => granted().toJS).toJS;
      manager.request(name, callback).toDart.catchError((Object e) {
        if (!result.isCompleted) result.completeError(e);
        return null;
      });
    } catch (_) {
      // The lock manager refused outright (insecure context): order callers in this tab only.
      return _local.run(name, action);
    }
    return result.future;
  }

  @override
  void broadcast(TabMessage message) {
    try {
      _channel?.postMessage({'from': _id, 'body': jsonEncode(message.toJson())}.jsify());
    } catch (e) {
      debugPrint('[TabCoordinator] broadcast failed: $e');
    }
  }

  @override
  Stream<TabMessage> get messages => _messages.stream;

  @override
  Stream<void> get becameVisible => _visible.stream;

  @override
  Future<int> otherTabCount() async {
    try {
      final manager = _manager;
      if (manager == null) return 0;
      final snapshot = (await manager.query().toDart) as _LockSnapshot;
      final held = snapshot.held?.toDart ?? const <JSObject>[];
      final holders = held.where((l) => (l as _LockInfo).name == _presenceLock).length;
      // This tab holds one itself. If it holds none (the request failed), the count is unknown.
      return holders > 0 ? holders - 1 : 0;
    } catch (_) {
      return 0;
    }
  }
}
