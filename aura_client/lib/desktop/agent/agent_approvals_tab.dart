/// The Agent panel's Approvals tab: everything that waits for the person's yes or no.
///
/// * **On this computer** -- the commands and file writes the daemon holds (D5/D6), answered here
///   with Approve or Reject, as the status bar's dialog answered them before.
/// * **In chats** -- the calls a chat holds (the approval center's list). Nothing here approves
///   one: each is approved on its own card in its chat, so this only opens the chat.
///
/// Approval history is one link away.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/desktop/approvals/host_approval_tile.dart';
import 'package:aura_client/desktop/inbox/ide_inbox.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/approvals/data/held_approvals.dart';
import 'package:aura_client/features/approvals/data/tool_action_name.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Opens the chat that holds [group]'s calls beside the editor, where each one is approved.
void openHeldApprovalChat(WidgetRef ref, HeldApprovalGroup group) {
  final conversationId = group.conversationId;
  if (conversationId == null) return;
  ref.read(activeConversationIdProvider.notifier).setSession(conversationId);
  ref.read(layoutNotifierProvider.notifier).showChatPanel();
}

/// [group]'s calls (unless [withCalls] is false), whether it is held on another device, and until
/// when it can be approved.
String heldApprovalSubtitle(BuildContext context, HeldApprovalGroup group, {bool withCalls = true}) {
  final l10n = context.l10n;
  final time = MaterialLocalizations.of(context);
  return [
    if (withCalls) heldCallsLine(l10n, group.calls),
    if (!group.onThisDevice) l10n.approvalCenterOtherDevice,
    if (group.expiresAt != null)
      l10n.approvalCenterUntil(time.formatTimeOfDay(TimeOfDay.fromDateTime(group.expiresAt!.toLocal()))),
  ].join(' · ');
}

class AgentApprovalsTab extends ConsumerWidget {
  const AgentApprovalsTab({super.key});

  Widget _heading(BuildContext context, String label, {required Key key}) {
    final palette = AuraPalette.of(context);
    return Padding(
      key: key,
      padding: const EdgeInsetsDirectional.only(start: AuraSpacing.xs, top: AuraSpacing.sm, bottom: AuraSpacing.xs),
      child: Semantics(
        header: true,
        child: Text(
          label,
          style: Theme.of(context).textTheme.labelMedium?.copyWith(
                fontWeight: FontWeight.w600,
                color: palette.textSecondary,
              ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final onThisComputer = ref.watch(approvalNotifierProvider).pendingApprovals;
    // Audit C3: a daemon that could not list its approvals says why, rather than showing none.
    final fetchError = ref.watch(approvalsFetchErrorProvider);
    final inChats = ref.watch(ideHeldApprovalsProvider);
    final nothing = onThisComputer.isEmpty && inChats.isEmpty && fetchError == null;

    return ListView(
      key: const ValueKey('ide-agent-approvals-list'),
      padding: const EdgeInsets.all(AuraSpacing.sm),
      children: [
        if (nothing)
          Padding(
            padding: const EdgeInsets.all(AuraSpacing.sm),
            child: Text(
              l10n.ideApprovalsEmpty,
              key: const ValueKey('ide-agent-approvals-empty'),
              style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
            ),
          ),
        if (onThisComputer.isNotEmpty || fetchError != null) ...[
          _heading(context, l10n.ideApprovalsOnThisComputer, key: const ValueKey('ide-agent-approvals-host')),
          if (fetchError != null)
            Padding(
              padding: const EdgeInsets.only(bottom: AuraSpacing.xs),
              child: Text(
                fetchError,
                key: const ValueKey('approvals-fetch-error'),
                style: TextStyle(fontSize: 12, color: palette.danger),
              ),
            ),
          for (final approval in onThisComputer)
            Padding(
              padding: const EdgeInsets.only(bottom: AuraSpacing.xs),
              child: AuraCard(
                padding: const EdgeInsets.all(AuraSpacing.md),
                child: HostApprovalTile(approval: approval),
              ),
            ),
        ],
        if (inChats.isNotEmpty) ...[
          _heading(context, l10n.ideApprovalsInChats, key: const ValueKey('ide-agent-approvals-chats')),
          Padding(
            padding: const EdgeInsetsDirectional.only(start: AuraSpacing.xs, bottom: AuraSpacing.xs),
            child: Text(
              l10n.approvalCenterNote,
              style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
            ),
          ),
          for (final group in inChats)
            Padding(
              padding: const EdgeInsets.only(bottom: AuraSpacing.xs),
              child: AuraCard(
                key: ValueKey('ide-held-approval-${group.conversationId ?? 'none'}-${group.onThisDevice ? 'here' : 'server'}'),
                padding: const EdgeInsets.all(AuraSpacing.md),
                onTap: group.conversationId == null ? null : () => openHeldApprovalChat(ref, group),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Builder(builder: (context) {
                      final title = group.title ?? l10n.approvalCenterUnknownChat;
                      return Text(
                        title,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        textDirection: directionOfText(title),
                        style: Theme.of(context).textTheme.bodyMedium?.copyWith(fontWeight: FontWeight.w600),
                      );
                    }),
                    const SizedBox(height: 2),
                    Text(
                      heldApprovalSubtitle(context, group),
                      style: TextStyle(fontSize: 12, color: palette.textSecondary),
                    ),
                    if (group.conversationId != null)
                      Align(
                        alignment: AlignmentDirectional.centerEnd,
                        child: TextButton(
                          onPressed: () => openHeldApprovalChat(ref, group),
                          child: Text(l10n.approvalCenterOpen),
                        ),
                      ),
                  ],
                ),
              ),
            ),
        ],
        const SizedBox(height: AuraSpacing.sm),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: TextButton.icon(
            key: const ValueKey('ide-agent-approvals-history'),
            icon: const Icon(Icons.history, size: 16),
            label: Text(l10n.ideApprovalsHistory),
            onPressed: () => context.push('/approvals'),
          ),
        ),
      ],
    );
  }
}
