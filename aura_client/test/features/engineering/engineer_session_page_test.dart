// Phone Engineer tab, phase 1, Task 7: one code session. It shares the chat engine with Copilot
// without touching Copilot's open chat or persona, never sends to a folder the person did not
// pick for this session, and says in words why it cannot send.

import 'dart:convert';

import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/chat/data/active_agent.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/engineer_remote_folder.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/tool_catalog_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/features/engineering/data/github_integration_repository.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/features/engineering/presentation/engineer_session_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/drift.dart' hide isNotNull, isNull, Column;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../support/controlled_sse_client.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

class _Tokens extends TokenManager {
  _Tokens(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt';
}

class _NoServerHeld implements ServerApprovalsClient {
  _NoServerHeld([this.rows = const []]);

  final List<ServerApproval> rows;

  @override
  Future<List<ServerApproval>> pending() async => rows;
}

/// Hands requests straight to the mock: the real client's attestation lookup does platform I/O
/// that never completes under a widget test's clock.
class _DirectApi extends AuraApiClient {
  _DirectApi(super.ref, this._client);

  final http.Client _client;

  @override
  Future<http.Response> request({
    required String method,
    required String path,
    Map<String, dynamic>? body,
    String? correlationId,
    Duration? timeout,
    String? idempotencyKey,
  }) async {
    final request = http.Request(method, Uri.parse('http://test.invalid$path'));
    if (body != null) request.body = jsonEncode(body);
    return http.Response.fromStream(await _client.send(request));
  }
}

const _computer = HostFolders(
  connected: true,
  remoteControl: true,
  roots: [HostFolder(path: '/home/me/api', trusted: true, isGit: true)],
);
const _offline = HostFolders(connected: false);

class _Hosts implements HostDevicesRepository {
  final reconnected = <String>[];

  @override
  Future<void> reconnect(String linkId) async => reconnected.add(linkId);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late ProviderContainer container;
  late ControlledSseClient sse;
  late bool consented;
  final hosts = _Hosts();

  /// What was sent to the running turn (`POST /agents/redirect`).
  final steered = <Map<String, dynamic>>[];

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    consented = true;
    steered.clear();
  });

  tearDown(() async {
    await sse.closeAll();
    container.dispose();
    await db.close();
  });

  http.Client server() => MockClient((request) async {
        if (request.url.path.contains('consent')) {
          if (request.method == 'POST') consented = true;
          return http.Response(
            jsonEncode({
              'accepted': consented,
              'notice_version': consented ? '2026-11-17' : null,
              'current_version': '2026-11-17',
            }),
            200,
          );
        }
        if (request.url.path.endsWith('/agents/redirect')) {
          steered.add(jsonDecode(request.body) as Map<String, dynamic>);
          return http.Response(jsonEncode({'redirected': true, 'turns_redirected': 1, 'scope': 'this_process'}), 200);
        }
        return http.Response('{}', 404);
      });

  void build({
    HostFolders folders = _computer,
    bool usable = true,
    List<ServerApproval> serverHeld = const [],
    // A held call makes the sessions list keep a timer for its expiry; a test that leaves one
    // held stubs the list so no timer outlives it.
    bool stubSessions = false,
    PairedComputers paired = const PairedComputers(computers: [
      PairedComputer(linkId: 'L1', name: 'Work desktop', online: true),
    ]),
  }) {
    container = ProviderContainer(
      retry: (_, _) => null,
      overrides: [
        databaseProvider.overrideWith((ref) => db),
        sseAgentClientProvider.overrideWith((ref) => ControlledSseClient(ref)),
        tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
        auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, server())),
        agentsProvider.overrideWith(
            (ref) async => [AgentInfo(id: 'engineer', description: '', version: '1', usable: usable)]),
        hostFoldersProvider.overrideWith((ref) async => folders),
        pairedComputersProvider.overrideWith((ref) async => paired),
        if (stubSessions) engineerSessionsProvider.overrideWithValue(const AsyncData(<EngineerSession>[])),
        hostDevicesRepositoryProvider.overrideWithValue(hosts),
        serverApprovalsClientProvider.overrideWithValue(_NoServerHeld(serverHeld)),
        for (final held in serverHeld)
          serverApprovalPreviewProvider(held.approvalId).overrideWith(
            (ref) async => [HeldCallPreview(approvalId: held.approvalId, tool: held.tool, headline: 'Run: npm test')],
          ),
        toolCatalogProvider.overrideWith((ref) async => ToolCatalog.empty),
        visionCapabilitiesProvider.overrideWith((ref) async => VisionCapabilities.unavailable),
        parkedOutboxCountProvider.overrideWith((ref) => Stream.value(0)),
        engineerFolderAccountProvider.overrideWithValue('u1'),
        githubRepositoriesProvider
            .overrideWith((ref) async => const [GithubRepository(fullName: 'acme/shop', defaultBranch: 'main')]),
      ],
    );
    sse = container.read(sseAgentClientProvider) as ControlledSseClient;
    container.read(activeConversationIdProvider.notifier).setSession('copilot');
    container.read(activeAgentIdProvider.notifier).setAgent('orchestrator');
  }

  /// One question and one Engineer reply in session 'eng', a few minutes old.
  Future<void> seed(WidgetTester tester,
      {TurnMeta? meta, String reply = 'I will read the route handler.', Duration age = const Duration(minutes: 3)}) async {
    await tester.runAsync(() async {
      final at = DateTime.now().subtract(age);
      await db.into(db.messages).insert(MessagesCompanion.insert(
          id: 'u1', conversationId: 'eng', role: 'user', content: 'Add pagination', createdAt: at));
      await db.into(db.messages).insert(MessagesCompanion.insert(
            id: 'a1',
            conversationId: 'eng',
            role: 'assistant',
            content: reply,
            agentId: const Value('engineer'),
            turnId: Value(meta?.turnId),
            turnMetaJson: Value(meta?.encode()),
            createdAt: at.add(const Duration(seconds: 1)),
          ));
    });
  }

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 12; i++) {
      await tester.pump(const Duration(milliseconds: 60));
    }
  }

  Future<void> open(WidgetTester tester, {String id = 'eng', Object? extra, double width = 420}) async {
    tester.view.physicalSize = Size(width, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final router = GoRouter(
      initialLocation: '/engineer-history',
      routes: [
        GoRoute(path: '/engineer-history', builder: (_, _) => const Scaffold(body: Text('home list'))),
        GoRoute(
          path: '/engineer-session/:id',
          builder: (_, state) => EngineerSessionPage(
            sessionId: state.pathParameters['id']!,
            initialMessage: (state.extra as Map?)?['message'] as String?,
            initialWorkspaceRoot: (state.extra as Map?)?['root'] as String?,
          ),
        ),
      ],
    );
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp.router(
        theme: AuraThemeV2.light,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    ));
    router.push('/engineer-session/$id', extra: extra);
    await settle(tester);
  }

  Future<void> close(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox());
    await settle(tester);
  }

  Future<void> type(WidgetTester tester, String text) async {
    await tester.enterText(find.byType(TextField).last, text);
    await tester.pump();
    await tester.tap(find.byIcon(Icons.arrow_upward));
    await settle(tester);
  }

  const inFolder = TurnMeta(turnId: 't1', workspaceRoot: '/home/me/api', desktopTaskIsolation: true);

  testWidgets('shows the transcript, title and status', (tester) async {
    build();
    await seed(tester, meta: inFolder);
    await open(tester);

    expect(find.descendant(of: find.byType(AppBar), matching: find.text('Add pagination')), findsOneWidget);
    expect(find.descendant(of: find.byType(AppBar), matching: find.text(_en.engineerStatusDone)), findsOneWidget);
    expect(find.textContaining('I will read the route handler.'), findsOneWidget);
    expect(find.descendant(of: find.byType(AppBar), matching: find.textContaining('api')), findsOneWidget,
        reason: 'where it works');
    expect(find.descendant(of: find.byKey(const ValueKey('session-place')), matching: find.text('api')), findsOneWidget);
    await close(tester);
  });

  testWidgets('the reply ends in a result card, and Draft pull request asks AURA in the same folder', (tester) async {
    build();
    await seed(tester, meta: TurnMeta(
      turnId: 't1', workspaceRoot: '/home/me/api', desktopTaskIsolation: true,
      steps: [
        TurnStep.fromJson({'step_id': 's1', 'tool': 'edit_file', 'status': 'succeeded', 'path': 'server.js', 'added': 9, 'removed': 2}),
        TurnStep.fromJson({
          'step_id': 's2', 'tool': 'run_command', 'status': 'succeeded',
          'blocks': [{'type': 'test', 'passed': 44, 'failed': 0}],
        }),
      ],
    ));
    await open(tester);
    expect(find.text(_en.chatFilesChangedCount(1)), findsOneWidget);
    expect(find.text(_en.codeTestsPassed(44)), findsOneWidget);
    expect(find.byKey(const Key('code-session-bar')), findsOneWidget);
    expect(find.byKey(const Key('code-place-cloud')), findsNothing);

    await tester.enterText(find.byType(TextField).last, 'half a thought');
    await tester.ensureVisible(find.byKey(const Key('turn-result-draft-pr')));
    await tester.tap(find.byKey(const Key('turn-result-draft-pr')));
    await settle(tester);
    expect(sse.requests.single.message, _en.codeDraftPullRequestMessage);
    expect(sse.requests.single.workspaceRoot, '/home/me/api');
    expect(find.widgetWithText(TextField, 'half a thought'), findsOneWidget);
    sse.reply('eng').done();
    await close(tester);
  });

  testWidgets('a session with no folder offers no draft pull request', (tester) async {
    build();
    await seed(tester, meta: TurnMeta(turnId: 't1', steps: [
      TurnStep.fromJson({'step_id': 's1', 'tool': 'edit_file', 'status': 'succeeded', 'path': 'a.js', 'added': 1}),
    ]));
    await open(tester);
    expect(find.byKey(const Key('turn-result-card')), findsOneWidget);
    expect(find.byKey(const Key('turn-result-draft-pr')), findsNothing);
    await close(tester);
  });

  testWidgets('a message sent while it works is read by the run, and stays with the reply', (tester) async {
    build();
    await seed(tester, meta: inFolder);
    await open(tester);
    await type(tester, 'Run the tests');
    await tester.enterText(find.byType(TextField).last, 'Only the API ones');
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('steer-send-now')));
    await settle(tester);
    expect(steered.single['session_id'], 'eng');
    expect(steered.single['instruction'], 'Only the API ones');
    expect(find.text(_en.codeSteerSent), findsOneWidget);

    sse.reply('eng').frame('redirected', {
      'instructions': ['Only the API ones'], 'ids': [steered.single['instruction_id']], 'iteration': 1,
    });
    await settle(tester);
    expect(find.byKey(const ValueKey('chat-queued-message')), findsNothing);
    sse.reply('eng')
      ..token('Ran them.')
      ..done();
    await settle(tester);
    expect(find.text(_en.codeSteered), findsOneWidget);
    expect(sse.requests, hasLength(1), reason: 'read by the run, so not sent again');
    await close(tester);
  });

  testWidgets('one the turn ended before reading goes as the next message', (tester) async {
    build();
    await seed(tester, meta: inFolder);
    await open(tester);
    await type(tester, 'Run the tests');
    await tester.enterText(find.byType(TextField).last, 'Only the API ones');
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('steer-send-now')));
    await settle(tester);
    sse.reply('eng')
      ..token('Ran them.')
      ..done();
    await settle(tester);
    await settle(tester);
    expect(sse.requests.last.message, 'Only the API ones');
    expect(sse.requests, hasLength(2));
    sse.reply('eng').done();
    await close(tester);
  });

  testWidgets('send asks for consent once, then sends as engineer', (tester) async {
    build();
    consented = false;
    await seed(tester, meta: inFolder);
    await open(tester);

    await type(tester, 'Run the tests');
    await tester.tap(find.text(_en.engineerConsentNotNow));
    await settle(tester);
    expect(sse.requests, isEmpty);
    expect(find.widgetWithText(TextField, 'Run the tests'), findsOneWidget, reason: 'kept for later');

    await tester.tap(find.byIcon(Icons.arrow_upward));
    await settle(tester);
    await tester.tap(find.text(_en.engineerConsentAgree));
    await settle(tester);

    expect(sse.requests.single.agentId, 'engineer');
    expect(sse.requests.single.message, 'Run the tests');
    expect(sse.requests.single.workspaceRoot, '/home/me/api');
    expect(sse.requests.single.isolation, isTrue);
    sse.reply('eng').done();
    await settle(tester);

    await type(tester, 'And again');
    expect(find.text(_en.engineerConsentAgree), findsNothing);
    expect(sse.requests, hasLength(2));
    sse.reply('eng').done();
    await close(tester);
  });

  testWidgets("send leaves Copilot's conversation and persona unchanged", (tester) async {
    build();
    await seed(tester, meta: inFolder);
    await open(tester);

    await type(tester, 'Run the tests');

    expect(sse.requests.single.sessionId, 'eng');
    expect(container.read(activeConversationIdProvider), 'copilot');
    expect(container.read(activeAgentIdProvider), 'orchestrator');
    sse.reply('eng').done();
    await close(tester);
  });

  testWidgets('a held call shows the card with risk label, ticks, preview, Deny and Approve', (tester) async {
    build();
    await seed(
      tester,
      reply: '',
      meta: const TurnMeta(
        turnId: 't1',
        needsConfirmation: true,
        workspaceRoot: '/home/me/api',
        pendingToolCalls: [
          PendingToolCall(
            callId: 's1',
            tool: 'run_command',
            arguments: {'command': 'npm install zod'},
            headline: 'Run: npm install zod',
            riskFlags: [RiskFlag(code: 'command', level: 'high', text: 'Runs a command')],
            approvalId: 'apr.1',
          ),
          PendingToolCall(
              callId: 's2', tool: 'write_file', arguments: {'path': 'a.js', 'content': 'x'}, approvalId: 'apr.2'),
        ],
      ),
    );
    // Wider than a phone: the test font is far wider than a real one inside the card's buttons.
    await open(tester, width: 600);

    expect(find.textContaining('npm install zod'), findsWidgets);
    expect(find.text(_en.chatRiskCommand), findsOneWidget);
    expect(find.byType(Checkbox), findsNWidgets(2));
    expect(find.text(_en.engineerDeny), findsOneWidget);
    expect(find.text(_en.engineerApprove), findsOneWidget);

    await tester.ensureVisible(find.text(_en.engineerApprove));
    await settle(tester);
    await tester.tap(find.text(_en.engineerApprove));
    await settle(tester);
    expect(sse.requests.single.approvalIds, ['apr.1', 'apr.2']);
    expect(sse.requests.single.agentId, 'engineer');
    sse.reply('eng').done();
    await close(tester);
  });

  testWidgets('a call held elsewhere says what it would do before it can be approved (AP-03)', (tester) async {
    build(serverHeld: const [
      ServerApproval(approvalId: 'apr.9', tool: 'run_command', sessionId: 'eng', turnId: 't9', expiresAt: null),
    ]);
    await seed(tester, meta: inFolder);
    await open(tester);

    expect(find.text('Run: npm test'), findsOneWidget);
    expect(find.text(_en.engineerDetailsNotOnPhone), findsNothing);
    await close(tester);
  });

  // The folder remembered for Copilot's Engineer chat must not be used silently.
  testWidgets('a session with no local folder asks before the first reply', (tester) async {
    SharedPreferences.setMockInitialValues({EngineerRemoteFolderChoice.keyFor('u1'): '/home/me/api'});
    build();
    await seed(tester);
    await open(tester);

    expect(find.text(_en.engineerSessionChooseFolder), findsOneWidget);
    await type(tester, 'Run the tests');
    expect(sse.requests, isEmpty, reason: 'Send waits for the answer');
    expect(find.widgetWithText(TextField, 'Run the tests'), findsOneWidget);

    await tester.tap(find.text(_en.engineerSessionContinueWithout));
    await settle(tester);
    expect(find.text(_en.engineerSessionChooseFolder), findsNothing);
    await tester.tap(find.byIcon(Icons.arrow_upward));
    await settle(tester);
    expect(sse.requests.single.workspaceRoot, isNull);
    expect(sse.requests.single.isolation, isFalse);
    sse.reply('eng').done();
    await close(tester);
  });

  testWidgets('choosing a folder there sends the turn to it', (tester) async {
    build();
    await seed(tester);
    await open(tester);

    await tester.tap(find.widgetWithText(OutlinedButton, '/home/me/api'));
    await settle(tester);
    await type(tester, 'Run the tests');
    expect(sse.requests.single.workspaceRoot, '/home/me/api');
    expect(sse.requests.single.isolation, isTrue);
    sse.reply('eng').done();
    await close(tester);
  });

  // The engine remembers each chat's last folder; choosing "No folder" here must undo that.
  testWidgets('after a turn in a folder, picking GitHub instead sends the repository and no folder', (tester) async {
    build();
    await seed(tester, meta: inFolder);
    await open(tester);
    await type(tester, 'Run the tests');
    expect(sse.requests.single.workspaceRoot, '/home/me/api');
    sse.reply('eng').done({'turn_id': 't2'});
    await settle(tester);

    await tester.tap(find.byKey(const ValueKey('session-place')));
    await settle(tester);
    expect(find.byKey(const ValueKey('code-place-cloud')), findsNothing, reason: 'an open session cannot move there');
    await tester.tap(find.byKey(const ValueKey('code-place-github')));
    await settle(tester);
    await tester.tap(find.text('acme/shop'));
    await settle(tester);
    await type(tester, 'Explain it instead');

    expect(sse.requests.last.workspaceRoot, isNull);
    expect(sse.requests.last.isolation, isFalse);
    sse.reply('eng').done();
    await close(tester);
  });

  testWidgets('a question at the end shows that the session waits for an answer', (tester) async {
    build();
    await seed(tester, meta: inFolder, reply: 'This folder holds two websites. Which should I review first?');
    await open(tester);
    expect(find.text(_en.engineerStatusNeedsAnswer), findsOneWidget);
    await close(tester);
  });

  testWidgets('says that the work starts from the last commit', (tester) async {
    build();
    await seed(tester, meta: inFolder);
    await open(tester);
    expect(find.text(_en.engineerSessionWorkingInCommit('/home/me/api')), findsOneWidget);
    expect(find.byKey(const Key('engineer-folder-untrusted')), findsNothing);
    await close(tester);
  });

  testWidgets('a folder not trusted on the computer says that a yes is needed there too', (tester) async {
    build(folders: const HostFolders(connected: true, remoteControl: true, roots: [
      HostFolder(path: '/home/me/api', trusted: false, isGit: false),
    ]));
    await seed(tester, meta: inFolder);
    await open(tester);
    expect(find.text(_en.engineerSessionFolderUntrusted), findsOneWidget);
    // It has no commit to start from, and the header already says which folder it is.
    expect(find.text(_en.engineerSessionWorkingInCommit('/home/me/api')), findsNothing);
    await close(tester);
  });

  testWidgets('computer offline: history shows, composer disabled, said in words', (tester) async {
    build(folders: _offline);
    await seed(tester, meta: inFolder);
    await open(tester);

    expect(find.textContaining('I will read the route handler.'), findsOneWidget);
    expect(find.textContaining(_en.engineerComputerFileAccessOff), findsWidgets);
    expect(find.textContaining(_en.engineerComputerStepStart), findsOneWidget);
    expect(tester.widget<TextField>(find.byType(TextField).last).enabled, isFalse);
    await close(tester);
  });

  testWidgets('a session without a folder stays usable while the computer is offline', (tester) async {
    build(folders: _offline);
    await open(tester, id: 'session_new');

    expect(tester.widget<TextField>(find.byType(TextField).last).enabled, isTrue);
    await type(tester, 'Explain closures');
    expect(sse.requests.single.workspaceRoot, isNull);
    sse.reply('session_new').done();
    await close(tester);
  });

  testWidgets('a new session sends its first message, in the folder it was started with', (tester) async {
    build();
    await open(
      tester,
      id: 'session_new',
      extra: <String, Object?>{'message': 'Fix the login test', 'root': '/home/me/api'},
    );

    expect(sse.requests.single.message, 'Fix the login test');
    expect(sse.requests.single.workspaceRoot, '/home/me/api');
    sse.reply('session_new').done();
    await settle(tester);
    expect(sse.requests, hasLength(1), reason: 'sent once');
    await close(tester);
  });

  testWidgets('a locked account sees the locked state, no composer', (tester) async {
    build(usable: false);
    await seed(tester, meta: inFolder);
    await open(tester);

    expect(find.text(_en.engineerUnavailableTitle), findsOneWidget);
    expect(find.byType(TextField), findsNothing);
    await close(tester);
  });

  testWidgets('archive returns to the list; rename shows the new title', (tester) async {
    build();
    await seed(tester, meta: inFolder);
    await open(tester);

    await tester.tap(find.byTooltip(_en.engineerMore));
    await settle(tester);
    await tester.tap(find.text(_en.chatRename));
    await settle(tester);
    await tester.enterText(find.byType(TextField).last, 'Pagination');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await settle(tester);
    expect(find.descendant(of: find.byType(AppBar), matching: find.text('Pagination')), findsOneWidget);

    await tester.tap(find.byTooltip(_en.engineerMore));
    await settle(tester);
    await tester.tap(find.text(_en.chatArchive));
    await settle(tester);
    expect(find.text('home list'), findsOneWidget);
    final row = await tester.runAsync(() => db.select(db.conversations).getSingle());
    expect(row!.archived, isTrue);
    await close(tester);
  });

  // Phone spec 6.3 (WP-06): states shown in words, derived from what the server already returns.
  group('states in words (FR-002, FR-003)', () {
    const held = TurnMeta(
      turnId: 't1',
      needsConfirmation: true,
      workspaceRoot: '/home/me/api',
      pendingToolCalls: [
        PendingToolCall(
          callId: 's1',
          tool: 'run_command',
          arguments: {'command': 'npm install zod'},
          headline: 'Run: npm install zod',
          approvalId: 'apr.1',
        ),
      ],
    );

    testWidgets('computer offline: Approve is disabled, says why, and shows when it expires', (tester) async {
      build(folders: _offline, stubSessions: true);
      await seed(tester, reply: '', meta: held);
      await open(tester, width: 600);

      expect(find.text(_en.engineerApproveBlockedOffline), findsOneWidget);
      expect(find.byKey(const Key('approval-expiry')), findsOneWidget);
      final approve = tester.widget<AuraButton>(find.widgetWithText(AuraButton, _en.engineerApprove));
      expect(approve.onPressed, isNull);
      expect(sse.requests, isEmpty);
      await close(tester);
    });

    testWidgets('terminal not allowed: the command card has no Approve, only the reason and Deny', (tester) async {
      build(folders: const HostFolders(connected: true, remoteControl: false), stubSessions: true);
      await seed(tester, reply: '', meta: held);
      await open(tester, width: 600);

      expect(find.text(_en.engineerApproveBlockedTerminal), findsOneWidget);
      expect(find.text(_en.engineerApprove), findsNothing);
      expect(find.text(_en.engineerDeny), findsOneWidget);
      await close(tester);
    });

    testWidgets('approval expired: says so and Ask again sends the same message as a new turn', (tester) async {
      build();
      await seed(tester, reply: '', meta: held, age: const Duration(hours: 2));
      await open(tester, width: 600);

      expect(find.byKey(const ValueKey('engineer-notice-approvalExpired')), findsOneWidget);
      expect(find.text(_en.engineerNoticeApprovalExpired), findsOneWidget);
      await tester.tap(find.text(_en.engineerNoticeAskAgain));
      await settle(tester);
      expect(sse.requests.single.message, 'Add pagination');
      expect(sse.requests.single.agentId, 'engineer');
      sse.reply('eng').done();
      await close(tester);
    });

    testWidgets('not paired: read-only, says so, and "Pair to control" opens Remote Control', (tester) async {
      build(folders: _offline, paired: const PairedComputers(computers: []));
      await seed(tester, meta: inFolder);
      await open(tester);

      expect(find.byKey(const ValueKey('engineer-notice-notPaired')), findsOneWidget);
      expect(find.text(_en.engineerNoticePair), findsOneWidget);
      expect(tester.widget<TextField>(find.byType(TextField).last).enabled, isFalse);
      await close(tester);
    });

    testWidgets('a computer disconnected after inactivity says so and Reconnect reopens its link', (tester) async {
      build(
        folders: _offline,
        paired: const PairedComputers(computers: [
          PairedComputer(linkId: 'L9', name: 'Work desktop', online: false, idle: true),
        ]),
      );
      await seed(tester, meta: inFolder);
      await open(tester);

      expect(find.byKey(const ValueKey('engineer-notice-remoteEnded')), findsOneWidget);
      await tester.tap(find.text(_en.engineerRcReconnect));
      await settle(tester);
      expect(hosts.reconnected, ['L9']);
      await close(tester);
    });
  });
}
