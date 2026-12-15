// How a tool call's state is told (UX-TL-01, UX-TL-05): the words, the icon and the reason for a
// refusal, shared by the chat chip and the Code screens' row.

import 'package:flutter/material.dart';

import '../../../../core/design_system/design_system.dart';
import '../../../../l10n/l10n.dart';
import '../../data/tool_chips.dart';

String toolStateWord(AppLocalizations l10n, ToolCallState state) => switch (state) {
      ToolCallState.running => l10n.toolStateRunning,
      ToolCallState.notFinished => l10n.toolStateNotFinished,
      ToolCallState.done => l10n.toolStateDone,
      ToolCallState.failed => l10n.toolStateFailed,
      ToolCallState.refused => l10n.toolStateRefused,
      ToolCallState.awaitingApproval => l10n.toolStateAwaitingApproval,
    };

/// Running and waiting take the brand colour, a failure the error one, a refusal the warning one.
Color toolStateBorder(AuraPalette palette, ToolCallState? state) => switch (state) {
      ToolCallState.running || ToolCallState.awaitingApproval => palette.brand,
      ToolCallState.failed => palette.danger,
      ToolCallState.refused => palette.warning,
      ToolCallState.done || ToolCallState.notFinished || null => palette.border,
    };

/// The state's mark. A running call turns, unless the person asked for reduced motion.
class ToolStateMark extends StatelessWidget {
  const ToolStateMark({super.key, required this.state, this.size = 14});

  final ToolCallState state;
  final double size;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    if (state == ToolCallState.running && !MediaQuery.of(context).disableAnimations) {
      return SizedBox(
        width: size - 2,
        height: size - 2,
        child: CircularProgressIndicator(strokeWidth: 2, color: palette.brand),
      );
    }
    final (icon, color) = switch (state) {
      ToolCallState.running => (Icons.hourglass_empty, palette.brand),
      ToolCallState.notFinished => (Icons.remove_circle_outline, palette.textSecondary),
      ToolCallState.done => (Icons.check_circle_outline, palette.textSecondary),
      ToolCallState.failed => (Icons.warning_amber_outlined, palette.danger),
      ToolCallState.refused => (Icons.block, palette.warning),
      ToolCallState.awaitingApproval => (Icons.verified_user_outlined, palette.brandOnSurfaceText),
    };
    return Icon(icon, size: size, color: color);
  }
}

/// The server's daily allowances count UTC days (FR-TL-02), so they reset at the next UTC midnight.
DateTime nextUtcMidnight(DateTime now) {
  final utc = now.toUtc();
  return DateTime.utc(utc.year, utc.month, utc.day + 1);
}

/// Why a call was refused, or null when the server's reason is not one to put in words.
String? toolRefusalReason(BuildContext context, ToolCallState? state, Object? errorKind) {
  if (state != ToolCallState.refused) return null;
  switch (errorKind) {
    case 'policy_denied':
      return context.l10n.toolRefusedPolicy;
    case 'daily_cap_reached':
      final reset = TimeOfDay.fromDateTime(nextUtcMidnight(DateTime.now()).toLocal());
      return context.l10n.toolRefusedDailyCap(MaterialLocalizations.of(context).formatTimeOfDay(reset));
    default:
      return null;
  }
}
