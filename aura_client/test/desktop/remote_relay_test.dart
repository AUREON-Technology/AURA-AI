// A phone message the Desktop IDE relays runs under the phone's rules, never as typed at the desk:
// it is relayed only while this computer's Remote Control switch is on, and it names its link so
// the server gives the turn the remote origin.
import 'package:aura_client/core/ai/chat_remote_relay.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/desktop/remote/remote_control_client.dart';
import 'package:aura_client/desktop/remote/remote_session_bridge.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const message = RemoteCommand(seq: 1, kind: 'message', text: 'add tests', linkId: 'l1');

  group('relayLinkFor (fail closed)', () {
    test('relays under its link only while the switch is on', () async {
      expect(await relayLinkFor(message, () async => true), 'l1');
      expect(await relayLinkFor(message, () async => false), isNull);
    });

    test('a check that fails drops the message', () async {
      expect(await relayLinkFor(message, () async => throw StateError('daemon gone')), isNull);
    });

    test('a message with no link, or not a message, is never relayed', () async {
      const noLink = RemoteCommand(seq: 1, kind: 'message', text: 'add tests');
      const stop = RemoteCommand(seq: 2, kind: 'stop', linkId: 'l1');
      const blank = RemoteCommand(seq: 3, kind: 'message', text: '  ', linkId: 'l1');
      for (final c in [noLink, stop, blank]) {
        expect(await relayLinkFor(c, () async => true), isNull);
      }
    });

    test('the switch is read for each message, not remembered', () async {
      var on = true;
      Future<bool> check() async => on;
      expect(await relayLinkFor(message, check), 'l1');
      on = false;
      expect(await relayLinkFor(message, check), isNull);
    });
  });

  test('withLink keeps the command and adds where it came from', () {
    const raw = RemoteCommand(seq: 7, kind: 'message', text: 'hi');
    final linked = raw.withLink('l2');
    expect([linked.seq, linked.kind, linked.text, linked.linkId], [7, 'message', 'hi', 'l2']);
  });

  group('the chat request', () {
    test('names the link only for a relayed message', () {
      expect(chatStreamBody(message: 'hi', sessionId: 's', agentId: 'engineer').containsKey('remote_link_id'), isFalse);
      expect(
        chatStreamBody(message: 'hi', sessionId: 's', agentId: 'engineer', remoteLinkId: 'l1')['remote_link_id'],
        'l1',
      );
    });

    test('the relay mark covers exactly one send of that conversation', () {
      final container = ProviderContainer();
      addTearDown(container.dispose);
      final relays = container.read(chatRemoteRelaysProvider.notifier);
      relays.set('c1', 'l1');
      expect(relays.consume('c2'), isNull);
      expect(relays.consume('c1'), 'l1');
      expect(relays.consume('c1'), isNull);
    });
  });
}
