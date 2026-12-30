import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/task_repository.dart';
import '../domain/task_repeat.dart';
import '../domain/task_when.dart';
import 'tasks_view_model.dart';
import 'widgets/task_sheet.dart';

/// Tasks (`/tasks`): the person's tasks, by when they are due. A tap on one opens it to change; the
/// circle in front of it ticks it.
class TasksPage extends ConsumerStatefulWidget {
  const TasksPage({super.key});

  static const path = '/tasks';

  @override
  ConsumerState<TasksPage> createState() => _TasksPageState();
}

class _TasksPageState extends ConsumerState<TasksPage> {
  bool _showDone = false;

  Future<void> _open([Task? task]) async {
    final result = await showTaskSheet(context, task: task);
    if (result == TaskSheetResult.savedAlertsOff && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(
        key: const ValueKey('tasks-alerts-off'),
        content: Text(context.l10n.tasksSavedAlertsOff),
      ));
    }
    if (result != TaskSheetResult.delete || task == null || !mounted) return;
    final tasks = ref.read(tasksViewModelProvider.notifier);
    // Hidden now, deleted once the Undo window closes (F-34).
    deleteWithUndo(
      context,
      ref,
      key: taskUndoKey(task.id),
      message: context.l10n.tasksTaskDeleted,
      commit: () => tasks.deleteTask(task.id),
    );
  }

  String _title(AppLocalizations l10n, TaskGroup group) => switch (group) {
        TaskGroup.overdue => l10n.tasksGroupOverdue,
        TaskGroup.today => l10n.tasksGroupToday,
        TaskGroup.thisWeek => l10n.tasksGroupThisWeek,
        TaskGroup.later => l10n.tasksGroupLater,
        TaskGroup.noDate => l10n.tasksGroupNoDate,
        TaskGroup.done => l10n.tasksGroupDone,
      };

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final tasks = ref.watch(tasksStreamProvider);
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        leading: sideMenuLeading(context),
        title: Text(l10n.sideMenuTasks, style: Theme.of(context).textTheme.headlineMedium),
        actions: [
          IconButton(
            key: const ValueKey('tasks-add'),
            icon: const Icon(Icons.add),
            tooltip: l10n.tasksNew,
            onPressed: _open,
          ),
          const SizedBox(width: AuraSpacing.xs),
        ],
      ),
      body: AuraReadableWidth(
        enabled: true,
        maxWidth: 720,
        child: tasks.when(
          skipLoadingOnReload: true,
          loading: () => const Center(child: CircularProgressIndicator()),
          error: (error, _) => Center(
            child: SingleChildScrollView(
              child: AuraFailureView(
                failure: AuraFailure.from(error),
                showDetail: false,
                onRetry: () => ref.invalidate(tasksStreamProvider),
              ),
            ),
          ),
          data: (list) => list.isEmpty ? _empty(l10n) : _list(context, l10n, list),
        ),
      ),
    );
  }

  Widget _empty(AppLocalizations l10n) => Center(
        child: SingleChildScrollView(
          child: AuraEmptyState(
            key: const ValueKey('tasks-empty'),
            icon: Icons.check_circle_outline,
            title: l10n.tasksEmptyTitle,
            message: l10n.tasksEmptyMessage,
            actionLabel: l10n.tasksNew,
            onAction: _open,
          ),
        ),
      );

  Widget _list(BuildContext context, AppLocalizations l10n, List<Task> list) {
    final palette = AuraPalette.of(context);
    final now = DateTime.now();
    final groups = groupTasks(list, now);
    return ListView(
      key: const ValueKey('tasks-list'),
      padding: const EdgeInsets.all(AuraSpacing.lg),
      children: [
        for (final MapEntry(key: group, value: tasks) in groups.entries) ...[
          if (group == TaskGroup.done)
            // Done tasks stay out of the way until asked for.
            InkWell(
              key: const ValueKey('tasks-done-toggle'),
              borderRadius: BorderRadius.circular(AuraRadius.md),
              onTap: () => setState(() => _showDone = !_showDone),
              child: Semantics(
                button: true,
                expanded: _showDone,
                child: ConstrainedBox(
                  constraints: const BoxConstraints(minHeight: 48),
                  child: Row(
                    children: [
                      Expanded(child: _heading(context, '${_title(l10n, group)} · ${tasks.length}')),
                      Icon(_showDone ? Icons.expand_less : Icons.expand_more, color: palette.textSecondary),
                    ],
                  ),
                ),
              ),
            )
          else
            Padding(
              padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
              child: _heading(context, _title(l10n, group), late: group == TaskGroup.overdue),
            ),
          if (group != TaskGroup.done || _showDone)
            AuraCard(
              padding: EdgeInsets.zero,
              child: Column(
                children: [
                  for (final (index, task) in tasks.indexed) ...[
                    if (index > 0) Divider(height: 1, color: palette.border),
                    _TaskRow(task: task, group: group, now: now, onOpen: () => _open(task)),
                  ],
                ],
              ),
            ),
          const SizedBox(height: AuraSpacing.lg),
        ],
      ],
    );
  }

  Widget _heading(BuildContext context, String text, {bool late = false}) {
    final palette = AuraPalette.of(context);
    return Semantics(
      header: true,
      child: Text(
        text,
        style: Theme.of(context)
            .textTheme
            .titleSmall
            ?.copyWith(color: late ? palette.danger : palette.textSecondary),
      ),
    );
  }
}

class _TaskRow extends ConsumerWidget {
  const _TaskRow({required this.task, required this.group, required this.now, required this.onOpen});

  final Task task;
  final TaskGroup group;
  final DateTime now;
  final VoidCallback onOpen;

  Future<void> _tick(BuildContext context, WidgetRef ref) async {
    final messenger = ScaffoldMessenger.of(context);
    final l10n = context.l10n;
    final locale = Localizations.localeOf(context).toLanguageTag();
    final following = await ref.read(tasksViewModelProvider.notifier).toggleComplete(task);
    // A repeating task leaves its place in the list without going to Done, so it says where it went.
    if (following == null || !messenger.mounted) return;
    messenger.showSnackBar(SnackBar(
      key: const ValueKey('tasks-comes-back'),
      content: Text(l10n.tasksComesBack(dueLabel(following, DateTime.now(), locale: locale)!)),
    ));
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final due = task.dueDate;
    final when = due == null
        ? null
        : dueLabel(due, now,
            locale: Localizations.localeOf(context).toLanguageTag(), inToday: group == TaskGroup.today);
    final style = Theme.of(context).textTheme;
    return Row(
      children: [
        IconButton(
          key: ValueKey('task-tick-${task.id}'),
          tooltip: task.isCompleted ? l10n.taskMarkNotDone : l10n.taskMarkDone,
          icon: Icon(
            task.isCompleted ? Icons.check_circle : Icons.radio_button_unchecked,
            color: task.isCompleted ? palette.success : palette.textSecondary,
          ),
          onPressed: () => _tick(context, ref),
        ),
        Expanded(
          child: InkWell(
            key: ValueKey('task-row-${task.id}'),
            onTap: onOpen,
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 56),
              child: Padding(
                padding: const EdgeInsetsDirectional.fromSTEB(
                    AuraSpacing.xs, AuraSpacing.sm, AuraSpacing.lg, AuraSpacing.sm),
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      task.title,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: style.titleSmall?.copyWith(
                        color: task.isCompleted ? palette.textSecondary : null,
                        decoration: task.isCompleted ? TextDecoration.lineThrough : null,
                      ),
                    ),
                    if (when != null)
                      Text(
                        when,
                        style: style.bodySmall
                            ?.copyWith(color: group == TaskGroup.overdue ? palette.danger : palette.textSecondary),
                      ),
                  ],
                ),
              ),
            ),
          ),
        ),
        if (hasReminder(task, now))
          Padding(
            padding: const EdgeInsetsDirectional.only(end: AuraSpacing.lg),
            child: Icon(
              Icons.notifications_outlined,
              key: ValueKey('task-bell-${task.id}'),
              size: 18,
              color: palette.textSecondary,
              semanticLabel: l10n.tasksHasReminder,
            ),
          ),
      ],
    );
  }
}
