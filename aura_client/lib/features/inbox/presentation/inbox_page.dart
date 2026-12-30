import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/skills_client.dart' show skillProposalsProvider;
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/features/approvals/data/tool_action_name.dart';
import 'package:aura_client/features/chat/presentation/open_conversation.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/features/inbox/data/inbox_items.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Opens the chat, session, build or skill [item] is about. Nothing outside its own card decides it.
void openInboxItem(BuildContext context, WidgetRef ref, InboxItem item) {
  final conversationId = item.conversationId;
  if (conversationId != null) {
    openConversation(context, ref, conversationId);
    return;
  }
  final route = item.route;
  if (route != null) unawaited(context.push(route));
}

/// The icon of [item], and the line under its name: what kind of thing it is and what it waits on.
(IconData, String) inboxItemLook(AppLocalizations l10n, InboxItem item) {
  final (icon, kind) = switch (item.kind) {
    InboxItemKind.chat => (Icons.chat_bubble_outline, l10n.inboxKindChat),
    InboxItemKind.code => (Icons.code, l10n.inboxKindCode),
    InboxItemKind.build => (Icons.construction_outlined, l10n.inboxKindBuild),
    InboxItemKind.skill => (Icons.school_outlined, l10n.inboxKindSkill),
  };
  final detail = item.calls.isEmpty ? item.detail : heldCallsLine(l10n, item.calls);
  return (icon, [kind, if (detail.isNotEmpty) detail].join(' · '));
}

/// Notifications (`/inbox`, the Inbox until step 2 of the simpler app, 2026-12-30): everything that
/// waits on the person in one place. "Needs you" lists the held approvals of every chat and Code
/// session, the builds waiting on a decision and the skills waiting for an answer; "Updates" is the
/// notification list. Nothing here approves or refuses: each row opens the chat, session or build
/// whose own card does that, so a decision is always made where it was asked.
class InboxPage extends ConsumerWidget {
  const InboxPage({super.key});

  static const path = '/inbox';

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final items = ref.watch(needsYouItemsProvider);
    final incomplete = ref.watch(needsYouIncompleteProvider);
    ref.watch(codeConversationIdsProvider); // Read by openConversation when a row is tapped.
    final notifications = ref.watch(notificationsProvider);
    final serverUnreachable = ref.watch(serverInboxProvider).value?.unreachable ?? false;
    final muted = Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary);

    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        leading: sideMenuLeading(context),
        title: Text(l10n.sideMenuInbox, style: Theme.of(context).textTheme.headlineMedium),
        actions: [
          IconButton(
            key: const Key('inbox-mark-all-read'),
            icon: const Icon(Icons.done_all),
            tooltip: l10n.inboxMarkAllRead,
            onPressed: () => markAllNotificationsRead(ref),
          ),
          IconButton(
            key: const Key('inbox-notification-settings'),
            icon: const Icon(Icons.settings_outlined),
            tooltip: l10n.inboxNotificationSettings,
            onPressed: () => unawaited(context.push('/engineer-notifications')),
          ),
          const SizedBox(width: AuraSpacing.sm),
        ],
      ),
      body: AuraReadableWidth(
        enabled: true,
        maxWidth: 720,
        child: RefreshIndicator(
          onRefresh: () async {
            ref
              ..invalidate(serverInboxProvider)
              ..invalidate(notificationsProvider)
              ..invalidate(agentTasksProvider)
              ..invalidate(skillProposalsProvider);
            refreshEngineerSessions(ref);
          },
          child: ListView(
            key: const Key('inbox-list'),
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.all(AuraSpacing.lg),
            children: [
              AuraSectionLabel(l10n.inboxNeedsYou(items.length)),
              if (items.isEmpty)
                Padding(
                  key: const Key('inbox-nothing-waits'),
                  padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.sm, 0, AuraSpacing.sm, AuraSpacing.sm),
                  child: Text(incomplete ? l10n.inboxNeedsYouUnknown : l10n.inboxNothingNeedsYou, style: muted),
                )
              else ...[
                Padding(
                  padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.sm, 0, AuraSpacing.sm, AuraSpacing.sm),
                  child: Text(l10n.inboxDecideWhereAsked, style: muted),
                ),
                _Card(children: [
                  for (final (i, item) in items.indexed)
                    _NeedsYouTile(
                      key: Key('inbox-needs-you-$i'),
                      item: item,
                      onOpen: () => openInboxItem(context, ref, item),
                    ),
                ]),
              ],
              const SizedBox(height: AuraSpacing.xl),
              AuraSectionLabel(l10n.inboxUpdates),
              if (serverUnreachable)
                Padding(
                  key: const Key('inbox-server-unreachable'),
                  padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.sm, 0, AuraSpacing.sm, AuraSpacing.sm),
                  child: Text(l10n.notificationsServerUnreachable, style: muted),
                ),
              notifications.when(
                data: (list) => list.isEmpty
                    ? Padding(
                        key: const Key('inbox-no-updates'),
                        padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.sm, 0, AuraSpacing.sm, 0),
                        child: Text(l10n.inboxNoUpdates, style: muted),
                      )
                    : _Card(children: [
                        for (final n in list) NotificationTile(item: n, inSheet: false),
                      ]),
                loading: () => const Padding(
                  padding: EdgeInsets.all(AuraSpacing.lg),
                  child: Center(child: CircularProgressIndicator()),
                ),
                error: (error, _) => AuraFailureView(
                  failure: AuraFailure.from(error),
                  showDetail: false,
                  onRetry: () {
                    ref.invalidate(notificationsProvider);
                    ref.invalidate(serverInboxProvider);
                  },
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// A card of rows with a hairline between them, as Settings draws its groups.
class _Card extends StatelessWidget {
  const _Card({required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return AuraCard(
      padding: EdgeInsets.zero,
      child: Column(
        children: [
          for (final (i, child) in children.indexed) ...[
            if (i > 0) const Divider(height: 1),
            child,
          ],
        ],
      ),
    );
  }
}

class _NeedsYouTile extends StatelessWidget {
  const _NeedsYouTile({super.key, required this.item, required this.onOpen});

  final InboxItem item;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final time = MaterialLocalizations.of(context);
    final (icon, line) = inboxItemLook(l10n, item);
    final opens = item.opens;
    final expiresAt = item.expiresAt;
    return AuraListTile(
      icon: icon,
      iconColor: palette.warning,
      title: item.title ?? l10n.approvalCenterUnknownChat,
      subtitle: [
        line,
        if (!item.onThisDevice) l10n.approvalCenterOtherDevice,
        if (expiresAt != null)
          l10n.approvalCenterUntil(time.formatTimeOfDay(TimeOfDay.fromDateTime(expiresAt.toLocal()))),
      ].join(' · '),
      trailing: opens ? TextButton(onPressed: onOpen, child: Text(l10n.inboxOpen)) : null,
      onTap: opens ? onOpen : null,
    );
  }
}
