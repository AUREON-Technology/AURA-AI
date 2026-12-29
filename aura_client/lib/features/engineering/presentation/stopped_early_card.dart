import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Under a reply whose turn ended by itself with work left to do (`stopped_early`): how much, why, and,
/// where asking again helps, a way to go on: without a result a safety guard kept back, or from where an
/// answer was cut.
class StoppedEarlyCard extends StatelessWidget {
  const StoppedEarlyCard({super.key, required this.reason, required this.steps, this.resetsAt, this.onCarryOn});

  /// `allowance`, `withheld`, `limit`, `unfinished` or `cut`; a word this app does not know reads as
  /// `unfinished`.
  final String reason;
  final List<TurnStep> steps;

  /// When the allowance comes back, for `allowance`; null when the server did not say.
  final DateTime? resetsAt;

  /// Sends the message it is given, which asks the Engineer to go on; null where it cannot be asked now.
  final ValueChanged<String>? onCarryOn;

  static const _done = {'succeeded', 'done', 'skipped'};

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final left = steps.where((s) => s.status != null && !_done.contains(s.status)).length;
    final resets = resetsAt == null ? null : TimeOfDay.fromDateTime(resetsAt!.toLocal()).format(context);
    final (button, message) = switch (reason) {
      'withheld' => (l10n.codeCarryOnWithout, l10n.codeCarryOnWithoutMessage),
      'cut' => (l10n.codeCarryOn, l10n.codeCarryOnMessage),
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
              _ => l10n.codeStoppedEarlyUnfinished,
            },
            style: TextStyle(fontSize: 13, color: palette.textSecondary),
          ),
          if (button != null && onCarryOn != null) ...[
            const SizedBox(height: AuraSpacing.sm),
            IntrinsicWidth(
              child: AuraButton(
                key: const Key('stopped-early-carry-on'),
                label: button,
                variant: AuraButtonVariant.secondary,
                onPressed: () => onCarryOn!(message!),
              ),
            ),
          ],
        ],
      ),
    );
  }
}
