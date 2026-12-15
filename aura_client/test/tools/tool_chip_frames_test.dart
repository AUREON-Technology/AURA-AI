// UX-TL-01: how `step` frames become the chip entries stored in `toolCallsJson`.
//
// The frames here are the shape `StepEvent.as_dict()` sends (`aura_core/execution/engine.py`).

import 'package:aura_client/features/chat/data/tool_chips.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:flutter_test/flutter_test.dart';

TurnStep frame(String id, String status,
        {String? tool, String? outcome, String? errorKind, Map<String, Object?> extra = const {}}) =>
    TurnStep.fromJson({
      'step_id': id,
      'kind': 'tool',
      'status': status,
      'description': 'step $id',
      'tool': ?tool,
      'outcome': ?outcome,
      'error_kind': ?errorKind,
      ...extra,
    });

TurnStep running(String id, String tool) => frame(id, 'running', tool: tool, outcome: 'running');

List<Map<String, dynamic>> apply(List<TurnStep> frames) {
  final calls = <Map<String, dynamic>>[];
  for (final f in frames) {
    applyStepToToolCalls(calls, f);
  }
  return calls;
}

void main() {
  test('a running frame adds one unsettled entry', () {
    expect(apply([running('s1', 'create_task')]), [
      {'id': 's1', 'name': 'create_task', 'outcome': 'running', 'settled': false},
    ]);
  });

  test('the result frame updates that entry in place', () {
    final calls = apply([running('s1', 'create_task'), frame('s1', 'succeeded', tool: 'create_task', outcome: 'done')]);
    expect(calls, [
      {'id': 's1', 'name': 'create_task', 'outcome': 'done', 'settled': true},
    ]);
  });

  test('a refusal keeps its error kind', () {
    final calls = apply([
      running('s1', 'fetch_url'),
      frame('s1', 'failed', tool: 'fetch_url', outcome: 'refused', errorKind: 'daily_cap_reached'),
    ]);
    expect(calls.single['outcome'], 'refused');
    expect(calls.single['error_kind'], 'daily_cap_reached');
  });

  test('a result frame with no running frame before it still adds the call', () {
    final calls = apply([frame('s1', 'blocked', tool: 'delete_task', outcome: 'awaiting_approval')]);
    expect(calls.single['outcome'], 'awaiting_approval');
    expect(calls.single['settled'], true);
  });

  test('a retry is a second call: the failed one stays', () {
    final calls = apply([
      running('s1', 'web_search'),
      frame('s1', 'failed', tool: 'web_search', outcome: 'failed', errorKind: 'timeout'),
      running('s1', 'web_search'),
      frame('s1', 'succeeded', tool: 'web_search', outcome: 'done'),
    ]);
    expect([for (final c in calls) c['outcome']], ['failed', 'done']);
  });

  test('a replan that reuses a failed step id does not overwrite the failed call', () {
    final calls = apply([
      running('s2', 'read_file'),
      frame('s2', 'failed', tool: 'read_file', outcome: 'failed'),
      running('s2', 'run_command'),
    ]);
    expect([for (final c in calls) '${c['name']}:${c['outcome']}'], ['read_file:failed', 'run_command:running']);
  });

  test('a failure frame without a tool key fails the running call with that id', () {
    final calls = apply([running('s1', 'read_file'), frame('s1', 'failed')]);
    expect(calls.single['outcome'], 'failed');
    expect(calls.single['settled'], true);
  });

  test('a skipped frame removes a call that was never dispatched', () {
    expect(apply([running('s1', 'read_file'), frame('s1', 'skipped')]), isEmpty);
  });

  test('frames that are not tool calls add nothing', () {
    expect(apply([frame('vision', 'running'), frame('s9', 'blocked')]), isEmpty);
  });

  test('says whether it changed anything, so an unrelated frame costs no write', () {
    final calls = <Map<String, dynamic>>[];
    expect(applyStepToToolCalls(calls, frame('s1', 'running')), isFalse);
    expect(applyStepToToolCalls(calls, running('s1', 'calculator')), isTrue);
  });

  test('a successful Engineer step carries its path, command and line counts', () {
    final calls = apply([
      running('s1', 'run_command'),
      frame('s1', 'succeeded', tool: 'run_command', outcome: 'done', extra: {
        'blocks': [
          {'type': 'command', 'command': 'flutter test', 'exit_code': 0, 'stdout': 'private output'},
        ],
      }),
      running('s2', 'edit_file'),
      frame('s2', 'succeeded',
          tool: 'edit_file', outcome: 'done', extra: {'path': 'lib/a.dart', 'added': 3, 'removed': 1}),
    ]);
    expect(calls[0]['arguments'], {'command': 'flutter test'});
    expect(calls[0].toString(), isNot(contains('private output')));
    expect(calls[1]['arguments'], {'path': 'lib/a.dart'});
    expect(calls[1]['added'], 3);
    expect(calls[1]['removed'], 1);
  });

  group('answered approvals', () {
    List<Map<String, dynamic>> held() => apply([
          frame('s1', 'blocked', tool: 'delete_task', outcome: 'awaiting_approval'),
          frame('s2', 'blocked', tool: 'send_email', outcome: 'awaiting_approval'),
        ]);

    test('the answered call loses its outcome; the other still waits', () {
      final calls = held();
      expect(withdrawAwaiting(calls, ['send_email']), isTrue);
      expect(calls[0]['outcome'], 'awaiting_approval');
      expect(calls[1].containsKey('outcome'), isFalse);
      expect(calls[1]['name'], 'send_email');
    });

    test('one answer withdraws one chip of that name', () {
      final calls = apply([
        frame('s1', 'blocked', tool: 'delete_task', outcome: 'awaiting_approval'),
        frame('s2', 'blocked', tool: 'delete_task', outcome: 'awaiting_approval'),
      ]);
      withdrawAwaiting(calls, ['delete_task']);
      expect([for (final c in calls) c['outcome']], [null, 'awaiting_approval']);
    });

    test('nothing waiting means nothing changes', () {
      expect(withdrawAwaiting(apply([running('s1', 'calculator')]), ['calculator']), isFalse);
    });
  });

  group('state of a stored entry', () {
    test('running is Running only while the reply is streaming, else Not finished', () {
      const call = {'name': 'a', 'outcome': 'running'};
      expect(toolCallState(call, live: true), ToolCallState.running);
      expect(toolCallState(call, live: false), ToolCallState.notFinished);
    });

    test('server outcomes map to their state', () {
      for (final (outcome, state) in [
        ('done', ToolCallState.done),
        ('failed', ToolCallState.failed),
        ('refused', ToolCallState.refused),
        ('awaiting_approval', ToolCallState.awaitingApproval),
      ]) {
        expect(toolCallState({'name': 'a', 'outcome': outcome}, live: false), state, reason: outcome);
      }
    });

    test('an old entry, or an outcome this app does not know, has no state', () {
      expect(toolCallState({'name': 'a', 'settled': false}, live: true), isNull);
      expect(toolCallState({'name': 'a', 'outcome': 'teleported'}, live: true), isNull);
    });
  });
}
