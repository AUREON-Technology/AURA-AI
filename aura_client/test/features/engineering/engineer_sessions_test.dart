// Phone Engineer tab, phase 1, Task 4: what the tab knows about each code session -- any chat
// with at least one Engineer reply -- and which of five states it is in.

import 'dart:convert';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_connection_error.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:drift/drift.dart' hide isNotNull, isNull;
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final _now = DateTime(2026, 12, 4, 12);

const _held = PendingToolCall(
  tool: 'run_command',
  arguments: {'command': 'npm install zod'},
  approvalId: 'apr.1',
  turnId: 't1',
);

Message _reply({
  String content = 'Done.',
  TurnMeta? meta,
  List<Map<String, dynamic>>? toolCalls,
  Duration age = const Duration(minutes: 5),
}) =>
    Message(
      id: 'm1',
      conversationId: 'c1',
      role: 'assistant',
      content: content,
      agentId: 'engineer',
      createdAt: _now.subtract(age),
      turnMetaJson: meta?.encode(),
      toolCallsJson: toolCalls == null ? null : jsonEncode(toolCalls),
    );

EngineerSession _from(Message reply, {bool streaming = false, bool serverPending = false}) => engineerSessionFrom(
      id: 'c1',
      latestAssistant: reply,
      streaming: streaming,
      serverPending: serverPending,
      now: _now,
    );

/// Answers as the server does: an approval past its expiry is no longer listed.
class _Approvals implements ServerApprovalsClient {
  _Approvals([this.rows = const [], this.fails = false]);

  final List<ServerApproval> rows;
  final bool fails;

  @override
  Future<List<ServerApproval>> pending() async {
    if (fails) throw AuraApiError(error: 'unreachable', message: 'no network', retryable: true);
    return [for (final row in rows) if (row.expiresAt?.isAfter(DateTime.now()) ?? true) row];
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('status of one session', () {
    test('a finished reply is done', () {
      expect(_from(_reply()).status, EngineerSessionStatus.done);
    });

    test('a reply still streaming is running, whatever its turn holds', () {
      final reply = _reply(meta: const TurnMeta(pendingToolCalls: [_held]));
      expect(_from(reply, streaming: true, serverPending: true).status, EngineerSessionStatus.running);
    });

    test('a held call inside the server window needs approval', () {
      final reply = _reply(content: '', meta: const TurnMeta(pendingToolCalls: [_held]));
      expect(_from(reply).status, EngineerSessionStatus.needsApproval);
    });

    test('a reply that ends by asking something waits for the answer', () {
      for (final content in [
        'This folder holds two websites. Which should I review first?',
        '**Which one should I review?**\n',
        'Which should I review first?\n\n1. The shop\n2. The admin pages',
        'بأيهما أبدأ؟',
      ]) {
        expect(_from(_reply(content: content)).status, EngineerSessionStatus.needsAnswer, reason: content);
      }
      for (final content in ['Why? Because the list was cut. It is fixed.', 'Done:\n- read the pages\n- fixed the menu', '']) {
        expect(_from(_reply(content: content)).status, EngineerSessionStatus.done, reason: content);
      }
    });

    test('a held call older than one hour is not needsApproval', () {
      final reply = _reply(
        content: '',
        meta: const TurnMeta(pendingToolCalls: [_held]),
        age: kHeldTurnTtl + const Duration(minutes: 1),
      );
      expect(_from(reply).status, EngineerSessionStatus.done);
    });

    test('a held call the user already answered is not needsApproval', () {
      final reply = _reply(meta: const TurnMeta(pendingToolCalls: [_held], confirmationResolved: true));
      expect(_from(reply).status, EngineerSessionStatus.done);
    });

    test('a connection failure is failed', () {
      final reply = _reply(content: '$kChatConnectionErrorPrefix: timed out');
      expect(_from(reply).status, EngineerSessionStatus.failed);
    });

    // A turn that was refused or withheld ended in failure, whatever words its row carries.
    test('a refused turn is failed, not done', () {
      for (final content in [
        '$kChatPlanLimitPrefix: no messages left',
        kChatBlockedText,
        kChatWithheldText,
        kChatFeatureUnavailableText,
        kChatApprovalExpiredText,
        kChatEngineerConsentNeededText,
        engineerLimitReachedText({'reset_at': '2026-12-05T01:00:00Z'}),
      ]) {
        expect(_from(_reply(content: content)).status, EngineerSessionStatus.failed, reason: content);
      }
      // This one ran; only its answer was lost.
      expect(_from(_reply(content: kChatApprovalAlreadyUsedText)).status, EngineerSessionStatus.done);
    });

    test('a reply cut short is stopped', () {
      final reply = _reply(content: 'Half', meta: const TurnMeta(interrupted: true));
      expect(_from(reply).status, EngineerSessionStatus.stopped);
    });

    test('the last command is the newest run_command call, the held one first', () {
      final calls = [
        {'name': 'run_command', 'arguments': {'command': 'npm test'}},
        {'name': 'read_file', 'arguments': {'path': 'a.js'}},
        {'name': 'run_command', 'arguments': {'command': 'npm run build'}},
      ];
      expect(_from(_reply(toolCalls: calls)).lastCommand, 'npm run build');
      expect(
        _from(_reply(toolCalls: calls, meta: const TurnMeta(pendingToolCalls: [_held]))).lastCommand,
        'npm install zod',
      );
      expect(_from(_reply()).lastCommand, isNull);
    });
  });

  group('the sessions list', () {
    late AppDatabase db;

    setUp(() async {
      await EncryptionService.init();
      db = AppDatabase.forTesting(NativeDatabase.memory());
    });

    tearDown(() => db.close());

    Future<void> insert(
      String conversationId,
      String role,
      String content, {
      String? agentId,
      TurnMeta? meta,
      int minutesAgo = 5,
    }) {
      final at = DateTime.now().subtract(Duration(minutes: minutesAgo));
      return db.into(db.messages).insert(
            MessagesCompanion.insert(
              id: '$conversationId-$role-$minutesAgo',
              conversationId: conversationId,
              role: role,
              content: content,
              agentId: Value(agentId),
              turnMetaJson: Value(meta?.encode()),
              createdAt: at,
              updatedAt: Value(at),
            ),
          );
    }

    /// An Engineer session with one question and one reply.
    Future<void> session(String id, {String question = 'Fix the bug', TurnMeta? meta, int minutesAgo = 5}) async {
      await insert(id, 'user', question, minutesAgo: minutesAgo + 1);
      await insert(id, 'assistant', 'On it.', agentId: 'engineer', meta: meta, minutesAgo: minutesAgo);
    }

    ProviderContainer containerWith([_Approvals? approvals]) {
      final container = ProviderContainer(
        overrides: [
          databaseProvider.overrideWith((ref) => db),
          serverApprovalsClientProvider.overrideWithValue(approvals ?? _Approvals()),
        ],
      );
      addTearDown(container.dispose);
      return container;
    }

    /// Listens to the list, lets the queries and the approvals request answer, and reads it.
    Future<List<EngineerSession>> listed(ProviderContainer container) async {
      final subscription = container.listen(engineerSessionsProvider, (_, _) {});
      for (var i = 0; i < 20; i++) {
        await pumpEventQueue();
      }
      return subscription.read().requireValue;
    }

    test('a server-listed approval makes a synced session needsApproval', () async {
      await session('c1');
      final list = await listed(containerWith(_Approvals(const [
        ServerApproval(approvalId: 'apr.9', tool: 'run_command', sessionId: 'c1', turnId: 't', expiresAt: null),
      ])));
      expect(list.single.status, EngineerSessionStatus.needsApproval);
    });

    /// Lets [span] of real time pass, then reads the list again; nothing else has changed.
    Future<List<EngineerSession>> listedAfter(
      ProviderSubscription<AsyncValue<List<EngineerSession>>> subscription,
      Duration span,
    ) async {
      await Future<void>.delayed(span);
      for (var i = 0; i < 20; i++) {
        await pumpEventQueue();
      }
      return subscription.read().requireValue;
    }

    test('a held call stops needing approval when its window closes, with nothing else changing', () async {
      // Stored in whole seconds, so the window closes between two and three seconds from now.
      final at = DateTime.now().subtract(kHeldTurnTtl - const Duration(seconds: 3));
      await db.into(db.messages).insert(MessagesCompanion.insert(
            id: 'a1',
            conversationId: 'c1',
            role: 'assistant',
            content: '',
            agentId: const Value('engineer'),
            turnMetaJson: Value(const TurnMeta(pendingToolCalls: [_held]).encode()),
            createdAt: at,
            updatedAt: Value(at),
          ));
      final container = containerWith();
      final subscription = container.listen(engineerSessionsProvider, (_, _) {});

      expect((await listedAfter(subscription, Duration.zero)).single.status, EngineerSessionStatus.needsApproval);
      expect(
        (await listedAfter(subscription, const Duration(seconds: 4))).single.status,
        EngineerSessionStatus.done,
      );
    });

    test('a server-listed approval stops showing once it expires', () async {
      await session('c1');
      final container = containerWith(_Approvals([
        ServerApproval(
          approvalId: 'apr.9',
          tool: 'run_command',
          sessionId: 'c1',
          turnId: 't',
          expiresAt: DateTime.now().add(const Duration(seconds: 2)),
        ),
      ]));
      final subscription = container.listen(engineerSessionsProvider, (_, _) {});

      expect((await listedAfter(subscription, Duration.zero)).single.status, EngineerSessionStatus.needsApproval);
      expect(
        (await listedAfter(subscription, const Duration(seconds: 4))).single.status,
        EngineerSessionStatus.done,
      );
    });

    test('a synced reply with no turn data is done, with no workspaceRoot', () async {
      await session('c1');
      final list = await listed(containerWith());
      expect(list.single.status, EngineerSessionStatus.done);
      expect(list.single.workspaceRoot, isNull);
      expect(list.single.title, 'Fix the bug');
    });

    test('a turn this phone ran on a computer carries its folder', () async {
      await session('c1', meta: const TurnMeta(workspaceRoot: '/home/me/api'));
      expect((await listed(containerWith())).single.workspaceRoot, '/home/me/api');
    });

    test('a chat with no Engineer reply is not listed', () async {
      await insert('copilot', 'user', 'hello');
      await insert('copilot', 'assistant', 'hi', agentId: 'orchestrator');
      await session('c1');
      expect((await listed(containerWith())).map((s) => s.id), ['c1']);
    });

    test('a renamed chat shows its new title, and an archived one is marked', () async {
      await session('c1');
      final container = containerWith();
      final repo = container.read(chatRepositoryProvider);
      await repo.renameConversation('c1', 'Add pagination');
      await repo.setConversationArchived('c1', true);

      final list = await listed(container);
      expect(list.single.title, 'Add pagination');
      expect(list.single.archived, isTrue);
    });

    test('order is needsApproval, running, then newest', () async {
      await session('old', minutesAgo: 40);
      await session('new', minutesAgo: 2);
      await session('running', minutesAgo: 30);
      await session('held', meta: const TurnMeta(pendingToolCalls: [_held]), minutesAgo: 20);
      final container = containerWith();
      container.read(streamingMessagesProvider.notifier).start('running', 'running-assistant-30');

      final list = await listed(container);
      expect(list.map((s) => s.id), ['held', 'running', 'new', 'old']);
    });

    test('an approvals request that fails leaves the list showing', () async {
      await session('c1');
      final list = await listed(containerWith(_Approvals(const [], true)));
      expect(list.single.status, EngineerSessionStatus.done);
    });
  });
}
