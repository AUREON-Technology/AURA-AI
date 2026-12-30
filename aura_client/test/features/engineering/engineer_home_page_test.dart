// The Code page: one list of sessions and planned work with a filter over it, a box at its foot
// that starts anything new (`code_box_test.dart`), and what is rare in the menu.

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
import 'package:aura_client/features/engineering/data/cloud_execution.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/features/engineering/data/code_start.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/features/engineering/data/remote_sessions_repository.dart';
import 'package:aura_client/features/engineering/presentation/engineer_home_page.dart';
import 'package:aura_client/features/engineering/presentation/engineer_session_page.dart';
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
    bool planFirst = false,
    bool cloudOpen = false,
  }) {
    final router = GoRouter(
      initialLocation: '/engineer-history',
      routes: [
        GoRoute(
          path: '/engineer-history',
          builder: (_, _) => EngineerHomePage(isWeb: isWeb, planFirst: planFirst),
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
              // A new session arrives with what the box chose.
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
        cloudExecutionProvider.overrideWithValue(CloudExecution(known: true, cloudAvailable: cloudOpen)),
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

  Future<void> menu(WidgetTester tester, String choice) async {
    await tester.tap(find.byKey(const ValueKey('code-menu')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(ValueKey('code-menu-$choice')));
    await tester.pumpAndSettle();
  }

  testWidgets('one list: what needs the person first, then running, then the rest, with where each works',
      (tester) async {
    await pump(
      tester,
      app(sessions: [
        _session('ok', EngineerSessionStatus.done),
        _session('bad', EngineerSessionStatus.failed),
        _session('cut', EngineerSessionStatus.stopped),
        _session('run', EngineerSessionStatus.running),
        _session('held', EngineerSessionStatus.needsApproval, folder: r'E:\work\api'),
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
      // "Running" and "Done" are filters too.
      expect(find.descendant(of: find.byType(AuraCard), matching: find.text(word)), findsOneWidget, reason: word);
    }
    expect(top(tester, 'Session held'), lessThan(top(tester, 'Session run')));
    expect(top(tester, 'Session run'), lessThan(top(tester, 'Session ok')));
    expect(find.text('api · ${_en.engineerComputerUnnamed}'), findsOneWidget);

    await tester.tap(find.text('Session held'));
    await tester.pumpAndSettle();
    expect(find.text('at /engineer-session/held'), findsOneWidget);
  });

  testWidgets('the filters narrow the list, count what waits, and say so when a part is empty', (tester) async {
    await pump(
      tester,
      app(
        sessions: [
          _session('held', EngineerSessionStatus.needsApproval),
          _session('asks', EngineerSessionStatus.needsAnswer),
          _session('ok', EngineerSessionStatus.done),
        ],
        builds: [_build('todo', 'awaiting_approval'), _build('old', 'succeeded')],
      ),
      size: const Size(420, 1400),
    );
    expect(find.text(_en.codeFilterNeedsYou(3)), findsOneWidget, reason: 'the approval, the question and the plan');

    Future<void> pick(CodeFilter filter) async {
      final chip = find.byKey(ValueKey('code-filter-${filter.name}'));
      await tester.ensureVisible(chip);
      await tester.tap(chip);
      await tester.pumpAndSettle();
    }

    await pick(CodeFilter.needsYou);
    expect(find.text('Session held'), findsOneWidget);
    expect(find.text('Session asks'), findsOneWidget);
    expect(find.text('Build the todo service'), findsOneWidget);
    expect(find.text('Session ok'), findsNothing);

    await pick(CodeFilter.done);
    expect(find.text('Session ok'), findsOneWidget);
    expect(find.text('Build the old service'), findsOneWidget);
    expect(find.text('Session held'), findsNothing);

    await pick(CodeFilter.running);
    expect(find.text(_en.codeNoneRunning), findsOneWidget);
  });

  testWidgets('planned work is in the same list, says where it works, and opens its page', (tester) async {
    await pump(
      tester,
      app(builds: [
        AgentTask(
          id: 'pr',
          goal: 'Add a health check',
          persona: 'engineer',
          status: 'succeeded',
          createdAt: DateTime.utc(2026, 12, 4, 10),
          delivered: const {'pr_url': 'https://github.test/acme/shop/pull/3'},
          delivery: const {'target': 'github', 'repo': 'acme/shop'},
        ),
        _build('todo', 'running'),
      ]),
    );
    expect(find.text(_en.codePullRequestReady), findsOneWidget);
    expect(find.text('shop · GitHub'), findsOneWidget);
    expect(top(tester, 'Build the todo service'), lessThan(top(tester, 'Add a health check')));

    await tester.tap(find.text('Build the todo service'));
    await tester.pumpAndSettle();
    expect(find.text('at /engineer-tasks/todo'), findsOneWidget);
  });

  testWidgets('nothing yet: one line on what Code is for, over the box', (tester) async {
    await pump(tester, app());
    expect(find.byKey(const ValueKey('code-empty')), findsOneWidget);
    expect(find.byKey(const ValueKey('code-box')), findsOneWidget);
  });

  testWidgets('the menu opens computers and GitHub, and shows the rest only to who has it', (tester) async {
    for (final (choice, path) in [('computers', '/engineer-remote-control'), ('github', '/github-connect')]) {
      await pump(tester, app());
      await menu(tester, choice);
      expect(find.text('at $path'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    }

    await pump(tester, app());
    await tester.tap(find.byKey(const ValueKey('code-menu')));
    await tester.pumpAndSettle();
    expect(find.text(_en.codeStopEverything), findsOneWidget);
    for (final absent in ['projects', 'workspaces', 'archived']) {
      expect(find.byKey(ValueKey('code-menu-$absent')), findsNothing, reason: absent);
    }
    await tester.pumpWidget(const SizedBox());

    const project = RemoteProject(projectId: 'p1', linkId: 'L1', name: 'Inventory API', desktopName: 'Work', online: true);
    for (final (choice, path) in [('projects', '/engineer-projects'), ('workspaces', '/engineer-workspaces')]) {
      await pump(tester, app(projects: const [project], cloudOpen: true));
      await menu(tester, choice);
      expect(find.text('at $path'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('a locked account and an unservable server show their states, with no menu and no box', (tester) async {
    for (final (usable, servable, key) in [
      (false, true, 'engineer-unavailable'),
      (true, false, 'engineer-unservable'),
    ]) {
      await pump(tester, app(usable: usable, servable: servable, sessions: [_session('ok', EngineerSessionStatus.done)]));
      expect(find.byKey(ValueKey(key)), findsOneWidget);
      expect(find.byKey(const ValueKey('code-menu')), findsNothing);
      expect(find.byKey(const ValueKey('code-box')), findsNothing);
      expect(find.text('Session ok'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('search finds sessions and planned work by name; archived sessions show only on request',
      (tester) async {
    await pump(
      tester,
      app(
        sessions: [
          _session('1', EngineerSessionStatus.done, title: 'Add pagination'),
          _session('2', EngineerSessionStatus.done, title: 'Fix login'),
          _session('3', EngineerSessionStatus.done, title: 'Old pagination idea', archived: true),
        ],
        builds: [_build('todo', 'succeeded')],
      ),
    );
    expect(find.text('Old pagination idea'), findsNothing);
    expect(find.byKey(const ValueKey('engineer-search')), findsNothing, reason: 'search opens from the menu');

    await menu(tester, 'search');
    await tester.enterText(find.byKey(const ValueKey('engineer-search')), 'PAGIN');
    await tester.pumpAndSettle();
    expect(find.text('Add pagination'), findsOneWidget);
    expect(find.text('Fix login'), findsNothing);
    expect(find.text('Build the todo service'), findsNothing);

    await menu(tester, 'archived');
    expect(find.text('Old pagination idea'), findsOneWidget);
    expect(find.text(_en.codeArchivedHeading.toUpperCase()), findsOneWidget);

    await tester.enterText(find.byKey(const ValueKey('engineer-search')), 'nothing like it');
    await tester.pumpAndSettle();
    expect(find.text(_en.engineerNoSessionsMatch), findsOneWidget);

    // Closing the search shows everything again.
    await tester.tap(find.byTooltip(_en.close));
    await tester.pumpAndSettle();
    expect(find.text('Fix login'), findsOneWidget);
  });

  testWidgets('what is typed in the box opens a new session with the message and the folder', (tester) async {
    await pump(tester, app());
    await tester.enterText(find.descendant(of: find.byKey(const ValueKey('code-box')), matching: find.byType(TextField)),
        'Fix the login test');
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.arrow_upward));
    await tester.pumpAndSettle();

    expect(find.textContaining('at /engineer-session/session_'), findsOneWidget);
    expect(find.text('starts with Fix the login test in /home/me/api'), findsOneWidget);
  });

  testWidgets('the old New build address opens the box with "Show me the plan first" on', (tester) async {
    await pump(tester, app(planFirst: true));
    expect(find.text(_en.codeBoxPlanHint), findsOneWidget);
  });

  testWidgets('Arabic lays out right to left without overflow at 320 px', (tester) async {
    await pump(
      tester,
      app(
        locale: const Locale('ar'),
        sessions: [
          _session('1', EngineerSessionStatus.needsApproval,
              title: 'ضيف ترقيم الصفحات لمسار العناصر واختبر كل الحالات',
              folder: '/home/me/a-very-long-project-folder-name-indeed'),
          _session('2', EngineerSessionStatus.done),
        ],
        builds: [_build('todo', 'awaiting_approval')],
      ),
      size: const Size(320, 700),
    );

    expect(tester.takeException(), isNull);
    expect(Directionality.of(tester.element(find.text(_ar.codeFilterAll))), TextDirection.rtl);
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


  // WP-06 (UI-022, FR-005): phone spec 6.1.
  group('every kind of session in one list', () {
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
      expect(find.descendant(of: find.byType(AuraCard), matching: find.text(_en.engineerStatusDone)), findsOneWidget);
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
      // A cloud session names its repository; an IDE session its project, branch and computer.
      expect(find.text('inventory · ${_en.codePlaceCloud}'), findsOneWidget);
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






    testWidgets('a failed list shows Retry, and Retry reloads every list', (tester) async {
      var loads = 0;
      await pump(tester, app(sessionsError: StateError('boom'), onTasksLoad: () => loads++));
      expect(find.text(_en.retry), findsOneWidget);
      final before = loads;
      await tester.tap(find.text(_en.retry));
      await settle(tester);
      expect(loads, greaterThan(before));
    });

    testWidgets('Arabic and English fit at 320 px with every kind of work', (tester) async {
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
