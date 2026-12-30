import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/async_shown.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/run_history_repository.dart';

/// A run's title: what was asked, when the server keeps it (an operator's choice, off by default for
/// privacy), else when it ran. The agent's own name ("engineer") said nothing, on every row alike.
String runTitle(
  AppLocalizations l10n, {
  required String? goalPreview,
  required String agent,
  required DateTime createdAt,
  DateTime? now,
}) {
  if (goalPreview != null) return goalPreview;
  final at = createdAt.toLocal();
  final today = now ?? DateTime.now();
  final sameDay = at.year == today.year && at.month == today.month && at.day == today.day;
  final time = (sameDay ? DateFormat.jm() : DateFormat.MMMd().add_jm()).format(at);
  return agent == 'engineer' ? l10n.runTitleCode(time) : l10n.runTitleOther(time);
}

String runStatusLabel(AppLocalizations l10n, String status) => switch (status) {
      'failed' => l10n.runStatusFailed,
      'completed' => l10n.runStatusCompleted,
      'partial' => l10n.runStatusPartial,
      'running' => l10n.runStatusRunning,
      'awaiting_approval' => l10n.runStatusAwaitingApproval,
      'budget_exhausted' => l10n.runStatusBudgetExhausted,
      'cancelled' => l10n.runStatusCancelled,
      'stuck' => l10n.runStatusStuck,
      _ => status,
    };

/// How often a running run's log is read again while its timeline is open and following.
const Duration kRunLogPollEvery = Duration(seconds: 3);

void showRunTimeline(BuildContext context, String runId, {Duration pollEvery = kRunLogPollEvery}) {
  showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Colors.transparent,
    builder: (_) => RunTimelineSheet(runId: runId, pollEvery: pollEvery),
  );
}

/// The timeline of one run: its metrics and every recorded step in order, grouped by pass. A run that
/// is still running is followed live (its log is read again every [pollEvery]) and can be cancelled.
class RunTimelineSheet extends ConsumerWidget {
  const RunTimelineSheet({super.key, required this.runId, this.pollEvery = kRunLogPollEvery});

  final String runId;
  final Duration pollEvery;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    // `skipLoadingOnReload`: the refresh a finished run triggers must not rebuild the body from
    // scratch (that would drop what is on screen for a spinner).
    final timeline = ref.watch(agentRunTimelineProvider(runId));
    final maxHeight = MediaQuery.sizeOf(context).height * 0.85;

    return SafeArea(
      child: Align(
        alignment: Alignment.bottomCenter,
        child: ConstrainedBox(
          constraints: BoxConstraints(maxHeight: maxHeight),
          child: Container(
            decoration: BoxDecoration(
              color: palette.surface,
              borderRadius: const BorderRadius.vertical(top: Radius.circular(AuraRadius.xl)),
              border: Border.all(color: palette.border),
            ),
            padding: const EdgeInsets.all(AuraSpacing.lg),
            child: SingleChildScrollView(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(l10n.runTimelineTitle, style: Theme.of(context).textTheme.titleSmall),
                  const SizedBox(height: AuraSpacing.sm),
                  timeline.whenShown(
                    skipLoadingOnReload: true,
                    data: (t) => _TimelineBody(
                      key: ValueKey('run-timeline-body-$runId'),
                      timeline: t,
                      pollEvery: pollEvery,
                    ),
                    loading: () => const Padding(
                      padding: EdgeInsets.symmetric(vertical: AuraSpacing.xl),
                      child: Center(child: CircularProgressIndicator()),
                    ),
                    error: (err, retrying) => AuraFailureView(
                      failure: AuraFailure.from(err),
                      retrying: retrying,
                      onRetry: () => ref.invalidate(agentRunTimelineProvider(runId)),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _TimelineBody extends ConsumerStatefulWidget {
  const _TimelineBody({super.key, required this.timeline, required this.pollEvery});

  final AgentRunTimeline timeline;
  final Duration pollEvery;

  @override
  ConsumerState<_TimelineBody> createState() => _TimelineBodyState();
}

class _TimelineBodyState extends ConsumerState<_TimelineBody> {
  Timer? _timer;

  /// Steps read from `/logs` after the timeline was loaded; merged by `seq`, never shown twice.
  final Map<int, AgentRunStep> _live = {};

  /// The run's status as the latest `/logs` read gave it; null until one has.
  String? _liveStatus;

  /// Reading the log is switched on (the person can pause it). Only ever on for a running run.
  bool _following = false;
  bool _lost = false;
  bool _polling = false;
  bool _cancelRequested = false;
  bool _cancelling = false;

  String get _status => _liveStatus ?? widget.timeline.run.status;
  bool get _running => _status == 'running';

  List<AgentRunStep> get _steps {
    final bySeq = {for (final s in widget.timeline.steps) s.seq: s, ..._live};
    return (bySeq.values.toList()..sort((a, b) => a.seq.compareTo(b.seq)));
  }

  int get _lastSeq => _steps.isEmpty ? -1 : _steps.last.seq;

  @override
  void initState() {
    super.initState();
    if (widget.timeline.run.status == 'running') {
      _following = true;
      _schedule(widget.pollEvery);
    }
  }

  @override
  void didUpdateWidget(_TimelineBody old) {
    super.didUpdateWidget(old);
    if (!identical(old.timeline, widget.timeline)) {
      // A fresh read of the whole run: it holds everything /logs had, so start from it.
      final newest = widget.timeline.steps.isEmpty ? -1 : widget.timeline.steps.last.seq;
      _live.removeWhere((seq, _) => seq <= newest);
      _liveStatus = null;
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  void _schedule(Duration after) {
    _timer?.cancel();
    if (!_following) return;
    _timer = Timer(after, _poll);
  }

  Future<void> _poll() async {
    if (!mounted || !_following || _polling) return;
    _polling = true;
    try {
      final repo = ref.read(runHistoryRepositoryProvider);
      final runId = widget.timeline.run.id;
      while (true) {
        final page = await repo.logs(runId, afterSeq: _lastSeq);
        if (!mounted) return;
        setState(() {
          for (final step in page.steps) {
            _live[step.seq] = step;
          }
          _liveStatus = page.status.isEmpty ? _liveStatus : page.status;
          _lost = false;
        });
        // More is already waiting: read it now rather than a poll interval later.
        if (page.nextAfterSeq != null && _following) continue;
        if (page.finished) {
          setState(() => _following = false);
          // The run ended: read it whole once, so the metrics (tokens, tool calls) are final.
          ref.invalidate(agentRunTimelineProvider(runId));
        } else {
          // Nothing new: wait longer before asking again.
          _schedule(page.steps.isEmpty ? widget.pollEvery * 2 : widget.pollEvery);
        }
        return;
      }
    } catch (_) {
      if (!mounted) return;
      // Stop quietly and say so; the run itself is not affected.
      setState(() {
        _following = false;
        _lost = true;
      });
    } finally {
      _polling = false;
    }
  }

  void _setFollowing(bool on) {
    setState(() {
      _following = on;
      if (on) _lost = false;
    });
    if (on) {
      _schedule(Duration.zero);
    } else {
      _timer?.cancel();
    }
  }

  Future<void> _cancel() async {
    final l10n = context.l10n;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.runCancelTitle),
        content: Text(l10n.runCancelMessage),
        actions: [
          TextButton(onPressed: () => Navigator.of(ctx).pop(false), child: Text(l10n.runCancelKeep)),
          FilledButton(
            key: const ValueKey('run-cancel-confirm'),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.runCancel),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    setState(() => _cancelling = true);
    final messenger = ScaffoldMessenger.of(context);
    final palette = AuraPalette.of(context);
    final runId = widget.timeline.run.id;
    try {
      final outcome = await ref.read(runHistoryRepositoryProvider).cancel(runId);
      if (!mounted) return;
      switch (outcome) {
        case RunCancelOutcome.requested:
          // The run ends at its next step: keep following so the end shows up when it happens.
          setState(() => _cancelRequested = true);
          if (!_following) _setFollowing(true);
          AuraSnackbar.showOn(messenger, palette: palette, message: l10n.runCancelRequested);
        case RunCancelOutcome.orphaned:
        case RunCancelOutcome.alreadyFinished:
          setState(() => _following = false);
          _timer?.cancel();
          ref.invalidate(agentRunTimelineProvider(runId));
          AuraSnackbar.showOn(
            messenger,
            palette: palette,
            message: outcome == RunCancelOutcome.orphaned ? l10n.runCancelOrphaned : l10n.runCancelAlreadyFinished,
          );
        case RunCancelOutcome.unavailable:
          AuraSnackbar.showOn(messenger, palette: palette, message: l10n.runCancelUnavailable);
      }
    } catch (err) {
      if (!mounted) return;
      AuraSnackbar.showOn(messenger, palette: palette, message: AuraFailure.from(err).message, kind: AuraSnackbarKind.error);
    } finally {
      if (mounted) setState(() => _cancelling = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final run = widget.timeline.run;
    final failed = run.isFailed || _status == 'failed' || _status == 'budget_exhausted';
    final word = runStatusLabel(l10n, _status);
    final fmt = DateFormat.Hms();

    Widget metric(String label, String value) => Padding(
          padding: const EdgeInsetsDirectional.only(end: AuraSpacing.lg),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(label, style: TextStyle(fontSize: 11, color: palette.textSecondary)),
              Text(value, style: const TextStyle(fontWeight: FontWeight.w600)),
            ],
          ),
        );

    final steps = _steps;
    final children = <Widget>[
      Row(
        children: [
          Icon(failed ? Icons.error_outline : Icons.smart_toy_outlined, size: 18, color: failed ? palette.danger : palette.brand),
          const SizedBox(width: 6),
          Expanded(
            child: Text(
              runTitle(l10n, goalPreview: run.goalPreview, agent: run.agent, createdAt: run.createdAt),
              style: const TextStyle(fontWeight: FontWeight.w600),
            ),
          ),
          Text(
            word,
            key: const ValueKey('run-timeline-status'),
            style: TextStyle(fontWeight: FontWeight.w600, color: failed ? palette.danger : palette.textSecondary),
          ),
        ],
      ),
      const SizedBox(height: AuraSpacing.sm),
      Wrap(
        runSpacing: AuraSpacing.sm,
        children: [
          metric(l10n.runMetricElapsed, l10n.runSeconds(run.elapsedSeconds.toStringAsFixed(1))),
          metric(l10n.runMetricTokens, '${run.tokensUsed}'),
          metric(l10n.runMetricToolCalls, '${run.toolCallsOk}/${run.toolCalls}'),
          metric(l10n.runMetricIterations, '${run.iterations}'),
        ],
      ),
      if (run.stopReason != null || run.exhaustedBudget != null || run.retryOf != null)
        Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.sm),
          child: Column(
            key: const ValueKey('run-stop-info'),
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (run.stopReason != null)
                Text(l10n.runStopReason(run.stopReason!), style: TextStyle(fontSize: 12, color: palette.textSecondary)),
              if (run.exhaustedBudget != null)
                Text(l10n.runBudgetExhausted(run.exhaustedBudget!),
                    style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: palette.danger)),
              if (run.retryOf != null)
                Text(l10n.runRetryOf(run.retryOf!), style: TextStyle(fontSize: 12, color: palette.textSecondary)),
            ],
          ),
        ),
      const SizedBox(height: AuraSpacing.md),
      if (_running || _lost)
        Padding(
          padding: const EdgeInsets.only(bottom: AuraSpacing.md),
          child: Wrap(
            spacing: AuraSpacing.sm,
            runSpacing: AuraSpacing.sm,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                _lost
                    ? l10n.runLiveLost
                    : _following
                        ? l10n.runLiveFollowing
                        : l10n.runLivePaused,
                key: const ValueKey('run-live-status'),
                style: TextStyle(fontSize: 12, color: _lost ? palette.danger : palette.textSecondary),
              ),
              if (_running)
                TextButton.icon(
                  key: const ValueKey('run-live-toggle'),
                  onPressed: () => _setFollowing(!_following),
                  icon: Icon(_following ? Icons.pause : Icons.play_arrow, size: 18),
                  label: Text(_following ? l10n.runLivePause : l10n.runLiveFollow),
                ),
              if (_running && !_cancelRequested)
                OutlinedButton.icon(
                  key: const ValueKey('run-cancel'),
                  onPressed: _cancelling ? null : _cancel,
                  icon: const Icon(Icons.stop_circle_outlined, size: 18),
                  label: Text(l10n.runCancel),
                ),
            ],
          ),
        ),
    ];

    if (steps.isEmpty) {
      children.add(Text(l10n.runTimelineNoSteps, style: TextStyle(color: palette.textSecondary)));
    }
    int? currentIteration;
    for (final step in steps) {
      if (step.iteration != currentIteration) {
        currentIteration = step.iteration;
        children.add(Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.sm, bottom: AuraSpacing.xs),
          child: Text(
            l10n.runTimelineIteration(step.iteration),
            style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: palette.textSecondary),
          ),
        ));
      }
      final stepColor = step.isFailed ? palette.danger : palette.textPrimary;
      children.add(Padding(
        key: ValueKey('run-step-${step.seq}'),
        padding: const EdgeInsets.symmetric(vertical: 3),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(step.isFailed ? Icons.error_outline : Icons.check_circle_outline, size: 16, color: step.isFailed ? palette.danger : palette.success),
            const SizedBox(width: AuraSpacing.sm),
            Expanded(
              child: Text(
                [step.tool ?? step.kind, if (step.phase.isNotEmpty && step.tool != null) step.phase].join(' · '),
                style: TextStyle(color: stepColor, fontWeight: step.isFailed ? FontWeight.w600 : FontWeight.w400),
              ),
            ),
            if (step.isFailed)
              Text(step.errorKind ?? l10n.runTimelineStepFailed, style: TextStyle(fontSize: 12, color: palette.danger)),
            const SizedBox(width: AuraSpacing.sm),
            Text(fmt.format(step.createdAt.toLocal()), style: TextStyle(fontSize: 11, color: palette.textSecondary)),
          ],
        ),
      ));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: children);
  }
}
