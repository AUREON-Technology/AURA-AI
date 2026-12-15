/// What the Inbox lists as waiting on the person: the held approvals of every chat (Code sessions
/// this device runs are chats too), the cloud and IDE Code sessions the server says wait on an
/// approval, and the builds waiting on a decision. Nothing here approves or refuses anything: each
/// item only opens the place where its own card is.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/features/approvals/data/held_approvals.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';

/// What kind of thing waits.
enum InboxItemKind { chat, code, build }

/// One thing that waits on the person.
class InboxItem {
  const InboxItem({
    required this.kind,
    required this.title,
    required this.detail,
    required this.route,
    this.conversationId,
    this.onThisDevice = true,
    this.expiresAt,
  });

  final InboxItemKind kind;

  /// The chat's, session's or build's own name; null when nothing names it.
  final String? title;

  /// What it waits on: the held calls, or the build's goal.
  final String detail;

  /// Where it opens. Null for a chat, which opens through [conversationId], and for a held call
  /// the server names no chat for.
  final String? route;

  /// The chat a held call is in, opened by selecting it in the chat view.
  final String? conversationId;

  /// False when the call was raised on another device.
  final bool onThisDevice;

  final DateTime? expiresAt;
}

/// Builds whose newest step waits on the person: a held call, or a plan to review.
bool buildWaitsOnYou(AgentProject build) => const {'awaiting_approval', 'plan_ready'}.contains(build.latest.status);

/// Pure, so the rules are testable on their own: held chat approvals first (a Code session this
/// device runs is listed as Code and opens its session page), then remote Code sessions waiting on
/// an approval that no held group already names, then builds waiting on the person.
List<InboxItem> inboxItemsFrom({
  required List<HeldApprovalGroup> held,
  required Set<String> engineerConversations,
  required List<EngineerSession> sessions,
  required List<AgentProject> builds,
}) {
  final named = <String>{};
  final items = <InboxItem>[];
  for (final group in held) {
    final id = group.conversationId;
    if (id != null) named.add(id);
    final isCode = id != null && engineerConversations.contains(id);
    items.add(InboxItem(
      kind: isCode ? InboxItemKind.code : InboxItemKind.chat,
      title: group.title,
      detail: group.calls.join(', '),
      route: isCode ? '/engineer-session/${Uri.encodeComponent(id)}' : null,
      conversationId: isCode ? null : id,
      onThisDevice: group.onThisDevice,
      expiresAt: group.expiresAt,
    ));
  }
  for (final session in sessions) {
    if (session.origin == EngineerSessionOrigin.local) continue;
    if (session.status != EngineerSessionStatus.needsApproval || session.archived) continue;
    if (!named.add(session.id)) continue;
    items.add(InboxItem(
      kind: InboxItemKind.code,
      title: session.title,
      detail: session.project ?? session.computerName ?? '',
      route: session.path,
    ));
  }
  for (final build in builds.where(buildWaitsOnYou)) {
    items.add(InboxItem(
      kind: InboxItemKind.build,
      title: build.goal,
      detail: '',
      route: '/engineer-tasks/${Uri.encodeComponent(build.latest.id)}',
    ));
  }
  return items;
}

/// The count on the Inbox menu item: held approvals across every chat. It reads only what the
/// chat list already reads (this device's replies and the server's held list), so every page of
/// the app can show it without loading the Code lists.
final inboxBadgeCountProvider = Provider.autoDispose<int>((ref) => ref.watch(heldApprovalsProvider).length);
