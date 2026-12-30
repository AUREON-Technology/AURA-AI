import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../features/auth/presentation/auth_provider.dart';
import '../../features/auth/presentation/desktop_sign_in_page.dart';
import '../../features/auth/presentation/linked_accounts_page.dart';
import '../../features/auth/presentation/two_step_page.dart';
import '../../features/auth/presentation/login_page.dart';
import '../../features/auth/presentation/profile_page.dart';
import '../../features/automations/presentation/automations_page.dart';
import '../../features/chat/presentation/chat_page.dart';
import '../../features/chat/presentation/chat_route_extra.dart';
import '../../features/command_palette/command_palette.dart';
import '../shortcuts/shortcut_reference.dart';
import '../platform/browser_address.dart';
import '../sync/sync_alert_banner.dart';
import '../network/backend_reachability_banner.dart';
import '../../features/engineering/presentation/agent_task_detail_page.dart';
import '../../features/engineering/presentation/agent_tasks_page.dart';
import '../../features/engineering/presentation/new_project_page.dart';
import '../../features/engineering/presentation/engineer_notifications_page.dart';
import '../../features/engineering/presentation/engineer_projects_page.dart';
import '../../features/engineering/presentation/computers_page.dart';
import '../../features/engineering/presentation/engineer_remote_session_page.dart';
import '../../features/engineering/presentation/engineer_home_page.dart';
import '../../features/engineering/data/engineer_file_repository.dart' show EngineerFileTarget;
import '../../features/engineering/presentation/engineer_file_page.dart';
import '../../features/engineering/presentation/engineer_session_page.dart';
import '../../features/engineering/presentation/cloud_session_page.dart';
import '../../features/engineering/data/code_start.dart' show NewSessionRequest;
import '../../features/engineering/presentation/engineer_workspaces_page.dart';
import '../../features/engineering/presentation/engineer_preferences_page.dart';
import '../../features/agents/presentation/custom_agents_page.dart';
import '../../features/skills/presentation/skills_page.dart';
import '../../features/engineering/presentation/agent_activity_center_page.dart';
import '../../features/engineering/presentation/describe_task_page.dart';
import '../../features/engineering/presentation/github_connection_page.dart';
import '../../features/engineering/presentation/host_daemon_page.dart';
import '../../features/engineering/presentation/host_file_browser_page.dart';
import '../../features/feedback/presentation/feedback_page.dart';
import '../../features/knowledge/presentation/knowledge_center_page.dart';
import '../../features/knowledge/presentation/knowledge_graph_page.dart';
import '../../features/models/presentation/model_manager_page.dart';
import '../../features/onboarding/presentation/onboarding_gate.dart';
import '../../features/onboarding/presentation/onboarding_page.dart';
import '../../features/projects/presentation/projects_page.dart';
import '../../features/goals/presentation/goals_page.dart';
import '../../features/hubs/presentation/library_hub_page.dart';
import '../../features/generated_files/presentation/my_files_page.dart';
import '../../features/hubs/presentation/plan_hub_page.dart';
import '../../features/inbox/data/inbox_items.dart';
import '../../features/inbox/presentation/inbox_page.dart';
import '../../features/tasks/presentation/tasks_page.dart';
import '../../features/settings/presentation/backend_environment_page.dart';
import '../../features/settings/presentation/appearance_page.dart';
import '../../features/settings/presentation/settings_group_page.dart';
import '../../features/settings/presentation/settings_groups.dart';
import '../../features/search/presentation/search_page.dart';
import '../../features/settings/presentation/settings_page.dart';
import '../../features/settings/presentation/tools_page.dart';
import '../../features/workspaces/presentation/invite_accept_page.dart';
import '../../features/workspaces/presentation/pending_invite.dart';
import '../../features/approvals/presentation/approvals_page.dart';
import '../../features/permissions/presentation/permissions_page.dart';
import '../../features/workspaces/presentation/plan_page.dart';
import '../../features/workspaces/presentation/shared_chats_page.dart';
import '../../features/workspaces/presentation/team_settings_page.dart';
import '../../l10n/l10n.dart';
import '../../features/voice_live/presentation/live_voice_page.dart';
import '../config/app_links.dart';
import '../design_system/design_system.dart';
import '../platform/aura_platform.dart';
import '../platform/web_capabilities.dart';
import '../../desktop/shell/desktop_ide_unavailable_page.dart';
import '../../desktop/shell/desktop_shell.dart';
import '../../desktop/workspace/workspace_welcome_page.dart';
import '../../desktop/workspace/workspace_manager_page.dart';
import 'app_destinations.dart';
import 'pending_page.dart';
import 'side_menu.dart';
import 'side_menu_scope.dart';

class ShellLayout extends ConsumerWidget {
  final Widget child;

  /// Whether this is the web build, which lays Settings out as a menu beside its open page on a wide
  /// window. A parameter only so a test can ask the web's answer on the test host.
  @visibleForTesting
  final bool isWeb;

  const ShellLayout({super.key, required this.child, this.isWeb = kIsWeb});

  /// The shell's tabs. The Windows desktop app is the IDE and You; every other build is the one
  /// AURA app's places ([AppDestination]): Chats, Code, Tasks, Library, Notifications and Settings
  /// (Chats, Code and Settings were named Copilot, Engineer and You before the navy redesign). On a
  /// phone they are in the side menu; on a wider window, the rail's.
  static List<({IconData icon, IconData selected, String label, String location})> _tabs(
    AppLocalizations? l10n,
  ) {
    if (isDesktopIde) {
      return [
        (
          icon: Icons.dashboard_customize_outlined,
          selected: Icons.dashboard_customize,
          label: l10n?.settingsDesktopIdeTitle ?? 'Desktop IDE',
          location: '/ide',
        ),
        (
          icon: Icons.person_outline,
          selected: Icons.person,
          label: l10n?.navYou ?? 'You',
          location: '/settings',
        ),
      ];
    }
    return [
      for (final destination in AppDestination.values)
        switch (destination) {
          AppDestination.inbox => (
              icon: Icons.notifications_outlined,
              selected: Icons.notifications,
              label: l10n?.sideMenuInbox ?? 'Notifications',
              location: destination.location,
            ),
          AppDestination.chats => (
              icon: Icons.chat_bubble_outline,
              selected: Icons.chat_bubble,
              label: l10n?.sideMenuChats ?? 'Chats',
              location: destination.location,
            ),
          AppDestination.code => (
              icon: Icons.code_outlined,
              selected: Icons.code,
              label: l10n?.sideMenuCode ?? 'Code',
              location: destination.location,
            ),
          AppDestination.plan => (
              icon: Icons.check_circle_outline,
              selected: Icons.check_circle,
              label: l10n?.sideMenuTasks ?? 'Tasks',
              location: destination.location,
            ),
          AppDestination.library => (
              icon: Icons.local_library_outlined,
              selected: Icons.local_library,
              label: l10n?.sideMenuLibrary ?? 'Library',
              location: destination.location,
            ),
          AppDestination.settings => (
              icon: Icons.settings_outlined,
              selected: Icons.settings,
              label: l10n?.sideMenuSettings ?? 'Settings',
              location: destination.location,
            ),
        },
    ];
  }

  /// The tabs Ctrl+1, Ctrl+2 and Ctrl+3 open, by their index in [_tabs]: the desktop app's two,
  /// and elsewhere Chats, Code and Settings, as before the menu grew.
  static List<int> get _shortcutTabs => isDesktopIde
      ? const [0, 1]
      : [for (final destination in appShortcutDestinations) AppDestination.values.indexOf(destination)];

  /// Engineer's pages, which the Engineer tab opens.
  static bool isEngineerPath(String path) =>
      path.startsWith('/engineer-session') ||
      path.startsWith('/engineer-cloud-session') ||
      path.startsWith('/engineer-cloud-files') ||
      path.startsWith('/engineer-file') ||
      path.startsWith('/engineer-history') ||
      path.startsWith('/engineer-activity') ||
      path.startsWith('/engineer-remote-control') ||
      path.startsWith('/engineer-remote-session') ||
      path.startsWith('/engineer-projects') ||
      path.startsWith('/engineer-notifications') ||
      path.startsWith('/engineer-workspaces') ||
      path.startsWith('/engineer-preferences') ||
      path.startsWith('/engineer-tasks') ||
      path.startsWith('/engineer-runs') ||
      path.startsWith('/engineer-subtasks') ||
      path.startsWith(kAgentActivityPath) ||
      path.startsWith('/github-connect') ||
      path.startsWith('/engineer-daemon');

  /// The query flag the Settings menu adds when it opens one of Code's pages (remote control,
  /// GitHub, preferences) in its own detail pane. It keeps the menu on screen and the rail on
  /// Settings for that page, where the same page reached from Code is a Code one.
  static const fromSettingsParam = 'from';
  static const fromSettingsValue = 'settings';

  /// The flag's value from before Settings was called You. A link or a page restored by the
  /// browser may still carry it, and it means the same.
  static const _legacyFromYouValue = 'you';

  /// Whether [uri] is a Code page opened from the Settings menu.
  static bool isOpenedFromSettings(Uri uri) {
    if (!isEngineerPath(uri.path)) return false;
    final from = uri.queryParameters[fromSettingsParam];
    return from == fromSettingsValue || from == _legacyFromYouValue;
  }

  /// Whether [path] is the Settings menu itself. `/you` is its old address, which the app
  /// redirects; a shell built without that redirect (a test) still routes it.
  static bool isSettingsRoot(String path) => path == '/settings' || path == '/you';

  /// Pages that draw the side menu button in their own AppBar (or header), so the phone shell adds
  /// none: the side menu's destinations.
  static bool drawsOwnSideMenuButton(String path) =>
      path.startsWith('/chat') ||
      path == '/engineer-history' ||
      path == InboxPage.path ||
      path == PlannerHubPage.path ||
      path == LibraryHubPage.path ||
      isSettingsRoot(path);

  int _calculateSelectedIndex(BuildContext context) {
    // The desktop shell only ever shows the IDE and You; You is index 1 there.
    if (isDesktopIde) return 1;
    return AppDestination.values.indexOf(appDestinationFor(GoRouterState.of(context).uri));
  }

  void _onDestinationSelected(BuildContext context, int index) =>
      context.go(_tabs(null)[index].location);

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final selectedIndex = _calculateSelectedIndex(context);
    final width = MediaQuery.of(context).size.width;
    final isMobile = width < 768;
    final isWide = width >= 1100;
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;

    // Each bound for Control and Command, from the list the shortcut reference shows.
    final shortcutTabs = _shortcutTabs;
    final tabCount = shortcutTabs.length;
    final shortcuts = <ShortcutActivator, VoidCallback>{
      for (final key in bothModifiers(AppShortcutKeys.palette)) key: () => showCommandPalette(context, ref),
      for (final key in bothModifiers(AppShortcutKeys.reference))
        key: () => showShortcutReference(context, tabCount: tabCount, web: isWeb),
      if (!isWeb)
        for (final (index, tabKey) in appTabKeys.take(tabCount).indexed)
          for (final key in bothModifiers(tabKey)) key: () => _onDestinationSelected(context, shortcutTabs[index]),
    };

    // A phone: the side menu in place of a bottom bar (navy redesign, plan decision 2). The desktop
    // app keeps its two tabs at every width.
    if (isMobile && !isDesktopIde) {
      final uri = GoRouterState.of(context).uri;
      return CallbackShortcuts(
        bindings: shortcuts,
        child: Focus(
          autofocus: true,
          child: Scaffold(
            drawer: AuraSideMenu(uri: uri),
            body: Builder(
              builder: (scaffoldContext) => SideMenuScope(
                open: () => Scaffold.of(scaffoldContext).openDrawer(),
                // The banner sits above the routed screen rather than inside any one of them, so
                // an unsaved change is visible wherever the user happens to be. It renders
                // nothing when there is nothing to say.
                child: SafeArea(
                  child: Column(
                    children: [
                      const BackendReachabilityBanner(),
                      const SyncAlertBanner(),
                      Expanded(child: _PhoneMenuFallback(uri: uri, child: child)),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      );
    }

    if (isMobile) {
      return CallbackShortcuts(
        bindings: shortcuts,
        child: Focus(
          autofocus: true,
          child: Scaffold(
            // The banner sits above the routed screen rather than inside any
            // one of them, so an unsaved change is visible wherever the user
            // happens to be. It renders nothing when there is nothing to say.
            body: SafeArea(
              child: Column(
                children: [
                  const BackendReachabilityBanner(),
                  const SyncAlertBanner(),
                  Expanded(child: child),
                ],
              ),
            ),
            bottomNavigationBar: NavigationBar(
              selectedIndex: selectedIndex,
              onDestinationSelected: (index) =>
                  _onDestinationSelected(context, index),
              destinations: [
                for (final tab in _tabs(l10n))
                  NavigationDestination(
                    icon: Icon(tab.icon),
                    selectedIcon: Icon(tab.selected),
                    label: tab.label,
                  ),
              ],
            ),
          ),
        ),
      );
    }

    // What waits, on the Notifications item. The desktop app has none.
    final attention = isDesktopIde ? null : ref.watch(attentionProvider);
    return CallbackShortcuts(
      bindings: shortcuts,
      child: Focus(
        autofocus: true,
        child: Scaffold(
          body: Row(
            children: [
              NavigationRail(
                selectedIndex: selectedIndex,
                onDestinationSelected: (index) =>
                    _onDestinationSelected(context, index),
                // Wide windows get a labelled sidebar; a narrower window keeps the compact rail.
                extended: isWide,
                minExtendedWidth: 232,
                labelType: isWide
                    ? NavigationRailLabelType.none
                    : NavigationRailLabelType.all,
                leading: isDesktopIde
                    ? Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [_RailBrand(extended: isWide), _BackToIde(extended: isWide)],
                      )
                    : _RailBrand(extended: isWide),
                // A short window must not clip the destinations.
                scrollable: true,
                destinations: [
                  for (final tab in _tabs(l10n))
                    NavigationRailDestination(
                      icon: _RailIcon(
                        icon: tab.icon,
                        attention: tab.location == AppDestination.inbox.location ? attention : null,
                      ),
                      selectedIcon: _RailIcon(
                        icon: tab.selected,
                        attention: tab.location == AppDestination.inbox.location ? attention : null,
                      ),
                      label: Text(tab.label),
                    ),
                ],
              ),
              VerticalDivider(thickness: 1, width: 1, color: palette.border),
              Expanded(
                child: Column(
                  children: [
                    const BackendReachabilityBanner(),
                    const SyncAlertBanner(),
                    Expanded(
                      child: _WebContentFrame(
                        isWeb: isWeb,
                        uri: GoRouterState.of(context).uri,
                        child: child,
                      ),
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

/// How the web build frames the routed screen on a wide window.
///
/// - Chats (`/chat`) and the Code run list lay themselves out (list and detail panes).
/// - Every other screen is, to the navigation, part of **Settings** (`_calculateSelectedIndex`): with
///   room for two panes it opens beside the Settings menu, and the menu stays put while the page
///   changes. `/settings` itself shows a prompt in the detail pane. An Engineer page the Settings
///   menu opened (`?from=settings`) is one of these too.
/// - Engineer's other pages, and any screen too narrow to split, stay one column, centered at a
///   readable width. The gutters beside an Engineer page are painted in the Engineer background
///   (the theme only wraps the page itself, so the shell's colour would otherwise show as bands).
///
/// The routed page is kept under one [GlobalKey], so crossing the split width (a resize, a zoom)
/// moves it between layouts instead of rebuilding it: a form half filled in stays filled in.
///
/// Off the web, and on a narrow window, it returns [child] as it was, so the mobile app is
/// unchanged.
class _WebContentFrame extends StatefulWidget {
  const _WebContentFrame({required this.isWeb, required this.uri, required this.child});

  final bool isWeb;
  final Uri uri;
  final Widget child;

  @override
  State<_WebContentFrame> createState() => _WebContentFrameState();
}

class _WebContentFrameState extends State<_WebContentFrame> {
  final _pageKey = GlobalKey(debugLabel: 'web-content-page');

  /// Whether the open page was reached from the Settings menu itself (the location just left `/settings`).
  /// Only then can a stack under it be nothing but the menu.
  bool _leftYou = false;

  @override
  void didUpdateWidget(_WebContentFrame old) {
    super.didUpdateWidget(old);
    // Rebuilds for a resize carry the same location and must not forget where the page came from.
    if (old.uri.path != widget.uri.path) _leftYou = ShellLayout.isSettingsRoot(old.uri.path);
  }

  @override
  Widget build(BuildContext context) {
    final path = widget.uri.path;
    // History, Activity and the tasks list split into list and detail themselves (UX-10), so
    // they get the whole width rather than a reading column.
    if (!widget.isWeb ||
        path.startsWith('/chat') ||
        path.startsWith('/engineer-history') ||
        path == '/engineer-tasks') {
      return widget.child;
    }
    final page = KeyedSubtree(key: _pageKey, child: widget.child);
    // The Inbox, Plan and Library are menu items of their own, not pages of Settings: a readable
    // column, with nothing beside it.
    if (isMenuHubPath(path)) return AuraReadableWidth(enabled: true, child: page);
    return LayoutBuilder(
      builder: (context, box) {
        final engineerPage = ShellLayout.isEngineerPath(path) && !ShellLayout.isOpenedFromSettings(widget.uri);
        final youPage = !engineerPage;
        if (youPage && masterDetailSplits(box.maxWidth, isWeb: widget.isWeb)) {
          final l10n = context.l10n;
          return AuraMasterDetail(
            master: AuraPaneScope(selectedPath: path, child: const SettingsPage()),
            detail: ShellLayout.isSettingsRoot(path)
                ? AuraDetailPlaceholder(
                    icon: Icons.tune_outlined,
                    title: l10n.webYouPaneTitle,
                    message: l10n.webYouPaneMessage,
                  )
                : _SplitStackReset(
                    uri: widget.uri,
                    overYou: _leftYou,
                    onFlattened: () => _leftYou = false,
                    child: page,
                  ),
          );
        }
        final column = AuraReadableWidth(enabled: true, child: page);
        if (engineerPage) {
          final dark = Theme.of(context).brightness == Brightness.dark;
          return ColoredBox(
            color: (dark ? AuraPalette.dark : AuraPalette.light).background,
            child: column,
          );
        }
        // A page the wide layout opened with `go` has nothing under it once the window narrows,
        // so it would have no way back to the menu.
        return _NarrowYouPage(uri: widget.uri, child: column);
      },
    );
  }
}

/// On a phone, every page at the bottom of the shell's stack needs a way to the side menu. The
/// side menu's own destinations draw the button in their AppBar ([sideMenuLeading]); any other
/// page reached with `go` (the command palette, a notification, Chats' Memory button) gets a slim
/// bar with the button above it. A page stacked on top (`push`) keeps its back arrow and gets
/// nothing extra.
///
/// Whether something is stacked is only known once the navigator below has been updated, which is
/// after this widget builds, so it is read after the frame.
class _PhoneMenuFallback extends StatefulWidget {
  const _PhoneMenuFallback({required this.uri, required this.child});

  final Uri uri;
  final Widget child;

  @override
  State<_PhoneMenuFallback> createState() => _PhoneMenuFallbackState();
}

class _PhoneMenuFallbackState extends State<_PhoneMenuFallback> {
  bool _stacked = false;

  void _readStack() {
    if (!mounted) return;
    final stacked = GoRouter.of(context).canPop();
    if (stacked != _stacked) setState(() => _stacked = stacked);
  }

  @override
  Widget build(BuildContext context) {
    WidgetsBinding.instance.addPostFrameCallback((_) => _readStack());
    final bare = ShellLayout.drawsOwnSideMenuButton(widget.uri.path) || _stacked;
    return Column(
      children: [
        if (!bare)
          Material(
            key: const ValueKey('side-menu-fallback-bar'),
            color: AuraPalette.of(context).background,
            child: const Align(
              alignment: AlignmentDirectional.centerStart,
              child: SideMenuButton(),
            ),
          ),
        // Keyed so the page keeps its state when the bar comes or goes.
        Expanded(key: const ValueKey('side-menu-page'), child: widget.child),
      ],
    );
  }
}

/// A Settings page opened with `go` while the window was wide has a stack of one. Narrowed, it would
/// show no back arrow, so this adds a slim bar that leads back to the Settings menu. A page that was
/// stacked on top (`push`) already has its own arrow and gets nothing extra.
///
/// Whether something is stacked is only known once the navigator below has been updated, which is
/// after this widget builds, so it is read after the frame.
class _NarrowYouPage extends StatefulWidget {
  const _NarrowYouPage({required this.uri, required this.child});

  final Uri uri;
  final Widget child;

  @override
  State<_NarrowYouPage> createState() => _NarrowYouPageState();
}

class _NarrowYouPageState extends State<_NarrowYouPage> {
  bool _stacked = false;

  void _readStack() {
    if (!mounted) return;
    final stacked = GoRouter.of(context).canPop();
    if (stacked != _stacked) setState(() => _stacked = stacked);
  }

  @override
  Widget build(BuildContext context) {
    WidgetsBinding.instance.addPostFrameCallback((_) => _readStack());
    if (ShellLayout.isSettingsRoot(widget.uri.path) || _stacked) return widget.child;
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    return Column(
      children: [
        Material(
          color: palette.background,
          child: Align(
            alignment: AlignmentDirectional.centerStart,
            child: TextButton.icon(
              key: const ValueKey('web-back-to-you'),
              onPressed: () => context.go('/settings'),
              icon: const BackButtonIcon(),
              label: Text(l10n.sideMenuSettings),
            ),
          ),
        ),
        Expanded(child: widget.child),
      ],
    );
  }
}

/// A page stacked over `/you` (`push`) shows a back arrow that, in the wide layout, only lands on
/// the placeholder beside the menu. With the menu already on screen the stack is replaced by the
/// page itself, so the arrow is not drawn. Only a page reached straight from the menu is
/// flattened ([overYou]); a sub-page of the open page keeps the arrow that leads back to it.
class _SplitStackReset extends StatefulWidget {
  const _SplitStackReset({required this.uri, required this.overYou, required this.onFlattened, required this.child});

  final Uri uri;
  final bool overYou;
  final VoidCallback onFlattened;
  final Widget child;

  @override
  State<_SplitStackReset> createState() => _SplitStackResetState();
}

class _SplitStackResetState extends State<_SplitStackReset> {
  @override
  void initState() {
    super.initState();
    _checkAfterFrame();
  }

  @override
  void didUpdateWidget(_SplitStackReset old) {
    super.didUpdateWidget(old);
    if (old.uri != widget.uri || old.overYou != widget.overYou) _checkAfterFrame();
  }

  void _checkAfterFrame() => WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted || !widget.overYou) return;
        final router = GoRouter.of(context);
        if (!router.canPop()) return;
        widget.onFlattened();
        router.go(widget.uri.toString());
      });

  @override
  Widget build(BuildContext context) => widget.child;
}

/// The brand mark at the top of the wide-layout rail: the app icon on a
/// brand-gradient tile, with the wordmark beside it once the rail is extended.
class _RailBrand extends StatelessWidget {
  final bool extended;
  const _RailBrand({required this.extended});

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final mark = Container(
      width: 40,
      height: 40,
      padding: const EdgeInsets.all(6),
      decoration: BoxDecoration(
        gradient: palette.brandGradient,
        borderRadius: BorderRadius.circular(AuraRadius.md),
        boxShadow: [
          BoxShadow(
            color: palette.brand.withValues(alpha: 0.35),
            blurRadius: 16,
            offset: const Offset(0, 6),
          ),
        ],
      ),
      child: Image.asset('assets/app_icon.png', fit: BoxFit.contain),
    );
    final wordmark = Text(
      'AURA',
      style: Theme.of(context).textTheme.titleMedium?.copyWith(
        fontWeight: FontWeight.w800,
        letterSpacing: 2.0,
      ),
    );
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        AuraSpacing.lg,
        AuraSpacing.xl,
        AuraSpacing.lg,
        AuraSpacing.xl,
      ),
      child: extended
          ? SizedBox(
              width: 200,
              child: Row(
                children: [
                  mark,
                  const SizedBox(width: AuraSpacing.md),
                  wordmark,
                ],
              ),
            )
          : Column(
              children: [
                mark,
                const SizedBox(height: AuraSpacing.sm),
                Text(
                  'AURA',
                  style: Theme.of(context).textTheme.labelSmall?.copyWith(
                    fontWeight: FontWeight.w800,
                    letterSpacing: 1.0,
                  ),
                ),
              ],
            ),
    );
  }
}

/// The way back to the IDE from every full page of the desktop app. These pages open in this shell's
/// own navigator, which has nothing to go back to, so their app bars draw no arrow (desktop test,
/// 2026-12-30). The IDE keeps its folder, tabs and panels while a page is open.
class _BackToIde extends StatelessWidget {
  const _BackToIde({required this.extended});

  final bool extended;

  @override
  Widget build(BuildContext context) {
    final label = context.l10n.ideBackToIde;
    void back() => context.go('/ide');
    return Padding(
      padding: const EdgeInsets.only(left: AuraSpacing.sm, right: AuraSpacing.sm, bottom: AuraSpacing.md),
      child: extended
          ? TextButton.icon(
              key: const ValueKey('back-to-ide'),
              onPressed: back,
              icon: const BackButtonIcon(),
              label: Text(label),
            )
          : IconButton(
              key: const ValueKey('back-to-ide'),
              tooltip: label,
              onPressed: back,
              icon: const BackButtonIcon(),
            ),
    );
  }
}

/// A rail destination's icon, with how many things wait there, or a dot for unread news.
class _RailIcon extends StatelessWidget {
  const _RailIcon({required this.icon, required this.attention});

  final IconData icon;
  final Attention? attention;

  @override
  Widget build(BuildContext context) {
    final attention = this.attention;
    if (attention == null || (attention.waiting <= 0 && !attention.news)) return Icon(icon);
    final count = attention.waiting;
    return Semantics(
      label: count > 0 ? context.l10n.inboxBadgeLabel(count) : context.l10n.sideMenuNews,
      child: Badge(
        key: const ValueKey('rail-inbox-count'),
        label: count > 0 ? Text(count > 99 ? '99+' : '$count') : null,
        child: Icon(icon),
      ),
    );
  }
}

class RouterTransitionNotifier extends ChangeNotifier {
  final Ref _ref;

  RouterTransitionNotifier(this._ref) {
    _ref.listen(authProvider, (previous, next) {
      notifyListeners();
    });
    _ref.listen(onboardingGateProvider, (previous, next) {
      notifyListeners();
    });
  }
}

/// The app's redirect rules, apart from GoRouter so they can be tested.
///
/// Signed out, everything goes to `/login` -- including a session the backend
/// refused to renew, which `AuthNotifier.expireSession` ends so that this is
/// where the user lands (audit F-33).
///
/// The landing screen is the platform's home: Copilot on mobile, the IDE on
/// Windows. It is where AURA lands after sign-in or onboarding. A screen the
/// build does not show (Today, Life Hub, or the IDE on mobile) is sent there
/// too, see [isReachableRoute]. [pendingPage] is the page a link asked for while signed out
/// ([PendingPage]); it opens in the landing screen's place.
Future<String?> resolveAppRedirect({
  required bool isLoggedIn,
  required bool? onboarded,
  required String location,
  bool? desktop,
  bool hasPendingInvite = false,
  String? pendingPage,
}) async {
  final isDesktop = desktop ?? isDesktopIde;
  final home = landingRouteFor(desktop: isDesktop);
  final landing = pendingPage ?? home;
  final isLoggingIn = location == '/login';
  final isOnboarding = location == '/onboarding';

  // The page the desktop app opens in the browser to sign in (WP12) is for whoever is at this
  // browser, signed in to AURA here or not: never sent to login, onboarding or the landing screen.
  if (location == desktopSignInPath) return null;
  if (!isLoggedIn && !isLoggingIn) return '/login';
  if (isLoggedIn && isLoggingIn) {
    if (onboarded == false) return '/onboarding';
    // An invite link opened while signed out picks up where it left off (SaaS P1-F2).
    return hasPendingInvite ? '/invite' : landing;
  }
  if (isLoggedIn && onboarded == false && !isOnboarding) {
    return '/onboarding';
  }
  if (isLoggedIn && onboarded == true && isOnboarding) {
    // Invitees are usually new: the invite waits through onboarding too (F2 review #2).
    return hasPendingInvite ? '/invite' : landing;
  }
  if (isLoggedIn && !isReachableRoute(location, desktop: isDesktop)) {
    return home;
  }
  return null;
}

/// The `/ide` shell: the Desktop IDE on Windows and Linux (D-08, D-08b), and on every other
/// platform a page that says so and offers Home -- not the blank `SizedBox.shrink()` it used to be.
Widget desktopIdeShellBuilder(BuildContext context, GoRouterState state, Widget child) =>
    isDesktopIde ? DesktopShell(child: child) : const DesktopIdeUnavailablePage();

/// Screens the desktop app (Windows, Linux) shows besides the IDE: account,
/// settings and the local daemon, nothing else.
const _desktopScreens = [
  '/settings', '/you', '/profile', '/appearance', '/server-environment',
  // What AURA can use for this person, the desktop app's Engineer tools included.
  '/tools',
  // How much the Engineer asks before acting on this computer, and its lessons (audit C7).
  '/engineer-preferences',
  // This computer's daemon, which the IDE's Host panel opens as "Full settings": its executable
  // path, folder grants and output, plus the read-only browser under it.
  '/engineer-daemon',
  // Account screens of the customer workspace (SaaS P1-F2).
  '/workspaces', '/plan', '/sign-in-methods', '/two-step', '/invite', '/team-chats', '/approvals',
  // Settings > Permissions (ADR-085), beside Approvals in the IDE's Settings.
  '/permissions',
  // The agent tasks (WP-04, FR-002): the IDE's Tasks panel opens a task here, and so does a tap on
  // a "plan ready" or "approval needed" alert -- without this a task the server holds for the
  // person had no way to be seen or approved on Windows or Linux.
  '/engineer-tasks',
  // Tasks, runs and background work in one list (UX-09); the IDE's Tasks panel opens it.
  kAgentActivityPath,
  // The IDE's Settings lists GitHub under Connections, as You does (2026-12-13).
  '/github-connect',
];

/// Whether a signed-in build shows this screen. The mobile app has Chat and
/// Engineer, and no IDE; Today and Life Hub are hidden. The desktop app is
/// the IDE and the screens in `_desktopScreens`. Anything else is sent to the
/// landing screen.
bool isReachableRoute(String location, {required bool desktop}) {
  bool under(String root) => location == root || location.startsWith('$root/');
  if (desktop) {
    return under('/ide') || _desktopScreens.any(under);
  }
  if (under('/ide')) return false;
  return !(under('/today') || under('/life'));
}

/// Pages opened from a link outside the app, as a real path: the address the desktop app opens
/// (WP12), and the team invite link (`inviteLinkFor`, SaaS P1-F2).
const _webDeepLinkPaths = {desktopSignInPath, '/invite'};

/// Where a web build starts when the address bar already names a page the router must open
/// directly. The web build keeps Flutter's default hash URL strategy, under which a path such as
/// `https://app.example/invite?token=…` reaches the router as `/` -- an invite link opened in a
/// browser used to land on the home page with its token lost. This reads it back from [base] so
/// the page opens with its query intact. Null for every other address, which then starts as it
/// always has.
///
/// [basePath] is the path the app is served from (its `<base href>`): under `/app/`, the address
/// `/app/invite?token=…` is the invite page, not an unknown path.
@visibleForTesting
String? webDeepLinkLocation(Uri base, {String basePath = '/'}) {
  final prefix = basePath.replaceAll(RegExp(r'/+$'), '');
  var path = base.path;
  if (prefix.isNotEmpty) {
    if (path != prefix && !path.startsWith('$prefix/')) return null;
    path = path.substring(prefix.length);
  }
  if (!_webDeepLinkPaths.contains(path)) return null;
  return base.hasQuery ? '$path?${base.query}' : path;
}

/// The web start location, and -- for an invite -- the single-use token taken out of the real
/// address. Under the hash strategy the router only rewrites the `#fragment`, so the invite page's
/// own clean-up (`context.replace('/invite')`) never reached the `?token=` in the path: it stayed
/// in the address bar and in history. Dropped here, before anything else runs; the token travels
/// on in the router's initial location only.
String? _webInitialLocation() {
  final location = webDeepLinkLocation(Uri.base, basePath: browserBasePath());
  if (location != null && location.startsWith('/invite?')) dropAddressPathAndQuery();
  return location;
}

/// A page of the Engineer tab: shown in the Engineer theme, with the shell outside it. Every
/// route [ShellLayout.isEngineerPath] matches is one of these.
class EngineerRoute extends GoRoute {
  EngineerRoute({required super.path, super.redirect, required Widget Function(BuildContext, GoRouterState) page})
      : super(builder: (context, state) => EngineerTheme(child: page(context, state)));
}

/// Where `/you`, Settings' old address, goes: `/settings`, with the same query.
String youRedirect(Uri uri) =>
    Uri(path: '/settings', queryParameters: uri.queryParameters.isEmpty ? null : uri.queryParameters).toString();

/// Where an old address of a page that now sits under a tab of a menu item goes, on a build with
/// that menu (every build but the desktop IDE): the menu item's page, on that tab. Null keeps the
/// old page, as the desktop app does.
String? hubTabRedirect(String hub, String tab, {bool? desktop}) =>
    (desktop ?? isDesktopIde) ? null : Uri(path: hub, queryParameters: {'tab': tab}).toString();

/// Where a page that is now part of another one goes, on every build but the desktop IDE, which
/// keeps the page.
String? movedRedirect(String location, {bool? desktop}) => (desktop ?? isDesktopIde) ? null : location;

/// Where `/engineer-daemon/browse` goes when it was opened without the folder it browses
/// (typed URL, refresh): back to the daemon page, instead of a cast error. Null means proceed.
String? engineerDaemonBrowseRedirect(Object? extra) => extra is String ? null : '/engineer-daemon';

final routerProvider = Provider<GoRouter>((ref) {
  final notifier = RouterTransitionNotifier(ref);

  return GoRouter(
    initialLocation: (kIsWeb ? _webInitialLocation() : null) ?? appLandingRoute,
    refreshListenable: notifier,
    redirect: (context, state) async {
      final isLoggedIn = ref.read(authProvider).value != null;
      final inviteToken = state.uri.queryParameters['token'];
      if (!isLoggedIn && state.matchedLocation == '/invite' && inviteToken != null && inviteToken.isNotEmpty) {
        // Held in memory only, never in the URL we redirect to or on disk.
        ref.read(pendingInviteProvider.notifier).hold(inviteToken);
      }
      final pendingPage = ref.read(pendingPageProvider);
      if (!isLoggedIn) pendingPage.asked(state.uri, state.matchedLocation);
      final onboarded = ref.read(onboardingGateProvider);
      final target = await resolveAppRedirect(
        isLoggedIn: isLoggedIn,
        onboarded: onboarded,
        location: state.matchedLocation,
        hasPendingInvite: ref.read(pendingInviteProvider) != null,
        pendingPage: pendingPage.page,
      );
      if (isLoggedIn && onboarded == true) pendingPage.settle();
      return target;
    },
    routes: [
      GoRoute(path: '/login', builder: (context, state) => const LoginPage()),
      GoRoute(
        path: desktopSignInPath,
        builder: (context, state) => DesktopSignInPage(query: state.uri.queryParameters),
      ),
      GoRoute(
        path: '/onboarding',
        builder: (context, state) => const OnboardingPage(),
      ),
      GoRoute(path: '/home', redirect: (context, state) => '/today'),
      // Today and Life Hub are hidden. Their old links land on the platform's
      // home screen (Copilot on mobile, the IDE on Windows).
      GoRoute(path: '/today', redirect: (context, state) => appLandingRoute),
      GoRoute(path: '/life', redirect: (context, state) => appLandingRoute),
      GoRoute(
        path: '/calendar',
        redirect: (context, state) => '/life?type=calendar',
      ),
      GoRoute(
        path: '/finance',
        redirect: (context, state) => '/life?type=finance',
      ),
      GoRoute(
        path: '/health',
        redirect: (context, state) => '/life?type=health',
      ),
      // Settings was called You until the navy redesign; old links keep working, and so does a
      // query on them (`?from=you` is read like `?from=settings`).
      GoRoute(path: '/you', redirect: (context, state) => youRedirect(state.uri)),
      GoRoute(path: '/learning', redirect: (context, state) => '/feedback'),
      GoRoute(
        path: '/voice',
        // A browser has no streaming mic or PCM sink: back to the chat, not a dead screen.
        redirect: (context, state) => liveVoiceRouteAvailable() ? null : '/chat',
        builder: (context, state) => const LiveVoicePage(),
      ),
      ShellRoute(
        builder: (context, state, child) => ShellLayout(child: child),
        routes: [
          GoRoute(
            path: '/automations',
            builder: (context, state) => const AutomationsPage(),
          ),
          GoRoute(
            path: '/chat',
            builder: (context, state) =>
                ChatPage(initialQuery: chatInitialQueryFromExtra(state.extra)),
          ),
          // Notifications, the menu's search, and Tasks and Library. Tasks' hub is
          // `/planner`: `/plan` is the subscription page.
          GoRoute(path: InboxPage.path, builder: (context, state) => const InboxPage()),
          GoRoute(path: SearchPage.path, builder: (context, state) => const SearchPage()),
          GoRoute(
            path: PlannerHubPage.path,
            builder: (context, state) => PlannerHubPage(initialTab: state.uri.queryParameters['tab']),
          ),
          GoRoute(
            path: LibraryHubPage.path,
            // Two tabs moved to Settings > Personalization.
            redirect: (context, state) => switch (state.uri.queryParameters['tab']) {
              'memory' => SettingsGroup.personalization.path,
              'skills' => '/skills',
              _ => null,
            },
            builder: (context, state) => LibraryHubPage(initialTab: state.uri.queryParameters['tab']),
          ),
          GoRoute(
            path: '/settings',
            builder: (context, state) => const SettingsPage(),
          ),
          // Settings' pages of rows (Account, Personalization, Connected apps, Help). A group of the
          // old five opens the page that took over; any other name lands on Settings itself.
          GoRoute(
            path: '/settings/:group',
            redirect: (context, state) {
              final name = state.pathParameters['group'];
              return SettingsGroup.named(name) != null ? null : SettingsGroup.movedTo(name) ?? '/settings';
            },
            builder: (context, state) =>
                SettingsGroupPage(group: SettingsGroup.named(state.pathParameters['group'])!),
          ),
          GoRoute(path: '/plan', builder: (context, state) => const PlanPage()),
          GoRoute(path: '/approvals', builder: (context, state) => const ApprovalsPage()),
          // ADR-085: the default permission mode, saved rules, the always-asks list and activity.
          // `?session=` names the chat it was opened from, for a "This chat" rule.
          GoRoute(
            path: '/permissions',
            builder: (context, state) => PermissionsPage(sessionId: state.uri.queryParameters['session']),
          ),
          GoRoute(path: '/sign-in-methods', builder: (context, state) => const LinkedAccountsPage()),
          GoRoute(path: '/two-step', builder: (context, state) => const TwoStepPage()),
          GoRoute(path: '/invite', builder: (context, state) => InviteAcceptPage(token: state.uri.queryParameters['token'])),
          GoRoute(path: '/team-chats', builder: (context, state) => const SharedChatsPage()),
          GoRoute(
            path: '/team-chats/:sid',
            builder: (context, state) => SharedChatView(sharedId: state.pathParameters['sid']!),
          ),
          GoRoute(
            path: '/workspaces/:id',
            builder: (context, state) => TeamSettingsPage(workspaceId: state.pathParameters['id']!),
          ),
          // The desktop app keeps Profile as a page of its own; elsewhere it is part of Account.
          GoRoute(
            path: '/profile',
            redirect: (context, state) => movedRedirect(SettingsGroup.account.path),
            builder: (context, state) => const ProfilePage(),
          ),
          GoRoute(
            path: '/knowledge',
            redirect: (context, state) => hubTabRedirect(LibraryHubPage.path, 'knowledge'),
            builder: (context, state) => const KnowledgeCenterPage(),
          ),
          GoRoute(
            path: '/knowledge/graph',
            builder: (context, state) => const KnowledgeGraphPage(),
          ),
          // What AURA remembers is part of Personalization.
          GoRoute(path: '/memory', redirect: (context, state) => SettingsGroup.personalization.path),
          GoRoute(
            path: '/feedback',
            builder: (context, state) => const FeedbackPage(),
          ),
          // The desktop app keeps Tools as a page of its own (it has no Library).
          GoRoute(
            path: '/tools',
            redirect: (context, state) => hubTabRedirect(LibraryHubPage.path, 'tools'),
            builder: (context, state) => const ToolsPage(),
          ),
          GoRoute(
            path: '/appearance',
            builder: (context, state) => const AppearancePage(),
          ),
          GoRoute(
            path: '/server-environment',
            builder: (context, state) => const BackendEnvironmentPage(),
          ),
          // Old addresses of what is now on the Computers and the Plan and usage pages.
          GoRoute(path: '/desktop-devices', redirect: (context, state) => '/engineer-remote-control'),
          GoRoute(path: '/analytics', redirect: (context, state) => '/plan'),
          GoRoute(path: '/usage', redirect: (context, state) => '/plan'),
          GoRoute(
            path: '/models',
            builder: (context, state) => const ModelManagerPage(),
          ),
          // The desktop app's own page. Elsewhere asking is under Permissions, and lessons under
          // Personalization.
          EngineerRoute(
            path: '/engineer-preferences',
            redirect: (context, state) => movedRedirect('/permissions'),
            page: (context, state) => const EngineerPreferencesPage(),
          ),
          GoRoute(
            path: '/custom-agents',
            redirect: (context, state) => hubTabRedirect(LibraryHubPage.path, 'agents'),
            builder: (context, state) => const CustomAgentsPage(),
          ),
          GoRoute(
            path: '/skills',
            builder: (context, state) => const SkillsPage(),
          ),
          // The files AURA made (ADR-084): Library's My files tab; a page of its own on the desktop app.
          GoRoute(
            path: MyFilesPage.path,
            redirect: (context, state) => hubTabRedirect(LibraryHubPage.path, 'files'),
            builder: (context, state) => const MyFilesPage(),
          ),
          // Code's home: one list, over the box that starts anything new. `?plan=first` opens it with
          // "Show me the plan first" on. The Projects tab it had is a page of its own now.
          EngineerRoute(
            path: '/engineer-history',
            redirect: (context, state) =>
                state.uri.queryParameters['tab'] == 'projects' ? '/engineer-projects' : null,
            page: (context, state) => EngineerHomePage(planFirst: state.uri.queryParameters['plan'] == 'first'),
          ),
          EngineerRoute(
            path: '/engineer-session/:id',
            page: (context, state) {
              final start = state.extra is NewSessionRequest ? state.extra! as NewSessionRequest : null;
              return EngineerSessionPage(
                sessionId: state.pathParameters['id']!,
                initialMessage: start?.message,
                initialWorkspaceRoot: start?.workspaceRoot,
              );
            },
          ),
          EngineerRoute(
            path: '/engineer-cloud-session/:id',
            page: (context, state) {
              final start = state.extra is CloudSessionStart ? state.extra! as CloudSessionStart : null;
              return CloudSessionPage(
                sessionId: state.pathParameters['id']!,
                initialMessage: start?.message,
                sendInitial: start?.send ?? false,
              );
            },
          ),
          EngineerRoute(
            path: '/engineer-cloud-files/:id',
            page: (context, state) => EngineerChangedFilesPage(sessionId: state.pathParameters['id']!),
          ),
          EngineerRoute(
            path: '/engineer-file',
            page: (context, state) => state.extra is EngineerFileTarget
                ? EngineerFilePage(target: state.extra! as EngineerFileTarget)
                : const EngineerHomePage(),
          ),
          EngineerRoute(
            path: '/engineer-remote-control',
            page: (context, state) => const ComputersPage(),
          ),
          // The projects of the person's computers, from Code's menu.
          EngineerRoute(
            path: '/engineer-projects',
            page: (context, state) => const EngineerProjectsPage(),
          ),
          EngineerRoute(
            path: '/engineer-projects/:link/:project',
            page: (context, state) => EngineerProjectPage(
              linkId: state.pathParameters['link']!,
              projectId: state.pathParameters['project']!,
              name: state.extra is String ? state.extra! as String : null,
            ),
          ),
          EngineerRoute(
            path: '/engineer-remote-session/:id',
            page: (context, state) {
              final extra = state.extra;
              return EngineerRemoteSessionPage(
                sessionId: state.pathParameters['id']!,
                initialMessage: extra is RemoteSessionStart ? extra.message : (extra is String ? extra : null),
                sendInitial: extra is RemoteSessionStart && extra.send,
              );
            },
          ),
          EngineerRoute(
            path: '/engineer-notifications',
            page: (context, state) => const EngineerNotificationsPage(),
          ),
          // Everything AURA works on is in Code's one list. Alerts, saved links and older apps still
          // name the lists it took the place of.
          for (final path in ['/engineer-activity', '/engineer-runs', '/engineer-subtasks'])
            GoRoute(path: path, redirect: (context, state) => '/engineer-history'),
          EngineerRoute(
            path: '/engineer-workspaces',
            page: (context, state) => const EngineerWorkspacesPage(),
          ),
          // The desktop app keeps its lists of builds and of activity, and its New build page; elsewhere
          // they are Code's list and its box.
          EngineerRoute(
            path: '/engineer-tasks',
            redirect: (context, state) => movedRedirect('/engineer-history'),
            page: (context, state) => const AgentTasksPage(),
          ),
          // Before ':id', which would otherwise take "new" for a task id.
          EngineerRoute(
            path: '/engineer-tasks/new',
            redirect: (context, state) => movedRedirect('/engineer-history?plan=first'),
            page: (context, state) => const NewProjectPage(),
          ),
          EngineerRoute(
            path: '/engineer-tasks/describe',
            redirect: (context, state) => movedRedirect('/engineer-history'),
            page: (context, state) => const DescribeTaskPage(),
          ),
          EngineerRoute(
            path: '/engineer-tasks/:id',
            page: (context, state) => AgentTaskDetailPage(taskId: state.pathParameters['id']!),
          ),
          EngineerRoute(
            path: kAgentActivityPath,
            redirect: (context, state) => movedRedirect('/engineer-history'),
            page: (context, state) => const AgentActivityCenterPage(),
          ),
          EngineerRoute(
            path: '/github-connect',
            page: (context, state) => const GithubConnectionPage(),
          ),
          EngineerRoute(
            path: '/engineer-daemon',
            page: (context, state) => const HostDaemonPage(),
          ),
          EngineerRoute(
            path: '/engineer-daemon/browse',
            // The root travels in `extra`, which a typed URL or a refresh does not have.
            redirect: (context, state) => engineerDaemonBrowseRedirect(state.extra),
            page: (context, state) => HostFileBrowserPage(root: state.extra as String),
          ),
          GoRoute(
            path: '/projects',
            redirect: (context, state) => hubTabRedirect(PlannerHubPage.path, 'projects'),
            builder: (context, state) => const ProjectsPage(),
          ),
          GoRoute(
            path: '/goals',
            redirect: (context, state) => hubTabRedirect(PlannerHubPage.path, 'goals'),
            builder: (context, state) => const GoalsPage(),
          ),
          // Tasks came back for this release (owner decision F-8, 2026-12-10): Copilot's add_task
          // still runs, and a task it saves has to be somewhere the person can see, tick and delete.
          // The first tab of Plan now; it has no floating button of its own, so Ask Copilot shows.
          GoRoute(
            path: '/tasks',
            redirect: (context, state) => hubTabRedirect(PlannerHubPage.path, 'tasks'),
            builder: (context, state) => const TasksPage(),
          ),
        ],
      ),

      // Desktop IDE Shell Route (Windows and Linux; elsewhere a "not available" page)
      ShellRoute(
        builder: desktopIdeShellBuilder,
        routes: [
          GoRoute(
            path: '/ide',
            builder: (context, state) => const WorkspaceWelcomePage(),
          ),
          GoRoute(
            path: '/ide/workspace',
            builder: (context, state) => const WorkspaceManagerPage(),
          ),
        ],
      ),
    ],
  );
});
