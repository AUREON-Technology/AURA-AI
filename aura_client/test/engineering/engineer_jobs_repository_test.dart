// ADR-085: the Jobs panel's REST routes. Each carries the Engineer chat's session, workspace and
// computer; a stop is a keyed write; a 404 (an older server, or a workspace without background
// commands) reads as "none", never as an error.
import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/engineering/data/engineer_jobs_repository.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _StubTokenManager extends TokenManager {
  _StubTokenManager(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

const _scope = EngineerJobsScope(sessionId: 'conv-1', workspaceRoot: '/home/me/app', hostDeviceId: 'dev-9');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late List<http.Request> requests;

  EngineerJobsRepository repo(http.Response Function(http.Request r) answer) {
    requests = [];
    final client = MockClient((r) async {
      requests.add(r);
      return answer(r);
    });
    final container = ProviderContainer(overrides: [
      tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
      auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: client)),
    ]);
    addTearDown(container.dispose);
    return container.read(engineerJobsRepositoryProvider);
  }

  test('list: GET /engineering/jobs with the scope, parsed', () async {
    final jobs = await repo((_) => http.Response(
          jsonEncode({
            'jobs': [
              {'id': 'j0123456789', 'running': true, 'exit_code': null, 'output_chars': 120, 'command': 'npm run dev'},
              {'id': 'j1', 'running': false, 'exit_code': 1, 'output_chars': 0, 'command': 'pytest'},
            ],
            'limit': 3,
          }),
          200,
        )).list(_scope);
    final r = requests.single;
    expect(r.method, 'GET');
    expect(r.url.path, '/api/v3/engineering/jobs');
    expect(r.url.queryParameters, {'session_id': 'conv-1', 'workspace_root': '/home/me/app', 'host_device_id': 'dev-9'});
    expect(r.headers['Idempotency-Key'], isNull);
    expect(jobs.supported, isTrue);
    expect(jobs.limit, 3);
    expect(jobs.jobs.map((j) => j.id), ['j0123456789', 'j1']);
    expect(jobs.jobs.first.running, isTrue);
    expect(jobs.jobs.first.outputChars, 120);
    expect(jobs.jobs.last.exitCode, 1);
    expect(jobs.running.map((j) => j.id), ['j0123456789']);
  });

  test('a scope without a workspace or device leaves them out of the query', () async {
    await repo((_) => http.Response('{"jobs":[]}', 200)).list(const EngineerJobsScope(sessionId: 's'));
    expect(requests.single.url.queryParameters, {'session_id': 's'});
  });

  test('output: GET /engineering/jobs/{id}/output from the offset', () async {
    final out = await repo((_) => http.Response(
          jsonEncode({
            'job_id': 'j1',
            'running': true,
            'exit_code': null,
            'offset': 10,
            'next_offset': 15,
            'total_chars': 15,
            'output': 'hello',
          }),
          200,
        )).output('j1', _scope, offset: 10);
    final r = requests.single;
    expect(r.method, 'GET');
    expect(r.url.path, '/api/v3/engineering/jobs/j1/output');
    expect(r.url.queryParameters['offset'], '10');
    expect(r.url.queryParameters['session_id'], 'conv-1');
    expect(out!.output, 'hello');
    expect(out.nextOffset, 15);
    expect(out.running, isTrue);
  });

  test('stop: POST /engineering/jobs/{id}/stop with an Idempotency-Key', () async {
    final stop = await repo((_) => http.Response('{"job_id":"j1","stopped":true,"exit_code":143}', 200)).stop('j1', _scope);
    final r = requests.single;
    expect(r.method, 'POST');
    expect(r.url.path, '/api/v3/engineering/jobs/j1/stop');
    expect(r.url.queryParameters['workspace_root'], '/home/me/app');
    expect(r.headers['Idempotency-Key'], isNotNull);
    expect(stop!.stopped, isTrue);
    expect(stop.exitCode, 143);
  });

  test('a 404 is "none": an empty unsupported list, and no output or stop', () async {
    final r = repo((_) => http.Response('{"detail":"Not Found"}', 404));
    final list = await r.list(_scope);
    expect(list.supported, isFalse);
    expect(list.jobs, isEmpty);
    expect(await r.output('j1', _scope), isNull);
    expect(await r.stop('j1', _scope), isNull);
  });

  test('any other failure is an error', () async {
    final r = repo((_) => http.Response('{"error":"internal"}', 500));
    expect(r.list(_scope), throwsA(isA<AuraApiError>()));
  });
}
