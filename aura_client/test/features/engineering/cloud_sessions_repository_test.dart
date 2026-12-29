// WP-09: the client halves of /cloud/sessions, the cloud consent notice and the server-run turn,
// against a mock http client (no network).
import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/engineering/data/cloud_execution.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _StubTokenManager extends TokenManager {
  _StubTokenManager(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

final _session = {
  'session_id': 'abc',
  'repo': 'acme/api',
  'title': '',
  'status': 'running',
  'created_at': '2026-12-06T10:00:00+00:00',
  'updated_at': '2026-12-06T10:00:00+00:00',
  'last_activity_at': '2026-12-06T10:00:00+00:00',
  'archived_at': null,
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late List<http.Request> requests;

  ProviderContainer containerWith(Future<http.Response> Function(http.Request) respond) {
    requests = [];
    final mock = MockClient((request) async {
      requests.add(request);
      return respond(request);
    });
    final container = ProviderContainer(overrides: [
      tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
      auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: mock)),
      cloudRunsClientProvider.overrideWith((ref) => CloudRunsClient(ref, httpClient: mock)),
    ]);
    addTearDown(container.dispose);
    return container;
  }

  group('CloudExecution', () {
    test('no block (an older server) is unknown and not available', () {
      final e = CloudExecution.fromJson(null);
      expect(e.known, isFalse);
      expect(e.cloudAvailable, isFalse);
      expect(CloudExecution.fromJson('nonsense').known, isFalse);
    });

    test('reads every field the server sends', () {
      final e = CloudExecution.fromJson({
        'cloud_available': false,
        'reason': 'github_not_connected',
        'customer': true,
        'consent_required': null,
        'github_connected': false,
        'hours_left': 12,
      });
      expect(e.known, isTrue);
      expect(e.cloudAvailable, isFalse);
      expect(e.reason, 'github_not_connected');
      expect(e.customer, isTrue);
      expect(e.consentRequired, isNull);
      expect(e.githubConnected, isFalse);
      expect(e.hoursLeft, 12.0);
    });

    test('available means the server said so, nothing else', () {
      expect(CloudExecution.fromJson({'cloud_available': true, 'reason': null}).cloudAvailable, isTrue);
      expect(CloudExecution.fromJson({'reason': null}).cloudAvailable, isFalse);
    });
  });

  group('the session\'s model and permission mode', () {
    Future<Map<String, dynamic>> bodyWith(Map<String, Object> saved) async {
      SharedPreferences.setMockInitialValues(saved);
      final container = containerWith((r) async => http.Response('', 200, headers: {'x-run-id': 'r1'}));
      await container.read(cloudRunsClientProvider).start(sessionId: 's1', message: 'Go');
      return jsonDecode(requests.single.body) as Map<String, dynamic>;
    }

    test('go with the turn', () async {
      final body = await bodyWith({
        'chat.permission_mode.s1': 'edits', 'chat.model_choice.s1': jsonEncode({'model': 'sonnet', 'name': 'Sonnet'}),
      });
      expect((body['permission_mode'], body['model'], body['detach']), ('edits', 'sonnet', true));
    });

    test('with none chosen the server applies its own', () async {
      final body = await bodyWith({});
      expect(body.containsKey('permission_mode'), isFalse);
      expect(body.containsKey('model'), isFalse);
    });

    test('Auto is Ask first: automatic approval does not apply on AURA\'s servers', () async {
      expect((await bodyWith({'chat.permission_mode.s1': 'auto'}))['permission_mode'], 'ask');
    });
  });

  test('the running turn of a session is read, and a shape that names none is no turn', () {
    expect(CloudSession.fromJson({..._session, 'run': {'run_id': 'r1', 'status': 'running'}}).run?.isRunning, isTrue);
    for (final run in [null, 'x', <String, dynamic>{}, {'status': 'running'}]) {
      expect(CloudSession.fromJson({..._session, 'run': run}).run, isNull);
    }
  });

  group('CloudSessionsClient', () {
    test('create POSTs repo and title with the JWT; a 201 is created, a 200 is the existing one', () async {
      final container = containerWith((r) async =>
          http.Response(jsonEncode({..._session, 'created': r.headers['x-n'] == null}), 201));
      final fresh = await container.read(cloudSessionsClientProvider).create('acme/api');
      expect(requests.single.method, 'POST');
      expect(requests.single.url.path, '/api/v3/cloud/sessions');
      expect(requests.single.headers['Authorization'], 'Bearer jwt-test');
      expect(jsonDecode(requests.single.body), {'repo': 'acme/api', 'title': ''});
      expect(fresh.sessionId, 'abc');
      expect(fresh.created, isTrue);

      final again = containerWith((_) async => http.Response(jsonEncode({..._session, 'created': false}), 200));
      expect((await again.read(cloudSessionsClientProvider).create('acme/api')).created, isFalse);
    });

    test('list, get, archive and delete use the documented routes', () async {
      final container = containerWith((r) async {
        if (r.method == 'GET' && r.url.path.endsWith('/sessions')) {
          return http.Response(jsonEncode({'sessions': [_session]}), 200);
        }
        if (r.method == 'DELETE') return http.Response(jsonEncode({'deleted': true, 'session_id': 'abc'}), 200);
        return http.Response(jsonEncode({..._session, 'text': 'hi', 'events': [{'k': 1}]}), 200);
      });
      final client = container.read(cloudSessionsClientProvider);
      expect((await client.list()).single.repo, 'acme/api');
      final got = await client.get('abc');
      expect(got.text, 'hi');
      expect(got.events.single['k'], 1);
      await client.archive('abc');
      await client.delete('abc');
      expect(requests.map((r) => '${r.method} ${r.url.path}'), [
        'GET /api/v3/cloud/sessions',
        'GET /api/v3/cloud/sessions/abc',
        'POST /api/v3/cloud/sessions/abc/archive',
        'DELETE /api/v3/cloud/sessions/abc',
      ]);
    });

    test('a 404 (off, or someone else\'s id) is a typed error, not a crash', () async {
      final container = containerWith((_) async =>
          http.Response(jsonEncode({'error': 'not_found', 'message': 'not found', 'retryable': false}), 404));
      await expectLater(
        container.read(cloudSessionsClientProvider).get('nope'),
        throwsA(isA<AuraApiError>().having((e) => e.statusCode, 'status', 404)),
      );
    });
  });

  group('CloudConsentClient', () {
    test('fetch reads the notice facts; a missing placeholder flag reads as placeholder', () async {
      final container = containerWith((_) async => http.Response(
          jsonEncode({'accepted': false, 'current_version': 'v1', 'notice_key': 'k'}), 200));
      final consent = await container.read(cloudConsentClientProvider).fetch();
      expect(requests.single.url.path, '/api/v3/engineering/cloud-consent');
      expect(consent.accepted, isFalse);
      expect(consent.noticeIsPlaceholder, isTrue);
    });

    test('accept POSTs the version; the 409 becomes a version mismatch', () async {
      final ok = containerWith((_) async => http.Response(
          jsonEncode({'accepted': true, 'current_version': 'v1', 'notice_key': 'k', 'notice_is_placeholder': false}),
          200));
      expect((await ok.read(cloudConsentClientProvider).accept('v1')).accepted, isTrue);
      expect(jsonDecode(requests.single.body), {'notice_version': 'v1'});

      final stale = containerWith((_) async => http.Response(
          jsonEncode({
            'error': 'consent_version_mismatch',
            'message': 'older',
            'retryable': false,
            'details': {'current_version': 'v2'},
          }),
          409));
      await expectLater(
        stale.read(cloudConsentClientProvider).accept('v1'),
        throwsA(isA<CloudConsentVersionMismatch>().having((e) => e.currentVersion, 'current', 'v2')),
      );
    });
  });

  group('CloudApprovalsClient', () {
    test('list reads the cards and leaves out what it cannot read; reject names the call', () async {
      final container = containerWith((r) async => http.Response(
          jsonEncode(r.method == 'POST'
              ? {'status': 'rejected'}
              : {
                  'session_id': 'abc',
                  'approvals': [
                    {
                      'approval_id': 'apr.t.1',
                      'tool': 'git_push',
                      'state': 'pending',
                      'turn_id': 't1',
                      'expires_at': '2026-12-29T15:30:00+00:00',
                    },
                    {'approval_id': 'apr.t.0', 'tool': 'run_command', 'state': 'expired'},
                    {'tool': 'no id'},
                    'nonsense',
                  ],
                }),
          200));
      final client = container.read(cloudApprovalsClientProvider);
      final rows = await client.list('abc');
      expect(rows.map((a) => (a.approvalId, a.isPending)), [('apr.t.1', true), ('apr.t.0', false)]);
      expect(rows.first.expiresAt, DateTime.utc(2026, 12, 29, 15, 30));
      await client.reject('abc', 'apr.t.1');
      expect(requests.map((r) => '${r.method} ${r.url.path}'), [
        'GET /api/v3/cloud/sessions/abc/approvals',
        'POST /api/v3/cloud/sessions/abc/approvals/apr.t.1/reject',
      ]);
    });
  });

  group('CloudRunsClient', () {
    test('start sends detach=true on the engineer persona and returns the run id from X-Run-Id', () async {
      final container = containerWith((_) async => http.Response('', 200, headers: {'x-run-id': 'run1'}));
      final run = await container.read(cloudRunsClientProvider).start(sessionId: 'abc', message: 'fix it');
      expect(run.runId, 'run1');
      final r = requests.single;
      expect(r.url.path, '/api/v3/chat/stream');
      final body = jsonDecode(r.body) as Map<String, dynamic>;
      expect(body['detach'], isTrue);
      expect(body['session_id'], 'abc');
      expect(body['agent'], 'engineer');
      expect(body['message'], 'fix it');
      expect(body['approval_ids'], isEmpty);
    });

    test('approving is the same detached turn carrying the approval ids', () async {
      final container = containerWith((_) async => http.Response('', 200, headers: {'x-run-id': 'run2'}));
      await container
          .read(cloudRunsClientProvider)
          .start(sessionId: 'abc', message: 'approve', approvalIds: ['apr.t.1', 'apr.t.2']);
      final body = jsonDecode(requests.single.body) as Map<String, dynamic>;
      expect(body['detach'], isTrue);
      expect(body['session_id'], 'abc');
      expect(body['approval_ids'], ['apr.t.1', 'apr.t.2']);
    });

    test('a server that streams attached (no X-Run-Id) is refused, never passed off as server-run', () async {
      final container = containerWith((_) async => http.Response('', 200));
      await expectLater(
        container.read(cloudRunsClientProvider).start(sessionId: 'abc', message: 'x'),
        throwsA(isA<AuraApiError>().having((e) => e.error, 'error', 'server_run_disabled')),
      );
    });

    test('refusals keep their code', () async {
      for (final (status, code) in [
        (409, 'turn_in_progress'),
        (400, 'server_run_disabled'),
        (403, 'cloud_not_in_plan'),
        (403, 'github_not_connected'),
        (403, 'cloud_consent_required'),
        (429, 'sandbox_hours_exhausted'),
        (503, 'sandbox_capacity'),
      ]) {
        final container = containerWith(
            (_) async => http.Response(jsonEncode({'error': code, 'message': code, 'retryable': false}), status));
        await expectLater(
          container.read(cloudRunsClientProvider).start(sessionId: 'abc', message: 'x'),
          throwsA(isA<AuraApiError>().having((e) => e.error, 'error', code)),
          reason: code,
        );
      }
    });

    test('a busy turn (409) hands the run that holds the session to the caller in details', () async {
      // The gateway's body: run_id sits beside `error`, not under `details`.
      final container = containerWith((_) async => http.Response(
          jsonEncode({'error': 'turn_in_progress', 'message': 'busy', 'run_id': 'run-busy'}), 409));
      await expectLater(
        container.read(cloudRunsClientProvider).start(sessionId: 'abc', message: 'x'),
        throwsA(isA<AuraApiError>()
            .having((e) => e.error, 'error', 'turn_in_progress')
            .having((e) => e.details['run_id'], 'run_id', 'run-busy')),
      );
    });

    test('events asks for frames after a sequence number and parses the page', () async {
      final container = containerWith((_) async => http.Response(
          jsonEncode({
            'status': 'running',
            'frames': [
              {'seq': 4, 'at': '2026-12-06T10:00:00+00:00', 'type': 'token', 'data': {'type': 'token', 'text': 'Hi'}},
            ],
            'last_seq': 4,
            'gap': true,
            'done': false,
          }),
          200));
      final page = await container.read(cloudRunsClientProvider).events('run1', after: 3);
      expect(requests.single.url.path, '/api/v3/chat/runs/run1/events');
      expect(requests.single.url.queryParameters['after'], '3');
      expect(requests.single.url.queryParameters['wait_s'], isNotNull);
      expect(page.frames.single.data['text'], 'Hi');
      expect(page.lastSeq, 4);
      expect(page.gap, isTrue);
      expect(page.done, isFalse);
    });

    test('stop POSTs to the run and returns its status', () async {
      final container = containerWith((_) async => http.Response(jsonEncode({'stopped': true, 'status': 'stopped'}), 200));
      expect(await container.read(cloudRunsClientProvider).stop('run1'), 'stopped');
      expect('${requests.single.method} ${requests.single.url.path}', 'POST /api/v3/chat/runs/run1/stop');
    });
  });
}
