// ADR-085, through the real chat repository: `tool_output` frames fill the running step's live
// buffer (never the stored reply), and the buffer goes once the step or the turn ends.
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/live_command_output.dart';
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _Sse extends SseAgentClient {
  _Sse(super.ref, this.db);
  final AppDatabase db;
  String? seenWhileRunning;
  bool? goneAfterStep;

  Future<String> _assistantId() async =>
      (await db.select(db.messages).get()).lastWhere((m) => m.role == 'assistant').id;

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
    yield SseChatEvent.fromWire('step', {
      'step_id': 's1',
      'status': 'running',
      'tool': 'run_command',
      'blocks': [
        {'type': 'command', 'command': 'npm test'},
      ],
    });
    yield SseChatEvent.fromWire('tool_output', {'tool': 'run_command', 'stream': 'stdout', 'data': 'line 1\n'});
    yield SseChatEvent.fromWire('tool_output', {'tool': 'run_command', 'stream': 'stderr', 'data': 'warn\n'});
    final id = await _assistantId();
    seenWhileRunning = LiveCommandOutputs.instance.peek(id, 's1')?.text;
    yield SseChatEvent.fromWire('step', {'step_id': 's1', 'status': 'succeeded', 'tool': 'run_command', 'outcome': 'done'});
    goneAfterStep = LiveCommandOutputs.instance.peek(id, 's1') == null;
    yield SseChatEvent.fromWire('token', {'text': 'Tests passed.'});
    yield SseChatEvent.fromWire('done', {});
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('tool_output fills the running step live and is not stored with the reply', () async {
    await EncryptionService.init();
    final db = AppDatabase.forTesting(NativeDatabase.memory());
    late _Sse sse;
    final container = ProviderContainer(overrides: [
      databaseProvider.overrideWith((ref) {
        ref.onDispose(db.close);
        return db;
      }),
      sseAgentClientProvider.overrideWith((ref) => sse = _Sse(ref, db)),
    ]);
    addTearDown(container.dispose);

    await container.read(chatRepositoryProvider).sendChatMessage(conversationId: 'conv-1', userContent: 'run tests');

    expect(sse.seenWhileRunning, 'line 1\nwarn\n');
    expect(sse.goneAfterStep, isTrue);
    final reply = (await db.select(db.messages).get()).lastWhere((m) => m.role == 'assistant');
    expect(reply.content, 'Tests passed.');
    expect('${reply.turnMetaJson}', isNot(contains('line 1')));
    expect(LiveCommandOutputs.instance.peek(reply.id, 's1'), isNull);
  });
}
