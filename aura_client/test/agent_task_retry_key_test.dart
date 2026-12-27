// Retrying a failed task sends one idempotency key per attempt (KAN-281, FR-AG-02).
//
// Without a key, two taps on Retry (or a retry whose answer the network lost) could queue the task
// twice. The real repository and AuraApiClient run against a MockClient that answers like the
// gateway: a repeated key gets the first task back, flagged as a replay.

import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Token extends TokenManager {
  _Token(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt';
}

Map<String, dynamic> _taskJson({int attempts = 2}) => {
      'id': 'task-7',
      'goal': 'build it',
      'persona': 'analyst',
      'status': 'queued',
      'created_at': '2026-12-23T10:00:00Z',
      'attempts': attempts,
    };

({ProviderContainer container, List<http.Request> requests}) _harness() {
  final requests = <http.Request>[];
  final seen = <String>{};
  final client = MockClient((request) async {
    requests.add(request);
    final body = request.body.isEmpty ? <String, dynamic>{} : jsonDecode(request.body) as Map<String, dynamic>;
    final key = body['client_request_id'] as String?;
    final replay = key != null && !seen.add(key);
    return http.Response(
      jsonEncode({'task': _taskJson(attempts: 3), 'queue': {'position': 1}, 'idempotent_replay': replay}),
      replay ? 200 : 202,
    );
  });
  final container = ProviderContainer(
    retry: (_, _) => null,
    overrides: [
      tokenManagerProvider.overrideWith((ref) => _Token(ref)),
      auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: client)),
    ],
  );
  addTearDown(container.dispose);
  return (container: container, requests: requests);
}

void main() {
  group('the task knows how many times it has run', () {
    test('attempts comes from the server, and is 0 when the server sends none', () {
      expect(AgentTask.fromJson(_taskJson(attempts: 4)).attempts, 4);
      final without = _taskJson()..remove('attempts');
      expect(AgentTask.fromJson(without).attempts, 0);
    });

    test('the retry key names the task and the attempt', () {
      expect(AgentTask.fromJson(_taskJson(attempts: 2)).retryKey, 'retry-task-7-2');
      expect(AgentTask.fromJson(_taskJson(attempts: 3)).retryKey, 'retry-task-7-3',
          reason: 'the next failure is a new retry');
    });
  });

  group('retry', () {
    test('sends the key as the body field and as the Idempotency-Key header', () async {
      final h = _harness();
      await h.container.read(agentTaskRepositoryProvider).retry('task-7', clientRequestId: 'retry-task-7-2');
      final request = h.requests.single;
      expect(request.method, 'POST');
      expect(request.url.path, '/api/v3/agents/tasks/task-7/retry');
      expect((jsonDecode(request.body) as Map)['client_request_id'], 'retry-task-7-2');
      expect(request.headers['Idempotency-Key'], 'retry-task-7-2');
    });

    test('a second tap on the same failure sends the same key', () async {
      final h = _harness();
      final repository = h.container.read(agentTaskRepositoryProvider);
      final task = AgentTask.fromJson(_taskJson(attempts: 2));
      await repository.retry(task.id, clientRequestId: task.retryKey);
      await repository.retry(task.id, clientRequestId: task.retryKey);
      expect(h.requests.map((r) => r.headers['Idempotency-Key']).toSet(), {'retry-task-7-2'});
    });

    test('without a key the client still sends one, but a new one every time', () async {
      // The API client adds a random Idempotency-Key to every write. That cannot tell two taps on
      // the same failure apart, which is why the repository is given a key that names the attempt.
      final h = _harness();
      final repository = h.container.read(agentTaskRepositoryProvider);
      await repository.retry('task-7');
      await repository.retry('task-7');
      final keys = h.requests.map((r) => r.headers['Idempotency-Key']).toList();
      expect(keys, everyElement(isNotNull));
      expect(keys.toSet(), hasLength(2));
      expect((jsonDecode(h.requests.first.body) as Map).containsKey('client_request_id'), isFalse);
    });
  });
}
