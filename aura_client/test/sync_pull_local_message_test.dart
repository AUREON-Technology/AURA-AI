// W-11: a pull must not overwrite a message this device is streaming or has queued.
//
// The pull returns this device's own just-pushed rows. The empty assistant placeholder is pushed
// when a turn starts, so a sync that fires mid-turn used to bring back "" over the partial answer.
import 'dart:convert';

import 'package:aura_client/core/auth/refresh_token_store.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Store implements RefreshTokenStore {
  @override
  Future<String?> read() async => null;
  @override
  Future<void> write(String value) async {}
  @override
  Future<void> delete() async {}
}

class _Tokens extends TokenManager {
  _Tokens(super.ref) : super(store: _Store());
  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late AppDatabase db;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
  });
  tearDown(() => db.close());

  Future<void> insertLocal(String id, String content) => db.into(db.messages).insert(
        MessagesCompanion.insert(
          id: id,
          conversationId: 'chat-1',
          role: 'assistant',
          content: content,
          createdAt: DateTime.utc(2026, 11, 1),
          updatedAt: Value(DateTime.utc(2026, 11, 1, 0, 0, 5)),
        ),
      );

  Map<String, dynamic> serverRow(String id, String content) => {
        'id': id,
        'conversation_id': 'chat-1',
        'role': 'assistant',
        'content_enc': EncryptionService.encryptText(content),
        'created_at': '2026-11-01T00:00:00Z',
        'updated_at': '2026-11-01T00:00:01Z',
        'deleted_at': null,
      };

  ProviderContainer scope(List<Map<String, dynamic>> rows) {
    final server = MockClient((_) async => http.Response(
        jsonEncode({'cursor': 'txid:3', 'data': {'messages': rows}}), 200));
    final container = ProviderContainer(overrides: [
      tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
      syncClientProvider.overrideWith((ref) => SyncClient(db, ref, httpClient: server)),
    ]);
    addTearDown(container.dispose);
    return container;
  }

  Future<String> contentOf(String id) async =>
      (await (db.select(db.messages)..where((m) => m.id.equals(id))).getSingle()).content;

  test('the pushed placeholder is empty: the payload is captured when it is queued', () async {
    // The report did not verify this; the placeholder is queued with content "" and that payload is
    // what the server then returns on the next pull.
    await insertLocal('m-1', '');
    await db.enqueueOutbox(table: 'messages', recordId: 'm-1', operation: 'upsert', payload: {'content': ''});
    final entry = (await db.pendingOutbox()).single;
    expect(jsonDecode(entry.payloadJson!)['content'], '');
  });

  test('a message being streamed here is not replaced by the server copy', () async {
    await insertLocal('m-1', 'Partial answer so far');
    final container = scope([serverRow('m-1', '')]);
    container.read(streamingMessagesProvider.notifier).start('chat-1', 'm-1');

    final result = await container.read(syncClientProvider).pull();

    expect(result.ok, isTrue);
    expect(await contentOf('m-1'), 'Partial answer so far');
  });

  test('a message with a change waiting in the outbox keeps the local text', () async {
    await insertLocal('m-1', 'Local edit');
    await db.enqueueOutbox(table: 'messages', recordId: 'm-1', operation: 'upsert', payload: {'content': 'Local edit'});
    final container = scope([serverRow('m-1', 'older server text')]);

    await container.read(syncClientProvider).pull();

    expect(await contentOf('m-1'), 'Local edit');
  });

  test('other messages still apply, and so does the same row once nothing is pending', () async {
    await insertLocal('m-1', 'Partial answer so far');
    final container = scope([serverRow('m-1', 'final server text'), serverRow('m-2', 'from another device')]);

    await container.read(syncClientProvider).pull();

    expect(await contentOf('m-1'), 'final server text', reason: 'not streaming, nothing queued: server wins');
    expect(await contentOf('m-2'), 'from another device');
  });
}
