/// The IDE chat panel's history: Engineer chats grouped Today / Yesterday / Earlier, with search
/// (spec 2026-12-04 s.6, "Chat"). Replaces the old "Task xxxxx" popup.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/l10n/l10n.dart';

enum ChatHistoryGroup { today, yesterday, earlier }

/// [sessions] bucketed by the calendar day of their last activity (in [now]'s zone), newest first
/// inside each bucket. A non-blank [query] keeps only chats whose title contains it, ignoring
/// case; chats without a title never match a query. Empty buckets are left out.
Map<ChatHistoryGroup, List<EngineerSession>> groupChatHistory(
  List<EngineerSession> sessions, {
  required DateTime now,
  String query = '',
}) {
  final needle = query.trim().toLowerCase();
  final startOfToday = DateTime(now.year, now.month, now.day);
  final startOfYesterday = DateTime(now.year, now.month, now.day - 1);
  final kept = [
    for (final s in sessions)
      if (needle.isEmpty || (s.title ?? '').toLowerCase().contains(needle)) s,
  ]..sort((a, b) => b.updatedAt.compareTo(a.updatedAt));
  final out = <ChatHistoryGroup, List<EngineerSession>>{};
  for (final s in kept) {
    final at = s.updatedAt.toLocal();
    final group = !at.isBefore(startOfToday)
        ? ChatHistoryGroup.today
        : !at.isBefore(startOfYesterday)
            ? ChatHistoryGroup.yesterday
            : ChatHistoryGroup.earlier;
    out.putIfAbsent(group, () => []).add(s);
  }
  return out;
}

/// The header's history button: opens a searchable list; choosing a row switches to that chat.
class ChatHistoryButton extends ConsumerWidget {
  const ChatHistoryButton({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    return IconButton(
      key: const Key('chat-history-button'),
      tooltip: context.l10n.chatPanelHistory,
      icon: Icon(Icons.history, size: 18, color: palette.textSecondary),
      visualDensity: VisualDensity.compact,
      onPressed: () => showDialog<void>(
        context: context,
        builder: (_) => UncontrolledProviderScope(
          container: ProviderScope.containerOf(context),
          child: const _ChatHistoryDialog(),
        ),
      ),
    );
  }
}

class _ChatHistoryDialog extends ConsumerStatefulWidget {
  const _ChatHistoryDialog();

  @override
  ConsumerState<_ChatHistoryDialog> createState() => _ChatHistoryDialogState();
}

class _ChatHistoryDialogState extends ConsumerState<_ChatHistoryDialog> {
  String _query = '';

  String _heading(BuildContext context, ChatHistoryGroup g) => switch (g) {
        ChatHistoryGroup.today => context.l10n.chatHistoryToday,
        ChatHistoryGroup.yesterday => context.l10n.chatHistoryYesterday,
        ChatHistoryGroup.earlier => context.l10n.chatHistoryEarlier,
      };

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final sessions = ref.watch(engineerSessionsProvider).asData?.value ?? const <EngineerSession>[];
    final groups = groupChatHistory(sessions, now: DateTime.now(), query: _query);
    final activeId = ref.watch(activeConversationIdProvider);

    return Dialog(
      backgroundColor: palette.panel,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 420, maxHeight: 520),
        child: Padding(
          padding: const EdgeInsets.all(AuraSpacing.md),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              TextField(
                key: const Key('chat-history-search'),
                autofocus: true,
                decoration: InputDecoration(
                  hintText: l10n.chatHistorySearchHint,
                  prefixIcon: const Icon(Icons.search, size: 18),
                  isDense: true,
                ),
                onChanged: (v) => setState(() => _query = v),
              ),
              const SizedBox(height: AuraSpacing.sm),
              Flexible(
                child: groups.isEmpty
                    ? Padding(
                        padding: const EdgeInsets.all(AuraSpacing.lg),
                        child: Text(
                          _query.trim().isEmpty ? l10n.chatHistoryEmpty : l10n.chatHistoryNoMatch,
                          style: TextStyle(color: palette.textSecondary),
                        ),
                      )
                    : ListView(
                        shrinkWrap: true,
                        children: [
                          for (final entry in groups.entries) ...[
                            Padding(
                              padding: const EdgeInsets.only(top: AuraSpacing.sm, bottom: 2),
                              child: Semantics(
                                header: true,
                                child: Text(
                                  _heading(context, entry.key),
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w600,
                                    color: palette.textSecondary,
                                  ),
                                ),
                              ),
                            ),
                            for (final s in entry.value)
                              ListTile(
                                key: Key('chat-history-${s.id}'),
                                dense: true,
                                selected: s.id == activeId,
                                title: Text(
                                  (s.title == null || s.title!.trim().isEmpty)
                                      ? l10n.chatHistoryUntitled
                                      : s.title!,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                ),
                                onTap: () {
                                  ref.read(chatViewModelProvider.notifier).selectSession(s.id);
                                  Navigator.of(context).pop();
                                },
                              ),
                          ],
                        ],
                      ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
