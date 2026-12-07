/// How durable this device's local database is, for the web build (W-09).
///
/// On the web, drift picks a storage backend from what the browser allows. In a private window or
/// a restricted browser that can be plain memory, and unsynced edits (the outbox) then vanish on
/// reload. `debugPrint` is silent in release builds, so the choice was invisible; this carries it
/// to the UI. Kept free of any web import so the mapping is testable on the VM.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

enum LocalStorageStatus {
  /// OPFS or shared IndexedDB: survives reloads and is safe with several tabs open.
  durable,

  /// Plain IndexedDB: survives reloads, but drift documents it as unsafe with several tabs.
  unsafeAcrossTabs,

  /// Nothing persists: gone on reload.
  inMemory,

  /// Opening the database failed outright; the app fell back to memory if it could.
  openFailed;

  /// True when unsynced edits can be lost, so the user should be told.
  bool get warrantsWarning => this != durable;

  /// Maps the name of drift's `WasmStorageImplementation` (`opfsShared`, `opfsLocks`,
  /// `sharedIndexedDb`, `unsafeIndexedDb`, `inMemory`). An unknown name is not assumed durable.
  static LocalStorageStatus fromImplementationName(String name) => switch (name) {
        'opfsShared' || 'opfsLocks' || 'sharedIndexedDb' => durable,
        'unsafeIndexedDb' => unsafeAcrossTabs,
        _ => inMemory,
      };
}

/// Written by the web connection when it opens; read through [localStorageStatusProvider].
final ValueNotifier<LocalStorageStatus> localStorageStatusSource =
    ValueNotifier(LocalStorageStatus.durable);

class LocalStorageStatusNotifier extends Notifier<LocalStorageStatus> {
  @override
  LocalStorageStatus build() {
    void onChange() => state = localStorageStatusSource.value;
    localStorageStatusSource.addListener(onChange);
    ref.onDispose(() => localStorageStatusSource.removeListener(onChange));
    return localStorageStatusSource.value;
  }
}

final localStorageStatusProvider =
    NotifierProvider<LocalStorageStatusNotifier, LocalStorageStatus>(LocalStorageStatusNotifier.new);

/// Whether the user dismissed the storage banner this session. Not persisted on purpose: the
/// condition is still true on the next visit, and the warning should come back with it.
class StorageBannerDismissed extends Notifier<bool> {
  @override
  bool build() => false;

  void dismiss() => state = true;
}

final storageBannerDismissedProvider =
    NotifierProvider<StorageBannerDismissed, bool>(StorageBannerDismissed.new);
