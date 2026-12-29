// A coding task that AURA divided between agents (ADR-090), on one card in the reply: each part, the
// model that does it, what it is doing or how it ended, and how much of the task's limit is used. A tap
// opens the part: why that model, which files it may change, what it did, and Stop for that part alone.
import 'dart:async';

import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/l10n/l10n.dart';

/// How one part stands, for its row and its sheet.
enum AgentPartState { waiting, running, done, failed, stopped, unfinished }

/// The steps of [steps] that another agent does.
List<TurnStep> agentPartsOf(List<TurnStep> steps) => [for (final s in steps) if (s.part != null) s];

AgentPartState agentPartStateOf(TurnStep step, {required bool live}) => switch (step.status) {
      'succeeded' || 'done' => AgentPartState.done,
      'failed' when step.errorKind == 'part_stopped' => AgentPartState.stopped,
      'failed' || 'blocked' => AgentPartState.failed,
      'running' when live => AgentPartState.running,
      _ => AgentPartState.unfinished,
    };

String _title(TurnStep step) => step.label?.trim().isNotEmpty == true ? step.label!.trim() : step.part!.job;

class AgentsCard extends StatefulWidget {
  const AgentsCard({super.key, required this.steps, this.live = false, this.onStopPart});

  /// The turn's steps; the ones without a part are left to the steps panel.
  final List<TurnStep> steps;

  /// The turn is still running.
  final bool live;

  /// Stops one part by its step's id; null where the turn cannot be reached.
  final Future<void> Function(String stepId)? onStopPart;

  @override
  State<AgentsCard> createState() => _AgentsCardState();
}

class _AgentsCardState extends State<AgentsCard> {
  /// What an open sheet shows: it lives in another route, so it is told rather than rebuilt.
  late final ValueNotifier<AgentsCard> _now = ValueNotifier(widget);

  @override
  void didUpdateWidget(AgentsCard old) {
    super.didUpdateWidget(old);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _now.value = widget;
    });
  }

  @override
  void dispose() {
    _now.dispose();
    super.dispose();
  }

  void _open(String stepId) => unawaited(showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        backgroundColor: Colors.transparent,
        builder: (_) => ValueListenableBuilder<AgentsCard>(
          valueListenable: _now,
          builder: (_, card, _) {
            final step = agentPartsOf(card.steps).where((s) => s.stepId == stepId).firstOrNull;
            return step == null
                ? const SizedBox.shrink()
                : AgentPartSheet(step: step, live: card.live, onStop: card.onStopPart);
          },
        ),
      ));

  @override
  Widget build(BuildContext context) {
    final parts = agentPartsOf(widget.steps);
    if (parts.isEmpty) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final started = {for (final p in parts) p.stepId};
    // Every frame repeats what still waits; one that has a step of its own by now has started.
    final waiting = {
      for (final p in parts)
        for (final w in p.part!.waiting)
          if (!started.contains(w.stepId)) w.stepId: w.title,
    };
    final states = [for (final p in parts) agentPartStateOf(p, live: widget.live)];
    final running = states.where((s) => s == AgentPartState.running).length;
    final done = states.where((s) => s == AgentPartState.done).length;
    final total = parts.length + waiting.length;
    final used = parts.fold(0, (most, p) => p.part!.limitPercent > most ? p.part!.limitPercent : most);
    final secondary = TextStyle(fontSize: 12, color: palette.textSecondary);

    return Container(
      key: const Key('agents-card'),
      width: double.infinity,
      margin: const EdgeInsets.only(top: AuraSpacing.sm),
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm),
      decoration: BoxDecoration(
        color: palette.surface,
        borderRadius: BorderRadius.circular(AuraRadius.md),
        border: Border.all(color: palette.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Padding(
            padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
            child: Row(
              children: [
                Icon(Icons.account_tree_outlined, size: 16, color: palette.textSecondary),
                const SizedBox(width: AuraSpacing.sm),
                Expanded(
                  child: Text(
                    widget.live && running > 0
                        ? l10n.codeAgentsRunning(running, total)
                        : l10n.codeAgentsDone(done, total),
                    key: const Key('agents-heading'),
                    style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: palette.textPrimary),
                  ),
                ),
              ],
            ),
          ),
          for (final (i, step) in parts.indexed)
            _PartRow(
              key: Key('agent-part-${step.stepId}'),
              state: states[i],
              title: _title(step),
              model: step.part!.model,
              detail: _detail(l10n, step, states[i]),
              onTap: step.stepId == null ? null : () => _open(step.stepId!),
            ),
          for (final MapEntry(key: id, value: title) in waiting.entries)
            _PartRow(
              key: Key('agent-part-$id'),
              state: widget.live ? AgentPartState.waiting : AgentPartState.unfinished,
              title: title,
              model: '',
              detail: widget.live ? l10n.codeAgentWaiting : l10n.codeAgentNotStarted,
            ),
          if (used > 0) ...[
            const SizedBox(height: AuraSpacing.xs),
            ClipRRect(
              borderRadius: BorderRadius.circular(AuraRadius.sm),
              child: LinearProgressIndicator(
                value: used / 100,
                minHeight: 4,
                backgroundColor: palette.surfaceVariant,
                color: used >= 80 ? palette.warning : palette.brand,
              ),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
              child: Text(l10n.codeAgentsLimitUsed(used), key: const Key('agents-limit'), style: secondary),
            ),
          ],
        ],
      ),
    );
  }

  String _detail(AppLocalizations l10n, TurnStep step, AgentPartState state) => switch (state) {
        AgentPartState.running => step.part!.activity.isNotEmpty ? step.part!.activity : l10n.codeWorking,
        AgentPartState.done => step.changes.isEmpty
            ? l10n.codeAgentReported
            : l10n.chatFilesChangedCount(step.changes.length),
        AgentPartState.failed => step.part!.tries > 1 ? l10n.codeAgentFailedTwice : l10n.codeAgentFailed,
        AgentPartState.stopped => l10n.codeAgentStopped,
        AgentPartState.waiting => l10n.codeAgentWaiting,
        AgentPartState.unfinished => l10n.chatStepStatusNotFinished,
      };
}

class _StateIcon extends StatelessWidget {
  const _StateIcon(this.state);

  final AgentPartState state;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return SizedBox(
      width: 16,
      height: 16,
      child: switch (state) {
        AgentPartState.running => CircularProgressIndicator(strokeWidth: 2, color: palette.brand),
        AgentPartState.done => Icon(Icons.check_circle_outline, size: 16, color: palette.success),
        AgentPartState.failed => Icon(Icons.error_outline, size: 16, color: palette.danger),
        AgentPartState.stopped => Icon(Icons.stop_circle_outlined, size: 16, color: palette.warning),
        AgentPartState.waiting => Icon(Icons.schedule, size: 16, color: palette.textSecondary),
        AgentPartState.unfinished => Icon(Icons.remove_circle_outline, size: 16, color: palette.textSecondary),
      },
    );
  }
}

class _PartRow extends StatelessWidget {
  const _PartRow({
    super.key,
    required this.state,
    required this.title,
    required this.model,
    required this.detail,
    this.onTap,
  });

  final AgentPartState state;
  final String title;
  final String model;
  final String detail;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final secondary = TextStyle(fontSize: 12, color: palette.textSecondary);
    return Semantics(
      button: onTap != null,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(AuraRadius.sm),
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 48),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
            child: Row(
              children: [
                _StateIcon(state),
                const SizedBox(width: AuraSpacing.sm),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        title,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        textDirection: directionOfText(title),
                        style: TextStyle(fontSize: 13, color: palette.textPrimary),
                      ),
                      if (model.isNotEmpty) Text(model, style: secondary),
                      Text(
                        detail,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        textDirection: directionOfText(detail),
                        style: secondary.copyWith(
                            color: state == AgentPartState.failed ? palette.danger : palette.textSecondary),
                      ),
                    ],
                  ),
                ),
                if (onTap != null) Icon(Icons.chevron_right, size: 18, color: palette.textSecondary),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// One part, opened from its row.
class AgentPartSheet extends StatefulWidget {
  const AgentPartSheet({super.key, required this.step, required this.live, this.onStop});

  final TurnStep step;
  final bool live;
  final Future<void> Function(String stepId)? onStop;

  @override
  State<AgentPartSheet> createState() => _AgentPartSheetState();
}

class _AgentPartSheetState extends State<AgentPartSheet> {
  bool _stopping = false;
  bool _failed = false;

  Future<void> _stop() async {
    setState(() {
      _stopping = true;
      _failed = false;
    });
    try {
      await widget.onStop!(widget.step.stepId!);
    } catch (_) {
      if (mounted) {
        setState(() {
          _stopping = false;
          _failed = true;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final step = widget.step;
    final part = step.part!;
    final state = agentPartStateOf(step, live: widget.live);
    final code = AuraTypography.code(palette, fontSize: 12);

    Widget field(String label, Widget child) => Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.md),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(label, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: palette.textSecondary)),
              const SizedBox(height: 2),
              child,
            ],
          ),
        );
    Widget body(String text) => Text(
          text,
          textDirection: directionOfText(text),
          style: TextStyle(fontSize: 13, color: palette.textPrimary),
        );
    final difficulty = switch (part.difficulty) {
      'simple' => l10n.codeAgentSimple,
      'reading' => l10n.codeAgentReading,
      'medium' => l10n.codeAgentMedium,
      'hard' => l10n.codeAgentHard,
      _ => '',
    };

    return SafeArea(
      child: Container(
        key: const Key('agent-part-sheet'),
        width: double.infinity,
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.85),
        decoration: BoxDecoration(
          color: palette.surface,
          borderRadius: const BorderRadius.vertical(top: Radius.circular(AuraRadius.xl)),
        ),
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(AuraSpacing.lg),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                _title(step),
                textDirection: directionOfText(_title(step)),
                style: Theme.of(context).textTheme.titleMedium?.copyWith(color: palette.textPrimary),
              ),
              if (part.model.isNotEmpty) field(l10n.codeAgentModel, body(part.model)),
              if (difficulty.isNotEmpty || part.why.isNotEmpty)
                field(l10n.codeAgentWhy, body([difficulty, part.why].where((t) => t.isNotEmpty).join(': '))),
              field(
                l10n.codeAgentMayChange,
                part.files.isEmpty
                    ? body(l10n.codeAgentReadsOnly)
                    : Directionality(
                        textDirection: TextDirection.ltr,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [for (final f in part.files) Text(f, style: code)],
                        ),
                      ),
              ),
              if (part.job.isNotEmpty) field(l10n.codeAgentAskedTo, body(part.job)),
              if (part.did.isNotEmpty || part.activity.isNotEmpty)
                field(
                  part.stepsTotal > 0
                      ? l10n.chatStepsDoneCount(part.stepsDone, part.stepsTotal)
                      : l10n.codeAgentWork,
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      for (final (icon, text) in [
                        for (final d in part.did) (AgentPartState.done, d),
                        if (state == AgentPartState.running && part.activity.isNotEmpty)
                          (AgentPartState.running, part.activity),
                      ])
                        Padding(
                          padding: const EdgeInsets.symmetric(vertical: 3),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              _StateIcon(icon),
                              const SizedBox(width: AuraSpacing.sm),
                              Expanded(child: body(text)),
                            ],
                          ),
                        ),
                    ],
                  ),
                ),
              // A stop needs no reason: the person gave it.
              if (state == AgentPartState.failed && (step.detail?.isNotEmpty ?? false))
                field(l10n.codeAgentEnded, body(step.detail!)),
              const SizedBox(height: AuraSpacing.lg),
              if (state == AgentPartState.running && widget.onStop != null && step.stepId != null) ...[
                AuraButton(
                  key: const Key('agent-part-stop'),
                  label: _stopping ? l10n.codeAgentStopping : l10n.codeAgentStop,
                  variant: AuraButtonVariant.secondary,
                  onPressed: _stopping ? null : () => unawaited(_stop()),
                ),
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
                  child: Text(
                    _failed ? l10n.codeAgentStopFailed : l10n.codeAgentStopNote,
                    style: TextStyle(fontSize: 12, color: _failed ? palette.danger : palette.textSecondary),
                  ),
                ),
              ],
              AuraButton(
                key: const Key('agent-part-close'),
                label: l10n.close,
                variant: AuraButtonVariant.ghost,
                onPressed: () => Navigator.of(context).pop(),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
