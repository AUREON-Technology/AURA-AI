// Giving a queued message to the reply that is running: it stays queued until the run says it read it.
import 'dart:async';
import 'dart:convert';

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/chat/data/session_steer.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_message_queue.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

class _Api extends AuraApiClient {
  _Api(super.ref, this.answer);

  final Map<String, dynamic> answer;
  static late Map<String, dynamic> sent;

  @override
  Future<http.Response> request({
    required String method,
    required String path,
    Map<String, dynamic>? body,
    String? correlationId,
    Duration? timeout,
    String? idempotencyKey,
  }) async {
    sent = {'path': '$method $path', ...?body};
    return http.Response(jsonEncode(answer), 200);
  }
}

class _Steer implements SteerClient {
  _Steer(this.answer);

  final Completer<bool> answer;
  int calls = 0;

  @override
  Future<bool> steer({required String sessionId, required String id, required String text}) {
    calls++;
    return answer.future;
  }

  @override
  Future<void> stopPart({required String sessionId, required String stepId}) async {}
}

void main() {
  (ProviderContainer, _Steer) scope() {
    final steer = _Steer(Completer<bool>());
    final container = ProviderContainer(overrides: [steerClientProvider.overrideWithValue(steer)]);
    addTearDown(container.dispose);
    return (container, steer);
  }

  QueuedChatMessage? queued(ProviderContainer c) => c.read(chatMessageQueueProvider('eng'));
  ChatMessageQueue queue(ProviderContainer c) => c.read(chatMessageQueueProvider('eng').notifier);
  SteerReceiptsNotifier receipts(ProviderContainer c) => c.read(steerReceiptsProvider('eng').notifier);

  test('the request names one session and the message\'s own id', () async {
    for (final (answer, reached) in [
      ({'redirected': true, 'turns_redirected': 1}, true),
      ({'redirected': true, 'turns_redirected': 0, 'scope': 'all_workers'}, true),
      ({'redirected': false, 'turns_redirected': 0}, false),
    ]) {
      final c = ProviderContainer(overrides: [auraApiClientProvider.overrideWith((ref) => _Api(ref, answer))]);
      addTearDown(c.dispose);
      expect(await c.read(steerClientProvider).steer(sessionId: 'eng', id: 'm1', text: 'Use a cursor'), reached);
      expect(_Api.sent, {
        'path': 'POST /api/v3/agents/redirect',
        'instruction': 'Use a cursor', 'session_id': 'eng', 'instruction_id': 'm1',
      });
    }
  });

  test('one part of a task is stopped by its step, in one session', () async {
    final c = ProviderContainer(overrides: [auraApiClientProvider.overrideWith((ref) => _Api(ref, {'stopped': true}))]);
    addTearDown(c.dispose);
    await c.read(steerClientProvider).stopPart(sessionId: 'eng', stepId: 's2');
    expect(_Api.sent, {'path': 'POST /api/v3/agents/stop-part', 'step_id': 's2', 'session_id': 'eng'});
  });

  test('sending, sent, then gone once the run names it; another id changes nothing', () async {
    final (c, steer) = scope();
    queue(c).queue('Use a cursor');
    final done = queue(c).steer();
    expect(queued(c)!.steer, SteerState.sending);
    unawaited(queue(c).steer());
    expect(steer.calls, 1, reason: 'one on its way is not sent twice');
    steer.answer.complete(true);
    await done;
    expect(queued(c)!.steer, SteerState.sent);

    receipts(c).read('redirected', {'instructions': ['x'], 'ids': ['other', null, '']});
    expect(queued(c), isNotNull);
    receipts(c).read('stuck', {'ids': [queued(c)!.id]});
    expect(queued(c), isNotNull);
    receipts(c).read('redirected', {'instructions': ['Use a cursor'], 'ids': [queued(c)!.id]});
    expect(queued(c), isNull);
  });

  test('read before the server has answered: gone, and the late answer brings nothing back', () async {
    final (c, steer) = scope();
    queue(c).queue('Use a cursor');
    final done = queue(c).steer();
    receipts(c).read('redirected', {'ids': [queued(c)!.id]});
    expect(queued(c), isNull);
    steer.answer.complete(true);
    await done;
    expect(queued(c), isNull);
  });

  test('not reached, refused or failed: it waits for the end like any queued message', () async {
    final (c, steer) = scope();
    queue(c).queue('Use a cursor');
    steer.answer.complete(false);
    await queue(c).steer();
    expect((queued(c)!.steer, queued(c)!.givenToRun), (SteerState.failed, false));

    final (c2, steer2) = scope();
    queue(c2).queue('Use a cursor');
    steer2.answer.complete(true);
    await queue(c2).steer();
    receipts(c2).read('redirect_failed', {'ids': [queued(c2)!.id]});
    expect(queued(c2)!.steer, SteerState.failed);
  });

  test('a server from before message ids that says it took one means the one it was given', () async {
    final (c, steer) = scope();
    queue(c).queue('Use a cursor');
    receipts(c).read('redirected', {'instructions': ['from elsewhere']});
    expect(queued(c), isNotNull, reason: 'it was not given to the run');
    steer.answer.complete(true);
    await queue(c).steer();
    receipts(c).read('redirected', {'instructions': ['Use a cursor']});
    expect(queued(c), isNull);
  });

  test('one that is held back, or longer than a run takes, is not given to it', () async {
    final (c, steer) = scope();
    queue(c).queue('x' * (kSteerMaxChars + 1));
    await queue(c).steer();
    queue(c).queue('Use a cursor');
    queue(c).hold();
    await queue(c).steer();
    expect(steer.calls, 0);
  });

  test('what the person added is kept with the reply', () {
    const meta = TurnMeta(steered: ['Use a cursor']);
    expect(TurnMeta.decode(meta.encode()).steered, ['Use a cursor']);
    expect(steeredTexts({'instructions': [' a ', '', null]}), ['a']);
    expect(steeredTexts(null), isEmpty);
  });
}
