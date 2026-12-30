/// Desktop IDE shell layout.
///
/// Main layout for the Desktop IDE (Windows and Linux): the title bar over
/// ActivityBar | PrimarySidebar | MainWorkspace | SecondarySidebar
library;

import 'package:aura_client/desktop/remote/remote_session_bridge.dart';
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/file_access.dart';
import 'package:aura_client/desktop/shell/activity_bar.dart';
import 'package:aura_client/desktop/shell/bottom_panel.dart';
import 'package:aura_client/desktop/shell/desktop_breakpoint.dart';
import 'package:aura_client/desktop/shell/desktop_commands.dart';
import 'package:aura_client/desktop/shell/status_bar.dart';
import 'package:aura_client/desktop/shell/desktop_shortcuts.dart';
import 'package:aura_client/desktop/shell/resize_handle.dart';
import 'package:aura_client/desktop/shell/title_bar.dart';
import 'package:aura_client/desktop/agent/agent_panel.dart';
import 'package:aura_client/desktop/editor/editor_empty_state.dart';
import 'package:aura_client/desktop/explorer/explorer_panel.dart';
import 'package:aura_client/desktop/git/git_panel.dart';
import 'package:aura_client/desktop/agent/agent_hub_panel.dart';
import 'package:aura_client/desktop/editor/editor_tab_bar.dart';
import 'package:aura_client/desktop/editor/code_editor_view.dart';
import 'package:aura_client/desktop/editor/quick_open_dialog.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/settings/ide_settings_view.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/search/search_panel.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/l10n/l10n.dart';
import '../../core/network/backend_reachability_banner.dart';

/// [child] is the currently routed `/ide/*` page (welcome or workspace
/// manager) — shown in the main content area only while no folder and no file
/// is open, the same way an IDE shows a "Get Started" view until there is
/// something to work on. With a folder and no file it is [EditorEmptyState];
/// the recent folders are then under File > Open Recent.
class DesktopShell extends ConsumerStatefulWidget {
  const DesktopShell({super.key, required this.child});

  final Widget child;

  @override
  ConsumerState<DesktopShell> createState() => _DesktopShellState();
}

class _DesktopShellState extends ConsumerState<DesktopShell> {
  StreamSubscription<IdeEvent>? _eventSub;

  /// The regions of the last build: which panels are floating over the editor area right now.
  ShellRegions? _regions;

  /// The first menu of the title bar, which F10 opens.
  final _firstMenu = MenuController();

  /// The folder the refreshes below were last asked for, and whether its git status has been.
  String? _openedFolderId;
  bool _askedGitStatus = false;

  @override
  void initState() {
    super.initState();
    _eventSub = ref.read(ideEventBusProvider).stream.listen((event) {
      if (event is ShowQuickOpenRequested) _showQuickOpen();
      if (event is ShowCommandPaletteRequested) _showCommandPalette();
      if (event is ShowSettingsRequested && mounted) _openSettings(event.category);
      // Opening or picking a file shows the file, even when it was already the active tab.
      if ((event is TabOpened || event is TabActivated) && mounted) {
        ref.read(layoutNotifierProvider.notifier).closeSettings();
      }
    });
    ref.listenManual(
      workspaceNotifierProvider.select((w) {
        final folder = w.activeWorkspace;
        if (folder == null) return null;
        return (
          id: folder.id,
          root: folder.rootPath,
          shared: w.hostdRoots.any((r) => r.path == folder.rootPath),
        );
      }),
      (_, folder) => _refreshForFolder(folder),
      fireImmediately: true,
    );
    // File access starts with AURA when the person chose that, and how it ends is recorded for as
    // long as the IDE is open.
    ref.listenManual(fileAccessEndProvider, (_, _) {});
    unawaited(ref.read(fileAccessWithAppProvider.future));
  }

  /// What Source Control's badge counts, asked for when a folder opens, so it is right before the
  /// panel is first shown: the git status, once the folder is shared with the daemon (which refuses
  /// any other). The agent's task branches are no longer counted there (2026-12-13): the Agent
  /// panel's Tasks tab asks for them when it is shown.
  void _refreshForFolder(({String id, String root, bool shared})? folder) {
    if (folder == null) {
      _openedFolderId = null;
      return;
    }
    if (folder.id != _openedFolderId) {
      _openedFolderId = folder.id;
      _askedGitStatus = false;
    }
    if (folder.shared && !_askedGitStatus) {
      _askedGitStatus = true;
      _afterBuild(() => ref.read(gitNotifierProvider.notifier).refresh(folder.id, folder.root));
    }
  }

  /// A refresh changes a provider at once, which is not allowed while widgets are being built.
  void _afterBuild(void Function() action) {
    WidgetsBinding.instance
      ..addPostFrameCallback((_) {
        if (mounted) action();
      })
      ..ensureVisualUpdate();
  }

  @override
  void dispose() {
    _eventSub?.cancel();
    super.dispose();
  }

  void _openSettings(IdeSettingsCategory category) {
    final notifier = ref.read(layoutNotifierProvider.notifier);
    // Settings is drawn on the editor area, so a panel floating over it would hide it.
    if (_regions?.secondaryFloating ?? false) notifier.toggleSecondarySidebar();
    if (_regions?.primaryFloating ?? false) notifier.togglePrimarySidebar();
    notifier.openSettings(category);
  }

  void _showQuickOpen() {
    final root = ref.read(workspaceNotifierProvider).activeWorkspace?.rootPath;
    if (root == null) return;
    showDialog<void>(
      context: context,
      builder: (context) => QuickOpenDialog(
        workspaceRoot: root,
        onOpenFile: (relativePath) {
          final workspaceId = ref.read(workspaceNotifierProvider).activeWorkspaceId ?? '';
          ref.read(editorNotifierProvider.notifier).openTab(
                tabId: relativePath,
                path: relativePath,
                workspaceId: workspaceId,
              );
        },
      ),
    );
  }

  void _showCommandPalette() {
    showAuraCommandPalette(
      context,
      // Built at open time, not held: whether a command can run right now is
      // a snapshot of this moment, and the palette does not outlive it.
      commands: buildDesktopCommands(
        ref,
        platform: Theme.of(context).platform,
        // This State's context outlives the palette, so Save can still ask and report through it.
        context: context,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    // Register the IDE density tokens for this subtree only (see
    // aura_ide_density.dart): the global V2 theme deliberately leaves them
    // out so mobile layouts are untouched. Built through a Map (not a list
    // literal) so every type is exact -- no generic inference is involved:
    // `Map.of` preserves the registry's own value type, and `copyWith` takes
    // exactly `Iterable<ThemeExtension<dynamic>>`.
    final appTheme = Theme.of(context);
    final Map<Object, ThemeExtension<dynamic>> ideExtensions =
        Map<Object, ThemeExtension<dynamic>>.of(appTheme.extensions);
    ideExtensions[AuraIdeDensity] = AuraIdeDensity.defaultDensity;
    final ideTheme = appTheme.copyWith(extensions: ideExtensions.values);

    // A different file coming to the front (the one before it was closed, renamed or deleted)
    // takes Settings down with it.
    ref.listen(
      editorNotifierProvider.select((s) => s.activeTab?.id),
      (_, _) => ref.read(layoutNotifierProvider.notifier).closeSettings(),
    );

    // The LayoutBuilder sits outside DesktopShortcuts on purpose: the Escape
    // binding that dismisses a floating panel has to be registered at or
    // above the Focus that DesktopShortcuts autofocuses, or shortcut
    // resolution -- which walks *up* from the focused node -- never reaches
    // it. So the breakpoint has to be known before that Focus is built.
    return LayoutBuilder(
      builder: (context, constraints) {
        final breakpoint = DesktopBreakpoint.of(constraints.maxWidth);
        final layoutState = ref.watch(layoutNotifierProvider);
        final regions = ShellRegions.resolve(
          breakpoint: breakpoint,
          showPrimarySidebar: layoutState.showPrimarySidebar,
          showSecondarySidebar: layoutState.showSecondarySidebar,
          preferredPrimaryWidth: layoutState.primarySidebarWidth,
          preferredSecondaryWidth: layoutState.secondarySidebarWidth,
          availableWidth: constraints.maxWidth,
          activityBarWidth: AuraIdeDensity.defaultDensity.activityBarWidth,
        );
        _regions = regions;

        return DesktopShortcuts(
          // Only bound while something is actually floating, so Escape keeps
          // its usual meaning everywhere else.
          onDismissOverlay: regions.hasFloatingPanel
              ? () => _dismissTopPanel(ref, regions)
              : null,
          onOpenMenuBar: () => _firstMenu.isOpen ? _firstMenu.close() : _firstMenu.open(),
          child: Theme(
            data: ideTheme,
            child: RemoteSessionBridge(
              child: Scaffold(
              body: Column(
                children: [
                  // Above the panels, so a floating one never covers the menus or the window
                  // buttons.
                  IdeTitleBar(
                    menuController: _firstMenu,
                    agentPanelFloating: regions.secondaryFloating,
                    sidebarFloating: regions.primaryFloating,
                  ),
                  // The status bar already shows the server state in a word; this is the
                  // sentence that says what it means for the user's work (UX-16).
                  const BackendReachabilityBanner(),
                  Expanded(child: _ShellBody(regions: regions, child: widget.child)),
                ],
              ),
            ),
            ),
          ),
        );
      },
    );
  }
}

/// Closes whatever is on top: the AI panel sits over the Explorer, so it goes
/// first. Shared by the scrim and the Escape binding so the two can never
/// disagree about which panel "dismiss" means.
void _dismissTopPanel(WidgetRef ref, ShellRegions regions) {
  final notifier = ref.read(layoutNotifierProvider.notifier);
  if (regions.secondaryFloating) {
    notifier.toggleSecondarySidebar();
  } else {
    notifier.togglePrimarySidebar();
  }
}

/// The shell's own content, split out so it rebuilds against the density
/// tokens registered by the [Theme] above it rather than the app theme.
class _ShellBody extends ConsumerWidget {
  const _ShellBody({required this.regions, required this.child});

  /// Every width decision is already resolved here — see [ShellRegions]. This
  /// widget renders that answer and does no layout arithmetic of its own,
  /// which is what makes the rules testable without building the Explorer,
  /// the editor and the agent panel to look at them.
  final ShellRegions regions;
  final Widget child;

  Widget _primaryPanel(PrimarySidebarPanel panel, AuraPalette palette, {double elevation = 0}) => Material(
        color: palette.background,
        elevation: elevation,
        child: switch (panel) {
          PrimarySidebarPanel.explorer => const ExplorerPanel(),
          PrimarySidebarPanel.search => const SearchPanel(),
          PrimarySidebarPanel.sourceControl => const GitPanel(),
          PrimarySidebarPanel.agent => const AgentHubPanel(),
        },
      );

  Widget _chatPanel(AuraPalette palette, {double elevation = 0}) => Material(
        color: palette.panel,
        elevation: elevation,
        child: const AgentPanel(),
      );

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final ideDensity = context.ideDensity;
    final palette = AuraPalette.of(context);
    final layoutState = ref.watch(layoutNotifierProvider);
    final hasActiveTab = ref.watch(editorNotifierProvider).activeTab != null;
    final hasFolder = ref.watch(workspaceNotifierProvider.select((w) => w.activeWorkspace != null));

    final shell = Column(
      children: [
        Expanded(
          child: Row(
            children: [
              SizedBox(
                width: ideDensity.activityBarWidth,
                child: ActivityBar(agentPanelFloating: regions.secondaryFloating),
              ),
              if (regions.primaryDocked) ...[
                SizedBox(
                  width: regions.primaryWidth,
                  child: _primaryPanel(layoutState.primarySidebarPanel, palette),
                ),
                ResizeHandle(
                  axis: ResizeHandleAxis.horizontal,
                  onDelta: (dx) =>
                      ref.read(layoutNotifierProvider.notifier).adjustPrimarySidebarWidth(dx),
                ),
              ],
              // Main workspace area
              Expanded(
                child: LayoutBuilder(
                  builder: (context, constraints) {
                    // IDE-8: the bottom panel may not take the editor's last [kMinEditorHeight]
                    // pixels. The height shown is clamped to the room this window has now, and the
                    // notifier is told that room so drags stop there and a shorter window shrinks it.
                    final room = constraints.maxHeight - (layoutState.showBottomPanel ? kResizeHandleExtent : 0);
                    final bottomPanelHeight = clampBottomPanelHeight(
                      layoutState.bottomPanelHeight,
                      availableHeight: room,
                    );
                    final layoutNotifier = ref.read(layoutNotifierProvider.notifier);
                    if (room.isFinite && layoutNotifier.bottomPanelAvailableHeight != room) {
                      // Not during build: a provider may not change while the tree is being built.
                      WidgetsBinding.instance.addPostFrameCallback((_) {
                        if (context.mounted) layoutNotifier.setBottomPanelAvailableHeight(room);
                      });
                    }
                    return Column(
                      children: [
                        Expanded(
                          child: _EditorArea(
                            showSettings: layoutState.showSettings,
                            shows: (file: hasActiveTab, folder: hasFolder),
                            child: hasActiveTab
                                ? Column(
                                    children: [
                                      const EditorTabBar(),
                                      const Expanded(child: CodeEditorView()),
                                    ],
                                  )
                                : hasFolder
                                    ? const EditorEmptyState()
                                    // The routed page's barrier blocks the semantics painted before
                                    // it (title bar, rail, panels) up to the nearest container.
                                    : Semantics(container: true, child: child),
                          ),
                        ),
                        if (layoutState.showBottomPanel)
                          ResizeHandle(
                            axis: ResizeHandleAxis.vertical,
                            // The handle sits above the bottom panel, so dragging it up
                            // (negative dy) should grow the panel -- hence the negation.
                            onDelta: (dy) =>
                                ref.read(layoutNotifierProvider.notifier).adjustBottomPanelHeight(-dy),
                          ),
                        if (layoutState.showBottomPanel)
                          SizedBox(
                            height: bottomPanelHeight,
                            child: const BottomPanel(),
                          ),
                      ],
                    );
                  },
                ),
              ),
              if (regions.secondaryDocked) ...[
                ResizeHandle(
                  axis: ResizeHandleAxis.horizontal,
                  // The handle sits to the left of the secondary sidebar, so dragging it
                  // left (negative dx) should grow the panel -- hence the negation.
                  onDelta: (dx) =>
                      ref.read(layoutNotifierProvider.notifier).adjustSecondarySidebarWidth(-dx),
                ),
                SizedBox(
                  width: regions.secondaryWidth,
                  child: _chatPanel(palette),
                ),
              ],
            ],
          ),
        ),
        // Status bar
        SizedBox(
          height: ideDensity.statusBarHeight,
          child: StatusBar(
            agentPanelFloating: regions.secondaryFloating,
            sidebarFloating: regions.primaryFloating,
          ),
        ),
      ],
    );

    // A Stack whether or not anything floats: a different tree would rebuild the whole shell when
    // a panel starts or stops floating, and the bottom panel would lose the tab it was asked for.
    return Stack(
      fit: StackFit.expand,
      children: [
        shell,
        // A floating panel covers the editor, so it gets a scrim: without one
        // there is no indication that the content behind it is not the thing
        // being interacted with, and no way to dismiss it by pointer except
        // by finding the same activity-bar item again.
        //
        // The scrim starts after the activity bar and stops above the status
        // bar. Covering them meant a click on any of their items only closed
        // the panel, so reaching a destination took two clicks; both handle
        // floating panels themselves (see ActivityBar._openPrimary).
        if (regions.hasFloatingPanel)
          PositionedDirectional(
            start: ideDensity.activityBarWidth,
            top: 0,
            end: 0,
            bottom: ideDensity.statusBarHeight,
            child: _OverlayScrim(onDismiss: () => _dismissTopPanel(ref, regions)),
          ),
        if (regions.primaryFloating && !regions.secondaryFloating)
          PositionedDirectional(
            start: ideDensity.activityBarWidth,
            top: 0,
            bottom: ideDensity.statusBarHeight,
            width: regions.primaryWidth,
            child: _primaryPanel(layoutState.primarySidebarPanel, palette, elevation: AuraElevation.floating),
          ),
        if (regions.secondaryFloating)
          PositionedDirectional(
            // In compact the AI panel takes the whole content area rather
            // than a sliver of it -- a chat column 200px wide is not usable.
            start: regions.secondaryFillsContentArea ? ideDensity.activityBarWidth : null,
            end: 0,
            top: 0,
            bottom: ideDensity.statusBarHeight,
            width: regions.secondaryFillsContentArea ? null : regions.secondaryWidth,
            child: _chatPanel(palette, elevation: AuraElevation.floating),
          ),
      ],
    );
  }
}

/// The files (or the welcome page), with Settings drawn over them while it is open.
///
/// Settings is not an editor tab, so what is underneath stays mounted and untouched -- buffers,
/// cursor, undo history, hot exit. It is hidden and cannot hold focus meanwhile, so nothing typed
/// in Settings can land in a file that is not on screen; closing Settings gives focus back.
class _EditorArea extends StatefulWidget {
  const _EditorArea({required this.showSettings, required this.shows, required this.child});

  final bool showSettings;

  /// Which of the welcome page, the empty editor and the files [child] is.
  final ({bool file, bool folder}) shows;
  final Widget child;

  @override
  State<_EditorArea> createState() => _EditorAreaState();
}

class _EditorAreaState extends State<_EditorArea> {
  /// Holds no focus of its own: it says whether focus is somewhere in this area, and takes it
  /// when there is nothing better to give it back to, so the IDE's shortcuts still reach.
  final _focus = FocusNode(debugLabel: 'IdeEditorArea', skipTraversal: true);

  /// What had focus when Settings opened.
  FocusNode? _before;

  /// The page the shell is on, to tell whether a dialog or another screen is over it.
  ModalRoute<Object?>? _route;

  @override
  void initState() {
    super.initState();
    FocusManager.instance.addListener(_reclaimFocus);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // Depending on the route also runs this when a dialog over the IDE closes.
    _route = ModalRoute.of(context);
    WidgetsBinding.instance.addPostFrameCallback((_) => _reclaimFocus());
  }

  /// Focus left on the page around the shell is focus no shortcut hears. It gets there when
  /// what had it goes while a dialog is up -- Open Folder replaces the welcome page behind its
  /// grant offer, after [_keepFocusInTheShell] has stood aside for the dialog. Closing the
  /// dialog may or may not move focus, so this runs both on a focus change and on that close.
  void _reclaimFocus() {
    if (!mounted || !(_route?.isCurrent ?? false)) return;
    if (FocusManager.instance.primaryFocus == _focus.enclosingScope) _focus.requestFocus();
  }

  @override
  void didUpdateWidget(_EditorArea oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.showSettings == oldWidget.showSettings) {
      if (widget.shows != oldWidget.shows && !widget.showSettings) _keepFocusInTheShell();
      return;
    }
    if (widget.showSettings) {
      // Read here, before the files below are excluded from focus.
      _before = FocusManager.instance.primaryFocus;
    } else {
      final wasInSettings = _focus.hasFocus;
      WidgetsBinding.instance.addPostFrameCallback((_) => _giveFocusBack(wasInSettings));
    }
  }

  /// Focus that was in what [_EditorArea.child] no longer shows leaves the shell with it, and the
  /// IDE's shortcuts only hear keys from inside: take it, unless something else has it.
  void _keepFocusInTheShell() {
    final route = ModalRoute.of(context);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      // A dialog over the IDE keeps its focus.
      if (!mounted || !(route?.isCurrent ?? true)) return;
      final current = FocusManager.instance.primaryFocus;
      if (current == null || current is FocusScopeNode) _focus.requestFocus();
    });
  }

  void _giveFocusBack(bool wasInSettings) {
    final before = _before;
    _before = null;
    if (!mounted) return;
    // Settings can also close because a file was opened from elsewhere; focus that is somewhere
    // of its own stays there.
    final current = FocusManager.instance.primaryFocus;
    if (!wasInSettings && current != null && current is! FocusScopeNode) return;
    // `parent` is null once a node has left the tree.
    if (before != null && before.parent != null && before is! FocusScopeNode && before.canRequestFocus) {
      before.requestFocus();
    } else {
      _focus.requestFocus();
    }
  }

  @override
  void dispose() {
    FocusManager.instance.removeListener(_reclaimFocus);
    _focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    // The same widgets whether or not Settings is open: a different tree would rebuild the child.
    return Focus(
      focusNode: _focus,
      includeSemantics: false,
      child: Material(
        color: AuraPalette.of(context).surface,
        child: Stack(
          fit: StackFit.expand,
          children: [
            Visibility(
              visible: !widget.showSettings,
              maintainState: true,
              child: ExcludeFocus(excluding: widget.showSettings, child: widget.child),
            ),
            if (widget.showSettings) const IdeSettingsView(),
          ],
        ),
      ),
    );
  }
}

class _OverlayScrim extends StatelessWidget {
  const _OverlayScrim({required this.onDismiss});

  final VoidCallback onDismiss;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: context.l10n.ideClosePanel,
      child: GestureDetector(
        onTap: onDismiss,
        child: ColoredBox(color: Colors.black.withValues(alpha: 0.32)),
      ),
    );
  }
}
