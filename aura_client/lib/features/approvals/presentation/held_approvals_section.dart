import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/design_system/design_system.dart';
import '../../../core/platform/aura_platform.dart';
import '../../../l10n/l10n.dart';
import '../../chat/data/chat_repository.dart';
import '../data/held_approvals.dart';
import '../data/tool_action_name.dart';

/// The approval center: every held call that waits on the person, across chats, each with a way
/// to the chat where its card is. Nothing here approves or refuses a call, and nothing says one
/// ran: a held call runs only after the person approves it on its card and the server confirms.
/// Shows nothing when no call is waiting.
class HeldApprovalsSection extends ConsumerWidget {
  const HeldApprovalsSection({super.key});

  void _open(BuildContext context, WidgetRef ref, String conversationId) {
    ref.read(activeConversationIdProvider.notifier).setSession(conversationId);
    if (!isDesktopIde) GoRouter.maybeOf(context)?.go('/chat');
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final groups = ref.watch(heldApprovalsProvider);
    if (groups.isEmpty) return const SizedBox.shrink();
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final time = MaterialLocalizations.of(context);
    return ConstrainedBox(
      constraints: const BoxConstraints(maxHeight: 320),
      child: ListView(
        key: const Key('held-approvals'),
        shrinkWrap: true,
        padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, AuraSpacing.md, AuraSpacing.lg, 0),
        children: [
          Row(
            children: [
              Text(l10n.approvalCenterHeader, style: Theme.of(context).textTheme.labelLarge),
              const SizedBox(width: AuraSpacing.sm),
              AuraStatusBadge(label: '${groups.length}', tone: AuraStatusTone.attention),
            ],
          ),
          const SizedBox(height: AuraSpacing.xs),
          Text(l10n.approvalCenterNote, style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
          const SizedBox(height: AuraSpacing.sm),
          for (final group in groups)
            AuraListTile(
              key: Key('held-approval-${group.conversationId ?? 'none'}-${group.onThisDevice ? 'here' : 'server'}'),
              icon: Icons.pending_actions_outlined,
              iconColor: palette.warning,
              title: group.title ?? l10n.approvalCenterUnknownChat,
              subtitle: [
                heldCallsLine(l10n, group.calls),
                if (!group.onThisDevice) l10n.approvalCenterOtherDevice,
                if (group.expiresAt != null)
                  l10n.approvalCenterUntil(time.formatTimeOfDay(TimeOfDay.fromDateTime(group.expiresAt!.toLocal()))),
              ].join(' · '),
              trailing: group.conversationId == null
                  ? null
                  : TextButton(
                      onPressed: () => _open(context, ref, group.conversationId!),
                      child: Text(l10n.approvalCenterOpen),
                    ),
              onTap: group.conversationId == null ? null : () => _open(context, ref, group.conversationId!),
            ),
          const Divider(height: AuraSpacing.lg),
        ],
      ),
    );
  }
}
