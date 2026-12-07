// A conversation's plan choice, end to end through the chat repository: what `/chat/stream`
// receives, what is stored from the `done` frame, and when the definition of done is spent.
//
// A turn that finishes spends it (it described that task); a turn held for approval keeps it,
// because the approval resend is what runs the plan; a turn that failed keeps it, so Retry sends
// it again. The plan mode is the person's standing choice and is never cleared by a turn.
import 'dart:async';
import 'dart:convert';

import 'package:aura_client/core/ai/chat_plan_choice.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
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

  ProviderContainer containerAnswering(List<List<int>> Function(int call) frames, {int status = 200}) {
    var call = 0;
    final client = MockClient.streaming((request, bodyStream) async {
      final text = await bodyStream.bytesToString();
      requests.add(jsonDecode(text) as Map<String, dynamic>);
      final out = frames(call++);
      return http.StreamedResponse(Stream.fromIterable(out), status);
    });
    final container = ProviderContainer(overrides: [
      databaseProvider.overrideWith((ref) {
        ref.onDispose(db.close);
        return db;
      }),
      tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
      sseAgentClientProvider.overrideWith((ref) => SseAgentClient(ref, httpClient: client)),
    ]);
    addTearDown(container.dispose);
    return container;
  }

  Future<Message> assistantRow() async =>
      (await db.select(db.messages).get()).singleWhere((m) => m.role == 'assistant');

  test('a conversation nobody touched sends neither field', () async {
    final container = containerAnswering((_) => [_frame('token', {'text': 'Hi'}), _frame('done', {})]);
    await container.read(chatRepositoryProvider).sendChatMessage(conversationId: 'conv-1', userContent: 'hello');

    expect(requests, hasLength(1));
    expect(requests.single.containsKey('plan_mode'), isFalse);
    expect(requests.single.containsKey('success_criteria'), isFalse);
  });

  test('the chosen mode and definition of done reach the stream request; the verdict is stored', () async {
    await const ChatPlanChoiceStore()
        .save('conv-1', const ChatPlanChoice(mode: 'plan', criteria: ['All tests pass', 'Docs updated']));
    final container = containerAnswering((_) => [
          _frame('token', {'text': 'Done.'}),
          _frame('done', {
            'turn_id': 'turn-1',
            'plan_mode': {'requested': 'plan', 'effective': 'plan', 'reason': 'requested', 'planned': true},
            'agent_loop': {
              'stop_reason': 'completed',
              'acceptance': {
                'status': 'unverified',
                'met': ['All tests pass'],
                'unmet': <String>[],
                'unverified': ['Docs updated'],
              },
            },
          }),
        ]);

    await container.read(chatRepositoryProvider).sendChatMessage(conversationId: 'conv-1', userContent: 'ship it');

    expect(requests.single['plan_mode'], 'plan');
    expect(requests.single['success_criteria'], ['All tests pass', 'Docs updated']);
    // Another conversation is not affected.
    expect((await const ChatPlanChoiceStore().load('conv-2')).isAutomatic, isTrue);

    final meta = TurnMeta.decode((await assistantRow()).turnMetaJson);
    expect(meta.planMode!.effective, 'plan');
    expect(meta.planMode!.planned, isTrue);
    expect(meta.acceptance!.status, 'unverified');
    expect(meta.acceptance!.met, 1);
    expect(meta.acceptance!.unverified, 1);
  });

  test('a finished turn spends the definition of done and keeps the mode', () async {
    await const ChatPlanChoiceStore()
        .save('conv-1', const ChatPlanChoice(mode: 'fast', criteria: ['The build is green']));
    final container = containerAnswering((_) => [_frame('token', {'text': 'ok'}), _frame('done', {})]);
    final repo = container.read(chatRepositoryProvider);

    await repo.sendChatMessage(conversationId: 'conv-1', userContent: 'one');
    expect(await const ChatPlanChoiceStore().load('conv-1'), const ChatPlanChoice(mode: 'fast'));

    await repo.sendChatMessage(conversationId: 'conv-1', userContent: 'two');
    expect(requests[1]['plan_mode'], 'fast', reason: 'the mode stays for the conversation');
    expect(requests[1].containsKey('success_criteria'), isFalse, reason: 'the task it described is over');
  });

  test('a live sheet sees the criteria leave when the turn finishes', () async {
    await const ChatPlanChoiceStore().save('conv-1', const ChatPlanChoice(criteria: ['x']));
    final container = containerAnswering((_) => [_frame('done', {})]);
    container.listen(chatPlanChoiceProvider('conv-1'), (_, _) {});
    await pumpEventQueue();
    expect(container.read(chatPlanChoiceProvider('conv-1')).criteria, ['x']);

    await container.read(chatRepositoryProvider).sendChatMessage(conversationId: 'conv-1', userContent: 'go');
    await pumpEventQueue();
    expect(container.read(chatPlanChoiceProvider('conv-1')).criteria, isEmpty);
  });

  test('a plan held for approval keeps the definition of done for the approval resend', () async {
    await const ChatPlanChoiceStore()
        .save('conv-1', const ChatPlanChoice(mode: 'review', criteria: ['Migration applied']));
    final container = containerAnswering((_) => [
          _frame('token', {'text': 'Here is the plan.'}),
          _frame('done', {
            'turn_id': 'turn-1',
            'pending_tool_calls': [
              {'call_id': 's1', 'tool': 'run_command', 'arguments': {'command': 'migrate'}, 'approval_id': 'apr.1'},
            ],
            'plan_mode': {
              'requested': 'review', 'effective': 'review', 'reason': 'requested', 'planned': true,
              'awaiting_approval': true,
            },
          }),
        ]);

    await container.read(chatRepositoryProvider).sendChatMessage(conversationId: 'conv-1', userContent: 'migrate');

    expect(requests.single['plan_mode'], 'review');
    expect((await const ChatPlanChoiceStore().load('conv-1')).criteria, ['Migration applied']);
  });

  test('a turn that failed keeps the definition of done, so Retry sends it again', () async {
    await const ChatPlanChoiceStore().save('conv-1', const ChatPlanChoice(criteria: ['It works']));
    final container = containerAnswering((_) => const [], status: 503);

    await container.read(chatRepositoryProvider).sendChatMessage(conversationId: 'conv-1', userContent: 'go');

    expect(requests.single['success_criteria'], ['It works']);
    expect((await const ChatPlanChoiceStore().load('conv-1')).criteria, ['It works']);
  });

  test('deleting a conversation removes its plan choice from this device', () async {
    await const ChatPlanChoiceStore().save('conv-1', const ChatPlanChoice(mode: 'review'));
    await const ChatPlanChoiceStore().save('conv-2', const ChatPlanChoice(mode: 'fast'));
    final container = containerAnswering((_) => const []);
    // `RemoteDeletes` would call the server; the local effect is what is checked.
    try {
      await container.read(chatRepositoryProvider).clearConversation('conv-1');
    } catch (_) {}
    expect((await const ChatPlanChoiceStore().load('conv-1')).isAutomatic, isTrue);
    expect((await const ChatPlanChoiceStore().load('conv-2')).mode, 'fast');
  });
}
