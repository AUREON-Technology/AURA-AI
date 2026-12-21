// One skill's details (2026-12-21): what it does, which agents it works with, and Use this skill,
// which keeps it on for a chat until the person removes it (`chat_skill_choice.dart`). A sheet on
// a phone; the side panel of the Skills page on a wide window.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/chat_skill_choice.dart';
import 'package:aura_client/core/ai/skills_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/skills/presentation/skill_labels.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Puts [skill] on a chat: a fresh one when [newChat], else the open one. Then opens the chat.
Future<void> useSkill(BuildContext context, WidgetRef ref, SkillInfo skill, {required bool newChat}) async {
  if (newChat) ref.read(chatViewModelProvider.notifier).startNewSession();
  final conversationId = ref.read(activeConversationIdProvider);
  await ref
      .read(chatSkillChoiceProvider(conversationId).notifier)
      .choose(PickedSkill(id: skill.id, name: skill.name, nameAr: skill.nameAr));
  if (!context.mounted) return;
  AuraSnackbar.show(
    context,
    message: context.l10n.skillPicked(skill.displayName(skillLanguage(context))),
    kind: AuraSnackbarKind.success,
  );
  final navigator = Navigator.of(context);
  if (navigator.canPop()) navigator.pop();
  if (context.mounted) context.go('/chat');
}

Future<void> showSkillDetailSheet(BuildContext context, SkillInfo skill) => showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      backgroundColor: AuraPalette.of(context).surface,
      builder: (_) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(AuraSpacing.xl, 0, AuraSpacing.xl, AuraSpacing.xl),
          child: SkillDetailView(skill: skill),
        ),
      ),
    );

class SkillDetailView extends ConsumerWidget {
  const SkillDetailView({super.key, required this.skill});

  final SkillInfo skill;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final theme = Theme.of(context).textTheme;
    final lang = skillLanguage(context);
    return Column(
      key: Key('skill-detail-${skill.id}'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            CircleAvatar(
              radius: 22,
              backgroundColor: palette.brandOnSurfaceText.withValues(alpha: 0.12),
              child: Icon(skillGroupIcon(skill.group), size: 20, color: palette.brandOnSurfaceText),
            ),
            const SizedBox(width: AuraSpacing.md),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(skill.displayName(lang), style: theme.titleLarge),
                  const SizedBox(height: AuraSpacing.xs),
                  Text(
                    skill.approved
                        ? l10n.skillProposalSource(skill.source)
                        : l10n.skillDetailMeta(skillGroupLabel(l10n, skill.group)),
                    style: theme.bodySmall,
                  ),
                ],
              ),
            ),
          ],
        ),
        const SizedBox(height: AuraSpacing.lg),
        Text(skill.displayDescription(lang), style: theme.bodyMedium?.copyWith(color: palette.textPrimary)),
        const SizedBox(height: AuraSpacing.lg),
        Text(skillWorksWith(context, skill.agents), style: theme.bodySmall),
        const SizedBox(height: AuraSpacing.xl),
        AuraButton(
          key: Key('skill-use-new-${skill.id}'),
          label: l10n.skillUseInNewChat,
          icon: Icons.add_comment_outlined,
          expand: true,
          onPressed: () => useSkill(context, ref, skill, newChat: true),
        ),
        const SizedBox(height: AuraSpacing.md),
        AuraButton(
          key: Key('skill-use-here-${skill.id}'),
          label: l10n.skillUseHere,
          variant: AuraButtonVariant.secondary,
          expand: true,
          onPressed: () => useSkill(context, ref, skill, newChat: false),
        ),
      ],
    );
  }
}
