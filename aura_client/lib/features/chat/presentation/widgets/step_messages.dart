import 'dart:async';

import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../../data/turn_meta.dart';
import '../../data/web_look.dart';
import 'ansi_output.dart';
import 'sandbox_diff_view.dart';
import 'step_log_panel.dart';
import 'web_look_views.dart';

/// A reply's steps, above the answer: what is being done now and what is done. All steps sit in
/// one card, one line each, joined by a thin line down their icons; the running step counts its
/// seconds. A command shows the command it runs (never its output) and a file step shows the file,
/// its line counts and, once done, the first lines it changed.
///
/// Once the reply has finished, the steps fold into one line ("Worked through 5 steps in 9 s") that
/// opens them again. A step that failed, was blocked or only partly worked stays in view in its
/// own card ("1 step needs a look"): a short view never hides trouble.
///
/// The folded line counts the work only: picking the agent and the skill, and thinking and writing,
/// are shown when opened but are not counted. A reply with no other step has no line, and one that
/// only looked in the person's documents says so ("Searched your documents · 6 s"), if the answer
/// used them. Its time is the whole wait, not the sum of the steps (2026-12-24). While the plan
/// waits for the person's OK, the line says how many steps were planned ("Planned 5 steps · waiting
/// for your OK") rather than how few ran before it stopped.
///
/// A reply that only looked at the web says what came of it ("Searched the web and read 2 pages ·
/// 11 s"), and its opened steps name each page. A page that did not open is no trouble card: the line
/// under the sources, or the one notice above the answer, says it ([web], 2027-01-02).
class StepMessages extends StatefulWidget {
  const StepMessages({
    super.key,
    required this.steps,
    this.live = false,
    this.plannedSteps = 0,
    this.awaitingApproval = false,
    this.approved = false,
    this.outputScope,
    this.elapsedMs,
    this.usedDocuments = false,
    this.web,
  });

  final List<TurnStep> steps;

  /// How long the person waited for the whole reply (`TurnMeta.elapsedMs`). Null for a reply saved
  /// before the server sent it: the steps' own times are added up instead.
  final double? elapsedMs;

  /// Whether the answer shows a source it used.
  final bool usedDocuments;

  /// What the turn searched and opened on the web; null when it did not, or for an older reply.
  final WebLook? web;

  /// The reply these steps belong to (its message id), where a running command's output is read
  /// from while it runs (`LiveCommandOutputs`). Null: no live output is shown.
  final String? outputScope;

  /// Whether the reply is still streaming. Only then can a step be running.
  final bool live;

  /// How many steps the turn's plan has (`TurnMeta.plan`); 0 when it sent none.
  final int plannedSteps;

  /// Whether the turn's held calls wait for the person's OK right now.
  final bool awaitingApproval;

  /// Whether the person approved this turn's held calls and the work carried on in the next reply.
  final bool approved;

  /// A step whose tool call was held for the person's OK. It did not fail: it waits, so it is shown
  /// as a plain line ("Waiting for your OK"), never as trouble with the server's hold message.
  /// The last check is for replies saved before the frame said `awaiting_approval`.
  static bool isHeld(TurnStep s) =>
      s.outcome == 'awaiting_approval' ||
      s.errorKind == 'confirmation_required' ||
      (s.status == 'blocked' && (s.detail ?? '').contains("requires the user's explicit confirmation"));

  /// Frames that say how the turn was set up, not work it did.
  static const setupKinds = {'route', 'skill'};

  /// Kinds of plan step in which AURA only thinks or writes (`StepKind`, `domain/planning.py`).
  static const quietKinds = {'recall', 'generate', 'reflect', 'verify', 'respond'};

  static bool _isWork(TurnStep s) =>
      s.tool != null || !(setupKinds.contains(s.kind) || quietKinds.contains(s.kind));

  /// How many [steps] were work, leaving out the setup, thinking and writing.
  static int workCount(List<TurnStep> steps) => steps.where(_isWork).length;

  /// Whether the only work was looking in the person's documents and the library.
  static bool onlySearched(List<TurnStep> steps) {
    final work = steps.where(_isWork);
    return work.isNotEmpty && work.every((s) => s.tool == null && s.kind == 'retrieve');
  }

  static const _webTools = {'web_search', 'fetch_url', 'research_topic'};

  /// Whether all the work was looking: at the web, and perhaps in the person's documents.
  static bool onlyLookedAtWeb(List<TurnStep> steps) {
    final work = steps.where(_isWork);
    return work.any((s) => _webTools.contains(s.tool)) &&
        work.every((s) => s.tool == null ? s.kind == 'retrieve' : _webTools.contains(s.tool));
  }

  @override
  State<StepMessages> createState() => _StepMessagesState();
}

class _StepMessagesState extends State<StepMessages> {
  bool _expanded = false;

  bool _isTrouble(TurnStep s) =>
      !StepMessages.isHeld(s) &&
      !(widget.web != null && s.tool == 'fetch_url') &&
      (s.status == 'failed' || s.status == 'blocked' || s.status == 'degraded');

  @override
  Widget build(BuildContext context) {
    final steps = StepLogPanel.dedupe(widget.steps);
    if (steps.isEmpty) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final fold = !widget.live && !_expanded;
    final trouble = fold ? steps.where(_isTrouble).toList() : const <TurnStep>[];
    final held = fold ? steps.where(StepMessages.isHeld).toList() : const <TurnStep>[];
    final waited = stepSeconds(widget.elapsedMs ?? steps.fold<double>(0, (t, s) => t + (s.elapsedMs ?? 0)));
    final work = StepMessages.workCount(steps);
    final onlySearched = StepMessages.onlySearched(steps);
    final web = widget.web;
    final foldText = widget.awaitingApproval && widget.plannedSteps > 0
        ? l10n.chatStepsPlannedWaiting(widget.plannedSteps)
        : web != null && StepMessages.onlyLookedAtWeb(steps)
            ? _webLine(l10n, web, waited)
        : work == 0 || (onlySearched && !widget.usedDocuments)
            ? null
            : onlySearched
                ? l10n.chatStepsSearchedDocuments(waited)
                : l10n.chatStepsWorkedThrough(work, waited);
    if (fold && foldText == null && trouble.isEmpty && held.isEmpty) return const SizedBox.shrink();

    return Column(
      key: const Key('step-messages'),
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        if (fold && foldText != null)
          InkWell(
            key: const Key('step-messages-fold'),
            borderRadius: BorderRadius.circular(AuraRadius.sm),
            onTap: () => setState(() => _expanded = true),
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(
                    widget.awaitingApproval ? Icons.pending_actions_outlined : Icons.check_circle_outline,
                    size: 16,
                    color: palette.textSecondary,
                  ),
                  const SizedBox(width: AuraSpacing.sm),
                  Flexible(
                    child: Text(
                      foldText,
                      style: TextStyle(fontSize: 13, color: palette.textSecondary),
                    ),
                  ),
                  Icon(Icons.expand_more, size: 16, color: palette.textSecondary),
                ],
              ),
            ),
          ),
        if (trouble.isNotEmpty) ...[
          const SizedBox(height: AuraSpacing.xs),
          _StepCard(
            key: const Key('step-messages-trouble'),
            trouble: true,
            header: Row(
              children: [
                Icon(Icons.warning_amber_rounded, size: 16, color: palette.warning),
                const SizedBox(width: AuraSpacing.sm),
                Expanded(
                  child: Text(
                    l10n.chatStepsNeedLook(trouble.length),
                    style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: palette.textPrimary),
                  ),
                ),
              ],
            ),
            steps: trouble,
            live: false,
            approved: widget.approved,
          ),
        ],
        // A held step stays in view as a plain line, so the reply shows what waits for the OK.
        if (held.isNotEmpty) ...[
          const SizedBox(height: AuraSpacing.xs),
          _StepCard(key: const Key('step-messages-held'), steps: held, live: false, approved: widget.approved),
        ],
        if (!fold)
          _StepCard(
            key: const Key('step-messages-card'),
            steps: steps,
            live: widget.live,
            approved: widget.approved,
            outputScope: widget.outputScope,
            pages: widget.live ? const [] : web?.pages ?? const [],
          ),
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

  static String _webLine(AppLocalizations l10n, WebLook web, String waited) {
    if (web.searches == 0) {
      return web.opened > 0 ? l10n.chatWebReadPages(web.opened, waited) : l10n.chatWebNoPage(waited);
    }
    if (web.opened > 0) return l10n.chatWebSearchedAndRead(web.opened, waited);
    return web.pages.isEmpty ? l10n.chatWebSearched(waited) : l10n.chatWebSearchedNoPage(waited);
  }
}

/// One card of steps, one line each, joined by a thin line down their icons.
class _StepCard extends StatelessWidget {
  const _StepCard({
    super.key,
    required this.steps,
    required this.live,
    this.header,
    this.trouble = false,
    this.approved = false,
    this.outputScope,
    this.pages = const [],
  });

  final List<TurnStep> steps;

  /// The web pages the turn tried, shown in place of its page reading steps.
  final List<WebPageRead> pages;
  final bool live;
  final Widget? header;
  final bool trouble;
  final bool approved;
  final String? outputScope;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final steps = pages.isEmpty ? this.steps : this.steps.where((s) => s.tool != 'fetch_url').toList();
    // After the last step that looked at the web; first, when the person gave the addresses.
    final pagesAfter = steps.lastIndexWhere((s) => StepMessages._webTools.contains(s.tool));
    final pageRows = [for (final page in pages) WebPageRow(page: page)];
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm),
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        borderRadius: BorderRadius.circular(AuraRadius.md),
        border: Border.all(color: trouble ? palette.warning.withValues(alpha: 0.5) : palette.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (header != null) ...[header!, const SizedBox(height: AuraSpacing.xs)],
          if (pagesAfter < 0) ...pageRows,
          for (var i = 0; i < steps.length; i++) ...[
            StepMessage(
              key: Key('step-message-${steps[i].stepId ?? i}'),
              step: steps[i],
              live: live,
              inList: true,
              connectBelow: i < steps.length - 1,
              approved: approved,
              outputScope: outputScope,
            ),
            if (i == pagesAfter) ...pageRows,
          ],
        ],
      ),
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

/// One step: a spinner and a running count of seconds while it runs, a tick and its time when
/// done, red when it failed. Its title says what kind of work it is in plain words.
///
/// On its own it is a small card. In a list of steps ([inList]) it is one line of that list's card,
/// and [connectBelow] draws the thin line from its icon down to the next step's.
class StepMessage extends StatelessWidget {
  const StepMessage({
    super.key,
    required this.step,
    this.live = false,
    this.inList = false,
    this.connectBelow = false,
    this.approved = false,
    this.outputScope,
  });

  final TurnStep step;

  /// Where this step's live output is read from while it runs (see [StepMessages.outputScope]).
  final String? outputScope;

  /// For a held step: whether the person has since approved it (the work went on in the next reply).
  final bool approved;
  final bool live;
  final bool inList;
  final bool connectBelow;

  bool get _running => step.status == 'running';
  bool get _done => step.status == 'succeeded' || step.status == 'done';
  bool get _failed => step.status == 'failed';

  /// A page that would not open while AURA is still working: it goes on to another one, so this is not
  /// shown as an error.
  bool get _passing => live && _failed && step.tool == 'fetch_url';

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
      'start_background_command' => pick(
          running: l10n.chatStepStartingBackground,
          done: l10n.chatStepStartedBackground,
          failed: l10n.chatStepBackgroundFailed,
        ),
      'read_background_output' => pick(
          running: l10n.chatStepReadingBackground,
          done: l10n.chatStepReadBackground,
        ),
      'list_background_commands' => pick(
          running: l10n.chatStepListingBackground,
          done: l10n.chatStepListedBackground,
        ),
      'stop_background_command' => pick(
          running: l10n.chatStepStoppingBackground,
          done: l10n.chatStepStoppedBackground,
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
    // A background command shows the command it started, like a command run in the foreground.
    final command = const {'run_command', 'start_background_command'}.contains(step.tool) ? step.command : null;
    final path = isFileTool ? step.path : null;
    final detail = step.detail;
    final held = StepMessages.isHeld(step);
    final showDetail = !held &&
        (step.status == 'failed' || step.status == 'blocked' || step.status == 'degraded') &&
        detail != null &&
        detail.isNotEmpty;
    final diff = step.diff;
    final preview = _done && isFileTool && diff != null ? previewDiff(diff) : null;

    final content = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                title(context),
                style: TextStyle(fontSize: 13, color: _failed && !_passing ? palette.danger : palette.textPrimary),
              ),
            ),
            if (_done && step.elapsedMs != null)
              Text(
                l10n.chatStepElapsed(stepSeconds(step.elapsedMs!)),
                style: TextStyle(fontSize: 12, color: palette.textSecondary),
              )
            else if (_running && live)
              _LiveSeconds(style: TextStyle(fontSize: 12, color: palette.brandOnSurfaceText)),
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
        // What the command prints while it runs (ADR-085), under its line; once the step ends its
        // result shows as before.
        if (_running && live && outputScope != null)
          LiveStepOutput(
            key: Key('step-message-live-output-${step.stepId}'),
            scope: outputScope!,
            stepId: step.stepId,
          ),
        if (path != null && path.trim().isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Directionality(
              textDirection: TextDirection.ltr,
              child: Wrap(
                spacing: AuraSpacing.sm,
                children: [
                  Text(path, key: const Key('step-message-path'), style: code.copyWith(color: palette.textSecondary)),
                  if ((step.added ?? 0) > 0)
                    Text(addedCount(step.added!), style: code.copyWith(color: palette.success)),
                  if ((step.removed ?? 0) > 0)
                    Text(removedCount(step.removed!), style: code.copyWith(color: palette.danger)),
                ],
              ),
            ),
          ),
        if (held)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Text(
              approved ? l10n.chatStepApprovedBelow : l10n.chatStepWaitingForOk,
              key: const Key('step-message-held'),
              style: TextStyle(fontSize: 12, color: palette.textSecondary),
            ),
          ),
        if (showDetail)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Text(
              step.status == 'blocked'
                  ? l10n.chatStepBlocked(stepDetailText(l10n, detail))
                  : stepDetailText(l10n, detail),
              style: TextStyle(
                fontSize: 12,
                color: _passing
                    ? palette.textSecondary
                    : step.status == 'failed'
                        ? palette.danger
                        : palette.warning,
              ),
            ),
          ),
        // The first lines the step changed, so the change can be read without opening it.
        if (preview != null)
          Container(
            key: const Key('step-message-diff-preview'),
            margin: const EdgeInsets.only(top: AuraSpacing.xs),
            width: double.infinity,
            clipBehavior: Clip.antiAlias,
            decoration: BoxDecoration(
              color: palette.background,
              borderRadius: BorderRadius.circular(AuraRadius.sm),
              border: Border.all(color: palette.border),
            ),
            child: SandboxDiffView(diffText: preview, lineNumbers: true, hunkHeaders: false),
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
    );

    if (inList) {
      // The connector is drawn behind the line, from under the icon to the line's bottom edge,
      // so it reaches the next step's icon whatever the line's height.
      return Stack(
        children: [
          if (connectBelow)
            PositionedDirectional(
              start: 7.5,
              top: 22,
              bottom: 0,
              child: Container(key: const Key('step-connector'), width: 1, color: palette.border),
            ),
          Padding(
            padding: EdgeInsets.only(bottom: connectBelow ? AuraSpacing.sm : 0),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: SizedBox(width: 16, height: 16, child: _icon(palette)),
                ),
                const SizedBox(width: AuraSpacing.sm),
                Expanded(child: content),
              ],
            ),
          ),
        ],
      );
    }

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
          Expanded(child: content),
        ],
      ),
    );
  }

  Widget _icon(AuraPalette palette) {
    if (StepMessages.isHeld(step)) {
      return approved
          ? Icon(Icons.check_circle, size: 16, color: palette.success)
          : Icon(Icons.pending_actions_outlined, size: 16, color: palette.brandOnSurfaceText);
    }
    return switch (step.status) {
      'running' when live => CircularProgressIndicator(strokeWidth: 2, color: palette.brand),
      'succeeded' || 'done' => Icon(Icons.check_circle, size: 16, color: palette.success),
      'degraded' => Icon(Icons.warning_amber_rounded, size: 16, color: palette.warning),
      'failed' when _passing => Icon(Icons.remove_circle_outline, size: 16, color: palette.textSecondary),
      'failed' => Icon(Icons.error, size: 16, color: palette.danger),
      'blocked' => Icon(Icons.block, size: 16, color: palette.warning),
      'skipped' => Icon(Icons.arrow_forward, size: 16, color: palette.textSecondary),
      _ => Icon(Icons.circle_outlined, size: 16, color: palette.textSecondary),
    };
  }
}

/// The start of a unified [diff], for a step's inline preview: from its first hunk, at most
/// [maxChanged] added or removed lines and [maxRows] lines in all. Null when it has no change.
String? previewDiff(String diff, {int maxChanged = 4, int maxRows = 6}) {
  final out = <String>[];
  var changed = 0;
  var rows = 0;
  var inHunk = !diff.contains('\n@@') && !diff.startsWith('@@');
  for (final line in diff.split('\n')) {
    if (line.startsWith('@@')) {
      if (changed > 0) break;
      inHunk = true;
      out
        ..clear()
        ..add(line);
      rows = 0;
      continue;
    }
    if (!inHunk || line.isEmpty) continue;
    if (line.startsWith('diff --git') || line.startsWith('index ') || line.startsWith('--- ') || line.startsWith('+++ ')) {
      continue;
    }
    final isChange = line.startsWith('+') || line.startsWith('-');
    // Context before the first change is cut down to one line, so the change itself shows.
    if (!isChange && changed == 0 && rows >= 1) {
      out.removeAt(out.length - 1);
      rows--;
      _shiftHunk(out);
    }
    out.add(line);
    rows++;
    if (isChange) changed++;
    if (changed >= maxChanged || rows >= maxRows) break;
  }
  return changed == 0 ? null : '${out.join('\n')}\n';
}

/// Moves the hunk header in [out] down by one line on both sides, after a context line before it
/// was dropped, so the preview's line numbers stay right.
void _shiftHunk(List<String> out) {
  if (out.isEmpty || !out.first.startsWith('@@')) return;
  final m = RegExp(r'^@@ -(\d+)(,\d+)? \+(\d+)(,\d+)? @@(.*)$').firstMatch(out.first);
  if (m == null) return;
  final oldNo = int.parse(m.group(1)!) + 1;
  final newNo = int.parse(m.group(3)!) + 1;
  out[0] = '@@ -$oldNo +$newNo @@';
}

/// The seconds a running step has taken so far, counted from when it first showed.
class _LiveSeconds extends StatefulWidget {
  const _LiveSeconds({required this.style});

  final TextStyle style;

  @override
  State<_LiveSeconds> createState() => _LiveSecondsState();
}

class _LiveSecondsState extends State<_LiveSeconds> {
  var _seconds = 0;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() => _seconds++);
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Text(
      context.l10n.chatStepElapsed(_seconds.toString()),
      key: const Key('step-message-live-seconds'),
      style: widget.style,
    );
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
