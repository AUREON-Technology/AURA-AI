// Project tasks (ADR-061, owner decision D-6): the analyst writes a plan, the person approves it,
// asks for changes or rejects it, and approval hands it to the Engineer.
//
// Real pages, repository and AuraApiClient; the gateway is a MockClient, so the assertions are
// about the requests sent and what the person sees.

import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/presentation/agent_task_detail_page.dart';
import 'package:aura_client/features/engineering/presentation/agent_tasks_page.dart';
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

/// Hands each request straight to the MockClient (see `engineer_history_usage_screens_test.dart`
/// for why the real client's attestation lookup is bypassed in widget tests).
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

const _plan = '## Summary\nA todo API.\n## Milestones\n1. Models\n## Complexity\nhigh: many services';

Map<String, dynamic> _task(
  String id,
  String status, {
  String persona = 'analyst',
  String? message = _plan,
  Map<String, dynamic>? handoff,
  Map<String, dynamic>? delivery,
  bool truncated = false,
}) =>
    {
      'id': id,
      'goal': 'Build a Todo API',
      'persona': persona,
      'status': status,
      'created_at': '2026-11-30T10:00:00Z',
      'result': message == null ? null : {'message': message, 'truncated': truncated},
      'handoff': handoff,
      'delivery': delivery,
    };

/// A gateway that knows one plan task `p1`, and records every request.
class _Gateway {
  _Gateway({this.status = 'plan_ready', this.missing = false, this.truncated = false});

  String status;
  final bool missing;
  final bool truncated;
  final List<http.Request> requests = [];

  http.Client client() => MockClient((request) async {
        requests.add(request);
        final path = request.url.path;
        if (request.method == 'GET' && path == '/api/v3/agents/tasks') {
          return http.Response(jsonEncode({'tasks': [_task('p1', status)]}), 200);
        }
        if (request.method == 'GET' && path == '/api/v3/agents/tasks/p1') {
          if (missing) return http.Response('{"error":"not_found","message":"task not found"}', 404);
          return http.Response(
            jsonEncode({
              'task': _task('p1', status,
                  truncated: truncated,
                  delivery: const {'repo': 'acme/app', 'base': 'develop', 'target': 'cloud', 'mode': 'pull_request', 'agent_branch': 'aura/p1-build-a-todo-api'},
                  handoff: status == 'plan_approved' ? const {'to_task_id': 'e1', 'kind': 'approved'} : null),
            }),
            200,
          );
        }
        if (request.method == 'GET' && path == '/api/v3/agents/tasks/e1') {
          return http.Response(
            jsonEncode({'task': _task('e1', 'running', persona: 'engineer', message: null, handoff: const {'from_task_id': 'p1', 'kind': 'approved'})}),
            200,
          );
        }
        if (request.method == 'GET' && path == '/api/v3/agents/tasks/r1') {
          return http.Response(jsonEncode({'task': _task('r1', 'running', message: null)}), 200);
        }
        if (path == '/api/v3/agents/tasks/p1/plan/approve') {
          status = 'plan_approved';
          return http.Response(
            jsonEncode({
              'task': _task('e1', 'queued', persona: 'engineer', message: null, handoff: const {'from_task_id': 'p1', 'kind': 'approved'}),
              'plan_task': _task('p1', 'plan_approved', handoff: const {'to_task_id': 'e1', 'kind': 'approved'}),
            }),
            202,
          );
        }
        if (path == '/api/v3/agents/tasks/p1/plan/feedback') {
          status = 'plan_revised';
          return http.Response(
            jsonEncode({'task': _task('r1', 'queued', message: null), 'plan_task': _task('p1', 'plan_revised')}),
            202,
          );
        }
        if (path == '/api/v3/agents/tasks/p1/plan/reject') {
          status = 'plan_rejected';
          return http.Response(jsonEncode({'task': _task('p1', 'plan_rejected')}), 200);
        }
        return http.Response('{"error":"not_found","message":"no route"}', 404);
      });

  Iterable<http.Request> posts(String suffix) =>
      requests.where((r) => r.method == 'POST' && r.url.path.endsWith(suffix));
}

Widget _app(http.Client client,
    {String initial = '/engineer-tasks/p1', Locale locale = const Locale('en'), bool webTasks = false}) {
  final router = GoRouter(
    initialLocation: initial,
    routes: [
      GoRoute(path: '/engineer-tasks', builder: (_, _) => AgentTasksPage(isWeb: webTasks)),
      GoRoute(
        path: '/engineer-tasks/:id',
        builder: (_, state) => AgentTaskDetailPage(taskId: state.pathParameters['id']!),
      ),
    ],
  );
  return ProviderScope(
    retry: (_, _) => null,
    overrides: [
      authProvider.overrideWith(_SignedIn.new),
      tokenManagerProvider.overrideWith((ref) => _Token(ref)),
      auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, client)),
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

/// Scrolls the detail page until [key] is built and visible, then taps it: on a test-sized
/// screen the plan actions sit below the fold, and the list builds them only once scrolled to.
Future<void> _tapKey(WidgetTester tester, String key) async {
  final finder = find.byKey(ValueKey(key));
  await tester.scrollUntilVisible(finder, 200, scrollable: find.byType(Scrollable).first);
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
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

  group('the repository', () {
    test('approvePlan posts to /plan/approve with its key and parses both tasks', () async {
      final gateway = _Gateway();
      final container = ProviderContainer(overrides: [
        authProvider.overrideWith(_SignedIn.new),
        tokenManagerProvider.overrideWith((ref) => _Token(ref)),
        auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, gateway.client())),
      ]);
      addTearDown(container.dispose);
      final repo = container.read(agentTaskRepositoryProvider);

      final result = await repo.approvePlan('p1', clientRequestId: 'k-1');
      final sent = gateway.posts('/plan/approve').single;
      expect(sent.headers['Idempotency-Key'], 'k-1');
      expect(jsonDecode(sent.body), {'client_request_id': 'k-1'});
      expect(result.task.persona, 'engineer');
      expect(result.task.handoff, {'from_task_id': 'p1', 'kind': 'approved'});
      expect(result.planTask!.status, 'plan_approved');
    });

    test('sendPlanFeedback sends the feedback text; rejectPlan posts to /plan/reject', () async {
      final gateway = _Gateway();
      final container = ProviderContainer(overrides: [
        authProvider.overrideWith(_SignedIn.new),
        tokenManagerProvider.overrideWith((ref) => _Token(ref)),
        auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, gateway.client())),
      ]);
      addTearDown(container.dispose);
      final repo = container.read(agentTaskRepositoryProvider);

      final revised = await repo.sendPlanFeedback('p1', 'Add auth');
      expect(jsonDecode(gateway.posts('/plan/feedback').single.body), {'feedback': 'Add auth'});
      expect(revised.task.id, 'r1');

      final rejected = await repo.rejectPlan('p1');
      expect(gateway.posts('/plan/reject'), hasLength(1));
      expect(rejected.status, 'plan_rejected');
    });

    test('planComplexity reads the heading and ignores unknown values', () {
      expect(planComplexity('## Complexity\nhigh: many services'), 'high');
      expect(planComplexity('## Complexity\n\nMedium -- one service'), 'medium');
      expect(planComplexity('Complexity: LOW'), 'low');
      expect(planComplexity('## Summary\nA high-traffic API\n## Complexity\nlow: a stub'), 'low');
      expect(planComplexity('## Complexity\nextreme'), isNull);
      expect(planComplexity('no section'), isNull);
      expect(AgentTask.fromJson({..._task('e1', 'running', persona: 'engineer'), 'complexity': 'medium'}).complexity, 'medium');
    });

    test('a task carries its plan, delivery and handoff from GET', () async {
      final task = AgentTask.fromJson(_task('p1', 'plan_ready', truncated: true, delivery: const {'mode': 'zip'}));
      expect(task.isPlanReady, isTrue);
      expect(task.resultMessage, _plan);
      expect(task.resultTruncated, isTrue);
      expect(task.delivery, {'mode': 'zip'});
    });
  });

  group('the tasks page', () {
    testWidgets('a new task starts with the analyst, and a plan-ready row says so and opens', (tester) async {
      final gateway = _Gateway();
      await tester.pumpWidget(_app(gateway.client(), initial: '/engineer-tasks'));
      await tester.pumpAndSettle();
      expect(find.text('Plan ready for review'), findsOneWidget);

      await tester.enterText(find.byType(TextField), 'Build a Todo API');
      await tester.tap(find.text('Send task'));
      await tester.pumpAndSettle();
      final submitted = gateway.requests.where((r) => r.method == 'POST' && r.url.path == '/api/v3/agents/tasks');
      expect(jsonDecode(submitted.single.body)['persona'], 'analyst');

      await tester.tap(find.text('Plan ready for review'));
      await tester.pumpAndSettle();
      expect(find.byType(AgentTaskDetailPage), findsOneWidget);
    });

    test('status labels cover the plan states', () async {
      final l10n = await AppLocalizations.delegate.load(const Locale('en'));
      expect(agentTaskStatusLabel(l10n, 'plan_ready'), 'Plan ready for review');
      expect(agentTaskStatusLabel(l10n, 'plan_approved'), 'Plan approved');
      expect(agentTaskStatusLabel(l10n, 'plan_revised'), 'Plan revised');
      expect(agentTaskStatusLabel(l10n, 'plan_rejected'), 'Plan rejected');
      final ar = await AppLocalizations.delegate.load(const Locale('ar'));
      expect(agentTaskStatusLabel(ar, 'plan_ready'), isNot('plan_ready'));
    });
  });

  group('the detail page', () {
    testWidgets('shows the plan, the delivery, what approving means, and three actions', (tester) async {
      await tester.pumpWidget(_app(_Gateway().client()));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('agent-task-plan')), findsOneWidget);
      expect(find.textContaining('A todo API.'), findsOneWidget);
      expect(find.text('Draft pull request from aura/p1-build-a-todo-api into acme/app (develop)'), findsOneWidget);
      expect(find.textContaining('Each push, commit and pull request will still ask you first'), findsOneWidget);
      expect(find.byKey(const ValueKey('agent-task-approve-plan')), findsOneWidget);
      expect(find.byKey(const ValueKey('agent-task-request-changes')), findsOneWidget);
      expect(find.byKey(const ValueKey('agent-task-reject-plan')), findsOneWidget);
    });

    testWidgets('the plan screen shows the complexity and what it means, before approving', (tester) async {
      await tester.pumpWidget(_app(_Gateway().client()));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('agent-task-complexity')), findsOneWidget);
      expect(find.text('Complexity: high. The Engineer will use the strongest model available.'), findsOneWidget);
    });

    testWidgets('approve calls approvePlan once and opens the Engineer task', (tester) async {
      final gateway = _Gateway();
      await tester.pumpWidget(_app(gateway.client()));
      await tester.pumpAndSettle();
      await _tapKey(tester, 'agent-task-approve-plan');
      expect(gateway.posts('/plan/approve'), hasLength(1));
      expect(gateway.posts('/plan/approve').single.headers['Idempotency-Key'], startsWith('approve-p1-'));
      expect(find.text('Plan approved. The Engineer has started.'), findsOneWidget);
      // Now on the Engineer task, which links back to its plan.
      expect(find.byKey(const ValueKey('agent-task-handoff-from')), findsOneWidget);
      expect(find.text('Running'), findsOneWidget);
    });

    testWidgets('request changes needs text, then sends it', (tester) async {
      final gateway = _Gateway();
      await tester.pumpWidget(_app(gateway.client()));
      await tester.pumpAndSettle();
      await _tapKey(tester, 'agent-task-request-changes');
      final send = find.byKey(const ValueKey('agent-task-send-feedback'));
      // Below the fold on a test-sized screen; the list builds it once scrolled to.
      await tester.scrollUntilVisible(send, 200, scrollable: find.byType(Scrollable).first);
      expect(tester.widget<AuraButton>(send).onPressed, isNull, reason: 'nothing to send yet');

      await tester.enterText(find.byKey(const ValueKey('agent-task-feedback-field')), 'Add authentication');
      await tester.pumpAndSettle();
      await tester.ensureVisible(send);
      await tester.tap(send);
      await tester.pumpAndSettle();
      expect(jsonDecode(gateway.posts('/plan/feedback').single.body), {'feedback': 'Add authentication'});
      expect(find.text('Asked for a revised plan.'), findsOneWidget);
    });

    testWidgets('beside the list, approving opens the Engineer task in the pane and stays in the split',
        (tester) async {
      tester.view.physicalSize = const Size(1280, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final gateway = _Gateway();
      await tester.pumpWidget(_app(gateway.client(), initial: '/engineer-tasks', webTasks: true));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Build a Todo API'));
      await tester.pumpAndSettle();
      expect(find.byType(AgentTaskDetailPage), findsOneWidget);

      await _tapKey(tester, 'agent-task-approve-plan');
      // The approved plan's Engineer task (e1) is now the open one, in the same pane: the list is
      // still beside it and nothing was stacked on top.
      expect(gateway.posts('/plan/approve'), hasLength(1));
      expect(find.byType(AgentTasksPage), findsOneWidget);
      expect(find.byType(AgentTaskDetailPage), findsOneWidget);
      expect(tester.widget<AgentTaskDetailPage>(find.byType(AgentTaskDetailPage)).taskId, 'e1');
      expect(GoRouter.of(tester.element(find.byType(AgentTasksPage))).canPop(), isFalse);
      // Exactly one bar over each column, level with each other.
      final bars = find.byType(AppBar);
      expect(bars, findsNWidgets(2));
      expect(tester.getTopLeft(bars.at(0)).dy, tester.getTopLeft(bars.at(1)).dy);

      // The close control puts the pane back to its prompt.
      await tester.tap(find.byKey(const ValueKey('agent-task-pane-close')));
      await tester.pumpAndSettle();
      expect(find.byType(AgentTaskDetailPage), findsNothing);
      expect(find.text('Choose a task'), findsOneWidget);
    });

    testWidgets('an unsent revision request survives a resize across the split width', (tester) async {
      tester.view.physicalSize = const Size(1280, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(_app(_Gateway().client(), initial: '/engineer-tasks', webTasks: true));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Build a Todo API'));
      await tester.pumpAndSettle();
      await _tapKey(tester, 'agent-task-request-changes');
      await tester.enterText(find.byKey(const ValueKey('agent-task-feedback-field')), 'Add authentication');
      await tester.pumpAndSettle();

      // Narrowed: the pane is gone (the list alone). Widened again: the page is back as it was.
      tester.view.physicalSize = const Size(700, 900);
      await tester.pumpAndSettle();
      expect(find.byType(AgentTaskDetailPage), findsNothing);
      tester.view.physicalSize = const Size(1280, 900);
      await tester.pumpAndSettle();
      expect(find.byType(AgentTaskDetailPage), findsOneWidget);
      final field = find.byKey(const ValueKey('agent-task-feedback-field'));
      await tester.scrollUntilVisible(field, 200, scrollable: find.byType(Scrollable).last);
      expect(tester.widget<EditableText>(find.descendant(of: field, matching: find.byType(EditableText))).controller.text,
          'Add authentication');
    });

    testWidgets('reject asks to confirm, and cancelling the dialog sends nothing', (tester) async {
      final gateway = _Gateway();
      await tester.pumpWidget(_app(gateway.client()));
      await tester.pumpAndSettle();
      await _tapKey(tester, 'agent-task-reject-plan');
      expect(find.text('Reject this plan?'), findsOneWidget);
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(gateway.posts('/plan/reject'), isEmpty);

      await _tapKey(tester, 'agent-task-reject-plan');
      await tester.tap(find.byKey(const ValueKey('agent-task-reject-confirm')));
      await tester.pumpAndSettle();
      expect(gateway.posts('/plan/reject'), hasLength(1));
      expect(find.text('Plan rejected. Nothing was built.'), findsOneWidget);
      expect(find.byKey(const ValueKey('agent-task-approve-plan')), findsNothing);
    });

    testWidgets('an approved plan has no actions and links to the Engineer task', (tester) async {
      await tester.pumpWidget(_app(_Gateway(status: 'plan_approved').client()));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('agent-task-approve-plan')), findsNothing);
      expect(find.text('Open the Engineer task'), findsOneWidget);
    });

    testWidgets('a truncated plan cannot be approved but can still be revised', (tester) async {
      await tester.pumpWidget(_app(_Gateway(truncated: true).client()));
      await tester.pumpAndSettle();
      expect(tester.widget<AuraButton>(find.byKey(const ValueKey('agent-task-approve-plan'))).onPressed, isNull);
      expect(tester.widget<AuraButton>(find.byKey(const ValueKey('agent-task-request-changes'))).onPressed, isNotNull);
    });

    testWidgets('shows not found for an expired task', (tester) async {
      await tester.pumpWidget(_app(_Gateway(missing: true).client()));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('agent-task-not-found')), findsOneWidget);
      expect(find.text('This task is no longer stored'), findsOneWidget);
      expect(find.byType(CircularProgressIndicator), findsNothing);
    });
  });

  testWidgets('UX-10: the plan review fits an Arabic phone', (tester) async {
    await _arabicPhone(tester);
    await tester.pumpWidget(_app(_Gateway().client(), locale: const Locale('ar')));
    await tester.pumpAndSettle();
    await _scrollThrough(tester);
  });
}
