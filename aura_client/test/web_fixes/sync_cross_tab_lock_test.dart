// F1: two browser tabs share one outbox. Without a cross-tab lock both read the same pending
// rows and push them twice; under the 'aura-sync' lock the second finds them already gone.
import 'dart:async';
import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/platform/tab_coordinator.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _StubTokenManager extends TokenManager {
  _StubTokenManager(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

const _rowId = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late List<String> pushedIds;
  late http.Client server;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    _db = db;
    await db.enqueueOutbox(table: 'tasks', recordId: _rowId, operation: 'delete');
    pushedIds = [];
    server = MockClient((request) async {
      if (request.method == 'POST') {
        final mutations = (jsonDecode(request.body) as Map<String, dynamic>)['mutations'] as List;
        // A slow server: the window in which a second tab would read the same rows.
        await Future<void>.delayed(const Duration(milliseconds: 30));
        pushedIds.addAll([for (final m in mutations) m['id'] as String]);
        return http.Response(
          jsonEncode([for (final m in mutations) {'id': m['id'], 'table': 'tasks', 'status': 'applied'}]),
          200,
        );
      }
      return http.Response(jsonEncode({'cursor': 'txid:1', 'data': <String, dynamic>{}}), 200);
    });
  });

  tearDown(() async {
    await db.close();
  });

  /// One "tab": its own container and client over the shared database and the shared hub.
  SyncClient tab(TabHub hub, {required bool shared}) {
    final container = ProviderContainer(overrides: [
      tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
      tabCoordinatorProvider.overrideWithValue(hub.tab()),
    ]);
    addTearDown(container.dispose);
    final client = container.read(_clientProvider(server));
    client.sharedAcrossTabsOverride = shared;
    return client;
  }

  test('two tabs pushing at once send a row once', () async {
    final hub = TabHub();
    final a = tab(hub, shared: true);
    final b = tab(hub, shared: true);

    final results = await Future.wait([a.push(), b.push()]);

    expect(results.every((r) => r.ok), isTrue);
    expect(pushedIds, hasLength(1));
    expect(await db.select(db.outboxEntries).get(), isEmpty);
  });

  test('push waits while another tab holds the sync lock', () async {
    final hub = TabHub();
    final other = hub.tab();
    final mine = tab(hub, shared: true);
    final release = Completer<void>();
    final held = other.withLock(SyncClient.syncLockName, () => release.future);

    var done = false;
    final pushing = mine.push().then((r) {
      done = true;
      return r;
    });
    await Future<void>.delayed(const Duration(milliseconds: 60));
    expect(done, isFalse, reason: 'the lock is held by another tab');
    expect(pushedIds, isEmpty);

    release.complete();
    await held;
    expect((await pushing).ok, isTrue);
    expect(pushedIds, hasLength(1));
  });

  test('pull takes the same lock', () async {
    final hub = TabHub();
    final other = hub.tab();
    final mine = tab(hub, shared: true);
    final release = Completer<void>();
    final held = other.withLock(SyncClient.syncLockName, () => release.future);

    var done = false;
    final pulling = mine.pull().then((r) {
      done = true;
      return r;
    });
    await Future<void>.delayed(const Duration(milliseconds: 60));
    expect(done, isFalse);
    release.complete();
    await held;
    expect((await pulling).ok, isTrue);
  });

  test('synchronize (push then pull, both locked) does not deadlock', () async {
    final hub = TabHub();
    final result = await tab(hub, shared: true).synchronize().timeout(const Duration(seconds: 10));
    expect(result.ok, isTrue);
  });

  test('off the web (not shared) the lock is not taken at all', () async {
    final hub = TabHub();
    final other = hub.tab();
    final mine = tab(hub, shared: false);
    final release = Completer<void>();
    final held = other.withLock(SyncClient.syncLockName, () => release.future);

    // A held lock does not delay a client that is not shared across tabs.
    final result = await mine.push().timeout(const Duration(seconds: 5));
    expect(result.ok, isTrue);
    release.complete();
    await held;
  });
}

// A SyncClient over [_db]: built in a provider so it gets a real Ref.
late AppDatabase _db;
Provider<SyncClient> _clientProvider(http.Client server) =>
    Provider<SyncClient>((ref) => SyncClient(_db, ref, httpClient: server));
