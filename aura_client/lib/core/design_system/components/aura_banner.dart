import 'package:flutter/material.dart';

import '../aura_palette.dart';
import '../tokens.dart';
import 'aura_empty_state.dart' show AuraStateTone;

/// A full-width strip that says something is wrong with the *app*, not with
/// the screen you are on.
///
/// Distinct from [AuraSnackbar], which is transient and easy to miss, and from
/// `AuraFailureView`, which replaces the content that failed. A banner is for
/// a condition that persists and travels with the user: it belongs in shared
/// chrome, stays until the condition clears, and must not be the only place a
/// problem is reported if the problem is specific to one screen.
///
/// Deliberately not dismissible by default. A banner whose condition is still
/// true after dismissal is a problem the user has been invited to forget.
class AuraBanner extends StatelessWidget {
  const AuraBanner({
    super.key,
    required this.icon,
    required this.message,
    this.tone = AuraStateTone.warning,
    this.actionLabel,
    this.onAction,
    this.actionEnabled = true,
    this.semanticLabel,
  });

  final IconData icon;
  final String message;
  final AuraStateTone tone;
  final String? actionLabel;
  final VoidCallback? onAction;

  /// False keeps the action in place but not pressable, for one that is under way.
  final bool actionEnabled;

  /// Overrides what a screen reader hears, for when [message] is written
  /// tight enough to need context spelled out.
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final accent = switch (tone) {
      AuraStateTone.neutral => palette.textSecondary,
      AuraStateTone.error => palette.danger,
      AuraStateTone.warning => palette.warning,
      AuraStateTone.offline => palette.textSecondary,
    };
    final showAction = actionLabel != null && onAction != null;

    // The message is one merged live-region label; the action sits OUTSIDE that
    // `excludeSemantics` node so Review/Retry stays a focusable button for TalkBack and
    // VoiceOver (UI-006). Wrapping the whole Row used to drop it from the tree.
    return Material(
      color: accent.withValues(alpha: 0.12),
      child: Padding(
        padding: const EdgeInsets.symmetric(
          horizontal: AuraSpacing.lg,
          vertical: AuraSpacing.sm,
        ),
        // Beside the message the action takes its width from it. With large text that leaves a
        // column of single words taller than the screen, so there the action goes underneath.
        child: showAction && MediaQuery.textScalerOf(context).scale(1) > 1.3
            ? Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  _message(context, palette, accent),
                  Align(alignment: AlignmentDirectional.centerEnd, child: _action(accent)),
                ],
              )
            : Row(
                children: [
                  Expanded(child: _message(context, palette, accent)),
                  if (showAction) ...[
                    const SizedBox(width: AuraSpacing.sm),
                    _action(accent),
                  ],
                ],
              ),
      ),
    );
  }

  Widget _message(BuildContext context, AuraPalette palette, Color accent) => Semantics(
        liveRegion: true,
        label: semanticLabel ?? message,
        excludeSemantics: true,
        child: Row(
          children: [
            Icon(icon, size: 18, color: accent),
            const SizedBox(width: AuraSpacing.sm),
            Expanded(
              child: Text(
                message,
                style: Theme.of(context).textTheme.bodySmall?.copyWith(
                      color: palette.textPrimary,
                    ),
              ),
            ),
          ],
        ),
      );

  Widget _action(Color accent) => TextButton(
        onPressed: actionEnabled ? onAction : null,
        style: TextButton.styleFrom(
          visualDensity: VisualDensity.compact,
          foregroundColor: accent,
        ),
        child: Text(actionLabel!),
      );
}
