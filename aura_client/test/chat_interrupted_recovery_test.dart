// W-10: a reply left mid-stream by a closed tab is marked interrupted on the next start, and
// W-12: a failed turn stores a fixed marker, never the exception text.
import 'dart:convert';

import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_connection_error.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Tokens extends TokenManager {
  _Tokens(super.ref);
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

  ProviderContainer scope({http.Client? client}) {
    final container = ProviderContainer(overrides: [
      databaseProvider.overrideWith((ref) {
        ref.onDispose(db.close);
        return db;
      }),
      tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
      if (client != null) sseAgentClientProvider.overrideWith((ref) => SseAgentClient(ref, httpClient: client)),
    ]);
    addTearDown(container.dispose);
    return container;
  }

  Future<void> orphan(String id, String content, {bool inProgress = true}) => db.into(db.messages).insert(
        MessagesCompanion.insert(
          id: id,
          conversationId: 'chat-1',
          role: 'assistant',
          content: content,
          turnMetaJson: Value(TurnMeta(inProgress: inProgress).encode()),
          createdAt: DateTime.now(),
          updatedAt: Value(DateTime.now()),
        ),
      );

  Future<Message> row(String id) => (db.select(db.messages)..where((m) => m.id.equals(id))).getSingle();

  test('a partial reply from a previous session is marked interrupted and queued', () async {
    await orphan('m-partial', 'Half an answ');
    await orphan('m-empty', '');
    await orphan('m-done', 'Finished answer', inProgress: false);
    final container = scope();

    final recovered = await container.read(chatRepositoryProvider).recoverInterruptedTurns();

    expect(recovered, 2);
    final partial = TurnMeta.decode((await row('m-partial')).turnMetaJson);
    expect(partial.interrupted, isTrue);
    expect(partial.inProgress, isFalse);
    expect((await row('m-partial')).content, 'Half an answ', reason: 'the text is kept');
    final empty = TurnMeta.decode((await row('m-empty')).turnMetaJson);
    expect(empty.inProgress, isFalse);
    expect(empty.interrupted, isFalse, reason: 'nothing to keep: the empty-answer retry card shows');
    expect(TurnMeta.decode((await row('m-done')).turnMetaJson).interrupted, isFalse);
    final queued = (await db.pendingOutbox()).map((e) => e.recordId).toSet();
    expect(queued, contains('m-partial'), reason: 'other devices still hold only the empty placeholder');
    expect(queued, isNot(contains('m-done')));
  });

  test('a reply this session is still streaming is left alone', () async {
    await orphan('m-live', 'Streaming now');
    final container = scope();
    container.read(streamingMessagesProvider.notifier).start('chat-1', 'm-live');

    expect(await container.read(chatRepositoryProvider).recoverInterruptedTurns(), 0);
    expect(TurnMeta.decode((await row('m-live')).turnMetaJson).inProgress, isTrue);
  });

  test('opening the conversation recovers its orphans', () async {
    await orphan('m-partial', 'Half an answ');
    final container = scope();
    final sub = container.read(chatRepositoryProvider).watchMessages('chat-1').listen((_) {});
    addTearDown(sub.cancel);
    await pumpEventQueue(times: 50);

    expect(TurnMeta.decode((await row('m-partial')).turnMetaJson).interrupted, isTrue);
  });

  test('a finished turn leaves no in-progress marker behind', () async {
    final done = utf8.encode('event: token\ndata: {"text":"Hi"}\n\n'
        'event: done\ndata: {"turn_id":"t1"}\n\n');
    final container = scope(
      client: MockClient.streaming((r, _) async => http.StreamedResponse(Stream.value(done), 200)),
    );
    await container.read(chatRepositoryProvider).sendChatMessage(conversationId: 'chat-2', userContent: 'hello');

    final assistant = (await db.select(db.messages).get()).singleWhere((m) => m.role == 'assistant');
    expect(TurnMeta.decode(assistant.turnMetaJson).inProgress, isFalse);
  });

  test('a network failure stores the fixed marker, not the exception text', () async {
    final container = scope(
      client: MockClient.streaming((r, _) async =>
          throw http.ClientException('Failed to fetch, uri=https://api.example.test/api/v3/chat')),
    );
    await container.read(chatRepositoryProvider).sendChatMessage(conversationId: 'chat-3', userContent: 'hello');

    final assistant = (await db.select(db.messages).get()).singleWhere((m) => m.role == 'assistant');
    expect(assistant.content, kChatConnectionErrorMessage);
    expect(assistant.content, isNot(contains('Failed to fetch')));
    expect(assistant.content, isNot(contains('example.test')));
    expect(isChatConnectionErrorText(assistant.content), isTrue, reason: 'Retry still shows');
    final queued = (await db.pendingOutbox()).where((e) => e.recordId == assistant.id).map((e) => e.payloadJson);
    expect(queued.join(), isNot(contains('example.test')));
  });
}
