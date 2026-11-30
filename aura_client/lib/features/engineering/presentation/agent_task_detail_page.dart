import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_markdown/flutter_markdown.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/agent_task_repository.dart';
import 'agent_tasks_page.dart' show agentTaskStatusLabel;

/// One agent task: its status, delivery, and -- for an analyst's project plan -- the plan with
/// Approve / Request changes / Reject (ADR-061, owner decision D-6).
///
/// Approving hands the plan to the Engineer and approves nothing else: every push, commit and
/// pull request still asks first (D-7), and the page says so beside the button.
class AgentTaskDetailPage extends ConsumerStatefulWidget {
  const AgentTaskDetailPage({super.key, required this.taskId});

  final String taskId;

  /// How often a task that is still queued or running is re-read while the page is open.
  static const refreshEvery = Duration(seconds: 5);

  @override
  ConsumerState<AgentTaskDetailPage> createState() => _AgentTaskDetailPageState();
}

class _AgentTaskDetailPageState extends ConsumerState<AgentTaskDetailPage> {
  final _feedback = TextEditingController();
  Timer? _refresh;
  bool _giving = false;
  bool _busy = false;

  /// One key per approval attempt on this page: a retry after a lost answer returns the same
  /// Engineer task instead of starting a second one.
  late final String _approveKey = 'approve-${widget.taskId}-${DateTime.now().microsecondsSinceEpoch}';

  @override
  void dispose() {
    _refresh?.cancel();
    _feedback.dispose();
    super.dispose();
  }

  void _keepFresh(AgentTask task) {
    if (task.isActive) {
      _refresh ??= Timer.periodic(AgentTaskDetailPage.refreshEvery, (_) {
        if (mounted) ref.invalidate(agentTaskProvider(widget.taskId));
      });
    } else {
      _refresh?.cancel();
      _refresh = null;
    }
  }

  Future<void> _run(Future<void> Function() action) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      await action();
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(AuraFailure.from(error).message)));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _afterAction(String message, AgentTask next) {
    ref.invalidate(agentTaskProvider(widget.taskId));
    ref.invalidate(agentTasksProvider);
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
    context.push('/engineer-tasks/${next.id}');
  }

  Future<void> _approve() => _run(() async {
        final result = await ref.read(agentTaskRepositoryProvider).approvePlan(widget.taskId, clientRequestId: _approveKey);
        if (mounted) _afterAction(context.l10n.agentTaskPlanApprovedSnack, result.task);
      });

  Future<void> _sendFeedback() async {
    final text = _feedback.text.trim();
    if (text.isEmpty) return;
    await _run(() async {
      final result = await ref.read(agentTaskRepositoryProvider).sendPlanFeedback(widget.taskId, text);
      _feedback.clear();
      if (mounted) {
        setState(() => _giving = false);
        _afterAction(context.l10n.agentTaskPlanRevisingSnack, result.task);
      }
    });
  }

  Future<void> _reject() async {
    final l10n = context.l10n;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text(l10n.agentTaskRejectConfirmTitle),
        content: Text(l10n.agentTaskRejectConfirmBody),
        actions: [
          TextButton(onPressed: () => Navigator.of(dialogContext).pop(false), child: Text(l10n.cancel)),
          TextButton(
            key: const ValueKey('agent-task-reject-confirm'),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: Text(l10n.agentTaskRejectPlan),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    await _run(() async {
      await ref.read(agentTaskRepositoryProvider).rejectPlan(widget.taskId);
      ref.invalidate(agentTaskProvider(widget.taskId));
      ref.invalidate(agentTasksProvider);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(context.l10n.agentTaskPlanRejectedSnack)));
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final taskAsync = ref.watch(agentTaskProvider(widget.taskId));
    ref.listen(agentTaskProvider(widget.taskId), (_, next) {
      final task = next.value;
      if (task != null) _keepFresh(task);
    });

    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(backgroundColor: palette.background, title: Text(l10n.agentTaskDetailTitle)),
      body: taskAsync.when(
        data: (task) => _body(context, task),
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (error, _) => error is AuraApiError && error.statusCode == 404
            ? AuraEmptyState(
                key: const ValueKey('agent-task-not-found'),
                icon: Icons.history_toggle_off,
                title: l10n.agentTaskNotFoundTitle,
                message: l10n.agentTaskNotFoundMessage,
                actionLabel: MaterialLocalizations.of(context).backButtonTooltip,
                onAction: () => context.canPop() ? context.pop() : context.go('/engineer-tasks'),
              )
            : AuraFailureView(
                failure: AuraFailure.from(error),
                onRetry: () => ref.invalidate(agentTaskProvider(widget.taskId)),
              ),
      ),
    );
  }

  Widget _body(BuildContext context, AgentTask task) {
    final l10n = context.l10n;
    final text = Theme.of(context).textTheme;
    return RefreshIndicator(
      onRefresh: () async => ref.invalidate(agentTaskProvider(widget.taskId)),
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.all(AuraSpacing.md),
        children: [
          _StatusChip(task: task),
          const SizedBox(height: AuraSpacing.sm),
          Text(task.goal, style: text.titleMedium),
          if (task.delivery != null) ...[
            const SizedBox(height: AuraSpacing.sm),
            _DeliveryLine(delivery: task.delivery!),
          ],
          if (task.errorMessage != null) ...[
            const SizedBox(height: AuraSpacing.sm),
            Text(task.errorMessage!, style: text.bodyMedium?.copyWith(color: AuraPalette.of(context).danger)),
          ],
          if (task.shownComplexity != null) ...[
            const SizedBox(height: AuraSpacing.sm),
            _ComplexityLine(complexity: task.shownComplexity!),
          ],
          ..._handoffLinks(context, task),
          if ((task.resultMessage ?? '').isNotEmpty) ...[
            const SizedBox(height: AuraSpacing.lg),
            AuraSectionHeader(title: task.persona == 'analyst' ? l10n.agentTaskPlanHeading : l10n.agentTaskResultHeading),
            AuraCard(
              child: MarkdownBody(
                key: const ValueKey('agent-task-plan'),
                data: task.resultMessage!,
                selectable: true,
              ),
            ),
          ],
          if (task.isPlanReady) ..._planActions(context, task),
        ],
      ),
    );
  }

  List<Widget> _handoffLinks(BuildContext context, AgentTask task) {
    final l10n = context.l10n;
    final handoff = task.handoff;
    if (handoff == null) return const [];
    final to = handoff['to_task_id']?.toString();
    final from = handoff['from_task_id']?.toString();
    final kind = handoff['kind']?.toString();
    return [
      const SizedBox(height: AuraSpacing.sm),
      if (to != null)
        _LinkRow(
          key: const ValueKey('agent-task-handoff-to'),
          label: kind == 'revised' ? l10n.agentTaskOpenRevisedPlan : l10n.agentTaskOpenEngineerTask,
          onTap: () => context.push('/engineer-tasks/$to'),
        ),
      if (from != null)
        _LinkRow(
          key: const ValueKey('agent-task-handoff-from'),
          label: l10n.agentTaskOpenSourcePlan,
          onTap: () => context.push('/engineer-tasks/$from'),
        ),
    ];
  }

  List<Widget> _planActions(BuildContext context, AgentTask task) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    return [
      const SizedBox(height: AuraSpacing.md),
      Text(l10n.agentTaskPlanNote, style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
      const SizedBox(height: AuraSpacing.sm),
      AuraButton(
        key: const ValueKey('agent-task-approve-plan'),
        label: l10n.agentTaskApprovePlan,
        icon: Icons.check_circle_outline,
        loading: _busy && !_giving,
        // A truncated plan cannot be approved (the server refuses it): ask for a shorter one.
        onPressed: _busy || task.resultTruncated ? null : _approve,
        expand: true,
      ),
      const SizedBox(height: AuraSpacing.sm),
      Row(
        children: [
          Expanded(
            child: AuraButton(
              key: const ValueKey('agent-task-request-changes'),
              label: l10n.agentTaskRequestChanges,
              icon: Icons.edit_note,
              variant: AuraButtonVariant.secondary,
              onPressed: _busy ? null : () => setState(() => _giving = !_giving),
            ),
          ),
          const SizedBox(width: AuraSpacing.sm),
          Expanded(
            child: AuraButton(
              key: const ValueKey('agent-task-reject-plan'),
              label: l10n.agentTaskRejectPlan,
              icon: Icons.close,
              variant: AuraButtonVariant.destructive,
              onPressed: _busy ? null : _reject,
            ),
          ),
        ],
      ),
      if (_giving) ...[
        const SizedBox(height: AuraSpacing.sm),
        AuraTextField(
          key: const ValueKey('agent-task-feedback-field'),
          controller: _feedback,
          hintText: l10n.agentTaskFeedbackHint,
          maxLines: 4,
          // The server's limit (PlanFeedbackRequest.feedback).
          maxLength: 4000,
          onChanged: (_) => setState(() {}),
        ),
        const SizedBox(height: AuraSpacing.xs),
        AuraButton(
          key: const ValueKey('agent-task-send-feedback'),
          label: l10n.agentTaskSendFeedback,
          icon: Icons.send_outlined,
          loading: _busy,
          onPressed: _busy || _feedback.text.trim().isEmpty ? null : _sendFeedback,
        ),
      ],
    ];
  }
}

class _StatusChip extends StatelessWidget {
  const _StatusChip({required this.task});

  final AgentTask task;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final word = agentTaskStatusLabel(context.l10n, task.status);
    final (icon, color) = switch (task.status) {
      'failed' => (Icons.error_outline, palette.danger),
      'succeeded' || 'plan_approved' => (Icons.check_circle_outline, palette.success),
      'plan_ready' || 'awaiting_approval' => (Icons.rate_review_outlined, palette.warning),
      'queued' || 'running' => (Icons.schedule, palette.textSecondary),
      _ => (Icons.circle_outlined, palette.textSecondary),
    };
    // Colour is never the only signal: the icon and the word say the same thing.
    return Semantics(
      label: word,
      liveRegion: true,
      child: Row(
        children: [
          Icon(icon, size: 18, color: color),
          const SizedBox(width: AuraSpacing.xs),
          Text(
            word,
            key: const ValueKey('agent-task-status'),
            style: Theme.of(context).textTheme.labelLarge?.copyWith(color: color),
          ),
        ],
      ),
    );
  }
}

class _DeliveryLine extends StatelessWidget {
  const _DeliveryLine({required this.delivery});

  final Map<String, dynamic> delivery;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final (icon, label) = switch (delivery['mode']) {
      'pull_request' => (
          Icons.merge_type,
          l10n.agentTaskDeliveryPullRequest(
            delivery['agent_branch']?.toString() ?? '',
            delivery['repo']?.toString() ?? '',
            delivery['base']?.toString() ?? l10n.agentTaskDefaultBranch,
          ),
        ),
      'folder' => (Icons.folder_outlined, l10n.agentTaskDeliveryFolder),
      _ => (Icons.archive_outlined, l10n.agentTaskDeliveryZip),
    };
    return Row(
      key: const ValueKey('agent-task-delivery'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icon, size: 18, color: palette.textSecondary),
        const SizedBox(width: AuraSpacing.xs),
        Expanded(
          child: Text(label, style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: palette.textSecondary)),
        ),
      ],
    );
  }
}

/// The plan's complexity and the model tier it implies (owner decision D-3, ADR-062).
class _ComplexityLine extends StatelessWidget {
  const _ComplexityLine({required this.complexity});

  final String complexity;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final label = switch (complexity) {
      'high' => l10n.agentTaskComplexityHigh,
      'medium' => l10n.agentTaskComplexityMedium,
      _ => l10n.agentTaskComplexityLow,
    };
    return Row(
      key: const ValueKey('agent-task-complexity'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(complexity == 'high' ? Icons.bolt : Icons.speed, size: 18, color: palette.textSecondary),
        const SizedBox(width: AuraSpacing.xs),
        Expanded(
          child: Text(label, style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: palette.textSecondary)),
        ),
      ],
    );
  }
}

class _LinkRow extends StatelessWidget {
  const _LinkRow({super.key, required this.label, required this.onTap});

  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return InkWell(
      onTap: onTap,
      child: ConstrainedBox(
        // The accessible minimum tap target.
        constraints: const BoxConstraints(minHeight: 48),
        child: Row(
          children: [
            Icon(Icons.arrow_forward, size: 18, color: palette.brand),
            const SizedBox(width: AuraSpacing.xs),
            Expanded(
              child: Text(label, style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: palette.brand)),
            ),
          ],
        ),
      ),
    );
  }
}
