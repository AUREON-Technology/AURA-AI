/// What Notifications and the side menu list as waiting on the person: the held approvals of every chat (Code sessions
/// this device runs are chats too), the cloud and IDE Code sessions the server says wait on an
/// approval, the builds waiting on a decision, and the skills found online that wait for an answer.
/// Nothing here approves or refuses anything: each
/// item only opens the place where its own card is.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/engineer/engineer_consent_repository.dart' show kEngineerAgentId;
import 'package:aura_client/core/ai/skills_client.dart';
import 'package:aura_client/core/network/aura_failure.dart' show leavesListUnknown;
import 'package:aura_client/features/approvals/data/held_approvals.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart' show agentConversationsStreamProvider;
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';

/// What kind of thing waits.
enum InboxItemKind { chat, code, build, skill }

/// One thing that waits on the person.
class InboxItem {
  const InboxItem({
    required this.kind,
    required this.title,
    this.detail = '',
    this.calls = const [],
    required this.route,
    this.conversationId,
    this.chatId,
    this.onThisDevice = true,
    this.expiresAt,
  });

  final InboxItemKind kind;

  /// The chat's, session's or build's own name; null when nothing names it.
  final String? title;

  /// Where a Code session runs: its project or computer. Empty when there is nothing to add.
  final String detail;

  /// The held calls it waits on, as the server names them; the page words them.
  final List<String> calls;

  /// Where it opens. Null for a chat, which opens through [conversationId], and for a held call
  /// the server names no chat for.
  final String? route;

  /// The chat a held call is in, opened by selecting it in the chat view.
  final String? conversationId;

  /// The chat it is about, Code session or not: the side menu lists that chat once, here.
  final String? chatId;

  /// Whether opening it leads anywhere.
  bool get opens => conversationId != null || route != null;

  /// False when the call was raised on another device.
  final bool onThisDevice;

  final DateTime? expiresAt;
}

/// Builds whose newest step waits on the person: a held call, or a plan to review.
bool buildWaitsOnYou(AgentProject build) => const {'awaiting_approval', 'plan_ready'}.contains(build.latest.status);

/// Pure, so the rules are testable on their own: held chat approvals first (a Code session this
/// device runs is listed as Code and opens its session page), then remote Code sessions waiting on
/// an approval that no held group already names, then builds waiting on the person, then skills.
List<InboxItem> inboxItemsFrom({
  required List<HeldApprovalGroup> held,
  required Set<String> engineerConversations,
  required List<EngineerSession> sessions,
  required List<AgentProject> builds,
  List<SkillProposal> skills = const [],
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
      calls: group.calls,
      route: isCode ? '/engineer-session/${Uri.encodeComponent(id)}' : null,
      conversationId: isCode ? null : id,
      chatId: id,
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
      route: '/engineer-tasks/${Uri.encodeComponent(build.latest.id)}',
    ));
  }
  for (final skill in skills.where((s) => s.status == 'pending')) {
    items.add(InboxItem(
      kind: InboxItemKind.skill,
      title: skill.name,
      route: '/skills',
    ));
  }
  return items;
}

/// Everything that waits on the person, from every list. It loads the Code lists and the skills, so
/// only what shows the items watches it: the Notifications page and the open side menu.
final needsYouItemsProvider = Provider.autoDispose<List<InboxItem>>((ref) => inboxItemsFrom(
      held: ref.watch(heldApprovalsProvider),
      engineerConversations:
          (ref.watch(agentConversationsStreamProvider(kEngineerAgentId)).value ?? const <String>[]).toSet(),
      sessions: ref.watch(engineerHomeSessionsProvider).value ?? const <EngineerSession>[],
      builds: groupProjects(ref.watch(agentTasksProvider).value ?? const <AgentTask>[]),
      skills: ref.watch(skillProposalsProvider).value ?? const <SkillProposal>[],
    ));

/// Whether the builds could not be asked for, so "Nothing is waiting on you"
/// would be a guess. A refusal is an answer: an account without Code has no builds.
final needsYouIncompleteProvider = Provider.autoDispose<bool>((ref) {
  final builds = ref.watch(agentTasksProvider);
  return builds.hasError && !builds.hasValue && leavesListUnknown(builds.error!);
});

/// The kinds of update that say something waits: the person sees the thing itself under Needs you.
const _waitingKinds = {'approval_pending', 'plan_ready'};

/// What every page says about waiting things, on the menu button and the bell: how many held calls
/// wait, and whether there is unread news. [news] includes a plan or an approval the Code lists would
/// name, since those are not loaded for this.
typedef Attention = ({int waiting, bool news});

final attentionProvider = Provider.autoDispose<Attention>((ref) => (
      waiting: ref.watch(inboxBadgeCountProvider),
      news: (ref.watch(serverInboxProvider).value?.unread ?? 0) > 0,
    ));

/// Unread updates that are news, not something Needs you already lists.
final unreadNewsProvider = Provider.autoDispose<int>((ref) =>
    (ref.watch(serverInboxProvider).value?.items ?? const <ServerNotification>[])
        .where((n) => !n.read && !_waitingKinds.contains(n.kind))
        .length);

/// The count on the Notifications item of the rail: held approvals across every chat. It reads only what the
/// chat list already reads (this device's replies and the server's held list), so every page of
/// the app can show it without loading the Code lists.
final inboxBadgeCountProvider = Provider.autoDispose<int>((ref) => ref.watch(heldApprovalsProvider).length);
