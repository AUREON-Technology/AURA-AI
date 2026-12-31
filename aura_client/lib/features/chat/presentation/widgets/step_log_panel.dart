import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../../data/step_view_mode.dart';
import '../../data/turn_meta.dart';
import 'step_messages.dart' show StepMessages;

/// Live progress for a turn's plan/tool steps (`TurnMeta.steps`).
///
/// The data has flowed from the backend's `step` SSE frames since the turn feature shipped
/// (`ChatRepository` already appends every `TurnStep` it sees) -- nothing rendered it. Shown for
/// any turn with steps, not just Engineer-agent ones: the data is the same shape for every
/// plan-executing turn, and there is no client-visible "which agent answered this" signal to
/// gate on that would be worth the extra plumbing.
///
/// [mode] picks how much is shown (UX-06). Summary is one line of counts, and still lists every
/// step that failed, was blocked or only partly worked, and the one running now: a short view
/// never hides trouble. Detailed adds each step's status, kind and time, and its detail whatever
/// its status. With [onModeChanged] the panel offers the choice itself.
class StepLogPanel extends StatelessWidget {
  const StepLogPanel({
    super.key,
    required this.steps,
    this.live = false,
    this.mode = StepViewMode.normal,
    this.onModeChanged,
    this.showCount = false,
    this.awaitingApproval = true,
    this.approved = false,
    this.plain = false,
  });

  final List<TurnStep> steps;

  /// The Code sessions: a failed step says why in one plain sentence, with the tool's own words behind
  /// Details, and one the person approved says only that.
  final bool plain;

  final StepViewMode mode;

  final ValueChanged<StepViewMode>? onModeChanged;

  /// Says how many steps are done over the rows in every view, not only in the summary (the Code
  /// sessions, where a turn has many).
  final bool showCount;

  /// Whether the held steps can still be approved, and whether they were (the work then went on in the
  /// next reply). Neither: the person said no, or the approval ran out.
  final bool awaitingApproval;
  final bool approved;

  /// Whether the turn is still streaming. Only then can a step be running: in a finished turn a
  /// step stored as `running` never got its final status, and spinning forever would claim
  /// otherwise (G-14d).
  final bool live;

  /// One row per `step_id`, each with its latest status: turns stored before steps were
  /// updated in place ([upsertStep]) kept every status frame as its own row (G-14d).
  static List<TurnStep> dedupe(List<TurnStep> steps) {
    final rows = <TurnStep>[];
    for (final step in steps) {
      upsertStep(rows, step);
    }
    return rows;
  }

  /// A check that looked and had nothing to do ("No skill matched this request"). It is no step of the
  /// work: counted, it left a finished turn at "13 of 14". Only Detailed lists it.
  static bool _isIdleCheck(TurnStep s) => s.kind == 'skill' && s.status == 'skipped';

  /// The rows this panel is about in [mode]; with none it draws nothing.
  static List<TurnStep> rowsFor(List<TurnStep> steps, StepViewMode mode) => [
        for (final step in dedupe(steps))
          if (mode == StepViewMode.detailed || !_isIdleCheck(step)) step,
      ];

  /// A step held for the person's OK. The server sends it as blocked; it did not fail and nothing is in
  /// its way but the answer, so it never reads "Blocked".
  static bool _isHeld(TurnStep s) => s.status == 'blocked' && StepMessages.isHeld(s);

  static bool _isDone(TurnStep s) => s.status == 'succeeded' || s.status == 'done' || s.status == 'degraded';

  /// The steps Summary still shows: anything that went wrong, and the step running now.
  static bool _needsShowing(TurnStep s, bool live) =>
      s.status == 'failed' || s.status == 'blocked' || s.status == 'degraded' || (live && s.status == 'running');

  @override
  Widget build(BuildContext context) {
    final steps = rowsFor(this.steps, mode);
    if (steps.isEmpty) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final shown = mode == StepViewMode.summary ? steps.where((s) => _needsShowing(s, live)).toList() : steps;
    final counted = steps.where((s) => !_isIdleCheck(s)).toList();
    final done = counted.where(_isDone).length;
    final failed = steps.where((s) => s.status == 'failed').length;
    final held = counted.where(_isHeld).length;
    final heldWord = approved
        ? (plain ? l10n.codeStepApproved : l10n.chatStepApprovedBelow)
        : awaitingApproval
            ? l10n.chatStepWaitingForOk
            : l10n.chatStepStatusNotFinished;
    final note = TextStyle(fontSize: 12, color: palette.textSecondary);

    return AuraCard(
      key: const Key('step-log-panel'),
      padding: const EdgeInsets.symmetric(
        horizontal: AuraSpacing.md,
        vertical: AuraSpacing.sm,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (mode == StepViewMode.summary || showCount || onModeChanged != null)
            Row(
              children: [
                Expanded(
                  child: mode == StepViewMode.summary || showCount
                      ? Text(
                          [
                            if (counted.isNotEmpty)
                              done == counted.length
                                  ? l10n.chatStepsAllDone(done)
                                  : l10n.chatStepsDoneCount(done, counted.length),
                            if (held > 0 && awaitingApproval && !approved) l10n.chatStepsWaitingCount(held),
                            if (failed > 0) l10n.chatStepsFailedCount(failed),
                          ].join(' · '),
                          key: const Key('step-log-summary'),
                          style: TextStyle(fontSize: 13, color: palette.textPrimary),
                        )
                      : const SizedBox.shrink(),
                ),
                if (onModeChanged != null) _modeMenu(context),
              ],
            ),
          for (var i = 0; i < shown.length; i++) ...[
            if (i > 0 || mode == StepViewMode.summary || onModeChanged != null) const SizedBox(height: AuraSpacing.xs),
            _StepRow(step: shown[i], palette: palette, live: live, detailed: mode == StepViewMode.detailed, heldWord: heldWord, held: _isHeld(shown[i]), approved: approved, plain: plain),
          ],
          if (mode == StepViewMode.detailed && steps.any((s) => s.elapsedMs != null)) ...[
            const SizedBox(height: AuraSpacing.xs),
            Text(l10n.chatStepsTotalTime(_seconds(steps.fold<double>(0, (t, s) => t + (s.elapsedMs ?? 0)))), style: note),
          ],
        ],
      ),
    );
  }

  Widget _modeMenu(BuildContext context) {
    final l10n = context.l10n;
    return PopupMenuButton<StepViewMode>(
      key: const Key('step-view-mode'),
      tooltip: l10n.chatStepViewTooltip,
      icon: const Icon(Icons.tune, size: 16),
      padding: EdgeInsets.zero,
      constraints: const BoxConstraints(),
      iconSize: 16,
      onSelected: onModeChanged,
      itemBuilder: (_) => [
        for (final option in StepViewMode.values)
          CheckedPopupMenuItem<StepViewMode>(
            key: Key('step-view-${option.name}'),
            value: option,
            checked: option == mode,
            child: Text(switch (option) {
              StepViewMode.summary => l10n.chatStepViewSummary,
              StepViewMode.normal => l10n.chatStepViewNormal,
              StepViewMode.detailed => l10n.chatStepViewDetailed,
            }),
          ),
      ],
    );
  }
}

/// Why a step ended as it did. The computer's own refusals carry a code the app has words for, in the
/// person's language.
String stepDetailText(AppLocalizations l10n, String detail) {
  if (detail.contains('remote_terminal_disabled')) return l10n.chatStepTerminalOff;
  if (detail.contains('remote_control_disabled')) return l10n.engineerComputerStepControl;
  return detail;
}

/// Why a tool's step failed, in one plain sentence; null for a step whose [TurnStep.detail] already is one
/// (a workspace that did not wake, a folder that did not open).
String? stepProblemText(AppLocalizations l10n, TurnStep step) {
  if (step.status != 'failed' || step.tool == null) return null;
  final detail = step.detail ?? '';
  if (detail.contains('remote_terminal_disabled') || detail.contains('remote_control_disabled')) return null;
  final found = RegExp(r'exactly one occurrence.*found (\d+)', dotAll: true).firstMatch(detail)?.group(1);
  if (found != null) return found == '0' ? l10n.codeStepFailedTextMissing : l10n.codeStepFailedTextTwice;
  if (step.errorKind == 'unresolved_argument') return l10n.codeStepFailedNoSingleFile;
  if (step.errorKind == 'timeout' || detail.contains(' timed out after ')) return l10n.codeStepFailedTime;
  // A command that ran and ended with an error has no error kind: the call itself worked.
  if (step.errorKind == null && step.command != null) return l10n.codeStepFailedCommand;
  if (RegExp('no such file|does not exist|not found', caseSensitive: false).hasMatch(detail)) {
    return l10n.codeStepFailedNoFile;
  }
  return l10n.codeStepFailedOther;
}

/// Milliseconds as seconds with one decimal place, for the Detailed view.
String _seconds(double ms) => (ms / 1000).toStringAsFixed(1);

class _StepRow extends StatelessWidget {
  const _StepRow({
    required this.step,
    required this.palette,
    required this.live,
    required this.heldWord,
    this.held = false,
    this.approved = false,
    this.plain = false,
    this.detailed = false,
  });

  final TurnStep step;
  final AuraPalette palette;
  final bool live;
  final bool detailed;
  final bool held;
  final bool approved;
  final bool plain;

  /// What a held step says: waiting, approved, or not done.
  final String heldWord;

  /// The status in words. A step stored as running in a finished turn never got its final status,
  /// so it reads "Not finished", never "Running" (G-14d).
  String _statusWord(BuildContext context) {
    final l10n = context.l10n;
    return switch (step.status) {
      'running' => live ? l10n.chatStepStatusRunning : l10n.chatStepStatusNotFinished,
      'succeeded' || 'done' => l10n.chatStepStatusDone,
      'degraded' => l10n.chatStepStatusPartly,
      'failed' => l10n.chatStepStatusFailed,
      'skipped' => l10n.chatStepStatusSkipped,
      'blocked' => StepLogPanel._isHeld(step) ? heldWord : l10n.chatStepStatusBlocked,
      _ => l10n.chatStepStatusWaiting,
    };
  }

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(
          width: 16,
          height: 16,
          child: _statusIcon(),
        ),
        const SizedBox(width: AuraSpacing.sm),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                step.label ?? step.kind ?? context.l10n.chatStepFallback,
                style: TextStyle(fontSize: 13, color: palette.textPrimary),
              ),
              if (detailed)
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Text(
                    [
                      _statusWord(context),
                      if (step.kind != null && step.kind!.isNotEmpty && step.label != null) step.kind!,
                      if (step.elapsedMs != null) context.l10n.chatStepElapsed(_seconds(step.elapsedMs!)),
                    ].join(' · '),
                    key: Key('step-detail-${step.stepId ?? step.kind ?? ''}'),
                    style: TextStyle(fontSize: 12, color: palette.textSecondary),
                  ),
                ),
              if (plain && !detailed && stepProblemText(context.l10n, step) != null)
                _PlainProblem(
                  key: Key('step-problem-${step.stepId ?? ''}'),
                  text: stepProblemText(context.l10n, step)!,
                  detail: step.detail ?? '',
                  palette: palette,
                )
              else if (plain && step.status == 'blocked' && !held && (step.detail ?? '').contains('upstream_failed'))
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Text(
                    context.l10n.codeStepNotStarted,
                    style: TextStyle(fontSize: 12, color: palette.textSecondary),
                  ),
                )
              else if ((step.status == 'failed' || step.status == 'blocked' || step.status == 'degraded' || detailed) &&
                  step.detail != null &&
                  step.detail!.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Text(
                    // BLOCKED means a dependency failed, not that this step itself errored
                    // (Plan.mark_blocked_steps/StepStatus.BLOCKED, aura_core/domain/planning.py)
                    // -- worded and coloured distinctly so it never reads as "this step failed".
                    StepLogPanel._isHeld(step)
                        ? heldWord
                        : step.status == 'blocked'
                            ? context.l10n.chatStepBlocked(stepDetailText(context.l10n, step.detail!))
                            : stepDetailText(context.l10n, step.detail!),
                    style: TextStyle(
                      fontSize: 12,
                      color: switch (step.status) {
                        'blocked' when held && approved && plain => palette.textSecondary,
                        'blocked' || 'degraded' => palette.warning,
                        'failed' when step.kind == 'agent' => palette.warning,
                        'failed' => palette.danger,
                        _ => palette.textSecondary,
                      },
                    ),
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _statusIcon() {
    switch (step.status) {
      case 'running' when live:
        return CircularProgressIndicator(strokeWidth: 2, color: palette.brand);
      // The skill step (ADR-076): a skill was picked for this request, or one was found online.
      case 'succeeded' when step.kind == 'skill':
        return Icon(Icons.auto_awesome, size: 16, color: palette.success);
      // Routing (ADR-079): the agent picked to answer, and each helper that answered its part.
      case 'succeeded' when step.kind == 'route':
        return Icon(Icons.alt_route, size: 16, color: palette.success);
      case 'succeeded' when step.kind == 'agent':
        return Icon(Icons.group_outlined, size: 16, color: palette.success);
      // A helper that ran out of time or failed: the lead answers without it, so not an error.
      case 'failed' when step.kind == 'agent':
        return Icon(Icons.warning_amber_rounded, size: 16, color: palette.warning);
      // `done` is what the vision step sends on success (ADR-031); plan steps send `succeeded`.
      case 'succeeded':
      case 'done':
        return Icon(Icons.check_circle, size: 16, color: palette.success);
      // The vision step when only OCR could read the image (the vision model was asleep).
      case 'degraded':
        return Icon(Icons.warning_amber_rounded, size: 16, color: palette.warning);
      case 'failed':
        return Icon(Icons.error, size: 16, color: palette.danger);
      case 'skipped':
        return Icon(Icons.arrow_forward, size: 16, color: palette.textSecondary);
      case 'blocked' when held && approved && plain:
        return Icon(Icons.check_circle, size: 16, color: palette.success);
      case 'blocked' when plain && !held && (step.detail ?? '').contains('upstream_failed'):
        return Icon(Icons.circle_outlined, size: 16, color: palette.textSecondary);
      case 'blocked' when StepLogPanel._isHeld(step):
        return Icon(Icons.pending_actions_outlined, size: 16, color: palette.warning);
      case 'blocked':
        return Icon(Icons.block, size: 16, color: palette.warning);
      default:
        return Icon(Icons.circle_outlined, size: 16, color: palette.textSecondary);
    }
  }
}

/// One plain sentence, and the tool's own words once they are asked for.
class _PlainProblem extends StatefulWidget {
  const _PlainProblem({super.key, required this.text, required this.detail, required this.palette});

  final String text;
  final String detail;
  final AuraPalette palette;

  @override
  State<_PlainProblem> createState() => _PlainProblemState();
}

class _PlainProblemState extends State<_PlainProblem> {
  bool _open = false;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = widget.palette;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.only(top: 2),
          child: Text(widget.text, style: TextStyle(fontSize: 12, color: palette.danger)),
        ),
        if (widget.detail.isNotEmpty) ...[
          InkWell(
            key: const Key('step-problem-details'),
            onTap: () => setState(() => _open = !_open),
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
              child: Text(
                _open ? l10n.codeStepHideDetails : l10n.codeStepDetails,
                style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: palette.brandOnSurfaceText),
              ),
            ),
          ),
          if (_open)
            // A tool's words and file names read left to right whatever the app language.
            Directionality(
              textDirection: TextDirection.ltr,
              child: SelectableText(
                widget.detail,
                key: const Key('step-problem-output'),
                style: AuraTypography.code(palette, fontSize: 12).copyWith(color: palette.textSecondary),
              ),
            ),
        ],
      ],
    );
  }
}
