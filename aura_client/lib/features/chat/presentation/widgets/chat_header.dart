import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/ai_router/aura_ai_router.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../chat_view_model.dart';
import 'chat_header_action_button.dart';
import 'chat_header_overflow_menu.dart';
import 'chat_sync_indicator.dart';
import 'chats_list_view.dart' show conversationLabel;
import 'context_meter.dart';

class ChatHeader extends ConsumerWidget {
  final bool isMobile;

  /// Whether the session details panel is open; only read when [onToggleInspector] is set.
  final bool inspectorOpen;

  /// Opens or closes the session details panel. Null where the window has no room for it, and
  /// then no button is shown.
  final VoidCallback? onToggleInspector;

  const ChatHeader({
    super.key,
    required this.isMobile,
    this.inspectorOpen = false,
    this.onToggleInspector,
    this.startedConversationId,
  });

  /// The chat this header names, once it has a message. Null in an empty chat, which has no name,
  /// files or context yet, so the bar holds the menu alone.
  final String? startedConversationId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final id = startedConversationId;

    return Container(
      padding: EdgeInsets.symmetric(
        horizontal: isMobile ? AuraSpacing.md : AuraSpacing.xl,
        vertical: isMobile ? AuraSpacing.sm : AuraSpacing.lg,
      ),
      decoration: isMobile && id == null
          ? null
          : BoxDecoration(border: Border(bottom: BorderSide(color: palette.border, width: 1))),
      child: Row(
        children: [
          if (isMobile)
            // The app's side menu, which holds every chat (it renders nothing off a phone).
            const SideMenuButton()
          else
            _HeaderAvatar(palette: palette),
          const SizedBox(width: AuraSpacing.sm),
          // Who answered is said on each reply, and the box says who answers next.
          Expanded(
            child: id != null
                ? _ChatTitle(conversationId: id, large: !isMobile)
                : isMobile
                    ? const SizedBox.shrink()
                    : _DesktopTitle(palette: palette, status: ref.watch(aiRouterStatusProvider)),
          ),
          if (id != null) ...[
            // How full the last reply's context was, only once that matters; otherwise under the
            // three dots.
            ContextMeterButton(conversationId: id, compact: isMobile, onlyWhenNearlyFull: true),
            if (isMobile)
              ChatHeaderActionButton(
                key: const ValueKey('chat-header-new'),
                icon: Icons.edit_square,
                color: palette.textPrimary,
                tooltip: context.l10n.sideMenuNewChat,
                onPressed: () => ref.read(chatViewModelProvider.notifier).startNewSession(),
              ),
            const SizedBox(width: AuraSpacing.xs),
            ChatHeaderOverflowMenu(conversationId: id),
          ],
          if (onToggleInspector case final toggle?) ...[
            const SizedBox(width: AuraSpacing.xs),
            ChatHeaderActionButton(
              key: const ValueKey('chat-inspector-toggle'),
              icon: inspectorOpen ? Icons.view_sidebar : Icons.view_sidebar_outlined,
              color: inspectorOpen ? palette.brand : palette.textSecondary,
              tooltip: inspectorOpen ? context.l10n.chatInspectorHide : context.l10n.chatInspectorShow,
              onPressed: toggle,
            ),
          ],
          ChatSyncIndicator(isMobile: isMobile),
        ],
      ),
    );
  }
}

/// The chat's own name, as the side menu lists it.
class _ChatTitle extends ConsumerWidget {
  const _ChatTitle({required this.conversationId, required this.large});

  final String conversationId;
  final bool large;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final titles = ref.watch(conversationTitlesProvider).value;
    final settings = ref.watch(conversationSettingsProvider).value;
    // Until both are read, a chat could show under its id for a moment.
    if (titles == null || settings == null) return const SizedBox.shrink();
    final title = conversationLabel(context.l10n, conversationId, titles, settings);
    return Semantics(
      header: true,
      child: Text(
        title,
        key: const ValueKey('chat-title'),
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        textDirection: directionOfText(title),
        // The name follows its own letters, but the line starts where the app's does.
        textAlign: Directionality.of(context) == TextDirection.rtl ? TextAlign.right : TextAlign.left,
        style: TextStyle(
          fontSize: large ? 18 : 16,
          fontWeight: FontWeight.w600,
          color: AuraPalette.of(context).textPrimary,
        ),
      ),
    );
  }
}

class _HeaderAvatar extends StatelessWidget {
  final AuraPalette palette;

  const _HeaderAvatar({required this.palette});

  @override
  Widget build(BuildContext context) {
    return Container(
      width: 32,
      height: 32,
      decoration: BoxDecoration(borderRadius: BorderRadius.circular(AuraRadius.sm)),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(AuraRadius.sm),
        child: Image.asset(
          'assets/app_icon.png',
          fit: BoxFit.contain,
          errorBuilder: (_, _, _) => Icon(
            Icons.auto_awesome,
            size: 20,
            color: palette.brand,
          ),
        ),
      ),
    );
  }
}

/// The title of a wide window's empty chat: the product and the router's live status.
class _DesktopTitle extends StatelessWidget {
  final AuraPalette palette;
  final AIRouterStatus status;

  const _DesktopTitle({required this.palette, required this.status});

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          context.l10n.navCopilot,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold, color: palette.textPrimary),
        ),
        Row(
          children: [
            Container(
              width: 8,
              height: 8,
              decoration: BoxDecoration(
                color: status.isOffline ? palette.warning : palette.success,
                shape: BoxShape.circle,
              ),
            ),
            const SizedBox(width: 6),
            Expanded(
              child: Text(
                context.l10n.chatHeaderStatus(
                  status.activeModel,
                  status.status,
                  status.latencyMs.toStringAsFixed(0),
                ),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 11, color: palette.textSecondary),
              ),
            ),
          ],
        ),
      ],
    );
  }
}
