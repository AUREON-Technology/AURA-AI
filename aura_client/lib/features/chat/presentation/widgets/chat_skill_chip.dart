// The skill the person picked for this chat (2026-12-21), shown above the message box while it is
// on. Remove lets AURA pick a skill again from the next message.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_skill_choice.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

class ChatSkillChip extends ConsumerWidget {
  const ChatSkillChip({super.key, required this.conversationId, this.enabled = true});

  final String conversationId;
  final bool enabled;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final skill = ref.watch(chatSkillChoiceProvider(conversationId));
    if (skill == null) return const SizedBox.shrink();
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final name = skill.label(Localizations.localeOf(context).languageCode);
    return Padding(
      padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
      child: Wrap(
        spacing: AuraSpacing.sm,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          InputChip(
            key: const Key('chat-skill-chip'),
            avatar: Icon(Icons.auto_awesome_outlined, size: 16, color: palette.brandOnSurfaceText),
            label: Text(l10n.skillChipLabel(name)),
            labelStyle: Theme.of(context).textTheme.labelMedium?.copyWith(color: palette.textPrimary),
            backgroundColor: palette.brand.withValues(alpha: 0.15),
            side: BorderSide(color: palette.brand),
            shape: const StadiumBorder(),
            deleteIconColor: palette.textPrimary,
            deleteButtonTooltipMessage: l10n.skillChipRemove,
            onDeleted: enabled
                ? () => ref.read(chatSkillChoiceProvider(conversationId).notifier).choose(null)
                : null,
          ),
          Text(l10n.skillChipHint, style: Theme.of(context).textTheme.bodySmall),
        ],
      ),
    );
  }
}
