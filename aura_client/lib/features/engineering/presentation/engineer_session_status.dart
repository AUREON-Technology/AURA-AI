import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/engineer_sessions.dart';

/// A session's status as a coloured dot and a word (the Code list and session header of the
/// navy design): the word carries it, so it is never colour alone.
class EngineerStatusLabel extends StatelessWidget {
  const EngineerStatusLabel(this.status, {super.key, this.style});

  final EngineerSessionStatus status;

  /// Overrides the word's text style (its colour stays the status colour). The session page's
  /// subtitle passes a slightly larger style than the list's label.
  final TextStyle? style;

  /// The status colour, shared with the session page's subtitle.
  static Color colorFor(AuraPalette palette, EngineerSessionStatus status) => switch (status) {
        EngineerSessionStatus.needsApproval => palette.warning,
        EngineerSessionStatus.running => palette.brandOnSurfaceText,
        EngineerSessionStatus.needsAnswer => palette.warning,
        EngineerSessionStatus.done => palette.success,
        EngineerSessionStatus.stoppedEarly => palette.warning,
        EngineerSessionStatus.failed => palette.danger,
        EngineerSessionStatus.stopped => palette.textSecondary,
      };

  static String wordFor(AppLocalizations l10n, EngineerSessionStatus status) => switch (status) {
        EngineerSessionStatus.needsApproval => l10n.engineerStatusNeedsApproval,
        EngineerSessionStatus.running => l10n.engineerStatusRunning,
        EngineerSessionStatus.needsAnswer => l10n.engineerStatusNeedsAnswer,
        EngineerSessionStatus.done => l10n.engineerStatusDone,
        EngineerSessionStatus.stoppedEarly => l10n.engineerStatusStoppedEarly,
        EngineerSessionStatus.failed => l10n.engineerStatusFailed,
        EngineerSessionStatus.stopped => l10n.engineerStatusStopped,
      };

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final color = colorFor(palette, status);
    final base = style ?? Theme.of(context).textTheme.labelMedium;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        ExcludeSemantics(
          child: Container(
            key: const ValueKey('engineer-status-dot'),
            width: 8,
            height: 8,
            decoration: BoxDecoration(color: color, shape: BoxShape.circle),
          ),
        ),
        const SizedBox(width: 6),
        Text(
          wordFor(context.l10n, status),
          maxLines: 1,
          style: base?.copyWith(color: color, fontWeight: FontWeight.w600),
        ),
      ],
    );
  }
}
