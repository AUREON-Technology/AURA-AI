// Chat model picker: the dialog a refusal opens, and that each button does what it says.
import 'package:aura_client/core/account/account_client.dart';
import 'package:aura_client/core/ai/chat_model_choice.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_model_chip.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _Client extends SseAgentClient {
  // ignore: use_super_parameters
  _Client(Ref ref, this.refusal)
      : _testRef = ref,
        super(ref);

  final Ref _testRef;
  final SseChatEvent refusal;

  /// For each send: whether it carried a confirmation, and what the chat's choice was.
  final List<(bool, ChatModelChoice?)> sends = [];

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
    final choice = await const ChatModelChoiceStore().load(sessionId);
    sends.add((_testRef.read(chatModelConfirmationsProvider).contains(sessionId), choice));
    if (sends.length == 1) {
      yield refusal;
      return;
    }
    yield SseChatEvent.fromWire('token', {'text': 'answered'});
    yield SseChatEvent.fromWire('done', {'type': 'done'});
  }
}

SseChatEvent _refusal(String kind, Map<String, dynamic> details) => SseChatEvent.fromWire('error', {
      'type': 'error', 'error': kind, 'message': 'refused', 'retryable': false, 'details': details,
    });

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUpAll(EncryptionService.init);
  setUp(() => SharedPreferences.setMockInitialValues({'chat.model_choice.conv-1': '{"model":"hosted1"}'}));

  const hosted = CatalogModel(id: 'hosted1', model: 'gpt-oss-120b', local: false, available: true, thirdParty: true);

  Future<(ProviderContainer, _Client, AppDatabase)> open(WidgetTester tester, SseChatEvent refusal) async {
    tester.view.physicalSize = const Size(900, 1600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final db = AppDatabase.forTesting(NativeDatabase.memory());
    late _Client client;
    final container = ProviderContainer(retry: (_, _) => null, overrides: [
      databaseProvider.overrideWith((ref) {
        ref.onDispose(db.close);
        return db;
      }),
      sseAgentClientProvider.overrideWith((ref) => client = _Client(ref, refusal)),
      modelSettingsProvider.overrideWith((ref) async => const ModelSettingsView(
            settings: ModelPreferences(),
            effective: ModelPreferences(),
            routingPolicies: ['balanced'],
            models: [hosted],
          )),
    ]);
    addTearDown(container.dispose);
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const ChatModelPromptListener(child: Scaffold(body: SizedBox.shrink())),
      ),
    ));
    await tester.runAsync(() => container
        .read(chatRepositoryProvider)
        .sendChatMessage(conversationId: 'conv-1', userContent: 'summarise my notes'));
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    return (container, client, db);
  }

  final overrideAllowed = _refusal('model_override_required', {
    'provider': 'hosted1', 'ceiling': 'internal', 'data_classification': 'sensitive', 'override_allowed': true,
  });

  testWidgets('override allowed: the dialog names the model and what would be sent, and nothing is sent yet',
      (tester) async {
    final (_, client, _) = await open(tester, overrideAllowed);

    expect(find.byKey(const Key('chat-model-prompt')), findsOneWidget);
    expect(find.text('Send this chat to gpt-oss-120b?'), findsOneWidget);
    expect(find.textContaining('sensitive'), findsWidgets);
    expect(find.textContaining('Nothing has been sent yet'), findsOneWidget);
    expect(client.sends, hasLength(1), reason: 'the refusal sent nothing; the dialog sends nothing either');
  });

  testWidgets('Send anyway resends once with the confirmation, keeping the chosen model', (tester) async {
    final (container, client, db) = await open(tester, overrideAllowed);

    await tester.tap(find.byKey(const Key('chat-model-prompt-confirm')));
    await tester.pump();
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 300)));
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }

    expect(client.sends.map((s) => s.$1), [false, true]);
    expect(client.sends.last.$2, const ChatModelChoice(model: 'hosted1'));
    expect(container.read(chatModelConfirmationsProvider), isEmpty);
    final assistant = await tester.runAsync(() async =>
        (await db.select(db.messages).get()).singleWhere((m) => m.role == 'assistant'));
    expect(assistant!.content, 'answered');
  });

  testWidgets('Close sends nothing and keeps the choice', (tester) async {
    final (container, client, _) = await open(tester, overrideAllowed);

    container.read(chatModelChoiceProvider('conv-1'));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 100)));
    await tester.tap(find.byKey(const Key('chat-model-prompt-close')));
    await tester.pumpAndSettle();

    expect(client.sends, hasLength(1));
    expect(container.read(chatModelChoiceProvider('conv-1')).model, 'hosted1');
  });

  testWidgets('Use Automatic changes this conversation only, and answers it unconfirmed', (tester) async {
    SharedPreferences.setMockInitialValues({
      'chat.model_choice.conv-1': '{"model":"hosted1"}',
      'chat.model_choice.conv-2': '{"model":"hosted1"}',
    });
    final (container, client, _) = await open(tester, overrideAllowed);

    await tester.tap(find.byKey(const Key('chat-model-prompt-automatic')));
    await tester.pump();
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 300)));
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }

    expect(client.sends.last, (false, ChatModelChoice.automatic));
    expect(container.read(chatModelChoiceProvider('conv-1')).isAutomatic, isTrue);
    expect(await const ChatModelChoiceStore().load('conv-2'), const ChatModelChoice(model: 'hosted1'));
  });

  testWidgets('override not allowed by the server: it says so and offers no way past', (tester) async {
    await open(tester, _refusal('model_override_required', {
      'provider': 'hosted1', 'ceiling': 'internal', 'data_classification': 'sensitive', 'override_allowed': false,
    }));

    expect(find.text('This model cannot be used here'), findsOneWidget);
    expect(find.byKey(const Key('chat-model-prompt-confirm')), findsNothing);
    expect(find.byKey(const Key('chat-model-prompt-automatic')), findsOneWidget);
  });

  testWidgets('unavailable: names the model and the reason and offers Retry or Automatic', (tester) async {
    final (_, client, _) = await open(tester, _refusal('model_unavailable', {
      'provider': 'hosted1', 'reason': 'circuit_open',
    }));

    expect(find.text('That model cannot answer right now'), findsOneWidget);
    expect(find.textContaining('circuit_open'), findsOneWidget);
    expect(find.textContaining('did not switch to another model'), findsOneWidget);
    expect(find.byKey(const Key('chat-model-prompt-retry')), findsOneWidget);
    expect(find.byKey(const Key('chat-model-prompt-confirm')), findsNothing);
    expect(client.sends, hasLength(1));
  });
}
