// Agent runs: follow a live run (`GET /agents/runs/{id}/logs?after_seq=`), cancel it
// (`POST /agents/runs/{id}/cancel`) and read the runs by day (`GET /agents/runs/timeline`).
//
// Contract from aura_core/api/agent_runs.py: `/logs` answers `{run_id, status, terminal, logs[],
// next_after_seq}` (the caller stops when `terminal` is true and `next_after_seq` is null); `/cancel`
// answers 202 (asked, ends at the next step), 200 `orphaned: true` (closed directly), or 409 with
// `details.reason` `already_finished` / `unavailable`. Real page, repository and AuraApiClient; the
// gateway is a MockClient.

import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/engineering/presentation/run_history_page.dart';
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
/// I/O that never completes under a widget test's fake clock).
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

Map<String, dynamic> _step(int seq, {String tool = 'read_file', String status = 'succeeded'}) => {
      'seq': seq,
      'iteration': 0,
      'phase': 'execute',
      'kind': 'tool',
      'status': status,
      'tool': tool,
      'created_at': '2026-11-20T10:00:0${seq}Z',
    };

Map<String, dynamic> _run(String id, String status, {int toolCalls = 1}) => {
      'id': id,
      'agent_id': 'engineer',
      'status': status,
      'created_at': '2026-11-20T10:00:00Z',
      'elapsed_s': 4.0,
      'iterations': 1,
      'plan_steps_total': 2,
      'plan_steps_succeeded': 1,
      'tool_calls': toolCalls,
      'tool_calls_ok': toolCalls,
      'tokens_used': 100,
      'goal_preview': 'fix the build',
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
        home: Scaffold(body: home),
      ),
    );

const _poll = Duration(seconds: 1);

Widget _sheet(http.Client client) => _app(const RunTimelineSheet(runId: 'r1', pollEvery: _poll), client);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('following a live run', () {
    late List<http.Request> requests;

    List<http.Request> logReads() => requests.where((r) => r.url.path.endsWith('/logs')).toList();

    testWidgets('reads the log after the last step it has, shows new steps, and stops when the run ends', (tester) async {
      requests = [];
      var timelineReads = 0;
      final pages = <Map<String, dynamic>>[
        {'run_id': 'r1', 'status': 'running', 'terminal': false, 'logs': [_step(2, tool: 'run_command')], 'next_after_seq': null},
        {'run_id': 'r1', 'status': 'completed', 'terminal': true, 'logs': [_step(3, tool: 'write_file')], 'next_after_seq': null},
      ];
      final client = MockClient((request) async {
        requests.add(request);
        if (request.url.path == '/api/v3/agents/runs/r1') {
          timelineReads++;
          // The first read is the running run; the one after it ended is the final state.
          return http.Response(
            jsonEncode({
              ..._run('r1', timelineReads == 1 ? 'running' : 'completed', toolCalls: timelineReads == 1 ? 1 : 3),
              'steps': [_step(1), if (timelineReads > 1) ...[_step(2, tool: 'run_command'), _step(3, tool: 'write_file')]],
            }),
            200,
          );
        }
        if (request.url.path == '/api/v3/agents/runs/r1/logs') return http.Response(jsonEncode(pages.removeAt(0)), 200);
        return http.Response('{}', 404);
      });

      await tester.pumpWidget(_sheet(client));
      await tester.pump();
      await tester.pump();

      expect(find.byKey(const ValueKey('run-live-status')), findsOneWidget);
      expect(tester.widget<Text>(find.byKey(const ValueKey('run-live-status'))).data, 'Following live');
      expect(find.byKey(const ValueKey('run-step-1')), findsOneWidget);
      expect(find.byKey(const ValueKey('run-step-2')), findsNothing, reason: 'not read yet');

      await tester.pump(_poll);
      await tester.pump();
      expect(logReads().first.url.queryParameters['after_seq'], '1', reason: 'passes the last seq it holds');
      expect(find.byKey(const ValueKey('run-step-2')), findsOneWidget);
      expect(tester.widget<Text>(find.byKey(const ValueKey('run-timeline-status'))).data, 'Running');

      await tester.pump(_poll);
      await tester.pump();
      expect(logReads().last.url.queryParameters['after_seq'], '2');
      expect(find.byKey(const ValueKey('run-step-3')), findsOneWidget);
      await tester.pump();
      await tester.pump();

      expect(tester.widget<Text>(find.byKey(const ValueKey('run-timeline-status'))).data, 'Completed');
      expect(find.byKey(const ValueKey('run-live-status')), findsNothing, reason: 'nothing left to follow');
      expect(find.byKey(const ValueKey('run-cancel')), findsNothing, reason: 'a finished run cannot be cancelled');
      expect(timelineReads, 2, reason: 'the finished run is read whole once more, for its final numbers');

      final readsWhenDone = logReads().length;
      await tester.pump(_poll * 5);
      expect(logReads().length, readsWhenDone, reason: 'polling stopped for good');
      expect(find.byKey(const ValueKey('run-step-1')), findsOneWidget, reason: 'the refresh kept what was on screen');
    });

    testWidgets('a page that says more is waiting is followed straight away', (tester) async {
      requests = [];
      final pages = <Map<String, dynamic>>[
        {'run_id': 'r1', 'status': 'running', 'terminal': false, 'logs': [_step(2)], 'next_after_seq': 2},
        {'run_id': 'r1', 'status': 'running', 'terminal': false, 'logs': [_step(3)], 'next_after_seq': null},
      ];
      final client = MockClient((request) async {
        requests.add(request);
        if (request.url.path == '/api/v3/agents/runs/r1') {
          return http.Response(jsonEncode({..._run('r1', 'running'), 'steps': [_step(1)]}), 200);
        }
        if (request.url.path == '/api/v3/agents/runs/r1/logs') {
          return http.Response(jsonEncode(pages.isEmpty ? {'run_id': 'r1', 'status': 'running', 'terminal': false, 'logs': [], 'next_after_seq': null} : pages.removeAt(0)), 200);
        }
        return http.Response('{}', 404);
      });

      await tester.pumpWidget(_sheet(client));
      await tester.pump();
      await tester.pump();
      await tester.pump(_poll);
      await tester.pump();
      await tester.pump();

      expect(logReads().map((r) => r.url.queryParameters['after_seq']).take(2), ['1', '2'],
          reason: 'the second page was read without waiting a poll interval');
      expect(find.byKey(const ValueKey('run-step-3')), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('pausing stops the reads, and following again resumes them', (tester) async {
      requests = [];
      final client = MockClient((request) async {
        requests.add(request);
        if (request.url.path == '/api/v3/agents/runs/r1') {
          return http.Response(jsonEncode({..._run('r1', 'running'), 'steps': [_step(1)]}), 200);
        }
        if (request.url.path == '/api/v3/agents/runs/r1/logs') {
          return http.Response(jsonEncode({'run_id': 'r1', 'status': 'running', 'terminal': false, 'logs': [], 'next_after_seq': null}), 200);
        }
        return http.Response('{}', 404);
      });

      await tester.pumpWidget(_sheet(client));
      await tester.pump();
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('run-live-toggle')));
      await tester.pump();
      expect(tester.widget<Text>(find.byKey(const ValueKey('run-live-status'))).data, 'Live updates paused');

      await tester.pump(_poll * 10);
      expect(logReads(), isEmpty, reason: 'paused before the first read');

      await tester.tap(find.byKey(const ValueKey('run-live-toggle')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 1));
      await tester.pump();
      expect(logReads(), isNotEmpty);
      expect(tester.widget<Text>(find.byKey(const ValueKey('run-live-status'))).data, 'Following live');

      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('a failed read stops following and says so, without touching the run', (tester) async {
      requests = [];
      final client = MockClient((request) async {
        requests.add(request);
        if (request.url.path == '/api/v3/agents/runs/r1') {
          return http.Response(jsonEncode({..._run('r1', 'running'), 'steps': [_step(1)]}), 200);
        }
        return http.Response(jsonEncode({'error': 'internal', 'message': 'boom', 'retryable': true}), 500);
      });

      await tester.pumpWidget(_sheet(client));
      await tester.pump();
      await tester.pump();
      await tester.pump(_poll);
      await tester.pump();
      await tester.pump();

      expect(tester.widget<Text>(find.byKey(const ValueKey('run-live-status'))).data,
          'Live updates stopped. The run itself is not affected.');
      final reads = logReads().length;
      await tester.pump(_poll * 10);
      expect(logReads().length, reads, reason: 'no retry loop against a failing server');
      expect(find.byKey(const ValueKey('run-step-1')), findsOneWidget);
    });

    testWidgets('a run that is already over is not followed and has no cancel button', (tester) async {
      requests = [];
      final client = MockClient((request) async {
        requests.add(request);
        if (request.url.path == '/api/v3/agents/runs/r1') {
          return http.Response(jsonEncode({..._run('r1', 'completed'), 'steps': [_step(1)]}), 200);
        }
        return http.Response('{}', 404);
      });

      await tester.pumpWidget(_sheet(client));
      await tester.pump();
      await tester.pump();
      await tester.pump(_poll * 5);

      expect(logReads(), isEmpty);
      expect(find.byKey(const ValueKey('run-live-status')), findsNothing);
      expect(find.byKey(const ValueKey('run-cancel')), findsNothing);
    });

    testWidgets('closing the sheet stops the reads', (tester) async {
      requests = [];
      final client = MockClient((request) async {
        requests.add(request);
        if (request.url.path == '/api/v3/agents/runs/r1') {
          return http.Response(jsonEncode({..._run('r1', 'running'), 'steps': [_step(1)]}), 200);
        }
        return http.Response(jsonEncode({'run_id': 'r1', 'status': 'running', 'terminal': false, 'logs': [], 'next_after_seq': null}), 200);
      });

      await tester.pumpWidget(_sheet(client));
      await tester.pump();
      await tester.pump();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(_poll * 10);
      expect(logReads(), isEmpty);
    });
  });

  group('cancelling a run', () {
    late List<http.Request> requests;

    MockClient gateway(http.Response Function() onCancel) {
      requests = [];
      return MockClient((request) async {
        requests.add(request);
        if (request.url.path == '/api/v3/agents/runs/r1') {
          return http.Response(jsonEncode({..._run('r1', 'running'), 'steps': [_step(1)]}), 200);
        }
        if (request.url.path == '/api/v3/agents/runs/r1/logs') {
          return http.Response(jsonEncode({'run_id': 'r1', 'status': 'running', 'terminal': false, 'logs': [], 'next_after_seq': null}), 200);
        }
        if (request.url.path == '/api/v3/agents/runs/r1/cancel') return onCancel();
        return http.Response('{}', 404);
      });
    }

    Future<void> openAndConfirm(WidgetTester tester, http.Client client) async {
      await tester.pumpWidget(_sheet(client));
      await tester.pump();
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('run-cancel')));
      await tester.pumpAndSettle(const Duration(milliseconds: 100));
      expect(find.text('Cancel this run?'), findsOneWidget, reason: 'asks before stopping anything');
    }

    testWidgets('declining sends nothing', (tester) async {
      final client = gateway(() => http.Response('{}', 202));
      await openAndConfirm(tester, client);
      await tester.tap(find.text('Keep running'));
      await tester.pumpAndSettle(const Duration(milliseconds: 100));
      expect(requests.where((r) => r.url.path.endsWith('/cancel')), isEmpty);
      expect(find.byKey(const ValueKey('run-cancel')), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('202: says the stop was requested, hides the button, keeps following', (tester) async {
      final client = gateway(() => http.Response(
          jsonEncode({'id': 'r1', 'status': 'cancel_requested', 'current_status': 'running', 'effective': 'at the next step boundary'}),
          202));
      await openAndConfirm(tester, client);
      await tester.tap(find.byKey(const ValueKey('run-cancel-confirm')));
      await tester.pump();
      await tester.pump();
      await tester.pump();

      final cancel = requests.singleWhere((r) => r.url.path.endsWith('/cancel'));
      expect(cancel.method, 'POST');
      expect(find.text('Stop requested. The run ends at its next step.'), findsOneWidget);
      expect(find.byKey(const ValueKey('run-cancel')), findsNothing, reason: 'cannot be asked twice');
      expect(tester.widget<Text>(find.byKey(const ValueKey('run-live-status'))).data, 'Following live');
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('409 already_finished: tells the person and re-reads the run', (tester) async {
      final client = gateway(() => http.Response(
          jsonEncode({
            'error': 'conflict',
            'message': 'this run already finished (completed)',
            'retryable': false,
            'details': {'reason': 'already_finished', 'status': 'completed'},
          }),
          409));
      await openAndConfirm(tester, client);
      final before = requests.where((r) => r.url.path == '/api/v3/agents/runs/r1').length;
      await tester.tap(find.byKey(const ValueKey('run-cancel-confirm')));
      await tester.pump();
      await tester.pump();
      await tester.pump();

      expect(find.text('This run had already finished.'), findsOneWidget);
      expect(requests.where((r) => r.url.path == '/api/v3/agents/runs/r1').length, greaterThan(before));
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('200 orphaned: says the run was closed', (tester) async {
      final client = gateway(() => http.Response(jsonEncode({'id': 'r1', 'status': 'cancelled', 'orphaned': true}), 200));
      await openAndConfirm(tester, client);
      await tester.tap(find.byKey(const ValueKey('run-cancel-confirm')));
      await tester.pump();
      await tester.pump();
      await tester.pump();
      expect(find.text('This run had lost its worker. It is closed now.'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('409 unavailable: says the server cannot cancel, and leaves the button', (tester) async {
      final client = gateway(() => http.Response(
          jsonEncode({
            'error': 'conflict',
            'message': 'runs cannot be cancelled on this deployment',
            'retryable': false,
            'details': {'reason': 'unavailable'},
          }),
          409));
      await openAndConfirm(tester, client);
      await tester.tap(find.byKey(const ValueKey('run-cancel-confirm')));
      await tester.pump();
      await tester.pump();
      await tester.pump();
      expect(find.text('This server cannot cancel runs.'), findsOneWidget);
      expect(find.byKey(const ValueKey('run-cancel')), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('any other refusal is shown as the failure it is', (tester) async {
      final client = gateway(() => http.Response(
          jsonEncode({'error': 'not_found', 'message': 'run not found', 'retryable': false}), 404));
      await openAndConfirm(tester, client);
      await tester.tap(find.byKey(const ValueKey('run-cancel-confirm')));
      await tester.pump();
      await tester.pump();
      await tester.pump();
      expect(find.byType(SnackBar), findsOneWidget);
      expect(find.byKey(const ValueKey('run-cancel')), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });
  });

  group('runs by day', () {
    MockClient gateway({bool empty = false}) => MockClient((request) async {
          if (request.url.path == '/api/v3/agents/runs/search') {
            return http.Response(
              jsonEncode({
                'query': '',
                'total_matches': 0,
                'runs': [],
                'search_scope': {'goal_text_searchable': false, 'note': ''},
              }),
              200,
            );
          }
          if (request.url.path == '/api/v3/agents/runs/timeline') {
            return http.Response(
              jsonEncode({
                'days': empty
                    ? []
                    : [
                        {
                          'date': '2026-11-20',
                          'runs': 2,
                          'by_status': {'completed': 1, 'failed': 1},
                          'tool_calls': 7,
                          'tool_calls_ok': 6,
                          'elapsed_s': 30.0,
                          'tokens_used': 1200,
                          'items': [
                            {'id': 'r-a', 'agent': 'engineer', 'status': 'completed', 'created_at': '2026-11-20T10:00:00Z', 'elapsed_s': 10.0, 'goal_preview': 'add a health check'},
                            {'id': 'r-b', 'agent': 'engineer', 'status': 'failed', 'created_at': '2026-11-20T09:00:00Z', 'elapsed_s': 20.0},
                          ],
                        },
                      ],
                'totals': {'runs': empty ? 0 : 2},
              }),
              200,
            );
          }
          if (request.url.path == '/api/v3/agents/runs/r-a') {
            return http.Response(jsonEncode({..._run('r-a', 'completed'), 'steps': [_step(1)]}), 200);
          }
          return http.Response('{}', 404);
        });

    testWidgets('the switch shows each day with its counts, and a run opens its timeline', (tester) async {
      await tester.pumpWidget(_app(const RunHistoryPage(), gateway()));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('run-days')), findsNothing, reason: 'the list is the default view');

      await tester.tap(find.text('By day'));
      await tester.pumpAndSettle();

      expect(find.byKey(const ValueKey('run-day-2026-11-20')), findsOneWidget);
      expect(find.text('2 runs · 7 tool calls · 1200 tokens'), findsOneWidget);
      expect(find.text('Completed 1 · Failed 1'), findsOneWidget);
      expect(find.text('add a health check'), findsOneWidget);
      expect(find.byKey(const ValueKey('run-search-button')), findsNothing, reason: 'search belongs to the list view');

      await tester.tap(find.byKey(const ValueKey('run-day-item-r-a')));
      await tester.pumpAndSettle();
      expect(find.text('Run timeline'), findsOneWidget);
      expect(find.byKey(const ValueKey('run-step-1')), findsOneWidget);
    });

    testWidgets('no runs in the window is an empty state, not an error', (tester) async {
      await tester.pumpWidget(_app(const RunHistoryPage(), gateway(empty: true)));
      await tester.pumpAndSettle();
      await tester.tap(find.text('By day'));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('run-days-empty')), findsOneWidget);
      expect(find.text('No runs in the last 14 days'), findsOneWidget);
    });

    testWidgets('switching back to Runs returns to the search list', (tester) async {
      await tester.pumpWidget(_app(const RunHistoryPage(), gateway()));
      await tester.pumpAndSettle();
      await tester.tap(find.text('By day'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Runs'));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('run-search-button')), findsOneWidget);
      expect(find.byKey(const ValueKey('run-days')), findsNothing);
    });
  });
}
