import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/ai_router/aura_ai_router.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../chat_view_model.dart';
import 'chats_list_view.dart';

export 'chats_list_view.dart'
    show ChatsListRow, RenameConversationDialog, chatStatusBadge, conversationLabel, shortSessionId;

/// The chat list beside the chat on a wide window: a search over the names, then every chat
/// ([ChatsListView]), with a New chat pill floating at the bottom. On a phone the side menu holds the
/// same list.
class ChatSidebar extends ConsumerStatefulWidget {
  final String activeSessionId;
  final AsyncValue<List<String>> sessionsAsync;

  const ChatSidebar({
    super.key,
    required this.activeSessionId,
    required this.sessionsAsync,
  });

  @override
  ConsumerState<ChatSidebar> createState() => _ChatSidebarState();
}

class _ChatSidebarState extends ConsumerState<ChatSidebar> {
  final _search = TextEditingController();
  String _query = '';

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final vm = ref.read(chatViewModelProvider.notifier);
    final offline = ref.watch(aiRouterStatusProvider).isOffline;

    final list = ChatsListView(
      sessions: widget.sessionsAsync,
      activeSessionId: widget.activeSessionId,
      query: _query,
      leading: [
        SliverToBoxAdapter(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Semantics(
                header: true,
                child: Text(
                  l10n.chatsListTitle,
                  key: const ValueKey('chats-list-title'),
                  style: Theme.of(context).textTheme.titleMedium?.copyWith(
                        color: palette.textPrimary,
                        fontWeight: FontWeight.w700,
                      ),
                ),
              ),
              const SizedBox(height: AuraSpacing.md),
              AuraTextField(
                key: const ValueKey('chat-sidebar-search'),
                controller: _search,
                hintText: l10n.chatSearchConversations,
                prefixIcon: Icons.search,
                textInputAction: TextInputAction.search,
                onChanged: (value) => setState(() => _query = value.trim().toLowerCase()),
              ),
              const SizedBox(height: AuraSpacing.xl),
            ],
          ),
        ),
      ],
      trailing: [
        // Routing is an internal detail while it works; it earns a place only when the server
        // cannot be reached, which is when the user needs to know (audit F5).
        if (offline)
          SliverToBoxAdapter(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Divider(color: palette.border, height: 32),
                Text(
                  l10n.chatRoutingHeader,
                  style: TextStyle(
                    color: palette.textSecondary,
                    fontSize: 11,
                    fontWeight: FontWeight.w600,
                    letterSpacing: 1.2,
                  ),
                ),
                const SizedBox(height: AuraSpacing.md),
                Row(
                  children: [
                    Text(l10n.chatAiEngine, style: TextStyle(fontSize: 12, color: palette.textSecondary)),
                    const SizedBox(width: AuraSpacing.sm),
                    Expanded(
                      child: Text(
                        l10n.chatEngineUnreachable,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        textAlign: TextAlign.end,
                        style: TextStyle(fontSize: 12, color: palette.danger),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        // Room under the last row, so the New chat pill never covers it.
        const SliverToBoxAdapter(child: SizedBox(height: ChatsListNewChatButton.reservedHeight)),
      ],
    );

    return Container(
      width: 260,
      color: palette.background,
      child: SafeArea(
        child: Stack(
          children: [
            Padding(
              padding: const EdgeInsetsDirectional.fromSTEB(
                AuraSpacing.lg,
                AuraSpacing.xl,
                AuraSpacing.lg,
                0,
              ),
              child: list,
            ),
            PositionedDirectional(
              end: AuraSpacing.lg,
              bottom: AuraSpacing.lg,
              child: ChatsListNewChatButton(onPressed: vm.startNewSession),
            ),
          ],
        ),
      ),
    );
  }
}

/// The Chats list's New chat button: a filled pill in the accent colour with dark text (Material's
/// primary on primary, which the contrast test holds to AA), floating at the list's bottom end.
class ChatsListNewChatButton extends StatelessWidget {
  const ChatsListNewChatButton({super.key, required this.onPressed});

  final VoidCallback onPressed;

  /// The space the list leaves under its last row for this button.
  static const double reservedHeight = 88;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(AuraRadius.pill),
        boxShadow: [
          BoxShadow(color: palette.brand.withValues(alpha: 0.35), blurRadius: 24, offset: const Offset(0, 6)),
        ],
      ),
      child: FilledButton.icon(
        key: const ValueKey('chats-list-new-chat'),
        onPressed: onPressed,
        icon: const Icon(Icons.add, size: 20),
        label: Text(context.l10n.chatsListNewChat),
        style: FilledButton.styleFrom(
          backgroundColor: palette.brand,
          foregroundColor: palette.onBrand,
          shape: const StadiumBorder(),
          minimumSize: const Size(0, 52),
          padding: const EdgeInsetsDirectional.symmetric(horizontal: AuraSpacing.xl),
          textStyle: const TextStyle(fontSize: 15, fontWeight: FontWeight.w600),
        ),
      ),
    );
  }
}
