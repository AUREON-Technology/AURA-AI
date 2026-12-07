// KAN-82: one memory change, one request on each path, and no row for an id the server never held.
//
// A memory reaches the server by two paths on purpose: the memory store (`POST /api/v3/memory`,
// what the assistant recalls from) and the encrypted sync copy (the outbox, `memories` table, which
// other devices learn a forget from). The defect was in how they were combined: a save made
// offline queued its sync row under the *local* id, so once the server returned its own id the
// repository queued a delete of the local id and an upsert of the real one -- three sync requests
// for one memory and an orphan row on the server for an id that never existed. A forgotten memory
// that was never sent was likewise tombstoned on the server. These tests pin the repaired shape:
// the sync row is queued once, under the final id, and only for what the server really holds.

import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/memory_repository.dart';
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

class _Server {
  String mode = 'down';
  final posts = <http.Request>[];
  final deletes = <http.Request>[];
  int _next = 1;

  /// When set, every save is folded into this existing memory, as the server does for a restated
  /// fact.
  String? foldInto;

  http.Client client() => MockClient((request) async {
        if (request.method == 'POST') {
          posts.add(request);
          if (mode == 'down') return http.Response('{"detail":"unavailable"}', 503);
          if (mode == 'refuse') return http.Response('{"detail":"too long"}', 422);
          final id = foldInto ?? 'mem-${_next++}';
          return http.Response(jsonEncode({'id': id}), 200);
        }
        if (request.method == 'DELETE') {
          deletes.add(request);
          return http.Response('{}', 200);
        }
        return http.Response(jsonEncode({'enabled': true, 'memories': []}), 200);
      });
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late _Server server;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    server = _Server();
  });

  tearDown(() async => db.close());

  MemoryRepository repo() {
    final client = server.client();
    final container = ProviderContainer(overrides: [
      databaseProvider.overrideWith((ref) => db),
      tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
      memoryRepositoryProvider.overrideWith((ref) => MemoryRepository(db, ref, httpClient: client)),
    ]);
    addTearDown(container.dispose);
    return container.read(memoryRepositoryProvider);
  }

  Future<List<OutboxEntry>> outbox() => db.select(db.outboxEntries).get();

  test('a save the server takes at once queues exactly one sync row, under the server id', () async {
    server.mode = 'up';
    await repo().saveMemory('I live in Cairo');

    final rows = await outbox();
    expect(rows, hasLength(1));
    expect(rows.single.targetTable, 'memories');
    expect(rows.single.operation, 'upsert');
    expect(rows.single.recordId, 'mem-1');
    expect(server.posts, hasLength(1));
  });

  test('an offline save queues no sync row until the server has given it an id', () async {
    final r = repo();
    expect(await r.saveMemory('I live in Cairo'), MemorySaveOutcome.queued);

    expect(await outbox(), isEmpty, reason: 'the local id is not one the server will ever hold');
  });

  test('after the retry succeeds the sync row is queued once, under the server id', () async {
    final r = repo();
    await r.saveMemory('I live in Cairo');

    server.mode = 'up';
    await r.flushPendingSaves();

    final rows = await outbox();
    expect(rows, hasLength(1), reason: 'not an upsert, a delete and a second upsert');
    expect(rows.single.operation, 'upsert');
    expect(rows.single.recordId, 'mem-1');

    await r.flushPendingSaves();
    expect(await outbox(), hasLength(1), reason: 'a second flush has nothing to send');
    expect(server.posts, hasLength(2), reason: 'the failed attempt and one retry');
  });

  test('a restated fact folded into an existing memory queues one sync row under that memory', () async {
    server.mode = 'up';
    server.foldInto = 'mem-existing';
    final r = repo();
    await r.saveMemory('I live in Cairo');

    final rows = await outbox();
    expect(rows.map((e) => '${e.operation}:${e.recordId}'), ['upsert:mem-existing']);
    expect(await db.select(db.userMemories).get(), hasLength(1));
  });

  test('a queued save the server refuses leaves no sync row and no memory', () async {
    final r = repo();
    await r.saveMemory('I live in Cairo');

    server.mode = 'refuse';
    await r.flushPendingSaves();

    expect(await outbox(), isEmpty, reason: 'nothing was ever uploaded, so nothing to retract');
    expect(await db.select(db.userMemories).get(), isEmpty);
  });

  test('forgetting a memory the server never held sends nothing to either path', () async {
    final r = repo();
    await r.saveMemory('I live in Cairo');
    final localId = (await db.select(db.userMemories).getSingle()).id;

    await r.deleteMemory(localId);

    expect(await outbox(), isEmpty, reason: 'no tombstone for an id the server never had');
    expect(await r.pendingSaveIds(), isEmpty, reason: 'and the queued save must not bring it back');
    server.mode = 'up';
    await r.flushPendingSaves();
    expect(server.posts, hasLength(1), reason: 'only the first, failed attempt');
  });

  test('forgetting a saved memory sends one delete on each path', () async {
    server.mode = 'up';
    final r = repo();
    await r.saveMemory('I live in Cairo');

    await r.deleteMemory('mem-1');

    expect(server.deletes.map((d) => d.url.path), ['/api/v3/memory/mem-1']);
    final rows = await outbox();
    expect(rows.map((e) => '${e.operation}:${e.recordId}'), ['upsert:mem-1', 'delete:mem-1']);
  });
}
