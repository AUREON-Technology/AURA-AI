/// What a cloud session is waiting for, with Approve and Deny (KAN-314, ADR-072 WP-06).
///
/// The server's list decides what is pending, so a session opened later, or on another phone, shows the
/// same card. What the calls would do comes from the turn this page just followed when it did (the whole
/// command or diff), else from the server's one-line preview. **Approve is offered only once one of the
/// two is on screen**: nobody approves a tool name.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/engineer_confirmation_card.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

class CloudApprovalSection extends ConsumerStatefulWidget {
  const CloudApprovalSection({
    super.key,
    required this.sessionId,
    required this.waiting,
    required this.held,
    required this.onApprove,
    required this.onDenied,
    required this.onCheckAgain,
  });

  final String sessionId;

  /// The session says it waits for an approval. When it does not, this shows a card only if something is
  /// pending all the same (an approval that could not be carried out stays approvable), and nothing else.
  final bool waiting;

  /// The held calls in full, by approval id, when this page followed the turn that held them.
  final Map<String, PendingToolCall> held;

  /// Resumes the held turn with these approval ids; the page then follows it.
  final Future<void> Function(List<String> approvalIds) onApprove;

  /// The server took the refusal.
  final VoidCallback onDenied;

  /// Read the session again (it moved on elsewhere).
  final VoidCallback onCheckAgain;

  @override
  ConsumerState<CloudApprovalSection> createState() => _CloudApprovalSectionState();
}

class _CloudApprovalSectionState extends ConsumerState<CloudApprovalSection> {
  /// An answer is on its way: a second tap must not send another.
  bool _busy = false;
  String? _error;

  void _reload() => ref.invalidate(cloudSessionApprovalsProvider(widget.sessionId));

  Future<void> _approve(List<PendingToolCall> calls) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.onApprove([for (final call in calls) ?call.approvalId]);
    } finally {
      if (mounted) {
        setState(() => _busy = false);
        _reload();
      }
    }
  }

  Future<void> _deny(String approvalId) async {
    if (_busy) return;
    final failed = context.l10n.engineerRejectNotDelivered;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref.read(cloudApprovalsClientProvider).reject(widget.sessionId, approvalId);
      if (mounted) widget.onDenied();
    } on AuraApiError catch (e) {
      // 404 or 409: it was decided or expired meanwhile, and the list says which.
      if (mounted && e.statusCode != 404 && e.statusCode != 409) setState(() => _error = failed);
    } catch (_) {
      if (mounted) setState(() => _error = failed);
    } finally {
      if (mounted) {
        setState(() => _busy = false);
        _reload();
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final approvals = ref.watch(cloudSessionApprovalsProvider(widget.sessionId));
    final rows = approvals.value ?? const <CloudApproval>[];
    final pending = rows.where((a) => a.isPending).toList();
    if (pending.isEmpty) {
      if (!widget.waiting) return const SizedBox.shrink();
      if (approvals.isLoading) return const LinearProgressIndicator(key: ValueKey('cloud-approval-loading'));
      if (approvals.hasError) return _said(l10n.engineerCloudApprovalLoadFailed, 'failed', again: _reload);
      return switch (rows.firstOrNull?.state) {
        'approved' => _said(l10n.engineerCloudApprovalElsewhere, 'elsewhere', again: widget.onCheckAgain),
        'rejected' => _said(l10n.engineerCloudApprovalDenied, 'denied'),
        'expired' => _said(l10n.engineerCloudApprovalExpired, 'expired'),
        _ => _said(l10n.engineerCloudApprovalGone, 'gone'),
      };
    }

    // One held turn at a time: the server resumes, and refuses, a turn as a whole.
    final group = pending.where((a) => a.turnId == pending.first.turnId).toList();
    final inFull = group.every((a) => widget.held.containsKey(a.approvalId));
    final preview = inFull ? null : ref.watch(serverApprovalPreviewProvider(group.first.approvalId));
    final calls = inFull
        ? [for (final a in group) widget.held[a.approvalId]!]
        : [
            for (final p in preview!.value ?? const <HeldCallPreview>[])
              PendingToolCall(
                tool: p.tool,
                approvalId: p.approvalId,
                turnId: group.first.turnId,
                headline: p.headline,
                riskFlags: p.riskFlags,
              ),
          ];
    final expiries = [for (final a in group) ?a.expiresAt]..sort();

    return Column(
      key: const ValueKey('cloud-approval'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (calls.isEmpty)
          _undescribed(group, preview!)
        else
          // Its buttons stay where they are while an answer is on its way; they just take no tap.
          AbsorbPointer(
            absorbing: _busy,
            child: EngineerConfirmationCard(
              calls: calls,
              approveDeny: true,
              runsOn: const RunsOnServer(),
              expiresAt: expiries.firstOrNull,
              onConfirmCalls: _approve,
              onCancel: () => _deny(group.first.approvalId),
            ),
          ),
        if (_busy) const LinearProgressIndicator(key: ValueKey('cloud-approval-busy')),
        if (_error != null)
          Text(
            _error!,
            key: const ValueKey('cloud-approval-error'),
            style: TextStyle(color: AuraPalette.of(context).danger),
          ),
      ],
    );
  }

  /// Something is held but not yet (or not at all) described: say which tools, offer Deny, and no Approve.
  Widget _undescribed(List<CloudApproval> group, AsyncValue<List<HeldCallPreview>> preview) {
    final l10n = context.l10n;
    final small = Theme.of(context).textTheme.bodySmall;
    return AuraCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(l10n.engineerCloudApprovalTools({for (final a in group) a.tool}.join(', '))),
          const SizedBox(height: AuraSpacing.sm),
          if (preview.isLoading)
            const LinearProgressIndicator(key: ValueKey('cloud-approval-preview-loading'))
          else ...[
            Text(
              l10n.chatServerApprovalsPreviewFailed,
              key: const ValueKey('cloud-approval-preview-failed'),
              style: small,
            ),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: TextButton(
                key: const ValueKey('cloud-approval-preview-again'),
                onPressed: () {
                  ref.invalidate(serverApprovalPreviewProvider(group.first.approvalId));
                  _reload();
                },
                child: Text(l10n.engineerCloudCheckAgain),
              ),
            ),
          ],
          const SizedBox(height: AuraSpacing.sm),
          AuraButton(
            key: const ValueKey('cloud-approval-deny'),
            label: l10n.engineerDeny,
            variant: AuraButtonVariant.secondary,
            onPressed: _busy ? null : () => _deny(group.first.approvalId),
          ),
        ],
      ),
    );
  }

  Widget _said(String text, String key, {VoidCallback? again}) => Padding(
        padding: const EdgeInsets.only(top: AuraSpacing.sm),
        child: Row(children: [
          Expanded(
            child: Text(text, key: ValueKey('cloud-approval-$key'), style: Theme.of(context).textTheme.bodySmall),
          ),
          if (again != null)
            TextButton(
              key: const ValueKey('cloud-approval-again'),
              onPressed: again,
              child: Text(context.l10n.engineerCloudCheckAgain),
            ),
        ]),
      );
}
