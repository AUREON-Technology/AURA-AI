import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../../data/turn_meta.dart';
import 'sandbox_diff_view.dart';
import 'step_log_panel.dart';

/// A reply's steps as one small message each, above the answer: what is being done now and what
/// is done. A command shows the command it runs (never its output) and a file step shows the
/// file and its line counts, so the person can follow the work as it happens.
///
/// Once the reply has finished, the finished steps fold into one line ("Worked through 5 steps in
/// 9 s") that opens them again. A step that failed, was blocked or only partly worked always
/// stays in view: a short view never hides trouble.
class StepMessages extends StatefulWidget {
  const StepMessages({super.key, required this.steps, this.live = false});

  final List<TurnStep> steps;

  /// Whether the reply is still streaming. Only then can a step be running.
  final bool live;

  @override
  State<StepMessages> createState() => _StepMessagesState();
}

class _StepMessagesState extends State<StepMessages> {
  bool _expanded = false;

  static bool _isTrouble(TurnStep s) => s.status == 'failed' || s.status == 'blocked' || s.status == 'degraded';

  @override
  Widget build(BuildContext context) {
    final steps = StepLogPanel.dedupe(widget.steps);
    if (steps.isEmpty) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final fold = !widget.live && !_expanded;
    final shown = fold ? steps.where(_isTrouble).toList() : steps;
    final totalMs = steps.fold<double>(0, (t, s) => t + (s.elapsedMs ?? 0));

    return Column(
      key: const Key('step-messages'),
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        if (fold)
          InkWell(
            key: const Key('step-messages-fold'),
            borderRadius: BorderRadius.circular(AuraRadius.sm),
            onTap: () => setState(() => _expanded = true),
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(Icons.check_circle_outline, size: 16, color: palette.textSecondary),
                  const SizedBox(width: AuraSpacing.sm),
                  Flexible(
                    child: Text(
                      l10n.chatStepsWorkedThrough(steps.length, stepSeconds(totalMs)),
                      style: TextStyle(fontSize: 13, color: palette.textSecondary),
                    ),
                  ),
                  Icon(Icons.expand_more, size: 16, color: palette.textSecondary),
                ],
              ),
            ),
          ),
        for (var i = 0; i < shown.length; i++) ...[
          if (i > 0 || fold) const SizedBox(height: AuraSpacing.xs),
          StepMessage(key: Key('step-message-${shown[i].stepId ?? i}'), step: shown[i], live: widget.live),
        ],
        if (!widget.live && _expanded)
          TextButton.icon(
            key: const Key('step-messages-hide'),
            onPressed: () => setState(() => _expanded = false),
            icon: const Icon(Icons.expand_less, size: 16),
            label: Text(l10n.chatStepsHide),
          ),
      ],
    );
  }
}

/// A command as a shell line, after a "\$" prompt. Not words, so not translated.
String shellLine(String command) => '\$ $command';

/// A file step's line counts, as a diff shows them.
String addedCount(int n) => '+$n';
String removedCount(int n) => '−$n';

/// Milliseconds as the seconds a person reads: one decimal under ten seconds, whole above.
String stepSeconds(double ms) {
  final s = ms / 1000;
  return s < 10 ? s.toStringAsFixed(1) : s.round().toString();
}

/// One step as a small card: a spinner while it runs, a tick and its time when done, red when it
/// failed. Its title says what kind of work it is in plain words.
class StepMessage extends StatelessWidget {
  const StepMessage({super.key, required this.step, this.live = false});

  final TurnStep step;
  final bool live;

  bool get _running => step.status == 'running';
  bool get _done => step.status == 'succeeded' || step.status == 'done';
  bool get _failed => step.status == 'failed';

  /// The title: what the step does, in the tense of where it stands.
  String title(BuildContext context) {
    final l10n = context.l10n;
    final fallback = step.label ?? step.kind ?? l10n.chatStepFallback;
    String pick({required String running, required String done, String? failed}) {
      if (_failed) return failed ?? fallback;
      if (_done) return done;
      if (_running && live) return running;
      return fallback;
    }

    return switch (step.tool) {
      'run_command' => pick(
          running: l10n.chatStepRunningCommand,
          done: l10n.chatStepRanCommand,
          failed: l10n.chatStepCommandFailed,
        ),
      'write_file' || 'write_files' => pick(
          running: l10n.chatStepCreatingFile,
          done: (step.removed ?? 0) > 0 ? l10n.chatStepEditedFile : l10n.chatStepCreatedFile,
          failed: l10n.chatStepFileFailed,
        ),
      'edit_file' => pick(
          running: l10n.chatStepEditingFile,
          done: l10n.chatStepEditedFile,
          failed: l10n.chatStepFileFailed,
        ),
      'web_search' => pick(running: l10n.chatStepSearchingWeb, done: l10n.chatStepSearchedWeb),
      'fetch_url' => pick(
          running: l10n.chatStepReadingPage,
          done: l10n.chatStepReadPage,
          failed: l10n.chatStepReadPageFailed,
        ),
      _ => fallback,
    };
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final code = AuraTypography.code(palette, fontSize: 12);
    final isFileTool = const {'write_file', 'write_files', 'edit_file'}.contains(step.tool);
    final command = step.tool == 'run_command' ? step.command : null;
    final path = isFileTool ? step.path : null;
    final detail = step.detail;
    final showDetail = (step.status == 'failed' || step.status == 'blocked' || step.status == 'degraded') &&
        detail != null &&
        detail.isNotEmpty;
    final diff = step.diff;

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm),
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        borderRadius: BorderRadius.circular(AuraRadius.md),
        border: Border.all(color: _failed ? palette.danger.withValues(alpha: 0.5) : palette.border),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: SizedBox(width: 16, height: 16, child: _icon(palette)),
          ),
          const SizedBox(width: AuraSpacing.sm),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(title(context), style: TextStyle(fontSize: 13, color: palette.textPrimary)),
                    ),
                    if (_done && step.elapsedMs != null)
                      Text(
                        l10n.chatStepElapsed(stepSeconds(step.elapsedMs!)),
                        style: TextStyle(fontSize: 12, color: palette.textSecondary),
                      ),
                  ],
                ),
                // A command and a file path are Latin text: they read left to right in Arabic too.
                if (command != null && command.trim().isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 2),
                    child: Text(
                      shellLine(command),
                      key: const Key('step-message-command'),
                      textDirection: TextDirection.ltr,
                      maxLines: 3,
                      overflow: TextOverflow.ellipsis,
                      style: code.copyWith(color: palette.textSecondary),
                    ),
                  ),
                if (path != null && path.trim().isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 2),
                    child: Directionality(
                      textDirection: TextDirection.ltr,
                      child: Wrap(
                        spacing: AuraSpacing.sm,
                        children: [
                          Text(
                            path,
                            key: const Key('step-message-path'),
                            style: code.copyWith(color: palette.textSecondary),
                          ),
                          if ((step.added ?? 0) > 0)
                            Text(addedCount(step.added!), style: code.copyWith(color: palette.success)),
                          if ((step.removed ?? 0) > 0)
                            Text(removedCount(step.removed!), style: code.copyWith(color: palette.danger)),
                        ],
                      ),
                    ),
                  ),
                if (showDetail)
                  Padding(
                    padding: const EdgeInsets.only(top: 2),
                    child: Text(
                      step.status == 'blocked' ? l10n.chatStepBlocked(detail) : detail,
                      style: TextStyle(
                        fontSize: 12,
                        color: step.status == 'failed' ? palette.danger : palette.warning,
                      ),
                    ),
                  ),
                if (_done && isFileTool && diff != null)
                  Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: TextButton(
                      key: const Key('step-message-open-change'),
                      style: TextButton.styleFrom(
                        padding: EdgeInsets.zero,
                        minimumSize: const Size(0, 32),
                        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      ),
                      onPressed: () => showStepChangeSheet(context, path: path, diff: diff),
                      child: Text(l10n.chatStepOpenChange),
                    ),
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _icon(AuraPalette palette) {
    return switch (step.status) {
      'running' when live => CircularProgressIndicator(strokeWidth: 2, color: palette.brand),
      'succeeded' || 'done' => Icon(Icons.check_circle, size: 16, color: palette.success),
      'degraded' => Icon(Icons.warning_amber_rounded, size: 16, color: palette.warning),
      'failed' => Icon(Icons.error, size: 16, color: palette.danger),
      'blocked' => Icon(Icons.block, size: 16, color: palette.warning),
      'skipped' => Icon(Icons.arrow_forward, size: 16, color: palette.textSecondary),
      _ => Icon(Icons.circle_outlined, size: 16, color: palette.textSecondary),
    };
  }
}

/// The change a file step made, as a diff in a sheet.
Future<void> showStepChangeSheet(BuildContext context, {String? path, required String diff}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (context) {
      final palette = AuraPalette.of(context);
      return SafeArea(
        child: ConstrainedBox(
          constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.85),
          child: SingleChildScrollView(
            key: const Key('step-change-sheet'),
            padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (path != null)
                  Text(
                    path,
                    textDirection: TextDirection.ltr,
                    style: AuraTypography.code(palette, fontSize: 13).copyWith(color: palette.textPrimary),
                  ),
                const SizedBox(height: AuraSpacing.sm),
                SandboxDiffView(diffText: diff, lineNumbers: true),
              ],
            ),
          ),
        ),
      );
    },
  );
}
