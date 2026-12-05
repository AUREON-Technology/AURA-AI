import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/engineer/workspaces_panel.dart';
import 'package:aura_client/core/ai/engineer/engineer_workspaces.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart' show AgentInfo, agentsProvider;
import 'package:aura_client/l10n/l10n.dart';

import '../data/agent_task_repository.dart';
import 'agent_tasks_page.dart' show agentTaskStatusLabel;
import 'engineer_activity_page.dart';

/// Durable history of everything the Engineer agent has done: PRs opened, branches created,
/// commits made, sandbox commands run -- across every conversation, not scoped to one chat.
/// Unlike the in-chat step log and confirmation card, this survives the conversation being
/// archived and a reinstall (it reads straight from the backend's `EngineerRunStore`, not local
/// Drift state).
///
/// Persistent workspaces (ADR-013) live above the run list: a workspace is server-side state
/// with a deadline, and this page is the only engineer surface reachable from Settings and the
/// persona picker.
class EngineerHistoryPage extends ConsumerWidget {
  const EngineerHistoryPage({
    super.key,
    @visibleForTesting this.isWeb = kIsWeb,
  });

  /// Whether to lay out as the web build does on a wide window: the run list beside the open
  /// run. A parameter only so a test can ask the web's answer on the test host.
  final bool isWeb;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    // Audit E5 (2026-11-30): the tab showed everything -- pairing, GitHub, tasks -- to an account
    // the server will not give the Engineer, which then failed step by step. The server's own
    // verdict (`/agents`, `usable`) decides; while it loads, or on an older server, nothing hides.
    final agents = ref.watch(agentsProvider).value ?? const <AgentInfo>[];
    final locked = agents.any((a) => a.id == 'engineer' && !a.usable);
    // Audit E1: usable by this account, but this server has no model allowed to run it.
    final unservable = !locked && agents.any((a) => a.id == 'engineer' && !a.servable);

    return Scaffold(
      backgroundColor: palette.background,
      // UX-01: starting a project is a labelled action, not an icon to discover -- and a floating
      // one, so it fits a phone's app bar, which a labelled button there overflowed.
      floatingActionButton: FloatingActionButton.extended(
        key: const ValueKey('engineer-new-project-button'),
        icon: const Icon(Icons.add_box_outlined),
        label: Text(context.l10n.newProjectTitle),
        onPressed: () => context.push('/engineer-tasks/new'),
      ),
      appBar: AppBar(
        backgroundColor: palette.background,
        title: Text(context.l10n.settingsEngineerTitle),
        actions: locked ? const [] : [
          IconButton(
            key: const ValueKey('engineer-tasks-button'),
            tooltip: context.l10n.engineeringTasksTooltip,
            icon: const Icon(Icons.task_alt_outlined),
            onPressed: () => context.push('/engineer-tasks'),
          ),
          IconButton(
            key: const ValueKey('engineer-run-search-button'),
            tooltip: context.l10n.engineeringRunSearchTooltip,
            icon: const Icon(Icons.manage_search),
            onPressed: () => context.push('/engineer-runs'),
          ),
          IconButton(
            key: const ValueKey('engineer-usage-button'),
            tooltip: context.l10n.engineeringUsageTooltip,
            icon: const Icon(Icons.bar_chart_outlined),
            onPressed: () => context.push('/usage'),
          ),
          IconButton(
            tooltip: context.l10n.engineeringDesktopDaemonTooltip,
            icon: const Icon(Icons.dns_outlined),
            onPressed: () => context.push('/engineer-daemon'),
          ),
        ],
      ),
      body: locked || unservable
          ? Center(
              key: const ValueKey('engineer-unavailable'),
              child: Padding(
                padding: const EdgeInsets.all(AuraSpacing.xl),
                child: locked
                    ? AuraEmptyState(
                        icon: Icons.lock_outline,
                        title: context.l10n.engineerUnavailableTitle,
                        message: context.l10n.engineerUnavailableMessage,
                      )
                    : AuraEmptyState(
                        key: const ValueKey('engineer-unservable'),
                        icon: Icons.cloud_off_outlined,
                        title: context.l10n.engineerUnservableTitle,
                        message: context.l10n.engineerUnavailableNotice,
                      ),
              ),
            )
          : EngineerRunsView(
              isWeb: isWeb,
              alsoRefresh: () => ref.refresh(engineerWorkspacesProvider.future),
              leadingSlivers: const [
                SliverPadding(
                  padding: EdgeInsets.fromLTRB(AuraSpacing.md, AuraSpacing.md, AuraSpacing.md, 0),
                  sliver: SliverToBoxAdapter(child: EngineerWorkspacesPanel()),
                ),
                SliverPadding(
                  padding: EdgeInsets.fromLTRB(AuraSpacing.md, AuraSpacing.md, AuraSpacing.md, 0),
                  sliver: SliverToBoxAdapter(child: _ProjectsInProgress()),
                ),
              ],
            ),
    );
  }
}

/// The projects not yet finished, on the Engineer page itself (UX-03): the runs below are what
/// the Engineer did; these are what the person is waiting on. Nothing while loading, on an error
/// (the projects page says why) or when every project is done.
class _ProjectsInProgress extends ConsumerWidget {
  const _ProjectsInProgress();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final projects = (ref.watch(agentTasksProvider).asData?.value ?? const <AgentTask>[]);
    final open = groupProjects(projects).where((p) => p.inProgress).take(3).toList();
    if (open.isEmpty) return const SizedBox.shrink();
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    return Column(
      key: const ValueKey('history-projects-in-progress'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        AuraSectionHeader(title: l10n.historyProjectsHeading),
        for (final p in open)
          Padding(
            padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
            child: AuraCard(
              onTap: () => context.push('/engineer-tasks/${p.latest.id}'),
              child: Row(
                children: [
                  Expanded(child: Text(p.goal, maxLines: 2, overflow: TextOverflow.ellipsis)),
                  const SizedBox(width: AuraSpacing.sm),
                  Flexible(
                    child: Text(
                      agentTaskStatusLabel(l10n, p.latest.status),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: text.labelMedium?.copyWith(color: palette.warning, fontWeight: FontWeight.w600),
                    ),
                  ),
                ],
              ),
            ),
          ),
        Align(
          alignment: AlignmentDirectional.centerEnd,
          child: TextButton(
            key: const ValueKey('history-see-all-projects'),
            onPressed: () => context.push('/engineer-tasks'),
            child: Text(l10n.historySeeAllProjects),
          ),
        ),
      ],
    );
  }
}
