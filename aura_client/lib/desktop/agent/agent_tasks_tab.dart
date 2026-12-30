/// The Agent panel's Tasks tab: the agent tasks the server holds, the recorded runs and the
/// background work in one list, grouped by what waits for the person, what runs and what finished
/// lately -- then the daemon's task branches (once "Agent tasks" in Source Control).
///
/// It reads the same three lists the Agent activity page joins (`joinActivity`), and the same
/// task tile the Tasks panel drew (Review, Stop), so neither can disagree with this about what a
/// task is. Like that page, it reads the lists again every few seconds only while something is
/// running or waiting.
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/desktop/control_center/agent_tasks_section.dart';
import 'package:aura_client/desktop/tasks/tasks_panel.dart' show TaskPanelTile, cancelAgentTask;
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/engineering/data/agent_task_outbox.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/background_subtasks_repository.dart';
import 'package:aura_client/features/engineering/presentation/agent_activity_center_page.dart';
import 'package:aura_client/features/engineering/presentation/background_subtask_sheet.dart'
    show backgroundSubtaskStatusLabel, showBackgroundSubtask;
import 'package:aura_client/features/engineering/presentation/run_timeline_sheet.dart' show runStatusLabel, runTitle, showRunTimeline;
import 'package:aura_client/l10n/l10n.dart';

/// How many finished items the tab keeps under "Done recently"; the rest are one click away in
/// the Agent activity page.
const int kAgentTasksTabDoneLimit = 8;

/// Below this panel width New task shows as an icon with its name as the tooltip, as the old Tasks
/// panel drew it: beside the three icon buttons a label would have no room at the panel's 180 px
/// minimum, which the smallest window always gives it.
const double kAgentTasksTabLabelledNewMinWidth = 220;

class AgentTasksTab extends ConsumerStatefulWidget {
  const AgentTasksTab({super.key, this.pollEvery = kAgentActivityPollEvery});

  final Duration pollEvery;

  @override
  ConsumerState<AgentTasksTab> createState() => _AgentTasksTabState();
}

class _AgentTasksTabState extends ConsumerState<AgentTasksTab> {
  Timer? _poll;

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  void _refresh() {
    ref.invalidate(agentTasksProvider);
    ref.invalidate(agentActivityRunsProvider);
    ref.invalidate(backgroundSubtasksProvider);
  }

  /// Poll only while something is running or waiting; stop once nothing is.
  void _keepFresh(bool live) {
    if (!live) {
      _poll?.cancel();
      _poll = null;
      return;
    }
    _poll ??= Timer.periodic(widget.pollEvery, (_) {
      if (mounted) _refresh();
    });
  }

  Widget _heading(BuildContext context, ActivityBucket bucket, String label) {
    final palette = AuraPalette.of(context);
    return Padding(
      key: Key('ide-agent-tasks-group-${bucket.name}'),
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
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final owner = ref.watch(authProvider.select((a) => a.value?.id)) ?? '';
    final unsent = ref.watch(agentTaskOutboxProvider.select((s) => s.forOwner(owner).length));
    final tasks = ref.watch(agentTasksProvider);
    final runs = ref.watch(agentActivityRunsProvider);
    final subtasks = ref.watch(backgroundSubtasksProvider);

    // One row per project, as the Tasks panel listed them: its latest task.
    final projects = groupProjects(tasks.value ?? const <AgentTask>[]);
    final projectOf = {for (final project in projects) project.latest.id: project};
    final items = joinActivity(
      tasks: [for (final project in projects) project.latest],
      runs: runs.value?.runs ?? const [],
      subtasks: subtasks.value?.tasks ?? const [],
    );
    final live = items.any((i) => i.bucket == ActivityBucket.working || i.bucket == ActivityBucket.needsYou);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _keepFresh(live);
    });

    bool pending(AsyncValue<Object?> value) => !value.hasValue && !value.hasError;
    final loading = pending(tasks) || pending(runs) || pending(subtasks);
    final failures = [
      if (tasks.hasError && !tasks.hasValue) (const Key('ide-agent-tasks-failed'), l10n.agentActivityTasksFailed),
      if (runs.hasError && !runs.hasValue) (const Key('ide-agent-runs-failed'), l10n.agentActivityRunsFailed),
      if (subtasks.hasError && !subtasks.hasValue)
        (const Key('ide-agent-subtasks-failed'), l10n.agentActivitySubtasksFailed),
    ];

    Widget row(ActivityItem item) {
      final project = item.kind == ActivityKind.task ? projectOf[item.id] : null;
      if (project != null) {
        return TaskPanelTile(project: project, onCancel: () => cancelAgentTask(context, ref, project.latest));
      }
      return _WorkRow(item: item);
    }

    final waiting = items.where((i) => i.bucket == ActivityBucket.needsYou).toList();
    final running = items.where((i) => i.bucket == ActivityBucket.working).toList();
    final done = items
        .where((i) => i.bucket == ActivityBucket.done || i.bucket == ActivityBucket.failed)
        .take(kAgentTasksTabDoneLimit)
        .toList();

    final list = <Widget>[
      for (final (key, message) in failures)
        Padding(
          key: key,
          padding: const EdgeInsets.only(bottom: AuraSpacing.xs),
          child: Row(
            children: [
              Icon(Icons.error_outline, size: 16, color: palette.danger),
              const SizedBox(width: AuraSpacing.xs),
              Expanded(child: Text(message, style: TextStyle(fontSize: 12, color: palette.danger))),
              TextButton(onPressed: _refresh, child: Text(l10n.retry)),
            ],
          ),
        ),
      if (items.isEmpty && loading)
        const Padding(
          padding: EdgeInsets.all(AuraSpacing.lg),
          child: Center(child: CircularProgressIndicator()),
        )
      else if (items.isEmpty && failures.isEmpty)
        Padding(
          padding: const EdgeInsets.all(AuraSpacing.sm),
          child: Text(
            l10n.ideAgentTasksEmpty,
            key: const ValueKey('ide-agent-tasks-empty'),
            style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
          ),
        ),
      if (waiting.isNotEmpty) ...[
        _heading(context, ActivityBucket.needsYou, l10n.ideAgentTasksWaiting),
        for (final item in waiting) row(item),
      ],
      if (running.isNotEmpty) ...[
        _heading(context, ActivityBucket.working, l10n.ideAgentTasksRunning),
        for (final item in running) row(item),
      ],
      if (done.isNotEmpty) ...[
        _heading(context, ActivityBucket.done, l10n.ideAgentTasksDone),
        for (final item in done) row(item),
      ],
      // The server hands back at most this many tasks and has no next page (UX-002).
      if ((tasks.value?.length ?? 0) >= kAgentTaskListLimit)
        Padding(
          padding: const EdgeInsets.all(AuraSpacing.xs),
          child: Text(
            l10n.agentTasksCutoffNote(kAgentTaskListLimit),
            key: const ValueKey('ide-tasks-cutoff'),
            style: Theme.of(context).textTheme.labelSmall?.copyWith(color: palette.textSecondary),
          ),
        ),
    ];

    return LayoutBuilder(
      builder: (context, constraints) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsetsDirectional.only(start: AuraSpacing.xs, end: AuraSpacing.xs),
            child: Row(
              children: [
                // Takes all the room the icons leave, so a long name shortens instead of
                // overflowing.
                Expanded(
                  child: Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: constraints.maxWidth >= kAgentTasksTabLabelledNewMinWidth
                        ? TextButton.icon(
                            key: const ValueKey('ide-tasks-new'),
                            icon: const Icon(Icons.add, size: 16),
                            label: Text(l10n.ideAgentTasksNew, overflow: TextOverflow.ellipsis),
                            onPressed: () => context.push('/engineer-tasks/new'),
                          )
                        : IconButton(
                            key: const ValueKey('ide-tasks-new'),
                            tooltip: l10n.ideAgentTasksNew,
                            icon: const Icon(Icons.add, size: 18),
                            visualDensity: VisualDensity.compact,
                            onPressed: () => context.push('/engineer-tasks/new'),
                          ),
                  ),
                ),
                IconButton(
                  key: const ValueKey('ide-tasks-refresh'),
                  tooltip: l10n.ideTasksRefresh,
                  icon: const Icon(Icons.refresh, size: 18),
                  visualDensity: VisualDensity.compact,
                  onPressed: _refresh,
                ),
                IconButton(
                  key: const ValueKey('ide-tasks-activity'),
                  tooltip: l10n.ideTasksActivity,
                  icon: const Icon(Icons.dashboard_outlined, size: 18),
                  visualDensity: VisualDensity.compact,
                  onPressed: () => context.push(kAgentActivityPath),
                ),
                IconButton(
                  key: const ValueKey('ide-tasks-open-all'),
                  tooltip: l10n.ideTasksOpenAll,
                  icon: const Icon(Icons.open_in_new, size: 18),
                  visualDensity: VisualDensity.compact,
                  onPressed: () => context.push('/engineer-tasks'),
                ),
              ],
            ),
          ),
          if (unsent > 0)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
              child: Text(
                l10n.ideTasksUnsent(unsent),
                key: const ValueKey('ide-tasks-unsent'),
                style: Theme.of(context).textTheme.labelMedium?.copyWith(color: palette.warning),
              ),
            ),
          Expanded(
            child: ListView(
              key: const ValueKey('ide-agent-tasks-list'),
              padding: const EdgeInsets.all(AuraSpacing.sm),
              children: list,
            ),
          ),
          // Never more than half, so the list above stays usable however many branches there are.
          ConstrainedBox(
            constraints: BoxConstraints(maxHeight: constraints.maxHeight / 2),
            child: AgentTasksSection(title: l10n.ideAgentTaskBranches),
          ),
        ],
      ),
    );
  }
}

/// A run or a piece of background work: its status in words, what it is about, and its kind and
/// agent. Opens its timeline or its details.
class _WorkRow extends StatelessWidget {
  const _WorkRow({required this.item});

  final ActivityItem item;

  void _open(BuildContext context) {
    switch (item.kind) {
      case ActivityKind.run:
        showRunTimeline(context, item.id);
      case ActivityKind.subtask:
        unawaited(showBackgroundSubtask(context, item.subtask!));
      case ActivityKind.task:
        unawaited(context.push('/engineer-tasks/${Uri.encodeComponent(item.id)}'));
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final (String title, String agent, String status, String kind, IconData icon) = switch (item.kind) {
      ActivityKind.run => (
          runTitle(
            l10n,
            goalPreview: item.run!.goalPreview,
            agent: item.run!.agent,
            createdAt: item.run!.createdAt,
          ),
          item.run!.agent,
          runStatusLabel(l10n, item.run!.status),
          l10n.agentActivityKindRun,
          Icons.smart_toy_outlined,
        ),
      ActivityKind.subtask => (
          item.subtask!.subtask.isEmpty ? item.subtask!.agent : item.subtask!.subtask,
          item.subtask!.agent,
          backgroundSubtaskStatusLabel(l10n, item.subtask!),
          l10n.agentActivityKindSubtask,
          Icons.low_priority,
        ),
      ActivityKind.task => (
          item.task!.goal,
          item.task!.persona,
          bucketLabel(l10n, item.bucket),
          l10n.agentActivityKindTask,
          Icons.assignment_outlined,
        ),
    };
    final color = switch (item.bucket) {
      ActivityBucket.working => palette.textSecondary,
      ActivityBucket.needsYou => palette.warning,
      ActivityBucket.done => palette.success,
      ActivityBucket.failed => palette.danger,
    };
    final run = item.run;
    // A run's title already says what kind it is, so its line says how much it did.
    final meta = run != null
        ? l10n.runActions(run.toolCalls)
        : [kind, if (agent.isNotEmpty) agent].join(' · ');
    return Padding(
      padding: const EdgeInsets.only(bottom: AuraSpacing.xs),
      child: AuraCard(
        key: ValueKey('ide-agent-${item.kind.name}-${item.id}'),
        onTap: () => _open(context),
        semanticLabel: '$kind, $title, $status',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                // Colour is not the only signal: the icon and the words say the same thing.
                Icon(icon, size: 14, color: color),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    status,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(context).textTheme.labelMedium?.copyWith(fontWeight: FontWeight.w600, color: color),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 2),
            Text(
              title,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              textDirection: directionOfText(title),
              style: Theme.of(context).textTheme.bodySmall,
            ),
            Text(meta, style: TextStyle(fontSize: 11, color: palette.textSecondary)),
          ],
        ),
      ),
    );
  }
}
