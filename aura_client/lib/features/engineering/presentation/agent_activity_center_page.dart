// UX-09: one place to see what the agents are doing. It joins the three lists the server already
// keeps -- agent tasks (`/agents/tasks`), recorded runs (`/agents/runs/search`) and background
// subtasks (`/agents/subtasks`) -- and groups them by what each record says: working, waiting on
// the person, done, failed or stopped. Nothing is inferred beyond those statuses, and no new
// endpoint is used: the page reads the same lists their own pages read, and polls them only while
// something is still working or waiting.
//
// A task that names the run it started (`run_id`) is shown once, as the task, with that run's step
// and tool counts under it; the run is not listed a second time.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/agent_task_repository.dart';
import '../data/background_subtasks_repository.dart';
import '../data/run_history_repository.dart';
import 'agent_tasks_page.dart' show agentTaskStatusLabel;
import 'background_subtask_sheet.dart' show backgroundSubtaskStatusLabel, showBackgroundSubtask;
import 'run_timeline_sheet.dart' show runStatusLabel, runTitle, showRunTimeline;

/// The route of the page.
const String kAgentActivityPath = '/engineer-agent-activity';

/// How often the lists are read again while something is working or waiting.
const Duration kAgentActivityPollEvery = Duration(seconds: 5);

/// The newest recorded runs the page reads (the same list the run history opens on).
final agentActivityRunsProvider = FutureProvider.autoDispose<RunSearchResult>(
  (ref) => ref.read(runHistoryRepositoryProvider).search(),
);

enum ActivityBucket { working, needsYou, done, failed }

enum ActivityKind { task, run, subtask }

/// One row: a task, a run or a background subtask, with the bucket its own status puts it in.
@immutable
class ActivityItem {
  const ActivityItem._({
    required this.kind,
    required this.id,
    required this.bucket,
    required this.at,
    this.task,
    this.run,
    this.subtask,
    this.linkedRun,
  });

  factory ActivityItem.task(AgentTask task, {AgentRunSummary? linkedRun}) => ActivityItem._(
        kind: ActivityKind.task,
        id: task.id,
        bucket: bucketForTask(task.status),
        at: task.createdAt,
        task: task,
        linkedRun: linkedRun,
      );

  factory ActivityItem.run(AgentRunSummary run) =>
      ActivityItem._(kind: ActivityKind.run, id: run.id, bucket: bucketForRun(run.status), at: run.createdAt, run: run);

  factory ActivityItem.subtask(BackgroundSubtask subtask) => ActivityItem._(
        kind: ActivityKind.subtask,
        id: subtask.id,
        bucket: bucketForSubtask(subtask),
        at: subtask.createdAt,
        subtask: subtask,
      );

  final ActivityKind kind;
  final String id;
  final ActivityBucket bucket;

  /// When the record was made, as the server sent it; null when it sent none.
  final DateTime? at;
  final AgentTask? task;
  final AgentRunSummary? run;
  final BackgroundSubtask? subtask;

  /// The run a task started, when the task named it and the run is in the list read.
  final AgentRunSummary? linkedRun;
}

/// A task's bucket from its status. An unknown status counts as working, so it is never filed as
/// done or failed on a guess.
ActivityBucket bucketForTask(String status) => switch (status) {
      'awaiting_approval' || 'plan_ready' => ActivityBucket.needsYou,
      'succeeded' || 'plan_approved' || 'plan_revised' => ActivityBucket.done,
      'failed' || 'cancelled' || 'plan_rejected' => ActivityBucket.failed,
      _ => ActivityBucket.working,
    };

/// A run's bucket from its status. `partial` did not do all it set out to, so it is filed with the
/// failures rather than as done.
ActivityBucket bucketForRun(String status) => switch (status) {
      'awaiting_approval' => ActivityBucket.needsYou,
      'completed' => ActivityBucket.done,
      'failed' || 'partial' || 'budget_exhausted' || 'cancelled' || 'stuck' => ActivityBucket.failed,
      _ => ActivityBucket.working,
    };

ActivityBucket bucketForSubtask(BackgroundSubtask subtask) {
  if (subtask.isActive) return ActivityBucket.working;
  return switch (subtask.status) {
    'succeeded' => ActivityBucket.done,
    'failed' || 'cancelled' || 'interrupted' => ActivityBucket.failed,
    _ => ActivityBucket.working,
  };
}

/// The three lists as one, newest first. A run a task names is folded into that task's row.
List<ActivityItem> joinActivity({
  List<AgentTask> tasks = const [],
  List<AgentRunSummary> runs = const [],
  List<BackgroundSubtask> subtasks = const [],
}) {
  final runsById = {for (final r in runs) r.id: r};
  final claimed = <String>{};
  final items = <ActivityItem>[];
  for (final task in tasks) {
    final runId = task.runId;
    final linked = runId == null ? null : runsById[runId];
    if (linked != null) claimed.add(linked.id);
    items.add(ActivityItem.task(task, linkedRun: linked));
  }
  for (final run in runs) {
    if (!claimed.contains(run.id)) items.add(ActivityItem.run(run));
  }
  for (final s in subtasks) {
    items.add(ActivityItem.subtask(s));
  }
  // Newest first; a record with no time goes last rather than being given one.
  items.sort((a, b) {
    final x = a.at;
    final y = b.at;
    if (x == null && y == null) return 0;
    if (x == null) return 1;
    if (y == null) return -1;
    return y.compareTo(x);
  });
  return items;
}

/// A recorded duration as minutes and seconds (`3:05`), digits only so it reads the same in any
/// language.
String formatElapsed(double seconds) {
  final total = seconds.round();
  final h = total ~/ 3600;
  final m = (total % 3600) ~/ 60;
  final s = (total % 60).toString().padLeft(2, '0');
  return h > 0 ? '$h:${m.toString().padLeft(2, '0')}:$s' : '$m:$s';
}

String bucketLabel(AppLocalizations l10n, ActivityBucket bucket) => switch (bucket) {
      ActivityBucket.working => l10n.agentActivityWorking,
      ActivityBucket.needsYou => l10n.agentActivityNeedsYou,
      ActivityBucket.done => l10n.agentActivityDone,
      ActivityBucket.failed => l10n.agentActivityFailed,
    };

/// Reads the three lists the activity shows again.
void refreshAgentActivity(WidgetRef ref) {
  ref.invalidate(agentTasksProvider);
  ref.invalidate(agentActivityRunsProvider);
  ref.invalidate(backgroundSubtasksProvider);
}

/// The activity page (`/engineer-agent-activity`): [AgentActivityBody] under its own app bar.
class AgentActivityCenterPage extends ConsumerWidget {
  const AgentActivityCenterPage({super.key, this.pollEvery = kAgentActivityPollEvery});

  final Duration pollEvery;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.agentActivityTitle),
        actions: [
          IconButton(
            key: const Key('activity-refresh'),
            tooltip: l10n.retry,
            icon: const Icon(Icons.refresh),
            onPressed: () => refreshAgentActivity(ref),
          ),
        ],
      ),
      body: AgentActivityBody(pollEvery: pollEvery),
    );
  }
}

/// The joined list of tasks, runs and background subtasks, grouped by bucket, with pull to refresh
/// and polling while something is working or waiting. The activity page shows all of it with its
/// bucket filter; Code's Activity tab narrows it to some [kinds] or to what is [runningOnly].
class AgentActivityBody extends ConsumerStatefulWidget {
  const AgentActivityBody({
    super.key,
    this.pollEvery = kAgentActivityPollEvery,
    this.kinds,
    this.runningOnly = false,
    this.showFilter = true,
  });

  final Duration pollEvery;

  /// The kinds of record shown; null shows every kind.
  final Set<ActivityKind>? kinds;

  /// Only what is working or waiting on the person.
  final bool runningOnly;

  /// Whether the intro and the bucket chips are shown (the activity page's own filter).
  final bool showFilter;

  @override
  ConsumerState<AgentActivityBody> createState() => _AgentActivityBodyState();
}

class _AgentActivityBodyState extends ConsumerState<AgentActivityBody> {
  /// Null shows every group.
  ActivityBucket? _filter;
  Timer? _poll;

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  void _refresh() => refreshAgentActivity(ref);

  /// Poll only while something is working or waiting; stop once nothing is.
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

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final tasks = ref.watch(agentTasksProvider);
    final runs = ref.watch(agentActivityRunsProvider);
    final subtasks = ref.watch(backgroundSubtasksProvider);

    final loading = !tasks.hasValue && !tasks.hasError ||
        !runs.hasValue && !runs.hasError ||
        !subtasks.hasValue && !subtasks.hasError;
    final kinds = widget.kinds;
    final items = joinActivity(
      tasks: tasks.value ?? const [],
      runs: runs.value?.runs ?? const [],
      subtasks: subtasks.value?.tasks ?? const [],
    )
        .where((i) => kinds == null || kinds.contains(i.kind))
        .where((i) => !widget.runningOnly || i.bucket == ActivityBucket.working || i.bucket == ActivityBucket.needsYou)
        .toList();
    final live = items.any((i) => i.bucket == ActivityBucket.working || i.bucket == ActivityBucket.needsYou);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _keepFresh(live);
    });

    final counts = {for (final b in ActivityBucket.values) b: items.where((i) => i.bucket == b).length};
    final failures = [
      if (tasks.hasError && !tasks.hasValue) (const Key('activity-tasks-failed'), l10n.agentActivityTasksFailed),
      if (runs.hasError && !runs.hasValue) (const Key('activity-runs-failed'), l10n.agentActivityRunsFailed),
      if (subtasks.hasError && !subtasks.hasValue) (const Key('activity-subtasks-failed'), l10n.agentActivitySubtasksFailed),
    ];

    final children = <Widget>[
      if (widget.showFilter) Text(l10n.agentActivityIntro, style: TextStyle(color: palette.textSecondary)),
      if (live)
        Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.xs),
          child: Text(
            l10n.agentActivityLive,
            key: const Key('activity-live'),
            style: TextStyle(fontSize: 12, color: palette.textSecondary),
          ),
        ),
      const SizedBox(height: AuraSpacing.sm),
      for (final (key, message) in failures)
        Padding(
          padding: const EdgeInsets.only(bottom: AuraSpacing.xs),
          child: Row(
            key: key,
            children: [
              Icon(Icons.error_outline, size: 18, color: palette.danger),
              const SizedBox(width: AuraSpacing.xs),
              Expanded(child: Text(message, style: TextStyle(color: palette.danger))),
              TextButton(onPressed: _refresh, child: Text(l10n.retry)),
            ],
          ),
        ),
      if (widget.showFilter)
        Wrap(
          spacing: AuraSpacing.xs,
          runSpacing: AuraSpacing.xs,
          children: [
            ChoiceChip(
              key: const Key('activity-filter-all'),
              label: Text(l10n.agentActivityChip(l10n.agentActivityAll, items.length)),
              selected: _filter == null,
              onSelected: (_) => setState(() => _filter = null),
            ),
            for (final b in ActivityBucket.values)
              ChoiceChip(
                key: Key('activity-filter-${b.name}'),
                label: Text(l10n.agentActivityChip(bucketLabel(l10n, b), counts[b]!)),
                selected: _filter == b,
                onSelected: (_) => setState(() => _filter = _filter == b ? null : b),
              ),
          ],
        ),
      const SizedBox(height: AuraSpacing.sm),
    ];

    if (loading && items.isEmpty) {
      children.add(const Padding(
        padding: EdgeInsets.all(AuraSpacing.lg),
        child: Center(child: CircularProgressIndicator()),
      ));
    } else if (items.isEmpty) {
      if (failures.isEmpty) {
        children.add(Padding(
          key: const Key('activity-empty'),
          padding: const EdgeInsets.all(AuraSpacing.lg),
          child: Text(l10n.agentActivityEmpty, textAlign: TextAlign.center, style: TextStyle(color: palette.textSecondary)),
        ));
      }
    } else {
      final groups = _filter == null ? ActivityBucket.values : [_filter!];
      var shown = 0;
      for (final b in groups) {
        final inGroup = items.where((i) => i.bucket == b).toList();
        if (inGroup.isEmpty) continue;
        shown += inGroup.length;
        children.add(Padding(
          key: Key('activity-group-${b.name}'),
          padding: const EdgeInsets.only(top: AuraSpacing.sm, bottom: AuraSpacing.xs),
          child: Semantics(
            header: true,
            child: Text(
              bucketLabel(l10n, b),
              style: Theme.of(context).textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w600),
            ),
          ),
        ));
        for (final item in inGroup) {
          children.add(Padding(
            padding: const EdgeInsets.only(bottom: AuraSpacing.xs),
            child: ActivityTile(item: item),
          ));
        }
      }
      if (shown == 0) {
        children.add(Padding(
          key: const Key('activity-empty-group'),
          padding: const EdgeInsets.all(AuraSpacing.lg),
          child: Text(l10n.agentActivityEmptyGroup, textAlign: TextAlign.center, style: TextStyle(color: palette.textSecondary)),
        ));
      }
    }

    return RefreshIndicator(
      onRefresh: () async => _refresh(),
      child: ListView(
        key: const Key('agent-activity'),
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.all(AuraSpacing.md),
        children: children,
      ),
    );
  }
}

/// One row: what the record is, whose it is, when, and its status in words with its own icon.
class ActivityTile extends StatelessWidget {
  const ActivityTile({super.key, required this.item});

  final ActivityItem item;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final (String title, String agent, String status, String kind, IconData kindIcon) = switch (item.kind) {
      ActivityKind.task => (
          item.task!.goal,
          item.task!.persona,
          agentTaskStatusLabel(l10n, item.task!.status),
          l10n.agentActivityKindTask,
          Icons.assignment_outlined,
        ),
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
    };
    final (IconData statusIcon, Color color) = switch (item.bucket) {
      ActivityBucket.working => (Icons.autorenew, palette.warning),
      ActivityBucket.needsYou => (Icons.pan_tool_outlined, palette.brand),
      ActivityBucket.done => (Icons.check_circle_outline, palette.success),
      ActivityBucket.failed => (Icons.error_outline, palette.danger),
    };
    final run = item.run ?? item.linkedRun;
    final at = item.at;
    final meta = [
      kind,
      if (agent.isNotEmpty) agent,
      if (at != null) DateFormat.MMMd().add_jm().format(at.toLocal()),
    ].join(' · ');
    final runLine = run == null
        ? null
        : [
            l10n.runSummaryLine(run.planStepsTotal, run.toolCalls),
            if (run.status != 'running' && run.elapsedSeconds > 0) l10n.agentActivityRanFor(formatElapsed(run.elapsedSeconds)),
          ].join(' · ');
    final tools = run?.tools ?? item.task?.toolsUsed ?? const <String>[];

    return AuraCard(
      key: Key('activity-${item.kind.name}-${item.id}'),
      onTap: () => _open(context),
      semanticLabel: '$kind, $title, $status',
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(kindIcon, size: 20, color: palette.textSecondary),
          const SizedBox(width: AuraSpacing.sm),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  textDirection: directionOfText(title),
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 2),
                Text(meta, style: TextStyle(fontSize: 12, color: palette.textSecondary)),
                if (runLine != null) Text(runLine, style: TextStyle(fontSize: 12, color: palette.textSecondary)),
                if (tools.isNotEmpty)
                  LtrContent(
                    child: Text(
                      tools.take(4).join(', '),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: AuraTypography.code(palette, color: palette.textSecondary, fontSize: 11),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(width: AuraSpacing.sm),
          Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(statusIcon, size: 16, color: color),
              const SizedBox(width: 4),
              Text(status, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: color)),
            ],
          ),
        ],
      ),
    );
  }

  void _open(BuildContext context) {
    switch (item.kind) {
      case ActivityKind.task:
        unawaited(context.push('/engineer-tasks/${Uri.encodeComponent(item.id)}'));
      case ActivityKind.run:
        showRunTimeline(context, item.id);
      case ActivityKind.subtask:
        unawaited(showBackgroundSubtask(context, item.subtask!));
    }
  }
}
