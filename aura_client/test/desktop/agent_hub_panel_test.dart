/// The Agent panel (2026-12-13): one place on the left for the agent, with three tabs. Chats lists
/// the conversations and opens one in the chat panel; Tasks lists the server's tasks, the runs and
/// the background work by what waits, what runs and what finished, then the daemon's task
/// branches; Approvals lists what waits for the person, on this computer and in chats.
///
/// Pumped inside the real IDE, so a tap is checked by where it lands.
library;

import 'package:aura_client/core/hostd/hostd_control_client_io.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/desktop/agent/agent_hub_panel.dart';
import 'package:aura_client/desktop/agent/agent_panel.dart';
import 'package:aura_client/desktop/shell/desktop_breakpoint.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/approvals/data/held_approvals.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/background_subtasks_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/features/engineering/data/run_history_repository.dart';
import 'package:aura_client/features/engineering/presentation/agent_activity_center_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'ide_app_harness.dart';

/// The daemon: records answers to approvals, and lists one task branch.
class _Control extends Fake implements HostdControlClient {
  final responses = <(String, bool)>[];

  @override
  Future<void> respondToApproval(String id, bool approved) async => responses.add((id, approved));

  @override
  Future<List<Map<String, dynamic>>> tasksList() async => [
        {'task_key': 'b1', 'branch': 'aura/branch-1', 'worktree_path': '/tmp/worktrees/b1', 'parent_root': '/tmp/p'},
      ];

  /// The parent project's branch, which a task branch's diff stat is compared against.
  @override
  Future<Map<String, dynamic>> gitStatus({required String root}) async => {
        'branch': 'main',
        'upstream': null,
        'ahead': 0,
        'behind': 0,
        'files': <Map<String, dynamic>>[],
      };

  @override
  Future<Map<String, dynamic>> gitTaskDiffStat({required String taskKey, required String base}) async =>
      {'stat': '1 file changed'};
}

PendingApprovalSnapshot _approval(String id) => PendingApprovalSnapshot(
      id: id,
      kind: PendingApprovalKind.command,
      command: 'flutter pub get',
      cwd: '/tmp/ws-1',
      root: '/tmp/ws-1',
      requestedAt: DateTime(2026, 12, 13),
    );

const _held = HeldApprovalGroup(
  conversationId: 'c1',
  title: 'Release notes',
  calls: ['send_email'],
  onThisDevice: false,
  expiresAt: null,
);

AgentTask _task(String id, String status, {int minute = 0}) => AgentTask(
      id: id,
      goal: 'goal $id',
      persona: 'engineer',
      status: status,
      createdAt: DateTime.utc(2026, 12, 13, 9, minute),
    );

BackgroundSubtask _sub(String id, String status) => BackgroundSubtask(
      id: id,
      agent: 'analyst',
      status: status,
      subtask: 'sub $id',
      createdAt: DateTime.utc(2026, 12, 13, 8),
    );

/// The server's three lists, so the Tasks tab reads no network.
List<Override> _lists({
  List<AgentTask> tasks = const [],
  List<BackgroundSubtask> subtasks = const [],
}) =>
    [
      agentTasksProvider.overrideWith((ref) async => tasks),
      agentActivityRunsProvider.overrideWith(
        (ref) async => const RunSearchResult(query: '', totalMatches: 0, runs: [], goalTextSearchable: false),
      ),
      backgroundSubtasksProvider.overrideWith((ref) async => BackgroundSubtasks(tasks: subtasks)),
    ];

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final app = IdeAppHarness()..register();
  final l10n = lookupAppLocalizations(const Locale('en'));

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    SharedPreferences.setMockInitialValues({});
  });

  Finder tab(IdeAgentTab t) => find.byKey(ValueKey('ide-agent-tab-${t.name}'));

  /// A tap that lands on something else (a scrim, a floating panel) is a failure, not a warning.
  Future<void> tap(WidgetTester tester, Finder finder) async {
    WidgetController.hitTestWarningShouldBeFatal = true;
    try {
      await tester.tap(finder);
    } finally {
      WidgetController.hitTestWarningShouldBeFatal = false;
    }
    await settle(tester);
  }

  LayoutState layout(ProviderContainer container) => container.read(layoutNotifierProvider);

  testWidgets('the rail opens the Agent panel on Chats, and each tab is one click away', (tester) async {
    await app.withApp(
      tester,
      TargetPlatform.windows,
      overrides: [
        ..._lists(),
        engineerSessionsProvider.overrideWithValue(const AsyncData([])),
      ],
      (router, container) async {
        await tap(tester, find.byTooltip(l10n.ideActivityAgent));
        expect(find.byType(AgentHubPanel), findsOneWidget);
        expect(layout(container).primarySidebarPanel, PrimarySidebarPanel.agent);
        expect(layout(container).agentTab, IdeAgentTab.chats);
        expect(find.byKey(const ValueKey('ide-agent-chats-empty')), findsOneWidget);

        await tap(tester, tab(IdeAgentTab.tasks));
        expect(layout(container).agentTab, IdeAgentTab.tasks);
        expect(find.byKey(const ValueKey('ide-agent-tasks-empty')), findsOneWidget);
        // The daemon's task branches, once "Agent tasks" in Source Control.
        expect(find.text(l10n.ideAgentTaskBranches), findsOneWidget);
        expect(find.text('aura/branch-1'), findsOneWidget);

        await tap(tester, tab(IdeAgentTab.approvals));
        expect(layout(container).agentTab, IdeAgentTab.approvals);
        expect(find.byKey(const ValueKey('ide-agent-approvals-empty')), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
      control: _Control(),
    );
  });

  testWidgets('Chats lists the conversations and opens one in the chat panel', (tester) async {
    final at = DateTime.now();
    await app.withApp(
      tester,
      TargetPlatform.windows,
      overrides: [
        ..._lists(),
        engineerSessionsProvider.overrideWithValue(AsyncData([
          EngineerSession(id: 's1', title: 'Fix the login bug', status: EngineerSessionStatus.done, updatedAt: at),
          EngineerSession(id: 's2', title: 'Write docs', status: EngineerSessionStatus.done, updatedAt: at),
        ])),
      ],
      (router, container) async {
        container.read(layoutNotifierProvider.notifier).showAgentPanel(IdeAgentTab.chats);
        await settle(tester);
        expect(find.text('Fix the login bug'), findsOneWidget);
        expect(find.text('Write docs'), findsOneWidget);

        await tester.enterText(find.byKey(const ValueKey('ide-agent-chats-search')), 'login');
        await settle(tester);
        expect(find.text('Write docs'), findsNothing);

        await tap(tester, find.byKey(const ValueKey('ide-agent-chat-s1')));
        expect(layout(container).showSecondarySidebar, isTrue);
        expect(find.byType(AgentPanel), findsOneWidget);
      },
    );
  });

  testWidgets('Tasks groups what waits, what runs and what finished', (tester) async {
    await app.withApp(
      tester,
      TargetPlatform.windows,
      size: const Size(1400, 1400),
      control: _Control(),
      overrides: [
        ..._lists(
          tasks: [_task('t1', 'awaiting_approval', minute: 3)],
          subtasks: [_sub('s1', 'running'), _sub('s2', 'succeeded')],
        ),
        engineerSessionsProvider.overrideWithValue(const AsyncData([])),
      ],
      (router, container) async {
        container.read(layoutNotifierProvider.notifier).showTasksPanel();
        await settle(tester);

        final groups = [
          find.byKey(const Key('ide-agent-tasks-group-needsYou')),
          find.byKey(const Key('ide-agent-tasks-group-working')),
          find.byKey(const Key('ide-agent-tasks-group-done')),
        ];
        for (final group in groups) {
          expect(group, findsOneWidget);
        }
        final tops = [for (final group in groups) tester.getTopLeft(group).dy];
        expect(tops, [...tops]..sort());

        expect(find.byKey(const ValueKey('ide-task-t1')), findsOneWidget);
        expect(find.byKey(const ValueKey('ide-agent-subtask-s1')), findsOneWidget);
        expect(find.byKey(const ValueKey('ide-agent-subtask-s2')), findsOneWidget);
        expect(tester.getTopLeft(find.byKey(const ValueKey('ide-task-t1'))).dy, lessThan(tops[1]));
        expect(find.byKey(const ValueKey('ide-tasks-new')), findsOneWidget);

        // The task that waits is on the Agent item's badge.
        expect(
          find.descendant(of: find.byTooltip(l10n.ideActivityAgent), matching: find.text('1')),
          findsOneWidget,
        );
      },
    );
  });

  testWidgets('Approvals answers the daemon, and opens the chat that holds a call', (tester) async {
    final control = _Control();
    await app.withApp(
      tester,
      TargetPlatform.windows,
      control: control,
      approvals: [_approval('a0')],
      held: const [_held],
      overrides: [
        ..._lists(),
        engineerSessionsProvider.overrideWithValue(const AsyncData([])),
      ],
      (router, container) async {
        container.read(layoutNotifierProvider.notifier).showAgentPanel(IdeAgentTab.approvals);
        await settle(tester);

        // The tab keeps its name and says beside it how many wait; a screen reader hears both.
        expect(find.descendant(of: tab(IdeAgentTab.approvals), matching: find.text(l10n.ideAgentTabApprovals)), findsOneWidget);
        expect(find.descendant(of: tab(IdeAgentTab.approvals), matching: find.text('2')), findsOneWidget);
        expect(find.bySemanticsLabel(l10n.ideAgentTabApprovalsCount(2)), findsOneWidget);
        expect(find.byKey(const ValueKey('ide-agent-approvals-host')), findsOneWidget);
        expect(find.byKey(const ValueKey('ide-agent-approvals-chats')), findsOneWidget);
        expect(find.text('flutter pub get'), findsOneWidget);
        expect(find.text('Release notes'), findsOneWidget);

        await tap(tester, find.byKey(const ValueKey('host-approval-approve-a0')));
        expect(control.responses, [('a0', true)]);
        expect(find.byKey(const ValueKey('host-approval-a0')), findsNothing);

        // A held call is approved on its card in the chat, not here.
        await tap(
          tester,
          find.descendant(
            of: find.byKey(const ValueKey('ide-held-approval-c1-server')),
            matching: find.text(l10n.approvalCenterOpen),
          ),
        );
        expect(layout(container).showSecondarySidebar, isTrue);
        expect(find.byType(AgentPanel), findsOneWidget);
      },
    );
  });

  testWidgets('Approvals links to the full history', (tester) async {
    await app.withApp(
      tester,
      TargetPlatform.windows,
      overrides: [
        ..._lists(),
        engineerSessionsProvider.overrideWithValue(const AsyncData([])),
      ],
      (router, container) async {
        container.read(layoutNotifierProvider.notifier).showAgentPanel(IdeAgentTab.approvals);
        await settle(tester);

        final reportError = FlutterError.onError;
        FlutterError.onError = (_) {};
        try {
          await tap(tester, find.byKey(const ValueKey('ide-agent-approvals-history')));
        } finally {
          FlutterError.onError = reportError;
        }
        expect(location(router), '/approvals');
      },
    );
  });

  for (final locale in const [Locale('en'), Locale('ar')]) {
    // The smallest window leaves the panel at its 180 px minimum.
    for (final size in const [Size(1280, 800), Size(800, 600), kMinDesktopWindowSize]) {
      testWidgets('every tab fits ${size.width.toInt()} wide — ${locale.languageCode}', (tester) async {
        final strings = lookupAppLocalizations(locale);
        await app.withApp(
          tester,
          TargetPlatform.windows,
          size: size,
          locale: locale,
          control: _Control(),
          approvals: [for (var i = 0; i < 12; i++) _approval('a$i')],
          held: const [_held],
          overrides: [
            ..._lists(tasks: [_task('t1', 'plan_ready'), _task('t2', 'running')]),
            engineerSessionsProvider.overrideWithValue(const AsyncData([])),
          ],
          (router, container) async {
            await tap(tester, find.byTooltip(strings.ideActivityAgent));
            for (final t in IdeAgentTab.values) {
              await tap(tester, tab(t));
              expect(tester.takeException(), isNull, reason: t.name);
              expect(layout(container).agentTab, t);
            }
            // The panel mirrors in Arabic: the first tab is on the right.
            final chats = tester.getCenter(tab(IdeAgentTab.chats)).dx;
            final approvals = tester.getCenter(tab(IdeAgentTab.approvals)).dx;
            expect(locale.languageCode == 'ar' ? chats > approvals : chats < approvals, isTrue);
            // A command stays left to right inside the Arabic panel.
            expect(Directionality.of(tester.element(find.text('flutter pub get').first)), TextDirection.ltr);
          },
        );
      });
    }
  }
}
