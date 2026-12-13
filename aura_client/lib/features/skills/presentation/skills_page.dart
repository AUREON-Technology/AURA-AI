// Settings → Skills (ADR-076): AURA's own skills, read only; the skills the person approved, each
// with Remove; and the ones found online that still wait for an answer, with the same card the
// chat shows under a reply.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/skills_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/features/chat/presentation/widgets/skill_proposal_card.dart';
import 'package:aura_client/l10n/l10n.dart';

class SkillsPage extends ConsumerStatefulWidget {
  const SkillsPage({super.key, this.embedded = false});

  /// True inside a hub's tab (Plan or Library), whose own app bar names the page: no app bar here.
  final bool embedded;

  @override
  ConsumerState<SkillsPage> createState() => _SkillsPageState();
}

class _SkillsPageState extends ConsumerState<SkillsPage> {
  final Set<String> _busy = {};

  Future<void> _remove(SkillInfo skill) async {
    final l10n = context.l10n;
    final confirmed = await AuraDialog.show<bool>(
      context: context,
      title: l10n.skillsRemoveTitle(skill.name),
      confirmLabel: l10n.skillsRemove,
      cancelLabel: l10n.cancel,
      confirmDestructive: true,
      onConfirm: () => Navigator.of(context, rootNavigator: true).pop(true),
      child: Text(l10n.skillsRemoveBody, style: Theme.of(context).textTheme.bodyMedium),
    );
    if (confirmed != true || !mounted) return;
    setState(() => _busy.add(skill.id));
    try {
      await ref.read(skillsClientProvider).remove(skill.id);
      ref.invalidate(skillsOverviewProvider);
      if (mounted) AuraSnackbar.show(context, message: l10n.skillsRemoved, kind: AuraSnackbarKind.success);
    } catch (e) {
      if (mounted) AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
    } finally {
      if (mounted) setState(() => _busy.remove(skill.id));
    }
  }

  Widget _heading(BuildContext context, String text) => Padding(
        padding: const EdgeInsets.only(top: AuraSpacing.xl, bottom: AuraSpacing.sm),
        child: Text(text, style: Theme.of(context).textTheme.titleSmall),
      );

  Widget _skillRow(BuildContext context, SkillInfo skill, {bool removable = false}) {
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
      child: AuraCard(
        key: Key('skill-row-${skill.id}'),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(Icons.auto_awesome, size: 18, color: palette.brand),
            const SizedBox(width: AuraSpacing.sm),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(skill.name, style: TextStyle(fontWeight: FontWeight.w600, color: palette.textPrimary)),
                  if (skill.description.isNotEmpty)
                    Text(skill.description, style: TextStyle(fontSize: 13, color: palette.textSecondary)),
                  if (skill.approved && skill.source.isNotEmpty)
                    Text(
                      context.l10n.skillProposalSource(skill.source),
                      style: TextStyle(fontSize: 12, color: palette.textSecondary),
                    ),
                ],
              ),
            ),
            if (removable)
              TextButton(
                key: Key('skill-remove-${skill.id}'),
                onPressed: _busy.contains(skill.id) ? null : () => _remove(skill),
                child: Text(context.l10n.skillsRemove, style: TextStyle(color: palette.danger)),
              ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final overview = ref.watch(skillsOverviewProvider);
    final proposals = ref.watch(skillProposalsProvider).value ?? const <SkillProposal>[];
    return Scaffold(
      backgroundColor: palette.background,
      appBar: widget.embedded ? null : AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        title: Text(l10n.skillsTitle, style: Theme.of(context).textTheme.headlineMedium),
      ),
      body: overview.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => Center(
          child: AuraFailureView(failure: AuraFailure.from(e), onRetry: () => ref.invalidate(skillsOverviewProvider)),
        ),
        data: (o) => ListView(
          padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, AuraSpacing.lg, AuraSpacing.lg, 96),
          children: [
            Text(l10n.skillsExplainer, style: Theme.of(context).textTheme.bodySmall),
            if (o.matchMode == 'off') ...[
              const SizedBox(height: AuraSpacing.sm),
              Text(
                l10n.skillsMatchingOff,
                key: const Key('skills-matching-off'),
                style: TextStyle(fontSize: 12, color: palette.warning),
              ),
            ] else if (o.onlineSearch) ...[
              const SizedBox(height: AuraSpacing.sm),
              Text(l10n.skillsOnlineSearchOn, style: Theme.of(context).textTheme.bodySmall),
            ],
            if (proposals.isNotEmpty) ...[
              _heading(context, l10n.skillsPendingHeading),
              for (final p in proposals)
                Padding(
                  padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
                  child: SkillProposalCard(
                    proposal: p,
                    onResolved: () async => ref.invalidate(skillProposalsProvider),
                  ),
                ),
            ],
            _heading(context, l10n.skillsApprovedHeading),
            if (o.approved.isEmpty)
              Text(
                l10n.skillsApprovedEmpty,
                key: const Key('skills-approved-empty'),
                style: Theme.of(context).textTheme.bodyMedium,
              ),
            for (final s in o.approved) _skillRow(context, s, removable: true),
            _heading(context, l10n.skillsLibraryHeading),
            for (final s in o.library) _skillRow(context, s),
          ],
        ),
      ),
    );
  }
}
