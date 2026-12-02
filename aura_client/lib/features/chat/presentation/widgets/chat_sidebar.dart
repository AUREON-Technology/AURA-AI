import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/ai_router/aura_ai_router.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';

import '../../data/chat_repository.dart';
import '../chat_view_model.dart';
import 'persona_picker.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The short tail of a session id, for the one place an id is still shown (a conversation with no
/// message of the user's own yet). The id's last `_` segment, at most five characters: it used to
/// be `substring(0, 5)`, which throws on a segment shorter than that.
String shortSessionId(String session) {
  final tail = session.split('_').last;
  return tail.length <= 5 ? tail : tail.substring(0, 5);
}

/// The conversation list: New chat, a search over titles, and every conversation with its own
/// Delete (audit F2). Built lazily as slivers, with all titles from one query (F7), so a long
/// history costs only the rows on screen.
class ChatSidebar extends ConsumerStatefulWidget {
  final String activeSessionId;
  final AsyncValue<List<String>> sessionsAsync;
  final bool isMobile;

  const ChatSidebar({
    super.key,
    required this.activeSessionId,
    required this.sessionsAsync,
    required this.isMobile,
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

  String _label(BuildContext context, String session, Map<String, String?> titles) {
    if (session == 'default_session') return context.l10n.chatDefaultSession;
    // A conversation is known by its first message; the id is the last resort.
    return titles[session] ?? context.l10n.chatSessionLabel(shortSessionId(session));
  }

  void _delete(BuildContext context, String session) {
    final vm = ref.read(chatViewModelProvider.notifier);
    final wasActive = session == widget.activeSessionId;
    // Off the session at once when it is the open one; the delete itself waits out the Undo
    // window (F-34). Any other row is only hidden until then.
    if (wasActive) vm.startNewSession();
    deleteWithUndo(
      context,
      ref,
      key: chatSessionUndoKey(session),
      message: context.l10n.chatConversationDeleted,
      commit: () => vm.deleteSession(session),
      onUndo: wasActive ? () => vm.selectSession(session) : null,
    );
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final chat = ref.watch(chatViewModelProvider);
    final vm = ref.read(chatViewModelProvider.notifier);
    final titles = ref.watch(conversationTitlesProvider).value ?? const <String, String?>{};
    final offline = ref.watch(aiRouterStatusProvider).isOffline;
    final headerStyle = TextStyle(
      color: palette.textSecondary,
      fontSize: 11,
      fontWeight: FontWeight.bold,
      letterSpacing: 1.2,
    );

    return Container(
      width: 260,
      color: palette.background,
      padding: const EdgeInsets.symmetric(
        horizontal: AuraSpacing.lg,
        vertical: AuraSpacing.xl,
      ),
      child: CustomScrollView(
        slivers: [
          SliverToBoxAdapter(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                AuraButton(
                  label: l10n.chatNewSession,
                  icon: Icons.add,
                  expand: true,
                  onPressed: () {
                    vm.startNewSession();
                    if (widget.isMobile) Navigator.pop(context);
                  },
                ),
                const SizedBox(height: AuraSpacing.lg),
                AuraTextField(
                  key: const ValueKey('chat-sidebar-search'),
                  controller: _search,
                  hintText: l10n.chatSearchConversations,
                  prefixIcon: Icons.search,
                  textInputAction: TextInputAction.search,
                  onChanged: (value) => setState(() => _query = value.trim().toLowerCase()),
                ),
                const SizedBox(height: AuraSpacing.xl),
                Text(l10n.chatSessionsHeader, style: headerStyle),
                const SizedBox(height: AuraSpacing.md),
              ],
            ),
          ),
          ...widget.sessionsAsync.when(
            data: (sessions) {
              final all = sessions.contains('default_session') ? sessions : ['default_session', ...sessions];
              final shown = _query.isEmpty
                  ? all
                  : all.where((s) => _label(context, s, titles).toLowerCase().contains(_query)).toList();
              if (shown.isEmpty) {
                return [
                  SliverToBoxAdapter(
                    child: Text(
                      l10n.chatNoConversationMatches,
                      style: TextStyle(fontSize: 12, color: palette.textSecondary),
                    ),
                  ),
                ];
              }
              return [
                SliverList.builder(
                  itemCount: shown.length,
                  itemBuilder: (context, index) {
                    final session = shown[index];
                    final label = _label(context, session, titles);
                    return Padding(
                      padding: const EdgeInsets.only(bottom: 6.0),
                      child: AuraSelectTile(
                        icon: Icons.chat_bubble_outline,
                        title: label,
                        selected: session == widget.activeSessionId,
                        trailing: session == 'default_session'
                            ? null
                            : IconButton(
                                key: ValueKey('chat-delete-$session'),
                                icon: Icon(Icons.delete_outline, size: 16, color: palette.textDisabled),
                                tooltip: l10n.chatDeleteConversation,
                                onPressed: () => _delete(context, session),
                              ),
                        onTap: () {
                          vm.selectSession(session);
                          if (widget.isMobile) Navigator.pop(context);
                        },
                      ),
                    );
                  },
                ),
              ];
            },
            loading: () => const [
              SliverToBoxAdapter(
                child: Center(
                  child: Padding(
                    padding: EdgeInsets.all(8.0),
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                ),
              ),
            ],
            error: (err, _) => [
              SliverToBoxAdapter(
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 8.0),
                  child: AuraFailureView(failure: AuraFailure.from(err), compact: true),
                ),
              ),
            ],
          ),
          if (widget.isMobile)
            SliverToBoxAdapter(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Divider(color: palette.border, height: 32),
                  Text(l10n.chatActivePersonaHeader, style: headerStyle),
                  const SizedBox(height: AuraSpacing.md),
                  const PersonaChip(),
                  const SizedBox(height: AuraSpacing.md),
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          l10n.chatUseKnowledge,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(fontSize: 12, color: palette.textSecondary),
                        ),
                      ),
                      Switch(
                        value: chat.useRag,
                        activeTrackColor: palette.brand,
                        onChanged: vm.setUseRag,
                      ),
                    ],
                  ),
                ],
              ),
            ),
          // Routing is an internal detail while it works; it earns a place only when the server
          // cannot be reached, which is when the user needs to know (audit F5).
          if (offline)
            SliverToBoxAdapter(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Divider(color: palette.border, height: 32),
                  Text(l10n.chatRoutingHeader, style: headerStyle),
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
        ],
      ),
    );
  }
}
