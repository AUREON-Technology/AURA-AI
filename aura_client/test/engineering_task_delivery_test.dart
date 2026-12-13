// Delivering a project task (ADR-063): approve each held call from the task page (owner decision
// D-7), follow the delivery steps, and get the result -- open the draft PR, or download the ZIP.
//
// Real page, repository and AuraApiClient over a MockClient; the link opener and the file saver
// are providers, overridden here so the tests see what would open and what would be saved.

import 'dart:convert';
import 'dart:typed_data';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/presentation/agent_task_detail_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _Token extends TokenManager {
  _Token(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt';
}

class _SignedIn extends AuthNotifier {
  @override
  Future<UserProfile?> build() async => UserProfile(id: 'user-1', email: 'a@example.com', displayName: 'A');

  @override
  Future<String?> getIdToken() async => null;
}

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
    final req = http.Request(method, Uri.parse('http://test.invalid$path'));
    if (idempotencyKey != null) req.headers['Idempotency-Key'] = idempotencyKey;
    if (body != null) req.body = jsonEncode(body);
    return http.Response.fromStream(await _client.send(req));
  }
}

const _prDelivery = {
  'repo': 'acme/app', 'base': 'develop', 'target': 'cloud', 'mode': 'pull_request',
  'agent_branch': 'aura/e1-todo-api',
};

Map<String, dynamic> _task({
  required String status,
  Map<String, dynamic> delivery = _prDelivery,
  List<Map<String, dynamic>> pending = const [],
  List<String> toolsUsed = const [],
  Map<String, dynamic>? delivered,
}) =>
    {
      'id': 'e1', 'goal': 'Build a Todo API', 'persona': 'engineer', 'status': status,
      'created_at': '2026-12-01T10:00:00Z', 'delivery': delivery, 'delivered': delivered,
      'result': {'message': 'Working.', 'pending_tool_calls': pending, 'tools_used': toolsUsed},
    };

const _commitCall = {
  'call_id': 'step_s5', 'tool': 'github_commit_files', 'approval_id': 'apr.1',
  'arguments': {'branch': 'aura/e1-todo-api', 'message': 'Add API', 'files': {'app.py': 'x', 'test_app.py': 'y'}},
  'headline': 'Commit 2 files to aura/e1-todo-api',
};
// A call the backend flagged (WP-06, G-14): the card shows the flags and keeps the diff one tap away.
const _riskyCall = {
  'call_id': 'step_s7', 'tool': 'github_commit_files', 'approval_id': 'apr.3',
  'arguments': {'branch': 'aura/e1-todo-api', 'message': 'Rotate key', 'files': {'.env': 'KEY=1'}},
  'headline': 'Commit .env to aura/e1-todo-api',
  'risk_flags': [
    {'code': 'sensitive_file', 'level': 'high', 'text': 'touches a secret file'},
    {'code': 'something_new', 'level': 'medium', 'text': 'changes the schedule'},
  ],
  'diff_preview': '--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-old\n+new\n',
};
const _prCall = {
  'call_id': 'step_s6', 'tool': 'github_create_draft_pull_request', 'approval_id': 'apr.2',
  'arguments': {'branch': 'aura/e1-todo-api', 'base': 'develop', 'title': 'Todo API', 'body': '...'},
};

class _Gateway {
  _Gateway(this.task, {this.artifact});

  Map<String, dynamic> task;
  final Uint8List? artifact;
  final List<http.Request> requests = [];

  http.Client client() => MockClient((request) async {
        requests.add(request);
        final path = request.url.path;
        if (request.method == 'GET' && path == '/api/v3/agents/tasks/e1') {
          return http.Response(jsonEncode({'task': task}), 200);
        }
        if (path == '/api/v3/agents/tasks/e1/approve') {
          task = _task(status: 'queued');
          return http.Response(jsonEncode({'task': task, 'queue': {'position': 1}}), 202);
        }
        if (request.method == 'POST' && path.startsWith('/api/v3/approvals/') && path.endsWith('/reject')) {
          task = {
            ..._task(status: 'cancelled'),
            'error': {'kind': 'approval_rejected', 'retryable': false, 'message': 'declined'},
          };
          return http.Response(jsonEncode({'status': 'rejected'}), 200);
        }
        if (path == '/api/v3/agents/tasks/e1/cancel') {
          task = _task(status: 'cancelled');
          return http.Response(jsonEncode({'task': task, 'cancel': {'accepted': true}}), 200);
        }
        if (path == '/api/v3/agents/tasks/e1/artifact') {
          if (artifact == null) return http.Response('{"error":"not_found","message":"expired"}', 404);
          return http.Response.bytes(artifact!, 200, headers: {'content-type': 'application/zip'});
        }
        return http.Response('{"error":"not_found","message":"no route"}', 404);
      });

  Iterable<http.Request> posts(String suffix) => requests.where((r) => r.method == 'POST' && r.url.path.endsWith(suffix));
}

class _Spy {
  final List<Uri> opened = [];
  final List<(String, Uint8List)> saved = [];
}

Widget _app(http.Client client, _Spy spy, {Locale locale = const Locale('en')}) {
  final router = GoRouter(
    initialLocation: '/engineer-tasks/e1',
    routes: [
      GoRoute(path: '/engineer-tasks/:id', builder: (_, state) => AgentTaskDetailPage(taskId: state.pathParameters['id']!)),
    ],
  );
  return ProviderScope(
    retry: (_, _) => null,
    overrides: [
      authProvider.overrideWith(_SignedIn.new),
      tokenManagerProvider.overrideWith((ref) => _Token(ref)),
      auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, client)),
      taskLinkOpenerProvider.overrideWithValue((uri) async {
        spy.opened.add(uri);
        return true;
      }),
      taskFileSaverProvider.overrideWithValue((name, bytes) async {
        spy.saved.add((name, bytes));
        return '/downloads/$name';
      }),
    ],
    child: MaterialApp.router(
      theme: AuraThemeV2.dark,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      locale: locale,
      routerConfig: router,
    ),
  );
}

Future<void> _tapKey(WidgetTester tester, String key) async {
  final finder = find.byKey(ValueKey(key));
  await tester.scrollUntilVisible(finder, 200, scrollable: find.byType(Scrollable).first);
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> _show(WidgetTester tester, String key) async {
  await tester.scrollUntilVisible(find.byKey(ValueKey(key)), 200, scrollable: find.byType(Scrollable).first);
  await tester.pumpAndSettle();
}

/// Arabic at a small phone's width: any overflow fails the test (FlutterError), so scrolling the
/// whole page through checks every row in right-to-left.
Future<void> _arabicPhone(WidgetTester tester) async {
  tester.view.physicalSize = const Size(360, 740);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

Future<void> _scrollThrough(WidgetTester tester) async {
  for (var i = 0; i < 12 && find.byType(Scrollable).evaluate().isNotEmpty; i++) {
    await tester.drag(find.byType(Scrollable).first, const Offset(0, -300), warnIfMissed: false);
    await tester.pumpAndSettle();
  }
  final error = tester.takeException();
  expect(error, isNull, reason: error is FlutterError ? error.toStringDeep() : '$error');
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({}));

  testWidgets('approving a held call sends only its approval id', (tester) async {
    final gateway = _Gateway(_task(status: 'awaiting_approval', pending: [_commitCall, _prCall]));
    await tester.pumpWidget(_app(gateway.client(), _Spy()));
    await tester.pumpAndSettle();
    expect(find.text('Waiting for you'), findsWidgets);
    expect(find.text('Commit 2 files to aura/e1-todo-api'), findsOneWidget);

    await _tapKey(tester, 'agent-task-approve-apr.1');
    final sent = jsonDecode(gateway.posts('/approve').single.body) as Map<String, dynamic>;
    expect(sent['approval_ids'], ['apr.1'], reason: 'each call is confirmed on its own (D-7)');
    expect(find.text('Approved. The Engineer continues.'), findsOneWidget);
  });

  testWidgets('a held call can be denied on its own, which refuses it on the server (AP-06)', (tester) async {
    final gateway = _Gateway(_task(status: 'awaiting_approval', pending: [_commitCall]));
    await tester.pumpWidget(_app(gateway.client(), _Spy()));
    await tester.pumpAndSettle();

    await _tapKey(tester, 'agent-task-deny-apr.1');
    expect(gateway.requests.where((r) => r.method == 'POST').map((r) => r.url.path).toList(),
        ['/api/v3/approvals/apr.1/reject'], reason: 'a refusal, never an approval or a blanket stop');
    expect(find.text('Declined. The task was stopped.'), findsOneWidget);
  });

  testWidgets('a held call shows its risk flags and its diff, not just a tool name (G-14)', (tester) async {
    final gateway = _Gateway(_task(status: 'awaiting_approval', pending: [_riskyCall]));
    await tester.pumpWidget(_app(gateway.client(), _Spy()));
    await tester.pumpAndSettle();
    expect(find.text('Commit .env to aura/e1-todo-api'), findsOneWidget);
    // A code the app knows is worded by the app; one it does not know falls back to the server's text.
    expect(find.text('changes the schedule'), findsOneWidget);
    expect(find.bySemanticsLabel(RegExp('touches a secret file')), findsWidgets);
    // A high flag opens the detail at once, so the diff is in view before the person approves.
    expect(find.text('+new'), findsOneWidget);
    // Approving still sends only that call's id.
    await _tapKey(tester, 'agent-task-approve-apr.3');
    final sent = jsonDecode(gateway.posts('/approve').single.body) as Map<String, dynamic>;
    expect(sent['approval_ids'], ['apr.3']);
  });

  testWidgets('the steps show push waiting for you and the PR not yet', (tester) async {
    final gateway = _Gateway(_task(status: 'awaiting_approval', pending: [_commitCall], toolsUsed: ['github_create_branch']));
    await tester.pumpWidget(_app(gateway.client(), _Spy()));
    await tester.pumpAndSettle();
    await _show(tester, 'agent-task-step-2');
    expect(find.text('1. Push the work to aura/e1-todo-api'), findsOneWidget);
    expect(tester.widget<Text>(find.byKey(const ValueKey('agent-task-step-1-state'))).data, 'Waiting for you');
    expect(tester.widget<Text>(find.byKey(const ValueKey('agent-task-step-2-state'))).data, 'Not yet');
  });

  testWidgets('stop asks first, then cancels the task', (tester) async {
    final gateway = _Gateway(_task(status: 'awaiting_approval', pending: [_commitCall]));
    await tester.pumpWidget(_app(gateway.client(), _Spy()));
    await tester.pumpAndSettle();
    await _tapKey(tester, 'agent-task-stop');
    expect(find.text('Stop this task?'), findsOneWidget);
    expect(gateway.posts('/cancel'), isEmpty);
    await tester.tap(find.byKey(const ValueKey('agent-task-stop-confirm')));
    await tester.pumpAndSettle();
    expect(gateway.posts('/cancel'), hasLength(1));
    expect(find.text('Task stopped.'), findsOneWidget);
  });

  testWidgets('a delivered PR shows both steps done and opens with the link opener', (tester) async {
    final spy = _Spy();
    final gateway = _Gateway(_task(
      status: 'succeeded',
      toolsUsed: ['github_create_branch', 'github_commit_files', 'github_create_draft_pull_request'],
      delivered: {'pr_url': 'https://github.com/acme/app/pull/7', 'artifact': null},
    ));
    await tester.pumpWidget(_app(gateway.client(), spy));
    await tester.pumpAndSettle();
    await _show(tester, 'agent-task-step-2');
    expect(tester.widget<Text>(find.byKey(const ValueKey('agent-task-step-1-state'))).data, 'Done');
    expect(tester.widget<Text>(find.byKey(const ValueKey('agent-task-step-2-state'))).data, 'Done');
    await _tapKey(tester, 'agent-task-open-pr');
    expect(spy.opened, [Uri.parse('https://github.com/acme/app/pull/7')]);
    expect(find.byKey(const ValueKey('agent-task-stop')), findsNothing, reason: 'a finished task cannot be stopped');
  });

  testWidgets('download saves exactly the bytes it got', (tester) async {
    final spy = _Spy();
    final zip = Uint8List.fromList([0x50, 0x4b, 0x03, 0x04, 1, 2, 3]);
    final gateway = _Gateway(
      _task(
        status: 'succeeded',
        delivery: const {'target': 'cloud', 'mode': 'zip'},
        delivered: {'pr_url': null, 'artifact': {'name': 'project-e1.zip', 'files': 2, 'bytes': 7, 'skipped': ['logo.png']}},
      ),
      artifact: zip,
    );
    await tester.pumpWidget(_app(gateway.client(), spy));
    await tester.pumpAndSettle();
    await _show(tester, 'agent-task-download');
    expect(find.text('2 files, 7 B'), findsOneWidget);
    expect(find.text('Not included (not text): logo.png'), findsOneWidget);
    await _tapKey(tester, 'agent-task-download');
    expect(spy.saved.single.$1, 'project-e1.zip');
    expect(spy.saved.single.$2, zip);
    expect(find.text('Saved project-e1.zip.'), findsOneWidget);
  });

  testWidgets('an expired download says so and saves nothing', (tester) async {
    final spy = _Spy();
    final gateway = _Gateway(_task(
      status: 'succeeded',
      delivery: const {'target': 'cloud', 'mode': 'zip'},
      delivered: {'pr_url': null, 'artifact': {'name': 'project-e1.zip', 'files': 1, 'bytes': 3, 'skipped': []}},
    ));
    await tester.pumpWidget(_app(gateway.client(), spy));
    await tester.pumpAndSettle();
    await _tapKey(tester, 'agent-task-download');
    expect(spy.saved, isEmpty);
    expect(find.text('This download has expired. Ask the Engineer to package the project again.'), findsOneWidget);
  });

  testWidgets('a desktop task with no repository says the files are in the folder', (tester) async {
    final gateway = _Gateway(_task(
      status: 'succeeded', delivery: const {'target': 'desktop', 'mode': 'folder'},
      delivered: {'pr_url': null, 'artifact': null},
    ));
    await tester.pumpWidget(_app(gateway.client(), _Spy()));
    await tester.pumpAndSettle();
    await _show(tester, 'agent-task-result');
    expect(find.text('The files are in the folder you chose on your computer.'), findsOneWidget);
    expect(find.byKey(const ValueKey('agent-task-download')), findsNothing);
  });

  testWidgets('UX-10: held calls and a delivered PR fit an Arabic phone', (tester) async {
    await _arabicPhone(tester);
    final held = _Gateway(_task(status: 'awaiting_approval', pending: [_commitCall, _prCall]));
    await tester.pumpWidget(_app(held.client(), _Spy(), locale: const Locale('ar')));
    await tester.pumpAndSettle();
    await _scrollThrough(tester);
    final done = _Gateway(_task(status: 'succeeded',
        delivered: {'pr_url': 'https://github.com/acme/app/pull/42', 'artifact': null}));
    await tester.pumpWidget(_app(done.client(), _Spy(), locale: const Locale('ar')));
    await tester.pumpAndSettle();
    await _scrollThrough(tester);
    await tester.pumpWidget(const SizedBox());
  });
}
