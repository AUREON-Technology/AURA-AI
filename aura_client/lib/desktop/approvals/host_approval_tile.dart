/// One approval the daemon on this computer waits for (D5): a command to run or files to write,
/// with Approve and Reject. Shown in the Agent panel's Approvals tab and, without the diff, in the
/// title bar's inbox. Both answer through [approvalNotifierProvider], as the status bar's dialog
/// did before them.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/chat/presentation/widgets/sandbox_diff_view.dart';
import 'package:aura_client/l10n/l10n.dart';

/// What [approval] would do, in one line: "Run flutter pub get in /repo", or how many files a
/// write touches and where.
String hostApprovalSummary(AppLocalizations l10n, PendingApproval approval) {
  final root = approval.arguments['root'] as String?;
  if (approval.tool == 'write_files') {
    final count = (approval.arguments['paths'] as List?)?.length ?? 0;
    return root != null ? l10n.ideApprovalFilesInRoot(count, root) : l10n.ideApprovalFiles(count);
  }
  final command = approval.arguments['command'] as String? ?? approval.tool;
  return root != null ? l10n.ideInboxRunCommand(command, root) : l10n.ideInboxRun(command);
}

class HostApprovalTile extends ConsumerWidget {
  const HostApprovalTile({super.key, required this.approval, this.compact = false, this.onAnswered});

  final PendingApproval approval;

  /// One line and the buttons, for the inbox. Otherwise the command (or the diff of a write) is
  /// shown in full, as it will run.
  final bool compact;

  /// Called after Approve or Reject is pressed, e.g. to close the popover holding this.
  final VoidCallback? onAnswered;

  void _answer(WidgetRef ref, bool approved) {
    ref.read(approvalNotifierProvider.notifier).respond(approval.id, approved);
    onAnswered?.call();
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    // Audit C3: why the daemon refused an answer is shown, not swallowed.
    final error = ref.watch(approvalNotifierProvider.select((s) => s.errors[approval.id]));
    final root = approval.arguments['root'] as String?;
    final isWrite = approval.tool == 'write_files';

    final body = <Widget>[
      if (compact || isWrite)
        Text(
          hostApprovalSummary(l10n, approval),
          maxLines: compact ? 2 : null,
          overflow: compact ? TextOverflow.ellipsis : null,
          style: TextStyle(
            fontSize: 12,
            fontWeight: FontWeight.w600,
            color: compact ? palette.textPrimary : palette.textSecondary,
          ),
        ),
      if (!compact && isWrite) ...[
        const SizedBox(height: AuraSpacing.xs),
        // D6: a write carries a diff instead of a command string, drawn as the Git panel and the
        // chat's own previews draw one.
        SandboxDiffView(diffText: approval.arguments['diff_preview'] as String? ?? '', maxLines: 60),
      ],
      if (!compact && !isWrite) ...[
        // The command as it will run: code is left to right in any language.
        Directionality(
          textDirection: TextDirection.ltr,
          child: Text(
            approval.arguments['command'] as String? ?? approval.tool,
            style: AuraTypography.code(palette, fontSize: 13),
          ),
        ),
        if (root != null)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(root, style: TextStyle(fontSize: 11, color: palette.textSecondary)),
          ),
      ],
      if (error != null)
        Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.xs),
          child: Text(
            error,
            key: ValueKey('approval-error-${approval.id}'),
            style: TextStyle(fontSize: 12, color: palette.danger),
          ),
        ),
      const SizedBox(height: AuraSpacing.sm),
      // The Agent panel can be as narrow as its 180 px minimum (always so at the smallest
      // window), which leaves a card about 140 px. Each button keeps its own width where it fits,
      // takes a row of its own when the two do not, and shortens its label rather than
      // overflowing when even one does not.
      Wrap(
        spacing: AuraSpacing.sm,
        runSpacing: AuraSpacing.xs,
        children: [
          IntrinsicWidth(
            child: AuraButton(
              key: ValueKey('host-approval-reject-${approval.id}'),
              label: l10n.pendingActionsReject,
              variant: AuraButtonVariant.secondary,
              expand: true,
              onPressed: () => _answer(ref, false),
            ),
          ),
          IntrinsicWidth(
            child: AuraButton(
              key: ValueKey('host-approval-approve-${approval.id}'),
              label: l10n.ideApprove,
              expand: true,
              onPressed: () => _answer(ref, true),
            ),
          ),
        ],
      ),
    ];

    return Column(
      key: ValueKey('host-approval-${approval.id}'),
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: body,
    );
  }
}
