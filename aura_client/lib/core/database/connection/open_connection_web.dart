import 'package:drift/drift.dart';
import 'package:drift/wasm.dart';
import 'package:flutter/foundation.dart';
import 'package:sqlite3/wasm.dart';

import '../../platform/browser_address.dart';
import 'drift_worker_address.dart';
import 'local_storage_status.dart';

/// Opens Drift on the web via sqlite3.wasm + drift_worker.js in `web/`.
///
/// Those assets must match the locked `sqlite3` / `drift` versions
/// (currently sqlite3 3.3.2 and drift 2.33.0).
///
/// The storage backend drift chose is published through [localStorageStatusSource] (W-09), so a
/// browser that keeps nothing across reloads is told to the user instead of only logged.
QueryExecutor openConnection() {
  return DatabaseConnection.delayed(Future(() async {
    try {
      final result = await WasmDatabase.open(
        databaseName: 'aura_db',
        sqlite3Uri: Uri.parse('sqlite3.wasm'),
        driftWorkerUri: driftWorkerAddress(browserBasePath()),
      );
      localStorageStatusSource.value =
          LocalStorageStatus.fromImplementationName(result.chosenImplementation.name);
      if (result.missingFeatures.isNotEmpty) {
        debugPrint(
          '[Database] Using ${result.chosenImplementation} '
          '(missing: ${result.missingFeatures})',
        );
      }
      return result.resolvedExecutor;
    } catch (e, st) {
      // Say so first, then try a memory database so the app can still open and sync while the
      // tab lives. If even that fails there is nothing to fall back to: rethrow.
      localStorageStatusSource.value = LocalStorageStatus.openFailed;
      debugPrint('[Database] WasmDatabase.open failed: $e');
      try {
        final sqlite3 = await WasmSqlite3.loadFromUrl(Uri.parse('sqlite3.wasm'));
        return DatabaseConnection(WasmDatabase.inMemory(sqlite3));
      } catch (_) {
        Error.throwWithStackTrace(e, st);
      }
    }
  }));
}
