import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../../data/chat_repository.dart';
import '../../data/server_approvals.dart';

/// Audit E3 (2026-11-30): held tool calls of this conversation that the server is waiting on but
/// this device never received (raised on another device, or before a reinstall), with Approve and
/// Reject. Approving resends their approval ids on `/chat`; the server resumes the held turn as it
/// was proposed (its own message, persona, folder and computer).
class ServerApprovalsBanner extends ConsumerStatefulWidget {
  const ServerApprovalsBanner({super.key, required this.conversationId, required this.agentId});

  final String conversationId;

  /// The persona of this screen: who an approval from here asks and labels the reply with.
  final String agentId;

  @override
  ConsumerState<ServerApprovalsBanner> createState() => _ServerApprovalsBannerState();
}

class _ServerApprovalsBannerState extends ConsumerState<ServerApprovalsBanner> {
  bool _busy = false;

  Future<void> _decide(List<ServerApproval> approvals, {required bool approve}) async {
    setState(() => _busy = true);
    final repo = ref.read(chatRepositoryProvider);
    // Read before the first await: the banner may be gone by the time the request settles.
    final messenger = ScaffoldMessenger.maybeOf(context);
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    try {
      if (approve) {
        final sent = await repo.approveServerHeld(
          conversationId: widget.conversationId,
          approvals: approvals,
          agentId: widget.agentId,
        );
        // C12: false means nothing was sent (a reply is streaming, or the request failed); a
        // tap that does nothing and says nothing looks like a dead button.
        if (!sent && messenger != null) {
          AuraSnackbar.showOn(
            messenger,
            palette: palette,
            message: l10n.chatServerApprovalsNotSent,
            kind: AuraSnackbarKind.error,
          );
        }
      } else {
        if (!await repo.rejectServerHeld(approvals) && messenger != null) {
          // ENG-C05: the "no" did not reach the server; say so rather than look settled.
          AuraSnackbar.showOn(
            messenger,
            palette: palette,
            message: l10n.engineerRejectNotDelivered,
            kind: AuraSnackbarKind.error,
          );
        }
      }
    } finally {
      if (mounted) setState(() => _busy = false);
      ref.invalidate(serverPendingApprovalsProvider(widget.conversationId));
    }
  }

  @override
  Widget build(BuildContext context) {
    final approvals = ref.watch(serverPendingApprovalsProvider(widget.conversationId)).value ?? const [];
    if (approvals.isEmpty) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    // One held turn at a time: the server resumes a turn as a whole.
    final turn = approvals.first.turnId;
    final group = approvals.where((a) => a.turnId == turn).toList();
    final tools = {for (final a in group) a.tool}.join(', ');
    // AP-03: the ledger carries no arguments, so ask the server what the turn would do and show it
    // before Approve exists. Rejecting never needs it.
    final preview = ref.watch(serverApprovalPreviewProvider(group.first.approvalId));
    final previewed = preview.value ?? const <HeldCallPreview>[];
    final canApprove = previewed.isNotEmpty;
    return Semantics(
      container: true,
      label: l10n.chatServerApprovalsTitle,
      child: Container(
        key: const ValueKey('server-approvals-banner'),
        margin: const EdgeInsets.symmetric(horizontal: AuraSpacing.xl, vertical: AuraSpacing.sm),
        padding: const EdgeInsets.all(AuraSpacing.md),
        decoration: BoxDecoration(
          color: palette.warning.withValues(alpha: 0.10),
          borderRadius: BorderRadius.circular(AuraRadius.lg),
          border: Border.all(color: palette.warning),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l10n.chatServerApprovalsTitle, style: const TextStyle(fontWeight: FontWeight.w600)),
            const SizedBox(height: AuraSpacing.xs),
            Text(l10n.chatServerApprovalsBody(tools), style: TextStyle(fontSize: 13, color: palette.textSecondary)),
            if (canApprove)
              for (final call in previewed)
                Padding(
                  padding: const EdgeInsets.only(top: AuraSpacing.xs),
                  child: Text(call.headline, key: ValueKey('server-approvals-call-${call.approvalId}')),
                )
            else if (preview.hasError)
              Text(
                l10n.chatServerApprovalsPreviewFailed,
                key: const ValueKey('server-approvals-preview-failed'),
                style: TextStyle(fontSize: 12, color: palette.textSecondary),
              )
            else
              const Padding(
                padding: EdgeInsets.only(top: AuraSpacing.xs),
                child: LinearProgressIndicator(key: ValueKey('server-approvals-preview-loading')),
              ),
            const SizedBox(height: AuraSpacing.sm),
            Wrap(
              spacing: AuraSpacing.sm,
              children: [
                AuraButton(
                  key: const ValueKey('server-approvals-approve'),
                  label: l10n.chatServerApprovalsApprove,
                  onPressed: _busy || !canApprove ? null : () => _decide(group, approve: true),
                ),
                AuraButton(
                  key: const ValueKey('server-approvals-reject'),
                  label: l10n.chatServerApprovalsReject,
                  variant: AuraButtonVariant.secondary,
                  onPressed: _busy ? null : () => _decide(group, approve: false),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
