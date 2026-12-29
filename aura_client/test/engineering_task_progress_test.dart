// Phase 5 (ADR-065): the person is told when a project needs them or is done, can try a retryable
// failure again, and sees that a task is moving -- with Phase 6 (ADR-066), which step it is on.

import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/presentation/agent_task_detail_page.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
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
    if (body != null) req.body = jsonEncode(body);
    return http.Response.fromStream(await _client.send(req));
  }
}

ServerNotification _note(String kind, Map<String, dynamic> params) =>
    ServerNotification(id: 'n1', kind: kind, params: params, read: false, createdAt: DateTime(2026, 12, 1));

Map<String, dynamic> _task(String status, {Map<String, dynamic>? error, Map<String, dynamic>? progress}) => {
      'id': 'e1', 'goal': 'Build it', 'persona': 'engineer', 'status': status,
      'created_at': '2026-12-01T10:00:00Z', 'started_at': status == 'running' ? '2026-12-01T10:00:00Z' : null,
      'error': error,
      'progress': ?progress,
    };

class _Gateway {
  _Gateway(this.task, {this.queue});
  Map<String, dynamic> task;
  final Map<String, dynamic>? queue;
  final List<String> posts = [];

  http.Client client() => MockClient((request) async {
        if (request.method == 'GET' && request.url.path == '/api/v3/agents/tasks/e1') {
          return http.Response(jsonEncode({'task': task, 'queue': ?queue}), 200);
        }
        if (request.method == 'POST') {
          posts.add(request.url.path);
          task = _task('queued');
          return http.Response(jsonEncode({'task': task, 'queue': {'position': 1}}), 202);
        }
        return http.Response('{"error":"not_found","message":"x"}', 404);
      });
}

Widget _app(_Gateway gateway, {Locale locale = const Locale('en')}) {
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
      auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, gateway.client())),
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

  group('notifications', () {
    test('plan_ready and task_finished are worded and open their task', () {
      final ready = AppNotification.fromServerNotification(_note('plan_ready', {'task_id': 'a1'}));
      expect(ready.title, 'A plan is ready');
      expect(ready.route, '/engineer-tasks/a1');
      final done = AppNotification.fromServerNotification(_note('task_finished', {'task_id': 'e1', 'status': 'succeeded'}));
      expect(done.title, 'Build finished');
      expect(done.isError, isFalse);
      final stopped = AppNotification.fromServerNotification(_note('task_finished', {'task_id': 'e1', 'status': 'failed'}));
      expect(stopped.title, 'Build stopped');
      expect(stopped.isError, isTrue);
      expect(stopped.route, '/engineer-tasks/e1');
    });

    test('a failed run opens the list of runs, and an unknown kind still shows something', () {
      expect(AppNotification.fromServerNotification(_note('run_failed', {'run_id': 'r'})).route, '/engineer-runs');
      final unknown = AppNotification.fromServerNotification(_note('something_new', const {}));
      expect(unknown.title, isNotEmpty);
    });
  });

  testWidgets('a retryable failure offers Try again, which retries', (tester) async {
    final gateway = _Gateway(_task('failed', error: {'kind': 'interrupted', 'retryable': true, 'message': 'the server restarted'}));
    await tester.pumpWidget(_app(gateway));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('agent-task-retry')));
    await tester.pumpAndSettle();
    expect(gateway.posts, ['/api/v3/agents/tasks/e1/retry']);
    expect(find.text('Trying again.'), findsOneWidget);
  });

  testWidgets('a final failure offers no Try again', (tester) async {
    final gateway = _Gateway(_task('failed', error: {'kind': 'consent_required', 'retryable': false, 'message': 'no'}));
    await tester.pumpWidget(_app(gateway));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('agent-task-retry')), findsNothing);
  });

  testWidgets('a queued task shows its place in line and that it can be left', (tester) async {
    final gateway = _Gateway(_task('queued'), queue: {'position': 3});
    await tester.pumpWidget(_app(gateway));
    await tester.pumpAndSettle();
    expect(find.text('Waiting to start (number 3 in line)'), findsOneWidget);
    expect(find.textContaining('you will be notified'), findsOneWidget);
  });

  testWidgets('a running task shows the step it is on, and the elapsed time under it', (tester) async {
    final gateway = _Gateway(_task('running', progress: {'done': 2, 'total': 7, 'current': 'Write app.py'}));
    await tester.pumpWidget(_app(gateway));
    await tester.pumpAndSettle();
    expect(find.text('Step 3 of 7: Write app.py'), findsOneWidget);
    expect(find.byKey(const ValueKey('agent-task-elapsed')), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('between steps it says how many are done', (tester) async {
    final gateway = _Gateway(_task('running', progress: {'done': 4, 'total': 7, 'current': null}));
    await tester.pumpWidget(_app(gateway));
    await tester.pumpAndSettle();
    expect(find.text('4 of 7 steps done'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('without progress (an older server) a running task shows its elapsed time', (tester) async {
    final gateway = _Gateway(_task('running'));
    await tester.pumpWidget(_app(gateway));
    await tester.pumpAndSettle();
    expect(find.textContaining('Running for'), findsOneWidget);
    expect(find.textContaining('Step '), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('UX-10: a running task and a retryable failure fit an Arabic phone', (tester) async {
    await _arabicPhone(tester);
    final running = _Gateway(_task('running', progress: {'done': 2, 'total': 7, 'current': 'اكتب ملف app.py'}));
    await tester.pumpWidget(_app(running, locale: const Locale('ar')));
    await tester.pumpAndSettle();
    await _scrollThrough(tester);
    final failed = _Gateway(_task('failed', error: {'kind': 'interrupted', 'retryable': true, 'message': 'the server restarted'}));
    await tester.pumpWidget(_app(failed, locale: const Locale('ar')));
    await tester.pumpAndSettle();
    await _scrollThrough(tester);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a task no model may read says why, not "The turn did not complete."', (tester) async {
    // What production stored for an analyst task with an attached PDF while the private-content
    // model was paused (capability_unavailable, data_classification sensitive, retryable).
    final gateway = _Gateway(_task('failed', error: {
      'kind': 'capability_unavailable', 'retryable': true, 'message': 'The turn did not complete.',
      'details': {'refused_for_content': ['claude1', 'hosted1'], 'data_classification': 'sensitive'},
    }));
    await tester.pumpWidget(_app(gateway));
    await tester.pumpAndSettle();
    expect(find.textContaining('No model on this server may read this task'), findsOneWidget);
    expect(find.text('The turn did not complete.'), findsNothing);
    expect(find.byKey(const ValueKey('agent-task-retry')), findsOneWidget,
        reason: 'once the private model is back, trying again is the right move');
  });

  test('an unknown failure keeps the server\'s own words', () {
    final l10n = lookupAppLocalizations(const Locale('en'));
    final odd = AgentTask.fromJson(_task('failed', error: {'kind': 'something_new', 'message': 'Disk full.'}));
    expect(agentTaskErrorText(l10n, odd), 'Disk full.');
    final quota = AgentTask.fromJson(_task('failed', error: {'kind': 'user_quota_exhausted', 'message': 'x'}));
    expect(agentTaskErrorText(l10n, quota), contains('allowance'));
    final running = AgentTask.fromJson(_task('running'));
    expect(agentTaskErrorText(l10n, running), isNull);
  });
}
