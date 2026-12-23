// Settings → Skills (ADR-076): AURA's own skills, grouped and searchable (2026-12-21), each opening
// its details with Use this skill; the skills the person approved, each with Remove; and the ones
// found online that still wait for an answer, with the same card the chat shows under a reply.
// On a wide window the details sit beside the list instead of in a sheet.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/skills_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/features/chat/presentation/widgets/skill_proposal_card.dart';
import 'package:aura_client/features/skills/presentation/skill_detail.dart';
import 'package:aura_client/features/skills/presentation/skill_labels.dart';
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
  final _search = TextEditingController();
  String _query = '';
  String _group = 'all';
  SkillInfo? _selected;

  /// The window is wide enough to show the details beside the list.
  static const double _wide = 900;

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  bool _matches(SkillInfo s) {
    if (_group != 'all' && s.group != _group) return false;
    final q = _query.trim().toLowerCase();
    if (q.isEmpty) return true;
    return [s.name, s.nameAr, s.description, s.descriptionAr].any((t) => t.toLowerCase().contains(q));
  }

  void _open(SkillInfo skill, {required bool wide}) {
    if (wide) {
      setState(() => _selected = skill);
    } else {
      showSkillDetailSheet(context, skill);
    }
  }

  Widget _libraryRow(BuildContext context, SkillInfo skill, {required bool wide}) {
    final lang = skillLanguage(context);
    return AuraListTile(
      key: Key('skill-row-${skill.id}'),
      icon: skillGroupIcon(skill.group),
      title: skill.displayName(lang),
      subtitle: skill.displayDescription(lang),
      selected: wide && _selected?.id == skill.id,
      trailing: Icon(Directionality.of(context) == TextDirection.rtl ? Icons.chevron_left : Icons.chevron_right),
      onTap: () => _open(skill, wide: wide),
    );
  }

  List<Widget> _library(BuildContext context, List<SkillInfo> library, {required bool wide}) {
    final l10n = context.l10n;
    final shown = library.where(_matches).toList();
    if (shown.isEmpty) {
      return [
        Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.lg),
          child: Text(l10n.skillsNoResults, key: const Key('skills-no-results'), style: Theme.of(context).textTheme.bodyMedium),
        ),
      ];
    }
    final groups = [
      ...kSkillGroups,
      ...{for (final s in shown) s.group}.where((g) => !kSkillGroups.contains(g)),
    ];
    return [
      for (final group in groups)
        if (shown.any((s) => s.group == group)) ...[
          _heading(context, l10n.skillsGroupHeading(skillGroupLabel(l10n, group), shown.where((s) => s.group == group).length)),
          for (final s in shown.where((s) => s.group == group)) _libraryRow(context, s, wide: wide),
        ],
    ];
  }

  Widget _filters(BuildContext context, List<SkillInfo> library) {
    final l10n = context.l10n;
    final present = {for (final s in library) s.group};
    final groups = ['all', ...kSkillGroups.where(present.contains)];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        AuraTextField(
          controller: _search,
          hintText: l10n.skillsSearchHint,
          prefixIcon: Icons.search,
          onChanged: (v) => setState(() => _query = v),
        ),
        const SizedBox(height: AuraSpacing.md),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(
            children: [
              for (final g in groups)
                Padding(
                  padding: const EdgeInsetsDirectional.only(end: AuraSpacing.sm),
                  child: ChoiceChip(
                    key: Key('skills-group-$g'),
                    label: Text(g == 'all' ? l10n.skillsGroupAll : skillGroupLabel(l10n, g)),
                    selected: _group == g,
                    onSelected: (_) => setState(() => _group = g),
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }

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
        data: (o) => LayoutBuilder(builder: (context, box) {
          final wide = box.maxWidth >= _wide;
          final list = ListView(
            padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, AuraSpacing.lg, AuraSpacing.lg, 96),
            children: [
              Text(l10n.skillsLead, style: Theme.of(context).textTheme.bodySmall),
              const SizedBox(height: AuraSpacing.md),
              _filters(context, o.library),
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
              ..._library(context, o.library, wide: wide),
              _heading(context, l10n.skillsApprovedHeading),
              if (o.approved.isEmpty)
                Text(
                  l10n.skillsApprovedEmpty,
                  key: const Key('skills-approved-empty'),
                  style: Theme.of(context).textTheme.bodyMedium,
                ),
              for (final s in o.approved) _skillRow(context, s, removable: true),
            ],
          );
          if (!wide) return list;
          final selected = _selected ?? (o.library.isEmpty ? null : o.library.first);
          return Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(child: list),
              if (selected != null)
                Container(
                  width: 360,
                  padding: const EdgeInsets.all(AuraSpacing.xl),
                  decoration: BoxDecoration(
                    color: palette.surface,
                    border: BorderDirectional(start: BorderSide(color: palette.border)),
                  ),
                  child: SingleChildScrollView(child: SkillDetailView(skill: selected)),
                ),
            ],
          );
        }),
      ),
    );
  }
}
