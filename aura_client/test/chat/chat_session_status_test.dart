// The chat list's status for each conversation (UX Priority 1): the same order the Engineer tab
// uses, worked out from this device's replies and the server's held approvals only.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/features/chat/data/chat_connection_error.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/chat_session_status.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:flutter_test/flutter_test.dart';

final _now = DateTime(2026, 12, 11, 12);

const _held = PendingToolCall(
  tool: 'run_command',
  arguments: {'command': 'npm test'},
  approvalId: 'apr.1',
  turnId: 't1',
);

Message _reply({String content = 'Done.', TurnMeta? meta, Duration age = const Duration(minutes: 5)}) => Message(
      id: 'm1',
      conversationId: 'c1',
      role: 'assistant',
      content: content,
      createdAt: _now.subtract(age),
      turnMetaJson: meta?.encode(),
    );

ChatSessionStatus _status({
  Message? reply,
  bool archived = false,
  bool streaming = false,
  bool serverPending = false,
}) =>
    chatSessionStatusFrom(
      archived: archived,
      streaming: streaming,
      serverPending: serverPending,
      now: _now,
      latestAssistant: reply,
    );

void main() {
  test('a finished reply is completed', () {
    expect(_status(reply: _reply()), ChatSessionStatus.completed);
  });

  test('a chat with no reply yet is completed: nothing runs or waits', () {
    expect(_status(), ChatSessionStatus.completed);
  });

  test('a streaming reply is working, even when an older call is held', () {
    final reply = _reply(meta: const TurnMeta(pendingToolCalls: [_held]));
    expect(_status(reply: reply, streaming: true), ChatSessionStatus.working);
  });

  test('a call held on the server needs attention, whatever this device holds', () {
    expect(_status(reply: _reply(), serverPending: true), ChatSessionStatus.needsAttention);
    expect(_status(serverPending: true), ChatSessionStatus.needsAttention);
  });

  test('a call held here needs attention only inside the server window', () {
    final fresh = _reply(meta: const TurnMeta(pendingToolCalls: [_held]));
    expect(_status(reply: fresh), ChatSessionStatus.needsAttention);

    final expired = _reply(
      meta: const TurnMeta(pendingToolCalls: [_held]),
      age: kHeldTurnTtl + const Duration(minutes: 1),
    );
    expect(_status(reply: expired), ChatSessionStatus.completed);
  });

  test('a held call the person already answered no longer needs attention', () {
    final answered = _reply(meta: const TurnMeta(pendingToolCalls: [_held], confirmationResolved: true));
    expect(_status(reply: answered), ChatSessionStatus.completed);
  });

  test('a connection error or a refusal is failed', () {
    expect(_status(reply: _reply(content: '$kChatConnectionErrorPrefix: timed out')), ChatSessionStatus.failed);
    expect(_status(reply: _reply(content: kChatWithheldText)), ChatSessionStatus.failed);
  });

  test('a reply cut off before it finished is stopped, not failed', () {
    expect(_status(reply: _reply(meta: const TurnMeta(interrupted: true))), ChatSessionStatus.stopped);
  });

  test('archived wins over everything, since the person set it aside', () {
    expect(_status(reply: _reply(), archived: true, streaming: true), ChatSessionStatus.archived);
  });

  test('each status lands in its list section', () {
    expect(ChatSessionStatus.needsAttention.group, ChatSessionGroup.needsAttention);
    expect(ChatSessionStatus.working.group, ChatSessionGroup.working);
    expect(ChatSessionStatus.failed.group, ChatSessionGroup.failedOrStopped);
    expect(ChatSessionStatus.stopped.group, ChatSessionGroup.failedOrStopped);
    expect(ChatSessionStatus.completed.group, ChatSessionGroup.completed);
    expect(ChatSessionStatus.archived.group, ChatSessionGroup.archived);
  });
}
