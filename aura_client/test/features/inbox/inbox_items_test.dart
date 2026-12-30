/// The Inbox's "Needs you" list (simpler app layout, 2026-12-13): which held approvals, Code
/// sessions and builds it lists, in what order, and where each opens. Pure, so no widgets.
library;

import 'package:aura_client/features/approvals/data/held_approvals.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/features/inbox/data/inbox_items.dart';
import 'package:flutter_test/flutter_test.dart';

HeldApprovalGroup _held(String? id, {String? title, List<String> calls = const ['send_email'], bool here = true}) =>
    HeldApprovalGroup(conversationId: id, title: title, calls: calls, onThisDevice: here, expiresAt: null);

EngineerSession _session(
  String id,
  EngineerSessionStatus status, {
  EngineerSessionOrigin origin = EngineerSessionOrigin.cloud,
  bool archived = false,
}) =>
    EngineerSession(
      id: id,
      status: status,
      updatedAt: DateTime.utc(2026, 12, 13),
      title: 'Session $id',
      origin: origin,
      archived: archived,
      project: 'acme/api',
    );

AgentProject _build(String id, String status) => AgentProject([
      AgentTask(id: id, goal: 'Build $id', persona: 'engineer', status: status, createdAt: DateTime.utc(2026, 12, 13)),
    ]);

void main() {
  test('nothing waiting: an empty list', () {
    expect(
      inboxItemsFrom(held: const [], engineerConversations: const {}, sessions: const [], builds: const []),
      isEmpty,
    );
  });

  test('a held chat call opens its chat; a held Code call this device runs opens its session', () {
    final items = inboxItemsFrom(
      held: [
        _held('chat-1', title: 'Trip plans', calls: ['send_email', 'create_event']),
        _held('code-1', title: 'Fix login'),
      ],
      engineerConversations: const {'code-1'},
      sessions: const [],
      builds: const [],
    );
    expect(items, hasLength(2));

    expect(items[0].kind, InboxItemKind.chat);
    expect(items[0].title, 'Trip plans');
    expect(items[0].calls, ['send_email', 'create_event']);
    expect(items[0].conversationId, 'chat-1');
    expect(items[0].route, isNull);

    expect(items[1].kind, InboxItemKind.code);
    expect(items[1].conversationId, isNull);
    expect(items[1].route, '/engineer-session/code-1');
  });

  test('a held call the server names no chat for opens nothing, and says where it was raised', () {
    final items = inboxItemsFrom(
      held: [_held(null, here: false)],
      engineerConversations: const {},
      sessions: const [],
      builds: const [],
    );
    expect(items.single.conversationId, isNull);
    expect(items.single.route, isNull);
    expect(items.single.onThisDevice, isFalse);
  });

  test('cloud and IDE sessions waiting on an approval are listed once, local and archived ones not', () {
    final items = inboxItemsFrom(
      held: [_held('cloud-held')],
      engineerConversations: const {},
      sessions: [
        _session('cloud-1', EngineerSessionStatus.needsApproval),
        _session('ide-1', EngineerSessionStatus.needsApproval, origin: EngineerSessionOrigin.ide),
        // Already listed through its held group.
        _session('cloud-held', EngineerSessionStatus.needsApproval),
        // This device's own sessions are chats: their held calls come through the held list.
        _session('local-1', EngineerSessionStatus.needsApproval, origin: EngineerSessionOrigin.local),
        _session('cloud-old', EngineerSessionStatus.needsApproval, archived: true),
        _session('cloud-busy', EngineerSessionStatus.running),
      ],
      builds: const [],
    );
    expect(items.map((i) => i.route ?? i.conversationId), [
      'cloud-held',
      '/engineer-cloud-session/cloud-1',
      '/engineer-remote-session/ide-1',
    ]);
    expect(items[1].kind, InboxItemKind.code);
    expect(items[1].detail, 'acme/api');
  });

  test('builds waiting on a held call or a plan are listed last, opening their task', () {
    final items = inboxItemsFrom(
      held: [_held('chat-1')],
      engineerConversations: const {},
      sessions: const [],
      builds: [
        _build('b1', 'awaiting_approval'),
        _build('b2', 'running'),
        _build('b3', 'plan_ready'),
        _build('b4', 'succeeded'),
      ],
    );
    expect(items.map((i) => i.kind), [InboxItemKind.chat, InboxItemKind.build, InboxItemKind.build]);
    expect(items[1].title, 'Build b1');
    expect(items[1].route, '/engineer-tasks/b1');
    expect(items[2].route, '/engineer-tasks/b3');
  });

  test('buildWaitsOnYou is true only for a held call or a plan to review', () {
    expect(buildWaitsOnYou(_build('a', 'awaiting_approval')), isTrue);
    expect(buildWaitsOnYou(_build('a', 'plan_ready')), isTrue);
    for (final status in ['queued', 'running', 'succeeded', 'failed', 'cancelled']) {
      expect(buildWaitsOnYou(_build('a', status)), isFalse, reason: status);
    }
  });
}
