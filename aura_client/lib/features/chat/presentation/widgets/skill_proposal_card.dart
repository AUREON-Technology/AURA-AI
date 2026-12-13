// The card under a reply when no skill matched the request and one was found online (ADR-076).
// Nothing found is used until the person approves it here: Approve saves it as text, and, on the
// newest reply, runs the same request again so it can use the skill. Dismiss hides it for good.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/skills_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/l10n/l10n.dart';

class SkillProposalCard extends ConsumerStatefulWidget {
  const SkillProposalCard({
    super.key,
    required this.proposal,
    required this.onResolved,
    this.onRunAgain,
  });

  final SkillProposal proposal;

  /// Called once the person approved or dismissed it (or the server says it is already decided),
  /// so the reply stops offering it.
  final Future<void> Function() onResolved;

  /// Resends the request that found it. Null when this is not the newest reply: then Approve only
  /// saves the skill, for the next request it fits.
  final VoidCallback? onRunAgain;

  @override
  ConsumerState<SkillProposalCard> createState() => _SkillProposalCardState();
}

class _SkillProposalCardState extends ConsumerState<SkillProposalCard> {
  bool _busy = false;

  // Answered: the card has nothing left to ask, even before the reply that holds it rebuilds.
  bool _answered = false;

  Future<void> _resolve() async {
    if (mounted) setState(() => _answered = true);
    await widget.onResolved();
  }

  Future<void> _answer({required bool approve}) async {
    final l10n = context.l10n;
    setState(() => _busy = true);
    final client = ref.read(skillsClientProvider);
    try {
      if (approve) {
        await client.approve(widget.proposal.id);
      } else {
        await client.dismiss(widget.proposal.id);
      }
    } catch (e) {
      // 404: it was already approved or dismissed (on another device, say). The card has
      // nothing left to ask, so it goes, and nothing is run.
      if (e is AuraApiError && e.statusCode == 404) {
        await _resolve();
        return;
      }
      if (mounted) {
        setState(() => _busy = false);
        AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
      }
      return;
    }
    ref.invalidate(skillsOverviewProvider);
    ref.invalidate(skillProposalsProvider);
    await _resolve();
    if (!mounted) return;
    if (approve) {
      final runAgain = widget.onRunAgain;
      if (runAgain != null) {
        runAgain();
      } else {
        AuraSnackbar.show(context, message: l10n.skillApprovedForNextTime, kind: AuraSnackbarKind.success);
      }
    }
  }

  Future<void> _showText() async {
    final l10n = context.l10n;
    var text = widget.proposal.body.isNotEmpty ? widget.proposal.body : widget.proposal.preview;
    try {
      final pending = await ref.read(skillsClientProvider).proposals();
      for (final p in pending) {
        if (p.id == widget.proposal.id && p.body.isNotEmpty) text = p.body;
      }
    } catch (_) {
      // The short preview kept with the reply is still worth showing.
    }
    if (!mounted) return;
    await AuraDialog.show<void>(
      context: context,
      title: widget.proposal.name,
      cancelLabel: l10n.close,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxHeight: 420),
        child: SingleChildScrollView(
          child: SelectableText(
            text,
            key: const Key('skill-proposal-text'),
            textDirection: TextDirection.ltr,
            style: const TextStyle(fontFamily: 'monospace', fontSize: 12),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final p = widget.proposal;
    if (_answered) return const SizedBox.shrink();
    return AuraCard(
      key: Key('skill-proposal-${p.id}'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.auto_awesome, size: 18, color: palette.brand),
              const SizedBox(width: AuraSpacing.sm),
              Expanded(
                child: Text(
                  l10n.skillProposalTitle(p.name),
                  style: TextStyle(fontWeight: FontWeight.w600, fontSize: 14, color: palette.textPrimary),
                ),
              ),
            ],
          ),
          if (p.description.isNotEmpty) ...[
            const SizedBox(height: AuraSpacing.xs),
            Text(p.description, style: TextStyle(fontSize: 13, color: palette.textPrimary)),
          ],
          if (p.source.isNotEmpty) ...[
            const SizedBox(height: AuraSpacing.xs),
            Text(
              l10n.skillProposalSource(p.source),
              style: TextStyle(fontSize: 12, color: palette.textSecondary),
            ),
          ],
          const SizedBox(height: AuraSpacing.xs),
          Text(l10n.skillProposalSafety, style: TextStyle(fontSize: 12, color: palette.textSecondary)),
          const SizedBox(height: AuraSpacing.sm),
          Wrap(
            spacing: AuraSpacing.sm,
            runSpacing: AuraSpacing.sm,
            children: [
              AuraButton(
                key: const Key('skill-proposal-approve'),
                label: widget.onRunAgain != null ? l10n.skillProposalApproveAndRun : l10n.skillProposalApprove,
                icon: Icons.check,
                loading: _busy,
                onPressed: _busy ? null : () => _answer(approve: true),
              ),
              AuraButton(
                key: const Key('skill-proposal-show'),
                label: l10n.skillProposalShow,
                variant: AuraButtonVariant.secondary,
                onPressed: _busy ? null : _showText,
              ),
              AuraButton(
                key: const Key('skill-proposal-dismiss'),
                label: l10n.skillProposalDismiss,
                variant: AuraButtonVariant.ghost,
                onPressed: _busy ? null : () => _answer(approve: false),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
