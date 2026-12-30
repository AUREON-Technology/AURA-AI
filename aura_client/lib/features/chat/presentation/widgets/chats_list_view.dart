import 'dart:async';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../../data/chat_repository.dart';
import '../../data/chat_session_status.dart';
import '../../data/chats_list_activity.dart';
import '../chat_view_model.dart';
import '../chats_list_grouping.dart';
import '../open_conversation.dart';
import 'conversation_session_sheets.dart';

/// The short tail of a session id, for the one place an id is still shown (a conversation with no
/// message of the user's own yet). The id's last `_` segment, at most five characters: it used to
/// be `substring(0, 5)`, which throws on a segment shorter than that.
String shortSessionId(String session) {
  final tail = session.split('_').last;
  return tail.length <= 5 ? tail : tail.substring(0, 5);
}

/// The name a list shows for [session]: the person's own title, else its first message, else a short
/// id. The one fixed chat every start used to open on keeps its name.
String conversationLabel(
  AppLocalizations l10n,
  String session,
  Map<String, String?> titles,
  Map<String, ChatConversation> settings,
) {
  final custom = settings[session]?.title;
  // A title from another device stays sealed until this one has the account's data key (fetched
  // on the next sync, ADR-032); until then the automatic name is shown, not ciphertext.
  if (custom != null && !EncryptionService.isEnvelope(custom)) return custom;
  if (session == 'default_session') return l10n.chatDefaultSession;
  // A conversation is known by its first message; the id is the last resort.
  return titles[session] ?? l10n.chatSessionLabel(shortSessionId(session));
}

/// The badge a chat carries: none for a finished or archived chat, since that is what a list shows
/// anyway; the others say what the chat is doing or waiting on.
AuraStatusBadge? chatStatusBadge(AppLocalizations l10n, ChatSessionStatus? status) => switch (status) {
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

/// What a chat's own menu offers, on a wide window's row button and in the side menu's sheet.
typedef _ChatAction = ({Key key, IconData icon, String label, bool danger, VoidCallback run});

/// Every chat on this device as slivers: pinned chats first, then those that need the person, are
/// working, or failed or stopped (each with its status), then the rest under Today, Yesterday and
/// Earlier by the local date of their newest message, and the archive, collapsed, at the end. A chat
/// can be renamed, pinned, archived, exported or deleted. Titles and pins are synced to the person's
/// other devices (`conversations`, migration 0035). Built lazily, with all titles from one query
/// (F7), so a long history costs only the rows on screen.
///
/// It is the chat list of the phone's side menu ([inSideMenu]: one line a chat, whose menu opens on a
/// long press) and of the column beside the chat on a wide window (`ChatSidebar`).
class ChatsListView extends ConsumerStatefulWidget {
  const ChatsListView({
    super.key,
    required this.sessions,
    required this.activeSessionId,
    this.query = '',
    this.inSideMenu = false,
    this.waitingRows = const [],
    this.waitingConversationIds = const {},
    this.leading = const [],
    this.trailing = const [],
    this.onLeave,
  });

  final AsyncValue<List<String>> sessions;

  /// The chat on screen, marked in the list. Null when no chat is.
  final String? activeSessionId;

  /// Keeps the chats whose name holds this, lower case.
  final String query;
  final bool inSideMenu;

  /// Rows for things that wait on the person and are not chats of this list (a cloud session, a
  /// plan to read), under Needs you with the chats that wait.
  final List<Widget> waitingRows;

  /// The chats [waitingRows] already stand for, so none is listed twice.
  final Set<String> waitingConversationIds;

  /// Slivers above and below the chats.
  final List<Widget> leading;
  final List<Widget> trailing;

  /// Called before a chat opens, or before a message with Undo is shown: the side menu closes, since
  /// it would cover both.
  final VoidCallback? onLeave;

  @override
  ConsumerState<ChatsListView> createState() => _ChatsListViewState();
}

class _ChatsListViewState extends ConsumerState<ChatsListView> {
  bool _showArchived = false;

  Future<void> _rename(String session, String current, {required bool custom}) async {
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
  void _archive(String session, {required bool wasPinned}) {
    final repo = ref.read(chatRepositoryProvider);
    widget.onLeave?.call();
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

  void _delete(String session) {
    final vm = ref.read(chatViewModelProvider.notifier);
    final wasActive = session == ref.read(activeConversationIdProvider);
    widget.onLeave?.call();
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

  List<_ChatAction> _actionsFor(String session, String label, ChatConversation? setting) {
    final l10n = context.l10n;
    final pinned = setting?.pinned ?? false;
    final archived = setting?.archived ?? false;
    return [
      (
        key: const ValueKey('chat-rename'),
        icon: Icons.edit_outlined,
        label: l10n.chatRename,
        danger: false,
        run: () => _rename(session, label, custom: setting?.title != null),
      ),
      // An archived chat is out of the list: it can come back, not be pinned in it.
      if (!archived)
        (
          key: const ValueKey('chat-pin'),
          icon: pinned ? Icons.push_pin : Icons.push_pin_outlined,
          label: pinned ? l10n.chatUnpin : l10n.chatPin,
          danger: false,
          run: () => ref.read(chatRepositoryProvider).setConversationPinned(session, !pinned),
        ),
      // The server's record of the chat: a saved checkpoint, a developer's tool that the phone app
      // does not offer, and its transcript as a file.
      if (!widget.inSideMenu || kIsWeb)
        (
          key: const ValueKey('chat-checkpoint'),
          icon: Icons.bookmark_border,
          label: l10n.chatCheckpointMenuItem,
          danger: false,
          run: () => showCheckpointSheet(context, session),
        ),
      (
        key: const ValueKey('chat-export'),
        icon: Icons.file_download_outlined,
        label: l10n.chatExportMenuItem,
        danger: false,
        run: () => showExportSheet(context, session),
      ),
      (
        key: const ValueKey('chat-archive'),
        icon: archived ? Icons.unarchive_outlined : Icons.archive_outlined,
        label: archived ? l10n.chatUnarchive : l10n.chatArchive,
        danger: false,
        run: () => archived
            ? ref.read(chatRepositoryProvider).setConversationArchived(session, false)
            : _archive(session, wasPinned: pinned),
      ),
      if (session != 'default_session')
        (
          key: const ValueKey('chat-delete'),
          icon: Icons.delete_outline,
          label: l10n.commonDelete,
          danger: true,
          run: () => _delete(session),
        ),
    ];
  }

  /// The chat's menu as a button at the end of its row, on a wide window.
  Widget _menuButton(String session, String label, ChatConversation? setting) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return MenuAnchor(
      menuChildren: [
        for (final a in _actionsFor(session, label, setting))
          MenuItemButton(
            key: a.key,
            leadingIcon: Icon(a.icon, size: 18, color: a.danger ? palette.danger : null),
            onPressed: a.run,
            child: Text(a.label, style: a.danger ? TextStyle(color: palette.danger) : null),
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

  /// The chat's menu as a sheet, from a long press on its row in the side menu.
  Future<void> _showMenuSheet(String session, String label, ChatConversation? setting) async {
    final actions = _actionsFor(session, label, setting);
    final run = await showModalBottomSheet<VoidCallback>(
      context: context,
      // Above the shell: the side menu it opens from is a drawer of the shell's own Scaffold.
      useRootNavigator: true,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (sheet) {
        final palette = AuraPalette.of(sheet);
        return SafeArea(
          child: SingleChildScrollView(
            child: Column(
              key: const ValueKey('chat-menu-sheet'),
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg),
                  child: Text(
                    label,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(sheet).textTheme.titleMedium,
                  ),
                ),
                const SizedBox(height: AuraSpacing.sm),
                for (final a in actions)
                  ListTile(
                    key: a.key,
                    leading: Icon(a.icon, color: a.danger ? palette.danger : palette.textSecondary),
                    title: Text(a.label, style: a.danger ? TextStyle(color: palette.danger) : null),
                    onTap: () => Navigator.of(sheet).pop(a.run),
                  ),
                const SizedBox(height: AuraSpacing.sm),
              ],
            ),
          ),
        );
      },
    );
    // Run once the sheet is gone, so a dialog or a message is not opened under it.
    if (run != null && mounted) run();
  }

  /// [preview], unless it only repeats [title]: a chat whose newest message is its first one is
  /// titled by that message, so the line under the title would say the same thing again.
  static String? _previewUnlessTitle(String title, String? preview) {
    if (preview == null) return null;
    if (preview == title) return null;
    if (title.endsWith('…') && preview.startsWith(title.substring(0, title.length - 1))) return null;
    return preview;
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final titles = ref.watch(conversationTitlesProvider).value ?? const <String, String?>{};
    final settings = ref.watch(conversationSettingsProvider).value ?? const <String, ChatConversation>{};
    final statuses = ref.watch(chatSessionStatusesProvider);
    final activity = ref.watch(chatsListActivityProvider).value ?? const <String, ChatActivity>{};
    final now = ref.watch(chatsListClockProvider)();
    final code = ref.watch(codeConversationIdsProvider);
    final headerStyle = TextStyle(
      color: palette.textSecondary,
      fontSize: 11,
      fontWeight: FontWeight.w600,
      letterSpacing: 1.2,
    );

    Widget row(String session, String label) {
      final last = activity[session];
      final setting = settings[session];
      return Padding(
        padding: const EdgeInsetsDirectional.only(bottom: AuraSpacing.xs),
        child: ChatsListRow(
          key: ValueKey('chat-row-$session'),
          title: label,
          time: last == null
              ? null
              : chatsListTimeLabel(
                  last.at,
                  now,
                  l10n.localeName,
                  use24Hour: MediaQuery.alwaysUse24HourFormatOf(context),
                ),
          preview: widget.inSideMenu ? null : _previewUnlessTitle(label, last?.preview),
          status: chatStatusBadge(l10n, statuses[session]),
          selected: session == widget.activeSessionId,
          code: code.contains(session),
          trailing: widget.inSideMenu ? null : _menuButton(session, label, setting),
          onLongPress: widget.inSideMenu ? () => _showMenuSheet(session, label, setting) : null,
          onTap: () {
            widget.onLeave?.call();
            openConversation(context, ref, session);
          },
        ),
      );
    }

    Widget header(String title, {Key? key, required bool first, Color? color}) => SliverToBoxAdapter(
          child: Padding(
            padding: EdgeInsetsDirectional.only(
              top: first ? 0 : AuraSpacing.lg,
              bottom: AuraSpacing.sm,
              start: AuraSpacing.sm,
            ),
            child: Semantics(
              header: true,
              child: Text(title, key: key, style: color == null ? headerStyle : headerStyle.copyWith(color: color)),
            ),
          ),
        );

    List<Widget> note(String text) => [
          SliverToBoxAdapter(
            child: Padding(
              padding: const EdgeInsetsDirectional.only(start: AuraSpacing.sm),
              child: Text(text, style: TextStyle(fontSize: 12, color: palette.textSecondary)),
            ),
          ),
        ];

    // What waits and is no chat of this list is shown even while the chats load, or could not.
    final waitingAlone = [
      if (widget.waitingRows.isNotEmpty) ...[
        header(l10n.chatNeedsAttentionHeader,
            key: const ValueKey('chat-group-needs-attention'), first: true, color: palette.warning),
        SliverList.list(children: widget.waitingRows),
        const SliverToBoxAdapter(child: SizedBox(height: AuraSpacing.lg)),
      ],
    ];

    final chats = widget.sessions.when(
      data: (sessions) {
        final labels = {for (final s in sessions) s: conversationLabel(l10n, s, titles, settings)};
        final shown = widget.query.isEmpty
            ? sessions
            : sessions.where((s) => labels[s]!.toLowerCase().contains(widget.query)).toList();
        if (shown.isEmpty) {
          return [
            ...waitingAlone,
            ...note(widget.query.isEmpty ? l10n.sideMenuNoRecents : l10n.chatNoConversationMatches),
          ];
        }
        // Pinned chats first; then those that need the person, those working, and those that
        // failed or stopped; then the rest under Today, Yesterday and Earlier; then the archived
        // ones in their own collapsed section. Each group newest first (the order [sessions]
        // arrives in). A pinned chat stays with the pins and shows its status there. In the side menu
        // what needs the person comes before the pins, as nothing else there says that it waits.
        bool isArchived(String s) => settings[s]?.archived ?? false;
        bool isPinned(String s) => settings[s]?.pinned ?? false;
        ChatSessionGroup groupOf(String s) => (statuses[s] ?? ChatSessionStatus.completed).group;
        final archived = [for (final s in shown) if (isArchived(s)) s];
        final listed = [
          for (final s in shown)
            if (!isArchived(s) && !widget.waitingConversationIds.contains(s)) s,
        ];
        bool waits(String s) => groupOf(s) == ChatSessionGroup.needsAttention;
        final attention = [
          for (final s in listed)
            if (waits(s) && (widget.inSideMenu || !isPinned(s))) s,
        ];
        final pinned = [
          for (final s in listed)
            if (isPinned(s) && !attention.contains(s)) s,
        ];
        final unpinned = [for (final s in listed) if (!isPinned(s)) s];
        List<String> inGroup(ChatSessionGroup g) => [for (final s in unpinned) if (groupOf(s) == g) s];
        final rest = inGroup(ChatSessionGroup.completed);
        // A search looks in the archive too, so its matches are shown without a click.
        final archiveOpen = _showArchived || widget.query.isNotEmpty;
        SliverList group(List<String> ids, {List<Widget> before = const []}) => SliverList.builder(
              itemCount: before.length + ids.length,
              itemBuilder: (context, index) => index < before.length
                  ? before[index]
                  : row(ids[index - before.length], labels[ids[index - before.length]]!),
            );
        final needsYou = (
          key: 'chat-group-needs-attention',
          title: l10n.chatNeedsAttentionHeader,
          ids: attention,
          before: widget.waitingRows,
        );
        const none = <Widget>[];
        final sections = [
          if (widget.inSideMenu) needsYou,
          (key: 'chat-group-pinned', title: l10n.chatPinnedHeader, ids: pinned, before: none),
          if (!widget.inSideMenu) needsYou,
          (key: 'chat-group-working', title: l10n.chatWorkingHeader, ids: inGroup(ChatSessionGroup.working), before: none),
          (
            key: 'chat-group-failed',
            title: l10n.chatFailedOrStoppedHeader,
            ids: inGroup(ChatSessionGroup.failedOrStopped),
            before: none,
          ),
          for (final g in groupChatsByDay(rest, {for (final s in rest) if (activity[s] != null) s: activity[s]!.at}, now))
            (
              key: 'chat-group-${g.day.name}',
              title: switch (g.day) {
                ChatsListDay.today => l10n.chatsListToday,
                ChatsListDay.yesterday => l10n.chatsListYesterday,
                ChatsListDay.earlier => l10n.chatsListEarlier,
              },
              ids: g.ids,
              before: none,
            ),
        ].where((g) => g.ids.isNotEmpty || g.before.isNotEmpty).toList();
        return [
          for (final (i, g) in sections.indexed) ...[
            header(
              g.title,
              key: ValueKey(g.key),
              first: i == 0,
              color: g.key == needsYou.key && widget.inSideMenu ? palette.warning : null,
            ),
            group(g.ids, before: g.before),
          ],
          if (archived.isNotEmpty) ...[
            SliverToBoxAdapter(
              child: Padding(
                padding: const EdgeInsetsDirectional.only(top: AuraSpacing.lg),
                child: InkWell(
                  key: const ValueKey('chat-archived-toggle'),
                  borderRadius: BorderRadius.circular(AuraRadius.sm),
                  onTap: () => setState(() => _showArchived = !_showArchived),
                  child: Padding(
                    padding: const EdgeInsetsDirectional.symmetric(
                      vertical: AuraSpacing.sm,
                      horizontal: AuraSpacing.sm,
                    ),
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
      loading: () => [
        ...waitingAlone,
        SliverToBoxAdapter(
          child: Center(
            child: Padding(
              padding: const EdgeInsets.all(AuraSpacing.sm),
              child: CircularProgressIndicator(strokeWidth: 2, color: palette.brand),
            ),
          ),
        ),
      ],
      error: (err, _) => [
        ...waitingAlone,
        SliverToBoxAdapter(
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm),
            child: AuraFailureView(failure: AuraFailure.from(err), compact: true),
          ),
        ),
      ],
    );

    return CustomScrollView(slivers: [...widget.leading, ...chats, ...widget.trailing]);
  }
}

/// One chat in the Chats list: its title and the time of its newest message on the first line, and
/// under them its status, or else a line of that message, in secondary text. The whole row opens
/// the chat; its menu is [trailing], at the end, or [onLongPress].
class ChatsListRow extends StatelessWidget {
  const ChatsListRow({
    super.key,
    required this.title,
    required this.selected,
    required this.onTap,
    this.time,
    this.preview,
    this.status,
    this.trailing,
    this.onLongPress,
    this.code = false,
  });

  /// A Code session: marked with Code's icon, and it opens there.
  final bool code;
  final String title;
  final String? time;
  final String? preview;
  final AuraStatusBadge? status;
  final bool selected;
  final VoidCallback onTap;
  final Widget? trailing;

  /// Opens the chat's menu where the row has no button for it: a long press, or the other mouse
  /// button in a browser.
  final VoidCallback? onLongPress;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final second = status ??
        (preview == null
            ? null
            : Text(
                preview!,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(color: palette.textSecondary, fontSize: 13),
              ));
    return Material(
      color: selected ? palette.surfaceVariant : Colors.transparent,
      borderRadius: BorderRadius.circular(AuraRadius.md),
      child: Row(
        children: [
          Expanded(
            // One node for the reader: the title, then the status or the line, then the time.
            child: Semantics(
              button: true,
              selected: selected,
              label: [if (code) context.l10n.chatOpensInCode, title, ?status?.label, ?preview, ?time].join('. '),
              excludeSemantics: true,
              onTap: onTap,
              onLongPress: onLongPress,
              onLongPressHint: onLongPress == null ? null : context.l10n.chatConversationActions,
              child: InkWell(
                borderRadius: BorderRadius.circular(AuraRadius.md),
                onTap: onTap,
                onLongPress: onLongPress,
                onSecondaryTap: onLongPress,
                child: Padding(
                  padding: const EdgeInsetsDirectional.fromSTEB(
                    AuraSpacing.sm,
                    AuraSpacing.sm,
                    AuraSpacing.xs,
                    AuraSpacing.sm,
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      // A row of one line is still tall enough to press and hold.
                      Row(
                        children: [
                          if (onLongPress != null && second == null) const SizedBox(height: 32),
                          if (code) ...[
                            Icon(Icons.code, size: 16, color: palette.textSecondary),
                            const SizedBox(width: AuraSpacing.xs),
                          ],
                          Expanded(
                            child: Text(
                              title,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                color: palette.textPrimary,
                                fontSize: 15,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                          if (time != null) ...[
                            const SizedBox(width: AuraSpacing.sm),
                            Text(time!, style: TextStyle(color: palette.textSecondary, fontSize: 12)),
                          ],
                        ],
                      ),
                      if (second != null) ...[
                        const SizedBox(height: 2),
                        second,
                      ],
                    ],
                  ),
                ),
              ),
            ),
          ),
          ?trailing,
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
