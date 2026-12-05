/// "Agent tasks" (once the Control Center) is a section at the foot of Source Control. It lists
/// the daemon's tasks, which are not tied to the open workspace, so it has to stay visible and
/// usable in each of the three states that replace the git view: no folder open, a folder not
/// shared with the computer daemon, and a git error.
library;

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart'
    show HostdStatusSnapshot, hostdControlClientProvider, hostdStatusProvider;
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/control_center/agent_tasks_section.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/git/git_panel.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

const _root = '/tmp/ws-1';
const _taskParent = '/tmp/other-project';

class _FakeHostd extends HostdControlClient {
  /// Branch names of the tasks the daemon reports.
  List<String> branches = ['aura/task-1'];
  String? gitError;
  List<String> conflicted = const [];

  /// Modified, unstaged files.
  List<String> changed = const [];
  int commitCount = 0;
  final merged = <String>[];

  @override
  Future<List<Map<String, dynamic>>> tasksList() async => [
        for (final branch in branches)
          {
            'task_key': branch,
            'branch': branch,
            'worktree_path': '/tmp/worktrees/$branch',
            'parent_root': _taskParent,
          },
      ];

  @override
  Future<Map<String, dynamic>> gitStatus({required String root}) async {
    final error = gitError;
    if (error != null && root == _root) throw HostdControlError(409, error);
    return {
      'branch': 'main',
      'upstream': null,
      'ahead': 0,
      'behind': 0,
      'files': <Map<String, dynamic>>[
        for (final path in conflicted)
          {'path': path, 'index_status': 'U', 'worktree_status': 'U', 'staged': false},
        for (final path in changed)
          {'path': path, 'index_status': ' ', 'worktree_status': 'M', 'staged': false},
      ],
    };
  }

  @override
  Future<Map<String, dynamic>> gitBranches({required String root}) async => {'branches': <dynamic>[]};

  @override
  Future<Map<String, dynamic>> gitLog({required String root, int limit = 30, bool all = false}) async => {
        'commits': [
          for (var i = 1; i <= commitCount; i++)
            {'sha': 'abcdef0$i', 'author': 'dev', 'date': '2026-12-05', 'subject': 'commit $i'},
        ],
      };

  @override
  Future<Map<String, dynamic>> gitTaskDiffStat({required String taskKey, required String base}) async =>
      {'stat': '1 file changed'};

  @override
  Future<Map<String, dynamic>> gitMergeTask({
    required String root,
    required String taskBranch,
    bool squash = false,
  }) async {
    merged.add(taskBranch);
    return {'ok': true};
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late IdeEventBus bus;
  late _FakeHostd hostd;
  late ProviderContainer container;
  late AppLocalizations l10n;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    bus = IdeEventBus();
    hostd = _FakeHostd();
    setCurrentL10n(null);
    l10n = currentL10n;
  });

  tearDown(() async {
    container.dispose();
    await bus.close();
    await db.close();
  });

  Future<void> pumpPanel(
    WidgetTester tester, {
    bool openWorkspace = true,
    bool shared = true,
    double height = 760,
  }) async {
    container = ProviderContainer(overrides: [
      databaseProvider.overrideWithValue(db),
      ideEventBusProvider.overrideWithValue(bus),
      hostdControlClientProvider.overrideWithValue(hostd),
      hostdStatusProvider.overrideWith((ref) => Stream.value(HostdStatusSnapshot(reachable: false))),
      workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
    ]);
    if (openWorkspace) {
      final workspaces = container.read(workspaceNotifierProvider.notifier);
      await workspaces.createWorkspace(id: 'ws-1', rootPath: _root, displayName: 'ws-1');
      if (shared) await workspaces.updateHostdRoots(const [HostdRoot(path: _root, trusted: false)]);
    }

    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: container,
        child: MaterialApp(
          theme: AuraThemeV2.dark,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          // Wider than the real sidebar, as in git_panel_publish_test.dart: the git view's sync
          // row already overflows at 280 px, which is not what these tests are about.
          home: Scaffold(
            body: Align(
              alignment: Alignment.topLeft,
              child: SizedBox(width: 560, height: height, child: const GitPanel()),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  /// The section alone, as wide as the sidebar it sits in.
  Future<void> pumpSection(WidgetTester tester, {required double width}) async {
    container = ProviderContainer(overrides: [
      databaseProvider.overrideWithValue(db),
      ideEventBusProvider.overrideWithValue(bus),
      hostdControlClientProvider.overrideWithValue(hostd),
    ]);
    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: container,
        child: MaterialApp(
          theme: AuraThemeV2.dark,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: Align(
              alignment: Alignment.topLeft,
              child: SizedBox(width: width, height: 760, child: const AgentTasksSection()),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  /// The task's branch is listed and its Merge button works.
  Future<void> expectUsableTask(WidgetTester tester) async {
    expect(find.text('aura/task-1'), findsOneWidget);
    final merge = find.widgetWithText(FilledButton, l10n.controlCenterMerge);
    expect(merge, findsOneWidget);

    await tester.tap(merge);
    await tester.pumpAndSettle();
    expect(hostd.merged, ['aura/task-1']);

    await tester.tap(find.text(l10n.controlCenterKeepIt));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  }

  testWidgets('agent tasks show with no workspace open', (tester) async {
    await pumpPanel(tester, openWorkspace: false);

    expect(find.text(l10n.gitNoWorkspace), findsOneWidget);
    await expectUsableTask(tester);
  });

  testWidgets('agent tasks show when the folder is not shared', (tester) async {
    await pumpPanel(tester, shared: false);

    expect(find.text(l10n.hostRequiredNotRunning), findsOneWidget);
    await expectUsableTask(tester);
  });

  testWidgets('agent tasks show when git reports an error', (tester) async {
    hostd.gitError = 'not a git repository';
    await pumpPanel(tester);

    expect(find.text('not a git repository'), findsOneWidget);
    await expectUsableTask(tester);
  });

  testWidgets('the header counts the tasks, and collapsing hides them', (tester) async {
    hostd.branches = ['aura/task-1', 'aura/task-2'];
    await pumpPanel(tester);

    expect(find.text(l10n.controlCenterTitle), findsOneWidget);
    expect(find.descendant(of: find.byType(AgentTasksSection), matching: find.text('2')), findsOneWidget);
    expect(find.text('aura/task-1'), findsOneWidget);

    await tester.tap(find.text(l10n.controlCenterTitle));
    await tester.pumpAndSettle();
    expect(find.text('aura/task-1'), findsNothing);
    expect(find.descendant(of: find.byType(AgentTasksSection), matching: find.text('2')), findsOneWidget);

    await tester.tap(find.text(l10n.controlCenterTitle));
    await tester.pumpAndSettle();
    expect(find.text('aura/task-1'), findsOneWidget);
  });

  testWidgets('the refresh button asks the daemon again', (tester) async {
    await pumpPanel(tester);
    hostd.branches = ['aura/task-1', 'aura/task-2'];
    expect(find.text('aura/task-2'), findsNothing);

    await tester.tap(
      find.descendant(of: find.byType(AgentTasksSection), matching: find.byTooltip(l10n.commonRefresh)),
    );
    await tester.pumpAndSettle();

    expect(find.text('aura/task-2'), findsOneWidget);
  });

  testWidgets('with no tasks the section says so', (tester) async {
    hostd.branches = [];
    await pumpPanel(tester);

    expect(find.text(l10n.controlCenterEmpty), findsOneWidget);
  });

  // 280 px is the sidebar's default width and 180 px the narrowest it can be dragged to.
  for (final width in [180.0, 280.0]) {
    testWidgets('every task action can be reached at ${width.toInt()} px', (tester) async {
      await pumpSection(tester, width: width);
      expect(tester.takeException(), isNull);

      final section = tester.getRect(find.byType(AgentTasksSection));
      final actions = {
        'view diff': find.widgetWithText(TextButton, l10n.controlCenterViewDiff),
        'discard': find.widgetWithIcon(IconButton, Icons.delete_outline),
        'squash merge': find.widgetWithText(TextButton, l10n.controlCenterSquashMerge),
        'merge': find.widgetWithText(FilledButton, l10n.controlCenterMerge),
      };
      for (final MapEntry(key: name, value: action) in actions.entries) {
        expect(action.hitTestable(), findsOneWidget, reason: '$name cannot be hit');
        final rect = tester.getRect(action);
        expect(rect.left, greaterThanOrEqualTo(section.left), reason: '$name is cut off');
        expect(rect.right, lessThanOrEqualTo(section.right), reason: '$name is cut off');
      }
    });
  }

  testWidgets('a long history scrolls with the file list, above the tasks', (tester) async {
    hostd.branches = ['aura/task-1', 'aura/task-2', 'aura/task-3'];
    hostd.commitCount = 30;
    await pumpPanel(tester, height: 700);

    // The git view is short here, so History starts below its fold.
    await tester.ensureVisible(find.text(l10n.gitHistory));
    await tester.pumpAndSettle();
    await tester.tap(find.text(l10n.gitHistory));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);

    final last = find.text('commit 30');
    await tester.scrollUntilVisible(
      last,
      200,
      scrollable: find.ancestor(of: find.text(l10n.gitHistory), matching: find.byType(Scrollable)).first,
    );
    await tester.pumpAndSettle();

    expect(last.hitTestable(), findsOneWidget);
    expect(find.text('aura/task-1'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  // An open history used to sit above the files and push Stage All out of view. It now follows
  // them, so opening it leaves the changes where they were.
  testWidgets('an open history stays below the changes, and Stage All does not move', (tester) async {
    tester.view.physicalSize = const Size(1200, 1600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    hostd.branches = [];
    hostd.changed = ['a.dart', 'b.dart', 'c.dart'];
    hostd.commitCount = 30;
    await pumpPanel(tester, height: 1500);

    final stageAll = find.text(l10n.gitStageAll);
    final history = find.text(l10n.gitHistory);
    expect(stageAll.hitTestable(), findsOneWidget);
    final before = tester.getRect(stageAll);
    expect(tester.getRect(history).top, greaterThan(before.bottom));

    await tester.tap(history);
    await tester.pumpAndSettle();

    expect(find.text('commit 1'), findsOneWidget);
    expect(tester.getRect(stageAll), before);
    expect(stageAll.hitTestable(), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  // The section takes part of the panel's height. Neither half may overflow when the window is
  // short: the section scrolls its tasks, and the git view scrolls as a whole.
  testWidgets('a short panel with several tasks and a conflict does not overflow', (tester) async {
    hostd.branches = [for (var i = 1; i <= 5; i++) 'aura/task-$i'];
    hostd.conflicted = ['a.dart', 'b.dart', 'c.dart'];
    await pumpPanel(tester, height: 480);

    expect(tester.takeException(), isNull);
    expect(find.text('aura/task-1'), findsOneWidget);
    expect(find.text(l10n.gitAbortMerge), findsOneWidget);
  });
}
