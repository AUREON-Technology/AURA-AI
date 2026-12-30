// Phone Engineer tab: joining an IDE session, and the IDE's projects.

import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/engineering/data/engineer_file_repository.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/features/engineering/data/remote_sessions_repository.dart';
import 'package:aura_client/features/engineering/presentation/engineer_file_page.dart';
import 'package:aura_client/features/engineering/presentation/engineer_projects_page.dart';
import 'package:aura_client/features/engineering/presentation/engineer_remote_session_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

class _FakeRepo implements RemoteSessionsRepository {
  RemoteSession? sessionRow = const RemoteSession(
    sessionId: 's1', linkId: 'L1', projectId: 'p1', title: 'Add pagination', status: RemoteSessionStatus.running,
  );
  List<RemoteProject>? projectRows = const [];
  List<RemoteSession> projectSessionRows = const [];
  final batches = <RemoteEvents>[];
  Object? eventsError;
  int eventCalls = 0;
  final sent = <String>[];
  int stops = 0;
  Object? commandError;

  /// Like the gateway: every event stored so far; a request gets the next 100 after its cursor, and
  /// `last_seq` is the session's NEWEST seq, not the last one in the page.
  List<RemoteEvent>? backlog;
  final afters = <int>[];

  @override
  Future<RemoteSession?> session(String id) async => sessionRow;

  @override
  Future<RemoteEvents> events(String sessionId, {int after = 0, int waitSeconds = 0}) async {
    eventCalls++;
    afters.add(after);
    if (eventsError != null) throw eventsError!;
    final all = backlog;
    if (all != null) {
      return RemoteEvents(
        events: all.where((e) => e.seq > after).take(100).toList(),
        lastSeq: all.isEmpty ? after : all.last.seq,
      );
    }
    if (batches.isNotEmpty) return batches.removeAt(0);
    return RemoteEvents(events: const [], lastSeq: after);
  }

  @override
  Future<void> sendMessage(String sessionId, String text) async {
    if (commandError != null) throw commandError!;
    sent.add(text);
  }

  @override
  Future<void> stop(String sessionId) async {
    if (commandError != null) throw commandError!;
    stops++;
  }

  @override
  Future<void> reconnect(String linkId) async {}

  @override
  Future<List<RemoteProject>?> projects() async => projectRows;

  @override
  Future<List<RemoteSession>?> sessions() async => [sessionRow!];

  @override
  Future<List<RemoteSession>> projectSessions(String linkId, String projectId) async => projectSessionRows;
}

class _Files implements EngineerFileRepository {
  EngineerFile? file = const EngineerFile(path: 'a.py', diff: '-old\n+new\n', added: 1, removed: 1);

  @override
  Future<EngineerFile> load(EngineerFileTarget target) async => file!;

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _Hosts implements HostDevicesRepository {
  final reconnected = <String>[];

  @override
  Future<void> reconnect(String linkId) async => reconnected.add(linkId);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

RemoteEvent _msg(int seq, String role, String text) =>
    RemoteEvent(seq: seq, kind: RemoteEventKind.message, role: role, text: text);

void main() {
  group('parsing', () {
    test('events, sessions and projects skip what they cannot read', () {
      expect(RemoteEvent.tryParse({'seq': 1, 'kind': 'hologram'}), isNull);
      expect(RemoteEvent.tryParse({'kind': 'message'}), isNull);
      final e = RemoteEvent.tryParse({
        'seq': 4, 'kind': 'file_change', 'file': {'path': 'a.py', 'added': 3, 'removed': 1},
      })!;
      expect((e.filePath, e.added, e.removed), ('a.py', 3, 1));
      final step = RemoteEvent.tryParse({'seq': 5, 'kind': 'step', 'step_id': 'r:s1', 'status': 'running', 'text': 'Reading'})!;
      expect((step.stepId, step.status), ('r:s1', 'running'));
      expect(RemoteEvent.tryParse({'seq': 6, 'kind': 'message', 'step_id': 'x'})!.stepId, isNull);
      expect(RemoteSession.tryParse({'session_id': ''}), isNull);
      expect(RemoteSession.tryParse({'session_id': 's', 'status': 'waiting_approval'})!.status, RemoteSessionStatus.waitingApproval);
      expect(RemoteProject.tryParse({'project_id': 'p'}), isNull);
      expect(RemoteProject.tryParse({'project_id': 'p', 'link_id': 'l', 'file_count': 9})!.fileCount, 9);
    });
  });

  test('display items: steps group between other events and update in place', () {
    const events = [
      RemoteEvent(seq: 1, kind: RemoteEventKind.step, stepId: 'a', status: 'running', text: 'A'),
      RemoteEvent(seq: 2, kind: RemoteEventKind.step, stepId: 'b', status: 'running', text: 'B'),
      RemoteEvent(seq: 3, kind: RemoteEventKind.message, role: 'assistant', text: 'Done'),
      RemoteEvent(seq: 4, kind: RemoteEventKind.step, stepId: 'a', status: 'succeeded', text: 'A'),
      RemoteEvent(seq: 5, kind: RemoteEventKind.step, text: 'An older IDE\'s line'),
    ];
    final items = remoteDisplayItems(events);
    expect(items, hasLength(3));
    final steps = items.first as List;
    expect(steps.map((s) => (s.stepId, s.status)), [('a', 'succeeded'), ('b', 'running')]);
    expect((items[2] as RemoteEvent).text, 'An older IDE\'s line');
  });

  group('joined session page', () {
    Future<_FakeRepo> pump(
      WidgetTester t, {
      _FakeRepo? repo,
      List<ServerApproval> approvals = const [],
      PairedComputers? paired,
      _Files? files,
      Widget? page,
    }) async {
      final fake = repo ?? _FakeRepo();
      final router = GoRouter(routes: [
        GoRoute(
          path: '/',
          builder: (_, _) => page ?? const EngineerRemoteSessionPage(
              sessionId: 's1', waitSeconds: 0, retryDelay: Duration(milliseconds: 20)),
        ),
        GoRoute(
          path: '/engineer-file',
          builder: (_, state) => EngineerFilePage(target: state.extra! as EngineerFileTarget),
        ),
      ]);
      await t.pumpWidget(ProviderScope(
        retry: (_, _) => null,
        overrides: [
          engineerFileRepositoryProvider.overrideWithValue(files ?? _Files()),
          remoteSessionsRepositoryProvider.overrideWithValue(fake),
          hostDevicesRepositoryProvider.overrideWithValue(_Hosts()),
          serverPendingApprovalsProvider('s1').overrideWith((ref) async => approvals),
          if (paired != null) pairedComputersProvider.overrideWith((ref) async => paired),
        ],
        child: MaterialApp.router(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      ));
      await t.pump();
      await t.pump(const Duration(milliseconds: 30));
      return fake;
    }

    testWidgets('shows the session, its status in words and the events it follows', (t) async {
      final repo = _FakeRepo()
        ..batches.add(RemoteEvents(events: [
          _msg(1, 'user', 'Add pagination'),
          const RemoteEvent(seq: 2, kind: RemoteEventKind.step, text: 'Reading server.js'),
          const RemoteEvent(seq: 3, kind: RemoteEventKind.fileChange, filePath: 'server.js', added: 9, removed: 2),
        ], lastSeq: 3));
      await pump(t, repo: repo);
      await t.pump(const Duration(milliseconds: 30));
      expect(find.text('Add pagination'), findsWidgets);
      expect(tester(t, 'remote-status'), _en.engineerRemoteStatusRunning);
      expect(find.text('Reading server.js'), findsOneWidget);
      // The file row: verb, file chip, and the counts at its end.
      expect(find.byKey(const Key('engineer-tool-added')), findsOneWidget);
      expect(find.text('+9'), findsOneWidget);
      expect(find.text('−2'), findsOneWidget);
    });

    testWidgets('a step\'s later event updates its row in place, and a run of steps is one list', (t) async {
      final repo = _FakeRepo()
        ..batches.add(RemoteEvents(events: [
          _msg(1, 'user', 'Add pagination'),
          const RemoteEvent(seq: 2, kind: RemoteEventKind.step, stepId: 'r:s1', status: 'running', text: 'Reading server.js'),
          const RemoteEvent(seq: 3, kind: RemoteEventKind.step, stepId: 'r:s2', status: 'running', text: 'Running the tests'),
          const RemoteEvent(seq: 4, kind: RemoteEventKind.step, stepId: 'r:s1', status: 'succeeded', text: 'Reading server.js'),
        ], lastSeq: 4));
      await pump(t, repo: repo);
      await t.pump(const Duration(milliseconds: 30));
      expect(find.byKey(const Key('step-log-panel')), findsOneWidget);
      expect(find.text('Reading server.js'), findsOneWidget, reason: 'one row per step');
      expect(find.text('Running the tests'), findsOneWidget);
    });

    // The server's `last_seq` is the session's newest seq and pages hold 100 events, so a cursor
    // moved to `last_seq` would skip events 101..N for good.
    testWidgets('a session with more than one page of events is read through to the end, in order', (t) async {
      final repo = _FakeRepo()
        ..backlog = [
          for (var i = 1; i <= 150; i++) RemoteEvent(seq: i, kind: RemoteEventKind.step, text: 'event $i'),
        ];
      await pump(t, repo: repo);
      await t.pump(const Duration(milliseconds: 30));
      expect(repo.afters.take(3), [0, 100, 150], reason: 'the cursor follows the last event received');
      expect(find.text('event 150'), findsOneWidget, reason: 'the newest event is in view');
    });

    testWidgets('new output stays in view while the reader is at the bottom, and not once they scroll up', (t) async {
      final repo = _FakeRepo()
        ..batches.add(RemoteEvents(events: [
          for (var i = 1; i <= 60; i++) RemoteEvent(seq: i, kind: RemoteEventKind.step, text: 'event $i'),
        ], lastSeq: 60));
      await pump(t, repo: repo);
      await t.pump(const Duration(milliseconds: 30));
      expect(find.text('event 60'), findsOneWidget, reason: 'opened at the newest output');

      repo.batches.add(const RemoteEvents(
        events: [RemoteEvent(seq: 61, kind: RemoteEventKind.step, text: 'event 61')],
        lastSeq: 61,
      ));
      await t.pump(const Duration(milliseconds: 60));
      expect(find.text('event 61'), findsOneWidget, reason: 'followed to the new event');

      await t.drag(find.byKey(const Key('remote-events')), const Offset(0, 400));
      await t.pump();
      final controller = t.widget<ListView>(find.byKey(const Key('remote-events'))).controller!;
      final offset = controller.offset;
      repo.batches.add(const RemoteEvents(
        events: [RemoteEvent(seq: 62, kind: RemoteEventKind.step, text: 'event 62')],
        lastSeq: 62,
      ));
      await t.pump(const Duration(milliseconds: 60));
      await t.pump();
      expect(controller.offset, offset, reason: 'a reader who scrolled up is not pulled back down');
    });

    testWidgets('a changed file opens the file view: its diff, then the full file where the IDE sent it', (t) async {
      final repo = _FakeRepo()
        ..batches.add(const RemoteEvents(events: [
          RemoteEvent(seq: 1, kind: RemoteEventKind.fileChange, filePath: 'a.py', added: 1, removed: 0),
        ], lastSeq: 1));
      final files = _Files()..file = const EngineerFile(path: 'a.py', diff: '-old\n+new\n', content: 'print(1)\n');
      await pump(t, repo: repo, files: files);
      await t.pump(const Duration(milliseconds: 30));
      await t.tap(find.byKey(const Key('file-1')));
      await t.pumpAndSettle();
      expect(find.byKey(const Key('engineer-file-name')), findsOneWidget);
      expect(find.text('new'), findsOneWidget, reason: 'the file view puts the sign in its own column');

      await t.tap(find.text(_en.engineerFileTabFull));
      await t.pumpAndSettle();
      expect(find.textContaining('print(1)'), findsOneWidget);
    });

    testWidgets('a file the IDE sent no content for says so in the Full file tab', (t) async {
      final repo = _FakeRepo()
        ..batches.add(const RemoteEvents(events: [
          RemoteEvent(seq: 1, kind: RemoteEventKind.fileChange, filePath: 'a.py', added: 1, removed: 0),
        ], lastSeq: 1));
      await pump(t, repo: repo);
      await t.pump(const Duration(milliseconds: 30));
      await t.tap(find.byKey(const Key('file-1')));
      await t.pumpAndSettle();
      await t.tap(find.text(_en.engineerFileTabFull));
      await t.pumpAndSettle();
      expect(find.byKey(const Key('full-none')), findsOneWidget);
    });

    testWidgets('sending posts a message command and clears the box; Stop posts a stop', (t) async {
      final repo = await pump(t);
      await t.enterText(find.byKey(const Key('remote-input')), 'use cursor paging');
      await t.pump();
      await t.tap(find.byKey(const Key('remote-send')));
      await t.pump();
      expect(repo.sent, ['use cursor paging']);
      expect(tester(t, 'remote-input'), isNull);
      await t.tap(find.byKey(const Key('remote-stop')));
      await t.pump();
      expect(repo.stops, 1);
    });

    testWidgets('a question from the file view is sent as the page opens, through the same send', (t) async {
      final repo = await pump(t, page: const EngineerRemoteSessionPage(
          sessionId: 's1', waitSeconds: 0, retryDelay: Duration(milliseconds: 20),
          initialMessage: 'About the change to a.py: why?', sendInitial: true));
      await t.pump();
      expect(repo.sent, ['About the change to a.py: why?']);
      expect(tester(t, 'remote-input'), isNull, reason: 'a sent message leaves the box');
    });

    testWidgets('a plain initial message only fills the box', (t) async {
      final repo = await pump(t, page: const EngineerRemoteSessionPage(
          sessionId: 's1', waitSeconds: 0, retryDelay: Duration(milliseconds: 20), initialMessage: 'draft'));
      await t.pump();
      expect(repo.sent, isEmpty);
      expect(t.widget<TextField>(find.byKey(const Key('remote-input'))).controller!.text, 'draft');
    });

    testWidgets('an idle link says so, keeps the text, and Reconnect asks the link to reopen', (t) async {
      final repo = _FakeRepo()..commandError = const RemoteCommandRefused(RemoteCommandRefusal.linkIdle);
      await pump(t, repo: repo);
      await t.enterText(find.byKey(const Key('remote-input')), 'hello');
      await t.pump();
      await t.tap(find.byKey(const Key('remote-send')));
      await t.pump();
      expect(find.text(_en.engineerRemoteIdle), findsOneWidget);
      expect(t.widget<TextField>(find.byKey(const Key('remote-input'))).controller!.text, 'hello');
      expect(find.byKey(const Key('remote-reconnect')), findsOneWidget);
      await t.tap(find.byKey(const Key('remote-reconnect')));
      await t.pump();
      expect(find.text(_en.engineerRemoteIdle), findsNothing);
    });

    testWidgets('an offline computer says nothing was sent and offers no Reconnect', (t) async {
      final repo = _FakeRepo()..commandError = const RemoteCommandRefused(RemoteCommandRefusal.desktopOffline);
      await pump(t, repo: repo);
      await t.enterText(find.byKey(const Key('remote-input')), 'hi');
      await t.pump();
      await t.tap(find.byKey(const Key('remote-send')));
      await t.pump();
      expect(find.text(_en.engineerRemoteOffline), findsOneWidget);
      expect(find.byKey(const Key('remote-reconnect')), findsNothing);
    });

    testWidgets("a computer whose Remote Control switch is off says so and offers no Reconnect", (t) async {
      final repo = _FakeRepo()..commandError = const RemoteCommandRefused(RemoteCommandRefusal.remoteControlOff);
      await pump(t, repo: repo);
      await t.enterText(find.byKey(const Key('remote-input')), 'hi');
      await t.pump();
      await t.tap(find.byKey(const Key('remote-send')));
      await t.pump();
      expect(find.text(_en.engineerRemoteControlOff), findsOneWidget);
      expect(t.widget<TextField>(find.byKey(const Key('remote-input'))).controller!.text, 'hi');
      expect(find.byKey(const Key('remote-reconnect')), findsNothing);
    });

    // Phone spec 6.3 (WP-06): the states an IDE session shows in words.
    testWidgets("a computer this phone isn't paired with: read-only and \"Pair to control\"", (t) async {
      await pump(t, paired: const PairedComputers(computers: [PairedComputer(linkId: 'OTHER', name: 'x', online: true)]));
      expect(find.byKey(const ValueKey('engineer-notice-notPaired')), findsOneWidget);
      expect(find.text(_en.engineerNoticePair), findsOneWidget);
      expect(t.widget<TextField>(find.byKey(const Key('remote-input'))).enabled, isFalse);
      expect(t.widget<IconButton>(find.byKey(const Key('remote-send'))).onPressed, isNull);
    });

    testWidgets('a link left idle says the computer disconnected, and Reconnect reopens it', (t) async {
      await pump(t, paired: const PairedComputers(computers: [PairedComputer(linkId: 'L1', name: 'x', online: false, idle: true)]));
      expect(find.byKey(const ValueKey('engineer-notice-remoteEnded')), findsOneWidget);
      await t.tap(find.byKey(const ValueKey('engineer-notice-action')));
      await t.pump();
    });

    testWidgets('waiting for approval that this phone cannot answer says it needs a yes at the computer', (t) async {
      final repo = _FakeRepo()
        ..sessionRow = const RemoteSession(
            sessionId: 's1', linkId: 'L1', projectId: 'p1', title: 'Add pagination', status: RemoteSessionStatus.waitingApproval);
      await pump(t, repo: repo, paired: const PairedComputers(computers: [PairedComputer(linkId: 'L1', name: 'x', online: true)]));
      expect(find.byKey(const ValueKey('engineer-notice-waitingAtComputer')), findsOneWidget);
      expect(find.text(_en.engineerNoticeWaitingAtComputer), findsOneWidget);
    });

    testWidgets('the changed-files action lists what the IDE reported and opens one in the file view', (t) async {
      final files = _Files()..file = const EngineerFile(path: 'lib/a.py', diff: '-old\n+new\n');
      final router = GoRouter(routes: [
        GoRoute(
          path: '/',
          builder: (_, _) => const EngineerRemoteSessionPage(
              sessionId: 's1', waitSeconds: 0, retryDelay: Duration(milliseconds: 20)),
        ),
        GoRoute(
          path: '/engineer-file',
          builder: (_, state) {
            final target = state.extra! as EngineerFileTarget;
            expect((target.source, target.id, target.path), (EngineerFileSource.ide, 's1', 'lib/a.py'));
            return EngineerFilePage(target: target);
          },
        ),
      ]);
      await t.pumpWidget(ProviderScope(
        retry: (_, _) => null,
        overrides: [
          engineerFileRepositoryProvider.overrideWithValue(files),
          remoteSessionsRepositoryProvider.overrideWithValue(_FakeRepo()),
          hostDevicesRepositoryProvider.overrideWithValue(_Hosts()),
          serverPendingApprovalsProvider('s1').overrideWith((ref) async => const []),
          ideChangedFilesProvider('s1').overrideWith(
            (ref) async => const ChangedFiles(files: [ChangedFile(path: 'lib/a.py', added: 3, removed: 1)]),
          ),
        ],
        child: MaterialApp.router(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      ));
      await t.pump();
      await t.pump(const Duration(milliseconds: 30));
      await t.tap(find.byKey(const Key('remote-menu')));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const Key('remote-files')));
      await t.pumpAndSettle();
      // Grouped by folder: `lib` is a row of its own and the file row shows its name.
      expect(find.byKey(const Key('changed-folder-lib')), findsOneWidget);
      expect(find.text('a.py'), findsOneWidget);
      // Once on the file row and once in the totals line above the tree.
      expect(find.text(_en.engineerChangeCounts(3, 1)), findsNWidgets(2));
      await t.tap(find.byKey(const Key('remote-file-lib/a.py')));
      await t.pumpAndSettle();
      expect(find.byKey(const Key('engineer-file-name')), findsOneWidget);
    });

    testWidgets('a session with no reported files says so in the changed-files sheet', (t) async {
      await pump(t);
      await t.tap(find.byKey(const Key('remote-menu')));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const Key('remote-files')));
      await t.pumpAndSettle();
      // `_Files` has no list route: the sheet shows the failure, never an empty guess.
      expect(find.byKey(const Key('remote-files-error')), findsOneWidget);
    });

    testWidgets('a session that is gone says so', (t) async {
      await pump(t, repo: _FakeRepo()..sessionRow = null);
      expect(find.byKey(const Key('remote-gone')), findsOneWidget);
    });

    testWidgets('a held call shows the approvals banner with the call, not a command', (t) async {
      await pump(t, approvals: const [ServerApproval(approvalId: 'a1', tool: 'run_command', sessionId: 's1', turnId: 't1', expiresAt: null)]);
      await t.pump();
      expect(find.text(_en.chatServerApprovalsTitle), findsOneWidget);
    });

    testWidgets('three failed requests in a row say the connection was lost, with a retry', (t) async {
      final repo = _FakeRepo()..eventsError = StateError('offline');
      await pump(t, repo: repo);
      await t.pump(const Duration(milliseconds: 100));
      expect(find.byKey(const Key('remote-lost')), findsOneWidget);
      expect(repo.eventCalls, 3);
      expect(find.byKey(const Key('remote-retry')), findsOneWidget);
    });

    testWidgets('leaving the page stops asking for news', (t) async {
      final repo = await pump(t);
      await t.pumpWidget(const SizedBox());
      final calls = repo.eventCalls;
      await t.pump(const Duration(milliseconds: 200));
      expect(repo.eventCalls, calls);
    });
  });

  group('projects', () {
    Future<void> pumpProjects(WidgetTester t, _FakeRepo repo, Widget home) => t.pumpWidget(ProviderScope(
          key: UniqueKey(),
          retry: (_, _) => null,
          overrides: [remoteSessionsRepositoryProvider.overrideWithValue(repo)],
          child: MaterialApp(
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            home: home,
          ),
        ));

    testWidgets('each project shows its computer, files, sessions and branch; search filters; offline said in words', (t) async {
      final repo = _FakeRepo()
        ..projectRows = const [
          RemoteProject(projectId: 'p1', linkId: 'L1', name: 'aura-ai', desktopName: 'ANAS-PC', online: true, fileCount: 1423, branch: 'main', sessionCount: 4),
          RemoteProject(projectId: 'p2', linkId: 'L2', name: 'notes', desktopName: 'LAPTOP', online: false, sessionCount: 0),
        ];
      await pumpProjects(t, repo, const EngineerProjectsPage());
      await t.pumpAndSettle();
      expect(find.text('aura-ai'), findsOneWidget);
      expect(find.text('${_en.engineerProjectFiles(1423)} · ${_en.engineerProjectSessions(4)} · main'), findsOneWidget);
      expect(find.textContaining(_en.engineerProjectOffline), findsOneWidget);
      await t.enterText(find.byKey(const Key('projects-search')), 'note');
      await t.pump();
      expect(find.text('aura-ai'), findsNothing);
      expect(find.text('notes'), findsOneWidget);
    });

    testWidgets('no projects, and an older server, are said differently', (t) async {
      await pumpProjects(t, _FakeRepo(), const EngineerProjectsPage());
      await t.pumpAndSettle();
      expect(find.byKey(const Key('projects-none')), findsOneWidget);
      await pumpProjects(t, _FakeRepo()..projectRows = null, const EngineerProjectsPage());
      await t.pumpAndSettle();
      expect(find.byKey(const Key('projects-old-server')), findsOneWidget);
      expect(find.byKey(const Key('projects-none')), findsNothing);
    });

    testWidgets('a search that matches nothing says so in its own words, not "No sessions match"', (t) async {
      final repo = _FakeRepo()
        ..projectRows = const [RemoteProject(projectId: 'p1', linkId: 'L1', name: 'aura-ai', desktopName: 'PC', online: true)];
      await pumpProjects(t, repo, const EngineerProjectsPage());
      await t.pumpAndSettle();
      final field = t.widget<TextField>(find.byKey(const Key('projects-search')));
      expect(field.decoration?.hintText, _en.codeSearchProjects);
      await t.enterText(find.byKey(const Key('projects-search')), 'zzz');
      await t.pump();
      expect(find.byKey(const Key('projects-no-match')), findsOneWidget);
      expect(find.text(_en.codeNoProjectsMatch), findsOneWidget);
      expect(find.text(_en.engineerNoSessionsMatch), findsNothing);
      expect(find.byKey(const Key('projects-none')), findsNothing);
    });

    testWidgets('a project card has a folder tile, its name in titleMedium and when it was last updated', (t) async {
      final repo = _FakeRepo()
        ..projectRows = [
          RemoteProject(
            projectId: 'p1', linkId: 'L1', name: 'aura-ai', desktopName: 'PC', online: true, sessionCount: 2,
            lastActivity: DateTime.now().subtract(const Duration(minutes: 5)),
          ),
        ];
      await pumpProjects(t, repo, const EngineerProjectsPage());
      await t.pumpAndSettle();
      expect(
        find.descendant(of: find.byKey(const Key('project-tile-p1')), matching: find.byIcon(Icons.folder_outlined)),
        findsOneWidget,
      );
      final name = t.widget<Text>(find.text('aura-ai'));
      expect(name.style?.fontSize, Theme.of(t.element(find.text('aura-ai'))).textTheme.titleMedium?.fontSize);
      expect(t.widget<Text>(find.byKey(const Key('facts-p1'))).data, endsWith(_en.codeProjectUpdated(_en.engineerMinutesAgo(5))));
      expect(find.textContaining('New project'), findsNothing, reason: 'read only: the IDE owns its projects');
    });

    testWidgets('Updated reads just now, minutes, yesterday or a date', (t) async {
      await pumpProjects(t, _FakeRepo(), const EngineerProjectsPage());
      await t.pumpAndSettle();
      final context = t.element(find.byType(EngineerProjectsPage));
      final now = DateTime(2026, 12, 13, 15);
      expect(projectUpdated(context, now.subtract(const Duration(seconds: 20)), now: now), _en.codeProjectUpdatedJustNow);
      expect(projectUpdated(context, DateTime(2026, 12, 12, 9), now: now), _en.codeProjectUpdatedYesterday);
      expect(projectUpdated(context, DateTime(2026, 11, 16, 9), now: now), _en.codeProjectUpdated('Nov 16'));
    });

    testWidgets('renders in Arabic at 320 px with a long name and every fact', (t) async {
      t.view
        ..physicalSize = const Size(320, 800)
        ..devicePixelRatio = 1;
      addTearDown(t.view.reset);
      final repo = _FakeRepo()
        ..projectRows = [
          RemoteProject(
            projectId: 'p1', linkId: 'L1', name: 'a-project-with-a-rather-long-name-indeed', desktopName: 'ANAS-PC',
            online: false, fileCount: 1423, branch: 'feature/long-branch-name', sessionCount: 12,
            lastActivity: DateTime(2026, 11, 16, 9),
          ),
        ];
      await t.pumpWidget(ProviderScope(
        retry: (_, _) => null,
        overrides: [remoteSessionsRepositoryProvider.overrideWithValue(repo)],
        child: MaterialApp(
          locale: const Locale('ar'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const EngineerProjectsPage(),
        ),
      ));
      await t.pumpAndSettle();
      expect(t.takeException(), isNull);
      final ar = lookupAppLocalizations(const Locale('ar'));
      expect(t.widget<TextField>(find.byKey(const Key('projects-search'))).decoration?.hintText, ar.codeSearchProjects);
      // The folder tile sits at the start, which is the right in Arabic.
      expect(
        t.getCenter(find.byKey(const Key('project-tile-p1'))).dx,
        greaterThan(t.getCenter(find.byKey(const Key('facts-p1'))).dx),
      );
    });

    testWidgets("a project's page lists its sessions with status and counts", (t) async {
      final repo = _FakeRepo()
        ..projectSessionRows = const [
          RemoteSession(sessionId: 's9', linkId: 'L1', projectId: 'p1', title: 'Fix login', status: RemoteSessionStatus.waitingApproval, filesChanged: 2, added: 5, removed: 1),
        ];
      await pumpProjects(t, repo, const EngineerProjectPage(linkId: 'L1', projectId: 'p1', name: 'aura-ai'));
      await t.pumpAndSettle();
      expect(find.text('Fix login'), findsOneWidget);
      expect(find.textContaining(_en.engineerRemoteStatusWaiting), findsOneWidget);
      expect(find.text(_en.engineerChangeCounts(5, 1)), findsOneWidget);
    });
  });
}

/// The text of a keyed Text, or the controller text of a keyed TextField when it is one.
String? tester(WidgetTester t, String key) {
  final finder = find.byKey(Key(key));
  final w = t.widget(finder);
  if (w is Text) return w.data;
  if (w is TextField) return w.controller?.text.isEmpty ?? true ? null : w.controller!.text;
  return null;
}
