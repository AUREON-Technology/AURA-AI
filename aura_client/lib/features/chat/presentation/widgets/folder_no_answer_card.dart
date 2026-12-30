import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/l10n/l10n.dart';

/// What to do when the computer that holds the chat's folder did not answer (the `reason` of the turn's
/// `folder` step): the way to its file access, on that computer, and the same request again.
class FolderNoAnswerCard extends StatelessWidget {
  const FolderNoAnswerCard({super.key, required this.reason, this.onRetry, this.onOpenFileAccess});

  /// Why the first look in the folder failed, for a finished turn; null when it did not, or for a reason
  /// that trying again does not help.
  static String? reasonIn(TurnMeta meta) {
    final last = meta.steps.where((s) => s.stepId == 'folder').lastOrNull;
    return last?.status == 'failed' && const {'offline', 'no_answer'}.contains(last?.reason) ? last!.reason : null;
  }

  final String reason;

  /// Null when a later message followed: sending this one again would be out of order.
  final VoidCallback? onRetry;

  /// Null away from the computer.
  final VoidCallback? onOpenFileAccess;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    return Container(
      key: const Key('folder-no-answer'),
      margin: const EdgeInsets.only(top: AuraSpacing.sm),
      padding: const EdgeInsets.all(AuraSpacing.lg),
      decoration: BoxDecoration(
        color: palette.surface,
        borderRadius: BorderRadius.circular(AuraRadius.lg),
        border: Border.all(color: palette.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(reason == 'offline' ? l10n.folderOfflineTitle : l10n.folderNoAnswerTitle, style: text.titleSmall),
          const SizedBox(height: AuraSpacing.xs),
          Text(
            onOpenFileAccess != null ? l10n.folderNoAnswerHere : l10n.folderNoAnswerThere,
            style: text.bodySmall?.copyWith(color: palette.textSecondary),
          ),
          if (onRetry != null) ...[
            const SizedBox(height: AuraSpacing.md),
            AuraButton(
              key: const Key('folder-try-again'), label: l10n.folderTryAgain, expand: true, onPressed: onRetry,
            ),
          ],
          if (onOpenFileAccess != null) ...[
            const SizedBox(height: AuraSpacing.sm),
            AuraButton(
              key: const Key('folder-open-file-access'),
              label: l10n.folderOpenFileAccess,
              expand: true,
              variant: AuraButtonVariant.secondary,
              onPressed: onOpenFileAccess,
            ),
          ],
        ],
      ),
    );
  }
}
