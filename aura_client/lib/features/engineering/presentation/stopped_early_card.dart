import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/files_changed_card.dart' show changedFiles;
import 'package:aura_client/l10n/l10n.dart';

/// Under a reply whose turn ended by itself with work left to do (`stopped_early`): how much, why, and,
/// where asking again helps, a way to go on: without a result a safety guard kept back, or from where an
/// answer was cut. A task divided between agents that reached its limit asks: finish it, or keep what
/// is ready.
class StoppedEarlyCard extends StatefulWidget {
  const StoppedEarlyCard({super.key, required this.reason, required this.steps, this.resetsAt, this.onCarryOn});

  /// `allowance`, `withheld`, `limit`, `task_limit`, `unfinished` or `cut`; a word this app does not know reads as
  /// `unfinished`.
  final String reason;
  final List<TurnStep> steps;

  /// When the allowance comes back, for `allowance`; null when the server did not say.
  final DateTime? resetsAt;

  /// Sends the message it is given, which asks the Engineer to go on; null where it cannot be asked now.
  final ValueChanged<String>? onCarryOn;

  @override
  State<StoppedEarlyCard> createState() => _StoppedEarlyCardState();
}

class _StoppedEarlyCardState extends State<StoppedEarlyCard> {
  // A search that found nothing did run (`degraded`): it is no work left to do.
  static const _done = {'succeeded', 'done', 'skipped', 'degraded'};

  /// "Keep what's ready" was chosen: nothing is sent, because nothing runs and the files are there.
  bool _kept = false;

  @override
  Widget build(BuildContext context) {
    final StoppedEarlyCard(:reason, :steps, :resetsAt, :onCarryOn) = widget;
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final left = steps.where((s) => s.status != null && !_done.contains(s.status)).length;
    final failed = steps.where((s) => s.status == 'failed').length;
    // What the person asked for did not happen at all: said first, and asked for again with one press.
    final nothingDone = failed > 0 &&
        !const {'allowance', 'withheld', 'limit', 'task_limit', 'cut'}.contains(reason) &&
        changedFiles(steps).isEmpty;
    final resets = resetsAt == null ? null : TimeOfDay.fromDateTime(resetsAt.toLocal()).format(context);
    final (button, message) = switch (reason) {
      'withheld' => (l10n.codeCarryOnWithout, l10n.codeCarryOnWithoutMessage),
      'cut' => (l10n.codeCarryOn, l10n.codeCarryOnMessage),
      'task_limit' => (l10n.codeFinishTheRest, l10n.codeFinishTheRestMessage),
      _ when nothingDone => (l10n.codeTryAgain, l10n.codeTryAgainMessage),
      _ => (null, null),
    };
    return Container(
      key: const Key('stopped-early-card'),
      width: double.infinity,
      margin: const EdgeInsets.only(top: AuraSpacing.sm),
      padding: const EdgeInsets.all(AuraSpacing.md),
      decoration: BoxDecoration(
        color: palette.surface,
        borderRadius: BorderRadius.circular(AuraRadius.md),
        border: Border.all(color: palette.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              Icon(Icons.pause_circle_outline, size: 16, color: palette.warning),
              const SizedBox(width: AuraSpacing.sm),
              Expanded(
                child: Text(
                  switch (reason) {
                    'allowance' => l10n.codeStoppedEarlyAllowance,
                    'cut' => l10n.codeStoppedEarlyCut,
                    'task_limit' => l10n.codeStoppedEarlyTask,
                    _ when nothingDone => l10n.codeStoppedEarlyNotDone,
                    _ => l10n.codeStoppedEarlySteps(left),
                  },
                  style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: palette.textPrimary),
                ),
              ),
            ],
          ),
          const SizedBox(height: AuraSpacing.xs),
          Text(
            switch (reason) {
              // It can also run out between two steps: then the project was opened.
              'allowance' when steps.any((s) => s.kind != 'skill' && s.kind != 'route') => resets == null
                  ? l10n.codeStoppedEarlyAllowanceMidText
                  : l10n.codeStoppedEarlyAllowanceMid(resets),
              'allowance' => resets == null
                  ? l10n.codeStoppedEarlyAllowanceText
                  : l10n.codeStoppedEarlyAllowanceResets(resets),
              'cut' => left == 0 ? l10n.codeStoppedEarlyCutText : l10n.codeStoppedEarlyCutSteps(left),
              'withheld' => l10n.codeStoppedEarlyWithheld,
              'limit' => l10n.codeStoppedEarlyLimit,
              'task_limit' => _kept ? l10n.codeStoppedEarlyTaskKept : l10n.codeStoppedEarlyTaskText,
              _ when nothingDone => l10n.codeStoppedEarlyNothingChanged(failed),
              _ => l10n.codeStoppedEarlyUnfinished,
            },
            style: TextStyle(fontSize: 13, color: palette.textSecondary),
          ),
          if (button != null && onCarryOn != null && !_kept) ...[
            const SizedBox(height: AuraSpacing.sm),
            Wrap(
              spacing: AuraSpacing.sm,
              runSpacing: AuraSpacing.sm,
              children: [
                IntrinsicWidth(
                  child: AuraButton(
                    key: const Key('stopped-early-carry-on'),
                    label: button,
                    variant: AuraButtonVariant.secondary,
                    onPressed: () => onCarryOn(message!),
                  ),
                ),
                if (reason == 'task_limit')
                  IntrinsicWidth(
                    child: AuraButton(
                      key: const Key('stopped-early-keep'),
                      label: l10n.codeKeepWhatIsReady,
                      variant: AuraButtonVariant.ghost,
                      onPressed: () => setState(() => _kept = true),
                    ),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}
