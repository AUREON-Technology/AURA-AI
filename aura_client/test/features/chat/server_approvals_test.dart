// Audit E3 (2026-11-30): a held tool call lived only on the device that received the turn, so on
// another device the person was told an approval was waiting and could neither see nor answer it.
// The server's pending list now fills that gap per conversation.
import 'dart:convert';

import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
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

class _RecordingSseClient extends SseAgentClient {
  _RecordingSseClient(super.ref);

  final List<({String sessionId, List<String> approvalIds})> requests = [];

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
    requests.add((sessionId: sessionId, approvalIds: List.of(approvalIds)));
    yield SseChatEvent.fromWire('token', {'text': 'Pushed.'});
    yield SseChatEvent.fromWire('done', {'turn_id': 'turn-resumed', 'pending_tool_calls': []});
  }
}

Map<String, Object?> _row(String id, {String session = 'conv-1', String turn = 'turn-1', String tool = 'git_push'}) => {
      'approval_id': id, 'status': 'pending', 'tool': tool, 'call_id': 'step_s1',
      'session_id': session, 'turn_id': turn, 'created_at': '2026-11-30T10:00:00Z',
      'expires_at': '2026-11-30T11:00:00Z', 'decided_at': null, 'decided_via': null,
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late List<http.Request> gateway;
  late _RecordingSseClient sse;

  ProviderContainer container(List<Map<String, Object?>> pending) {
    final c = ProviderContainer(overrides: [
      databaseProvider.overrideWith((ref) => db),
      tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
      sseAgentClientProvider.overrideWith((ref) => _RecordingSseClient(ref)),
      auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: MockClient((request) async {
            gateway.add(request);
            if (request.method == 'GET') return http.Response(jsonEncode({'approvals': pending}), 200);
            return http.Response(jsonEncode({'status': 'rejected'}), 200);
          }))),
    ]);
    addTearDown(c.dispose);
    sse = c.read(sseAgentClientProvider) as _RecordingSseClient;
    return c;
  }

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    gateway = [];
  });
  tearDown(() => db.close());

  test('lists only this chat\'s held calls, and none this device already shows', () async {
    final c = container([_row('apr.a'), _row('apr.b', session: 'conv-2'), _row('apr.local')]);
    c.read(pendingConfirmationProvider.notifier).addPending(
        [const PendingToolCall(callId: 'step_s1', tool: 'git_push', arguments: {}, approvalId: 'apr.local')]);
    c.listen(serverPendingApprovalsProvider('conv-1'), (_, _) {});

    final shown = await c.read(serverPendingApprovalsProvider('conv-1').future);
    expect(shown.map((a) => a.approvalId), ['apr.a']);
  });

  test('approving resends their approval ids on this chat', () async {
    final c = container([]);
    final answered = await c.read(chatRepositoryProvider).approveServerHeld(
      conversationId: 'conv-1',
      approvals: [ServerApproval.fromJson(_row('apr.a'))!, ServerApproval.fromJson(_row('apr.b'))!],
    );
    expect(answered, isTrue);
    expect(sse.requests.single.sessionId, 'conv-1');
    expect(sse.requests.single.approvalIds, ['apr.a', 'apr.b']);
  });

  test('rejecting refuses once per held turn on the server', () async {
    final c = container([]);
    await c.read(chatRepositoryProvider).rejectServerHeld([
      ServerApproval.fromJson(_row('apr.a'))!,
      ServerApproval.fromJson(_row('apr.b'))!,
      ServerApproval.fromJson(_row('apr.c', turn: 'turn-2'))!,
    ]);
    expect(gateway.map((r) => r.url.path),
        ['/api/v3/approvals/apr.a/reject', '/api/v3/approvals/apr.c/reject']);
  });
}
