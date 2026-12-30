// Background sub-tasks (ADR-040): `GET /agents/subtasks`, `GET /agents/subtasks/{id}` and
// `POST /agents/subtasks/{id}/cancel`.
//
// Contract from aura_core/api/v3.py (`_subtask_view`): a task is
// `{agent_task_id, agent, status, subtask, created_at, finished_at (epoch seconds, null while it
// runs), cancel_requested, result?, error?}`; the list is `{tasks: [...]}`; every route answers 404
// when the feature is off, and for a task that expired or is not the caller's; cancelling a finished
// task returns it unchanged. Real pages, repository and AuraApiClient; the gateway is a MockClient.

import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/engineering/data/background_subtasks_repository.dart';
import 'package:aura_client/features/engineering/presentation/background_subtask_sheet.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Token extends TokenManager {
  _Token(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt';
}

/// Hands each request straight to the MockClient (the real client's attestation lookup does platform
/// I/O that never completes under a widget test's fake clock; its wire behaviour is covered by
/// `client_contract_fixes_test.dart`).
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

Map<String, dynamic> _task(
  String id,
  String status, {
  String agent = 'researcher',
  String subtask = 'Summarise the incident reports',
  bool cancelRequested = false,
  String? result,
  String? error,
  double? finishedAt,
}) =>
    {
      'agent_task_id': id,
      'agent': agent,
      'status': status,
      'subtask': subtask,
      'created_at': 1796000000.0,
      'finished_at': finishedAt,
      'cancel_requested': cancelRequested,
      'result': ?result,
      'error': ?error,
    };

Widget _app(Widget home, http.Client client, {Locale locale = const Locale('en')}) => ProviderScope(
      retry: (_, _) => null,
      overrides: [
        tokenManagerProvider.overrideWith((ref) => _Token(ref)),
        auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, client)),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        locale: locale,
        home: home,
      ),
    );

/// A row that opens [task], as the lists of the desktop app do.
Widget _opens(Map<String, dynamic> task, Duration poll) => Scaffold(
      body: Builder(
        builder: (context) => TextButton(
          key: ValueKey('bg-task-${task['agent_task_id']}'),
          onPressed: () => showBackgroundSubtask(context, BackgroundSubtask.tryParse(task)!, pollEvery: poll),
          child: const Text('open'),
        ),
      ),
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('BackgroundSubtasksRepository', () {
    late ProviderContainer container;
    late List<http.Request> seen;

    BackgroundSubtasksRepository repoAnswering(http.Response Function(http.Request) answer) {
      seen = [];
      container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _Token(ref)),
        auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, MockClient((request) async {
              seen.add(request);
              return answer(request);
            }))),
      ]);
      addTearDown(container.dispose);
      return container.read(backgroundSubtasksRepositoryProvider);
    }

    test('lists tasks with their fields, times as epoch seconds, and skips an unusable row', () async {
      final repo = repoAnswering((_) => http.Response(
          jsonEncode({
            'tasks': [
              _task('t1', 'succeeded', result: 'Done: 3 reports', finishedAt: 1796000100.0),
              {'agent': 'no id'},
              _task('t2', 'failed', error: 'deadline exceeded (900s)'),
            ],
          }),
          200));
      final list = await repo.list(limit: 10);
      expect(seen.single.url.path, '/api/v3/agents/subtasks');
      expect(seen.single.url.queryParameters['limit'], '10');
      expect(list.available, isTrue);
      expect(list.tasks.map((t) => t.id), ['t1', 't2']);
      final first = list.tasks.first;
      expect(first.result, 'Done: 3 reports');
      expect(first.createdAt!.toUtc(), DateTime.utc(2026, 11, 30, 0, 53, 20));
      expect(first.finishedAt, isNotNull);
      expect(list.tasks.last.error, contains('deadline'));
      expect(list.tasks.last.isFailed, isTrue);
      expect(list.hasActive, isFalse);
    });

    test('a 404 (feature off) is "unavailable", not an error', () async {
      final repo = repoAnswering((_) =>
          http.Response(jsonEncode({'error': 'not_found', 'message': 'background delegation is not enabled'}), 404));
      final list = await repo.list();
      expect(list.available, isFalse);
      expect(list.tasks, isEmpty);
    });

    test('a server error is thrown, not hidden as unavailable', () async {
      final repo = repoAnswering((_) => http.Response(jsonEncode({'error': 'internal'}), 500));
      await expectLater(repo.list(), throwsA(anything));
    });

    test('get reads one task and answers null for 404', () async {
      final repo = repoAnswering((request) => request.url.path.endsWith('/gone')
          ? http.Response(jsonEncode({'error': 'not_found'}), 404)
          : http.Response(jsonEncode(_task('t 1', 'running')), 200));
      final one = await repo.get('t 1');
      expect(seen.last.url.toString(), endsWith('/api/v3/agents/subtasks/t%201'));
      expect(one!.isActive, isTrue);
      expect(await repo.get('gone'), isNull);
    });

    test('cancel posts to the task and returns it as the server now has it', () async {
      final repo = repoAnswering((_) => http.Response(jsonEncode(_task('t1', 'running', cancelRequested: true)), 200));
      final updated = await repo.cancel('t1');
      expect(seen.single.method, 'POST');
      expect(seen.single.url.path, '/api/v3/agents/subtasks/t1/cancel');
      expect(updated.cancelRequested, isTrue);
      expect(updated.isActive, isTrue);
    });
  });

  group('one background task, opened from the desktop app\'s lists', () {
    const poll = Duration(seconds: 1);






    testWidgets('opens a task, shows its answer, and offers no Cancel for a finished one', (tester) async {
      final done = _task('t2', 'succeeded', result: 'Three reports, two open.', finishedAt: 1796000100.0);
      final client = MockClient((request) async => request.url.path == '/api/v3/agents/subtasks'
          ? http.Response(jsonEncode({'tasks': [done]}), 200)
          : http.Response(jsonEncode(done), 200));
      await tester.pumpWidget(_app(_opens(done, poll), client));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('bg-task-t2')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('bg-task-result')), findsOneWidget);
      expect(find.text('Three reports, two open.'), findsOneWidget);
      expect(find.byKey(const ValueKey('bg-task-cancel')), findsNothing);
    });

    testWidgets('cancels a running task after confirmation', (tester) async {
      final posts = <String>[];
      var cancelled = false;
      final client = MockClient((request) async {
        if (request.method == 'POST') {
          posts.add(request.url.path);
          cancelled = true;
          return http.Response(jsonEncode(_task('t1', 'cancelled', error: 'cancelled', finishedAt: 1796000200.0)), 200);
        }
        final task = cancelled
            ? _task('t1', 'cancelled', error: 'cancelled', finishedAt: 1796000200.0)
            : _task('t1', 'running');
        return http.Response(
            request.url.path == '/api/v3/agents/subtasks' ? jsonEncode({'tasks': [task]}) : jsonEncode(task), 200);
      });
      await tester.pumpWidget(_app(_opens(_task('t1', 'running'), poll), client));
      await tester.pumpAndSettle(const Duration(milliseconds: 100));
      await tester.tap(find.byKey(const ValueKey('bg-task-t1')));
      await tester.pumpAndSettle(const Duration(milliseconds: 100));

      await tester.tap(find.byKey(const ValueKey('bg-task-cancel')));
      await tester.pumpAndSettle(const Duration(milliseconds: 100));
      // Nothing is sent until the person confirms.
      expect(posts, isEmpty);
      await tester.tap(find.byKey(const ValueKey('bg-task-cancel-confirm')));
      await tester.pumpAndSettle(const Duration(milliseconds: 100));

      expect(posts, ['/api/v3/agents/subtasks/t1/cancel']);
      expect(find.text('Task cancelled.'), findsOneWidget);
      expect(find.byKey(const ValueKey('bg-task-cancel')), findsNothing);
      expect(find.byKey(const ValueKey('bg-task-status')), findsOneWidget);
      expect(tester.widget<Text>(find.byKey(const ValueKey('bg-task-status'))).data, 'Cancelled');
    });

    testWidgets('a cancel that only set the flag shows "stop requested" and no second button', (tester) async {
      final client = MockClient((request) async {
        if (request.method == 'POST') {
          return http.Response(jsonEncode(_task('t1', 'running', cancelRequested: true)), 200);
        }
        final task = _task('t1', 'running');
        return http.Response(
            request.url.path == '/api/v3/agents/subtasks' ? jsonEncode({'tasks': [task]}) : jsonEncode(task), 200);
      });
      await tester.pumpWidget(_app(_opens(_task('t1', 'running'), poll), client));
      await tester.pumpAndSettle(const Duration(milliseconds: 100));
      await tester.tap(find.byKey(const ValueKey('bg-task-t1')));
      await tester.pumpAndSettle(const Duration(milliseconds: 100));
      await tester.tap(find.byKey(const ValueKey('bg-task-cancel')));
      await tester.pumpAndSettle(const Duration(milliseconds: 100));
      await tester.tap(find.byKey(const ValueKey('bg-task-cancel-confirm')));
      await tester.pump(const Duration(milliseconds: 100));
      await tester.pump(const Duration(milliseconds: 100));

      expect(find.byKey(const ValueKey('bg-task-stopping')), findsOneWidget);
      expect(find.byKey(const ValueKey('bg-task-cancel')), findsNothing);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('a task that expired says so', (tester) async {
      final client = MockClient((request) async => request.url.path == '/api/v3/agents/subtasks'
          ? http.Response(jsonEncode({'tasks': [_task('t1', 'succeeded', result: 'old answer')]}), 200)
          : http.Response(jsonEncode({'error': 'not_found'}), 404));
      await tester.pumpWidget(_app(_opens(_task('t1', 'succeeded', result: 'old answer'), poll), client));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('bg-task-t1')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('bg-task-gone')), findsOneWidget);
      // What was already on screen stays.
      expect(find.text('old answer'), findsOneWidget);
    });

  });
}
