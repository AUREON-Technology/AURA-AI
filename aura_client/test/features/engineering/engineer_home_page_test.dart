// Phone Engineer tab, phase 1, Task 6: the Engineer home lists code sessions and builds in
// progress and says what the person's computer allows. Since the simpler app layout (2026-12-13)
// it has three tabs -- Sessions, Projects and Activity -- and a New button for a session, a build
// or a task described by voice; what its overflow menu held is in those tabs or in Settings.

import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/features/chat/data/engineer_remote_folder.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/background_subtasks_repository.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/features/engineering/data/remote_sessions_repository.dart';
import 'package:aura_client/features/engineering/data/run_history_repository.dart';
import 'package:aura_client/features/engineering/presentation/agent_activity_center_page.dart';
import 'package:aura_client/features/engineering/presentation/engineer_home_page.dart';
import 'package:aura_client/features/engineering/presentation/engineer_session_page.dart';
import 'package:aura_client/features/engineering/presentation/new_session_sheet.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/native.dart';
import 'package:flutter/foundation.dart' show TargetPlatform, debugDefaultTargetPlatformOverride;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));
final AppLocalizations _ar = lookupAppLocalizations(const Locale('ar'));

const _connected = HostFolders(
  connected: true,
  remoteControl: true,
  roots: [HostFolder(path: '/home/me/api', trusted: true, isGit: true)],
);

EngineerSession _session(
  String id,
  EngineerSessionStatus status, {
  String? title,
  String? command,
  String? folder,
  bool archived = false,
}) =>
    EngineerSession(
      id: id,
      title: title ?? 'Session $id',
      status: status,
      updatedAt: DateTime.now().subtract(const Duration(minutes: 4)),
      lastCommand: command,
      workspaceRoot: folder,
      archived: archived,
    );

AgentTask _build(String id, String status) => AgentTask(
      id: id,
      goal: 'Build the $id service',
      persona: 'engineer',
      status: status,
      createdAt: DateTime.utc(2026, 12, 4, 10),
    );

class _NoneHeld implements ServerApprovalsClient {
  @override
  Future<List<ServerApproval>> pending() async => const [];
}

void main() {
  late AppDatabase db;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
  });

  tearDown(() => db.close());

  Widget app({
    List<EngineerSession> sessions = const [],
    List<AgentTask> builds = const [],
    HostFolders? folders = _connected,
    bool usable = true,
    bool servable = true,
    bool isWeb = false,
    Locale locale = const Locale('en'),
    void Function()? onTasksLoad,
    List<CloudSession> cloud = const [],
    List<RemoteSession> ide = const [],
    List<RemoteProject> projects = const [],
    // A server without the paired-computers route: the status line is the computer check alone.
    PairedComputers paired = const PairedComputers(computers: [], supported: false),
    Object? sessionsError,
    String? initialTab,
  }) {
    final router = GoRouter(
      initialLocation: '/engineer-history',
      routes: [
        GoRoute(
          path: '/engineer-history',
          builder: (_, _) => EngineerHomePage(isWeb: isWeb, initialTab: initialTab),
        ),
        for (final path in [
          '/engineer-session/:id',
          '/engineer-cloud-session/:id',
          '/engineer-remote-session/:id',
          '/engineer-tasks/new',
          '/engineer-tasks/describe',
          '/engineer-tasks',
          '/engineer-tasks/:id',
          '/engineer-agent-activity',
          '/engineer-activity',
          '/engineer-runs',
          '/engineer-workspaces',
          '/usage',
          '/github-connect',
          '/engineer-preferences',
          '/engineer-daemon',
          '/engineer-remote-control',
          '/engineer-projects',
          '/engineer-notifications',
        ])
          GoRoute(
            path: path,
            builder: (_, state) {
              // A new session arrives with what the sheet chose.
              final start = state.extra is NewSessionRequest ? state.extra! as NewSessionRequest : null;
              return Scaffold(
                appBar: AppBar(),
                body: Column(children: [
                  Text('at ${state.uri.path}'),
                  if (start != null) Text('starts with ${start.message} in ${start.workspaceRoot}'),
                ]),
              );
            },
          ),
      ],
    );
    return ProviderScope(
      retry: (_, _) => null,
      overrides: [
        databaseProvider.overrideWith((ref) => db),
        parkedOutboxCountProvider.overrideWith((ref) => Stream.value(0)),
        agentsProvider.overrideWith((ref) async =>
            [AgentInfo(id: 'engineer', description: '', version: '1', usable: usable, servable: servable)]),
        // Null stands for a computer check that could not reach the server.
        hostFoldersProvider.overrideWith((ref) async => folders ?? (throw StateError('unreachable'))),
        agentTasksProvider.overrideWith((ref) async {
          onTasksLoad?.call();
          return builds;
        }),
        serverApprovalsClientProvider.overrideWithValue(_NoneHeld()),
        engineerFolderAccountProvider.overrideWithValue(null),
        engineerSessionsProvider.overrideWithValue(
            sessionsError == null ? AsyncData(sessions) : AsyncError(sessionsError, StackTrace.empty)),
        cloudSessionsListProvider.overrideWith((ref) async => cloud),
        remoteSessionsProvider.overrideWith((ref) async => ide),
        remoteProjectsProvider.overrideWith((ref) async => projects),
        pairedComputersProvider.overrideWith((ref) async => paired),
        // The Activity tab's other lists.
        agentActivityRunsProvider.overrideWith((ref) async =>
            const RunSearchResult(query: '', totalMatches: 0, runs: [], goalTextSearchable: false)),
        backgroundSubtasksProvider.overrideWith((ref) async => BackgroundSubtasks.unavailable),
      ],
      child: MaterialApp.router(
        theme: AuraThemeV2.light,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    );
  }

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 8; i++) {
      await tester.pump(const Duration(milliseconds: 60));
    }
  }

  Future<void> pump(WidgetTester tester, Widget widget, {Size size = const Size(420, 900)}) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(widget);
    await settle(tester);
  }

  double top(WidgetTester tester, String text) => tester.getTopLeft(find.text(text)).dy;

  testWidgets('sessions are grouped Active and Earlier, each with its status in words', (tester) async {
    await pump(
      tester,
      app(sessions: [
        _session('held', EngineerSessionStatus.needsApproval, command: 'npm install zod', folder: '/home/me/api'),
        _session('run', EngineerSessionStatus.running),
        _session('ok', EngineerSessionStatus.done),
        _session('bad', EngineerSessionStatus.failed),
        _session('cut', EngineerSessionStatus.stopped),
      ]),
      size: const Size(420, 1400),
    );

    for (final word in [
      _en.engineerStatusNeedsApproval,
      _en.engineerStatusRunning,
      _en.engineerStatusDone,
      _en.engineerStatusFailed,
      _en.engineerStatusStopped,
    ]) {
      expect(find.text(word), findsOneWidget, reason: word);
    }
    expect(top(tester, _en.engineerSectionActive.toUpperCase()), lessThan(top(tester, 'Session held')));
    expect(top(tester, 'Session held'), lessThan(top(tester, 'Session run')));
    expect(top(tester, 'Session run'), lessThan(top(tester, _en.engineerSectionEarlier.toUpperCase())));
    expect(top(tester, _en.engineerSectionEarlier.toUpperCase()), lessThan(top(tester, 'Session ok')));
    expect(find.textContaining('npm install zod'), findsOneWidget);
    expect(find.text(_en.engineerOnComputer('api')), findsOneWidget);

    await tester.tap(find.text('Session held'));
    await tester.pumpAndSettle();
    expect(find.text('at /engineer-session/held'), findsOneWidget);
  });

  testWidgets('a build in progress is under Active and opens its latest task', (tester) async {
    await pump(tester, app(builds: [_build('todo', 'running'), _build('old', 'succeeded')]));

    expect(find.text(_en.engineerSectionActive.toUpperCase()), findsOneWidget);
    expect(find.text('Build the todo service'), findsOneWidget);
    // A finished build used to leave the list when it was done, and its result with it.
    expect(find.text(_en.engineerSectionEarlier.toUpperCase()), findsOneWidget);
    expect(top(tester, 'Build the old service'), greaterThan(top(tester, 'Build the todo service')));
    await tester.tap(find.text('Build the todo service'));
    await tester.pumpAndSettle();
    expect(find.text('at /engineer-tasks/todo'), findsOneWidget);
  });

  testWidgets('New offers a session, a build or a task by voice, each opening its page', (tester) async {
    await pump(tester, app());
    // The fifteen-entry menu is gone: what it held is in the tabs, the New sheet and Settings.
    expect(find.byTooltip(_en.engineerMore), findsNothing);
    expect(find.byKey(const ValueKey('engineer-menu-remote-control')), findsNothing);

    for (final (choice, path) in [
      ('build', '/engineer-tasks/new'),
      ('voice', '/engineer-tasks/describe'),
    ]) {
      await tester.tap(find.byKey(const ValueKey('engineer-new-session')));
      await tester.pumpAndSettle();
      expect(find.text(_en.codeNewSheetTitle), findsOneWidget);
      for (final name in ['session', 'build', 'voice']) {
        expect(find.byKey(ValueKey('code-new-$name')), findsOneWidget, reason: name);
      }
      await tester.tap(find.byKey(ValueKey('code-new-$choice')));
      await tester.pumpAndSettle();
      expect(find.text('at $path'), findsOneWidget, reason: choice);
      await tester.pageBack();
      await tester.pumpAndSettle();
    }
  });

  testWidgets('the New sheet closed with nothing chosen opens nothing, and New works again', (tester) async {
    await pump(tester, app());
    await tester.tap(find.byKey(const ValueKey('engineer-new-session')));
    await tester.pumpAndSettle();
    await tester.tapAt(const Offset(10, 10));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('code-new-session')), findsNothing);
    expect(find.byKey(const ValueKey('new-session-message')), findsNothing);

    await tester.tap(find.byKey(const ValueKey('engineer-new-session')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('code-new-session')), findsOneWidget);
  });

  testWidgets('Projects keeps the cloud workspaces one tap away', (tester) async {
    await pump(tester, app());
    await tester.tap(find.text(_en.engineerTabProjects));
    await settle(tester);
    await tester.tap(find.byKey(const ValueKey('engineer-cloud-workspaces')));
    await tester.pumpAndSettle();
    expect(find.text('at /engineer-workspaces'), findsOneWidget);
  });

  testWidgets('Activity lists the builds and narrows by kind', (tester) async {
    await pump(tester, app(builds: [_build('todo', 'running'), _build('done', 'succeeded')]));
    await tester.tap(find.text(_en.codeTabActivity));
    await settle(tester);

    for (final filter in ['all', 'running', 'builds', 'changes', 'background']) {
      expect(find.byKey(ValueKey('code-activity-$filter')), findsOneWidget, reason: filter);
    }
    expect(find.byKey(const Key('activity-task-todo')), findsOneWidget);
    expect(find.byKey(const Key('activity-task-done')), findsOneWidget);

    // The filters are one row that scrolls sideways on a phone, so a chip past the edge is
    // scrolled to before it is tapped.
    Future<void> pick(String filter) async {
      final chip = find.byKey(ValueKey('code-activity-$filter'));
      await tester.ensureVisible(chip);
      await tester.pumpAndSettle();
      await tester.tap(chip);
      await settle(tester);
      expect(tester.widget<ChoiceChip>(chip).selected, isTrue, reason: filter);
    }

    await pick('running');
    expect(find.byKey(const Key('activity-task-todo')), findsOneWidget);
    expect(find.byKey(const Key('activity-task-done')), findsNothing);

    // Builds are not background work.
    await pick('background');
    expect(find.byKey(const Key('activity-task-todo')), findsNothing);
    expect(find.byKey(const Key('activity-task-done')), findsNothing);

    await pick('builds');
    expect(find.byKey(const Key('activity-task-todo')), findsOneWidget);
    expect(find.byKey(const Key('activity-task-done')), findsOneWidget);
  });

  testWidgets('an address naming a tab opens it', (tester) async {
    await pump(tester, app(initialTab: 'projects'));
    expect(find.byKey(const ValueKey('engineer-cloud-workspaces')), findsOneWidget);
    expect(find.byKey(const ValueKey('engineer-search')), findsNothing);
    await tester.pumpWidget(const SizedBox());

    await pump(tester, app(initialTab: 'activity'));
    expect(find.byKey(const ValueKey('code-activity-all')), findsOneWidget);
    await tester.pumpWidget(const SizedBox());

    // A name no tab has opens Sessions.
    await pump(tester, app(initialTab: 'nonsense'));
    expect(find.byKey(const ValueKey('engineer-search')), findsOneWidget);
  });

  testWidgets('one status for the computer, in both languages', (tester) async {
    PairedComputers pc({required bool online}) =>
        PairedComputers(computers: [PairedComputer(linkId: 'L1', name: 'Office PC', online: online)]);
    for (final (locale, l10n) in [(const Locale('en'), _en), (const Locale('ar'), _ar)]) {
      for (final (folders, paired, words) in [
        (_connected, pc(online: true), l10n.engineerComputerReady),
        (const HostFolders(connected: true, remoteControl: true), pc(online: true), l10n.engineerComputerNoFolder),
        (const HostFolders(connected: true, remoteControl: false), pc(online: true), l10n.engineerComputerControlOff),
        // What was reported 2026-12-30: it said "online" and "isn't connected" together.
        (const HostFolders(connected: false), pc(online: true), l10n.engineerComputerFileAccessOff),
        (const HostFolders(connected: false), pc(online: false), l10n.engineerComputerIsOffline),
      ]) {
        await pump(tester, app(folders: folders, paired: paired, locale: locale));
        final line = find.byKey(const ValueKey('engineer-computer-line'));
        final said = tester.widgetList<Text>(find.descendant(of: line, matching: find.byType(Text))).map((t) => t.data);
        expect(said, ['Office PC', words]);
        await tester.pumpWidget(const SizedBox());
      }
    }
  });

  testWidgets('a server that cannot list computers still gives one status', (tester) async {
    await pump(tester, app(folders: const HostFolders(connected: false)));
    expect(find.text(_en.engineerComputerUnnamed), findsOneWidget);
    expect(find.text(_en.engineerComputerIsOffline), findsOneWidget);
  });

  testWidgets('when the computer check cannot reach the server, + is disabled and the list still shows',
      (tester) async {
    await pump(tester, app(folders: null, sessions: [_session('ok', EngineerSessionStatus.done)]));

    expect(find.text(_en.engineerDesktopCheckFailed), findsOneWidget);
    expect(find.text('Session ok'), findsOneWidget);
    final add = tester.widget<TextButton>(find.byKey(const ValueKey('engineer-new-session')));
    expect(add.onPressed, isNull);
  });

  testWidgets('a locked account and an unservable server show their states, with no menu and no +', (tester) async {
    for (final (usable, servable, key) in [
      (false, true, 'engineer-unavailable'),
      (true, false, 'engineer-unservable'),
    ]) {
      await pump(tester, app(usable: usable, servable: servable, sessions: [_session('ok', EngineerSessionStatus.done)]));
      expect(find.byKey(ValueKey(key)), findsOneWidget);
      expect(find.byTooltip(_en.engineerMore), findsNothing);
      expect(find.byKey(const ValueKey('engineer-new-session')), findsNothing);
      expect(find.text('Session ok'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('search filters by title; archived sessions show only on request', (tester) async {
    await pump(
      tester,
      app(sessions: [
        _session('1', EngineerSessionStatus.done, title: 'Add pagination'),
        _session('2', EngineerSessionStatus.done, title: 'Fix login'),
        _session('3', EngineerSessionStatus.done, title: 'Old pagination idea', archived: true),
      ]),
    );
    expect(find.text('Old pagination idea'), findsNothing);

    await tester.enterText(find.byKey(const ValueKey('engineer-search')), 'PAGIN');
    await tester.pumpAndSettle();
    expect(find.text('Add pagination'), findsOneWidget);
    expect(find.text('Fix login'), findsNothing);

    await tester.tap(find.text(_en.engineerShowArchived));
    await tester.pumpAndSettle();
    expect(find.text('Old pagination idea'), findsOneWidget);

    await tester.enterText(find.byKey(const ValueKey('engineer-search')), 'nothing like it');
    await tester.pumpAndSettle();
    expect(find.text(_en.engineerNoSessionsMatch), findsOneWidget);
  });

  testWidgets('no sessions and no builds: an empty state that offers a new session', (tester) async {
    await pump(tester, app());

    expect(find.text(_en.engineerNoSessionsTitle), findsOneWidget);
    await tester.tap(find.widgetWithText(AuraButton, _en.engineerNewSession));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('new-session-message')), findsOneWidget);
  });

  testWidgets('a double tap on New opens one sheet', (tester) async {
    await pump(tester, app());
    final add = find.byKey(const ValueKey('engineer-new-session'));

    await tester.tap(add);
    await tester.tap(add, warnIfMissed: false);
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('code-new-session')), findsOneWidget);
    await tester.tapAt(const Offset(10, 10));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('code-new-session')), findsNothing, reason: 'only one to close');
  });

  testWidgets('starting from the sheet opens a new session with the message and folder', (tester) async {
    await pump(tester, app());
    await tester.tap(find.byKey(const ValueKey('engineer-new-session')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('code-new-session')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-session-message')), 'Fix the login test');
    await tester.pump();
    await tester.ensureVisible(find.byKey(const ValueKey('new-session-start')));
    await tester.tap(find.byKey(const ValueKey('new-session-start')));
    await tester.pumpAndSettle();

    expect(find.textContaining('at /engineer-session/session_'), findsOneWidget);
    expect(find.text('starts with Fix the login test in /home/me/api'), findsOneWidget);
  });

  testWidgets('a wide web window opens the session beside the list', (tester) async {
    await pump(
      tester,
      app(isWeb: true, sessions: [_session('ok', EngineerSessionStatus.done)]),
      size: const Size(1280, 900),
    );
    expect(find.text(_en.engineerPaneTitle), findsOneWidget);

    await tester.tap(find.text('Session ok'));
    await settle(tester);
    expect(find.byType(EngineerSessionPage), findsOneWidget);
    expect(find.byType(EngineerHomePage), findsOneWidget);
    expect(find.text(_en.engineerPaneTitle), findsNothing);
    await tester.pumpWidget(const SizedBox());
    await settle(tester);
  });

  for (final (width, locale) in [
    (1280.0, const Locale('en')),
    (1000.0, const Locale('en')),
    (1280.0, const Locale('ar')),
  ]) {
    testWidgets('beside the list: one bar row, a close control, the list keeps its place (${width.toInt()} ${locale.languageCode})',
        (tester) async {
      await pump(
        tester,
        app(isWeb: true, locale: locale, sessions: [_session('a', EngineerSessionStatus.done), _session('b', EngineerSessionStatus.done)]),
        size: Size(width, 900),
      );
      await tester.tap(find.text('Session a'));
      await settle(tester);
      expect(find.byType(EngineerSessionPage), findsOneWidget);

      // The list's bar and the session's bar sit side by side at the top, never stacked.
      final bars = find.byType(AppBar);
      expect(bars, findsNWidgets(2));
      expect(tester.getTopLeft(bars.at(0)).dy, 0);
      expect(tester.getTopLeft(bars.at(1)).dy, 0);
      expect(tester.takeException(), isNull);

      // Closing puts the pane back to its prompt; both rows are still listed and a second open works.
      await tester.tap(find.byKey(const ValueKey('engineer-pane-close')));
      await settle(tester);
      expect(find.byType(EngineerSessionPage), findsNothing);
      final l10n = lookupAppLocalizations(locale);
      expect(find.text(l10n.engineerPaneTitle), findsOneWidget);
      expect(find.text('Session a'), findsOneWidget);
      expect(find.text('Session b'), findsOneWidget);
      await tester.tap(find.text('Session b'));
      await settle(tester);
      expect(find.byType(EngineerSessionPage), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
      await settle(tester);
    });
  }

  testWidgets('an unsent message and the open session survive a resize across the split width', (tester) async {
    await pump(tester, app(isWeb: true, sessions: [_session('a', EngineerSessionStatus.done)]), size: const Size(1280, 900));
    await tester.tap(find.text('Session a'));
    await settle(tester);
    final composer = find.descendant(of: find.byType(EngineerSessionPage), matching: find.byType(TextField));
    await tester.enterText(composer.last, 'refactor the parser');
    await settle(tester);

    // Narrower than the split: the list alone. The page is disposed, the draft is not lost.
    tester.view.physicalSize = const Size(700, 900);
    await settle(tester);
    expect(find.byType(EngineerSessionPage), findsNothing);
    tester.view.physicalSize = const Size(1280, 900);
    await settle(tester);
    expect(find.byType(EngineerSessionPage), findsOneWidget);
    final back = find.descendant(of: find.byType(EngineerSessionPage), matching: find.byType(TextField));
    expect(tester.widget<TextField>(back.last).controller?.text, 'refactor the parser');
    await tester.pumpWidget(const SizedBox());
    await settle(tester);
  });

  group('refresh without a finger', () {
    testWidgets('the web build has a refresh button that reloads the builds', (tester) async {
      var loads = 0;
      await pump(tester, app(isWeb: true, onTasksLoad: () => loads++), size: const Size(1280, 900));
      expect(loads, 1);
      expect(find.byKey(const ValueKey('aura-refresh')), findsOneWidget);
      expect(find.byTooltip(_en.refresh), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('aura-refresh')));
      await settle(tester);
      expect(loads, 2);
    });

    testWidgets('a phone keeps pull-to-refresh alone', (tester) async {
      debugDefaultTargetPlatformOverride = TargetPlatform.android;
      try {
        await pump(tester, app(isWeb: false));
        expect(find.byKey(const ValueKey('aura-refresh')), findsNothing);
      } finally {
        // Reset inside the test: the framework checks it before tear-downs run.
        debugDefaultTargetPlatformOverride = null;
      }
    });
  });

  testWidgets('Arabic lays out right to left without overflow at 320 px', (tester) async {
    await pump(
      tester,
      app(
        locale: const Locale('ar'),
        sessions: [
          _session('1', EngineerSessionStatus.needsApproval,
              title: 'ضيف ترقيم الصفحات لمسار العناصر واختبر كل الحالات',
              command: 'npm install zod --save-exact --legacy-peer-deps',
              folder: '/home/me/a-very-long-project-folder-name-indeed'),
          _session('2', EngineerSessionStatus.done),
        ],
        builds: [_build('todo', 'awaiting_approval')],
      ),
      size: const Size(320, 700),
    );

    expect(tester.takeException(), isNull);
    expect(find.text(_ar.engineerSectionActive), findsOneWidget);
    expect(Directionality.of(tester.element(find.text(_ar.engineerSectionActive))), TextDirection.rtl);
  });

  // WP-06 (UI-022, FR-005): phone spec 6.1.
  group('Engineer home, spec 6.1', () {
    final cloudRow = CloudSession(
      sessionId: 'c1',
      repo: 'acme/inventory',
      status: 'waiting_approval',
      title: 'Add pagination',
      updatedAt: DateTime.now().subtract(const Duration(minutes: 1)),
    );
    final ideRow = RemoteSession(
      sessionId: 'i1',
      linkId: 'L1',
      projectId: 'p1',
      title: 'Fix flaky login tests',
      status: RemoteSessionStatus.running,
      updatedAt: DateTime.now().subtract(const Duration(minutes: 2)),
    );
    const project = RemoteProject(
      projectId: 'p1',
      linkId: 'L1',
      name: 'Inventory API',
      desktopName: 'Work desktop',
      online: true,
      branch: 'feature/pagination',
    );

    testWidgets('a cloud session whose last turn left work undone is not called done', (tester) async {
      CloudSession row(String id, String title, Object? early, [String status = 'done']) => CloudSession.fromJson({
            'session_id': id, 'repo': 'acme/$id', 'status': status, 'title': title, 'stopped_early': early,
            'updated_at': DateTime.now().toIso8601String(),
          });
      await pump(
        tester,
        app(sessions: const [], cloud: [row('c1', 'Review it', 'withheld'), row('c2', 'Fix it', null), row('c3', 'Test it', 'allowance', 'failed'), row('c4', 'Ship it', null, 'failed')], ide: const [], projects: const []),
        size: const Size(420, 1400),
      );
      // Out of allowance is not a failure either.
      expect(find.text(_en.engineerStatusStoppedEarly), findsNWidgets(2));
      expect(find.text(_en.engineerStatusDone), findsOneWidget);
      expect(find.text(_en.engineerStatusFailed), findsOneWidget);
    });

    testWidgets('lists local, cloud and IDE sessions together, sorted by the existing rules', (tester) async {
      await pump(
        tester,
        app(
          sessions: [_session('l1', EngineerSessionStatus.done, title: 'Old local')],
          cloud: [cloudRow],
          ide: [ideRow],
          projects: [project],
        ),
        size: const Size(420, 1400),
      );

      expect(find.text('Old local'), findsOneWidget);
      expect(find.text('Add pagination'), findsOneWidget);
      expect(find.text('Fix flaky login tests'), findsOneWidget);
      // Needs approval first, then running, then the rest.
      expect(top(tester, 'Add pagination'), lessThan(top(tester, 'Fix flaky login tests')));
      expect(top(tester, 'Fix flaky login tests'), lessThan(top(tester, 'Old local')));
      // A cloud session says so and names its repository; an IDE session its project, branch and computer.
      expect(find.byKey(const ValueKey('engineer-badge-cloud')), findsOneWidget);
      expect(find.text(_en.engineerBadgeCloud), findsOneWidget);
      expect(find.text('acme/inventory'), findsOneWidget);
      expect(find.byKey(const ValueKey('engineer-badge-ide')), findsOneWidget);
      expect(find.text('Inventory API · feature/pagination · Work desktop'), findsOneWidget);
    });

    testWidgets('each kind opens its own page', (tester) async {
      for (final (title, path) in [
        ('Add pagination', '/engineer-cloud-session/c1'),
        ('Fix flaky login tests', '/engineer-remote-session/i1'),
      ]) {
        await pump(tester, app(cloud: [cloudRow], ide: [ideRow], projects: [project]), size: const Size(420, 1400));
        await tester.tap(find.text(title));
        await tester.pumpAndSettle();
        expect(find.text('at $path'), findsOneWidget, reason: title);
        await tester.pumpWidget(const SizedBox());
      }
    });

    testWidgets('a session listed twice (a chat here and a cloud row) is shown once', (tester) async {
      await pump(
        tester,
        app(sessions: [_session('c1', EngineerSessionStatus.done, title: 'Local copy')], cloud: [cloudRow]),
      );
      expect(find.text('Local copy'), findsOneWidget);
      expect(find.text('Add pagination'), findsNothing);
    });

    testWidgets('one computer: its name and its status, tappable to Remote Control', (tester) async {
      await pump(
        tester,
        app(paired: const PairedComputers(computers: [PairedComputer(linkId: 'L1', name: 'Work desktop', online: true)])),
      );
      expect(find.text('Work desktop'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('engineer-computer-line')));
      await tester.pumpAndSettle();
      expect(find.text('at /engineer-remote-control'), findsOneWidget);
    });

    testWidgets('several computers: how many are online', (tester) async {
      await pump(
        tester,
        app(paired: const PairedComputers(computers: [
          PairedComputer(linkId: 'A', name: 'Work', online: true),
          PairedComputer(linkId: 'B', name: 'Home', online: false),
          PairedComputer(linkId: 'C', name: 'Lab', online: true),
        ])),
      );
      expect(find.text(_en.engineerComputersOnline(2, 3)), findsOneWidget);
    });

    testWidgets('none paired: offers to pair, and the offer opens Remote Control', (tester) async {
      await pump(tester, app(folders: const HostFolders(connected: false), paired: const PairedComputers(computers: [])));
      expect(find.text(_en.engineerComputerNonePaired), findsOneWidget);
      expect(find.byKey(const ValueKey('engineer-computer-pair')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('engineer-computer-pair')));
      await tester.pumpAndSettle();
      expect(find.text('at /engineer-remote-control'), findsOneWidget);
    });

    testWidgets('a paired computer that takes no control says so under its name', (tester) async {
      await pump(
        tester,
        app(
          folders: const HostFolders(connected: true, remoteControl: false),
          paired: const PairedComputers(computers: [PairedComputer(linkId: 'L1', name: 'Work desktop', online: true)]),
        ),
      );
      expect(find.text('Work desktop'), findsOneWidget);
      expect(find.text(_en.engineerComputerControlOff), findsOneWidget);
    });

    testWidgets('Sessions and Projects: Projects lists the IDE projects with their computer and branch', (tester) async {
      await pump(tester, app(sessions: [_session('ok', EngineerSessionStatus.done)], projects: [project]));
      expect(find.byKey(const ValueKey('engineer-home-tabs')), findsOneWidget);
      expect(find.text('Session ok'), findsOneWidget);

      await tester.tap(find.text(_en.engineerTabProjects));
      await settle(tester);
      expect(find.text('Session ok'), findsNothing);
      expect(find.text('Inventory API'), findsOneWidget);
      expect(find.textContaining('feature/pagination'), findsOneWidget);

      await tester.tap(find.text(_en.engineerTabSessions));
      await settle(tester);
      expect(find.text('Session ok'), findsOneWidget);
    });

    testWidgets('a failed list shows Retry, and Retry reloads every list', (tester) async {
      var loads = 0;
      await pump(tester, app(sessionsError: StateError('boom'), onTasksLoad: () => loads++));
      expect(find.text(_en.retry), findsOneWidget);
      final before = loads;
      await tester.tap(find.text(_en.retry));
      await settle(tester);
      expect(loads, greaterThan(before));
    });

    testWidgets('Arabic and English fit at 320 px with every kind and the computer line', (tester) async {
      for (final locale in const [Locale('en'), Locale('ar')]) {
        await pump(
          tester,
          app(
            locale: locale,
            sessions: [_session('l1', EngineerSessionStatus.done, title: 'Old local')],
            cloud: [cloudRow],
            ide: [ideRow],
            projects: [project],
            paired: const PairedComputers(computers: [PairedComputer(linkId: 'L1', name: 'Work desktop', online: true)]),
          ),
          size: const Size(320, 1400),
        );
        expect(tester.takeException(), isNull, reason: locale.languageCode);
        await tester.pumpWidget(const SizedBox());
      }
    });
  });
}
