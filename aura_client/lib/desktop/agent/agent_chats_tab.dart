/// The Agent panel's Chats tab: a new chat, and the Engineer chats grouped Today / Yesterday /
/// Earlier with a search, as the chat's own history list groups them (`groupChatHistory`).
/// Choosing one opens it in the chat beside the editor, which stays the one place a chat is drawn.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/desktop/agent/chat_history.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/l10n/l10n.dart';

class AgentChatsTab extends ConsumerStatefulWidget {
  const AgentChatsTab({super.key});

  @override
  ConsumerState<AgentChatsTab> createState() => _AgentChatsTabState();
}

class _AgentChatsTabState extends ConsumerState<AgentChatsTab> {
  String _query = '';

  String _heading(AppLocalizations l10n, ChatHistoryGroup group) => switch (group) {
        ChatHistoryGroup.today => l10n.chatHistoryToday,
        ChatHistoryGroup.yesterday => l10n.chatHistoryYesterday,
        ChatHistoryGroup.earlier => l10n.chatHistoryEarlier,
      };

  void _newChat() {
    ref.read(chatViewModelProvider.notifier).startNewSession();
    ref.read(layoutNotifierProvider.notifier).showChatPanel();
  }

  void _open(String sessionId) {
    ref.read(chatViewModelProvider.notifier).selectSession(sessionId);
    ref.read(layoutNotifierProvider.notifier).showChatPanel();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final sessions = ref.watch(engineerSessionsProvider).asData?.value ?? const <EngineerSession>[];
    final groups = groupChatHistory(sessions, now: DateTime.now(), query: _query);
    final activeId = ref.watch(activeConversationIdProvider);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(AuraSpacing.sm, AuraSpacing.xs, AuraSpacing.sm, 0),
          child: Align(
            alignment: AlignmentDirectional.centerStart,
            child: TextButton.icon(
              key: const ValueKey('ide-agent-new-chat'),
              icon: const Icon(Icons.add_comment_outlined, size: 16),
              label: Text(l10n.chatPanelNew),
              onPressed: _newChat,
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: AuraSpacing.xs),
          child: TextField(
            key: const ValueKey('ide-agent-chats-search'),
            decoration: InputDecoration(
              hintText: l10n.chatHistorySearchHint,
              prefixIcon: const Icon(Icons.search, size: 18),
              isDense: true,
            ),
            onChanged: (value) => setState(() => _query = value),
          ),
        ),
        Expanded(
          child: groups.isEmpty
              ? Padding(
                  padding: const EdgeInsets.all(AuraSpacing.md),
                  child: Text(
                    _query.trim().isEmpty ? l10n.chatHistoryEmpty : l10n.chatHistoryNoMatch,
                    key: const ValueKey('ide-agent-chats-empty'),
                    style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
                  ),
                )
              : ListView(
                  key: const ValueKey('ide-agent-chats-list'),
                  padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.xs),
                  children: [
                    for (final entry in groups.entries) ...[
                      Padding(
                        padding: const EdgeInsetsDirectional.only(
                          start: AuraSpacing.sm,
                          top: AuraSpacing.sm,
                          bottom: 2,
                        ),
                        child: Semantics(
                          header: true,
                          child: Text(
                            _heading(l10n, entry.key),
                            style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: palette.textSecondary),
                          ),
                        ),
                      ),
                      for (final session in entry.value)
                        Builder(builder: (context) {
                          final title = (session.title == null || session.title!.trim().isEmpty)
                              ? l10n.chatHistoryUntitled
                              : session.title!;
                          return ListTile(
                            key: ValueKey('ide-agent-chat-${session.id}'),
                            dense: true,
                            visualDensity: VisualDensity.compact,
                            selected: session.id == activeId,
                            leading: const Icon(Icons.chat_bubble_outline, size: 16),
                            minLeadingWidth: 16,
                            title: Text(
                              title,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              textDirection: directionOfText(title),
                            ),
                            onTap: () => _open(session.id),
                          );
                        }),
                    ],
                  ],
                ),
        ),
      ],
    );
  }
}
