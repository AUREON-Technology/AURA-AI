/// One message typed while a reply is still arriving, held until that reply ends (UX-11).
///
/// It is sent only when the reply it waited for finished on its own: a reply that was stopped,
/// failed, or is waiting on an approval leaves it [QueuedChatMessage.held], and the person sends
/// it, edits it or removes it. Nothing here says it was sent before the ordinary send path has it.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/database/database.dart';

import '../data/chat_repository.dart';
import '../data/chat_session_status.dart';
import 'chat_view_model.dart';

@immutable
class QueuedChatMessage {
  const QueuedChatMessage(this.text, {this.held = false});

  final String text;

  /// True once the reply it waited for ended without finishing, so it will not go by itself.
  final bool held;
}

/// The queued message of one conversation, or null. Kept while the person moves between chats.
class ChatMessageQueue extends Notifier<QueuedChatMessage?> {
  ChatMessageQueue(this.conversationId);

  final String conversationId;

  @override
  QueuedChatMessage? build() => null;

  /// Queues [text] in place of anything queued before. Blank text queues nothing.
  void queue(String text) {
    final trimmed = text.trim();
    if (trimmed.isEmpty) return;
    state = QueuedChatMessage(trimmed);
  }

  /// Keeps the message but stops it from going by itself.
  void hold() {
    final current = state;
    if (current != null && !current.held) state = QueuedChatMessage(current.text, held: true);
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
