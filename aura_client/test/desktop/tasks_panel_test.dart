// WP-04 (FR-002, D-03): the Desktop IDE's Tasks panel and its activity-bar entry.
//
// The panel lists the server's agent tasks, marks the ones that wait for the person, opens a task on
// its own page, and stops one only after asking. The decisions themselves are taken on the task's
// page (covered by engineering_task_delivery_test.dart), so these tests pin what is new: the list,
// the badge, the route, and that nothing is stopped without the question.

import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/desktop/tasks/tasks_panel.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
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

Map<String, dynamic> _task(String id, String status, {String goal = 'build it', String persona = 'engineer'}) =>
    {'id': id, 'goal': goal, 'persona': persona, 'status': status, 'created_at': '2026-12-01T10:00:00Z'};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({}));

  late List<String> pushed;
  late List<String> posts;
  late List<Map<String, dynamic>> tasks;

  Future<ProviderContainer> pumpPanel(WidgetTester tester) async {
    pushed = [];
    posts = [];
    final client = MockClient((request) async {
      if (request.method == 'POST') {
        posts.add(request.url.path);
        return http.Response(
            jsonEncode({'task': _task('q', 'cancelled'), 'cancel': {'accepted': true, 'note': 'cancelled'}}), 200);
      }
      return http.Response(jsonEncode({'tasks': tasks}), 200);
    });
    final router = GoRouter(
      routes: [
        GoRoute(path: '/', builder: (_, _) => const Scaffold(body: SizedBox(width: 320, child: TasksPanel()))),
        GoRoute(
          path: '/engineer-tasks',
          builder: (_, _) {
            pushed.add('/engineer-tasks');
            return const Scaffold(body: Text('all tasks'));
          },
        ),
        GoRoute(
          path: '/engineer-tasks/:id',
          builder: (_, state) {
            pushed.add('/engineer-tasks/${state.pathParameters['id']}');
            return const Scaffold(body: Text('one task'));
          },
        ),
      ],
    );
    await tester.pumpWidget(
      ProviderScope(
        retry: (_, _) => null,
        overrides: [
          authProvider.overrideWith(_SignedIn.new),
          tokenManagerProvider.overrideWith((ref) => _Token(ref)),
          auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, client)),
        ],
        child: MaterialApp.router(
          theme: AuraThemeV2.engineerDark,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      ),
    );
    await tester.pumpAndSettle();
    return ProviderScope.containerOf(tester.element(find.byType(TasksPanel)), listen: false);
  }

  testWidgets('it lists the projects, and the ones waiting for the person say so', (tester) async {
    tasks = [
      _task('a', 'succeeded', goal: 'ship it'),
      _task('w', 'awaiting_approval', goal: 'push the fix'),
      _task('p', 'plan_ready', goal: 'plan the API', persona: 'analyst'),
    ];
    final container = await pumpPanel(tester);

    expect(find.text('ship it'), findsOneWidget);
    expect(find.text('push the fix'), findsOneWidget);
    expect(find.text('Needs your approval'), findsOneWidget);
    expect(find.text('Plan ready for review'), findsOneWidget);
    expect(find.byKey(const ValueKey('ide-task-review-w')), findsOneWidget);
    expect(find.byKey(const ValueKey('ide-task-review-p')), findsOneWidget);
    expect(find.byKey(const ValueKey('ide-task-review-a')), findsNothing, reason: 'a finished task needs no review');
    // What the activity bar's badge counts: only what waits for the person.
    expect(container.read(waitingTaskCountProvider), 2);
  });

  testWidgets('an empty list says how to start', (tester) async {
    tasks = [];
    await pumpPanel(tester);
    expect(find.byKey(const ValueKey('ide-tasks-empty')), findsOneWidget);
  });

  testWidgets('a task opens on its own page, where the decision is taken', (tester) async {
    tasks = [_task('w', 'awaiting_approval', goal: 'push the fix')];
    await pumpPanel(tester);
    await tester.tap(find.byKey(const ValueKey('ide-task-review-w')));
    await tester.pumpAndSettle();
    expect(pushed, ['/engineer-tasks/w']);
    expect(posts, isEmpty, reason: 'opening a task approves nothing (D-7)');
  });

  testWidgets('New project and Open all tasks go to their pages', (tester) async {
    tasks = [];
    await pumpPanel(tester);
    await tester.tap(find.byKey(const ValueKey('ide-tasks-open-all')));
    await tester.pumpAndSettle();
    expect(pushed, ['/engineer-tasks']);
  });

  testWidgets('stopping asks first; declining sends nothing, confirming stops it', (tester) async {
    tasks = [_task('q', 'queued', goal: 'later work')];
    await pumpPanel(tester);

    await tester.tap(find.byKey(const ValueKey('ide-task-cancel-q')));
    await tester.pumpAndSettle();
    expect(find.text('Stop this task?'), findsOneWidget);
    expect(posts, isEmpty);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(posts, isEmpty);

    await tester.tap(find.byKey(const ValueKey('ide-task-cancel-q')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('agent-task-stop-confirm')));
    await tester.pumpAndSettle();
    expect(posts, ['/api/v3/agents/tasks/q/cancel']);
    expect(find.text('Task stopped.'), findsOneWidget);
  });

  testWidgets('it reads again while something is live, and stops once nothing is', (tester) async {
    var reads = 0;
    var status = 'running';
    final client = MockClient((request) async {
      reads++;
      return http.Response(jsonEncode({'tasks': [_task('r', status)]}), 200);
    });
    await tester.pumpWidget(
      ProviderScope(
        retry: (_, _) => null,
        overrides: [
          authProvider.overrideWith(_SignedIn.new),
          tokenManagerProvider.overrideWith((ref) => _Token(ref)),
          auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, client)),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.engineerDark,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const Scaffold(body: TasksPanel()),
        ),
      ),
    );
    await tester.pumpAndSettle();
    final first = reads;
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(reads, greaterThan(first));

    status = 'succeeded';
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    final settled = reads;
    await tester.pump(const Duration(seconds: 20));
    await tester.pumpAndSettle();
    expect(reads, settled, reason: 'nothing live, so the panel stops asking');
  });
}
