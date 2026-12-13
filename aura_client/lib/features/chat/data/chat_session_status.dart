/// How each chat stands, for the session list: working, waiting on the person, finished, failed
/// or stopped, or archived. Worked out from what this device holds (its messages and the turn
/// data it stored) plus the server's list of held approvals.
///
/// Turn data is not synced between devices (`SyncPayloads.message` carries no turn meta), so a
/// chat whose last turn ran on another device shows Completed here unless the server still holds
/// an approval for it. Nothing about another device's turn is guessed.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/database/database.dart';

import 'chat_connection_error.dart';
import 'chat_repository.dart';
import 'server_approvals.dart';
import 'turn_meta.dart';

/// One chat's state. [stopped] is its own value because a stop is not a failure: the person may
/// have pressed Stop, or the connection dropped mid-answer.
enum ChatSessionStatus { working, needsAttention, completed, failed, stopped, archived }

/// The list's sections, most urgent first. [completed] is the ordinary list of chats.
enum ChatSessionGroup { needsAttention, working, failedOrStopped, completed, archived }

extension ChatSessionStatusGroup on ChatSessionStatus {
  ChatSessionGroup get group => switch (this) {
        ChatSessionStatus.needsAttention => ChatSessionGroup.needsAttention,
        ChatSessionStatus.working => ChatSessionGroup.working,
        ChatSessionStatus.failed || ChatSessionStatus.stopped => ChatSessionGroup.failedOrStopped,
        ChatSessionStatus.completed => ChatSessionGroup.completed,
        ChatSessionStatus.archived => ChatSessionGroup.archived,
      };
}

/// The first rule that applies: archived (the person set it aside); working while a reply
/// streams; needs attention while the server lists a held approval for it, or this device holds
/// an unanswered call inside the server's window ([kHeldTurnTtl]); failed when the newest reply
/// is a connection error or a refusal; stopped when it was cut off before it finished; else
/// completed. A chat with no reply yet is completed too: there is nothing running or waiting.
///
/// The same order as the Engineer tab's sessions ([engineerSessionFrom]), so a chat never reads
/// one way there and another here.
ChatSessionStatus chatSessionStatusFrom({
  required bool archived,
  required bool streaming,
  required bool serverPending,
  required DateTime now,
  Message? latestAssistant,
}) {
  if (archived) return ChatSessionStatus.archived;
  if (streaming) return ChatSessionStatus.working;
  if (serverPending) return ChatSessionStatus.needsAttention;
  final reply = latestAssistant;
  if (reply == null) return ChatSessionStatus.completed;
  final meta = TurnMeta.decode(reply.turnMetaJson);
  if (heldOnThisDevice(reply, meta, now)) return ChatSessionStatus.needsAttention;
  if (isChatConnectionErrorText(reply.content) || isChatRefusedText(reply.content)) {
    return ChatSessionStatus.failed;
  }
  if (meta.interrupted) return ChatSessionStatus.stopped;
  return ChatSessionStatus.completed;
}

/// Whether [reply] holds calls this device can still answer: raised, not yet decided, and inside
/// the server's window ([kHeldTurnTtl]).
bool heldOnThisDevice(Message reply, TurnMeta meta, DateTime now) =>
    meta.pendingToolCalls.isNotEmpty &&
    !meta.confirmationResolved &&
    reply.createdAt.isAfter(now.subtract(kHeldTurnTtl));

/// Every conversation's newest assistant reply (one query for the whole list).
final latestAssistantRepliesProvider = StreamProvider.autoDispose<Map<String, Message>>(
  (ref) => ref.watch(chatRepositoryProvider).watchLatestAssistantMessages(),
);

/// The conversations the server holds an approval for. Empty when it keeps no approval ledger or
/// cannot be reached: the list then shows what this device knows.
final serverHeldConversationsProvider = FutureProvider.autoDispose<List<ServerApproval>>((ref) async {
  // Asked again when this device's held calls or replies in flight change.
  ref.watch(pendingConfirmationProvider);
  ref.watch(streamingMessagesProvider);
  try {
    return await ref.read(serverApprovalsClientProvider).pending();
  } catch (e) {
    debugPrint('[Chat] could not read held approvals: $e');
    return const [];
  }
}, retry: (_, _) => null);

/// Each chat's status, by conversation id. Chats this device has no row for are absent.
final chatSessionStatusesProvider = Provider.autoDispose<Map<String, ChatSessionStatus>>((ref) {
  final ids = ref.watch(conversationsStreamProvider).value ?? const <String>[];
  final replies = ref.watch(latestAssistantRepliesProvider).value ?? const <String, Message>{};
  final settings = ref.watch(conversationSettingsProvider).value ?? const <String, ChatConversation>{};
  final streaming = ref.watch(streamingMessagesProvider);
  final serverHeld = ref.watch(serverHeldConversationsProvider).value ?? const <ServerApproval>[];
  final held = {for (final approval in serverHeld) ?approval.sessionId};
  final now = DateTime.now();

  final statuses = <String, ChatSessionStatus>{
    for (final id in {...ids, ...settings.keys})
      id: chatSessionStatusFrom(
        archived: settings[id]?.archived ?? false,
        streaming: streaming.containsKey(id),
        serverPending: held.contains(id),
        now: now,
        latestAssistant: replies[id],
      ),
  };

  // A held call stops being approvable when its window closes, with nothing written to say so:
  // look again at the first such moment still ahead.
  final ahead = <DateTime>[
    for (final reply in replies.values)
      if (statuses[reply.conversationId] == ChatSessionStatus.needsAttention) reply.createdAt.add(kHeldTurnTtl),
    for (final approval in serverHeld) ?approval.expiresAt,
  ].where((moment) => moment.isAfter(now)).toList()
    ..sort();
  if (ahead.isNotEmpty) {
    final timer = Timer(ahead.first.difference(now) + const Duration(milliseconds: 500), () {
      ref.invalidate(serverHeldConversationsProvider);
      ref.invalidateSelf();
    });
    ref.onDispose(timer.cancel);
  }
  return statuses;
});
