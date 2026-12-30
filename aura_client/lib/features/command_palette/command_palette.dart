import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/database/database.dart';
import '../../core/database/database_provider.dart';
import '../../core/design_system/design_system.dart';
import '../../core/platform/aura_platform.dart';
import '../../core/shortcuts/shortcut_reference.dart';
import '../../l10n/l10n.dart';
import '../chat/data/chat_repository.dart';
import '../chat/presentation/open_conversation.dart';
import '../chat/presentation/widgets/chats_list_view.dart' show conversationLabel;
import '../search/data/app_search.dart';

/// Global command palette (Doc/V2_BLUEPRINT.md §3) — reachable from any
/// screen via Ctrl/Cmd+K or the floating trigger in [ShellLayout], instead
/// of requiring the user to know which of 6+ tabs a feature lives in (UX
/// finding #3 in the blueprint's audit). Combines static navigation
/// destinations with a live search over the chats' names and local tasks so "find and go to X"
/// is one interaction instead of tab-hop-then-scroll. Calendar events are not
/// searched: no screen shows them any more, so a result would lead nowhere.
class _Destination {
  final String label;
  final IconData icon;
  final String route;
  const _Destination(this.label, this.icon, this.route);
}

List<_Destination> _destinations(AppLocalizations l10n) => [
  _Destination(l10n.sideMenuChats, Icons.chat_bubble_outline, '/chat'),
  _Destination(l10n.sideMenuCode, Icons.code_outlined, '/engineer-history'),
  _Destination(l10n.newProjectTitle, Icons.add_box_outlined, '/engineer-tasks/new'),
  _Destination(l10n.sideMenuTasks, Icons.task_alt, '/tasks'),
  _Destination(l10n.sideMenuLibrary, Icons.local_library_outlined, '/library'),
  _Destination(l10n.sideMenuInbox, Icons.notifications_outlined, '/inbox'),
  // The desktop app keeps the name You for it, as on its own tab.
  _Destination(canRunDesktopIde ? l10n.navYou : l10n.sideMenuSettings, Icons.settings_outlined, '/settings'),
  _Destination(l10n.knowledgeTitle, Icons.folder_shared_outlined, '/knowledge'),
  _Destination(l10n.memoryTitle, Icons.psychology_outlined, '/memory'),
  _Destination(l10n.feedbackTitle, Icons.rate_review_outlined, '/feedback'),
  _Destination(l10n.appearanceTitle, Icons.palette_outlined, '/appearance'),
  _Destination(l10n.engineStatusTitle, Icons.cloud_outlined, '/models'),
  _Destination(l10n.settingsAutomationsTitle, Icons.bolt_outlined, '/automations'),
  _Destination(l10n.settingsUsageTitle, Icons.phone_iphone_outlined, '/analytics'),
  _Destination(l10n.settingsProfileTitle, Icons.person_outline, '/profile'),
  _Destination(l10n.engineerPrefsTitle, Icons.rule_outlined, '/engineer-preferences'),
  _Destination(l10n.customAgentsTitle, Icons.tune, '/custom-agents'),
];

Future<void> showCommandPalette(BuildContext context, WidgetRef ref) {
  return showDialog(
    context: context,
    barrierColor: Colors.black54,
    builder: (context) => const _CommandPaletteDialog(),
  );
}

class _CommandPaletteDialog extends ConsumerStatefulWidget {
  const _CommandPaletteDialog();

  @override
  ConsumerState<_CommandPaletteDialog> createState() =>
      _CommandPaletteDialogState();
}

class _CommandPaletteDialogState extends ConsumerState<_CommandPaletteDialog> {
  final _controller = TextEditingController();
  String _query = '';
  List<Task> _matchingTasks = const [];

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  Future<void> _search(String query) async {
    setState(() => _query = query);
    // The desktop app does not route the Tasks page, so its palette offers no task to open.
    if (query.trim().length < 2 || canRunDesktopIde) {
      setState(() => _matchingTasks = const []);
      return;
    }
    final db = ref.read(databaseProvider);
    final lower = query.trim().toLowerCase();
    // Local substring search over already-decrypted in-memory titles
    // (Drift's LIKE can't match against AES-GCM ciphertext at the SQL
    // layer, so filtering happens client-side after decryption).
    final tasks = await db.select(db.tasks).get();
    if (!mounted) return;
    setState(() {
      _matchingTasks = tasks
          .where((t) => t.title.toLowerCase().contains(lower))
          .take(5)
          .toList();
    });
  }

  /// On the desktop app (Windows, Linux) it is the IDE and You, so Copilot and Engineer are not
  /// offered there. "Open Desktop IDE" is the way back to the IDE from You.
  List<_Destination> get _allDestinations => [
        ..._destinations(context.l10n).where((d) => !canRunDesktopIde || d.route == '/settings'),
        if (canRunDesktopIde)
          _Destination(context.l10n.paletteOpenDesktopIde, Icons.dashboard_customize_outlined, '/ide'),
        _Destination(context.l10n.shortcutsTitle, Icons.keyboard_outlined, _shortcutReference),
      ];

  /// Not a route: the entry that opens the keyboard shortcut reference.
  static const _shortcutReference = '#shortcuts';

  List<_Destination> get _matchingDestinations {
    if (_query.trim().isEmpty) return _allDestinations;
    final lower = _query.trim().toLowerCase();
    return _allDestinations
        .where((d) => d.label.toLowerCase().contains(lower))
        .toList();
  }

  /// The chats whose name holds the query, newest first. The desktop app shows no chat page.
  List<({String id, String label})> get _matchingChats {
    final query = _query.trim();
    if (query.length < 2 || canRunDesktopIde) return const [];
    final titles = ref.watch(conversationTitlesProvider).value ?? const <String, String?>{};
    final settings = ref.watch(conversationSettingsProvider).value ?? const <String, ChatConversation>{};
    final sessions = ref.watch(conversationsStreamProvider).value ?? const <String>[];
    return [
      for (final hit in searchChats(
        query: query,
        sessions: sessions,
        labels: {for (final s in sessions) s: conversationLabel(context.l10n, s, titles, settings)},
        texts: const [],
      ).take(5))
        (id: hit.id, label: hit.title),
    ];
  }

  void _go(String route) {
    final navigator = Navigator.of(context);
    navigator.pop();
    if (route == _shortcutReference) {
      showShortcutReference(navigator.context);
      return;
    }
    context.go(route);
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final destinations = _matchingDestinations;
    final chats = _matchingChats;

    final viewInsets = MediaQuery.viewInsetsOf(context);
    final screenHeight = MediaQuery.sizeOf(context).height;
    final topInset = screenHeight < 700 ? 24.0 : 100.0;
    final maxHeight = (screenHeight - topInset - viewInsets.bottom - 24).clamp(
      180.0,
      480.0,
    );

    return Dialog(
      alignment: Alignment.topCenter,
      insetPadding: EdgeInsets.only(
        top: topInset,
        left: 24,
        right: 24,
        bottom: 24 + viewInsets.bottom,
      ),
      backgroundColor: Colors.transparent,
      child: ConstrainedBox(
        constraints: BoxConstraints(maxWidth: 560, maxHeight: maxHeight),
        child: AuraCard(
          padding: EdgeInsets.zero,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: AuraSpacing.lg,
                  vertical: AuraSpacing.sm,
                ),
                child: Row(
                  children: [
                    Icon(Icons.search, color: palette.textSecondary, size: 20),
                    const SizedBox(width: AuraSpacing.md),
                    Expanded(
                      child: TextField(
                        controller: _controller,
                        autofocus: true,
                        onChanged: _search,
                        style: Theme.of(context).textTheme.bodyLarge,
                        decoration: InputDecoration(
                          border: InputBorder.none,
                          hintText: context.l10n.paletteSearchHint,
                          isDense: true,
                        ),
                      ),
                    ),
                    Text(
                      'ESC',
                      style: TextStyle(
                        color: palette.textDisabled,
                        fontSize: 11,
                      ),
                    ),
                  ],
                ),
              ),
              const Divider(height: 1),
              Flexible(
                child: ListView(
                  shrinkWrap: true,
                  padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
                  children: [
                    if (chats.isNotEmpty) ...[
                      _GroupLabel(context.l10n.sideMenuChats),
                      for (final (id: id, label: label) in chats)
                        _ResultTile(
                          key: ValueKey('palette-chat-$id'),
                          icon: ref.watch(codeConversationIdsProvider).contains(id) ? Icons.code : Icons.chat_bubble_outline,
                          label: label,
                          onTap: () {
                            final page = Navigator.of(context)..pop();
                            openConversation(page.context, ref, id);
                          },
                        ),
                    ],
                    if (_matchingTasks.isNotEmpty) ...[
                      _GroupLabel(context.l10n.sideMenuTasks),
                      for (final t in _matchingTasks)
                        _ResultTile(
                          icon: Icons.circle_outlined,
                          label: t.title,
                          onTap: () => _go('/tasks'),
                        ),
                    ],
                    if (destinations.isNotEmpty) ...[
                      _GroupLabel(context.l10n.paletteGoTo),
                      for (final d in destinations)
                        _ResultTile(
                          icon: d.icon,
                          label: d.label,
                          onTap: () => _go(d.route),
                        ),
                    ],
                    if (destinations.isEmpty && _matchingTasks.isEmpty && chats.isEmpty)
                      AuraEmptyState(
                        icon: Icons.search_off,
                        title: context.l10n.paletteNoMatches,
                      ),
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

class _GroupLabel extends StatelessWidget {
  final String text;
  const _GroupLabel(this.text);

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        AuraSpacing.lg,
        AuraSpacing.md,
        AuraSpacing.lg,
        AuraSpacing.xs,
      ),
      child: Text(
        text.toUpperCase(),
        style: TextStyle(
          color: palette.textDisabled,
          fontSize: 11,
          fontWeight: FontWeight.w700,
          letterSpacing: 0.6,
        ),
      ),
    );
  }
}

class _ResultTile extends StatelessWidget {
  final IconData icon;
  final String label;
  final VoidCallback onTap;
  const _ResultTile({
    super.key,
    required this.icon,
    required this.label,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Semantics(
      button: true,
      label: label,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(
            horizontal: AuraSpacing.lg,
            vertical: AuraSpacing.sm,
          ),
          child: Row(
            children: [
              Icon(icon, size: 18, color: palette.textSecondary),
              const SizedBox(width: AuraSpacing.md),
              Expanded(
                child: Text(
                  label,
                  style: Theme.of(
                    context,
                  ).textTheme.bodyMedium?.copyWith(color: palette.textPrimary),
                  overflow: TextOverflow.ellipsis,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
