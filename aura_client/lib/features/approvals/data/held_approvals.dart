/// Every held call that waits on the person, across all their chats: the calls this device holds
/// on a reply (with their arguments, answerable on that reply) and the ones the server lists
/// (`GET /approvals?status=pending`) that this device does not hold, raised on another device.
///
/// This is a list to find them by, not a place to decide them. A held call has not run; it runs
/// only when the person approves it on its card in the chat, and the server confirms it there.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/chat_session_status.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';

/// The held calls of one chat.
class HeldApprovalGroup {
  const HeldApprovalGroup({
    required this.conversationId,
    required this.title,
    required this.calls,
    required this.onThisDevice,
    required this.expiresAt,
  });

  /// Null when the server's row names no chat.
  final String? conversationId;

  /// The chat's list title, or null when this device has no messages for it.
  final String? title;

  /// What each call would do: the server's one-line headline when it sent one, else the tool name.
  final List<String> calls;

  /// True when this device holds the calls with their arguments, so their card is on the reply.
  final bool onThisDevice;

  /// When the first of them stops being approvable, when known.
  final DateTime? expiresAt;
}

/// Groups held calls by chat, soonest to expire first. An archived chat's held calls are listed
/// too: setting a chat aside does not answer what it is waiting on. Pure, so the rules are
/// testable on their own.
List<HeldApprovalGroup> heldApprovalGroupsFrom({
  required Map<String, Message> replies,
  required List<ServerApproval> server,
  required Map<String, String?> titles,
  required DateTime now,
}) {
  final groups = <HeldApprovalGroup>[];
  final localIds = <String>{};
  for (final reply in replies.values) {
    final meta = TurnMeta.decode(reply.turnMetaJson);
    if (!heldOnThisDevice(reply, meta, now)) continue;
    for (final call in meta.pendingToolCalls) {
      if (call.approvalId != null) localIds.add(call.approvalId!);
    }
    groups.add(HeldApprovalGroup(
      conversationId: reply.conversationId,
      title: titles[reply.conversationId],
      calls: [for (final call in meta.pendingToolCalls) _callLabel(call.headline, call.tool)],
      onThisDevice: true,
      expiresAt: reply.createdAt.add(kHeldTurnTtl),
    ));
  }

  final remote = <String?, List<ServerApproval>>{};
  for (final approval in server) {
    if (localIds.contains(approval.approvalId)) continue;
    if (approval.expiresAt != null && !approval.expiresAt!.isAfter(now)) continue;
    remote.putIfAbsent(approval.sessionId, () => []).add(approval);
  }
  for (final entry in remote.entries) {
    final expiries = [for (final a in entry.value) ?a.expiresAt]..sort();
    groups.add(HeldApprovalGroup(
      conversationId: entry.key,
      title: entry.key == null ? null : titles[entry.key],
      calls: [for (final a in entry.value) _callLabel(null, a.tool)],
      onThisDevice: false,
      expiresAt: expiries.isEmpty ? null : expiries.first,
    ));
  }

  groups.sort((a, b) {
    final x = a.expiresAt, y = b.expiresAt;
    if (x == null && y == null) return 0;
    if (x == null) return 1;
    if (y == null) return -1;
    return x.compareTo(y);
  });
  return groups;
}

String _callLabel(String? headline, String tool) =>
    headline != null && headline.trim().isNotEmpty ? headline.trim() : tool;

/// The approval center's list. Looked at again whenever a chat's status changes, which includes
/// the moment a held call's window closes ([chatSessionStatusesProvider] re-checks then).
final heldApprovalsProvider = Provider.autoDispose<List<HeldApprovalGroup>>((ref) {
  ref.watch(chatSessionStatusesProvider);
  final replies = ref.watch(latestAssistantRepliesProvider).value ?? const <String, Message>{};
  final server = ref.watch(serverHeldConversationsProvider).value ?? const <ServerApproval>[];
  final titles = ref.watch(conversationTitlesProvider).value ?? const <String, String?>{};
  return heldApprovalGroupsFrom(
    replies: replies,
    server: server,
    titles: titles,
    now: DateTime.now(),
  );
});
