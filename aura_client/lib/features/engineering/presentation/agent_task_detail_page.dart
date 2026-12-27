import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:aura_client/core/markdown/gated_markdown_image.dart';
import 'package:aura_client/core/markdown/gated_markdown_link.dart';
import 'package:aura_client/core/markdown/math_markdown.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'package:aura_client/features/chat/data/server_approvals.dart' show serverApprovalExpiriesProvider;
import 'package:aura_client/features/chat/data/turn_meta.dart' show PendingToolCall;
import 'package:aura_client/features/chat/presentation/widgets/engineer_confirmation_card.dart' show HeadlinedCall;

import '../data/agent_task_repository.dart';
import 'engineer_consent_sheet.dart';
import 'engineer_drafts.dart';
import 'agent_tasks_page.dart' show agentTaskStatusLabel;

/// "Stop this task?", asked before any cancel -- from the task's own page and from its row in the
/// list alike (UX-001). True only when the person confirmed.
Future<bool> confirmStopTask(BuildContext context) async {
  final l10n = context.l10n;
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (dialogContext) => AlertDialog(
      title: Text(l10n.agentTaskStopConfirmTitle),
      content: Text(l10n.agentTaskStopConfirmBody),
      actions: [
        TextButton(onPressed: () => Navigator.of(dialogContext).pop(false), child: Text(l10n.cancel)),
        TextButton(
          key: const ValueKey('agent-task-stop-confirm'),
          onPressed: () => Navigator.of(dialogContext).pop(true),
          child: Text(l10n.agentTaskStopTask),
        ),
      ],
    ),
  );
  return confirmed == true;
}

/// What a cancel did, in words: stopped, stopping shortly, or there was nothing to stop (UX-001).
String stopTaskMessage(AppLocalizations l10n, TaskCancelResult result) {
  if (!result.accepted) return l10n.agentTaskAlreadyFinishedSnack;
  return result.stopped ? l10n.agentTaskStoppedSnack : l10n.agentTaskStoppingSnack;
}

/// One agent task: its status, delivery, and -- for an analyst's project plan -- the plan with
/// Approve / Request changes / Reject (ADR-061, owner decision D-6).
///
/// Approving hands the plan to the Engineer and approves nothing else: every push, commit and
/// pull request still asks first (D-7), and the page says so beside the button.
class AgentTaskDetailPage extends ConsumerStatefulWidget {
  const AgentTaskDetailPage({super.key, required this.taskId, this.onOpenTask, this.onClose});

  final String taskId;

  /// Beside the tasks list: opens another task in the same pane (after a plan is approved or sent
  /// back for revision). Null when the page is a route of its own, which pushes the next one.
  final ValueChanged<String>? onOpenTask;

  /// Beside the tasks list: puts the pane back to its prompt. Null when the page is a route.
  final VoidCallback? onClose;

  /// How often a task that is still queued or running is re-read while the page is open.
  static const refreshEvery = Duration(seconds: 5);

  @override
  ConsumerState<AgentTaskDetailPage> createState() => _AgentTaskDetailPageState();
}

class _AgentTaskDetailPageState extends ConsumerState<AgentTaskDetailPage> {
  final _feedback = TextEditingController();

  /// The person's next message to the Engineer in this build (the chat box under a finished turn).
  final _message = TextEditingController();

  /// One key per message: a retry after a lost answer returns the same follow-up task instead of
  /// starting a second one. A new key once the text changes or the message is sent.
  String? _messageKey;
  Timer? _refresh;
  bool _giving = false;
  bool _busy = false;

  /// The feedback box and what is typed in it outlive this page: a resize across the split width
  /// moves the page between layouts, and an unsent revision request must not go with it.
  late final ProviderContainer _container = ProviderScope.containerOf(context, listen: false);

  @override
  void initState() {
    super.initState();
    final draft = _container.read(agentTaskFeedbackDraftProvider(widget.taskId));
    _feedback.text = draft.text;
    _giving = draft.open;
    _feedback.addListener(_saveDraft);
    _message.text = _container.read(engineerSessionDraftProvider(_messageDraftId)).text;
    _message.addListener(_saveMessage);
  }

  /// The unsent message outlives this page, like the session composer's (see engineer_drafts.dart).
  String get _messageDraftId => 'build-follow-up:${widget.taskId}';

  void _saveMessage() {
    final text = _message.text;
    Future.microtask(() => _container.read(engineerSessionDraftProvider(_messageDraftId).notifier).setText(text));
  }

  void _saveDraft() {
    final text = _feedback.text;
    Future.microtask(() => _container.read(agentTaskFeedbackDraftProvider(widget.taskId).notifier).save(text: text));
  }

  void _setGiving(bool open) {
    setState(() => _giving = open);
    _container.read(agentTaskFeedbackDraftProvider(widget.taskId).notifier).save(open: open);
  }

  /// One key per approval attempt on this page: a retry after a lost answer returns the same
  /// Engineer task instead of starting a second one.
  late final String _approveKey = 'approve-${widget.taskId}-${DateTime.now().microsecondsSinceEpoch}';

  @override
  void dispose() {
    _feedback.removeListener(_saveDraft);
    _message.removeListener(_saveMessage);
    _refresh?.cancel();
    _feedback.dispose();
    _message.dispose();
    super.dispose();
  }

  void _keepFresh(AgentTask task) {
    // Waiting for approval refreshes too: an approval from another device moves it on.
    if (task.isActive || task.status == 'awaiting_approval') {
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
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(agentActionErrorText(context.l10n, error))));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _afterAction(String message, AgentTask next) {
    ref.invalidate(agentTaskProvider(widget.taskId));
    ref.invalidate(agentTasksProvider);
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
    if (widget.onOpenTask case final open?) {
      open(next.id);
    } else {
      unawaited(context.push('/engineer-tasks/${next.id}'));
    }
  }

  Future<void> _approve() async {
    // The Engineer this approval starts needs the consent; ask here rather than fail with 403.
    if (!await ensureEngineerConsent(context, ref) || !mounted) return;
    await _run(() async {
        final result = await ref.read(agentTaskRepositoryProvider).approvePlan(widget.taskId, clientRequestId: _approveKey);
        if (mounted) _afterAction(context.l10n.agentTaskPlanApprovedSnack, result.task);
      });
  }

  Future<void> _sendFeedback() async {
    final text = _feedback.text.trim();
    if (text.isEmpty) return;
    // A revision is a new analyst task: Engineer work, so the same consent.
    if (!await ensureEngineerConsent(context, ref) || !mounted) return;
    await _run(() async {
      final result = await ref.read(agentTaskRepositoryProvider).sendPlanFeedback(widget.taskId, text);
      _feedback.clear();
      if (mounted) {
        _setGiving(false);
        _afterAction(context.l10n.agentTaskPlanRevisingSnack, result.task);
      }
    });
  }

  /// Sends the person's next message: the server starts the Engineer's next turn in this build on
  /// the same branch, with the conversation so far, and the page moves to that turn.
  Future<void> _sendMessage() async {
    final text = _message.text.trim();
    if (text.isEmpty) return;
    // The next turn is Engineer work: the same consent as starting one.
    if (!await ensureEngineerConsent(context, ref) || !mounted) return;
    final key = _messageKey ??= 'follow-up-${widget.taskId}-${DateTime.now().microsecondsSinceEpoch}';
    await _run(() async {
      final result = await ref.read(agentTaskRepositoryProvider).followUp(widget.taskId, text, clientRequestId: key);
      _messageKey = null;
      _message.clear();
      ref.invalidate(agentTaskThreadProvider(widget.taskId));
      if (mounted) _afterAction(context.l10n.agentTaskChatSentSnack, result.task);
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
      appBar: AppBar(
        backgroundColor: palette.background,
        automaticallyImplyLeading: widget.onClose == null,
        leading: widget.onClose == null
            ? null
            : IconButton(
                key: const ValueKey('agent-task-pane-close'),
                tooltip: l10n.close,
                icon: const Icon(Icons.close),
                onPressed: widget.onClose,
              ),
        title: Text(l10n.agentTaskDetailTitle),
      ),
      body: taskAsync.when(
        // The poll re-reads the task: keep the page (an awaiting-approval task's held-call cards
        // included) on screen while it loads, and when a tick fails for a passing reason. A
        // definite answer (the task is gone, or no longer yours) still replaces it; so does a
        // first load that fails, which is the one the error and Retry below are for.
        skipLoadingOnReload: true,
        skipError: !(taskAsync.error is AuraApiError &&
            const {403, 404}.contains((taskAsync.error as AuraApiError).statusCode)),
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
          // A follow-up turn shows what was said before it, oldest first, like a chat.
          if (task.isFollowUp) _EarlierTurns(task: task),
          _StatusChip(task: task),
          const SizedBox(height: AuraSpacing.sm),
          Text(task.goal, style: text.titleMedium),
          if (task.delivery != null) ...[
            const SizedBox(height: AuraSpacing.sm),
            _DeliveryLine(delivery: task.delivery!),
          ],
          if (agentTaskErrorText(l10n, task) case final reason?) ...[
            const SizedBox(height: AuraSpacing.sm),
            Text(reason, key: const ValueKey('agent-task-error'), style: text.bodyMedium?.copyWith(color: AuraPalette.of(context).danger)),
          ],
          if (task.isFailed && task.errorRetryable) ...[
            const SizedBox(height: AuraSpacing.sm),
            AuraButton(
              key: const ValueKey('agent-task-retry'),
              label: context.l10n.agentTaskTryAgain,
              icon: Icons.refresh,
              loading: _busy,
              onPressed: _busy ? null : _retry,
            ),
          ],
          if (task.isActive) ...[
            const SizedBox(height: AuraSpacing.sm),
            _ProgressLine(task: task),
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
              child: MathMarkdownBody(
                key: const ValueKey('agent-task-plan'),
                data: task.resultMessage!,
                selectable: true,
                sizedImageBuilder: gatedMarkdownImage,
                onTapLink: (text, href, _) => openGatedMarkdownLink(context, text, href),
              ),
            ),
          ],
          if (task.isPlanReady) ..._planActions(context, task),
          if (task.status == 'awaiting_approval' && task.pendingCalls.isNotEmpty) ..._waiting(context, task),
          if (task.deliveryMode != null && task.persona == 'engineer') ..._deliverySteps(context, task),
          if (task.prUrl != null || task.artifact != null || (task.deliveryMode == 'folder' && task.status == 'succeeded'))
            ..._result(context, task),
          if (const {'queued', 'running', 'awaiting_approval'}.contains(task.status)) ...[
            const SizedBox(height: AuraSpacing.lg),
            AuraButton(
              key: const ValueKey('agent-task-stop'),
              label: context.l10n.agentTaskStopTask,
              icon: Icons.stop_circle_outlined,
              variant: AuraButtonVariant.ghost,
              onPressed: _busy ? null : _stop,
            ),
          ],
          ..._chatBox(context, task),
        ],
      ),
    );
  }

  /// The message box under an Engineer turn: once the turn has ended the person can answer it,
  /// and the Engineer carries on in the same build. While it runs, a line says when they can.
  List<Widget> _chatBox(BuildContext context, AgentTask task) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final note = Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary);
    if (task.persona == 'analyst') return const [];
    if (task.isActive || task.status == 'awaiting_approval') {
      return [
        const SizedBox(height: AuraSpacing.md),
        Text(l10n.agentTaskChatWaitNote, key: const ValueKey('agent-task-chat-wait'), style: note),
      ];
    }
    if (!task.acceptsFollowUp) return const [];
    return [
      const SizedBox(height: AuraSpacing.lg),
      AuraSectionHeader(title: l10n.agentTaskChatHeading),
      Text(l10n.agentTaskChatNote, style: note),
      const SizedBox(height: AuraSpacing.sm),
      AuraTextField(
        key: const ValueKey('agent-task-chat-field'),
        controller: _message,
        hintText: l10n.agentTaskChatHint,
        maxLines: 4,
        // The server's limit (FollowUpRequest.message).
        maxLength: 8000,
        onChanged: (_) => setState(() => _messageKey = null),
      ),
      const SizedBox(height: AuraSpacing.xs),
      Align(
        alignment: AlignmentDirectional.centerEnd,
        child: AuraButton(
          key: const ValueKey('agent-task-chat-send'),
          label: l10n.agentTaskChatSend,
          icon: Icons.send_outlined,
          loading: _busy,
          onPressed: _busy || _message.text.trim().isEmpty ? null : _sendMessage,
        ),
      ),
    ];
  }

  // -- held calls (D-7: each confirmed on its own) ------------------------------------------

  Future<void> _approveCall(String approvalId) => _run(() async {
        await ref.read(agentTaskRepositoryProvider).approveCalls(
              widget.taskId,
              [approvalId],
              clientRequestId: 'approve-${widget.taskId}-$approvalId',
            );
        ref.invalidate(agentTaskProvider(widget.taskId));
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(context.l10n.agentTaskApprovedSnack)));
        }
      });

  /// AP-06: refuse a held call without stopping the task by hand. The server discards the whole
  /// held turn, so the task ends as declined rather than waiting on calls nobody can approve.
  Future<void> _denyCall(String approvalId) => _run(() async {
        await ref.read(agentTaskRepositoryProvider).rejectHeldCall(approvalId);
        ref.invalidate(agentTaskProvider(widget.taskId));
        ref.invalidate(agentTasksProvider);
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(context.l10n.agentTaskDeniedSnack)));
        }
      });

  Future<void> _retry() => _run(() async {
        final task = ref.read(agentTaskProvider(widget.taskId)).value;
        await ref.read(agentTaskRepositoryProvider).retry(widget.taskId, clientRequestId: task?.retryKey);
        ref.invalidate(agentTaskProvider(widget.taskId));
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(context.l10n.agentTaskRetriedSnack)));
        }
      });

  Future<void> _stop() async {
    if (!await confirmStopTask(context)) return;
    await _run(() async {
      final result = await ref.read(agentTaskRepositoryProvider).cancelTask(widget.taskId);
      ref.invalidate(agentTaskProvider(widget.taskId));
      ref.invalidate(agentTasksProvider);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(stopTaskMessage(context.l10n, result))));
      }
    });
  }

  List<Widget> _waiting(BuildContext context, AgentTask task) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    // When each held call stops being approvable; unknown (null) until the server's list loads.
    final expiries = ref.watch(serverApprovalExpiriesProvider).value ?? const <String, DateTime>{};
    final material = MaterialLocalizations.of(context);
    return [
      const SizedBox(height: AuraSpacing.lg),
      AuraSectionHeader(title: l10n.agentTaskWaitingHeading),
      Text(l10n.agentTaskWaitingNote, style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
      const SizedBox(height: AuraSpacing.sm),
      for (final call in task.pendingCalls)
        Padding(
          padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
          child: AuraCard(
            key: ValueKey('agent-task-held-${call.approvalId ?? call.tool}'),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // The backend's one-line description, its risk chips and the diff (G-14): the same
                // card the chat shows, so a risky call is not approved from a bare tool name.
                if ((call.headline ?? '').isNotEmpty)
                  HeadlinedCall(call: call)
                else ...[
                  Text(call.tool, style: Theme.of(context).textTheme.titleSmall),
                  for (final line in _callFacts(context.l10n, call))
                    Text(line, style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
                ],
                if (expiries[call.approvalId] case final at?) ...[
                  const SizedBox(height: AuraSpacing.xs),
                  Text(
                    at.isAfter(DateTime.now())
                        ? l10n.engineerApprovalExpires(
                            '${material.formatMediumDate(at.toLocal())}, ${material.formatTimeOfDay(TimeOfDay.fromDateTime(at.toLocal()))}')
                        : l10n.engineerApprovalExpired,
                    key: ValueKey('agent-task-expiry-${call.approvalId}'),
                    style: Theme.of(context).textTheme.labelMedium?.copyWith(color: palette.textSecondary),
                  ),
                ],
                const SizedBox(height: AuraSpacing.xs),
                Row(
                  children: [
                    Expanded(
                      child: AuraButton(
                        key: ValueKey('agent-task-deny-${call.approvalId}'),
                        label: l10n.engineerDeny,
                        variant: AuraButtonVariant.secondary,
                        expand: true,
                        onPressed: _busy || call.approvalId == null ? null : () => _denyCall(call.approvalId!),
                      ),
                    ),
                    const SizedBox(width: AuraSpacing.md),
                    Expanded(
                      child: AuraButton(
                        key: ValueKey('agent-task-approve-${call.approvalId}'),
                        label: l10n.agentTaskApproveCall,
                        icon: Icons.check,
                        expand: true,
                        // A call the server gave no approval id cannot be confirmed (F-04); one past
                        // its window would only be refused.
                        onPressed: _busy ||
                                call.approvalId == null ||
                                (expiries[call.approvalId] != null && !expiries[call.approvalId]!.isAfter(DateTime.now()))
                            ? null
                            : () => _approveCall(call.approvalId!),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
    ];
  }

  /// The few arguments that say where a delivery call goes; never file contents.
  static List<String> _callFacts(AppLocalizations l10n, PendingToolCall call) {
    final a = call.arguments;
    final files = a['files'];
    return [
      if (a['repo'] != null) l10n.agentTaskCallRepo('${a['repo']}'),
      if (a['branch'] != null) l10n.agentTaskCallBranch('${a['branch']}'),
      if (a['base'] != null) l10n.agentTaskCallBase('${a['base']}'),
      if (a['title'] != null) l10n.agentTaskCallTitle('${a['title']}'),
      if (files is Map) l10n.agentTaskCallFiles(files.length),
      if (a['command'] != null) l10n.agentTaskCallCommand('${a['command']}'),
      if (a['path'] != null && files is! Map) l10n.agentTaskCallPath('${a['path']}'),
    ];
  }

  // -- delivery steps (UX-07) and the result (UX-06) ------------------------------------------

  List<Widget> _deliverySteps(BuildContext context, AgentTask task) {
    final l10n = context.l10n;
    final pending = task.pendingCalls.map((c) => c.tool).toSet();
    final used = task.toolsUsed.toSet();
    _StepState state({required bool done, required Set<String> tools}) =>
        done ? _StepState.done : (pending.intersection(tools).isNotEmpty ? _StepState.waiting : _StepState.todo);
    final steps = switch (task.deliveryMode) {
      'pull_request' => [
          (
            l10n.agentTaskStepPush(task.delivery?['agent_branch']?.toString() ?? ''),
            state(
              done: used.intersection(const {'git_push', 'github_commit_files'}).isNotEmpty || task.prUrl != null,
              tools: const {'git_push', 'github_commit_files', 'github_create_branch'},
            ),
          ),
          (
            l10n.agentTaskStepPullRequest,
            state(done: task.prUrl != null, tools: const {'github_create_draft_pull_request'}),
          ),
        ],
      'zip' => [
          (l10n.agentTaskStepPackage, state(done: task.artifact != null, tools: const {'package_workspace'})),
        ],
      _ => <(String, _StepState)>[],
    };
    if (steps.isEmpty) return const [];
    return [
      const SizedBox(height: AuraSpacing.lg),
      AuraSectionHeader(title: l10n.agentTaskDeliveryHeading),
      for (final (i, step) in steps.indexed) _DeliveryStep(index: i + 1, label: step.$1, state: step.$2),
    ];
  }

  Future<void> _openPr(String url) async {
    final opened = await ref.read(taskLinkOpenerProvider)(Uri.parse(url));
    if (!opened && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(context.l10n.agentTaskCouldNotOpen)));
    }
  }

  Future<void> _download(AgentTask task) => _run(() async {
        final l10n = context.l10n;
        final name = task.artifact?['name']?.toString() ?? 'project.zip';
        final Uint8List bytes;
        try {
          bytes = await ref.read(agentTaskRepositoryProvider).downloadArtifact(widget.taskId);
        } on ArtifactExpired {
          ref.invalidate(agentTaskProvider(widget.taskId));
          if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(l10n.agentTaskZipExpired)));
          return;
        }
        final saved = await ref.read(taskFileSaverProvider)(name, bytes);
        if (saved != null && mounted) {
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(l10n.agentTaskZipSaved(name))));
        }
      });

  List<Widget> _result(BuildContext context, AgentTask task) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final artifact = task.artifact;
    final skipped = artifact?['skipped'];
    return [
      const SizedBox(height: AuraSpacing.lg),
      AuraSectionHeader(title: l10n.agentTaskDeliveredHeading),
      AuraCard(
        key: const ValueKey('agent-task-result'),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (task.prUrl != null) ...[
              SelectableText(task.prUrl!, style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: palette.brand)),
              const SizedBox(height: AuraSpacing.sm),
              Wrap(
                spacing: AuraSpacing.sm,
                runSpacing: AuraSpacing.xs,
                children: [
                  AuraButton(
                    key: const ValueKey('agent-task-open-pr'),
                    label: l10n.agentTaskOpenPullRequest,
                    icon: Icons.open_in_new,
                    onPressed: () => _openPr(task.prUrl!),
                  ),
                  AuraButton(
                    label: l10n.engineeringCopyLink,
                    icon: Icons.copy,
                    variant: AuraButtonVariant.secondary,
                    onPressed: () async {
                      await Clipboard.setData(ClipboardData(text: task.prUrl!));
                      if (context.mounted) {
                        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(l10n.engineeringLinkCopied)));
                      }
                    },
                  ),
                ],
              ),
            ],
            if (artifact != null) ...[
              Text(
                l10n.agentTaskZipDetails((artifact['files'] as num?)?.toInt() ?? 0, _size((artifact['bytes'] as num?)?.toInt() ?? 0)),
                style: Theme.of(context).textTheme.bodyMedium,
              ),
              if (skipped is List && skipped.isNotEmpty)
                Text(
                  l10n.agentTaskZipSkipped(skipped.take(10).join(', ')),
                  style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
                ),
              const SizedBox(height: AuraSpacing.sm),
              AuraButton(
                key: const ValueKey('agent-task-download'),
                label: l10n.agentTaskDownloadZip,
                icon: Icons.download,
                loading: _busy,
                onPressed: _busy ? null : () => _download(task),
              ),
            ],
            if (task.prUrl == null && artifact == null && task.deliveryMode == 'folder')
              Text(l10n.agentTaskFolderResult, style: Theme.of(context).textTheme.bodyMedium),
          ],
        ),
      ),
    ];
  }

  static String _size(int bytes) {
    if (bytes >= 1024 * 1024) return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
    if (bytes >= 1024) return '${(bytes / 1024).toStringAsFixed(0)} KB';
    return '$bytes B';
  }

  List<Widget> _handoffLinks(BuildContext context, AgentTask task) {
    final l10n = context.l10n;
    final handoff = task.handoff;
    if (handoff == null) return const [];
    final to = handoff['to_task_id']?.toString();
    final from = handoff['from_task_id']?.toString();
    final kind = handoff['kind']?.toString();
    // A continued task keeps the link it came from (`kind`) and names the onward one `to_kind`.
    final toKind = handoff['to_kind']?.toString() ?? kind;
    return [
      const SizedBox(height: AuraSpacing.sm),
      if (to != null)
        _LinkRow(
          key: const ValueKey('agent-task-handoff-to'),
          label: switch (toKind) {
            'revised' => l10n.agentTaskOpenRevisedPlan,
            'follow_up' => l10n.agentTaskOpenNextMessage,
            _ => l10n.agentTaskOpenEngineerTask,
          },
          onTap: () => context.push('/engineer-tasks/$to'),
        ),
      if (from != null)
        _LinkRow(
          key: const ValueKey('agent-task-handoff-from'),
          label: kind == 'follow_up' ? l10n.agentTaskOpenEarlierTurn : l10n.agentTaskOpenSourcePlan,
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
              onPressed: _busy ? null : () => _setGiving(!_giving),
              // Side by side on a phone: the label gives way rather than overflowing.
              expand: true,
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
              // Side by side on a phone: the label gives way rather than overflowing.
              expand: true,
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

/// UX-05: that it is moving -- the step running now (ADR-066), elapsed time or place in line --
/// and that it can be left.
class _ProgressLine extends StatelessWidget {
  const _ProgressLine({required this.task});

  final AgentTask task;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final style = Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary);
    final started = task.startedAt;
    final progress = task.status == 'queued' ? null : task.progress;
    final stepLine = progress == null || progress.total == 0
        ? null
        : progress.current != null
            ? l10n.agentTaskStepOf(progress.step, progress.total, progress.current!)
            : l10n.agentTaskStepsDone(progress.done, progress.total);
    final elapsed = started != null ? l10n.agentTaskRunningFor(DateTime.now().difference(started).inMinutes) : null;
    final line = task.status == 'queued' && task.queuePosition != null
        ? l10n.agentTaskQueuedPosition(task.queuePosition!)
        : stepLine ?? elapsed;
    return Column(
      key: const ValueKey('agent-task-progress'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            // A still icon, not a spinner: the page re-reads the task every few seconds anyway.
            Icon(Icons.hourglass_top, size: 16, color: palette.textSecondary),
            const SizedBox(width: AuraSpacing.sm),
            if (line != null) Expanded(child: Text(line, style: Theme.of(context).textTheme.bodyMedium)),
          ],
        ),
        if (stepLine != null && elapsed != null) ...[
          const SizedBox(height: AuraSpacing.xs),
          Text(elapsed, key: const ValueKey('agent-task-elapsed'), style: style),
        ],
        const SizedBox(height: AuraSpacing.xs),
        Text(l10n.agentTaskLongNote, style: style),
      ],
    );
  }
}

enum _StepState { done, waiting, todo }

class _DeliveryStep extends StatelessWidget {
  const _DeliveryStep({required this.index, required this.label, required this.state});

  final int index;
  final String label;
  final _StepState state;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final numbered = '$index. $label';
    final (icon, color, word) = switch (state) {
      _StepState.done => (Icons.check_circle, palette.success, l10n.agentTaskStepDone),
      _StepState.waiting => (Icons.pending_actions, palette.warning, l10n.agentTaskStepWaiting),
      _StepState.todo => (Icons.radio_button_unchecked, palette.textSecondary, l10n.agentTaskStepToDo),
    };
    return Semantics(
      label: '$index. $label: $word',
      child: Padding(
        key: ValueKey('agent-task-step-$index'),
        padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
        child: Row(
          children: [
            Icon(icon, size: 20, color: color),
            const SizedBox(width: AuraSpacing.sm),
            Expanded(child: Text(numbered, style: Theme.of(context).textTheme.bodyMedium)),
            Text(word, key: ValueKey('agent-task-step-$index-state'), style: Theme.of(context).textTheme.labelMedium?.copyWith(color: color)),
          ],
        ),
      ),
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

/// What was said in this build before [task], oldest first: the person's messages on the right,
/// the Engineer's replies (and the plan, if the build started from one) on the left. Each reply is
/// cut to its opening lines; tapping it opens that turn in full. Nothing shows while it loads or
/// if it cannot be read: the turn on this page stands on its own.
class _EarlierTurns extends ConsumerWidget {
  const _EarlierTurns({required this.task});

  final AgentTask task;

  /// How much of an earlier reply the bubble shows.
  static const replyPreview = 600;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final thread = ref.watch(agentTaskThreadProvider(task.id)).value;
    if (thread == null) return const SizedBox.shrink();
    final at = thread.indexWhere((t) => t.id == task.id);
    final earlier = at < 0 ? const <AgentTask>[] : thread.sublist(0, at);
    if (earlier.isEmpty) return const SizedBox.shrink();
    return Padding(
      key: const ValueKey('agent-task-conversation'),
      padding: const EdgeInsets.only(bottom: AuraSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          AuraSectionHeader(title: l10n.agentTaskConversationHeading),
          for (final (i, turn) in earlier.indexed) ...[
            // The person's own words: the build's first message and each follow-up. A revised plan
            // or the Engineer task an approved plan became was started by a decision, not a message.
            if (i == 0 || turn.isFollowUp) _Bubble.person(key: ValueKey('agent-task-turn-said-${turn.id}'), text: turn.goal),
            _Bubble.engineer(
              key: ValueKey('agent-task-turn-reply-${turn.id}'),
              label: turn.persona == 'analyst' ? l10n.agentTaskPlanHeading : l10n.agentTaskEngineerSaid,
              text: _replyText(l10n, turn),
              onTap: () => context.push('/engineer-tasks/${turn.id}'),
            ),
          ],
          const Divider(height: AuraSpacing.lg),
        ],
      ),
    );
  }

  String _replyText(AppLocalizations l10n, AgentTask turn) {
    final reply = turn.resultMessage ?? '';
    if (reply.isNotEmpty) {
      return reply.length > replyPreview ? '${reply.substring(0, replyPreview).trimRight()}…' : reply;
    }
    return agentTaskErrorText(l10n, turn) ?? agentTaskStatusLabel(l10n, turn.status);
  }
}

/// One message in the build's conversation.
class _Bubble extends StatelessWidget {
  const _Bubble.person({super.key, required this.text})
      : fromPerson = true,
        label = null,
        onTap = null;

  const _Bubble.engineer({super.key, required this.text, required this.label, required this.onTap})
      : fromPerson = false;

  final bool fromPerson;
  final String text;
  final String? label;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final style = Theme.of(context).textTheme.bodyMedium;
    final radius = BorderRadius.circular(AuraRadius.lg);
    final bubble = Container(
      padding: const EdgeInsets.all(AuraSpacing.sm),
      decoration: fromPerson
          ? BoxDecoration(gradient: palette.userBubbleGradient, borderRadius: radius)
          : BoxDecoration(color: palette.surface, border: Border.all(color: palette.border), borderRadius: radius),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (label != null)
            Text(label!, style: Theme.of(context).textTheme.labelMedium?.copyWith(color: palette.textSecondary)),
          Text(text, style: fromPerson ? style?.copyWith(color: palette.onUserBubble) : style),
        ],
      ),
    );
    return Padding(
      padding: const EdgeInsets.only(top: AuraSpacing.xs),
      child: Align(
        alignment: fromPerson ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart,
        child: FractionallySizedBox(
          widthFactor: 0.88,
          alignment: fromPerson ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart,
          child: onTap == null ? bubble : InkWell(borderRadius: radius, onTap: onTap, child: bubble),
        ),
      ),
    );
  }
}
