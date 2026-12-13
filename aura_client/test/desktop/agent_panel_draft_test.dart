// IDE-7: the IDE chat panel owned its composer's controller, so closing, toggling or resizing the
// panel (each of which disposes it) threw away a prompt that had not been sent. The text now lives
// in agentDraftProvider, per conversation.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/agent/agent_draft.dart';
import 'package:aura_client/desktop/agent/agent_panel.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_composer.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

const _agents = [
  AgentInfo(id: 'orchestrator', description: '', version: '1'),
  AgentInfo(id: 'engineer', description: '', version: '1', requiredCapabilities: {'engineer_agent'}),
];

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late IdeEventBus bus;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    bus = IdeEventBus();
  });

  tearDown(() async {
    await bus.close();
    await db.close();
  });

  Finder composerField() =>
      find.descendant(of: find.byType(ChatComposer), matching: find.byType(TextField)).first;

  String composerText(WidgetTester tester) => tester.widget<TextField>(composerField()).controller!.text;

  /// Pumps the panel behind a toggle, the way the shell shows and hides the secondary sidebar.
  Future<(ProviderContainer, ValueNotifier<bool>)> pumpPanel(WidgetTester tester) async {
    final showPanel = ValueNotifier(true);
    addTearDown(showPanel.dispose);
    final container = ProviderContainer(
      overrides: [
        databaseProvider.overrideWithValue(db),
        ideEventBusProvider.overrideWithValue(bus),
        workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
        hostdStatusProvider.overrideWith(
          (ref) => Stream.value(HostdStatusSnapshot(reachable: true, authenticated: true)),
        ),
        agentsProvider.overrideWith((ref) async => _agents),
      ],
    );
    addTearDown(container.dispose);

    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: container,
        child: MaterialApp(
          theme: AuraThemeV2.engineerDark,
          home: Scaffold(
            body: ValueListenableBuilder<bool>(
              valueListenable: showPanel,
              builder: (_, show, _) => show ? const AgentPanel() : const SizedBox.shrink(),
            ),
          ),
        ),
      ),
    );
    await tester.pump();
    await tester.pump();
    return (container, showPanel);
  }

  Future<void> setPanel(WidgetTester tester, ValueNotifier<bool> showPanel, bool show) async {
    showPanel.value = show;
    await tester.pump();
    await tester.pump();
  }

  /// Unmount inside the test so Drift's stream-close timer fires before the binding checks for
  /// pending timers.
  Future<void> unmount(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump(const Duration(milliseconds: 1));
    await tester.pump(const Duration(milliseconds: 1));
  }

  testWidgets('an unsent prompt survives closing and reopening the panel', (tester) async {
    final (container, showPanel) = await pumpPanel(tester);
    final conversationId = container.read(activeConversationIdProvider);

    await tester.enterText(composerField(), 'refactor the parser');
    await tester.pump();
    expect(container.read(agentDraftProvider(conversationId)), 'refactor the parser');

    await setPanel(tester, showPanel, false);
    expect(find.byType(ChatComposer), findsNothing);
    expect(container.read(agentDraftProvider(conversationId)), 'refactor the parser');

    await setPanel(tester, showPanel, true);
    expect(composerText(tester), 'refactor the parser');
    await unmount(tester);
  });

  testWidgets('each conversation keeps its own draft', (tester) async {
    final (container, _) = await pumpPanel(tester);
    final first = container.read(activeConversationIdProvider);

    await tester.enterText(composerField(), 'draft for the first chat');
    await tester.pump();

    container.read(activeConversationIdProvider.notifier).setSession('second_chat');
    await tester.pump();
    await tester.pump();
    expect(composerText(tester), isEmpty);

    await tester.enterText(composerField(), 'second');
    await tester.pump();
    expect(container.read(agentDraftProvider('second_chat')), 'second');
    expect(container.read(agentDraftProvider(first)), 'draft for the first chat');

    container.read(activeConversationIdProvider.notifier).setSession(first);
    await tester.pump();
    await tester.pump();
    expect(composerText(tester), 'draft for the first chat');
    await unmount(tester);
  });

  testWidgets('clearing the field clears the stored draft', (tester) async {
    final (container, _) = await pumpPanel(tester);
    final conversationId = container.read(activeConversationIdProvider);

    await tester.enterText(composerField(), 'not this one');
    await tester.pump();
    await tester.enterText(composerField(), '');
    await tester.pump();
    expect(container.read(agentDraftProvider(conversationId)), isEmpty);
    await unmount(tester);
  });
}
