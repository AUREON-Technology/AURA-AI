import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/chats_list_activity.dart';
import 'package:aura_client/features/chat/presentation/chats_list_grouping.dart';
import 'package:aura_client/features/chat/presentation/open_conversation.dart';
import 'package:aura_client/features/chat/presentation/widgets/chats_list_view.dart' show conversationLabel;
import 'package:aura_client/features/generated_files/data/generated_files_repository.dart';
import 'package:aura_client/features/generated_files/presentation/generated_file_actions.dart';
import 'package:aura_client/features/generated_files/presentation/generated_file_card.dart' show GeneratedFileTile;
import 'package:aura_client/features/hubs/presentation/library_hub_page.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/app_search.dart';

enum _Kind { all, chats, files, tasks }

/// The menu's search (`/search`, simpler app, step 2): the chats by name and by what was said in
/// them, the files and documents, and the tasks, in one list. The chats and tasks are looked for on
/// this device; the names of the files are asked of the server once.
class SearchPage extends ConsumerStatefulWidget {
  const SearchPage({super.key});

  static const path = '/search';

  @override
  ConsumerState<SearchPage> createState() => _SearchPageState();
}

class _SearchPageState extends ConsumerState<SearchPage> {
  /// The most rows a kind shows while every kind is on screen, and when it is alone.
  static const _shownInAll = 5;
  static const _shownAlone = 100;

  final _controller = TextEditingController();
  Timer? _wait;
  String _query = '';
  _Kind _kind = _Kind.all;

  @override
  void dispose() {
    _wait?.cancel();
    _controller.dispose();
    super.dispose();
  }

  void _typed(String value) {
    _wait?.cancel();
    // The clear button follows the field at once; the search waits for a pause in the typing.
    setState(() {});
    _wait = Timer(const Duration(milliseconds: 200), () => _search(value));
  }

  void _search(String value) {
    _wait?.cancel();
    if (!mounted) return;
    setState(() => _query = value.trim());
    if (_query.isNotEmpty) unawaited(ref.read(chatTextIndexProvider.notifier).start());
  }

  void _clear() {
    _controller.clear();
    _search('');
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    ref.watch(chatTextIndexProvider); // Held for as long as the page is open.
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        titleSpacing: 0,
        title: TextField(
          key: const ValueKey('search-field'),
          controller: _controller,
          autofocus: true,
          textInputAction: TextInputAction.search,
          onChanged: _typed,
          onSubmitted: _search,
          style: Theme.of(context).textTheme.bodyLarge,
          decoration: InputDecoration(
            hintText: l10n.searchHint,
            border: InputBorder.none,
            enabledBorder: InputBorder.none,
            focusedBorder: InputBorder.none,
            filled: false,
          ),
        ),
        actions: [
          if (_controller.text.isNotEmpty)
            IconButton(
              key: const ValueKey('search-clear'),
              icon: const Icon(Icons.close),
              tooltip: l10n.searchClear,
              onPressed: _clear,
            ),
          const SizedBox(width: AuraSpacing.sm),
        ],
      ),
      body: AuraReadableWidth(
        enabled: true,
        maxWidth: 720,
        child: _query.isEmpty
            ? Align(
                alignment: Alignment.topCenter,
                child: AuraEmptyState(
                  key: const ValueKey('search-intro'),
                  icon: Icons.search,
                  title: l10n.searchIntro,
                ),
              )
            : _results(context),
      ),
    );
  }

  Widget _results(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final needle = foldForSearch(_query);
    final now = ref.watch(chatsListClockProvider)();
    String when(DateTime at) => chatsListTimeLabel(at, now, l10n.localeName,
        use24Hour: MediaQuery.alwaysUse24HourFormatOf(context));

    // Chats.
    final sessions = ref.watch(conversationsStreamProvider).value ?? const <String>[];
    final titles = ref.watch(conversationTitlesProvider).value ?? const <String, String?>{};
    final settings = ref.watch(conversationSettingsProvider).value ?? const <String, ChatConversation>{};
    final activity = ref.watch(chatsListActivityProvider).value ?? const <String, ChatActivity>{};
    final code = ref.watch(codeConversationIdsProvider);
    final index = ref.watch(chatTextIndexProvider);
    final chats = searchChats(
      query: _query,
      sessions: sessions,
      labels: {for (final s in sessions) s: conversationLabel(l10n, s, titles, settings)},
      texts: index.texts,
    );

    // Files.
    final files = ref.watch(searchableFilesProvider);
    final gone = ref.watch(goneGeneratedFilesProvider);
    final deleting = ref.watch(undoableDeletesProvider);
    final made = [
      for (final f in files.value?.made ?? const [])
        if (!gone.contains(f.id) && foldForSearch(f.name).contains(needle)) f,
    ];
    final documents = [
      for (final d in files.value?.documents ?? const [])
        if (!deleting.contains(documentUndoKey(d.id)) && foldForSearch(d.title).contains(needle)) d,
    ];

    // Tasks.
    final tasks = [
      for (final t in ref.watch(searchableTasksProvider).value ?? const <Task>[])
        if (foldForSearch('${t.title}\n${t.description ?? ''}').contains(needle)) t,
    ];

    final chatRows = [
      for (final hit in chats)
        _Row(
          key: ValueKey('search-chat-${hit.id}'),
          leading: Icon(code.contains(hit.id) ? Icons.code : Icons.chat_bubble_outline,
              size: 20, color: palette.textSecondary),
          title: hit.title,
          subtitle: hit.snippet,
          time: switch (hit.at ?? activity[hit.id]?.at) { final at? => when(at), null => null },
          onTap: () => openConversation(context, ref, hit.id),
        ),
    ];
    final fileRows = [
      for (final f in made)
        _Row(
          key: ValueKey('search-file-${f.id}'),
          leading: GeneratedFileTile(file: f, size: 36),
          title: f.name,
          subtitle: l10n.searchFileMade,
          time: f.createdAt == null ? null : when(f.createdAt!),
          onTap: () => unawaited(openGeneratedFile(context, ref, f)),
        ),
      for (final d in documents)
        _Row(
          key: ValueKey('search-document-${d.id}'),
          leading: Icon(Icons.description_outlined, size: 20, color: palette.textSecondary),
          title: d.title,
          subtitle: l10n.searchFileAdded,
          time: d.createdAt == null ? null : when(d.createdAt!),
          onTap: () => unawaited(context.push('${LibraryHubPage.path}?tab=knowledge')),
        ),
    ];
    final taskRows = [
      for (final t in tasks)
        _Row(
          key: ValueKey('search-task-${t.id}'),
          leading: Icon(t.isCompleted ? Icons.check_circle_outline : Icons.circle_outlined,
              size: 20, color: palette.textSecondary),
          title: t.title,
          subtitle: t.isCompleted ? l10n.searchTaskDone : null,
          time: t.dueDate == null ? null : MaterialLocalizations.of(context).formatMediumDate(t.dueDate!.toLocal()),
          onTap: () => unawaited(context.push('/tasks')),
        ),
    ];

    final groups = [
      (kind: _Kind.chats, title: l10n.searchChats, rows: chatRows),
      (kind: _Kind.files, title: l10n.searchFiles, rows: fileRows),
      (kind: _Kind.tasks, title: l10n.searchTasks, rows: taskRows),
    ].where((g) => _kind == _Kind.all || g.kind == _kind).toList();
    final showsChats = _kind == _Kind.all || _kind == _Kind.chats;
    final showsFiles = _kind == _Kind.all || _kind == _Kind.files;
    final reading = (showsChats && !index.done) || (showsFiles && files.isLoading);
    final nothing = groups.every((g) => g.rows.isEmpty);
    final quiet = Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary);

    return ListView(
      key: const ValueKey('search-results'),
      padding: const EdgeInsets.all(AuraSpacing.lg),
      keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
      children: [
        Wrap(
          spacing: AuraSpacing.sm,
          runSpacing: AuraSpacing.xs,
          children: [
            for (final kind in _Kind.values)
              ChoiceChip(
                key: ValueKey('search-kind-${kind.name}'),
                label: Text(switch (kind) {
                  _Kind.all => l10n.searchAll,
                  _Kind.chats => l10n.searchChats,
                  _Kind.files => l10n.searchFiles,
                  _Kind.tasks => l10n.searchTasks,
                }),
                selected: kind == _kind,
                materialTapTargetSize: MaterialTapTargetSize.padded,
                onSelected: (_) => setState(() => _kind = kind),
              ),
          ],
        ),
        const SizedBox(height: AuraSpacing.md),
        for (final g in groups)
          if (g.rows.isNotEmpty) ...[
            Row(
              children: [
                Expanded(child: AuraSectionLabel(g.title)),
                if (_kind == _Kind.all && g.rows.length > _shownInAll)
                  TextButton(
                    key: ValueKey('search-more-${g.kind.name}'),
                    onPressed: () => setState(() => _kind = g.kind),
                    child: Text(l10n.sideMenuWaitingAll(g.rows.length)),
                  ),
              ],
            ),
            ...g.rows.take(_kind == _Kind.all ? _shownInAll : _shownAlone),
            const SizedBox(height: AuraSpacing.lg),
          ],
        if (nothing && !reading)
          AuraEmptyState(
            key: const ValueKey('search-nothing'),
            icon: Icons.search_off,
            title: l10n.searchNothing(_query),
          ),
        if (showsFiles && (files.value?.incomplete ?? false))
          Padding(
            key: const ValueKey('search-files-incomplete'),
            padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
            child: Text(l10n.searchFilesIncomplete, style: quiet),
          ),
        if (reading)
          Row(
            key: const ValueKey('search-reading'),
            children: [
              const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
              const SizedBox(width: AuraSpacing.sm),
              Expanded(child: Text(l10n.searchReading, style: quiet)),
            ],
          ),
      ],
    );
  }
}

/// One result: its icon or picture, its name with a date beside it, and a line under it.
class _Row extends StatelessWidget {
  const _Row({
    super.key,
    required this.leading,
    required this.title,
    required this.onTap,
    this.subtitle,
    this.time,
  });

  final Widget leading;
  final String title;
  final String? subtitle;
  final String? time;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    return Semantics(
      button: true,
      child: InkWell(
        borderRadius: BorderRadius.circular(AuraRadius.md),
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 56),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: AuraSpacing.sm),
            child: Row(
              children: [
                SizedBox(width: 36, child: Center(child: leading)),
                const SizedBox(width: AuraSpacing.md),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        title,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: text.bodyLarge?.copyWith(color: palette.textPrimary, fontWeight: FontWeight.w600),
                      ),
                      if (subtitle != null)
                        Text(
                          subtitle!,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: text.bodySmall?.copyWith(color: palette.textSecondary),
                        ),
                    ],
                  ),
                ),
                if (time != null) ...[
                  const SizedBox(width: AuraSpacing.sm),
                  Text(time!, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}
