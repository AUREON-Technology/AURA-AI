// Chat model picker: a turn refused because of the model the person chose is not a connection
// error. `model_override_required` and `model_unavailable` leave a plain notice (no Retry card), ask
// the chat surface a question, and a confirmation covers exactly the one resend that follows.
import 'package:aura_client/core/ai/chat_model_choice.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_connection_error.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Refuses the first turn, answers the next, and records whether each carried a confirmation.
class _ScriptedClient extends SseAgentClient {
  // ignore: use_super_parameters
  _ScriptedClient(Ref ref, {required this.kind, required this.details})
      : _testRef = ref,
        super(ref);

  final Ref _testRef;

  final String kind;
  final Map<String, dynamic> details;
  final List<bool> confirmedPerCall = [];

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
    confirmedPerCall.add(_testRef.read(chatModelConfirmationsProvider).contains(sessionId));
    if (confirmedPerCall.length == 1) {
      yield SseChatEvent.fromWire('error', {
        'type': 'error', 'error': kind, 'message': 'refused', 'retryable': false, 'details': details,
      });
      return;
    }
    yield SseChatEvent.fromWire('token', {'text': 'answered'});
    yield SseChatEvent.fromWire('done', {'type': 'done'});
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUpAll(EncryptionService.init);
  setUp(() => SharedPreferences.setMockInitialValues({'chat.model_choice.conv-1': '{"model":"hosted1"}'}));

  Future<(ProviderContainer, AppDatabase, _ScriptedClient)> send(String kind, Map<String, dynamic> details) async {
    final db = AppDatabase.forTesting(NativeDatabase.memory());
    late _ScriptedClient client;
    final container = ProviderContainer(overrides: [
      databaseProvider.overrideWith((ref) {
        ref.onDispose(db.close);
        return db;
      }),
      sseAgentClientProvider.overrideWith((ref) => client = _ScriptedClient(ref, kind: kind, details: details)),
    ]);
    addTearDown(container.dispose);
    await container.read(chatRepositoryProvider).sendChatMessage(conversationId: 'conv-1', userContent: 'summarise my notes');
    return (container, db, client);
  }

  Future<Message> assistantOf(AppDatabase db) async =>
      (await db.select(db.messages).get()).singleWhere((m) => m.role == 'assistant');

  test('model_override_required: a notice row, no Retry, and a prompt that carries the server details', () async {
    final (container, db, _) = await send('model_override_required', {
      'provider': 'hosted1',
      'ceiling': 'internal',
      'data_classification': 'sensitive',
      'override_allowed': true,
    });
    final assistant = await assistantOf(db);

    expect(assistant.content, kChatModelOverrideNeededText);
    expect(isChatConnectionErrorText(assistant.content), isFalse, reason: 'no Retry card');
    expect(isChatRefusedText(assistant.content), isTrue);

    final prompt = container.read(chatModelPromptProvider);
    expect(prompt, isNotNull);
    expect(prompt!.kind, ChatModelPromptKind.overrideRequired);
    expect(prompt.conversationId, 'conv-1');
    expect(prompt.messageId, assistant.id);
    expect(prompt.provider, 'hosted1');
    expect(prompt.ceiling, 'internal');
    expect(prompt.classification, 'sensitive');
    expect(prompt.overrideAllowed, isTrue);
    expect(container.read(streamingMessageIdProvider('conv-1')), isNull,
        reason: 'released before the prompt, so answering it can resend');
  });

  test('model_unavailable: a notice row, no Retry card, and a prompt with the reason', () async {
    final (container, db, _) = await send('model_unavailable', {'provider': 'hosted1', 'reason': 'circuit_open'});
    final assistant = await assistantOf(db);

    expect(assistant.content, kChatModelUnavailableText);
    expect(isChatConnectionErrorText(assistant.content), isFalse);

    final prompt = container.read(chatModelPromptProvider)!;
    expect(prompt.kind, ChatModelPromptKind.unavailable);
    expect(prompt.reason, 'circuit_open');
    expect(prompt.overrideAllowed, isFalse);
  });

  test('a confirmed resend carries the confirmation once, and it is spent afterwards', () async {
    final (container, db, client) = await send('model_override_required', {
      'provider': 'hosted1', 'ceiling': 'internal', 'data_classification': 'sensitive', 'override_allowed': true,
    });
    final refused = await assistantOf(db);
    expect(client.confirmedPerCall, [false], reason: 'the first send is never pre-confirmed');

    final resent = await container.read(chatRepositoryProvider).retryLastFailedTurn(
          conversationId: 'conv-1',
          errorMessageId: refused.id,
          confirmModelOverride: true,
        );

    expect(resent, isTrue);
    expect(client.confirmedPerCall, [false, true]);
    expect(container.read(chatModelConfirmationsProvider), isEmpty, reason: 'one send only');
    expect((await assistantOf(db)).content, 'answered');
  });

  test('an unconfirmed retry stays unconfirmed', () async {
    final (container, db, client) = await send('model_unavailable', {'provider': 'hosted1', 'reason': 'circuit_open'});
    final refused = await assistantOf(db);

    await container
        .read(chatRepositoryProvider)
        .retryLastFailedTurn(conversationId: 'conv-1', errorMessageId: refused.id);

    expect(client.confirmedPerCall, [false, false]);
  });
}
