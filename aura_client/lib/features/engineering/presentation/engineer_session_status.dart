import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/engineer_sessions.dart';

/// A session's status in words, with an icon and a colour: never colour alone.
class EngineerStatusLabel extends StatelessWidget {
  const EngineerStatusLabel(this.status, {super.key});

  final EngineerSessionStatus status;

  static String wordFor(AppLocalizations l10n, EngineerSessionStatus status) => switch (status) {
        EngineerSessionStatus.needsApproval => l10n.engineerStatusNeedsApproval,
        EngineerSessionStatus.running => l10n.engineerStatusRunning,
        EngineerSessionStatus.done => l10n.engineerStatusDone,
        EngineerSessionStatus.failed => l10n.engineerStatusFailed,
        EngineerSessionStatus.stopped => l10n.engineerStatusStopped,
      };

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final (icon, color) = switch (status) {
      EngineerSessionStatus.needsApproval => (Icons.pending_actions_outlined, palette.warning),
      EngineerSessionStatus.running => (Icons.autorenew, palette.brandOnSurfaceText),
      EngineerSessionStatus.done => (Icons.check_circle_outline, palette.success),
      EngineerSessionStatus.failed => (Icons.error_outline, palette.danger),
      EngineerSessionStatus.stopped => (Icons.stop_circle_outlined, palette.textSecondary),
    };
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 13, color: color),
        const SizedBox(width: 4),
        Text(
          wordFor(context.l10n, status),
          style: Theme.of(context).textTheme.labelSmall?.copyWith(color: color, fontWeight: FontWeight.w600),
        ),
      ],
    );
  }
}
