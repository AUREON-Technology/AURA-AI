// IDE-3: the IDE chat panel built its replies without `engineerApproval`, so a held Engineer call
// got the plain Confirm/Cancel card: no expiry, no word on where it runs, and Approve live while
// the computer could not take it. It now gets the card the phone's Engineer session shows.
import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/agent/agent_panel.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/message_bubble.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

const _agents = [
  AgentInfo(id: 'orchestrator', description: '', version: '1'),
  AgentInfo(id: 'engineer', description: '', version: '1', requiredCapabilities: {'engineer_agent'}),
];

const _folder = '/home/dev/app';

const _held = PendingToolCall(
  callId: 'c1',
  tool: 'run_command',
  arguments: {'command': 'npm test'},
  turnId: 'turn-1',
  approvalId: 'apr.ide.3',
);

class _Seeded extends PendingConfirmation {
  @override
  List<PendingToolCall> build() => const [_held];
}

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

  /// Pumps the panel on a conversation whose last reply holds [_held], with the computer as
  /// [computer] reports it.
  Future<void> pumpPanel(WidgetTester tester, HostFolders computer) async {
    // Tall enough that the whole reply, card included, is on screen.
    tester.view
      ..physicalSize = const Size(900, 1600)
      ..devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final container = ProviderContainer(
      overrides: [
        databaseProvider.overrideWithValue(db),
        ideEventBusProvider.overrideWithValue(bus),
        workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
        hostdStatusProvider.overrideWith(
          (ref) => Stream.value(HostdStatusSnapshot(reachable: true, authenticated: true)),
        ),
        agentsProvider.overrideWith((ref) async => _agents),
        pendingConfirmationProvider.overrideWith(_Seeded.new),
        serverApprovalExpiriesProvider.overrideWith(
          (ref) async => {_held.approvalId!: DateTime.now().add(const Duration(minutes: 40))},
        ),
        hostFoldersProvider.overrideWith((ref) async => computer),
      ],
    );
    addTearDown(container.dispose);
    final conversationId = container.read(activeConversationIdProvider);
    await tester.runAsync(() async {
      await db.into(db.messages).insert(MessagesCompanion.insert(
            id: 'u1',
            conversationId: conversationId,
            role: 'user',
            content: 'run the tests',
            createdAt: DateTime.now().subtract(const Duration(seconds: 2)),
          ));
      await db.into(db.messages).insert(MessagesCompanion.insert(
            id: 'a1',
            conversationId: conversationId,
            role: 'assistant',
            content: 'I need to run the test suite.',
            agentId: const Value('engineer'),
            createdAt: DateTime.now(),
            turnMetaJson: Value(const TurnMeta(
              turnId: 'turn-1',
              needsConfirmation: true,
              pendingToolCalls: [_held],
              workspaceRoot: _folder,
            ).encode()),
          ));
    });

    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: container,
        child: MaterialApp(
          theme: AuraThemeV2.engineerLight,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const Scaffold(body: AgentPanel()),
        ),
      ),
    );
    for (var i = 0; i < 5; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
  }

  /// Unmount inside the test so Drift's stream-close timer fires before the binding checks for
  /// pending timers.
  Future<void> unmount(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump(const Duration(milliseconds: 1));
    await tester.pump(const Duration(milliseconds: 1));
  }

  final l10n = lookupAppLocalizations(const Locale('en'));

  testWidgets('a held call gets Approve/Deny, its expiry and where it runs', (tester) async {
    await pumpPanel(
      tester,
      const HostFolders(connected: true, remoteControl: true, roots: [HostFolder(path: _folder, trusted: true)]),
    );

    final bubble = tester.widget<MessageBubble>(
      find.byWidgetPredicate((w) => w is MessageBubble && !w.isUser),
    );
    expect(bubble.engineerApproval, isTrue);

    expect(find.byKey(const Key('approval-expiry')), findsOneWidget);
    expect(find.text(l10n.engineerApprovalRunsOnComputer(_folder)), findsOneWidget);
    final approve = tester.widget<AuraButton>(find.widgetWithText(AuraButton, l10n.engineerApprove));
    expect(approve.onPressed, isNotNull);
    expect(find.widgetWithText(AuraButton, l10n.engineerDeny), findsOneWidget);
    expect(tester.takeException(), isNull);
    await unmount(tester);
  });

  testWidgets('with the computer offline, Approve is held back and the card says why', (tester) async {
    await pumpPanel(tester, const HostFolders(connected: false));

    final approve = tester.widget<AuraButton>(find.widgetWithText(AuraButton, l10n.engineerApprove));
    expect(approve.onPressed, isNull);
    expect(find.text(l10n.engineerApproveBlockedOffline), findsOneWidget);
    final deny = tester.widget<AuraButton>(find.widgetWithText(AuraButton, l10n.engineerDeny));
    expect(deny.onPressed, isNotNull);
    await unmount(tester);
  });
}
