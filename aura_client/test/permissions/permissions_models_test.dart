// ADR-085 ("approve once"): what the client reads from a held call and from `GET /permissions`.
import 'dart:convert';

import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/permissions/data/permissions_repository.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _Tokens extends TokenManager {
  _Tokens(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

const _permissionsJson = {
  'default_mode': 'plan',
  'modes': ['ask', 'plan', 'edits'],
  'scopes': ['once', 'chat'],
  'paid': false,
  'rules': [
    {
      'id': 'r1', 'effect': 'allow', 'tool': 'command', 'pattern': 'npm test *', 'label': 'Command(npm test *)',
      'scope': 'chat', 'session_id': 'conv-1', 'agent': null, 'runs': null, 'source': 'card',
      'created_at': '2026-12-21T08:00:00+00:00', 'expires_at': '2026-12-22T08:00:00+00:00',
    },
    {
      'id': 'r2', 'effect': 'deny', 'tool': 'edit', 'pattern': '.env*', 'label': 'Edit(.env*)',
      'scope': 'always', 'created_at': '2026-12-21T08:00:00+00:00', 'expires_at': null,
    },
  ],
  'scheduled': [
    {
      'id': 'p1', 'effect': 'allow', 'tool': 'create_task', 'pattern': null, 'label': 'Create task',
      'scope': 'always', 'agent': 'planner', 'runs': 'scheduled', 'source': 'preapproval',
      'created_at': '2026-12-01T08:00:00+00:00', 'expires_at': null,
    },
  ],
  'always_asks': ['private_content', 'money', 'delete', 'outside', 'deploy', 'remote_device', 'secret', 'operator_rule'],
  'kinds': ['clone', 'command', 'edit', 'push'],
  'limits': {
    'chat_rules': 10, 'always_rules': 0, 'run_actions': 100, 'run_minutes': 30,
    'chat_rule_hours': 24, 'always_rule_days': 90,
  },
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('PendingToolCall (ADR-085 fields)', () {
    test('reads a rule suggestion and keeps it through toJson', () {
      final call = PendingToolCall.fromJson({
        'call_id': 'step_s1', 'tool': 'run_command', 'arguments': {'command': 'npm test -- auth'},
        'approval_id': 'apr.1',
        'rule_suggestion': {'tool': 'command', 'pattern': 'npm test *', 'label': 'Command(npm test *)'},
      });
      expect(call.locked, isFalse);
      expect(call.ruleSuggestion?.tool, 'command');
      expect(call.ruleSuggestion?.pattern, 'npm test *');
      expect(call.ruleSuggestion?.label, 'Command(npm test *)');
      final again = PendingToolCall.fromJson(call.toJson());
      expect(again.ruleSuggestion?.label, 'Command(npm test *)');
      expect(again.copyWith(turnId: 't1').ruleSuggestion?.pattern, 'npm test *');
    });

    test('a locked call never offers to remember, whatever else the entry says', () {
      final call = PendingToolCall.fromJson({
        'tool': 'send_email', 'approval_id': 'apr.2', 'permission_lock': 'outside',
        'rule_suggestion': {'tool': 'send_email', 'pattern': null, 'label': 'Send email'},
      });
      expect(call.locked, isTrue);
      expect(call.permissionLock, 'outside');
      expect(call.ruleSuggestion, isNull);
      expect(PendingToolCall.fromJson(call.toJson()).permissionLock, 'outside');
    });

    test('a review step is marked; an older server entry has none of the new fields', () {
      final review = PendingToolCall.fromJson({'tool': 'write_file', 'approval_id': 'apr.3', 'review': true});
      expect(review.review, isTrue);
      final old = PendingToolCall.fromJson({'tool': 'write_file', 'approval_id': 'apr.4'});
      expect(old.review, isFalse);
      expect(old.permissionLock, isNull);
      expect(old.ruleSuggestion, isNull);
      expect(old.toJson().containsKey('permission_lock'), isFalse);
      expect(old.toJson().containsKey('rule_suggestion'), isFalse);
      expect(old.toJson().containsKey('review'), isFalse);
    });

    test('a suggestion without a tool is ignored; a missing label is made from tool and pattern', () {
      expect(RuleSuggestion.tryParse({'pattern': 'x'}), isNull);
      expect(RuleSuggestion.tryParse('nope'), isNull);
      expect(RuleSuggestion.tryParse({'tool': 'clone', 'pattern': 'github.com/a/*'})?.label, 'clone(github.com/a/*)');
    });
  });

  group('PermissionsInfo', () {
    test('parses the whole page', () {
      final info = PermissionsInfo.fromJson(Map<String, dynamic>.from(_permissionsJson));
      expect(info.supported, isTrue);
      expect(info.defaultMode, 'plan');
      expect(info.modes, ['ask', 'plan', 'edits']);
      expect(info.canAlwaysAllow, isFalse);
      expect(info.rules.map((r) => r.id), ['r1', 'r2']);
      expect(info.rules.first.sessionId, 'conv-1');
      expect(info.rules.first.expiresAt, DateTime.utc(2026, 12, 22, 8));
      expect(info.scheduled.single.isScheduled, isTrue);
      expect(info.scheduled.single.agent, 'planner');
      expect(info.withEffect('allow').map((r) => r.id), ['r1', 'p1']);
      expect(info.withEffect('deny').map((r) => r.id), ['r2']);
      expect(info.withEffect('ask'), isEmpty);
      expect(info.alwaysAsks, hasLength(8));
      expect(info.limits.runActions, 100);
      expect(info.limits.alwaysRuleDays, 90);
    });

    test('an unknown default or mode is dropped, never sent', () {
      final info = PermissionsInfo.fromJson({'default_mode': 'yolo', 'modes': ['ask', 'yolo']});
      expect(info.defaultMode, 'ask');
      expect(info.modes, ['ask']);
      expect(info.scopes, ['once']);
    });
  });

  group('PermissionsRepository', () {
    late List<http.Request> requests;

    ProviderContainer containerAnswering(http.Response Function(http.Request) answer) {
      requests = [];
      final container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
        auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: MockClient((request) async {
              requests.add(request);
              return answer(request);
            }))),
      ]);
      addTearDown(container.dispose);
      return container;
    }

    test('a 404 is an older server: unsupported, nothing recorded', () async {
      final container = containerAnswering(
          (_) => http.Response('{"error":"not_found","message":"not found","retryable":false}', 404));
      final info = await container.read(permissionsRepositoryProvider).fetch();
      expect(info.supported, isFalse);
      expect(container.read(permissionDefaultModeProvider), isNull);
    });

    test('reading the page records the default mode chats follow', () async {
      final container = containerAnswering((_) => http.Response(jsonEncode(_permissionsJson), 200));
      final info = await container.read(permissionsRepositoryProvider).fetch();
      expect(info.supported, isTrue);
      expect(requests.single.url.path, '/api/v3/permissions');
      expect(container.read(permissionDefaultModeProvider), 'plan');
      expect(container.read(chatPermissionModeProvider('fresh-chat')), 'plan');
    });

    test('add, set default, revoke and activity hit the documented routes', () async {
      final container = containerAnswering((request) {
        if (request.url.path.endsWith('/activity')) {
          return http.Response(jsonEncode({'events': [
            {'at': '2026-12-21T08:00:00+00:00', 'action': 'tool.run_command.permitted', 'tool': 'run_command',
             'reason': 'rule', 'rule_id': 'r1'},
          ]}), 200);
        }
        if (request.method == 'POST') return http.Response(jsonEncode((_permissionsJson['rules']! as List).first), 201);
        return http.Response('{}', 200);
      });
      final repo = container.read(permissionsRepositoryProvider);

      await repo.addRule(effect: 'allow', tool: 'command', pattern: ' npm test * ', scope: 'chat', sessionId: 'conv-1');
      expect(requests.last.method, 'POST');
      expect(requests.last.url.path, '/api/v3/permissions/rules');
      expect(jsonDecode(requests.last.body),
          {'effect': 'allow', 'tool': 'command', 'pattern': 'npm test *', 'scope': 'chat', 'session_id': 'conv-1'});

      await repo.setDefaultMode('edits');
      expect(requests.last.method, 'PUT');
      expect(requests.last.url.path, '/api/v3/permissions/default-mode');
      expect(jsonDecode(requests.last.body), {'mode': 'edits'});
      expect(container.read(permissionDefaultModeProvider), 'edits');

      final info = PermissionsInfo.fromJson(Map<String, dynamic>.from(_permissionsJson));
      await repo.revoke(info.rules.first);
      expect(requests.last.method, 'DELETE');
      expect(requests.last.url.path, '/api/v3/permissions/rules/r1');
      // A scheduled-run pre-approval goes through its agent's existing route (ADR-077).
      await repo.revoke(info.scheduled.single);
      expect(requests.last.method, 'DELETE');
      expect(requests.last.url.path, '/api/v3/agents/planner/tool-preapprovals/create_task');

      final events = await repo.activity();
      expect(requests.last.url.queryParameters['limit'], '50');
      expect(events.single.tool, 'run_command');
      expect(events.single.ruleId, 'r1');
    });

    test('revoking a rule that is already gone is not an error', () async {
      final container = containerAnswering(
          (_) => http.Response('{"error":"not_found","message":"rule not found","retryable":false}', 404));
      const rule = PermissionRule(id: 'gone', effect: 'allow', tool: 'command', label: 'Command', scope: 'chat');
      await container.read(permissionsRepositoryProvider).revoke(rule);
      expect(requests.single.url.path, '/api/v3/permissions/rules/gone');
    });
  });
}
