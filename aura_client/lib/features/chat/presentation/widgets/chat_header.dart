import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/features/workspaces/presentation/share_with_team_button.dart';
import 'package:aura_client/core/ai/ai_router/aura_ai_router.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/features/chat/data/active_agent.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';

import 'chat_header_action_button.dart';
import 'chat_files_widgets.dart';
import 'chat_header_overflow_menu.dart';
import 'chat_settings_sheet.dart';
import 'chat_sync_indicator.dart';
import 'context_meter.dart';
import 'package:aura_client/l10n/l10n.dart';

class ChatHeader extends ConsumerWidget {
  final bool isMobile;
  final VoidCallback onOpenDrawer;

  /// Whether the session details panel is open; only read when [onToggleInspector] is set.
  final bool inspectorOpen;

  /// Opens or closes the session details panel. Null where the window has no room for it, and
  /// then no button is shown.
  final VoidCallback? onToggleInspector;

  const ChatHeader({
    super.key,
    required this.isMobile,
    required this.onOpenDrawer,
    this.inspectorOpen = false,
    this.onToggleInspector,
    this.settingsConversationId,
  });

  /// The conversation whose settings the header's settings button opens. Null in an empty chat,
  /// where the same settings sit as chips above the message box, and then no button is shown.
  final String? settingsConversationId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);

    return Container(
      padding: EdgeInsets.symmetric(
        horizontal: isMobile ? AuraSpacing.md : AuraSpacing.xl,
        vertical: AuraSpacing.lg,
      ),
      decoration: BoxDecoration(border: Border(bottom: BorderSide(color: palette.border, width: 1))),
      child: Row(
        children: [
          if (isMobile) ...[
            // The app's side menu, on a phone (it renders nothing elsewhere); the conversation
            // list, with search, pins and the archive, keeps its own button beside it.
            const SideMenuButton(),
            ChatHeaderActionButton(
              icon: SideMenuScope.maybeOf(context) == null ? Icons.menu : Icons.forum_outlined,
              color: palette.textPrimary,
              tooltip: context.l10n.chatOpenSessions,
              onPressed: onOpenDrawer,
            ),
            const SizedBox(width: AuraSpacing.xs),
          ],
          _HeaderAvatar(palette: palette),
          const SizedBox(width: AuraSpacing.sm),
          // No persona picker (ADR-079): the server picks the agent for each message, and the
          // reply says who answered.
          if (isMobile)
            Expanded(
              // Once the chat has started: the agent that answered last on the first line, and the
              // model and repository on the second (tap to change them). A new chat shows them as
              // chips above the box.
              child: settingsConversationId == null
                  ? const SizedBox.shrink()
                  : _MobileTitle(conversationId: settingsConversationId!),
            )
          else
            Expanded(
              child: _DesktopTitle(
                palette: palette,
                status: ref.watch(aiRouterStatusProvider),
                conversationId: settingsConversationId,
              ),
            ),
          // On a phone the second line of the title opens the same settings, and Share sits in the
          // more-menu, so the model's name has room.
          // ADR-082: the chat's files, and the sheet to see or remove them. Nothing without any.
          if (settingsConversationId case final id?) ChatFilesButton(conversationId: id, compact: isMobile),
          // How full the last reply's context was (2026-12-20); nothing until a reply reports it.
          if (settingsConversationId case final id?) ContextMeterButton(conversationId: id, compact: isMobile),
          if (!isMobile)
            if (settingsConversationId case final id?) ChatSettingsButton(conversationId: id),
          if (isMobile) ...[
            const SizedBox(width: AuraSpacing.xs),
            const ChatHeaderOverflowMenu(withShare: true),
          ] else ...[
            const ShareWithTeamButton(),
            ChatHeaderActionButton(
              icon: Icons.psychology_outlined,
              color: palette.warning,
              tooltip: context.l10n.memoryTitle,
              onPressed: () => context.go('/memory'),
            ),
            if (chatHeaderShowsLiveVoice()) ...[
              const SizedBox(width: AuraSpacing.xs),
              ChatHeaderActionButton(
                icon: Icons.graphic_eq,
                color: palette.brand,
                tooltip: context.l10n.chatLiveVoice,
                onPressed: () => context.push('/voice'),
              ),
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
          ],
          const SizedBox(width: AuraSpacing.xs),
          ChatSyncIndicator(isMobile: isMobile),
        ],
      ),
    );
  }
}

/// A phone's chat title: the agent that answered the latest reply, then the chat's model and
/// repository.
class _MobileTitle extends ConsumerWidget {
  const _MobileTitle({required this.conversationId});

  final String conversationId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final messages = ref.watch(chatMessagesStreamProvider(conversationId)).value ?? const <Message>[];
    final agent = latestAnsweringAgent(messages);
    final label = agent == null ? personaDisplay(kAutoAgentId).$1 : answeringAgentDisplay(agent).$1;
    return Column(
      key: const ValueKey('chat-mobile-title'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          label,
          key: const ValueKey('chat-mobile-title-agent'),
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600, color: palette.textPrimary),
        ),
        ChatSettingsSubtitle(conversationId: conversationId),
      ],
    );
  }
}

/// The agent that answered the newest reply in [messages]: the one a reply after approval carries
/// on, the lead the server picked, or the persona it resolved to. Null when none says.
String? latestAnsweringAgent(List<Message> messages) {
  Message? latest;
  for (final m in messages) {
    if (m.role != 'assistant') continue;
    if (latest == null || m.createdAt.isAfter(latest.createdAt)) latest = m;
  }
  if (latest == null) return null;
  final meta = TurnMeta.decode(latest.turnMetaJson);
  final agent = meta.continuesAgent ?? meta.route?.lead ?? meta.resolvedAgent ?? latest.agentId;
  return agent == null || agent.isEmpty || agent == kAutoAgentId ? null : agent;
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

class _DesktopTitle extends StatelessWidget {
  final AuraPalette palette;
  final AIRouterStatus status;

  /// When set, the second line names this chat's model and repository (tap to change them)
  /// instead of the router's live status.
  final String? conversationId;

  const _DesktopTitle({required this.palette, required this.status, this.conversationId});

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
            if (conversationId case final id?)
              Flexible(child: ChatSettingsSubtitle(conversationId: id, fontSize: 11))
            else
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
