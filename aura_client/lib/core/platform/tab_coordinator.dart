import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'tab_coordinator_stub.dart'
    if (dart.library.js_interop) 'tab_coordinator_web.dart' as platform;

/// A message one browser tab sends to the other tabs of the same app (same origin).
class TabMessage {
  const TabMessage(this.type, [this.data = const {}]);

  /// This tab ended its session (sign-out, account deletion).
  static const signedOut = 'signed_out';

  /// This tab started a session for another account ([data] `uid`).
  static const sessionStarted = 'session_started';

  /// This tab was issued new tokens; peers may adopt the access token instead of refreshing
  /// again ([data] `access`, `expires_at_ms`, `refresh`, `owner`).
  static const tokensIssued = 'tokens_issued';

  final String type;
  final Map<String, Object?> data;

  Map<String, Object?> toJson() => {'type': type, 'data': data};

  static TabMessage? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final type = raw['type'];
    if (type is! String) return null;
    final data = raw['data'];
    return TabMessage(type, data is Map ? data.cast<String, Object?>() : const {});
  }
}

/// Coordination between the tabs of one browser profile (W-02, W-03, W-21).
///
/// On the web every tab shares localStorage, IndexedDB and the Firebase user, while Dart statics
/// and Riverpod state are per tab. This is the one place that bridges the two: a cross-tab lock
/// (Web Locks API), a broadcast channel, and a "this tab became visible again" signal.
///
/// Off the web, and in a browser without these APIs, [LocalTabCoordinator] stands in: a lock that
/// only orders callers inside this process, and no peers.
abstract class TabCoordinator {
  /// Runs [action] while holding the lock [name] across every tab. Not reentrant: never call
  /// [withLock] with the same name from inside [action].
  Future<T> withLock<T>(String name, Future<T> Function() action);

  /// Sends [message] to every *other* tab (never to this one).
  void broadcast(TabMessage message);

  /// Messages other tabs sent.
  Stream<TabMessage> get messages;

  /// Fires when this tab becomes visible or focused again: a frozen or discarded tab may have
  /// missed a broadcast, so the identity it shows has to be re-checked against storage.
  Stream<void> get becameVisible;

  /// How many other tabs of this app are open right now. 0 when that cannot be known.
  Future<int> otherTabCount();
}

/// A per-name async mutex, in this process only.
class LocalLocks {
  final Map<String, Future<void>> _tails = {};

  Future<T> run<T>(String name, Future<T> Function() action) {
    final previous = _tails[name] ?? Future<void>.value();
    final done = Completer<void>();
    final tail = done.future;
    _tails[name] = tail;
    return previous.then((_) => action()).whenComplete(() {
      done.complete();
      if (identical(_tails[name], tail)) _tails.remove(name);
    });
  }
}

/// No peers: the lock orders callers of this process, nothing is broadcast.
class LocalTabCoordinator implements TabCoordinator {
  final _locks = LocalLocks();

  @override
  Future<T> withLock<T>(String name, Future<T> Function() action) => _locks.run(name, action);

  @override
  void broadcast(TabMessage message) {}

  @override
  Stream<TabMessage> get messages => const Stream.empty();

  @override
  Stream<void> get becameVisible => const Stream.empty();

  @override
  Future<int> otherTabCount() async => 0;
}

/// Tabs of one fake browser, for tests: [tab] returns coordinators that share locks and see each
/// other's broadcasts.
class TabHub {
  final _locks = LocalLocks();
  final List<HubTab> _tabs = [];

  HubTab tab() {
    final tab = HubTab._(this);
    _tabs.add(tab);
    return tab;
  }
}

class HubTab implements TabCoordinator {
  HubTab._(this._hub);

  final TabHub _hub;
  final _messages = StreamController<TabMessage>.broadcast(sync: true);
  final _visible = StreamController<void>.broadcast(sync: true);
  bool open = true;

  @override
  Future<T> withLock<T>(String name, Future<T> Function() action) =>
      _hub._locks.run(name, action);

  @override
  void broadcast(TabMessage message) {
    for (final peer in _hub._tabs) {
      if (!identical(peer, this) && peer.open) peer._messages.add(message);
    }
  }

  @override
  Stream<TabMessage> get messages => _messages.stream;

  @override
  Stream<void> get becameVisible => _visible.stream;

  /// Test hook: this tab became visible.
  void show() => _visible.add(null);

  void close() => open = false;

  @override
  Future<int> otherTabCount() async =>
      _hub._tabs.where((t) => !identical(t, this) && t.open).length;
}

TabCoordinator? _override;
TabCoordinator? _default;

/// The coordinator of this tab: the browser's on the web, a local one elsewhere.
TabCoordinator get tabCoordinator => _override ?? (_default ??= platform.createPlatformTabCoordinator());

/// Replaces the coordinator, for tests. Pass null to restore the platform one.
set tabCoordinatorOverride(TabCoordinator? value) => _override = value;

/// Tests override this with a [TabHub] tab; the app uses the platform coordinator.
final tabCoordinatorProvider = Provider<TabCoordinator>((ref) => tabCoordinator);
