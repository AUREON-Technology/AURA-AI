import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Under a reply whose turn ended by itself with work left to do (`stopped_early`): how much, why, and,
/// where a safety guard kept a result back, a way to go on without it.
class StoppedEarlyCard extends StatelessWidget {
  const StoppedEarlyCard({super.key, required this.reason, required this.steps, this.onCarryOn});

  /// `withheld`, `limit` or `unfinished`; a word this app does not know reads as `unfinished`.
  final String reason;
  final List<TurnStep> steps;

  /// Asks the Engineer to go on without what was left out; null where it cannot be asked now.
  final VoidCallback? onCarryOn;

  static const _done = {'succeeded', 'done', 'skipped'};

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final left = steps.where((s) => s.status != null && !_done.contains(s.status)).length;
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
                  l10n.codeStoppedEarlySteps(left),
                  style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: palette.textPrimary),
                ),
              ),
            ],
          ),
          const SizedBox(height: AuraSpacing.xs),
          Text(
            switch (reason) {
              'withheld' => l10n.codeStoppedEarlyWithheld,
              'limit' => l10n.codeStoppedEarlyLimit,
              _ => l10n.codeStoppedEarlyUnfinished,
            },
            style: TextStyle(fontSize: 13, color: palette.textSecondary),
          ),
          if (reason == 'withheld' && onCarryOn != null) ...[
            const SizedBox(height: AuraSpacing.sm),
            IntrinsicWidth(
              child: AuraButton(
                key: const Key('stopped-early-carry-on'),
                label: l10n.codeCarryOnWithout,
                variant: AuraButtonVariant.secondary,
                onPressed: onCarryOn,
              ),
            ),
          ],
        ],
      ),
    );
  }
}
