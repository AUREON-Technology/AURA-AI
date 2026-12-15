/// The Tasks panel of the Desktop IDE (WP-04, FR-002, owner decision D-03).
///
/// The Windows and Linux app is the IDE, and until now it could not see the agent tasks the server
/// holds for the person -- a plan waiting for review, a push waiting for approval -- because the
/// Tasks pages were not reachable there. This lists them in the primary sidebar, says which one
/// waits for the person, and opens a task on its own page, where every decision is taken exactly as
/// it is on the phone: each held call is approved on its own (D-7), and stopping asks first.
///
/// It reuses the repository, the grouping, the stop confirmation and the error wording of the
/// mobile Tasks page, so the two cannot disagree about what a task is or what a refusal means.
///
/// Since 2026-12-13 the IDE shows tasks in the Agent panel's Tasks tab (`agent_tasks_tab.dart`),
/// which reuses [TaskPanelTile], [cancelAgentTask] and [waitingTaskCountProvider] from here and
/// adds runs and background work to the same list. [TasksPanel] itself is no longer placed in the
/// shell.
/// It sends nothing itself: starting a project opens the New project page, which checks Engineer
/// consent. Not named "Agent Tasks": the Source Control section of that name lists the daemon's
/// isolated git worktrees, a different thing.
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/engineering/data/agent_task_outbox.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/presentation/agent_activity_center_page.dart' show kAgentActivityPath;
import 'package:aura_client/features/engineering/presentation/agent_task_detail_page.dart';
import 'package:aura_client/features/engineering/presentation/agent_tasks_page.dart' show agentTaskStatusLabel;
import 'package:aura_client/l10n/l10n.dart';

/// How many projects wait for the person: a plan to review or a call to approve. This is what the
/// activity bar's badge counts -- not every task, so the badge means "something needs you".
///
/// It also reads the list again every 30 s, so the badge shows a plan that became ready while the
/// panel is closed. (The open panel reads faster, every 5 s, while something is live.)
final waitingTaskCountProvider = Provider.autoDispose<int>((ref) {
  final timer = Timer.periodic(const Duration(seconds: 30), (_) => ref.invalidate(agentTasksProvider));
  ref.onDispose(timer.cancel);
  final tasks = ref.watch(agentTasksProvider).value ?? const <AgentTask>[];
  return groupProjects(tasks).where((p) => _waits(p.latest.status)).length;
});

bool _waits(String status) => status == 'awaiting_approval' || status == 'plan_ready';

bool _live(String status) => const {'queued', 'running', 'awaiting_approval', 'plan_ready'}.contains(status);

class TasksPanel extends ConsumerStatefulWidget {
  const TasksPanel({super.key});

  @override
  ConsumerState<TasksPanel> createState() => _TasksPanelState();
}

class _TasksPanelState extends ConsumerState<TasksPanel> {
  Timer? _poll;

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  /// Read the list again every few seconds while something on it is live, so a status changes on
  /// its own; stop once nothing is (UX-002, as the Tasks page does).
  void _keepFresh(List<AgentTask> tasks) {
    if (!tasks.any((t) => _live(t.status))) {
      _poll?.cancel();
      _poll = null;
      return;
    }
    _poll ??= Timer.periodic(const Duration(seconds: 5), (_) {
      if (mounted) ref.invalidate(agentTasksProvider);
    });
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final owner = ref.watch(authProvider.select((a) => a.value?.id)) ?? '';
    final unsent = ref.watch(agentTaskOutboxProvider.select((s) => s.forOwner(owner).length));
    final tasksAsync = ref.watch(agentTasksProvider);
    if (tasksAsync.value case final tasks?) _keepFresh(tasks);

    return Scaffold(
      backgroundColor: palette.panel,
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.xs, AuraSpacing.xs),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    l10n.ideTasksTitle,
                    style: Theme.of(context).textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w600),
                  ),
                ),
                IconButton(
                  key: const ValueKey('ide-tasks-new'),
                  tooltip: l10n.ideTasksNew,
                  icon: const Icon(Icons.add_box_outlined, size: 18),
                  onPressed: () => context.push('/engineer-tasks/new'),
                ),
                IconButton(
                  key: const ValueKey('ide-tasks-refresh'),
                  tooltip: l10n.ideTasksRefresh,
                  icon: const Icon(Icons.refresh, size: 18),
                  onPressed: () => ref.invalidate(agentTasksProvider),
                ),
                IconButton(
                  key: const ValueKey('ide-tasks-activity'),
                  tooltip: l10n.ideTasksActivity,
                  icon: const Icon(Icons.dashboard_outlined, size: 18),
                  onPressed: () => context.push(kAgentActivityPath),
                ),
                IconButton(
                  key: const ValueKey('ide-tasks-open-all'),
                  tooltip: l10n.ideTasksOpenAll,
                  icon: const Icon(Icons.open_in_new, size: 18),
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
            child: tasksAsync.when(
              data: (tasks) {
                if (tasks.isEmpty) {
                  return Padding(
                    padding: const EdgeInsets.all(AuraSpacing.md),
                    child: Text(
                      l10n.ideTasksEmpty,
                      key: const ValueKey('ide-tasks-empty'),
                      style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
                    ),
                  );
                }
                final projects = groupProjects(tasks);
                return ListView(
                  padding: const EdgeInsets.all(AuraSpacing.sm),
                  children: [
                    for (final project in projects)
                      TaskPanelTile(project: project, onCancel: () => cancelAgentTask(context, ref, project.latest)),
                    // The server hands back at most this many and has no next page (UX-002).
                    if (tasks.length >= kAgentTaskListLimit)
                      Padding(
                        padding: const EdgeInsets.all(AuraSpacing.xs),
                        child: Text(
                          l10n.agentTasksCutoffNote(kAgentTaskListLimit),
                          key: const ValueKey('ide-tasks-cutoff'),
                          style: Theme.of(context).textTheme.labelSmall?.copyWith(color: palette.textSecondary),
                        ),
                      ),
                  ],
                );
              },
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (err, _) => Padding(
                padding: const EdgeInsets.all(AuraSpacing.sm),
                child: AuraFailureView(
                  failure: AuraFailure.from(err),
                  compact: true,
                  onRetry: () => ref.invalidate(agentTasksProvider),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Stops [task] after asking, as every other place that stops work asks (UX-001), says how it
/// went and reads the list again.
Future<void> cancelAgentTask(BuildContext context, WidgetRef ref, AgentTask task) async {
  if (!await confirmStopTask(context) || !context.mounted) return;
  final messenger = ScaffoldMessenger.of(context);
  final palette = AuraPalette.of(context);
  final l10n = context.l10n;
  try {
    final result = await ref.read(agentTaskRepositoryProvider).cancelTask(task.id);
    AuraSnackbar.showOn(messenger, palette: palette, message: stopTaskMessage(l10n, result), kind: AuraSnackbarKind.info);
  } catch (e) {
    AuraSnackbar.showOn(messenger, palette: palette, message: agentActionErrorText(l10n, e), kind: AuraSnackbarKind.error);
  }
  ref.invalidate(agentTasksProvider);
}

/// One project: its latest status in words, its goal, and Review (when it waits for the person) or
/// Stop (while it runs). Opens the task's own page.
class TaskPanelTile extends StatelessWidget {
  const TaskPanelTile({super.key, required this.project, required this.onCancel});

  final AgentProject project;
  final VoidCallback onCancel;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final task = project.latest;
    final waiting = _waits(task.status);
    final failed = task.isFailed;
    final color = failed
        ? palette.danger
        : waiting
            ? palette.warning
            : task.status == 'succeeded' || task.status == 'plan_approved'
                ? palette.success
                : palette.textSecondary;
    final word = agentTaskStatusLabel(l10n, task.status);
    final cancellable = task.status == 'queued' || task.status == 'running';
    return Semantics(
      label: '$word: ${project.goal}',
      button: true,
      child: Padding(
        padding: const EdgeInsets.only(bottom: AuraSpacing.xs),
        child: AuraCard(
          key: ValueKey('ide-task-${task.id}'),
          onTap: () => context.push('/engineer-tasks/${task.id}'),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  // Colour is not the only signal: an icon and the words say the same thing.
                  Icon(failed ? Icons.error_outline : (waiting ? Icons.hourglass_top : Icons.circle),
                      size: failed || waiting ? 14 : 8, color: color),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      word,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: Theme.of(context).textTheme.labelMedium?.copyWith(fontWeight: FontWeight.w600, color: color),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 2),
              Text(project.goal, maxLines: 2, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.bodySmall),
              if (waiting || cancellable)
                Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: Wrap(
                    spacing: AuraSpacing.sm,
                    children: [
                      if (waiting)
                        TextButton(
                          key: ValueKey('ide-task-review-${task.id}'),
                          onPressed: () => context.push('/engineer-tasks/${task.id}'),
                          child: Text(l10n.agentTaskReview),
                        )
                      else
                        TextButton(
                          key: ValueKey('ide-task-cancel-${task.id}'),
                          onPressed: onCancel,
                          child: Text(l10n.agentTaskCancelTask),
                        ),
                    ],
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
