// The read-only banner of a workspace over its plan's seats (UX-020, D-BILL-5), and the lighter one of a
// workspace whose stored files are over its plan, where only uploads stop (2026-12-28).
//
// Over its seats, the backend refuses turns, uploads, replanning and Engineer pairing (402 `plan_limit`,
// `over_seats`). A server from before 2026-12-28 did the same for storage, and says so the same way. This says which limit, by how much, and the Owner's
// way out; anyone else is told that only the Owner can act.

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/design_system/design_system.dart';
import '../../../core/network/aura_failure.dart' show formatByteSize;
import '../../../core/workspaces/active_workspace.dart';
import '../../../l10n/l10n.dart';
import '../data/workspace_models.dart';
import '../../library/presentation/library_page.dart' show LibraryTab;
import 'plan_page.dart' show planUsageProvider;
import 'workspace_providers.dart';

/// The banner's sentence: the title, each exceeded limit, and the next step for this person.
String overLimitMessage(AppLocalizations l10n, WorkspaceSummary workspace, Map<String, LimitExcess> over) {
  final parts = <String>[l10n.overLimitTitle];
  final seats = over['seats'];
  final storage = over['storage'];
  if (seats != null) parts.add(l10n.overLimitSeats(seats.used, seats.allowed, seats.over));
  if (storage != null) {
    parts.add(l10n.overLimitStorage(
        formatByteSize(storage.used), formatByteSize(storage.allowed), formatByteSize(storage.over)));
  }
  if (!workspace.isOwner) {
    parts.add(l10n.overLimitMember);
  } else {
    if (seats != null) parts.add(l10n.overLimitOwnerSeats(seats.over));
    if (storage != null) parts.add(l10n.overLimitOwnerStorage(formatByteSize(storage.over)));
  }
  return parts.join(' ');
}

class OverLimitBanner extends StatelessWidget {
  const OverLimitBanner({super.key, required this.workspace, required this.overLimits, this.onPlanPage = false});

  final WorkspaceSummary workspace;
  final Map<String, LimitExcess> overLimits;

  /// On the plan page the upgrade is right below, so the only action offered is members.
  final bool onPlanPage;

  @override
  Widget build(BuildContext context) {
    if (overLimits.isEmpty) return const SizedBox.shrink();
    final l10n = context.l10n;
    String? label;
    VoidCallback? action;
    if (workspace.isOwner) {
      if (workspace.isTeam && overLimits.containsKey('seats')) {
        label = l10n.overLimitManageMembers;
        action = () => context.push('/workspaces/${Uri.encodeComponent(workspace.id)}');
      } else if (!onPlanPage) {
        label = l10n.seePlans;
        action = () => context.push('/plan');
      }
    }
    return AuraBanner(
      key: const Key('over-limit-banner'),
      icon: Icons.lock_outline,
      message: overLimitMessage(l10n, workspace, overLimits),
      actionLabel: label,
      onAction: action,
    );
  }
}

/// The stored files are over the plan: chat goes on and new uploads wait (2026-12-28). Says by how much,
/// and gives whoever can act the documents to delete from. The plans are one tap further, on the plan
/// page or from a refused upload.
class UploadsPausedBanner extends StatelessWidget {
  const UploadsPausedBanner({super.key, required this.workspace, required this.usage});

  final WorkspaceSummary workspace;
  final PlanUsage usage;

  @override
  Widget build(BuildContext context) {
    final paused = usage.uploadsPaused;
    if (paused == null) return const SizedBox.shrink();
    final l10n = context.l10n;
    final over = formatByteSize(paused.over);
    final plan = planLabel(context, usage.plan);
    final mine = !workspace.isTeam || workspace.isOwner;
    return AuraBanner(
      key: const Key('uploads-paused-banner'),
      icon: Icons.cloud_off_outlined,
      message: mine ? l10n.uploadsPausedYours(over, plan) : l10n.uploadsPausedMember(over, plan),
      actionLabel: mine ? l10n.uploadsPausedManage : null,
      onAction: mine ? () => context.push(LibraryTab.documents.location) : null,
    );
  }
}

/// The banner above the chat composer, for the workspace the chat runs in. Nothing while the
/// workspace or its usage is loading or unreadable: chat's own 402 still explains a refusal.
class OverLimitChatBanner extends ConsumerWidget {
  const OverLimitChatBanner({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final workspace = ref.watch(currentWorkspaceProvider).value;
    if (workspace == null) return const SizedBox.shrink();
    final usage = ref.watch(planUsageProvider(workspace.id)).value;
    if (usage == null) return const SizedBox.shrink();
    if (usage.overLimits.isEmpty) return UploadsPausedBanner(workspace: workspace, usage: usage);
    return OverLimitBanner(workspace: workspace, overLimits: usage.overLimits);
  }
}
