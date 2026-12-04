import 'package:flutter_test/flutter_test.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';

List<SseChatEvent> feed(String raw) => SseFrameParser().feed(raw);

void main() {
  group('agent loop frames (ADR-039)', () {
    test('each loop frame type parses as a loop event, not as unknown', () {
      for (final type in kLoopFrameTypes) {
        final events = feed('event: $type\ndata: {"type": "$type", "x": 1}\n\n');
        expect(events.single.kind, SseEventKind.loop, reason: type);
        expect(events.single.loopType, type);
        expect(events.single.loopData, {'x': 1}, reason: 'the type key moves to loopType');
      }
    });

    test('a frame type the client does not know is still unknown', () {
      final events = feed('event: brand_new\ndata: {}\n\n');
      expect(events.single.kind, SseEventKind.unknown);
    });

    test('notes are short slugs and counts, never message text', () {
      expect(loopFrameNote('stuck', {'rule': 'Same Tool!', 'detail': 'secret text'}), 'stuck:sametool');
      expect(loopFrameNote('critic', {'stage': 'outcome', 'findings': [{}, {}]}), 'critic:outcome:2');
      expect(loopFrameNote('context_pressure', {'percent': 81.6}), 'context_pressure:82');
      expect(loopFrameNote('pause_timeout', {'detail': 'x'}), 'pause_timeout');
      expect(loopFrameNote('redirected', {'instructions': ['do other']}), 'redirected');
      expect(loopFrameNote('budget', {'percent': 10}), isNull, reason: 'arrives every pass');
      expect(loopFrameNote('stuck', null), 'stuck:unknown');
    });
  });

  group('error.retryable', () {
    test('reads true and false, and is null when the backend does not send it', () {
      expect(feed('event: error\ndata: {"error": "x", "retryable": true}\n\n').single.retryable, isTrue);
      expect(feed('event: error\ndata: {"error": "x", "retryable": false}\n\n').single.retryable, isFalse);
      expect(feed('event: error\ndata: {"error": "x"}\n\n').single.retryable, isNull);
      expect(feed('event: error\ndata: {"retryable": "yes"}\n\n').single.retryable, isNull);
    });
  });

  group('TurnMeta from the done frame', () {
    test('keeps agent_run_id and the loop stop reason', () {
      final meta = TurnMeta.fromJson({
        'agent_run_id': 'run-7',
        'agent_loop': {'stop_reason': 'stuck'},
      });
      expect(meta.agentRunId, 'run-7');
      expect(meta.loopStopReason, 'stuck');
    });

    test('is empty against an older backend and survives an encode/decode round trip', () {
      expect(TurnMeta.fromJson(const {}).agentRunId, isNull);
      expect(TurnMeta.fromJson({'agent_loop': null}).loopStopReason, isNull);
      final meta = const TurnMeta(agentRunId: 'r1', loopStopReason: 'done', loopNotes: ['critic:plan:1']);
      final back = TurnMeta.decode(meta.encode());
      expect(back.agentRunId, 'r1');
      expect(back.loopStopReason, 'done');
      expect(back.loopNotes, ['critic:plan:1']);
    });
  });
}
