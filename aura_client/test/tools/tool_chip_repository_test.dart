// UX-TL-02 and the storage half of UX-TL-01: which frames of a streamed turn become chips, and what
// happens to an "Awaiting approval" chip once the person has answered.

import 'dart:convert';

import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

typedef _Frame = (String, Map<String, dynamic>);

/// Answers each send with the next scripted turn.
class _ScriptedSseClient extends SseAgentClient {
  _ScriptedSseClient(super.ref);

  final List<List<_Frame>> turns = [];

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
    for (final (type, data) in turns.removeAt(0)) {
      yield SseChatEvent.fromWire(type, data);
    }
  }
}

class _Tokens extends TokenManager {
  _Tokens(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

_Frame _step(String id, String status, String tool, String outcome) =>
    ('step', {'step_id': id, 'kind': 'tool', 'status': status, 'description': tool, 'tool': tool, 'outcome': outcome});

const _Frame _token = ('token', {'text': 'Done.'});
const _Frame _done = ('done', {'turn_id': 't1'});
const _Frame _heldDone = (
  'done',
  {
    'turn_id': 't1',
    'pending_tool_calls': [
      {'call_id': 'step_s1', 'tool': 'delete_task', 'arguments': {'id': '7'}, 'approval_id': 'apr.1'},
    ],
  }
);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late ProviderContainer container;
  late _ScriptedSseClient sse;
  var gatewayBody = '{"status": "rejected"}';

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    container = ProviderContainer(
      overrides: [
        databaseProvider.overrideWith((ref) => db),
        sseAgentClientProvider.overrideWith((ref) => _ScriptedSseClient(ref)),
        tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
        auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref,
            httpClient: MockClient((_) async => http.Response(gatewayBody, 200,
                headers: {'content-type': 'application/json'})))),
      ],
    );
    sse = container.read(sseAgentClientProvider) as _ScriptedSseClient;
  });

  tearDown(() async {
    container.dispose();
    await db.close();
  });

  Future<void> send(List<_Frame> frames) async {
    sse.turns.add(frames);
    await container.read(chatRepositoryProvider).sendChatMessage(conversationId: 'conv-1', userContent: 'go');
  }

  /// The chip entries of the conversation's first reply.
  Future<List<Map<String, dynamic>>> firstReplyCalls() async {
    final rows = await (db.select(db.messages)..where((m) => m.role.equals('assistant'))).get();
    final raw = rows.first.toolCallsJson;
    return raw == null ? const [] : (jsonDecode(raw) as List).cast<Map<String, dynamic>>();
  }

  test('a tool_calls frame with no result makes no chip (UX-TL-02)', () async {
    await send([
      (
        'tool_calls',
        {
          'calls': [
            {'name': 'delete_task', 'arguments': <String, dynamic>{}},
          ],
        }
      ),
      _token,
      _done,
    ]);
    expect(await firstReplyCalls(), isEmpty);
  });

  test('step frames make one entry per call with its outcome', () async {
    await send([
      _step('s1', 'running', 'create_task', 'running'),
      _step('s1', 'succeeded', 'create_task', 'done'),
      _token,
      _done,
    ]);
    final calls = await firstReplyCalls();
    expect(calls.single['name'], 'create_task');
    expect(calls.single['outcome'], 'done');
    expect(calls.single['settled'], true);
  });

  test('a turn that ends with a call still running settles it, outcome unchanged', () async {
    await send([_step('s1', 'running', 'create_task', 'running'), _token, _done]);
    final call = (await firstReplyCalls()).single;
    expect(call['outcome'], 'running');
    expect(call['settled'], true, reason: 'an older app version must not pulse it forever');
  });

  test('a stream cut off mid-call settles the chip too', () async {
    await send([_token, _step('s1', 'running', 'create_task', 'running')]);
    expect((await firstReplyCalls()).single['settled'], true);

    // What is queued for the other devices last carries both the partial text and the settled chip.
    final reply = await (db.select(db.messages)..where((m) => m.role.equals('assistant'))).getSingle();
    final queued = (await db.pendingOutbox()).lastWhere((e) => e.recordId == reply.id);
    final payload = jsonDecode(queued.payloadJson!) as Map<String, dynamic>;
    expect(EncryptionService.decryptText(payload['content_enc'] as String), 'Done.');
    expect(EncryptionService.decryptText(payload['tool_calls_enc'] as String), contains('"settled":true'));
  });

  test('approving a held call takes Awaiting approval off the old chip', () async {
    await send([_step('s1', 'blocked', 'delete_task', 'awaiting_approval'), _token, _heldDone]);
    expect((await firstReplyCalls()).single['outcome'], 'awaiting_approval');

    sse.turns.add([_token, ('done', <String, dynamic>{'turn_id': 't2'})]);
    await container.read(chatRepositoryProvider).confirmPendingCalls(
          conversationId: 'conv-1',
          calls: container.read(pendingConfirmationProvider),
        );

    final call = (await firstReplyCalls()).single;
    expect(call['name'], 'delete_task');
    expect(call.containsKey('outcome'), isFalse);
  });

  test('rejecting a held call takes it off too', () async {
    await send([_step('s1', 'blocked', 'delete_task', 'awaiting_approval'), _token, _heldDone]);

    await container.read(chatRepositoryProvider).rejectPendingCalls(container.read(pendingConfirmationProvider));

    expect((await firstReplyCalls()).single.containsKey('outcome'), isFalse);
  });

  test('revising a held plan takes it off the calls the new plan dropped', () async {
    await send([_step('s1', 'blocked', 'delete_task', 'awaiting_approval'), _token, _heldDone]);
    gatewayBody = '{"revised": true, "pending_tool_calls": [], "plan": []}';

    await container.read(chatRepositoryProvider).revisePendingPlan(
          conversationId: 'conv-1',
          calls: container.read(pendingConfirmationProvider),
          feedback: 'do not delete it',
        );

    expect((await firstReplyCalls()).single.containsKey('outcome'), isFalse);
  });
}
