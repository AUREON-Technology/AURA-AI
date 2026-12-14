/// The Agent panel: one place in the primary sidebar for chats, tasks (with runs, background work
/// and task branches) and approvals (2026-12-13, docs/plans/simpler-ide-layout_plan.md). It took
/// the place of the Tasks panel, of Source Control's "Agent tasks" section and of the status bar's
/// approvals dialog.
///
/// The tab shown is [LayoutState.agentTab], so a command, the inbox or the status bar can open the
/// panel on the tab they are about.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/agent/agent_approvals_tab.dart';
import 'package:aura_client/desktop/agent/agent_chats_tab.dart';
import 'package:aura_client/desktop/agent/agent_tasks_tab.dart';
import 'package:aura_client/desktop/inbox/ide_inbox.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/l10n/l10n.dart';

class AgentHubPanel extends ConsumerWidget {
  const AgentHubPanel({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final tab = ref.watch(layoutNotifierProvider.select((s) => s.agentTab));
    final approvals = ref.watch(ideApprovalCountProvider);

    return Material(
      color: palette.panel,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.md, 0),
            child: Semantics(
              header: true,
              child: Text(
                l10n.ideActivityAgent.toUpperCase(),
                style: Theme.of(context).textTheme.labelMedium?.copyWith(
                      fontWeight: FontWeight.w600,
                      letterSpacing: 0.6,
                      color: palette.textSecondary,
                    ),
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: AuraSpacing.xs),
            child: Row(
              children: [
                for (final t in IdeAgentTab.values)
                  Flexible(
                    child: _Tab(
                      key: ValueKey('ide-agent-tab-${t.name}'),
                      label: switch (t) {
                        IdeAgentTab.chats => l10n.ideAgentTabChats,
                        IdeAgentTab.tasks => l10n.ideAgentTabTasks,
                        IdeAgentTab.approvals =>
                          approvals > 0 ? l10n.ideAgentTabApprovalsCount(approvals) : l10n.ideAgentTabApprovals,
                      },
                      selected: t == tab,
                      attention: t == IdeAgentTab.approvals && approvals > 0,
                      onTap: () => ref.read(layoutNotifierProvider.notifier).selectAgentTab(t),
                    ),
                  ),
              ],
            ),
          ),
          Divider(height: 1, color: palette.border),
          Expanded(
            child: switch (tab) {
              IdeAgentTab.chats => const AgentChatsTab(),
              IdeAgentTab.tasks => const AgentTasksTab(),
              IdeAgentTab.approvals => const AgentApprovalsTab(),
            },
          ),
        ],
      ),
    );
  }
}

/// One tab: its name, underlined in the brand colour while selected. [attention] tints the name
/// of a tab that holds something waiting for the person; its count is in the name itself, so the
/// colour is never the only signal.
class _Tab extends StatelessWidget {
  const _Tab({
    super.key,
    required this.label,
    required this.selected,
    required this.attention,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final bool attention;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final color = selected ? palette.textPrimary : (attention ? palette.warning : palette.textSecondary);
    return Semantics(
      button: true,
      selected: selected,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(AuraRadius.sm),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: AuraSpacing.xs),
          decoration: BoxDecoration(
            border: Border(
              bottom: BorderSide(color: selected ? palette.brand : Colors.transparent, width: 2),
            ),
          ),
          child: Text(
            label,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: Theme.of(context).textTheme.labelLarge?.copyWith(
                  color: color,
                  fontWeight: selected ? FontWeight.w600 : FontWeight.w500,
                ),
          ),
        ),
      ),
    );
  }
}
