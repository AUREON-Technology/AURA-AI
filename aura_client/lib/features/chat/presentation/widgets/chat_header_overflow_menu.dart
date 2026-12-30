import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_files/chat_files.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/workspaces/active_workspace.dart';
import 'package:aura_client/features/workspaces/presentation/share_with_team_button.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'chat_files_widgets.dart';
import 'chat_header_action_button.dart';
import 'context_meter.dart';
import 'conversation_session_sheets.dart' show showExportSheet;

/// The three dots of a chat's top bar: how full its context is, the files it holds, Share with the
/// team and Export. A row shows only when there is something behind it.
class ChatHeaderOverflowMenu extends ConsumerWidget {
  const ChatHeaderOverflowMenu({super.key, required this.conversationId});

  final String conversationId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final team = ref.watch(activeWorkspaceProvider)?.isTeam ?? false;
    final percent = ref.watch(chatContextProvider(conversationId))?.percent;
    final files = ref.watch(chatFilesProvider(conversationId)).value?.files.length ?? 0;
    return MenuAnchor(
      builder: (context, controller, child) => ChatHeaderActionButton(
        key: const ValueKey('chat-more-button'),
        icon: Icons.more_vert,
        color: palette.textPrimary,
        tooltip: l10n.moreOptions,
        onPressed: () => controller.isOpen ? controller.close() : controller.open(),
      ),
      menuChildren: [
        if (percent != null)
          MenuItemButton(
            key: const ValueKey('chat-more-context'),
            leadingIcon: const Icon(Icons.donut_large, size: 18),
            onPressed: () => showContextMeterSheet(context, conversationId),
            child: Text(l10n.chatMoreContext(percent)),
          ),
        if (files > 0)
          MenuItemButton(
            key: const ValueKey('chat-more-files'),
            leadingIcon: const Icon(Icons.attach_file, size: 18),
            onPressed: () => showChatFilesSheet(context, conversationId),
            child: Text(l10n.chatMoreFiles(files)),
          ),
        if (team)
          MenuItemButton(
            key: const Key('share-with-team-menu'),
            leadingIcon: const Icon(Icons.ios_share, size: 18),
            onPressed: () => shareChatWithTeam(context, ref, conversationId),
            child: Text(l10n.shareWithTeam),
          ),
        MenuItemButton(
          key: const ValueKey('chat-more-export'),
          leadingIcon: const Icon(Icons.download_outlined, size: 18),
          onPressed: () => showExportSheet(context, conversationId),
          child: Text(l10n.chatExportMenuItem),
        ),
      ],
    );
  }
}
