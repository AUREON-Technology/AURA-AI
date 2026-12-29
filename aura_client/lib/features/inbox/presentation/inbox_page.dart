import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/engineer/engineer_consent_repository.dart' show kEngineerAgentId;
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/features/approvals/data/held_approvals.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/features/inbox/data/inbox_items.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The Inbox (`/inbox`): everything that waits on the person in one place. "Needs you" lists the
/// held approvals of every chat and Code session and the builds waiting on a decision; "Updates"
/// is the notification list. Nothing here approves or refuses: each row opens the chat, session or
/// build whose own card does that, so a decision is always made where it was asked.
class InboxPage extends ConsumerWidget {
  const InboxPage({super.key});

  static const path = '/inbox';

  void _openItem(BuildContext context, WidgetRef ref, InboxItem item) {
    final conversationId = item.conversationId;
    if (conversationId != null) {
      ref.read(activeConversationIdProvider.notifier).setSession(conversationId);
      if (!isDesktopIde) GoRouter.maybeOf(context)?.go('/chat');
      return;
    }
    final route = item.route;
    if (route != null) unawaited(context.push(route));
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final items = inboxItemsFrom(
      held: ref.watch(heldApprovalsProvider),
      engineerConversations:
          (ref.watch(agentConversationsStreamProvider(kEngineerAgentId)).value ?? const <String>[]).toSet(),
      sessions: ref.watch(engineerHomeSessionsProvider).value ?? const <EngineerSession>[],
      builds: groupProjects(ref.watch(agentTasksProvider).value ?? const <AgentTask>[]),
    );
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
            icon: const Icon(Icons.tune),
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
              ..invalidate(agentTasksProvider);
            refreshEngineerSessions(ref);
          },
          child: ListView(
            key: const Key('inbox-list'),
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.all(AuraSpacing.lg).copyWith(bottom: askCopilotClearance),
            children: [
              AuraSectionLabel(l10n.inboxNeedsYou(items.length)),
              if (items.isEmpty)
                Padding(
                  key: const Key('inbox-nothing-waits'),
                  padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.sm, 0, AuraSpacing.sm, AuraSpacing.sm),
                  child: Text(l10n.inboxNothingNeedsYou, style: muted),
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
                      onOpen: () => _openItem(context, ref, item),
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
              const SizedBox(height: AuraSpacing.xl),
              _Card(children: [
                AuraListTile(
                  key: const Key('inbox-approval-history'),
                  icon: Icons.fact_check_outlined,
                  title: l10n.inboxApprovalHistory,
                  subtitle: l10n.inboxApprovalHistorySubtitle,
                  onTap: () => unawaited(context.push('/approvals')),
                ),
              ]),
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
    final (icon, kind) = switch (item.kind) {
      InboxItemKind.chat => (Icons.chat_bubble_outline, l10n.inboxKindChat),
      InboxItemKind.code => (Icons.code, l10n.inboxKindCode),
      InboxItemKind.build => (Icons.construction_outlined, l10n.inboxKindBuild),
    };
    final opens = item.conversationId != null || item.route != null;
    final expiresAt = item.expiresAt;
    return AuraListTile(
      icon: icon,
      iconColor: palette.warning,
      title: item.title ?? l10n.approvalCenterUnknownChat,
      subtitle: [
        kind,
        if (item.detail.isNotEmpty) item.detail,
        if (!item.onThisDevice) l10n.approvalCenterOtherDevice,
        if (expiresAt != null)
          l10n.approvalCenterUntil(time.formatTimeOfDay(TimeOfDay.fromDateTime(expiresAt.toLocal()))),
      ].join(' · '),
      trailing: opens ? TextButton(onPressed: onOpen, child: Text(l10n.inboxOpen)) : null,
      onTap: opens ? onOpen : null,
    );
  }
}
