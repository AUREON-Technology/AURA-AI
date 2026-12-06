// Phone Engineer tab, phase 1, Task 6: the Engineer home lists code sessions and builds in
// progress, says what the person's computer allows, and keeps what the tab did one menu away.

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
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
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
  }) {
    final router = GoRouter(
      initialLocation: '/engineer-history',
      routes: [
        GoRoute(path: '/engineer-history', builder: (_, _) => EngineerHomePage(isWeb: isWeb)),
        for (final path in [
          '/engineer-session/:id',
          '/engineer-tasks/new',
          '/engineer-tasks',
          '/engineer-tasks/:id',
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
        engineerSessionsProvider.overrideWithValue(AsyncData(sessions)),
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
    expect(top(tester, _en.engineerSectionActive), lessThan(top(tester, 'Session held')));
    expect(top(tester, 'Session held'), lessThan(top(tester, 'Session run')));
    expect(top(tester, 'Session run'), lessThan(top(tester, _en.engineerSectionEarlier)));
    expect(top(tester, _en.engineerSectionEarlier), lessThan(top(tester, 'Session ok')));
    expect(find.textContaining('npm install zod'), findsOneWidget);
    expect(find.text(_en.engineerOnComputer('api')), findsOneWidget);

    await tester.tap(find.text('Session held'));
    await tester.pumpAndSettle();
    expect(find.text('at /engineer-session/held'), findsOneWidget);
  });

  testWidgets('a build in progress is under Active and opens its latest task', (tester) async {
    await pump(tester, app(builds: [_build('todo', 'running'), _build('old', 'succeeded')]));

    expect(find.text(_en.engineerSectionActive), findsOneWidget);
    expect(find.text('Build the todo service'), findsOneWidget);
    expect(find.text('Build the old service'), findsNothing, reason: 'finished builds are under Builds');
    await tester.tap(find.text('Build the todo service'));
    await tester.pumpAndSettle();
    expect(find.text('at /engineer-tasks/todo'), findsOneWidget);
  });

  testWidgets('every menu entry opens its route, Remote Control and Notifications included', (tester) async {
    const routes = {
      'remote-control': '/engineer-remote-control',
      'projects': '/engineer-projects',
      'new-build': '/engineer-tasks/new',
      'builds': '/engineer-tasks',
      'activity': '/engineer-activity',
      'run-history': '/engineer-runs',
      'workspaces': '/engineer-workspaces',
      'usage': '/usage',
      'github': '/github-connect',
      'preferences': '/engineer-preferences',
      'daemon': '/engineer-daemon',
      'notifications': '/engineer-notifications',
    };
    await pump(tester, app());
    await tester.tap(find.byTooltip(_en.engineerMore));
    await tester.pumpAndSettle();

    // In the order of the plan.
    final order = routes.keys
        .map((name) => tester.getTopLeft(find.byKey(ValueKey('engineer-menu-$name'))).dy)
        .toList();
    expect(order, [...order]..sort());
    await tester.tapAt(const Offset(5, 5));
    await tester.pumpAndSettle();

    for (final MapEntry(key: name, value: path) in routes.entries) {
      await tester.tap(find.byTooltip(_en.engineerMore));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(ValueKey('engineer-menu-$name')));
      await tester.pumpAndSettle();
      expect(find.text('at $path'), findsOneWidget, reason: name);
      await tester.pageBack();
      await tester.pumpAndSettle();
    }
  });

  testWidgets('the status line says connected, remote control off, or not connected', (tester) async {
    for (final (folders, words) in [
      (_connected, _en.engineerComputerConnected),
      (const HostFolders(connected: true, remoteControl: false), _en.engineerDesktopRemoteOff),
      (const HostFolders(connected: false), _en.engineerDesktopNotConnected),
    ]) {
      await pump(tester, app(folders: folders));
      expect(find.text(words), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('when the computer check cannot reach the server, + is disabled and the list still shows',
      (tester) async {
    await pump(tester, app(folders: null, sessions: [_session('ok', EngineerSessionStatus.done)]));

    expect(find.text(_en.engineerDesktopCheckFailed), findsOneWidget);
    expect(find.text('Session ok'), findsOneWidget);
    final add = tester.widget<IconButton>(find.byKey(const ValueKey('engineer-new-session')));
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

  testWidgets('a double tap on + opens one sheet', (tester) async {
    await pump(tester, app());
    final add = find.byKey(const ValueKey('engineer-new-session'));

    await tester.tap(add);
    await tester.tap(add, warnIfMissed: false);
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('new-session-message')), findsOneWidget);
    await tester.tapAt(const Offset(10, 10));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('new-session-message')), findsNothing, reason: 'only one to close');
  });

  testWidgets('starting from the sheet opens a new session with the message and folder', (tester) async {
    await pump(tester, app());
    await tester.tap(find.byKey(const ValueKey('engineer-new-session')));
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
}
