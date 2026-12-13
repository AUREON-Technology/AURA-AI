import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../features/auth/presentation/auth_provider.dart';
import '../../features/chat/data/chat_repository.dart';
import '../../features/chat/presentation/chat_view_model.dart';
import '../../features/chat/presentation/widgets/chat_sidebar.dart' show shortSessionId;
import '../../features/command_palette/command_palette.dart';
import '../../l10n/l10n.dart';
import '../database/database.dart' show ChatConversation;
import '../design_system/design_system.dart';
import '../security/encryption_service.dart';
import 'router.dart' show ShellLayout;

/// Where the phone side menu can take the person. Settings is reached from the profile row.
enum SideMenuDestination { chats, projects, code, tasks, settings }

/// The side menu's entry for [uri], or null for a page none of them stands for.
///
/// A Code page opened from Settings (`?from=settings`) belongs to Settings, as it does on the rail.
SideMenuDestination sideMenuDestinationFor(Uri uri) {
  final path = uri.path;
  if (path.startsWith('/chat')) return SideMenuDestination.chats;
  if (path == '/tasks' || path.startsWith('/tasks/')) return SideMenuDestination.tasks;
  if (ShellLayout.isEngineerPath(path) && !ShellLayout.isOpenedFromSettings(uri)) {
    return path.startsWith('/engineer-projects') ? SideMenuDestination.projects : SideMenuDestination.code;
  }
  return SideMenuDestination.settings;
}

/// How many recent conversations the side menu lists. The full list, with search, pins and the
/// archive, stays on the Chats page.
const kSideMenuRecentsLimit = 8;

/// The phone side menu (navy redesign, PR 4): New chat, the Chats, Projects, Code and Tasks
/// destinations, the most recent conversations, and the person's profile row, which opens
/// Settings. It replaces the bottom navigation bar on phones (width under 768). The [Drawer] it
/// sits in opens from the start side, so on the right in Arabic.
class AuraSideMenu extends ConsumerWidget {
  const AuraSideMenu({super.key, required this.uri});

  /// The location the shell is showing, for the selected entry.
  final Uri uri;

  /// Closes the drawer this menu sits in, then opens [location].
  static void _go(BuildContext context, String location) {
    Scaffold.maybeOf(context)?.closeDrawer();
    context.go(location);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final selected = sideMenuDestinationFor(uri);

    return Drawer(
      key: const ValueKey('side-menu'),
      backgroundColor: palette.panel,
      child: SafeArea(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const SizedBox(height: AuraSpacing.lg),
              _Brand(onSearch: () {
                Scaffold.maybeOf(context)?.closeDrawer();
                showCommandPalette(context, ref);
              }),
              const SizedBox(height: AuraSpacing.lg),
              _NewChatButton(onPressed: () {
                ref.read(chatViewModelProvider.notifier).startNewSession();
                _go(context, '/chat');
              }),
              const SizedBox(height: AuraSpacing.md),
              SideMenuItem(
                key: const ValueKey('side-menu-chats'),
                icon: Icons.chat_bubble_outline,
                label: l10n.sideMenuChats,
                selected: selected == SideMenuDestination.chats,
                onTap: () => _go(context, '/chat'),
              ),
              SideMenuItem(
                key: const ValueKey('side-menu-projects'),
                icon: Icons.folder_outlined,
                label: l10n.sideMenuProjects,
                selected: selected == SideMenuDestination.projects,
                onTap: () => _go(context, '/engineer-projects'),
              ),
              SideMenuItem(
                key: const ValueKey('side-menu-code'),
                icon: Icons.code,
                label: l10n.sideMenuCode,
                selected: selected == SideMenuDestination.code,
                onTap: () => _go(context, '/engineer-history'),
              ),
              // The tasks Copilot saves (owner decision F-8). Not in the desktop app, which has no
              // Copilot and does not route the page.
              SideMenuItem(
                key: const ValueKey('side-menu-tasks'),
                icon: Icons.task_alt,
                label: l10n.sideMenuTasks,
                selected: selected == SideMenuDestination.tasks,
                onTap: () => _go(context, '/tasks'),
              ),
              const SizedBox(height: AuraSpacing.lg),
              _SectionHeading(l10n.sideMenuRecents),
              Expanded(child: _Recents(onChatsPage: selected == SideMenuDestination.chats)),
              Divider(height: 1, color: palette.border),
              _ProfileRow(
                selected: selected == SideMenuDestination.settings,
                onTap: () => _go(context, '/settings'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Brand extends StatelessWidget {
  const _Brand({required this.onSearch});

  final VoidCallback onSearch;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Row(
      children: [
        Container(
          width: 36,
          height: 36,
          padding: const EdgeInsets.all(5),
          decoration: BoxDecoration(
            gradient: palette.brandGradient,
            shape: BoxShape.circle,
          ),
          child: Image.asset('assets/app_icon.png', fit: BoxFit.contain),
        ),
        const SizedBox(width: AuraSpacing.md),
        Expanded(
          child: Text(
            'AURA',
            style: Theme.of(context).textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w800,
                  letterSpacing: 2.0,
                  color: palette.textPrimary,
                ),
          ),
        ),
        IconButton(
          key: const ValueKey('side-menu-search'),
          icon: Icon(Icons.search, color: palette.textSecondary),
          tooltip: context.l10n.sideMenuSearch,
          onPressed: onSearch,
        ),
      ],
    );
  }
}

/// The accent-filled New chat button, with dark ink on the light-blue accent (`onBrand`).
class _NewChatButton extends StatelessWidget {
  const _NewChatButton({required this.onPressed});

  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return SizedBox(
      height: 48,
      child: FilledButton.icon(
        key: const ValueKey('side-menu-new-chat'),
        style: FilledButton.styleFrom(
          backgroundColor: palette.brandFill,
          foregroundColor: palette.onBrand,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(AuraRadius.md)),
          textStyle: Theme.of(context).textTheme.labelLarge?.copyWith(fontWeight: FontWeight.w600),
        ),
        onPressed: onPressed,
        icon: const Icon(Icons.add),
        label: Text(context.l10n.sideMenuNewChat),
      ),
    );
  }
}

/// One of the side menu's destinations; [selected] when its page is open.
class SideMenuItem extends StatelessWidget {
  const SideMenuItem({
    super.key,
    required this.icon,
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final IconData icon;
  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final radius = BorderRadius.circular(AuraRadius.md);
    return Padding(
      padding: const EdgeInsets.only(top: AuraSpacing.xs),
      child: Semantics(
        button: true,
        selected: selected,
        child: Material(
          color: selected ? palette.surfaceVariant : Colors.transparent,
          borderRadius: radius,
          child: InkWell(
            borderRadius: radius,
            onTap: onTap,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.md),
              child: Row(
                children: [
                  Icon(icon, size: 20, color: selected ? palette.brandOnSurfaceText : palette.textSecondary),
                  const SizedBox(width: AuraSpacing.md),
                  Expanded(
                    child: Text(
                      label,
                      style: Theme.of(context).textTheme.titleSmall?.copyWith(
                            color: selected ? palette.brandOnSurfaceText : palette.textPrimary,
                            fontWeight: selected ? FontWeight.w600 : FontWeight.w500,
                          ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _SectionHeading extends StatelessWidget {
  const _SectionHeading(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsetsDirectional.only(start: AuraSpacing.md, bottom: AuraSpacing.sm),
        child: Text(
          text.toUpperCase(),
          style: TextStyle(
            color: AuraPalette.of(context).textSecondary,
            fontSize: 11,
            fontWeight: FontWeight.w700,
            letterSpacing: 1.2,
          ),
        ),
      );
}

/// The newest conversations, archived ones left out, from the same streams as the Chats list.
class _Recents extends ConsumerWidget {
  const _Recents({required this.onChatsPage});

  /// Whether the Chats page is open, so the conversation it shows is marked.
  final bool onChatsPage;

  /// The name the Chats list gives a conversation: the person's own title, else its first
  /// message, else a short id.
  static String _label(
    AppLocalizations l10n,
    String session,
    Map<String, String?> titles,
    Map<String, ChatConversation> settings,
  ) {
    final custom = settings[session]?.title;
    if (custom != null && !EncryptionService.isEnvelope(custom)) return custom;
    if (session == 'default_session') return l10n.chatDefaultSession;
    return titles[session] ?? l10n.chatSessionLabel(shortSessionId(session));
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final sessions = ref.watch(conversationsStreamProvider);
    final titles = ref.watch(conversationTitlesProvider).value ?? const <String, String?>{};
    final settings = ref.watch(conversationSettingsProvider).value ?? const <String, ChatConversation>{};
    final active = ref.watch(activeConversationIdProvider);
    final quiet = Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary);

    Widget note(String text) => Padding(
          padding: const EdgeInsetsDirectional.only(start: AuraSpacing.md, top: AuraSpacing.xs),
          child: Text(text, style: quiet),
        );

    return sessions.when(
      loading: () => const Padding(
        padding: EdgeInsets.all(AuraSpacing.md),
        child: Align(
          alignment: AlignmentDirectional.topStart,
          child: SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
        ),
      ),
      error: (_, _) => Align(alignment: AlignmentDirectional.topStart, child: note(l10n.sideMenuRecentsUnavailable)),
      data: (all) {
        final recent = [
          for (final s in all)
            if (!(settings[s]?.archived ?? false)) s,
        ].take(kSideMenuRecentsLimit).toList();
        if (recent.isEmpty) {
          return Align(alignment: AlignmentDirectional.topStart, child: note(l10n.sideMenuNoRecents));
        }
        return ListView.builder(
          key: const ValueKey('side-menu-recents'),
          padding: EdgeInsets.zero,
          itemCount: recent.length,
          itemBuilder: (context, index) {
            final session = recent[index];
            final selected = onChatsPage && session == active;
            return _RecentRow(
              key: ValueKey('side-menu-recent-$session'),
              label: _label(l10n, session, titles, settings),
              selected: selected,
              onTap: () {
                ref.read(chatViewModelProvider.notifier).selectSession(session);
                AuraSideMenu._go(context, '/chat');
              },
            );
          },
        );
      },
    );
  }
}

class _RecentRow extends StatelessWidget {
  const _RecentRow({super.key, required this.label, required this.selected, required this.onTap});

  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final radius = BorderRadius.circular(AuraRadius.sm);
    return Semantics(
      button: true,
      selected: selected,
      child: Material(
        color: selected ? palette.surfaceVariant : Colors.transparent,
        borderRadius: radius,
        child: InkWell(
          borderRadius: radius,
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm + 2),
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: palette.textSecondary),
            ),
          ),
        ),
      ),
    );
  }
}

/// The person's initial and name; opens Settings.
class _ProfileRow extends ConsumerWidget {
  const _ProfileRow({required this.selected, required this.onTap});

  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final name = profileDisplayName(ref.watch(authProvider).value, fallback: l10n.sideMenuSettings);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
      child: Semantics(
        button: true,
        selected: selected,
        hint: l10n.sideMenuOpenSettings,
        child: Material(
          color: selected ? palette.surfaceVariant : Colors.transparent,
          borderRadius: BorderRadius.circular(AuraRadius.md),
          child: InkWell(
            key: const ValueKey('side-menu-profile'),
            borderRadius: BorderRadius.circular(AuraRadius.md),
            onTap: onTap,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: AuraSpacing.sm),
              child: Row(
                children: [
                  ProfileInitialAvatar(name: name, radius: 20),
                  const SizedBox(width: AuraSpacing.md),
                  Expanded(
                    child: Text(
                      name,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: Theme.of(context).textTheme.titleSmall?.copyWith(color: palette.textPrimary),
                    ),
                  ),
                  Icon(Icons.tune, size: 20, color: palette.textSecondary),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// The name to show for the signed-in person: the display name, else the email, else [fallback].
String profileDisplayName(UserProfile? profile, {required String fallback}) {
  final name = profile?.displayName.trim() ?? '';
  if (name.isNotEmpty) return name;
  final email = profile?.email.trim() ?? '';
  return email.isNotEmpty ? email : fallback;
}

/// A round avatar with the first letter of [name], in the navy redesign's quiet accent.
class ProfileInitialAvatar extends StatelessWidget {
  const ProfileInitialAvatar({super.key, required this.name, this.radius = 20});

  final String name;
  final double radius;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final trimmed = name.trim();
    return ExcludeSemantics(
      child: CircleAvatar(
        radius: radius,
        backgroundColor: palette.surfaceVariant,
        child: trimmed.isEmpty
            ? Icon(Icons.person, size: radius, color: palette.brandOnSurfaceText)
            : Text(
                trimmed.characters.first.toUpperCase(),
                style: TextStyle(
                  color: palette.brandOnSurfaceText,
                  fontWeight: FontWeight.w600,
                  fontSize: radius * 0.8,
                ),
              ),
      ),
    );
  }
}
