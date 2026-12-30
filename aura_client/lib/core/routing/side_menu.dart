import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../features/auth/presentation/auth_provider.dart';
import '../../features/chat/data/chat_repository.dart';
import '../../features/chat/presentation/chat_view_model.dart';
import '../../features/chat/presentation/widgets/chats_list_view.dart';
import '../../features/inbox/data/inbox_items.dart';
import '../../features/inbox/presentation/inbox_page.dart';
import '../../features/search/presentation/search_page.dart';
import '../../l10n/l10n.dart';
import '../design_system/design_system.dart';
import 'app_destinations.dart';

/// How many waiting things the side menu names before it points to Notifications for the rest.
const kSideMenuWaitingLimit = 3;

/// The phone's one menu (simpler app, step 2, 2026-12-30): a search over chats, files and tasks, the
/// bell, New chat, the three places (Code, Tasks, Library), what needs the person when something
/// does, then every chat by day with the pins first and the archive last, and the person's profile
/// row, which opens Settings. It took over the chat page's own drawer of chats. The [Drawer] it sits
/// in opens from the start side, so on the right in Arabic.
class AuraSideMenu extends ConsumerWidget {
  const AuraSideMenu({super.key, required this.uri});

  /// The location the shell is showing, for the selected entry.
  final Uri uri;

  /// Closes the drawer this menu sits in, then opens [location].
  static void _go(BuildContext context, String location) {
    Scaffold.maybeOf(context)?.closeDrawer();
    context.go(location);
  }

  /// Closes the menu and stacks [location], so Back returns to the page the menu was opened over.
  /// The page already open is not stacked on itself.
  void _push(BuildContext context, String location) {
    Scaffold.maybeOf(context)?.closeDrawer();
    if (uri.path == location) return;
    unawaited(context.push(location));
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final selected = appDestinationFor(uri);
    final waiting = ref.watch(needsYouItemsProvider);

    void close() => Scaffold.maybeOf(context)?.closeDrawer();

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
              Row(
                children: [
                  Expanded(child: _SearchField(onTap: () => _push(context, SearchPage.path))),
                  const SizedBox(width: AuraSpacing.sm),
                  _Bell(
                    waiting: waiting.length,
                    selected: selected == AppDestination.inbox,
                    onTap: () => _push(context, InboxPage.path),
                  ),
                ],
              ),
              const SizedBox(height: AuraSpacing.md),
              Expanded(
                child: ChatsListView(
                  key: const ValueKey('side-menu-chats-list'),
                  inSideMenu: true,
                  sessions: ref.watch(conversationsStreamProvider),
                  activeSessionId:
                      selected == AppDestination.chats ? ref.watch(activeConversationIdProvider) : null,
                  onLeave: close,
                  waitingConversationIds: {for (final item in waiting) ?item.chatId},
                  waitingRows: [
                    for (final (i, item) in waiting.take(kSideMenuWaitingLimit).indexed)
                      _WaitingRow(
                        key: ValueKey('side-menu-waiting-$i'),
                        item: item,
                        onOpen: () {
                          close();
                          openInboxItem(context, ref, item);
                        },
                      ),
                    if (waiting.length > kSideMenuWaitingLimit)
                      Align(
                        alignment: AlignmentDirectional.centerStart,
                        child: TextButton(
                          key: const ValueKey('side-menu-waiting-all'),
                          onPressed: () => _push(context, InboxPage.path),
                          child: Text(l10n.sideMenuWaitingAll(waiting.length)),
                        ),
                      ),
                  ],
                  leading: [
                    SliverToBoxAdapter(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          _NewChatButton(onPressed: () {
                            ref.read(chatViewModelProvider.notifier).startNewSession();
                            _go(context, '/chat');
                          }),
                          const SizedBox(height: AuraSpacing.sm),
                          SideMenuItem(
                            key: const ValueKey('side-menu-code'),
                            icon: Icons.code,
                            label: l10n.sideMenuCode,
                            selected: selected == AppDestination.code,
                            onTap: () => _go(context, AppDestination.code.location),
                          ),
                          // The tasks Copilot saves (owner decision F-8), with goals and life projects
                          // beside them until they go in step 6.
                          SideMenuItem(
                            key: const ValueKey('side-menu-tasks'),
                            icon: Icons.check_circle_outline,
                            label: l10n.sideMenuTasks,
                            selected: selected == AppDestination.tasks,
                            onTap: () => _go(context, AppDestination.tasks.location),
                          ),
                          SideMenuItem(
                            key: const ValueKey('side-menu-library'),
                            icon: Icons.local_library_outlined,
                            label: l10n.sideMenuLibrary,
                            selected: selected == AppDestination.library,
                            onTap: () => _go(context, AppDestination.library.location),
                          ),
                          const SizedBox(height: AuraSpacing.lg),
                        ],
                      ),
                    ),
                  ],
                  trailing: const [SliverToBoxAdapter(child: SizedBox(height: AuraSpacing.lg))],
                ),
              ),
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

/// Looks like a search box and opens the search page, where the keyboard is.
class _SearchField extends StatelessWidget {
  const _SearchField({required this.onTap});

  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final radius = BorderRadius.circular(AuraRadius.pill);
    return Semantics(
      button: true,
      child: Material(
        color: palette.surfaceVariant,
        borderRadius: radius,
        child: InkWell(
          key: const ValueKey('side-menu-search'),
          borderRadius: radius,
          onTap: onTap,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 48),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
              child: Row(
                children: [
                  Icon(Icons.search, size: 20, color: palette.textSecondary),
                  const SizedBox(width: AuraSpacing.sm),
                  Expanded(
                    child: Text(
                      context.l10n.sideMenuSearch,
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
      ),
    );
  }
}

/// Opens Notifications. The number is how many things need the person; a bare dot is unread news.
class _Bell extends ConsumerWidget {
  const _Bell({required this.waiting, required this.selected, required this.onTap});

  final int waiting;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final news = ref.watch(unreadNewsProvider);
    final said = [
      l10n.sideMenuInbox,
      if (waiting > 0) l10n.inboxBadgeLabel(waiting),
      if (news > 0) l10n.unreadNotifications(news),
    ].join('. ');
    return Semantics(
      selected: selected,
      child: IconButton(
        key: const ValueKey('side-menu-inbox'),
        tooltip: said,
        onPressed: onTap,
        icon: Badge(
          key: const ValueKey('side-menu-inbox-count'),
          isLabelVisible: waiting > 0 || news > 0,
          backgroundColor: palette.brandFill,
          textColor: palette.onBrand,
          label: waiting > 0 ? Text(waiting > 99 ? '99+' : '$waiting') : null,
          child: Icon(
            selected ? Icons.notifications : Icons.notifications_outlined,
            color: selected ? palette.brandOnSurfaceText : palette.textSecondary,
          ),
        ),
      ),
    );
  }
}

/// One thing that waits on the person: what it is, what it waits for, and Open.
class _WaitingRow extends StatelessWidget {
  const _WaitingRow({super.key, required this.item, required this.onOpen});

  final InboxItem item;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final (icon, line) = inboxItemLook(context.l10n, item);
    return Semantics(
      button: item.opens,
      child: InkWell(
        borderRadius: BorderRadius.circular(AuraRadius.md),
        onTap: item.opens ? onOpen : null,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 48),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: AuraSpacing.sm),
            child: Row(
              children: [
                Icon(icon, size: 20, color: palette.warning),
                const SizedBox(width: AuraSpacing.md),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        item.title ?? context.l10n.approvalCenterUnknownChat,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: text.bodyMedium?.copyWith(color: palette.textPrimary, fontWeight: FontWeight.w600),
                      ),
                      Text(
                        line,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: text.bodySmall?.copyWith(color: palette.textSecondary),
                      ),
                    ],
                  ),
                ),
                if (item.opens) ...[
                  const SizedBox(width: AuraSpacing.sm),
                  Text(
                    context.l10n.inboxOpen,
                    style: text.labelLarge?.copyWith(color: palette.brandOnSurfaceText),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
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

/// One of the side menu's places; [selected] when its page is open.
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
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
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
                  Icon(Icons.settings_outlined, size: 20, color: palette.textSecondary),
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
