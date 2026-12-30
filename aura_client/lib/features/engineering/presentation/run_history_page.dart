import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/design_system/components/aura_refresh_action.dart';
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

/// The query the page is showing ('' lists the newest runs).
class _RunSearchQuery extends Notifier<String> {
  @override
  String build() => '';

  void set(String value) => state = value;
}

final _runSearchQueryProvider = NotifierProvider.autoDispose<_RunSearchQuery, String>(_RunSearchQuery.new);

final _runSearchProvider = FutureProvider.autoDispose<RunSearchResult>((ref) {
  final query = ref.watch(_runSearchQueryProvider);
  return ref.read(runHistoryRepositoryProvider).search(query: query);
});

/// The runs grouped by UTC day (`GET /agents/runs/timeline`), for the "By day" view.
final _runDaysProvider = FutureProvider.autoDispose<RunDayTimeline>(
  (ref) => ref.read(runHistoryRepositoryProvider).daysTimeline(),
);

enum _RunView { list, byDay }

/// Search the person's agent runs and open any one as a timeline (ADR-043 section 5, inventory
/// row 71). Reached from the Engineer history page.
class RunHistoryPage extends ConsumerStatefulWidget {
  const RunHistoryPage({super.key});

  @override
  ConsumerState<RunHistoryPage> createState() => _RunHistoryPageState();
}

class _RunHistoryPageState extends ConsumerState<RunHistoryPage> {
  final _controller = TextEditingController();
  _RunView _view = _RunView.list;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _search() => ref.read(_runSearchQueryProvider.notifier).set(_controller.text.trim());

  Future<void> _stopAll() async {
    final l10n = context.l10n;
    final messenger = ScaffoldMessenger.of(context);
    final palette = AuraPalette.of(context);
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.agentStopAllTitle),
        content: Text(l10n.agentStopAllMessage),
        actions: [
          TextButton(onPressed: () => Navigator.of(ctx).pop(false), child: Text(l10n.cancel)),
          FilledButton(
            key: const ValueKey('stop-all-confirm'),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.agentStopAllConfirm),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    try {
      final result = await ref.read(runHistoryRepositoryProvider).stopAll();
      ref.invalidate(_runSearchProvider);
      AuraSnackbar.showOn(
        messenger,
        palette: palette,
        message: result.tasksCancelled > 0
            ? l10n.agentStopAllDoneTasks(
                result.turnsStopped, result.desktopSessionsClosed, result.tasksCancelled)
            : result.stoppedAnything
                ? l10n.agentStopAllDone(result.turnsStopped, result.desktopSessionsClosed)
                : result.otherWorkersSignalled
                    ? l10n.agentStopAllSignalled
                    : l10n.agentStopAllNothing,
      );
      // A task that would not cancel must not hide behind the success line.
      if (result.tasksCancelFailed > 0) {
        AuraSnackbar.showOn(
          messenger,
          palette: palette,
          message: l10n.agentStopAllTasksFailed(result.tasksCancelFailed),
          kind: AuraSnackbarKind.error,
        );
      }
    } catch (err) {
      AuraSnackbar.showOn(messenger, palette: palette, message: AuraFailure.from(err).message, kind: AuraSnackbarKind.error);
    }
  }

  /// Pause, resume or redirect the running agent (ADR-059). All three are cooperative: the agent
  /// holds or changes course at its next checkpoint, never in the middle of a tool call.
  Future<void> _control(Future<int> Function(RunHistoryRepository repo) call, String doneText) async {
    final l10n = context.l10n;
    final messenger = ScaffoldMessenger.of(context);
    final palette = AuraPalette.of(context);
    try {
      final reached = await call(ref.read(runHistoryRepositoryProvider));
      AuraSnackbar.showOn(messenger, palette: palette, message: reached > 0 ? doneText : l10n.agentControlNothing);
    } catch (err) {
      AuraSnackbar.showOn(messenger, palette: palette, message: AuraFailure.from(err).message, kind: AuraSnackbarKind.error);
    }
  }

  Future<void> _redirect() async {
    final l10n = context.l10n;
    final controller = TextEditingController();
    final text = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.agentRedirectTitle),
        content: TextField(
          key: const ValueKey('redirect-field'),
          controller: controller,
          autofocus: true,
          maxLength: 1000,
          maxLines: 4,
          decoration: InputDecoration(hintText: l10n.agentRedirectHint),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.of(ctx).pop(), child: Text(l10n.cancel)),
          FilledButton(
            key: const ValueKey('redirect-send'),
            onPressed: () => Navigator.of(ctx).pop(controller.text.trim()),
            child: Text(l10n.agentRedirectSend),
          ),
        ],
      ),
    );
    // Not disposed here: the dialog is still animating out and its field reads this controller; with no
    // listeners attached there is nothing to release.
    if (text == null || text.isEmpty || !mounted) return;
    await _control((repo) => repo.redirect(text), l10n.agentRedirectDone);
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final results = ref.watch(_runSearchProvider);
    final byDay = _view == _RunView.byDay;
    Future<void> refresh() => byDay ? ref.refresh(_runDaysProvider.future) : ref.refresh(_runSearchProvider.future);

    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: palette.background,
        title: Text(l10n.runSearchTitle),
        actions: [
          AuraRefreshAction(onRefresh: refresh),
          IconButton(
            key: const ValueKey('pause-button'),
            tooltip: l10n.agentPauseTooltip,
            icon: const Icon(Icons.pause_circle_outline),
            onPressed: () => _control((repo) => repo.pause(), l10n.agentPauseDone),
          ),
          IconButton(
            key: const ValueKey('resume-button'),
            tooltip: l10n.agentResumeTooltip,
            icon: const Icon(Icons.play_circle_outline),
            onPressed: () => _control((repo) => repo.resume(), l10n.agentResumeDone),
          ),
          IconButton(
            key: const ValueKey('redirect-button'),
            tooltip: l10n.agentRedirectTooltip,
            icon: const Icon(Icons.alt_route),
            onPressed: _redirect,
          ),
          IconButton(
            key: const ValueKey('stop-all-button'),
            tooltip: l10n.agentStopAllTitle,
            icon: Icon(Icons.stop_circle_outlined, color: Theme.of(context).colorScheme.error),
            onPressed: _stopAll,
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: refresh,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.all(AuraSpacing.md),
          children: [
            SegmentedButton<_RunView>(
              key: const ValueKey('run-view-switch'),
              segments: [
                ButtonSegment(value: _RunView.list, icon: const Icon(Icons.list), label: Text(l10n.runViewList)),
                ButtonSegment(
                    value: _RunView.byDay, icon: const Icon(Icons.calendar_month_outlined), label: Text(l10n.runViewByDay)),
              ],
              selected: {_view},
              onSelectionChanged: (value) => setState(() => _view = value.first),
            ),
            const SizedBox(height: AuraSpacing.md),
            if (byDay)
              const _DaysView()
            else ...[
            Row(
              children: [
                Expanded(
                  child: AuraTextField(
                    controller: _controller,
                    hintText: l10n.runSearchHint,
                    prefixIcon: Icons.search,
                    textInputAction: TextInputAction.search,
                    onSubmitted: (_) => _search(),
                  ),
                ),
                const SizedBox(width: AuraSpacing.sm),
                IconButton.filled(
                  key: const ValueKey('run-search-button'),
                  tooltip: l10n.runSearchButton,
                  icon: const Icon(Icons.search),
                  onPressed: _search,
                ),
              ],
            ),
            const SizedBox(height: AuraSpacing.md),
            results.whenShown(
              data: (result) => _Results(result: result),
              loading: () => const Padding(
                padding: EdgeInsets.symmetric(vertical: AuraSpacing.xl),
                child: Center(child: CircularProgressIndicator()),
              ),
              error: (err, retrying) => AuraFailureView(
                failure: AuraFailure.from(err),
                retrying: retrying,
                onRetry: () => ref.invalidate(_runSearchProvider),
              ),
            ),
            ],
            const SizedBox(height: AuraSpacing.md),
            Text(
              l10n.runRetentionNote,
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 12, color: AuraPalette.of(context).textSecondary),
            ),
          ],
        ),
      ),
    );
  }
}

/// The runs of the last 14 days grouped by UTC day: each day's counts, and its runs (each opens its
/// timeline). The server groups and sums; nothing is recomputed here.
class _DaysView extends ConsumerWidget {
  const _DaysView();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final days = ref.watch(_runDaysProvider);
    return days.whenShown(
      data: (timeline) {
        if (timeline.days.isEmpty) {
          return AuraEmptyState(
            key: const ValueKey('run-days-empty'),
            icon: Icons.calendar_month_outlined,
            title: l10n.runDaysEmpty,
          );
        }
        return Column(
          key: const ValueKey('run-days'),
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l10n.runDaysNote, style: TextStyle(fontSize: 11, color: palette.textSecondary)),
            const SizedBox(height: AuraSpacing.sm),
            for (final day in timeline.days)
              Padding(
                padding: const EdgeInsets.only(bottom: AuraSpacing.md),
                child: _DayCard(day: day),
              ),
          ],
        );
      },
      loading: () => const Padding(
        padding: EdgeInsets.symmetric(vertical: AuraSpacing.xl),
        child: Center(child: CircularProgressIndicator()),
      ),
      error: (err, retrying) => AuraFailureView(
        failure: AuraFailure.from(err),
        retrying: retrying,
        onRetry: () => ref.invalidate(_runDaysProvider),
      ),
    );
  }
}

class _DayCard extends StatelessWidget {
  const _DayCard({required this.day});

  final RunDay day;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final fmt = DateFormat.Hm();
    return AuraCard(
      key: ValueKey('run-day-${day.date.toIso8601String().substring(0, 10)}'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // The server's day is a UTC date; formatted as that date, not shifted to the local zone.
          Text(DateFormat.yMMMEd().format(DateTime(day.date.year, day.date.month, day.date.day)),
              style: Theme.of(context).textTheme.titleSmall),
          const SizedBox(height: 2),
          Text(l10n.runDaySummary(day.runs, day.toolCalls, day.tokensUsed),
              style: TextStyle(fontSize: 12, color: palette.textSecondary)),
          if (day.byStatus.isNotEmpty)
            Text(
              [for (final e in day.byStatus.entries) '${runStatusLabel(l10n, e.key)} ${e.value}'].join(' · '),
              style: TextStyle(fontSize: 12, color: palette.textSecondary),
            ),
          const SizedBox(height: AuraSpacing.sm),
          for (final item in day.items)
            InkWell(
              key: ValueKey('run-day-item-${item.id}'),
              onTap: () => showRunTimeline(context, item.id),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        runTitle(l10n, goalPreview: item.goalPreview, agent: item.agent, createdAt: item.createdAt),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    const SizedBox(width: AuraSpacing.sm),
                    Text(runStatusLabel(l10n, item.status),
                        style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                            color: item.status == 'failed' || item.status == 'budget_exhausted'
                                ? palette.danger
                                : palette.textSecondary)),
                    const SizedBox(width: AuraSpacing.sm),
                    Text(fmt.format(item.createdAt.toLocal()), style: TextStyle(fontSize: 11, color: palette.textSecondary)),
                  ],
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _Results extends StatelessWidget {
  const _Results({required this.result});

  final RunSearchResult result;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    if (result.runs.isEmpty) {
      return AuraEmptyState(
        icon: Icons.search_off,
        title: l10n.runSearchEmpty,
        message: l10n.runSearchEmptyMessage,
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          l10n.runSearchResults(result.totalMatches),
          style: TextStyle(fontSize: 12, color: palette.textSecondary),
        ),
        // What is being searched, in the server's own words (goal text is not stored by default).
        if (result.scopeNote != null && result.scopeNote!.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 2, bottom: AuraSpacing.sm),
            child: Text(result.scopeNote!, style: TextStyle(fontSize: 11, color: palette.textSecondary)),
          ),
        for (final run in result.runs)
          Padding(
            padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
            child: RunTile(run: run, onTap: () => showRunTimeline(context, run.id)),
          ),
      ],
    );
  }
}

/// One run in a list. A failed run is red *and* says so in words with its own icon.
class RunTile extends StatelessWidget {
  const RunTile({super.key, required this.run, this.onTap});

  final AgentRunSummary run;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final failed = run.isFailed;
    final word = runStatusLabel(l10n, run.status);
    final color = failed
        ? palette.danger
        : switch (run.status) {
            'completed' => palette.success,
            _ => palette.warning,
          };
    final body = InkWell(
      onTap: onTap,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(failed ? Icons.error_outline : Icons.smart_toy_outlined, size: 20, color: failed ? palette.danger : palette.brand),
          const SizedBox(width: AuraSpacing.sm),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  runTitle(l10n, goalPreview: run.goalPreview, agent: run.agent, createdAt: run.createdAt),
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                        fontWeight: FontWeight.w600,
                        color: failed ? palette.danger : null,
                      ),
                ),
                if (run.goalPreview != null)
                  Text(run.agent, style: TextStyle(fontSize: 12, color: palette.textSecondary)),
                const SizedBox(height: 2),
                Text(
                  l10n.runSummaryLine(run.planStepsTotal, run.toolCalls),
                  style: TextStyle(fontSize: 12, color: palette.textSecondary),
                ),
                if (run.tools.isNotEmpty)
                  Text(
                    run.tools.take(4).join(', '),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: AuraTypography.code(palette, fontSize: 11, color: palette.textSecondary),
                  ),
                Text(
                  DateFormat.yMMMd().add_jm().format(run.createdAt.toLocal()),
                  style: TextStyle(fontSize: 11, color: palette.textSecondary),
                ),
              ],
            ),
          ),
          Text(
            word,
            key: failed ? const ValueKey('run-failed-label') : null,
            style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: color),
          ),
        ],
      ),
    );
    final card = failed
        ? Container(
            key: const ValueKey('run-failed-card'),
            padding: const EdgeInsets.all(AuraSpacing.lg),
            decoration: BoxDecoration(
              color: palette.danger.withValues(alpha: 0.10),
              borderRadius: BorderRadius.circular(AuraRadius.lg),
              border: Border.all(color: palette.danger),
            ),
            child: body,
          )
        : AuraCard(child: body);
    return Semantics(label: '${run.agent}, $word', child: card);
  }
}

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
