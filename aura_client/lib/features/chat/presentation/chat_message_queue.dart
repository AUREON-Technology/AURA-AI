/// One message typed while a reply is still arriving, held until that reply ends (UX-11).
///
/// It is sent only when the reply it waited for finished on its own: a reply that was stopped,
/// failed, or is waiting on an approval leaves it [QueuedChatMessage.held], and the person sends
/// it, edits it or removes it. Nothing here says it was sent before the ordinary send path has it.
///
/// In a Code session it can also go to the reply that is running ([ChatMessageQueue.steer]). It stays
/// here until the run says that it read it (`../data/session_steer.dart`), so a message that came too
/// late is sent after the reply like any other queued one, and is never lost.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';

import 'package:aura_client/core/database/database.dart';

import '../data/chat_repository.dart';
import '../data/chat_session_status.dart';
import '../data/session_steer.dart';
import 'chat_view_model.dart';

/// Where a queued message stands with the reply that is running.
enum SteerState {
  /// Not given to it: it waits for the reply to end.
  none,

  /// On its way to the server.
  sending,

  /// The server has it and the run has not said it read it.
  sent,

  /// It did not reach the run, or the run would not take it: it waits for the reply to end.
  failed,
}

@immutable
class QueuedChatMessage {
  const QueuedChatMessage(this.text, {this.held = false, this.id = '', this.steer = SteerState.none});

  final String text;

  /// This app's own id for the message, which the run repeats when it reads it.
  final String id;

  final SteerState steer;

  /// Whether the running reply may have it, so editing or removing it here could not take it back.
  bool get givenToRun => steer == SteerState.sending || steer == SteerState.sent;

  /// True once the reply it waited for ended without finishing, so it will not go by itself.
  final bool held;
}

/// The queued message of one conversation, or null. Kept while the person moves between chats.
class ChatMessageQueue extends Notifier<QueuedChatMessage?> {
  ChatMessageQueue(this.conversationId);

  final String conversationId;

  Future<void>? _steering;

  @override
  QueuedChatMessage? build() {
    ref.listen(steerReceiptsProvider(conversationId), (before, now) {
      final current = state;
      if (current == null || !current.givenToRun) return;
      if (now.taken.contains(current.id) || now.unnamed > (before?.unnamed ?? 0)) {
        state = null;
      } else if (now.refused.contains(current.id)) {
        state = QueuedChatMessage(current.text, id: current.id, steer: SteerState.failed);
      }
    });
    return null;
  }

  /// Queues [text] in place of anything queued before. Blank text queues nothing.
  void queue(String text) {
    final trimmed = text.trim();
    if (trimmed.isEmpty) return;
    state = QueuedChatMessage(trimmed, id: const Uuid().v4());
  }

  /// Gives the queued message to the reply that is running. It stays queued until that run says it
  /// read it.
  Future<void> steer() {
    final current = state;
    if (current == null || current.held || current.givenToRun || current.text.length > kSteerMaxChars) {
      return Future.value();
    }
    return _steering = _steer(current);
  }

  Future<void> _steer(QueuedChatMessage current) async {
    void to(SteerState steer) {
      final now = state;
      // Read, removed or replaced while the request was on its way: nothing left to say.
      if (!ref.mounted || now == null || now.id != current.id || now.held) return;
      state = QueuedChatMessage(now.text, id: now.id, steer: steer);
    }

    to(SteerState.sending);
    try {
      final reached = await ref.read(steerClientProvider).steer(
            sessionId: conversationId,
            id: current.id,
            text: current.text,
          );
      to(reached ? SteerState.sent : SteerState.failed);
    } catch (_) {
      to(SteerState.failed);
    }
  }

  /// Completes when a [steer] in flight has its answer. Whoever sends the message after the reply waits
  /// for this first, so the request cannot arrive in the next turn, which would then read it twice.
  Future<void> steerSettled() async => _steering;

  /// Keeps the message but stops it from going by itself.
  void hold() {
    final current = state;
    if (current != null && !current.held) state = QueuedChatMessage(current.text, id: current.id, held: true);
  }

  /// Removes and returns the message, but only if it is still [expected]: two screens of the
  /// same chat can both see a reply end, and only one of them may send.
  QueuedChatMessage? take(QueuedChatMessage expected) {
    if (!identical(state, expected)) return null;
    state = null;
    return expected;
  }

  void clear() => state = null;
}

final chatMessageQueueProvider = NotifierProvider.family<ChatMessageQueue, QueuedChatMessage?, String>(
  (conversationId) => ChatMessageQueue(conversationId),
);

/// Whether [conversationId] has a send or a reply in flight: sending has started, or a reply is
/// streaming. A queued message waits for this to turn false.
final chatComposerBusyProvider = Provider.family<bool, String>(
  (ref, conversationId) =>
      ref.watch(chatViewModelProvider.select((s) => s.sendingIn.contains(conversationId))) ||
      ref.watch(streamingMessageIdProvider(conversationId)) != null,
);

/// Whether [reply] ended the way a queued message may follow: it exists, and the chat's status
/// worked out from it is Completed (not stopped, failed or waiting on an approval).
bool replyFinishedCleanly(Message? reply, DateTime now) =>
    reply != null &&
    reply.role == 'assistant' &&
    chatSessionStatusFrom(
          archived: false,
          streaming: false,
          serverPending: false,
          now: now,
          latestAssistant: reply,
        ) ==
        ChatSessionStatus.completed;
