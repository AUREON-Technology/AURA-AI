// The read-only banner of a workspace over its plan's seats or storage (UX-020, D-BILL-5/6).
//
// The backend refuses turns, uploads, replanning and Engineer pairing in such a workspace (402
// `plan_limit`, `over_seats` / `over_storage`). This says which limit, by how much, and the Owner's
// way out; anyone else is told that only the Owner can act.

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/design_system/design_system.dart';
import '../../../core/network/aura_failure.dart' show formatByteSize;
import '../../../core/workspaces/active_workspace.dart';
import '../../../l10n/l10n.dart';
import '../data/workspace_models.dart';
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

/// The banner above the chat composer, for the workspace the chat runs in. Nothing while the
/// workspace or its usage is loading or unreadable: chat's own 402 still explains a refusal.
class OverLimitChatBanner extends ConsumerWidget {
  const OverLimitChatBanner({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final workspace = ref.watch(currentWorkspaceProvider).value;
    if (workspace == null) return const SizedBox.shrink();
    final usage = ref.watch(planUsageProvider(workspace.id)).value;
    if (usage == null || usage.overLimits.isEmpty) return const SizedBox.shrink();
    return OverLimitBanner(workspace: workspace, overLimits: usage.overLimits);
  }
}
