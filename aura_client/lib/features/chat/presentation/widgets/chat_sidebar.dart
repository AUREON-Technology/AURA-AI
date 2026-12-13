import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/ai_router/aura_ai_router.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';

import '../../data/chat_repository.dart';
import '../../data/chat_session_status.dart';
import '../chat_view_model.dart';
import 'conversation_session_sheets.dart';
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

/// The conversation list: New chat, a search over titles, pinned chats first, then the chats that
/// need the person, are working, or failed or stopped (each with its status), then the rest, and
/// on every conversation a menu to rename, pin or delete it (audit F2). Titles and pins are synced to the
/// person's other devices (`conversations`, migration 0035). Built lazily as slivers, with all titles from one query (F7), so a long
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
  bool _showArchived = false;

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  /// The name the list shows: the person's own title, else the first message, else the id.
  String _label(
    BuildContext context,
    String session,
    Map<String, String?> titles,
    Map<String, ChatConversation> settings,
  ) {
    final custom = settings[session]?.title;
    // A title from another device stays sealed until this one has the account's data key (fetched
    // on the next sync, ADR-032); until then the automatic name is shown, not ciphertext.
    if (custom != null && !EncryptionService.isEnvelope(custom)) return custom;
    if (session == 'default_session') return context.l10n.chatDefaultSession;
    // A conversation is known by its first message; the id is the last resort.
    return titles[session] ?? context.l10n.chatSessionLabel(shortSessionId(session));
  }

  Future<void> _rename(BuildContext context, String session, String current, {required bool custom}) async {
    final repo = ref.read(chatRepositoryProvider);
    final name = await showDialog<String>(
      context: context,
      builder: (_) => RenameConversationDialog(initial: current),
    );
    if (name == null) return;
    // Saving the automatic name unchanged would freeze it; only a real change is a title.
    if (!custom && name.trim() == current) return;
    await repo.renameConversation(session, name);
  }

  /// Archives the chat and offers Undo, which also puts back a pin the archive removed.
  void _archive(BuildContext context, String session, {required bool wasPinned}) {
    final repo = ref.read(chatRepositoryProvider);
    unawaited(repo.setConversationArchived(session, true));
    final controller = AuraSnackbar.show(
      context,
      message: context.l10n.chatConversationArchived,
      actionLabel: context.l10n.commonUndo,
    );
    unawaited(controller.closed.then((reason) async {
      if (reason != SnackBarClosedReason.action) return;
      await repo.setConversationArchived(session, false);
      if (wasPinned) await repo.setConversationPinned(session, true);
    }));
  }

  Widget _actions(
    BuildContext context,
    String session,
    String label,
    ChatConversation? setting,
  ) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final pinned = setting?.pinned ?? false;
    final archived = setting?.archived ?? false;
    return MenuAnchor(
      menuChildren: [
        MenuItemButton(
          key: const ValueKey('chat-rename'),
          leadingIcon: const Icon(Icons.edit_outlined, size: 18),
          onPressed: () => _rename(context, session, label, custom: setting?.title != null),
          child: Text(l10n.chatRename),
        ),
        // An archived chat is out of the list: it can come back, not be pinned in it.
        if (!archived)
          MenuItemButton(
            key: const ValueKey('chat-pin'),
            leadingIcon: Icon(pinned ? Icons.push_pin : Icons.push_pin_outlined, size: 18),
            onPressed: () => ref.read(chatRepositoryProvider).setConversationPinned(session, !pinned),
            child: Text(pinned ? l10n.chatUnpin : l10n.chatPin),
          ),
        // The server's record of the chat: a saved checkpoint, and its transcript as a file.
        MenuItemButton(
          key: const ValueKey('chat-checkpoint'),
          leadingIcon: const Icon(Icons.bookmark_border, size: 18),
          onPressed: () => showCheckpointSheet(context, session),
          child: Text(l10n.chatCheckpointMenuItem),
        ),
        MenuItemButton(
          key: const ValueKey('chat-export'),
          leadingIcon: const Icon(Icons.file_download_outlined, size: 18),
          onPressed: () => showExportSheet(context, session),
          child: Text(l10n.chatExportMenuItem),
        ),
        MenuItemButton(
          key: const ValueKey('chat-archive'),
          leadingIcon: Icon(archived ? Icons.unarchive_outlined : Icons.archive_outlined, size: 18),
          onPressed: () => archived
              ? ref.read(chatRepositoryProvider).setConversationArchived(session, false)
              : _archive(context, session, wasPinned: pinned),
          child: Text(archived ? l10n.chatUnarchive : l10n.chatArchive),
        ),
        if (session != 'default_session')
          MenuItemButton(
            key: const ValueKey('chat-delete'),
            leadingIcon: Icon(Icons.delete_outline, size: 18, color: palette.danger),
            onPressed: () => _delete(context, session),
            child: Text(l10n.commonDelete, style: TextStyle(color: palette.danger)),
          ),
      ],
      builder: (context, controller, _) => IconButton(
        key: ValueKey('chat-actions-$session'),
        icon: Icon(Icons.more_horiz, size: 18, color: palette.textDisabled),
        tooltip: l10n.chatConversationActions,
        onPressed: () => controller.isOpen ? controller.close() : controller.open(),
      ),
    );
  }

  /// The badge a row carries: none for a finished or archived chat, since that is what the list
  /// shows anyway; the others say what the chat is doing or waiting on.
  static AuraStatusBadge? statusBadge(AppLocalizations l10n, ChatSessionStatus? status) => switch (status) {
        ChatSessionStatus.working => AuraStatusBadge(
            key: const ValueKey('chat-status-working'),
            label: l10n.chatStatusWorking,
            tone: AuraStatusTone.working,
            pulse: true,
          ),
        ChatSessionStatus.needsAttention => AuraStatusBadge(
            key: const ValueKey('chat-status-needs-attention'),
            label: l10n.chatStatusNeedsApproval,
            tone: AuraStatusTone.attention,
          ),
        ChatSessionStatus.failed => AuraStatusBadge(
            key: const ValueKey('chat-status-failed'),
            label: l10n.chatStatusFailed,
            tone: AuraStatusTone.danger,
          ),
        ChatSessionStatus.stopped => AuraStatusBadge(
            key: const ValueKey('chat-status-stopped'),
            label: l10n.chatStatusStopped,
            tone: AuraStatusTone.neutral,
          ),
        ChatSessionStatus.completed || ChatSessionStatus.archived || null => null,
      };

  Widget _row(
    BuildContext context,
    String session,
    String label,
    ChatConversation? setting,
    ChatSessionStatus? status,
  ) {
    final vm = ref.read(chatViewModelProvider.notifier);
    return Padding(
      padding: const EdgeInsets.only(bottom: 6.0),
      child: AuraSelectTile(
        icon: (setting?.archived ?? false)
            ? Icons.archive_outlined
            : (setting?.pinned ?? false)
                ? Icons.push_pin_outlined
                : Icons.chat_bubble_outline,
        title: label,
        status: statusBadge(context.l10n, status),
        selected: session == widget.activeSessionId,
        trailing: _actions(context, session, label, setting),
        onTap: () {
          vm.selectSession(session);
          if (widget.isMobile) Navigator.pop(context);
        },
      ),
    );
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
    final settings = ref.watch(conversationSettingsProvider).value ?? const <String, ChatConversation>{};
    final statuses = ref.watch(chatSessionStatusesProvider);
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
              ],
            ),
          ),
          ...widget.sessionsAsync.when(
            data: (sessions) {
              final all = sessions.contains('default_session') ? sessions : ['default_session', ...sessions];
              final labels = {for (final s in all) s: _label(context, s, titles, settings)};
              final shown = _query.isEmpty
                  ? all
                  : all.where((s) => labels[s]!.toLowerCase().contains(_query)).toList();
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
              // Pinned chats first; then those that need the person, those working, and those that
              // failed or stopped; then the rest; then the archived ones in their own collapsed
              // section. Each group newest first (the order [sessions] arrives in). A pinned chat
              // stays with the pins and shows its status there.
              bool isArchived(String s) => settings[s]?.archived ?? false;
              ChatSessionGroup groupOf(String s) => (statuses[s] ?? ChatSessionStatus.completed).group;
              final archived = [for (final s in shown) if (isArchived(s)) s];
              final listed = [for (final s in shown) if (!isArchived(s)) s];
              final pinned = [for (final s in listed) if (settings[s]?.pinned ?? false) s];
              final unpinned = [for (final s in listed) if (!(settings[s]?.pinned ?? false)) s];
              List<String> inGroup(ChatSessionGroup g) => [for (final s in unpinned) if (groupOf(s) == g) s];
              final attention = inGroup(ChatSessionGroup.needsAttention);
              final working = inGroup(ChatSessionGroup.working);
              final failed = inGroup(ChatSessionGroup.failedOrStopped);
              final rest = inGroup(ChatSessionGroup.completed);
              // A search looks in the archive too, so its matches are shown without a click.
              final archiveOpen = _showArchived || _query.isNotEmpty;
              SliverList group(List<String> ids) => SliverList.builder(
                    itemCount: ids.length,
                    itemBuilder: (context, index) => _row(
                      context,
                      ids[index],
                      labels[ids[index]]!,
                      settings[ids[index]],
                      statuses[ids[index]],
                    ),
                  );
              final statusGroups = [
                (key: 'chat-group-needs-attention', title: l10n.chatNeedsAttentionHeader, ids: attention),
                (key: 'chat-group-working', title: l10n.chatWorkingHeader, ids: working),
                (key: 'chat-group-failed', title: l10n.chatFailedOrStoppedHeader, ids: failed),
              ].where((g) => g.ids.isNotEmpty).toList();
              Widget header(String title, {Key? key, required bool first}) => SliverToBoxAdapter(
                    child: Padding(
                      padding: EdgeInsets.only(top: first ? 0 : AuraSpacing.lg, bottom: AuraSpacing.md),
                      child: Text(title, key: key, style: headerStyle),
                    ),
                  );
              // The ordinary list keeps its header even when it is the only group, as before.
              final anyAbove = pinned.isNotEmpty || statusGroups.isNotEmpty;
              return [
                if (pinned.isNotEmpty) ...[
                  header(l10n.chatPinnedHeader, first: true),
                  group(pinned),
                ],
                for (final (i, g) in statusGroups.indexed) ...[
                  header(g.title, key: ValueKey(g.key), first: i == 0 && pinned.isEmpty),
                  group(g.ids),
                ],
                if (rest.isNotEmpty || !anyAbove) ...[
                  header(l10n.chatSessionsHeader, first: !anyAbove),
                  group(rest),
                ],
                if (archived.isNotEmpty) ...[
                  SliverToBoxAdapter(
                    child: Padding(
                      padding: const EdgeInsets.only(top: AuraSpacing.lg),
                      child: InkWell(
                        key: const ValueKey('chat-archived-toggle'),
                        borderRadius: BorderRadius.circular(AuraRadius.sm),
                        onTap: () => setState(() => _showArchived = !_showArchived),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
                          child: Row(
                            children: [
                              Expanded(
                                child: Text(l10n.chatArchivedHeader(archived.length), style: headerStyle),
                              ),
                              Icon(
                                archiveOpen ? Icons.expand_less : Icons.expand_more,
                                size: 18,
                                color: palette.textSecondary,
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                  if (archiveOpen) group(archived),
                ],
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

/// Asks for a chat's new name. Pops with the text (possibly empty: back to the automatic title),
/// or null when cancelled. Owns its controller, so the field outlives nothing it depends on.
class RenameConversationDialog extends StatefulWidget {
  const RenameConversationDialog({super.key, required this.initial});

  final String initial;

  @override
  State<RenameConversationDialog> createState() => _RenameConversationDialogState();
}

class _RenameConversationDialogState extends State<RenameConversationDialog> {
  late final TextEditingController _controller = TextEditingController(text: widget.initial)
    ..selection = TextSelection(baseOffset: 0, extentOffset: widget.initial.length);

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _save() => Navigator.of(context).pop(_controller.text);

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return AuraDialog(
      title: l10n.chatRenameTitle,
      cancelLabel: l10n.cancel,
      confirmLabel: l10n.commonSave,
      onConfirm: _save,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          AuraTextField(
            key: const ValueKey('chat-rename-field'),
            controller: _controller,
            autofocus: true,
            maxLength: ChatRepository.maxConversationTitleLength,
            textInputAction: TextInputAction.done,
            onSubmitted: (_) => _save(),
          ),
          const SizedBox(height: AuraSpacing.xs),
          Text(l10n.chatRenameHint, style: TextStyle(fontSize: 12, color: palette.textSecondary)),
        ],
      ),
    );
  }
}
