/// The IDE's title bar (docs/design/aura-ide/main-window.jpg), and the window frame every other
/// screen of the desktop app gets while the system title bar is hidden.
///
/// In order: logo, menus, "`<file>` — `<folder>` — AURA AI IDE" (the part that moves the window),
/// command search, toggles for the primary sidebar, the panel and the chat, the inbox bell, then
/// the window buttons, which are drawn only when the app draws its own frame. They stay on the
/// physical right in Arabic, where the system puts them.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/inbox/inbox_button.dart';
import 'package:aura_client/desktop/shell/desktop_actions.dart';
import 'package:aura_client/desktop/shell/desktop_breakpoint.dart';
import 'package:aura_client/desktop/shell/desktop_commands.dart';
import 'package:aura_client/desktop/shell/menu/desktop_menus.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/window/window_chrome.dart';
import 'package:aura_client/l10n/l10n.dart';

/// "`<file>` — `<folder>` — `<product>`", leaving out a part that is absent.
String ideWindowTitle({String? file, String? folder, required String product}) =>
    [file, folder, product].whereType<String>().where((part) => part.isNotEmpty).join(' — ');

/// Below this width the search and layout toggles give way to the title; all three are also in
/// the View menu and on the keyboard.
const double _kNarrowTitleBar = 520;

class IdeTitleBar extends ConsumerWidget {
  const IdeTitleBar({
    super.key,
    this.menuController,
    this.agentPanelFloating = false,
    this.sidebarFloating = false,
  });

  /// Opens the first menu: what F10 does.
  final MenuController? menuController;

  /// The AI panel, or the primary sidebar, is floating over the content area (narrow windows),
  /// so the bottom panel is behind it.
  final bool agentPanelFloating;
  final bool sidebarFloating;

  /// Hides the bottom panel when it is in view. Otherwise closes whatever floats over it, which
  /// would leave it behind the scrim, and shows it.
  void _togglePanel(LayoutNotifier layout, {required bool panelShown}) {
    if (agentPanelFloating) layout.toggleSecondarySidebar();
    if (sidebarFloating) layout.togglePrimarySidebar();
    final covered = agentPanelFloating || sidebarFloating;
    if (!covered || !panelShown) layout.toggleBottomPanel();
  }

  /// Hides the primary sidebar when it is in view. A floating chat is drawn over it, so then, as
  /// the activity bar does, the chat closes and the sidebar is the one shown.
  void _toggleSidebar(LayoutNotifier layout, {required bool sidebarShown}) {
    if (agentPanelFloating) {
      layout.toggleSecondarySidebar();
      if (!sidebarShown) layout.togglePrimarySidebar();
      return;
    }
    layout.togglePrimarySidebar();
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final height = context.ideDensity.titleBarHeight;
    final chrome = ref.watch(windowChromeProvider);
    final layout = ref.watch(layoutNotifierProvider);
    final file = ref.watch(editorNotifierProvider.select((s) => s.activeTab?.title));
    final folder = ref.watch(workspaceNotifierProvider.select((s) => s.activeWorkspace?.displayName));
    final layoutNotifier = ref.read(layoutNotifierProvider.notifier);
    final mod = modifierLabel(Theme.of(context).platform);
    final title = ideWindowTitle(file: file, folder: folder, product: l10n.appNameIde);
    // Whether the bottom panel can be seen: open, with nothing floating over it.
    final panelInView = layout.showBottomPanel && !agentPanelFloating && !sidebarFloating;
    // The same for the primary sidebar: shown, with no chat floating over it.
    final sidebarInView = layout.showPrimarySidebar && !agentPanelFloating;

    return Material(
      color: palette.background,
      child: SizedBox(
        height: height,
        child: LayoutBuilder(
          builder: (context, constraints) {
            final width = constraints.maxWidth;
            final narrow = width < _kNarrowTitleBar;
            return _FrameRow(
              chrome: chrome,
              children: [
                const _Logo(),
                DesktopMenuBar(
                  compact: width < DesktopBreakpoint.compactMaxWidth,
                  controller: menuController,
                  height: height,
                ),
                Expanded(child: _TitleArea(chrome: chrome, title: title)),
                if (!narrow) ...[
                  _BarButton(
                    icon: Icons.search,
                    tooltip: l10n.ideTitleSearch('$mod+Shift+P'),
                    onPressed: () => ref.read(ideEventBusProvider).publish(const ShowCommandPaletteRequested()),
                  ),
                  _BarButton(
                    icon: Icons.vertical_split_outlined,
                    selected: sidebarInView,
                    tooltip: sidebarInView ? l10n.ideCmdHideSidebar : l10n.ideCmdShowSidebar,
                    onPressed: () => _toggleSidebar(layoutNotifier, sidebarShown: layout.showPrimarySidebar),
                  ),
                  _BarButton(
                    icon: Icons.horizontal_split_outlined,
                    selected: panelInView,
                    tooltip: panelInView ? l10n.ideCmdHidePanel : l10n.ideCmdShowPanel,
                    onPressed: () => _togglePanel(layoutNotifier, panelShown: layout.showBottomPanel),
                  ),
                  _BarButton(
                    icon: Icons.chat_bubble_outline,
                    selected: layout.showSecondarySidebar,
                    tooltip: layout.showSecondarySidebar ? l10n.ideTitleHideChat : l10n.ideTitleShowChat,
                    onPressed: layoutNotifier.toggleSecondarySidebar,
                  ),
                ],
                // Kept in a narrow window too: it is the one way to see what waits for the person.
                InboxButton(agentPanelFloating: agentPanelFloating),
                const SizedBox(width: AuraSpacing.xs),
              ],
            );
          },
        ),
      ),
    );
  }
}

/// [children] in the reading direction, then the window buttons on the physical right.
class _FrameRow extends StatelessWidget {
  const _FrameRow({required this.chrome, required this.children});

  final WindowChrome chrome;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final direction = Directionality.of(context);
    return Directionality(
      textDirection: TextDirection.ltr,
      child: Row(
        children: [
          Expanded(
            child: Directionality(textDirection: direction, child: Row(children: children)),
          ),
          if (chrome.isCustom) const WindowButtons(),
        ],
      ),
    );
  }
}

class _Logo extends StatelessWidget {
  const _Logo();

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(AuraRadius.sm),
        child: Image.asset('assets/app_icon.png', width: 18, height: 18, fit: BoxFit.contain, excludeFromSemantics: true),
      ),
    );
  }
}

/// The title, in the part of the bar that moves the window (and maximises it on a double click).
class _TitleArea extends StatelessWidget {
  const _TitleArea({required this.chrome, required this.title});

  final WindowChrome chrome;
  final String title;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return chrome.dragArea(
      child: SizedBox.expand(
        child: Center(
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm),
            child: Text(
              title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
            ),
          ),
        ),
      ),
    );
  }
}

class _BarButton extends StatelessWidget {
  const _BarButton({required this.icon, required this.tooltip, required this.onPressed, this.selected});

  final IconData icon;
  final String tooltip;
  final VoidCallback onPressed;

  /// For a toggle, whether what it controls is shown now.
  final bool? selected;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return IconButton(
      tooltip: tooltip,
      isSelected: selected,
      onPressed: onPressed,
      iconSize: 16,
      visualDensity: VisualDensity.compact,
      constraints: const BoxConstraints.tightFor(width: 32, height: 28),
      padding: EdgeInsets.zero,
      color: palette.textSecondary,
      selectedIcon: Icon(icon, color: palette.textPrimary),
      icon: Icon(icon),
    );
  }
}

/// Minimise, maximise and close, for a window whose system title bar is hidden. Always in this
/// order, left to right, at the physical right of the bar.
class WindowButtons extends ConsumerWidget {
  const WindowButtons({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final chrome = ref.watch(windowChromeProvider);
    return Directionality(
      textDirection: TextDirection.ltr,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          _WindowButton(icon: Icons.remove, label: l10n.ideWindowMinimize, onPressed: chrome.minimize),
          _WindowButton(icon: Icons.crop_square, label: l10n.ideWindowMaximize, onPressed: chrome.toggleMaximize),
          _WindowButton(
            icon: Icons.close,
            label: l10n.ideWindowClose,
            closes: true,
            onPressed: () => closeIdeWindow(ref),
          ),
        ],
      ),
    );
  }
}

class _WindowButton extends StatefulWidget {
  const _WindowButton({required this.icon, required this.label, required this.onPressed, this.closes = false});

  final IconData icon;
  final String label;
  final VoidCallback onPressed;

  /// The close button turns the danger colour under the pointer, as the system's does.
  final bool closes;

  @override
  State<_WindowButton> createState() => _WindowButtonState();
}

class _WindowButtonState extends State<_WindowButton> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final hoverFill = widget.closes ? palette.danger : palette.surfaceVariant;
    final iconColor = _hovered && widget.closes ? palette.onBrand : palette.textSecondary;
    final button = Semantics(
      container: true,
      button: true,
      label: widget.label,
      excludeSemantics: true,
      child: InkWell(
        onTap: widget.onPressed,
        onHover: (hovered) => setState(() => _hovered = hovered),
        hoverColor: hoverFill,
        child: SizedBox(
          width: kWindowButtonsWidth / 3,
          height: double.infinity,
          child: Icon(widget.icon, size: 16, color: iconColor),
        ),
      ),
    );
    // A tooltip needs an overlay, which the frame drawn above the app's navigator does not have;
    // the button is still named for screen readers there.
    return Overlay.maybeOf(context) == null ? button : Tooltip(message: widget.label, child: button);
  }
}

/// Whether [location] (a router location) is the IDE shell, `/ide` or a page under it, whose
/// own title bar is the window frame.
bool isIdeLocation(String? location) =>
    location != null && (location == '/ide' || location.startsWith('/ide/'));

/// The window frame of every desktop screen while the system title bar is hidden: the top resize
/// edge, and on a screen other than the IDE (sign-in, account, settings pages) a bar with the
/// product name to move the window by and the window buttons. The IDE draws its own bar, which
/// has these too, so [ideOnScreen] leaves this one out there. With the system title bar this adds
/// nothing at all.
class AppWindowFrame extends ConsumerWidget {
  const AppWindowFrame({super.key, required this.ideOnScreen, required this.child});

  final bool ideOnScreen;
  final Widget child;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final chrome = ref.watch(windowChromeProvider);
    if (!chrome.isCustom) return child;
    final palette = AuraPalette.of(context);
    final textStyle = Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary);
    final bar = Material(
      color: palette.background,
      child: SizedBox(
        height: context.ideDensity.titleBarHeight,
        child: _FrameRow(
          chrome: chrome,
          children: [
            const _Logo(),
            Expanded(
              child: chrome.dragArea(
                child: SizedBox.expand(
                  child: Center(child: Text(context.l10n.appNameIde, maxLines: 1, style: textStyle)),
                ),
              ),
            ),
          ],
        ),
      ),
    );
    return chrome.resizeArea(
      child: Column(
        children: [
          if (!ideOnScreen) bar,
          // Keyed, so the bar coming and going never rebuilds the app's navigator from scratch.
          Expanded(
            key: const ValueKey('app-window-content'),
            // Every route's barrier blocks the semantics painted before it, up to the nearest
            // semantics container: without one here the frame's buttons are invisible to a
            // screen reader on every screen.
            child: Semantics(container: true, child: child),
          ),
        ],
      ),
    );
  }
}
