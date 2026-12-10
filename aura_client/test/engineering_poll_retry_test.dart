// T1: the Engineer task screens do not hide behind Riverpod's default retry.
//
// The app builds a plain ProviderContainer, so Riverpod 3 retries any failed provider up to ten
// times over ~38 s and reports "loading" throughout. Every other Engineer test overrides
// `retry: (_, _) => null` in its scope, which hides that; these tests deliberately do not.
//
// Real pages, repository and AuraApiClient; the gateway is a MockClient that fails on demand.
// Time is the test binding's fake clock (pump with a duration), never a real sleep.

import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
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

const _heldCall = {
  'call_id': 'step_s5', 'tool': 'github_commit_files', 'approval_id': 'apr.1',
  'arguments': {'branch': 'aura/e1', 'message': 'Add API', 'files': {'app.py': 'x'}},
  'headline': 'Commit 1 file to aura/e1',
};

Map<String, dynamic> _task() => {
      'id': 'e1', 'goal': 'Build a Todo API', 'persona': 'engineer', 'status': 'awaiting_approval',
      'created_at': '2026-12-01T10:00:00Z',
      'delivery': {'repo': 'acme/app', 'base': 'develop', 'target': 'cloud', 'mode': 'pull_request'},
      'result': {'message': 'Working.', 'pending_tool_calls': [_heldCall], 'tools_used': <String>[]},
    };

/// Answers the task and list reads, or fails them with [failWith]; counts the GETs it was asked.
class _Gateway {
  int? failWith;
  int gets = 0;

  http.Client client() => MockClient((request) async {
        if (request.method != 'GET') return http.Response('{}', 200);
        gets++;
        final code = failWith;
        if (code != null) return http.Response(jsonEncode({'error': 'boom', 'message': 'no'}), code);
        if (request.url.path == '/api/v3/agents/tasks/e1') {
          return http.Response(jsonEncode({'task': _task()}), 200);
        }
        if (request.url.path == '/api/v3/agents/tasks') {
          return http.Response(jsonEncode({'tasks': [_task()]}), 200);
        }
        return http.Response('{"error":"not_found","message":"x"}', 404);
      });
}

/// No `retry:` override on purpose: this is the scope the app really builds.
Widget _app(_Gateway gateway, {required bool detail}) {
  final router = GoRouter(
    initialLocation: detail ? '/engineer-tasks/e1' : '/engineer-tasks',
    routes: [
      GoRoute(path: '/engineer-tasks', builder: (_, _) => const AgentTasksPage()),
      GoRoute(path: '/engineer-tasks/:id', builder: (_, s) => AgentTaskDetailPage(taskId: s.pathParameters['id']!)),
    ],
  );
  return ProviderScope(
    overrides: [
      authProvider.overrideWith(_SignedIn.new),
      tokenManagerProvider.overrideWith((ref) => _Token(ref)),
      auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, gateway.client())),
    ],
    child: MaterialApp.router(
      theme: AuraThemeV2.dark,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      routerConfig: router,
    ),
  );
}

/// Unmounts the page so its poll timer is cancelled before the test binding checks for leaks.
Future<void> _unmount(WidgetTester tester) async {
  await tester.pumpWidget(const SizedBox());
  await tester.pump(const Duration(seconds: 60));
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({}));

  testWidgets('a task list that fails to load shows its error and Retry within seconds, not ~38 s', (tester) async {
    final gateway = _Gateway()..failWith = 500;
    await tester.pumpWidget(_app(gateway, detail: false));
    await tester.pump(const Duration(seconds: 3));

    expect(find.byType(AuraFailureView), findsOneWidget, reason: 'the first failure is shown, not retried behind a spinner');
    expect(find.byType(CircularProgressIndicator), findsNothing);
    expect(gateway.gets, 1, reason: 'one request: the failure is not retried automatically');
    await _unmount(tester);
  });

  testWidgets('a task that is gone shows "not found" within seconds, not ~38 s', (tester) async {
    final gateway = _Gateway()..failWith = 404;
    await tester.pumpWidget(_app(gateway, detail: true));
    await tester.pump(const Duration(seconds: 3));

    expect(find.byKey(const ValueKey('agent-task-not-found')), findsOneWidget);
    expect(gateway.gets, 1);
    await _unmount(tester);
  });

  testWidgets('a failing poll tick keeps the held-call Approve cards on screen', (tester) async {
    final gateway = _Gateway();
    await tester.pumpWidget(_app(gateway, detail: true));
    await tester.pumpAndSettle();
    final approve = find.byKey(const ValueKey('agent-task-approve-apr.1'), skipOffstage: false);
    expect(approve, findsOneWidget);

    // The next 5-second poll fails.
    gateway.failWith = 500;
    final before = gateway.gets;
    await tester.pump(AgentTaskDetailPage.refreshEvery);
    await tester.pump(const Duration(milliseconds: 50));
    expect(gateway.gets, greaterThan(before), reason: 'the poll tick really ran');
    expect(approve, findsOneWidget, reason: 'while the failing refresh is in flight');

    await tester.pump(const Duration(seconds: 3));
    expect(approve, findsOneWidget, reason: 'after it failed (and would have been retried)');
    expect(find.byType(AuraFailureView), findsNothing);
    expect(find.byType(CircularProgressIndicator), findsNothing);

    // The next tick succeeds again and the page carries on.
    gateway.failWith = null;
    await tester.pump(AgentTaskDetailPage.refreshEvery);
    await tester.pump(const Duration(milliseconds: 50));
    expect(approve, findsOneWidget);
    await _unmount(tester);
  });

  testWidgets('a poll that finds the task deleted replaces the cards with "not found"', (tester) async {
    final gateway = _Gateway();
    await tester.pumpWidget(_app(gateway, detail: true));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('agent-task-approve-apr.1'), skipOffstage: false), findsOneWidget);

    gateway.failWith = 404;
    await tester.pump(AgentTaskDetailPage.refreshEvery);
    await tester.pump(const Duration(milliseconds: 50));
    expect(find.byKey(const ValueKey('agent-task-not-found')), findsOneWidget);
    await _unmount(tester);
  });

  testWidgets('a failing poll tick keeps the task list rows on screen', (tester) async {
    final gateway = _Gateway();
    await tester.pumpWidget(_app(gateway, detail: false));
    await tester.pumpAndSettle();
    final row = find.text('Build a Todo API');
    expect(row, findsWidgets);

    gateway.failWith = 500;
    await tester.pump(const Duration(seconds: 5));
    await tester.pump(const Duration(milliseconds: 50));
    expect(row, findsWidgets, reason: 'while the failing refresh is in flight');
    expect(find.byType(CircularProgressIndicator), findsNothing);
    await tester.pump(const Duration(seconds: 3));
    expect(row, findsWidgets);
    expect(find.byType(AuraFailureView), findsNothing);
    await _unmount(tester);
  });
}
