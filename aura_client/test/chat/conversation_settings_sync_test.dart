// A chat's title and pin (the server's `conversations`, migration 0035) are set here, queued for
// the server as the whole row, and applied from a pull or a push result -- including the server's
// merge of two devices' rows for the same chat onto one id (its natural key, `conversation_key`).
import 'dart:convert';

import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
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

const _serverId = '99999999-9999-4999-8999-999999999999';

/// Answers every turn with one token, so a send completes without a network.
class _OneTokenSse extends SseAgentClient {
  _OneTokenSse(super.ref);

  @override
  Stream<SseChatEvent> streamAgentEvents({
    required String message,
    required String sessionId,
    required String agentId,
    bool useKnowledge = true,
    bool useMemory = true,
    bool useTools = true,
    List<String> approvalIds = const [],
    String? correlationId,
    int maxOutputTokens = 1024,
    double temperature = 0.3,
    List<ChatImageAttachment> images = const [],
    String? workspaceRoot,
    bool desktopTaskIsolation = false,
  }) async* {
    yield SseChatEvent.fromWire('token', {'text': 'Sure.'});
    yield SseChatEvent.fromWire('done', {});
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
  });

  tearDown(() => db.close());

  ProviderContainer containerWith([http.Client? httpClient]) {
    final container = ProviderContainer(overrides: [
      databaseProvider.overrideWith((ref) => db),
      tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
      if (httpClient != null)
        syncClientProvider.overrideWith((ref) => SyncClient(db, ref, httpClient: httpClient)),
      sseAgentClientProvider.overrideWith((ref) => _OneTokenSse(ref)),
    ]);
    addTearDown(container.dispose);
    return container;
  }

  Future<List<OutboxEntry>> outbox() => db.select(db.outboxEntries).get();

  Map<String, dynamic> payloadOf(OutboxEntry e) => jsonDecode(e.payloadJson!) as Map<String, dynamic>;

  group('set on this device', () {
    test('a rename is stored and queued as the whole row, title encrypted', () async {
      final repo = containerWith().read(chatRepositoryProvider);
      await repo.renameConversation('session_1', '  Release   plan ');

      final row = (await db.select(db.conversations).get()).single;
      expect(row.conversationId, 'session_1');
      expect(row.title, 'Release plan');
      expect(row.pinned, isFalse);

      final queued = (await outbox()).single;
      expect(queued.targetTable, 'conversations');
      expect(queued.recordId, row.id);
      expect(queued.operation, 'upsert');
      final payload = payloadOf(queued);
      expect(payload['conversation_key'], 'session_1');
      expect(payload['pinned'], isFalse);
      expect(payload['archived'], isFalse);
      expect(payload['title_enc'], isNot('Release plan'), reason: 'the server only ever gets ciphertext');
      expect(EncryptionService.decryptText(payload['title_enc'] as String), 'Release plan');
    });

    test('pin and rename share one row per chat; a blank name goes back to automatic', () async {
      final repo = containerWith().read(chatRepositoryProvider);
      await repo.setConversationPinned('session_1', true);
      await repo.renameConversation('session_1', 'Release plan');
      await repo.renameConversation('session_1', '   ');

      final row = (await db.select(db.conversations).get()).single;
      expect(row.pinned, isTrue, reason: 'a rename keeps the pin');
      expect(row.title, isNull);

      final queued = await outbox();
      expect(queued, hasLength(3));
      expect(queued.map((e) => e.recordId).toSet(), {row.id});
      final last = payloadOf(queued.last);
      expect(last['title_enc'], isNull, reason: 'cleared, not left as it was on the server');
      expect(last['pinned'], isTrue);
    });

    test('archiving takes the chat out of the list and unpins it; the queue carries both', () async {
      final repo = containerWith().read(chatRepositoryProvider);
      await repo.setConversationPinned('session_1', true);
      await repo.setConversationArchived('session_1', true);

      final row = (await db.select(db.conversations).get()).single;
      expect(row.archived, isTrue);
      expect(row.pinned, isFalse, reason: 'a chat cannot stay at the top of a list it left');
      final last = payloadOf((await outbox()).last);
      expect(last['archived'], isTrue);
      expect(last['pinned'], isFalse);

      await repo.setConversationArchived('session_1', false);
      expect((await db.select(db.conversations).get()).single.archived, isFalse);
    });

    test('writing in an archived chat brings it back', () async {
      final repo = containerWith().read(chatRepositoryProvider);
      await repo.setConversationArchived('session_1', true);

      await repo.sendChatMessage(conversationId: 'session_1', userContent: 'One more thing');

      expect((await db.select(db.conversations).get()).single.archived, isFalse);
      final queued = (await outbox()).where((e) => e.targetTable == 'conversations').toList();
      expect(payloadOf(queued.last)['archived'], isFalse, reason: 'the other devices see it come back too');
    });

    test('sending in a chat with nothing set creates no settings row', () async {
      final repo = containerWith().read(chatRepositoryProvider);
      await repo.sendChatMessage(conversationId: 'session_2', userContent: 'Hello');
      expect(await db.select(db.conversations).get(), isEmpty);
    });

    test('a long name is cut to the limit', () async {
      final repo = containerWith().read(chatRepositoryProvider);
      await repo.renameConversation('session_1', 'x' * 500);
      final row = (await db.select(db.conversations).get()).single;
      expect(row.title!.length, ChatRepository.maxConversationTitleLength);
    });

    test('deleting the chat deletes its title and pin on every device', () async {
      final repo = containerWith().read(chatRepositoryProvider);
      await repo.setConversationPinned('session_1', true);
      final id = (await db.select(db.conversations).get()).single.id;

      await repo.clearConversation('session_1');

      expect(await db.select(db.conversations).get(), isEmpty);
      final deletes = (await outbox()).where((e) => e.targetTable == 'conversations' && e.operation == 'delete');
      expect(deletes.single.recordId, id);
    });
  });

  group('from the server', () {
    Map<String, dynamic> serverRow({
      String id = _serverId,
      String key = 'session_1',
      String? title = 'Release plan',
      bool pinned = true,
      String? deletedAt,
    }) =>
        {
          'id': id,
          'conversation_key': key,
          'title_enc': title == null ? null : EncryptionService.encryptText(title),
          'pinned': pinned,
          'archived': false,
          'created_at': '2026-12-01T10:00:00Z',
          'updated_at': '2026-12-01T10:00:00Z',
          'deleted_at': deletedAt,
        };

    http.Client pulling(List<Map<String, dynamic>> rows) => MockClient((request) async {
          return http.Response(jsonEncode({'cursor': 'txid:5', 'data': {'conversations': rows}}), 200);
        });

    test('a pulled row is applied, its title decrypted', () async {
      final container = containerWith(pulling([serverRow()]));
      expect((await container.read(syncClientProvider).pull()).ok, isTrue);

      final row = (await db.select(db.conversations).get()).single;
      expect(row.id, _serverId);
      expect(row.title, 'Release plan');
      expect(row.pinned, isTrue);
    });

    test("another device's row for the same chat replaces this device's copy", () async {
      final container = containerWith(pulling([serverRow(title: 'Their name')]));
      await container.read(chatRepositoryProvider).renameConversation('session_1', 'My name');
      final mine = (await db.select(db.conversations).get()).single.id;
      expect(mine, isNot(_serverId));

      await container.read(syncClientProvider).pull();

      final rows = await db.select(db.conversations).get();
      expect(rows, hasLength(1), reason: 'one row per chat, as on the server');
      expect(rows.single.id, _serverId);
      expect(rows.single.title, 'Their name');
    });

    test('an archived row from another device is applied as archived', () async {
      final row = serverRow(pinned: false)..['archived'] = true;
      final container = containerWith(pulling([row]));
      await container.read(syncClientProvider).pull();
      expect((await db.select(db.conversations).get()).single.archived, isTrue);
    });

    test('a tombstone removes the row', () async {
      final container = containerWith(pulling([serverRow(deletedAt: '2026-12-01T11:00:00Z')]));
      await db.into(db.conversations).insert(ConversationsCompanion.insert(id: _serverId, conversationId: 'session_1'));
      await container.read(syncClientProvider).pull();
      expect(await db.select(db.conversations).get(), isEmpty);
    });

    test('a push merged onto the server row re-keys the local copy', () async {
      late Map<String, dynamic> sent;
      final server = MockClient((request) async {
        final mutation = ((jsonDecode(request.body) as Map)['mutations'] as List).single as Map<String, dynamic>;
        sent = mutation;
        return http.Response(
          jsonEncode([
            {
              'id': mutation['id'],
              'table': 'conversations',
              'status': 'applied',
              'server_id': _serverId,
              'row': serverRow(title: 'Mine', pinned: false),
            },
          ]),
          200,
        );
      });
      final container = containerWith(server);
      await container.read(chatRepositoryProvider).renameConversation('session_1', 'Mine');

      expect((await container.read(syncClientProvider).push()).ok, isTrue);

      expect(sent['table'], 'conversations');
      final rows = await db.select(db.conversations).get();
      expect(rows.single.id, _serverId);
      expect(rows.single.title, 'Mine');
      expect(await outbox(), isEmpty);
    });
  });
}
