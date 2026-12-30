import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../features/auth/presentation/auth_provider.dart';
import '../../features/chat/data/chat_repository.dart';
import '../../features/chat/presentation/chat_view_model.dart';
import '../../features/chat/presentation/open_conversation.dart';
import '../../features/chat/presentation/widgets/chat_sidebar.dart' show conversationLabel;
import '../../features/command_palette/command_palette.dart';
import '../../features/inbox/data/inbox_items.dart';
import '../../l10n/l10n.dart';
import '../database/database.dart' show ChatConversation;
import '../design_system/design_system.dart';
import 'app_destinations.dart';

/// How many recent conversations the side menu lists. The full list, with search, pins and the
/// archive, stays on the Chats page.
const kSideMenuRecentsLimit = 8;

/// The phone side menu (navy redesign, PR 4; simpler app layout, 2026-12-13): New chat, the
/// Inbox, Chats, Code, Plan and Library destinations, the most recent conversations, and the
/// person's profile row, which opens Settings. It replaces the bottom navigation bar on phones
/// (width under 768). The [Drawer] it sits in opens from the start side, so on the right in Arabic.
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
    final selected = appDestinationFor(uri);
    final waiting = ref.watch(inboxBadgeCountProvider);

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
              // What waits on the person: held approvals and updates (the Inbox).
              SideMenuItem(
                key: const ValueKey('side-menu-inbox'),
                icon: Icons.inbox_outlined,
                label: l10n.sideMenuInbox,
                badge: waiting,
                selected: selected == AppDestination.inbox,
                onTap: () => _go(context, AppDestination.inbox.location),
              ),
              SideMenuItem(
                key: const ValueKey('side-menu-chats'),
                icon: Icons.chat_bubble_outline,
                label: l10n.sideMenuChats,
                selected: selected == AppDestination.chats,
                onTap: () => _go(context, AppDestination.chats.location),
              ),
              SideMenuItem(
                key: const ValueKey('side-menu-code'),
                icon: Icons.code,
                label: l10n.sideMenuCode,
                selected: selected == AppDestination.code,
                onTap: () => _go(context, AppDestination.code.location),
              ),
              // Tasks, goals and life projects (the tasks Copilot saves, owner decision F-8).
              SideMenuItem(
                key: const ValueKey('side-menu-plan'),
                icon: Icons.event_note_outlined,
                label: l10n.sideMenuPlan,
                hint: l10n.sideMenuPlanHint,
                selected: selected == AppDestination.plan,
                onTap: () => _go(context, AppDestination.plan.location),
              ),
              SideMenuItem(
                key: const ValueKey('side-menu-library'),
                icon: Icons.local_library_outlined,
                label: l10n.sideMenuLibrary,
                hint: l10n.sideMenuLibraryHint,
                selected: selected == AppDestination.library,
                onTap: () => _go(context, AppDestination.library.location),
              ),
              const SizedBox(height: AuraSpacing.lg),
              _SectionHeading(l10n.sideMenuRecents),
              Expanded(child: _Recents(onChatsPage: selected == AppDestination.chats)),
              Divider(height: 1, color: palette.border),
              _ProfileRow(
                selected: selected == AppDestination.settings,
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

/// One of the side menu's destinations; [selected] when its page is open. A [hint] names what it
/// holds in quiet text after the label; a [badge] above zero shows how many things wait there.
class SideMenuItem extends StatelessWidget {
  const SideMenuItem({
    super.key,
    required this.icon,
    required this.label,
    required this.selected,
    required this.onTap,
    this.hint,
    this.badge = 0,
  });

  final IconData icon;
  final String label;
  final bool selected;
  final VoidCallback onTap;
  final String? hint;
  final int badge;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final radius = BorderRadius.circular(AuraRadius.md);
    final hint = this.hint;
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
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: Theme.of(context).textTheme.titleSmall?.copyWith(
                            color: selected ? palette.brandOnSurfaceText : palette.textPrimary,
                            fontWeight: selected ? FontWeight.w600 : FontWeight.w500,
                          ),
                    ),
                  ),
                  if (hint != null)
                    Flexible(
                      child: Padding(
                        padding: const EdgeInsetsDirectional.only(start: AuraSpacing.sm),
                        child: Text(
                          hint,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(color: palette.textDisabled, fontSize: 12),
                        ),
                      ),
                    ),
                  if (badge > 0) ...[
                    const SizedBox(width: AuraSpacing.sm),
                    _CountPill(count: badge),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// How many things wait on a menu item, read out in words.
class _CountPill extends StatelessWidget {
  const _CountPill({required this.count});

  final int count;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Semantics(
      label: context.l10n.inboxBadgeLabel(count),
      excludeSemantics: true,
      child: Container(
        key: const ValueKey('side-menu-inbox-count'),
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: 2),
        decoration: BoxDecoration(
          color: palette.brandFill,
          borderRadius: BorderRadius.circular(AuraRadius.pill),
        ),
        child: Text(
          count > 99 ? '99+' : '$count',
          style: TextStyle(color: palette.onBrand, fontSize: 12, fontWeight: FontWeight.w700),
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
        final code = ref.watch(codeConversationIdsProvider);
        return ListView.builder(
          key: const ValueKey('side-menu-recents'),
          padding: EdgeInsets.zero,
          itemCount: recent.length,
          itemBuilder: (context, index) {
            final session = recent[index];
            final selected = onChatsPage && session == active;
            return _RecentRow(
              code: code.contains(session),
              key: ValueKey('side-menu-recent-$session'),
              label: conversationLabel(l10n, session, titles, settings),
              selected: selected,
              onTap: () {
                Scaffold.maybeOf(context)?.closeDrawer();
                openConversation(context, ref, session);
              },
            );
          },
        );
      },
    );
  }
}

class _RecentRow extends StatelessWidget {
  const _RecentRow({super.key, required this.label, required this.selected, required this.onTap, this.code = false});

  /// A Code session, which opens on its Code page.
  final bool code;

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
            child: Row(
              children: [
                if (code) ...[
                  Icon(Icons.code, size: 16, color: palette.textSecondary, semanticLabel: context.l10n.chatOpensInCode),
                  const SizedBox(width: AuraSpacing.sm),
                ],
                Expanded(
                  child: Text(
                    label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: palette.textSecondary),
                  ),
                ),
              ],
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
  const ProfileInitialAvatar({super.key, required this.name, this.radius = 20, this.photoUrl});

  final String name;
  final double radius;

  /// The account's own photo, drawn over the letter. While it loads, or when it cannot, the letter
  /// shows.
  final String? photoUrl;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final photo = photoUrl;
    final hasPhoto = photo != null && photo.isNotEmpty;
    final trimmed = name.trim();
    return ExcludeSemantics(
      child: CircleAvatar(
        radius: radius,
        backgroundColor: palette.surfaceVariant,
        foregroundImage: hasPhoto ? NetworkImage(photo) : null,
        onForegroundImageError: hasPhoto ? (_, _) {} : null,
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
