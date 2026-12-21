// ADR-085 end to end through the chat repository: what `/chat/stream` receives for the chat's
// permission mode, and what an approval asks the server to remember.
import 'dart:convert';

import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:drift/drift.dart' hide isNull, isNotNull;
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _StubTokenManager extends TokenManager {
  _StubTokenManager(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

List<int> _frame(String event, Map<String, dynamic> data) =>
    utf8.encode('event: $event\ndata: ${jsonEncode(data)}\n\n');

const _suggested = PendingToolCall(
  callId: 'step_s1',
  tool: 'run_command',
  arguments: {'command': 'npm test -- auth'},
  turnId: 'turn-1',
  approvalId: 'apr.1',
  ruleSuggestion: RuleSuggestion(tool: 'command', pattern: 'npm test *', label: 'Command(npm test *)'),
);

const _locked = PendingToolCall(
  callId: 'step_s2',
  tool: 'send_email',
  turnId: 'turn-1',
  approvalId: 'apr.2',
  permissionLock: 'outside',
);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  final requests = <Map<String, dynamic>>[];

  setUp(() async {
    await EncryptionService.init();
    SharedPreferences.setMockInitialValues({});
    db = AppDatabase.forTesting(NativeDatabase.memory());
    requests.clear();
  });

  ProviderContainer container() {
    final client = MockClient.streaming((request, bodyStream) async {
      requests.add(jsonDecode(await bodyStream.bytesToString()) as Map<String, dynamic>);
      return http.StreamedResponse(
        Stream.fromIterable([_frame('token', {'text': 'Done.'}), _frame('done', {'turn_id': 'turn-2'})]),
        200,
      );
    });
    final c = ProviderContainer(overrides: [
      databaseProvider.overrideWith((ref) {
        ref.onDispose(db.close);
        return db;
      }),
      tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
      sseAgentClientProvider.overrideWith((ref) => SseAgentClient(ref, httpClient: client)),
    ]);
    addTearDown(c.dispose);
    return c;
  }

  Future<void> insertHeldTurn() async {
    await db.into(db.messages).insert(MessagesCompanion.insert(
          id: 'u1', conversationId: 'conv-1', role: 'user', content: 'fix the login test',
          createdAt: DateTime(2026, 12, 21, 8, 0, 1),
        ));
    await db.into(db.messages).insert(MessagesCompanion.insert(
          id: 'a1', conversationId: 'conv-1', role: 'assistant', content: 'Needs your OK',
          createdAt: DateTime(2026, 12, 21, 8, 0, 2),
          turnMetaJson: Value(const TurnMeta(turnId: 'turn-1', pendingToolCalls: [_suggested, _locked]).encode()),
        ));
  }

  test('nothing known and nothing chosen: no permission_mode, no remember', () async {
    final c = container();
    await c.read(chatRepositoryProvider).sendChatMessage(conversationId: 'conv-1', userContent: 'hello');
    expect(requests.single.containsKey('permission_mode'), isFalse);
    expect(requests.single.containsKey('remember'), isFalse);
  });

  test("the person's default is sent while the chat has no mode of its own", () async {
    final c = container();
    c.read(permissionDefaultModeProvider.notifier).set('plan');
    await c.read(chatRepositoryProvider).sendChatMessage(conversationId: 'conv-1', userContent: 'hello');
    expect(requests.single['permission_mode'], 'plan');
  });

  test("the chat's own mode wins, on every turn", () async {
    final c = container();
    c.read(permissionDefaultModeProvider.notifier).set('plan');
    await c.read(chatPermissionModeProvider('conv-1').notifier).setMode('edits');
    final repo = c.read(chatRepositoryProvider);
    await repo.sendChatMessage(conversationId: 'conv-1', userContent: 'one');
    await repo.sendChatMessage(conversationId: 'conv-1', userContent: 'two');
    expect(requests.map((r) => r['permission_mode']), ['edits', 'edits']);
    // Another chat follows the default.
    await repo.sendChatMessage(conversationId: 'conv-2', userContent: 'three');
    expect(requests.last['permission_mode'], 'plan');
  });

  test('"Allow for this chat" sends remember with the approval, once; a locked call is never remembered',
      () async {
    final c = container();
    await insertHeldTurn();
    c.read(pendingConfirmationProvider.notifier).addPending([_suggested, _locked]);

    final ok = await c.read(chatRepositoryProvider).confirmPendingCalls(
      conversationId: 'conv-1',
      calls: [_suggested, _locked],
      remember: const [
        ApprovalRemember(approvalId: 'apr.1', scope: 'chat', pattern: 'npm test *'),
        ApprovalRemember(approvalId: 'apr.2', scope: 'always'),
        // Not one of the approved calls: dropped.
        ApprovalRemember(approvalId: 'apr.elsewhere', scope: 'chat'),
      ],
    );

    expect(ok, isTrue);
    expect(requests.single['approval_ids'], ['apr.1', 'apr.2']);
    expect(requests.single['message'], 'fix the login test');
    expect(requests.single['remember'], [
      {'approval_id': 'apr.1', 'scope': 'chat', 'pattern': 'npm test *'},
    ]);
    // Spent: the next message carries nothing to remember.
    expect(c.read(chatApprovalRemembersProvider), isEmpty);
    await c.read(chatRepositoryProvider).sendChatMessage(conversationId: 'conv-1', userContent: 'next');
    expect(requests.last.containsKey('remember'), isFalse);
  });

  test('a plain approval sends no remember', () async {
    final c = container();
    await insertHeldTurn();
    await c.read(chatRepositoryProvider).confirmPendingCalls(conversationId: 'conv-1', calls: [_suggested]);
    expect(requests.single['approval_ids'], ['apr.1']);
    expect(requests.single.containsKey('remember'), isFalse);
  });

  test('chatStreamBody keeps remember only for the approval ids of that request', () {
    final body = chatStreamBody(
      message: 'm',
      sessionId: 's',
      agentId: 'engineer',
      approvalIds: const ['apr.1'],
      permissionMode: 'auto',
      remember: const [
        ApprovalRemember(approvalId: 'apr.1', scope: 'always'),
        ApprovalRemember(approvalId: 'apr.9', scope: 'chat', pattern: 'git *'),
      ],
    );
    expect(body['permission_mode'], 'auto');
    expect(body['remember'], [
      {'approval_id': 'apr.1', 'scope': 'always', 'pattern': null},
    ]);
    final plain = chatStreamBody(message: 'm', sessionId: 's', agentId: 'engineer');
    expect(plain.containsKey('permission_mode'), isFalse);
    expect(plain.containsKey('remember'), isFalse);
  });
}
