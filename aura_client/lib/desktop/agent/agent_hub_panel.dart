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
            // Each tab is as wide as its name. An equal share each cut "Approvals" short at the
            // panel's narrowest; a row too narrow for all three continues on the next line.
            child: Wrap(
              children: [
                for (final t in IdeAgentTab.values)
                  _Tab(
                    key: ValueKey('ide-agent-tab-${t.name}'),
                    label: switch (t) {
                      IdeAgentTab.chats => l10n.ideAgentTabChats,
                      IdeAgentTab.tasks => l10n.ideAgentTabTasks,
                      IdeAgentTab.approvals => l10n.ideAgentTabApprovals,
                    },
                    semanticLabel: t == IdeAgentTab.approvals && approvals > 0
                        ? l10n.ideAgentTabApprovalsCount(approvals)
                        : null,
                    count: t == IdeAgentTab.approvals ? approvals : 0,
                    selected: t == tab,
                    onTap: () => ref.read(layoutNotifierProvider.notifier).selectAgentTab(t),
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

/// One tab: its name, underlined in the brand colour while selected. [count] things waiting for the
/// person tint the name and are written beside it, so the colour is never the only signal; a screen
/// reader hears both as [semanticLabel].
class _Tab extends StatelessWidget {
  const _Tab({
    super.key,
    required this.label,
    required this.selected,
    required this.onTap,
    this.semanticLabel,
    this.count = 0,
  });

  final String label;
  final String? semanticLabel;
  final int count;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final color = selected ? palette.textPrimary : (count > 0 ? palette.warning : palette.textSecondary);
    return Semantics(
      button: true,
      selected: selected,
      label: semanticLabel,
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
          child: ExcludeSemantics(
            excluding: semanticLabel != null,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                // Shortened only where the whole panel is narrower than this one name.
                Flexible(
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
                if (count > 0) ...[
                  const SizedBox(width: AuraSpacing.xs),
                  Badge(
                    key: const ValueKey('ide-agent-tab-count'),
                    backgroundColor: palette.warning,
                    textColor: palette.background,
                    label: Text(count > 99 ? '99+' : '$count'),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}
