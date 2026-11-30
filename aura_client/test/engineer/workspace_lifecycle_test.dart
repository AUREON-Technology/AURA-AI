// Engineer workspace lifecycle and stats (backend api/engineering_ops.py): paths, verbs, the
// documented answer shapes, and the 409 workspace_capacity refusal.

import 'dart:convert';

import 'package:aura_client/core/ai/engineer/engineer_workspaces.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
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

Map<String, dynamic> _view({String status = 'hot'}) => {
      'id': 'ws1',
      'repo': 'acme/app',
      'status': status,
      'branch': 'main',
      'created_at': '2026-11-20T10:00:00+00:00',
      'last_active_at': '2026-11-21T10:00:00+00:00',
      'expires_at': '2026-11-24T10:00:00+00:00',
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final requests = <http.Request>[];
  late http.Response Function(http.Request) respond;

  setUp(() {
    SharedPreferences.setMockInitialValues({});
    requests.clear();
  });

  EngineerWorkspacesClient client() {
    final container = ProviderContainer(overrides: [
      tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
    ]);
    addTearDown(container.dispose);
    return EngineerWorkspacesClient(
      container.read(Provider((ref) => ref)),
      httpClient: MockClient((r) async {
        requests.add(r);
        return respond(r);
      }),
    );
  }

  test('start POSTs /start and reads the workspace, changed and what was paused', () async {
    respond = (_) => http.Response(
          jsonEncode({
            'workspace': _view(),
            'action': 'start',
            'changed': true,
            'paused_to_make_room': 2,
            'paused_yours': ['acme/other'],
          }),
          200,
        );
    final result = await client().lifecycle('ws1', 'start');

    expect(requests.single.method, 'POST');
    expect(requests.single.url.path, '/api/v3/engineering/workspaces/ws1/start');
    expect(requests.single.headers.keys.map((k) => k.toLowerCase()), contains('idempotency-key'));
    expect(result.workspace.isRunning, isTrue);
    expect(result.changed, isTrue);
    expect(result.pausedToMakeRoom, 2);
    expect(result.pausedYours, ['acme/other']);
  });

  test('stop and restart use their own paths', () async {
    respond = (_) => http.Response(
          jsonEncode({'workspace': _view(status: 'warm'), 'action': 'stop', 'changed': false, 'paused_to_make_room': 0, 'paused_yours': []}),
          200,
        );
    final c = client();
    final stopped = await c.lifecycle('ws1', 'stop');
    await c.lifecycle('ws1', 'restart');

    expect(requests.map((r) => r.url.path), [
      '/api/v3/engineering/workspaces/ws1/stop',
      '/api/v3/engineering/workspaces/ws1/restart',
    ]);
    expect(stopped.changed, isFalse);
    expect(stopped.workspace.isRunning, isFalse);
  });

  test('409 workspace_capacity becomes WorkspaceCapacityRefused', () async {
    respond = (_) => http.Response(
          jsonEncode({'error': 'workspace_capacity', 'message': 'host is at its running limit', 'retryable': true, 'details': {}}),
          409,
        );
    await expectLater(client().lifecycle('ws1', 'start'), throwsA(isA<WorkspaceCapacityRefused>()));
  });

  test('any other failure stays an AuraApiError, and a missing workspace (404) is one too', () async {
    respond = (_) => http.Response(jsonEncode({'detail': 'workspace not found'}), 404);
    await expectLater(client().lifecycle('nope', 'stop'), throwsA(isA<AuraApiError>()));
  });

  test('diskUsage reads the stats disk block, and null when the runner cannot report it', () async {
    respond = (_) => http.Response(
          jsonEncode({
            'workspace': _view(),
            'disk': {'used_mb': 120.5, 'quota_mb': 2048, 'percent': 5.9, 'over_quota': false, 'reason': null},
          }),
          200,
        );
    final usage = await client().diskUsage('ws1');
    expect(requests.single.url.path, '/api/v3/engineering/workspaces/ws1/stats');
    expect(usage!.usedMb, 120.5);
    expect(usage.percent, 5.9);
    expect(usage.overQuota, isFalse);

    respond = (_) => http.Response(
          jsonEncode({
            'workspace': _view(),
            'disk': {'used_mb': null, 'quota_mb': 2048, 'percent': null, 'over_quota': false, 'reason': 'the runner does not report disk usage'},
          }),
          200,
        );
    expect(await client().diskUsage('ws1'), isNull);
  });
}
