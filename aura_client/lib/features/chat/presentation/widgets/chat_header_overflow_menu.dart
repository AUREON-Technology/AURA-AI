import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/workspaces/active_workspace.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/workspaces/presentation/share_with_team_button.dart';

import 'package:aura_client/core/design_system/design_system.dart';

import 'chat_header_action_button.dart';
import 'package:aura_client/l10n/l10n.dart';

bool chatHeaderShowsLiveVoice() {
  return !kIsWeb &&
      (defaultTargetPlatform == TargetPlatform.android ||
          defaultTargetPlatform == TargetPlatform.iOS);
}

/// Compact more-menu for Memory / Live voice (and, on a phone, Share) on narrow chat headers.
class ChatHeaderOverflowMenu extends ConsumerWidget {
  const ChatHeaderOverflowMenu({super.key, this.withShare = false});

  /// Lists Share in the menu, for a phone's header where the Share button does not fit.
  final bool withShare;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final team = ref.watch(activeWorkspaceProvider)?.isTeam ?? false;
    return MenuAnchor(
      builder: (context, controller, child) {
        return ChatHeaderActionButton(
          icon: Icons.more_vert,
          color: palette.textPrimary,
          tooltip: context.l10n.moreOptions,
          onPressed: () {
            if (controller.isOpen) {
              controller.close();
            } else {
              controller.open();
            }
          },
        );
      },
      menuChildren: [
        if (withShare && team)
          MenuItemButton(
            key: const Key('share-with-team-menu'),
            leadingIcon: const Icon(Icons.ios_share, size: 18),
            onPressed: () => shareChatWithTeam(context, ref, ref.read(activeConversationIdProvider)),
            child: Text(context.l10n.shareWithTeam),
          ),
        MenuItemButton(
          onPressed: () => context.go('/memory'),
          child: Text(context.l10n.memoryTitle),
        ),
        if (chatHeaderShowsLiveVoice())
          MenuItemButton(
            onPressed: () => context.push('/voice'),
            child: Text(context.l10n.chatLiveVoice),
          ),
      ],
    );
  }
}
