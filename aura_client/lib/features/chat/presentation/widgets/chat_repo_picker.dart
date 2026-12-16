/// The GitHub repository one chat works with, for engineering work (`chat_repo_choice.dart`): the
/// Repository chip above the message box, and the sheet it opens.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_repo_choice.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/engineering/presentation/cloud_repo_picker.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Shows the chosen repository's name, or "Repository" when none is chosen, and opens
/// [showChatRepoSheet].
class ChatRepoChip extends ConsumerWidget {
  const ChatRepoChip({super.key, required this.conversationId, this.enabled = true});

  final String conversationId;
  final bool enabled;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final repo = ref.watch(chatRepoChoiceProvider(conversationId));
    return Tooltip(
      message: repo ?? l10n.chatRepoChipTooltip,
      child: ActionChip(
        key: const Key('chat-repo-chip'),
        avatar: Icon(Icons.folder_outlined, size: 16, color: repo == null ? palette.textSecondary : palette.brand),
        label: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 140),
          // A repository name is Latin text: it reads left to right in an Arabic app too.
          child: Text(
            repo == null ? l10n.chatRepoChip : repoShortName(repo),
            textDirection: repo == null ? null : TextDirection.ltr,
            overflow: TextOverflow.ellipsis,
            maxLines: 1,
          ),
        ),
        onPressed: enabled ? () => showChatRepoSheet(context, conversationId) : null,
      ),
    );
  }
}

Future<void> showChatRepoSheet(BuildContext context, String conversationId) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (_) => ChatRepoSheet(conversationId: conversationId),
  );
}

/// "No repository", then the repositories the person's own GitHub can reach (with Connect GitHub
/// when none is linked). Picking one saves it for this chat and closes the sheet.
class ChatRepoSheet extends ConsumerWidget {
  const ChatRepoSheet({super.key, required this.conversationId});

  final String conversationId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final repo = ref.watch(chatRepoChoiceProvider(conversationId));
    final notifier = ref.read(chatRepoChoiceProvider(conversationId).notifier);

    void pick(String? next) {
      notifier.choose(next);
      Navigator.of(context).maybePop();
    }

    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.8),
        child: SingleChildScrollView(
          key: const Key('chat-repo-sheet'),
          padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                l10n.chatRepoSheetTitle,
                style: TextStyle(fontSize: 17, fontWeight: FontWeight.w600, color: palette.textPrimary),
              ),
              const SizedBox(height: AuraSpacing.xs),
              Text(l10n.chatRepoSheetNote, style: TextStyle(fontSize: 13, color: palette.textSecondary)),
              const SizedBox(height: AuraSpacing.sm),
              ListTile(
                key: const Key('chat-repo-none'),
                dense: true,
                contentPadding: EdgeInsets.zero,
                leading: Icon(
                  repo == null ? Icons.radio_button_checked : Icons.radio_button_unchecked,
                  color: repo == null ? palette.brand : palette.textSecondary,
                  size: 20,
                ),
                title: Text(l10n.chatRepoNone),
                onTap: () => pick(null),
              ),
              CloudRepoPicker(selected: repo, onSelected: pick),
            ],
          ),
        ),
      ),
    );
  }
}
