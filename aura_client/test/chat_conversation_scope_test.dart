// The chat widgets work on a named conversation (phone Engineer tab, phase 1, Task 2): an
// Engineer session sends, approves and retries in itself, and leaves Copilot's open chat,
// persona, attached images and suggested actions as they were.

import 'dart:convert';

import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/workspaces/active_workspace.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/chat/data/active_agent.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/features/chat/data/chat_connection_error.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/tool_catalog_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_composer.dart';
import 'package:aura_client/features/chat/presentation/widgets/message_bubble.dart';
import 'package:aura_client/features/chat/presentation/widgets/pending_actions_card.dart';
import 'package:aura_client/features/chat/presentation/widgets/server_approvals_banner.dart';
import 'package:aura_client/features/workspaces/data/workspaces_client.dart';
import 'package:aura_client/features/workspaces/presentation/share_with_team_button.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:drift/drift.dart' hide isNotNull, isNull, Column;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';

import 'support/controlled_sse_client.dart';
import 'workspaces/workspace_fakes.dart';

final _l10n = AppLocalizationsEn();
const _limit = Duration(seconds: 5);

final _png = base64Decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==');

const _limits = VisionCapabilities(enabled: true, available: true, maxImages: 2, maxImageBytes: 1024 * 1024);

const _held = PendingToolCall(
  callId: 'step_s1',
  tool: 'write_file',
  arguments: {'path': 'main.py'},
  approvalId: 'apr.eng.1',
  turnId: 't-eng',
);

final _actions = [
  {'type': 'add_task', 'params': {'title': 'Buy milk', 'priority': 'high', 'category': 'personal'}},
];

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
        toolCatalogProvider.overrideWith((ref) async => ToolCatalog.empty),
        serverApprovalsClientProvider.overrideWithValue(_HeldOnServer()),
        serverApprovalPreviewProvider('apr.server.1').overrideWith(
          (ref) async => const [HeldCallPreview(approvalId: 'apr.server.1', tool: 'run_command', headline: 'Run: ls')],
        ),
      ],
    );
    sse = container.read(sseAgentClientProvider) as ControlledSseClient;
    // Copilot has its own chat open, as the orchestrator.
    container.read(activeConversationIdProvider.notifier).setSession('copilot');
    container.read(activeAgentIdProvider.notifier).setAgent('orchestrator');
  });

  tearDown(() async {
    await sse.closeAll();
    container.dispose();
    await db.close();
  });

  ChatViewModel vm() => container.read(chatViewModelProvider.notifier);

  void expectCopilotUntouched() {
    expect(container.read(activeConversationIdProvider), 'copilot');
    expect(container.read(activeAgentIdProvider), 'orchestrator');
  }

  Future<List<Message>> rowsOf(String conversationId) => (db.select(db.messages)
        ..where((m) => m.conversationId.equals(conversationId))
        ..orderBy([(m) => OrderingTerm(expression: m.createdAt)]))
      .get();

  /// One turn of the Engineer session: the question and the reply row.
  Future<Message> seedTurn({String content = '', TurnMeta? meta}) async {
    final at = DateTime.now().subtract(const Duration(minutes: 2));
    await db.into(db.messages).insert(MessagesCompanion.insert(
        id: 'u1', conversationId: 'eng', role: 'user', content: 'write main.py', createdAt: at));
    await db.into(db.messages).insert(MessagesCompanion.insert(
          id: 'a1',
          conversationId: 'eng',
          role: 'assistant',
          content: content,
          agentId: const Value('engineer'),
          turnId: Value(meta?.turnId),
          turnMetaJson: Value(meta?.encode()),
          createdAt: at.add(const Duration(seconds: 1)),
        ));
    return (await rowsOf('eng')).last;
  }

  Future<void> pumpUntil(WidgetTester tester, bool Function() done) async {
    for (var i = 0; i < 50 && !done(); i++) {
      await tester.pump(const Duration(milliseconds: 20));
    }
    expect(done(), isTrue);
  }

  Widget app(Widget child, {List<Override> overrides = const []}) => UncontrolledProviderScope(
        container: container,
        child: MaterialApp(
          theme: AuraThemeV2.light,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: SingleChildScrollView(child: child)),
        ),
      );

  test("a send for 'eng' as engineer changes neither the active conversation nor the persona", () async {
    final sent = vm().sendMessage('fix it', conversationId: 'eng', agentId: 'engineer');
    await sse.opened('eng');
    sse.reply('eng').token('Fixed.');
    sse.reply('eng').done();

    expect(await sent.timeout(_limit), isTrue);
    expectCopilotUntouched();
    expect(sse.requests.single.agentId, 'engineer');
    expect((await rowsOf('eng')).last.agentId, 'engineer');
    expect(await rowsOf('copilot'), isEmpty);
  });

  test('with no conversation named, a send goes to the open chat and persona, as before', () async {
    final sent = vm().sendMessage('hello');
    await sse.opened('copilot');
    sse.reply('copilot').done();

    expect(await sent.timeout(_limit), isTrue);
    expect(sse.requests.single.agentId, 'orchestrator');
  });

  testWidgets("approving a card in 'eng' resends in 'eng'", (tester) async {
    late Message reply;
    await tester.runAsync(() async {
      reply = await seedTurn(
        meta: const TurnMeta(turnId: 't-eng', needsConfirmation: true, pendingToolCalls: [_held]),
      );
    });
    container.read(pendingConfirmationProvider.notifier).addPending(const [_held]);
    await tester.pumpWidget(app(MessageBubble(message: reply, isUser: false)));
    await tester.pump();

    await tester.tap(find.text(_l10n.commonConfirm));
    await pumpUntil(tester, () => sse.requests.isNotEmpty);

    expect(sse.requests.single.sessionId, 'eng');
    expect(sse.requests.single.approvalIds, ['apr.eng.1']);
    expect(sse.requests.single.agentId, 'engineer');
    sse.reply('eng').done();
    await pumpUntil(tester, () => container.read(streamingMessageIdProvider('eng')) == null);
    expectCopilotUntouched();
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets("a card in 'eng' is not held up by a reply in the open chat", (tester) async {
    late Message reply;
    await tester.runAsync(() async {
      reply = await seedTurn(
        meta: const TurnMeta(turnId: 't-eng', needsConfirmation: true, pendingToolCalls: [_held]),
      );
    });
    container.read(pendingConfirmationProvider.notifier).addPending(const [_held]);
    container.read(streamingMessagesProvider.notifier).start('copilot', 'copilot-reply');
    await tester.pumpWidget(app(MessageBubble(message: reply, isUser: false)));
    await tester.pump();

    final confirm = tester
        .widgetList<AuraButton>(find.byType(AuraButton))
        .singleWhere((b) => b.label == _l10n.commonConfirm);
    expect(confirm.onPressed, isNotNull);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets("retry on a bubble in 'eng' resends in 'eng'", (tester) async {
    late Message reply;
    await tester.runAsync(() async {
      reply = await seedTurn(content: kChatConnectionErrorMessage);
    });
    await tester.pumpWidget(app(MessageBubble(message: reply, isUser: false)));
    await tester.pump();

    await tester.tap(find.text(_l10n.retry));
    await pumpUntil(tester, () => sse.requests.isNotEmpty);

    expect(sse.requests.single.sessionId, 'eng');
    expect(sse.requests.single.message, 'write main.py');
    expect(sse.requests.single.agentId, 'engineer');
    sse.reply('eng').done();
    await pumpUntil(tester, () => container.read(streamingMessageIdProvider('eng')) == null);
    expectCopilotUntouched();
    await tester.pumpWidget(const SizedBox());
  });

  // A call held on another device is approved by its id alone, so the screen has to say who
  // answers: without it the Engineer session's reply was asked for and labelled as Copilot.
  testWidgets("approving a server-held call sends as the screen's persona", (tester) async {
    await tester.pumpWidget(app(const ServerApprovalsBanner(conversationId: 'eng', agentId: 'engineer')));
    // Approve is offered only once the held call has been described (AP-03).
    await pumpUntil(tester, () => find.text('Run: ls').evaluate().isNotEmpty);

    await tester.tap(find.byKey(const ValueKey('server-approvals-approve')));
    await pumpUntil(tester, () => sse.requests.isNotEmpty);

    expect(sse.requests.single.sessionId, 'eng');
    expect(sse.requests.single.approvalIds, ['apr.server.1']);
    expect(sse.requests.single.agentId, 'engineer');
    sse.reply('eng').done();
    await pumpUntil(tester, () => container.read(streamingMessageIdProvider('eng')) == null);
    late List<Message> rows;
    await tester.runAsync(() async => rows = await rowsOf('eng'));
    expect(rows.single.agentId, 'engineer');
    expectCopilotUntouched();
    await tester.pumpWidget(const SizedBox());
  });

  test("an image attached in 'copilot' is not sent with a message in 'eng'", () async {
    container
        .read(pendingChatImagesProvider('copilot').notifier)
        .add(ChatImageAttachment(bytes: _png, name: 'shot.png'), _limits);

    final sent = vm().sendMessage('look at the code', conversationId: 'eng', agentId: 'engineer');
    await sse.opened('eng');
    sse.reply('eng').done();
    await sent.timeout(_limit);

    expect(sse.requests.single.images, isEmpty);
    expect(container.read(pendingChatImagesProvider('copilot')), hasLength(1));
  });

  test("sending in 'eng' keeps the suggested actions of 'copilot'", () async {
    container.read(pendingActionsProvider('copilot').notifier).setActions(_actions);

    final sent = vm().sendMessage('run the tests', conversationId: 'eng', agentId: 'engineer');
    await sse.opened('eng');
    sse.reply('eng').frame('actions', {'actions': _actions});
    sse.reply('eng').done();
    await sent.timeout(_limit);

    expect(container.read(pendingActionsProvider('copilot')), _actions);
    expect(container.read(pendingActionsProvider('eng')), _actions);

    // And rejecting the session's suggestions leaves Copilot's.
    vm().rejectPendingActions(conversationId: 'eng');
    expect(container.read(pendingActionsProvider('eng')), isEmpty);
    expect(container.read(pendingActionsProvider('copilot')), _actions);
  });

  testWidgets("the composer shows its own conversation's persona, lock and attachments", (tester) async {
    container.read(streamingMessagesProvider.notifier).start('copilot', 'copilot-reply');
    container
        .read(pendingChatImagesProvider('copilot').notifier)
        .add(ChatImageAttachment(bytes: _png, name: 'shot.png'), _limits);

    await tester.pumpWidget(app(ChatComposer(
      controller: TextEditingController(),
      isMobile: true,
      onSend: () {},
      conversationId: 'eng',
      agentId: 'engineer',
    )));
    await tester.pump();

    final field = tester.widget<TextField>(find.byType(TextField));
    expect(field.enabled, isTrue);
    expect(field.decoration!.hintText, contains(personaDisplay('engineer').$1));
    expect(find.byKey(const ValueKey('chat-stop-button')), findsNothing);
    expect(find.byType(Image), findsNothing, reason: "Copilot's attachment is not the session's");
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('suggested actions show only in their own conversation', (tester) async {
    container.read(pendingActionsProvider('copilot').notifier).setActions(_actions);
    await tester.pumpWidget(app(const PendingActionsCard(conversationId: 'eng')));
    expect(find.text(_l10n.pendingActionsTitle), findsNothing);

    await tester.pumpWidget(app(const PendingActionsCard(conversationId: 'copilot')));
    expect(find.text(_l10n.pendingActionsTitle), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Share with team shares the conversation it is given', (tester) async {
    await tester.runAsync(() async {
      Future<void> add(String id, String conversationId, String role, String text) =>
          db.into(db.messages).insert(MessagesCompanion.insert(
              id: id, conversationId: conversationId, role: role, content: text, createdAt: DateTime.now()));
      await add('c1', 'default_session', 'user', 'not this one');
      await add('e1', 'eng', 'user', 'Fix the build');
      await add('e2', 'eng', 'assistant', 'Fixed.');
    });
    // No Aura theme here: its Google Fonts would be fetched over the network inside runAsync.
    late FakeWorkspaces workspaces;
    await tester.pumpWidget(ProviderScope(
      overrides: [
        databaseProvider.overrideWith((ref) => db),
        workspacesClientProvider.overrideWith((ref) => workspaces = FakeWorkspaces(ref)),
        authProvider.overrideWith(() => FakeAuth('own')),
        activeWorkspaceProvider.overrideWith(_InTeam.new),
      ],
      child: const MaterialApp(
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: ShareWithTeamButton(conversationId: 'eng')),
      ),
    ));

    /// Lets the database answer in real time, then draws what followed.
    Future<void> settleUntil(bool Function() done) async {
      for (var i = 0; i < 50 && !done(); i++) {
        await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
        await tester.pump(const Duration(milliseconds: 20));
      }
      expect(done(), isTrue);
    }

    await tester.tap(find.byKey(const Key('share-with-team')));
    // The messages are read first; then the team is named and asked about.
    await settleUntil(() => find.byType(AuraDialog).evaluate().isNotEmpty);
    await tester.tap(find.descendant(of: find.byType(AuraDialog), matching: find.text(_l10n.shareWithTeam)).last);
    await settleUntil(() => find.byType(AuraDialog).evaluate().isEmpty);

    expect(workspaces.calls, contains('share:eng:2'));
    await tester.pumpWidget(const SizedBox());
  });
}

/// One call of the Engineer session that the server holds and this device never received.
class _HeldOnServer implements ServerApprovalsClient {
  @override
  Future<List<ServerApproval>> pending() async => const [
        ServerApproval(approvalId: 'apr.server.1', tool: 'run_command', sessionId: 'eng', turnId: 't9', expiresAt: null),
      ];
}

class _InTeam extends ActiveWorkspace {
  @override
  WorkspaceSummary? build() => team();
}
