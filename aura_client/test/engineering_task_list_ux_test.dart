// WP-06 (UX-001, UX-002, G-12, G-13): the Tasks list asks before it stops work, checks consent before
// it sends, keeps itself fresh while anything is live, and says when it may be cut off. Real page,
// repository and AuraApiClient; the gateway is a MockClient.

import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/presentation/agent_tasks_page.dart';
import 'package:aura_client/features/engineering/presentation/engineer_consent_sheet.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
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

Widget _app(http.Client client) => ProviderScope(
      retry: (_, _) => null,
      overrides: [
        authProvider.overrideWith(_SignedIn.new),
        tokenManagerProvider.overrideWith((ref) => _Token(ref)),
        auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, client)),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const AgentTasksPage(),
      ),
    );

Map<String, dynamic> _task(String id, String status) =>
    {'id': id, 'goal': 'goal $id', 'persona': 'engineer', 'status': status, 'created_at': '2026-12-01T10:00:00Z'};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('UX-001: stopping a task from the list', () {
    late List<String> posts;
    late Map<String, dynamic> cancelBody;

    http.Client gateway() {
      posts = [];
      return MockClient((request) async {
        if (request.method == 'POST') {
          posts.add(request.url.path);
          return http.Response(jsonEncode(cancelBody), 200);
        }
        return http.Response(jsonEncode({'tasks': [_task('q', 'queued')]}), 200);
      });
    }

    testWidgets('the tile asks first, and declining sends nothing', (tester) async {
      cancelBody = {'task': _task('q', 'cancelled'), 'cancel': {'accepted': true, 'note': 'cancelled'}};
      await tester.pumpWidget(_app(gateway()));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const ValueKey('agent-task-cancel-q')));
      await tester.pumpAndSettle();
      expect(find.text('Stop this task?'), findsOneWidget);
      expect(posts, isEmpty);

      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(posts, isEmpty, reason: 'declining stops nothing');
    });

    testWidgets('confirming stops it and says so', (tester) async {
      cancelBody = {'task': _task('q', 'cancelled'), 'cancel': {'accepted': true, 'note': 'cancelled'}};
      await tester.pumpWidget(_app(gateway()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('agent-task-cancel-q')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('agent-task-stop-confirm')));
      await tester.pumpAndSettle();
      expect(posts, ['/api/v3/agents/tasks/q/cancel']);
      expect(find.text('Task stopped.'), findsOneWidget);
    });

    testWidgets('a cancel that is only requested says it is stopping, not stopped', (tester) async {
      cancelBody = {'task': _task('q', 'running'), 'cancel': {'accepted': true, 'note': 'cancellation requested'}};
      await tester.pumpWidget(_app(gateway()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('agent-task-cancel-q')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('agent-task-stop-confirm')));
      await tester.pumpAndSettle();
      expect(find.text('Stopping the task. It will stop in a few seconds.'), findsOneWidget);
      expect(find.text('Task stopped.'), findsNothing);
    });

    testWidgets('a task that had already finished is not reported as stopped', (tester) async {
      cancelBody = {'task': _task('q', 'succeeded'), 'cancel': {'accepted': false, 'note': 'the task already succeeded'}};
      await tester.pumpWidget(_app(gateway()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('agent-task-cancel-q')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('agent-task-stop-confirm')));
      await tester.pumpAndSettle();
      expect(find.text('That task had already finished, so nothing changed.'), findsOneWidget);
      expect(find.text('Task stopped.'), findsNothing);
    });
  });

  group('G-12: quick-add checks Engineer consent first', () {
    testWidgets('without current consent the sheet comes up and nothing is sent', (tester) async {
      final posts = <String>[];
      final client = MockClient((request) async {
        if (request.url.path == '/api/v3/engineering/consent') {
          return http.Response(jsonEncode({'accepted': false, 'current_version': 'v1'}), 200);
        }
        if (request.method == 'POST') {
          posts.add(request.url.path);
          return http.Response('{"error":"consent_required","message":"needed"}', 403);
        }
        return http.Response(jsonEncode({'tasks': []}), 200);
      });
      await tester.pumpWidget(_app(client));
      await tester.pumpAndSettle();

      await tester.enterText(find.byType(TextField), 'push to main');
      await tester.tap(find.text('Send task'));
      await tester.pumpAndSettle();

      expect(find.byType(EngineerConsentSheet), findsOneWidget);
      expect(posts, isEmpty, reason: 'no task is created, parked or sent before the person has agreed');
      expect(find.byKey(const ValueKey('agent-task-not-sent-label')), findsNothing);
      expect(find.text('push to main'), findsOneWidget, reason: 'what they typed is still there');
    });
  });

  group('UX-002: the list keeps itself fresh and says when it is cut off', () {
    testWidgets('it reads again while a task is live, and stops once none is', (tester) async {
      var reads = 0;
      var status = 'running';
      final client = MockClient((request) async {
        if (request.method == 'GET' && request.url.path == '/api/v3/agents/tasks') {
          reads++;
          return http.Response(jsonEncode({'tasks': [_task('a', status)]}), 200);
        }
        return http.Response('{}', 200);
      });
      await tester.pumpWidget(_app(client));
      await tester.pumpAndSettle();
      final first = reads;

      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      expect(reads, greaterThan(first), reason: 'a running task is watched');

      status = 'succeeded';
      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      final settled = reads;
      expect(find.text('Done'), findsOneWidget);

      await tester.pump(const Duration(seconds: 15));
      await tester.pumpAndSettle();
      expect(reads, settled, reason: 'nothing live, so no more polling');
    });

    testWidgets('a full page says older tasks are not listed; a short one says nothing', (tester) async {
      var count = kAgentTaskListLimit;
      final client = MockClient((request) async => http.Response(
            jsonEncode({'tasks': [for (var i = 0; i < count; i++) _task('t$i', 'succeeded')]}), 200));
      await tester.pumpWidget(_app(client));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(find.byKey(const ValueKey('agent-tasks-cutoff-note')), 400,
          scrollable: find.byType(Scrollable).first);
      expect(find.text('Showing your 20 most recent tasks. Older ones are not listed here.'), findsOneWidget);

      count = 3;
      await tester.pumpWidget(const SizedBox());
      await tester.pumpWidget(_app(client));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('agent-tasks-cutoff-note')), findsNothing);
    });
  });

  group('UX-001: refusals are worded', () {
    testWidgets('each named reason has its own sentence; anything else is the generic text', (tester) async {
      late AppLocalizations l10n;
      await tester.pumpWidget(MaterialApp(
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Builder(builder: (context) {
          l10n = AppLocalizations.of(context)!;
          return const SizedBox();
        }),
      ));
      AuraApiError err(String code) =>
          AuraApiError(error: code, message: 'server words', retryable: false, statusCode: 409);

      expect(agentActionErrorText(l10n, err('plan_action_taken')), l10n.agentTaskErrPlanActionTaken);
      expect(agentActionErrorText(l10n, err('task_not_retryable')), l10n.agentTaskErrNotRetryable);
      expect(agentActionErrorText(l10n, err('approval_expired')), l10n.agentTaskErrApprovalExpired);
      expect(agentActionErrorText(l10n, err('idempotency_in_progress')), l10n.agentTaskErrInProgress);
      expect(agentActionErrorText(l10n, err('something_else')), isNot(l10n.agentTaskErrNotRetryable));
      expect(agentActionErrorText(l10n, err('something_else')), isNotEmpty);
    });
  });
}
