// Gaps closed against the backend audit (agents / engineering):
//  * run detail shows why a run stopped (`stop_reason`, `exhausted_budget`, `retry_of` of
//    `GET /agents/runs/{id}`, aura_core/domain/agent_runs.py);
//  * `GET /host/status` (aura_core/api/engineering_ops.py): connected but not answering;
//  * `GET /remote/sessions/{id}/files` (aura_core/api/remote_control.py): rows are
//    `{path, added, removed, changed_at}` with no workspace state.
// Real repositories and AuraApiClient; the gateway is a MockClient.

import 'dart:convert';

import 'package:aura_client/core/ai/engineer/host_status_client.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/engineering/data/engineer_file_repository.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/features/engineering/data/run_history_repository.dart';
import 'package:aura_client/features/engineering/presentation/computers_page.dart';
import 'package:aura_client/features/engineering/presentation/run_timeline_sheet.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Token extends TokenManager {
  _Token(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt';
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

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

Widget _app(Widget home, List<Override> overrides) => ProviderScope(
      retry: (_, _) => null,
      overrides: [
        tokenManagerProvider.overrideWith((ref) => _Token(ref)),
        ...overrides,
      ],
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: home),
      ),
    );

Map<String, dynamic> _run(String status, {Map<String, dynamic> extra = const {}}) => {
      'id': 'r1',
      'agent_id': 'engineer',
      'status': status,
      'created_at': '2026-11-20T10:00:00Z',
      'elapsed_s': 4.0,
      'iterations': 6,
      'plan_steps_total': 2,
      'plan_steps_succeeded': 1,
      'tool_calls': 3,
      'tool_calls_ok': 2,
      'tokens_used': 100,
      'goal_preview': 'fix the build',
      'steps': const [],
      ...extra,
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('run detail: why it stopped', () {
    Future<void> open(WidgetTester tester, Map<String, dynamic> run) async {
      final client = MockClient((request) async {
        if (request.url.path == '/api/v3/agents/runs/r1') return http.Response(jsonEncode(run), 200);
        return http.Response('{}', 404);
      });
      await tester.pumpWidget(_app(
        const RunTimelineSheet(runId: 'r1'),
        [auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, client))],
      ));
      await tester.pump();
      await tester.pump();
    }

    test('stop_reason, exhausted_budget and retry_of are parsed; empty strings are null', () {
      final run = AgentRunSummary.fromJson(_run('budget_exhausted', extra: {
        'stop_reason': 'budget',
        'exhausted_budget': 'iterations',
        'retry_of': 'r0',
      }));
      expect((run.stopReason, run.exhaustedBudget, run.retryOf), ('budget', 'iterations', 'r0'));
      final plain = AgentRunSummary.fromJson(_run('completed', extra: {'stop_reason': '', 'exhausted_budget': null}));
      expect((plain.stopReason, plain.exhaustedBudget, plain.retryOf), (null, null, null));
    });

    testWidgets('a run that ran out of budget says which budget and why it stopped', (tester) async {
      await open(tester, _run('budget_exhausted', extra: {'stop_reason': 'budget', 'exhausted_budget': 'iterations', 'retry_of': 'r0'}));
      expect(find.byKey(const ValueKey('run-stop-info')), findsOneWidget);
      expect(find.text(_en.runStopReason('budget')), findsOneWidget);
      expect(find.text(_en.runBudgetExhausted('iterations')), findsOneWidget);
      expect(find.text(_en.runRetryOf('r0')), findsOneWidget);
    });

    testWidgets('a run with nothing to report shows no stop block', (tester) async {
      await open(tester, _run('completed'));
      expect(find.byKey(const ValueKey('run-timeline-status')), findsOneWidget);
      expect(find.byKey(const ValueKey('run-stop-info')), findsNothing);
    });
  });

  group('GET /host/status', () {
    test('a connected daemon that did not answer is connectedButSilent', () {
      final silent = HostStatus.fromJson({
        'connected': true,
        'daemons': [
          {'kind': 'desktop', 'connected': true, 'reachable': false, 'remote_control': null, 'device_id': 'dev1', 'protocol': 3},
        ],
      });
      expect((silent.connected, silent.reachable, silent.connectedButSilent), (true, false, true));
      expect((silent.deviceId, silent.protocol, silent.remoteControl), ('dev1', 3, null));
    });

    test('an answering daemon and a missing daemon are not silent', () {
      final ok = HostStatus.fromJson({
        'connected': true,
        'daemons': [
          {'connected': true, 'reachable': true, 'remote_control': true, 'device_id': '', 'protocol': null},
        ],
      });
      expect((ok.connectedButSilent, ok.remoteControl, ok.deviceId, ok.protocol), (false, true, null, null));
      final none = HostStatus.fromJson({'connected': false, 'daemons': []});
      expect((none.connected, none.connectedButSilent), (false, false));
    });

    test('the client reads GET /api/v3/host/status', () async {
      late http.Request seen;
      final container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _Token(ref)),
        auraApiClientProvider.overrideWith((ref) => _DirectApi(
              ref,
              MockClient((request) async {
                seen = request;
                return http.Response(jsonEncode({'connected': false, 'daemons': []}), 200);
              }),
            )),
      ]);
      addTearDown(container.dispose);
      final status = await container.read(hostStatusProvider.future);
      expect((seen.method, seen.url.path), ('GET', '/api/v3/host/status'));
      expect(status.connected, false);
    });

    Future<void> openRemoteControl(WidgetTester tester, HostStatus status) async {
      await tester.pumpWidget(ProviderScope(
        overrides: [
          hostDevicesRepositoryProvider.overrideWithValue(_Devices()),
          desktopSignInsProvider.overrideWith((ref) async => const []),
          hostStatusProvider.overrideWith((ref) async => status),
        ],
        child: const MaterialApp(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: ComputersPage(),
        ),
      ));
      await tester.pumpAndSettle();
    }

    testWidgets('Remote Control warns when a computer is connected but not answering', (tester) async {
      await openRemoteControl(tester, const HostStatus(connected: true, reachable: false));
      expect(find.byKey(const Key('rc-silent')), findsOneWidget);
      expect(find.text(_en.engineerRcSilent), findsOneWidget);
    });

    testWidgets('Remote Control says nothing extra when the computer answers', (tester) async {
      await openRemoteControl(tester, const HostStatus(connected: true));
      expect(find.byKey(const Key('rc-silent')), findsNothing);
    });
  });

  group('GET /remote/sessions/{id}/files', () {
    test('rows become changed files; the list has no workspace state', () async {
      late http.Request seen;
      final container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _Token(ref)),
        auraApiClientProvider.overrideWith((ref) => _DirectApi(
              ref,
              MockClient((request) async {
                seen = request;
                return http.Response(
                  jsonEncode({
                    'files': [
                      {'path': 'a.py', 'added': 4, 'removed': 1, 'changed_at': '2026-12-01T10:00:00Z'},
                      {'path': '', 'added': 1},
                      {'added': 2},
                    ],
                  }),
                  200,
                );
              }),
            )),
      ]);
      addTearDown(container.dispose);
      final repo = container.read(engineerFileRepositoryProvider);
      final list = await repo.ideChangedFiles('s 1');
      expect(seen.url.path, '/api/v3/remote/sessions/s%201/files');
      expect(list.files.map((f) => (f.path, f.added, f.removed)), [('a.py', 4, 1)]);
      expect((list.workspaceState, list.truncated), ('ready', false));
    });
  });
}

class _Devices implements HostDevicesRepository {
  @override
  Future<PairedComputers> list() async => const PairedComputers(computers: []);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}
