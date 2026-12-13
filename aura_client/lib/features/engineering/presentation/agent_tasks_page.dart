import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/design_system/components/aura_refresh_action.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/agent_task_outbox.dart';
import '../data/agent_task_repository.dart';
import 'agent_task_detail_page.dart';
import 'engineer_consent_sheet.dart';

/// Send a task to the agent task gateway and watch it (ADR-043, inventory row 91).
///
/// A task that cannot be sent yet (offline, server down) is not lost: it is saved on this device
/// as "waiting to send" and replayed in order under the same `client_request_id`, so the server
/// can never run it twice. A task the server refuses for good stays on the list as "not sent",
/// with the reason, until the person dismisses it.
///
/// On a wide web window the list stays beside the open task (UX-10, as History does); below the
/// split width, and in the mobile app, a task opens as its own page.
class AgentTasksPage extends ConsumerStatefulWidget {
  const AgentTasksPage({super.key, @visibleForTesting this.isWeb = kIsWeb});

  final bool isWeb;

  @override
  ConsumerState<AgentTasksPage> createState() => _AgentTasksPageState();
}

class _AgentTasksPageState extends ConsumerState<AgentTasksPage> {
  final _goal = TextEditingController();
  bool _submitting = false;
  String? _selectedTaskId;

  Timer? _poll;

  @override
  void dispose() {
    _poll?.cancel();
    _goal.dispose();
    super.dispose();
  }

  /// While any task on the list is live, read the list again every few seconds, so a status
  /// changes on its own as it does on the task's own page; once none is, stop (UX-002).
  void _keepFresh(List<AgentTask> tasks) {
    final live = tasks.any((t) => const {'queued', 'running', 'awaiting_approval', 'plan_ready'}.contains(t.status));
    if (!live) {
      _poll?.cancel();
      _poll = null;
      return;
    }
    _poll ??= Timer.periodic(const Duration(seconds: 5), (_) {
      if (mounted) ref.invalidate(agentTasksProvider);
    });
  }

  Future<void> _send() async {
    final l10n = context.l10n;
    final text = _goal.text.trim();
    if (text.isEmpty || _submitting) return;
    // A project starts Engineer work: ask for the consent here rather than park the task as
    // "not sent" on a 403 that Resend would only repeat (G-12). The text stays in the box.
    if (!await ensureEngineerConsent(context, ref) || !mounted) return;
    setState(() => _submitting = true);
    final outbox = ref.read(agentTaskOutboxProvider.notifier);
    // A project starts with the analyst, who writes the plan the person approves before the
    // Engineer builds anything (owner decision D-6, ADR-061).
    final entry = await outbox.enqueue(text, persona: 'analyst');
    if (!mounted) return;
    setState(() => _submitting = false);
    final messenger = ScaffoldMessenger.of(context);
    if (entry == null) {
      messenger.showSnackBar(SnackBar(content: Text(l10n.agentTasksQueueFull)));
      return;
    }
    _goal.clear();
    final state = ref.read(agentTaskOutboxProvider);
    final left = state.entries.where((e) => e.clientRequestId == entry.clientRequestId).firstOrNull;
    final message = left == null
        ? (state.lastAccepted?.idempotentReplay == true ? l10n.agentTasksAlreadySentSnack : l10n.agentTasksSentSnack)
        : (left.isFailed ? l10n.agentTasksNotSentSnack : l10n.agentTasksQueuedOffline);
    messenger.showSnackBar(SnackBar(content: Text(message)));
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final owner = ref.watch(authProvider.select((a) => a.value?.id)) ?? '';
    final outbox = ref.watch(agentTaskOutboxProvider);
    // A newly accepted submission shows up in the server's list without a manual refresh.
    ref.listen(agentTaskOutboxProvider.select((s) => s.acceptedCount), (_, _) {
      ref.invalidate(agentTasksProvider);
    });
    final queued = outbox.forOwner(owner);
    final tasksAsync = ref.watch(agentTasksProvider);
    if (tasksAsync.value case final tasks?) _keepFresh(tasks);

    Future<void> refresh() async {
      await ref.read(agentTaskOutboxProvider.notifier).flush(force: true);
      ref.invalidate(agentTasksProvider);
    }

    Widget list(bool split) => RefreshIndicator(
        onRefresh: refresh,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.all(AuraSpacing.md),
          children: [
            AuraButton(
              key: const ValueKey('agent-tasks-new-project'),
              label: l10n.newProjectTitle,
              icon: Icons.add_box_outlined,
              expand: true,
              onPressed: () => context.push('/engineer-tasks/new'),
            ),
            const SizedBox(height: AuraSpacing.sm),
            AuraTextField(
              controller: _goal,
              hintText: l10n.agentTasksGoalHint,
              maxLines: 4,
            ),
            const SizedBox(height: AuraSpacing.sm),
            AuraButton(
              label: l10n.agentTasksSend,
              icon: Icons.send_outlined,
              loading: _submitting,
              onPressed: _send,
            ),
            for (final entry in queued) ...[
              const SizedBox(height: AuraSpacing.sm),
              _QueuedTaskTile(entry: entry, sending: outbox.sendingId == entry.clientRequestId),
            ],
            const SizedBox(height: AuraSpacing.lg),
            AuraSectionHeader(title: l10n.agentTasksSentTitle),
            tasksAsync.when(
              // The five-second poll re-reads the list: keep the rows on screen while it loads, and
              // when one tick fails. Only a first load that fails shows the error and Retry.
              skipLoadingOnReload: true,
              skipError: true,
              data: (tasks) => tasks.isEmpty
                  ? AuraEmptyState(
                      icon: Icons.task_alt_outlined,
                      title: l10n.agentTasksNoneYet,
                      message: l10n.agentTasksNoneYetMessage,
                    )
                  // A plan and the build it became are one row (UX-03); it opens the latest.
                  : Column(
                      children: [
                        for (final p in groupProjects(tasks))
                          Padding(
                            padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
                            child: _TaskTile(
                              project: p,
                              selected: split && p.tasks.any((t) => t.id == _selectedTaskId),
                              onTap: split
                                  ? () => setState(() => _selectedTaskId = p.latest.id)
                                  : () => context.push('/engineer-tasks/${p.latest.id}'),
                            ),
                          ),
                        // The server hands back at most this many and has no next page: say so
                        // rather than let older tasks vanish without a word (UX-002).
                        if (tasks.length >= kAgentTaskListLimit)
                          Padding(
                            padding: const EdgeInsets.only(top: AuraSpacing.xs),
                            child: Text(
                              l10n.agentTasksCutoffNote(kAgentTaskListLimit),
                              key: const ValueKey('agent-tasks-cutoff-note'),
                              style: Theme.of(context).textTheme.labelMedium?.copyWith(color: palette.textSecondary),
                            ),
                          ),
                      ],
                    ),
              loading: () => const Padding(
                padding: EdgeInsets.symmetric(vertical: AuraSpacing.xl),
                child: Center(child: CircularProgressIndicator()),
              ),
              // Offline is expected here: the waiting list above still shows what is queued.
              error: (err, _) => AuraFailureView(
                failure: AuraFailure.from(err),
                compact: true,
                onRetry: () => ref.invalidate(agentTasksProvider),
              ),
            ),
          ],
        ),
      );

    PreferredSizeWidget bar() => AppBar(
          backgroundColor: palette.background,
          title: Text(l10n.agentTasksTitle),
          actions: [
            // Say it (or type it) in your own words; the server reads it into a task to confirm.
            IconButton(
              key: const ValueKey('agent-tasks-describe'),
              tooltip: l10n.voiceTaskTitle,
              icon: const Icon(Icons.record_voice_over_outlined),
              onPressed: () => context.push('/engineer-tasks/describe'),
            ),
            AuraRefreshAction(isWeb: widget.isWeb, onRefresh: refresh),
          ],
        );

    return LayoutBuilder(
      builder: (context, box) {
        final split = masterDetailSplits(box.maxWidth, isWeb: widget.isWeb);
        if (!split) return Scaffold(backgroundColor: palette.background, appBar: bar(), body: list(false));
        final id = _selectedTaskId;
        // The list's bar covers the list's column only, so the open task's own bar sits level
        // with it rather than under a second, full-width one.
        return Scaffold(
          backgroundColor: palette.background,
          body: AuraMasterDetail(
            masterWidth: 400,
            master: Scaffold(backgroundColor: palette.background, appBar: bar(), body: list(true)),
            detail: id == null
                ? AuraDetailPlaceholder(
                    icon: Icons.task_alt_outlined,
                    title: l10n.webTasksPaneTitle,
                    message: l10n.webTasksPaneMessage,
                  )
                : AgentTaskDetailPage(
                    key: ValueKey(id),
                    taskId: id,
                    // Approving a plan or sending feedback moves on to the next task: it opens
                    // here, in the pane, and stays selected in the list.
                    onOpenTask: (next) => setState(() => _selectedTaskId = next),
                    onClose: () => setState(() => _selectedTaskId = null),
                  ),
          ),
        );
      },
    );
  }
}

class _QueuedTaskTile extends ConsumerWidget {
  const _QueuedTaskTile({required this.entry, required this.sending});

  final QueuedAgentTask entry;
  final bool sending;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final failed = entry.isFailed;
    final accent = failed ? palette.danger : palette.warning;
    final label = failed ? l10n.agentTasksNotSent : (sending ? l10n.agentTasksSending : l10n.agentTasksWaiting);
    final reason = failed
        ? (entry.errorKind == 'idempotency_key_reused' ? l10n.agentTasksConflict : entry.lastError)
        : (entry.attempts > 0 ? l10n.agentTasksRetryingIn(entry.attempts) : null);
    final outbox = ref.read(agentTaskOutboxProvider.notifier);

    final content = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            // Colour is not the only signal: an icon and the words say the same thing.
            Icon(failed ? Icons.error_outline : Icons.schedule, size: 16, color: accent),
            const SizedBox(width: 4),
            Text(
              label,
              key: ValueKey(failed ? 'agent-task-not-sent-label' : 'agent-task-waiting-label'),
              style: Theme.of(context).textTheme.labelMedium?.copyWith(fontWeight: FontWeight.w600, color: accent),
            ),
          ],
        ),
        const SizedBox(height: AuraSpacing.xs),
        Text(entry.goal, maxLines: 4, overflow: TextOverflow.ellipsis),
        if (reason != null && reason.isNotEmpty) ...[
          const SizedBox(height: AuraSpacing.xs),
          Text(reason, style: Theme.of(context).textTheme.labelMedium?.copyWith(color: palette.textSecondary)),
        ],
        Wrap(
          spacing: AuraSpacing.sm,
          children: [
            if (!failed)
              TextButton(
                onPressed: sending ? null : () => outbox.flush(force: true),
                child: Text(l10n.agentTasksRetryNow),
              ),
            if (failed)
              TextButton(
                onPressed: () => outbox.resendAsNew(entry.clientRequestId),
                child: Text(l10n.agentTasksSendAgain),
              ),
            TextButton(
              onPressed: () => outbox.dismiss(entry.clientRequestId),
              child: Text(l10n.agentTasksDismiss),
            ),
          ],
        ),
      ],
    );

    return Semantics(
      label: '$label: ${entry.goal}',
      child: Container(
        key: ValueKey('agent-task-queued-${entry.clientRequestId}'),
        padding: const EdgeInsets.all(AuraSpacing.md),
        decoration: BoxDecoration(
          color: accent.withValues(alpha: 0.10),
          borderRadius: BorderRadius.circular(AuraRadius.lg),
          border: Border.all(color: accent),
        ),
        child: content,
      ),
    );
  }
}

String agentTaskStatusLabel(AppLocalizations l10n, String status) => switch (status) {
      'queued' => l10n.agentTaskStatusQueued,
      'running' => l10n.agentTaskStatusRunning,
      'awaiting_approval' => l10n.agentTaskStatusAwaitingApproval,
      'succeeded' => l10n.agentTaskStatusSucceeded,
      'failed' => l10n.agentTaskStatusFailed,
      'cancelled' => l10n.agentTaskStatusCancelled,
      'plan_ready' => l10n.agentTaskStatusPlanReady,
      'plan_approved' => l10n.agentTaskStatusPlanApproved,
      'plan_revised' => l10n.agentTaskStatusPlanRevised,
      'plan_rejected' => l10n.agentTaskStatusPlanRejected,
      _ => status,
    };

class _TaskTile extends ConsumerWidget {
  const _TaskTile({required this.project, required this.onTap, this.selected = false});

  final AgentProject project;
  AgentTask get task => project.latest;
  final VoidCallback onTap;

  /// Drawn as the open one, in the wide layout's list.
  final bool selected;

  /// Audit E4 (2026-11-30): a task awaiting approval showed only a status chip, with no way to
  /// approve, refuse or cancel it. Review opens the task (what tapping the tile does), where each
  /// held call is approved on its own: push, commit and pull request are separate decisions
  /// (owner decision D-7), so the list does not approve them all in one tap.
  Future<void> _cancel(BuildContext context, WidgetRef ref) async {
    // Same question the task's own page asks: a tap on a small tile must not stop work (UX-001).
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

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final failed = task.isFailed;
    final color = failed
        ? palette.danger
        : switch (task.status) {
            'succeeded' => palette.success,
            'awaiting_approval' || 'plan_ready' => palette.warning,
            'plan_approved' => palette.success,
            _ => palette.textSecondary,
          };
    final word = agentTaskStatusLabel(l10n, task.status);
    final card = AuraCard(
        // Opens the task: its plan and the plan actions, its result, where it led (UX-03).
        onTap: onTap,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(failed ? Icons.error_outline : Icons.circle, size: failed ? 16 : 8, color: color),
                const SizedBox(width: 6),
                // The label gives way to the date on a narrow screen rather than overflowing.
                Expanded(
                  child: Text(
                    word,
                    key: failed ? const ValueKey('agent-task-failed-label') : null,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(context).textTheme.labelMedium?.copyWith(fontWeight: FontWeight.w600, color: color),
                  ),
                ),
                const SizedBox(width: AuraSpacing.sm),
                Text(
                  DateFormat.yMMMd().add_jm().format(task.createdAt.toLocal()),
                  style: Theme.of(context).textTheme.labelSmall?.copyWith(color: palette.textSecondary),
                ),
              ],
            ),
            const SizedBox(height: AuraSpacing.xs),
            Text(project.goal, maxLines: 3, overflow: TextOverflow.ellipsis),
            if (_chainLine(l10n) case final line?)
              Padding(
                padding: const EdgeInsets.only(top: AuraSpacing.xs),
                child: Text(
                  line,
                  key: const ValueKey('agent-project-chain'),
                  style: Theme.of(context).textTheme.labelSmall?.copyWith(color: palette.textSecondary),
                ),
              ),
            if (failed && agentTaskErrorText(l10n, task) != null)
              Padding(
                padding: const EdgeInsets.only(top: AuraSpacing.xs),
                child: Text(agentTaskErrorText(l10n, task)!, style: Theme.of(context).textTheme.labelMedium?.copyWith(color: palette.danger)),
              ),
            if (task.status == 'awaiting_approval' || task.status == 'queued' || task.status == 'running')
              Wrap(
                spacing: AuraSpacing.sm,
                children: [
                  if (task.status == 'awaiting_approval')
                    TextButton(
                      key: ValueKey('agent-task-review-${task.id}'),
                      onPressed: onTap,
                      child: Text(l10n.agentTaskReview),
                    )
                  else
                    TextButton(
                      key: ValueKey('agent-task-cancel-${task.id}'),
                      onPressed: () => _cancel(context, ref),
                      child: Text(l10n.agentTaskCancelTask),
                    ),
                ],
              ),
          ],
        ),
      );
    return Semantics(
      label: '$word: ${project.goal}',
      button: true,
      selected: selected,
      child: DecoratedBox(
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(AuraRadius.lg),
          border: selected ? Border.all(color: palette.brand, width: 2) : null,
        ),
        child: card,
      ),
    );
  }
}

extension on _TaskTile {
  /// How the project got here: planned, revised, built. Null for a task that is not a project.
  String? _chainLine(AppLocalizations l10n) {
    if (project.first.persona != 'analyst') return null;
    final parts = [
      project.built ? l10n.projectChainBuilt : l10n.projectChainPlanned,
      if (project.revisions > 0) l10n.projectChainRevised(project.revisions),
    ];
    return parts.join(' · ');
  }
}
