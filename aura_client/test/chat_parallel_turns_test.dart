// One reply in flight per conversation, not per app (phone Engineer tab, phase 1, Task 1): an
// Engineer session and Copilot's chat can both be answering. Tokens, Stop and every in-flight
// gate belong to the conversation they came from.

import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_connection_error.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_composer.dart';
import 'package:drift/drift.dart' hide isNotNull, isNull;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/controlled_sse_client.dart';

const _limit = Duration(seconds: 5);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late ProviderContainer container;
  late ControlledSseClient sse;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    container = ProviderContainer(
      overrides: [
        databaseProvider.overrideWith((ref) => db),
        sseAgentClientProvider.overrideWith((ref) => ControlledSseClient(ref)),
      ],
    );
    sse = container.read(sseAgentClientProvider) as ControlledSseClient;
  });

  tearDown(() async {
    await sse.closeAll();
    container.dispose();
    await db.close();
  });

  ChatRepository repo() => container.read(chatRepositoryProvider);

  Future<bool> send(String conversationId, [String text = 'hello']) =>
      repo().sendChatMessage(conversationId: conversationId, userContent: text);

  String? streamingIn(String conversationId) =>
      container.read(streamingMessageIdProvider(conversationId));

  Future<List<Message>> rowsOf(String conversationId) => (db.select(db.messages)
        ..where((m) => m.conversationId.equals(conversationId))
        ..orderBy([(m) => OrderingTerm(expression: m.createdAt)]))
      .get();

  Future<Message> replyOf(String conversationId) async =>
      (await rowsOf(conversationId)).singleWhere((m) => m.role == 'assistant');

  test('a reply streaming in one chat does not block a send in another', () async {
    final first = send('a');
    await sse.opened('a');

    final second = send('b');
    await sse.opened('b');
    sse.reply('b').token('B answers');
    sse.reply('b').done();

    expect(await second.timeout(_limit), isTrue);
    expect((await replyOf('b')).content, 'B answers');
    expect(streamingIn('a'), isNotNull, reason: 'a is still answering');
    expect(streamingIn('b'), isNull);

    sse.reply('a').done();
    await first.timeout(_limit);
  });

  test('two sends started together in different chats both go', () async {
    final first = send('a');
    final second = send('b');
    await sse.opened('a');
    await sse.opened('b');
    sse.reply('a').done();
    sse.reply('b').done();

    expect(await first.timeout(_limit), isTrue);
    expect(await second.timeout(_limit), isTrue);
  });

  test('a second send in the same chat is still refused', () async {
    // Started in the same frame, as a double tap does, and again while it streams.
    final first = send('a');
    final sameFrame = send('a', 'again');
    expect(await sameFrame.timeout(_limit), isFalse);
    await sse.opened('a');

    expect(await send('a', 'and again').timeout(_limit), isFalse);
    expect(sse.requests, hasLength(1));
    expect((await rowsOf('a')).where((m) => m.role == 'user').map((m) => m.content), ['hello']);

    sse.reply('a').done();
    await first.timeout(_limit);
  });

  test('stopStreaming stops only its own chat', () async {
    final a = send('a');
    final b = send('b');
    await sse.opened('a');
    await sse.opened('b');
    sse.reply('a').token('half');
    sse.reply('b').token('B1');
    await pumpEventQueue();

    repo().stopStreaming('a');
    expect(streamingIn('a'), isNull);
    expect(streamingIn('b'), isNotNull);

    await a.timeout(_limit);
    expect(sse.reply('a').controller.hasListener, isFalse, reason: "a's connection is dropped");
    sse.reply('b').token(' B2');
    sse.reply('b').done();
    await b.timeout(_limit);

    final stopped = await replyOf('a');
    expect(stopped.content, 'half');
    expect(TurnMeta.decode(stopped.turnMetaJson).interrupted, isTrue);
    final finished = await replyOf('b');
    expect(finished.content, 'B1 B2');
    expect(TurnMeta.decode(finished.turnMetaJson).interrupted, isFalse);
  });

  test('tokens land in the chat that asked, with two streams interleaved', () async {
    final a = send('a');
    final b = send('b');
    await sse.opened('a');
    await sse.opened('b');
    for (final piece in ['one ', 'two ', 'three']) {
      sse.reply('a').token('a-$piece');
      sse.reply('b').token('b-$piece');
    }
    sse.reply('b').done();
    sse.reply('a').done();
    await Future.wait([a, b]).timeout(_limit);

    expect((await replyOf('a')).content, 'a-one a-two a-three');
    expect((await replyOf('b')).content, 'b-one b-two b-three');
  });

  // The server limits how many replies one person may generate at once.
  test('a refused second reply says so in its own chat and keeps the message', () async {
    final a = send('a');
    await sse.opened('a');
    final b = send('b', 'run the tests');
    await sse.opened('b');
    sse.reply('b').frame('error', {
      'error': 'user_concurrency_limit',
      'message': 'too many concurrent generations for this user',
    });

    expect(await b.timeout(_limit), isFalse);
    final rows = await rowsOf('b');
    expect(rows.first.content, 'run the tests');
    expect(isChatConnectionErrorText(rows.last.content), isTrue);
    expect(rows.last.content, 'Connection Error: user_concurrency_limit',
        reason: 'the stored row carries the error code, not the server\'s prose (W-12)');
    expect(streamingIn('a'), isNotNull);

    sse.reply('a').token('still here');
    sse.reply('a').done();
    await a.timeout(_limit);
    expect((await replyOf('a')).content, 'still here');
  });

  test('retry, approval and a server-held approval in another chat go through', () async {
    // Chat b: a held turn, then a turn that failed to connect.
    Future<void> insert(String id, String role, String content, int second, {String? turnId}) =>
        db.into(db.messages).insert(
              MessagesCompanion.insert(
                id: id,
                conversationId: 'b',
                role: role,
                content: content,
                createdAt: DateTime(2026, 12, 4, 12, 0, second),
                turnMetaJson: Value(turnId == null ? null : TurnMeta(turnId: turnId).encode()),
              ),
            );
    await insert('u1', 'user', 'delete record A', 1);
    await insert('a1', 'assistant', '', 2, turnId: 'turn-1');
    await insert('u2', 'user', 'read it', 3);
    await insert('a2', 'assistant', kChatConnectionErrorMessage, 4);

    final a = send('a');
    await sse.opened('a');

    final confirmed = repo().confirmPendingCalls(conversationId: 'b', calls: const [
      PendingToolCall(tool: 'delete_record', turnId: 'turn-1', approvalId: 'apr.1'),
    ]);
    await sse.opened('b');
    sse.reply('b').done();
    expect(await confirmed.timeout(_limit), isTrue);

    final retried = repo().retryLastFailedTurn(conversationId: 'b', errorMessageId: 'a2');
    await sse.opened('b', count: 2);
    sse.reply('b').done();
    expect(await retried.timeout(_limit), isTrue);

    ServerApproval held(String id, String session) =>
        ServerApproval(approvalId: id, tool: 'run_command', sessionId: session, turnId: 't', expiresAt: null);
    final approved = repo().approveServerHeld(conversationId: 'b', approvals: [held('apr.2', 'b')]);
    await sse.opened('b', count: 3);
    sse.reply('b').done();
    expect(await approved.timeout(_limit), isTrue);

    // The same gates still hold in the chat that is answering.
    expect(await repo().approveServerHeld(conversationId: 'a', approvals: [held('apr.3', 'a')]), isFalse);
    expect(
      await repo().retryLastFailedTurn(conversationId: 'a', errorMessageId: (await replyOf('a')).id),
      isFalse,
    );
    expect(sse.requests.where((r) => r.sessionId == 'a'), hasLength(1));

    sse.reply('a').done();
    await a.timeout(_limit);
  });

  testWidgets("another chat's reply leaves this composer enabled and showing Send", (tester) async {
    final widgetDb = AppDatabase.forTesting(NativeDatabase.memory());
    final scope = ProviderContainer(
      overrides: [
        databaseProvider.overrideWith((ref) {
          ref.onDispose(widgetDb.close);
          return widgetDb;
        }),
      ],
    );
    addTearDown(scope.dispose);
    scope.read(streamingMessagesProvider.notifier).start('a', 'reply-a');

    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: scope,
        child: MaterialApp(
          theme: AuraThemeV2.light,
          home: Scaffold(
            body: ChatComposer(
              controller: TextEditingController(),
              isMobile: true,
              onSend: () {},
              conversationId: 'b',
              agentId: 'engineer',
            ),
          ),
        ),
      ),
    );

    expect(find.byKey(const ValueKey('chat-stop-button')), findsNothing);
    // An empty box shows the mic in the one button's place; nothing streams here.
    expect(find.byKey(const ValueKey('chat-voice-button')), findsOneWidget);
    expect(tester.widget<TextField>(find.byType(TextField)).enabled, isTrue);
    expect(scope.read(chatViewModelProvider).composerLocked('b', isStreaming: false), isFalse);

    scope.read(streamingMessagesProvider.notifier).start('b', 'reply-b');
    await tester.pump();
    expect(find.byKey(const ValueKey('chat-stop-button')), findsOneWidget);
    // Its own reply streaming: the field stays open, for a next message that is queued (UX-11).
    expect(tester.widget<TextField>(find.byType(TextField)).enabled, isTrue);
    expect(find.byIcon(Icons.arrow_upward), findsNothing);
    expect(find.byKey(const ValueKey('chat-voice-button')), findsNothing);
  });
}
