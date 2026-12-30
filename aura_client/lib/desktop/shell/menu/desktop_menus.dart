/// The IDE's menus: File, Edit, View, Go, Run, Terminal, Help (docs/design/aura-ide/menus.jpg,
/// trimmed on 2026-12-13 to what runs).
///
/// An entry is a command from `buildDesktopCommands`, the list the command palette shows, so it
/// is live or greyed in one place and carries the same shortcut and the same reason when it cannot
/// run. [MenuUnavailable] still draws an entry greyed as "Not available yet"; no menu lists one
/// today.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/shell/desktop_commands.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/l10n/l10n.dart';

sealed class DesktopMenuEntry {
  const DesktopMenuEntry();
}

/// A live entry: the command [commandId] from `buildDesktopCommands`, titled [label] when the
/// menu names it differently from the palette ("Save" for "Save File").
class MenuCommand extends DesktopMenuEntry {
  const MenuCommand(this.commandId, {this.label});
  final String commandId;
  final String? label;
}

class MenuSeparator extends DesktopMenuEntry {
  const MenuSeparator();
}

/// An entry the design draws whose feature is not built yet: visible, greyed, not actionable.
class MenuUnavailable extends DesktopMenuEntry {
  const MenuUnavailable(this.label, {this.shortcut});
  final String label;
  final String? shortcut;
}

class DesktopMenu {
  const DesktopMenu(this.title, this.entries);
  final String title;
  final List<DesktopMenuEntry> entries;
}

/// The menus as data: only what runs (2026-12-13, docs/plans/simpler-ide-layout_plan.md). The
/// greyed "Not available yet" entries the design drew are no longer listed, nor is the Selection
/// menu, whose one live entry, Select All, is in Edit. [mod] is the platform's modifier name
/// ("Ctrl" or "Cmd"), for an entry whose shortcut is not its command's own; today every entry
/// shows its command's.
List<DesktopMenu> buildDesktopMenus(AppLocalizations l10n, {required String mod}) {
  const sep = MenuSeparator();

  return [
    DesktopMenu(l10n.ideMenuFile, [
      MenuCommand('file.openFolder', label: l10n.ideMenuOpenFolder),
      MenuCommand('file.openRecent', label: l10n.ideMenuOpenRecent),
      sep,
      MenuCommand('file.save', label: l10n.ideMenuSave),
      MenuCommand('file.saveAll', label: l10n.ideMenuSaveAll),
      sep,
      MenuCommand('file.closeTab', label: l10n.ideCmdCloseEditor),
      MenuCommand('view.settings', label: l10n.ideMenuPreferences),
      sep,
      MenuCommand('app.exit', label: l10n.ideMenuExit),
    ]),
    DesktopMenu(l10n.ideMenuEdit, [
      const MenuCommand('edit.undo'),
      const MenuCommand('edit.redo'),
      sep,
      const MenuCommand('edit.cut'),
      const MenuCommand('edit.copy'),
      const MenuCommand('edit.paste'),
      const MenuCommand('edit.selectAll'),
      sep,
      MenuCommand('edit.find', label: l10n.ideMenuFind),
      MenuCommand('view.search', label: l10n.ideSearchTitle),
      MenuCommand('edit.toggleLineComment', label: l10n.ideMenuToggleLineComment),
    ]),
    DesktopMenu(l10n.ideMenuView, [
      MenuCommand('view.commandPalette', label: l10n.ideMenuCommandPalette),
      sep,
      MenuCommand('view.explorer', label: l10n.ideMenuExplorer),
      MenuCommand('view.sourceControl', label: l10n.ideMenuSourceControl),
      // One entry for the Agent panel, where the Tasks panel and "Agent tasks" now are.
      MenuCommand('view.agent', label: l10n.ideMenuAgent),
      MenuCommand('aura.toggleAgentPanel', label: l10n.ideMenuChat),
      sep,
      MenuCommand('view.problems', label: l10n.ideBottomProblems),
      MenuCommand('view.output', label: l10n.ideBottomOutput),
      MenuCommand('view.debugConsole', label: l10n.ideBottomDebugConsole),
      MenuCommand('view.focusTerminal', label: l10n.ideBottomTerminal),
      sep,
      const MenuCommand('view.toggleSidebar'),
      const MenuCommand('view.togglePanel'),
    ]),
    DesktopMenu(l10n.ideMenuGo, [
      MenuCommand('file.goToFile', label: l10n.ideCmdGoToFile),
    ]),
    // Drives the same DebugNotifier as the Debug Console's own controls (desktop_commands.dart).
    // Kept although the 2026-12-13 mockup leaves Run out: every entry in it works.
    DesktopMenu(l10n.ideMenuRun, [
      MenuCommand('run.start', label: l10n.ideMenuStartDebugging),
      MenuCommand('run.stop', label: l10n.ideMenuStopDebugging),
      MenuCommand('run.restart', label: l10n.ideMenuRestartDebugging),
      sep,
      MenuCommand('run.stepOver', label: l10n.ideMenuStepOver),
      MenuCommand('run.stepInto', label: l10n.ideMenuStepInto),
      MenuCommand('run.stepOut', label: l10n.ideMenuStepOut),
      MenuCommand('run.toggleBreakpoint', label: l10n.ideMenuToggleBreakpoint),
    ]),
    DesktopMenu(l10n.ideMenuTerminal, [
      const MenuCommand('view.focusTerminal'),
    ]),
    DesktopMenu(l10n.ideMenuHelp, [
      MenuCommand('view.commandPalette', label: l10n.ideMenuShowAllCommands),
      MenuCommand('view.shortcuts', label: l10n.ideMenuKeyboardShortcuts),
    ]),
  ];
}

/// The menu bar of the IDE's title bar. With [compact] the menus collapse into one button.
///
/// The Edit commands act on what had focus just before the menu took it, so the bar keeps track
/// of the last focus outside itself. It must sit in a widget that stays mounted while the IDE is
/// open: its context and ref are what a command such as Open Folder uses after the menu closes.
class DesktopMenuBar extends ConsumerStatefulWidget {
  const DesktopMenuBar({super.key, this.compact = false, this.controller, this.height});

  final bool compact;

  /// Opens the first menu (or the one compact menu), so F10 can enter the bar: Flutter's menu bar
  /// takes no focus while all its menus are closed. From there the arrow keys move between and
  /// into the menus, Enter runs an entry and Escape closes.
  final MenuController? controller;

  /// The bar's height; defaults to the IDE title bar's.
  final double? height;

  @override
  ConsumerState<DesktopMenuBar> createState() => _DesktopMenuBarState();
}

class _DesktopMenuBarState extends ConsumerState<DesktopMenuBar> {
  /// Holds no focus itself: whether focus is in the bar or one of its open menus.
  final _menuArea = FocusNode(debugLabel: 'IdeMenuBar', canRequestFocus: false, skipTraversal: true);

  /// The last focus outside the menus, which the Edit commands act on.
  FocusNode? _lastOutside;

  /// Changes whenever a font finishes loading, to build the bar afresh. Flutter's text keeps the
  /// width it reported for the font it had, and the menu bar sizes every item by that width, so a
  /// font that arrives after the first frame (the app fetches its font on a fresh profile) left
  /// each label too narrow for its text and wrapped. A new bar measures the new font.
  int _fontsVersion = 0;

  @override
  void initState() {
    super.initState();
    FocusManager.instance.addListener(_trackFocus);
    PaintingBinding.instance.systemFonts.addListener(_fontsChanged);
    _trackFocus();
  }

  @override
  void dispose() {
    PaintingBinding.instance.systemFonts.removeListener(_fontsChanged);
    FocusManager.instance.removeListener(_trackFocus);
    _menuArea.dispose();
    super.dispose();
  }

  void _fontsChanged() {
    if (mounted) setState(() => _fontsVersion++);
  }

  void _trackFocus() {
    final focus = FocusManager.instance.primaryFocus;
    if (focus == null || _menuArea.hasFocus) return;
    _lastOutside = focus;
  }

  /// What an Edit command may act on. Not a node that has left the tree, and not one that cannot
  /// take focus now: the file under Settings is excluded from focus, and must not be edited
  /// unseen.
  BuildContext? get _editTarget {
    final node = _lastOutside;
    final context = node?.context;
    if (node == null || context == null || !context.mounted || !node.canRequestFocus) return null;
    return context;
  }

  /// The commands as of the last time a menu opened. Menus show nothing while closed.
  Map<String, AuraCommandItem>? _commands;

  Map<String, AuraCommandItem> _buildCommands({required bool withEditTarget}) => {
        for (final command in buildDesktopCommands(
          ref,
          platform: Theme.of(context).platform,
          context: context,
          editTarget: withEditTarget ? _editTarget : null,
        ))
          command.id: command,
      };

  /// Commands are a snapshot of the moment a menu opens, as for the palette. Taken here and not
  /// in [build]: reading the focused field during a build can meet it half torn down.
  void _opened() {
    if (!mounted) return;
    setState(() => _commands = _buildCommands(withEditTarget: true));
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final platform = Theme.of(context).platform;
    final commands = _commands ?? _buildCommands(withEditTarget: false);
    final menus = buildDesktopMenus(l10n, mod: modifierLabel(platform));
    final height = widget.height ?? context.ideDensity.titleBarHeight;
    final palette = AuraPalette.of(context);
    final barButtonStyle = MenuItemButton.styleFrom(
      foregroundColor: palette.textPrimary,
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm),
      minimumSize: Size(0, height),
      maximumSize: Size(double.infinity, height),
      visualDensity: VisualDensity.compact,
      textStyle: Theme.of(context).textTheme.bodySmall,
    );

    SubmenuButton submenu(DesktopMenu menu, {MenuController? controller, ButtonStyle? style}) => SubmenuButton(
          controller: controller,
          style: style,
          onOpen: _opened,
          menuChildren: [for (final entry in menu.entries) _entry(context, entry, commands)],
          child: Text(menu.title),
        );

    final List<Widget> children = widget.compact
        ? [
            SubmenuButton(
              controller: widget.controller,
              style: barButtonStyle,
              onOpen: _opened,
              menuChildren: [for (final menu in menus) submenu(menu)],
              child: Tooltip(
                message: l10n.ideMenuApplication,
                child: Icon(Icons.menu, size: 18, semanticLabel: l10n.ideMenuApplication),
              ),
            ),
          ]
        : [
            for (var i = 0; i < menus.length; i++)
              submenu(menus[i], controller: i == 0 ? widget.controller : null, style: barButtonStyle),
          ];

    return Focus(
      focusNode: _menuArea,
      includeSemantics: false,
      child: SizedBox(
        height: height,
        child: KeyedSubtree(
          key: ValueKey(_fontsVersion),
          child: MenuBar(
            style: const MenuStyle(
              backgroundColor: WidgetStatePropertyAll(Colors.transparent),
              surfaceTintColor: WidgetStatePropertyAll(Colors.transparent),
              shadowColor: WidgetStatePropertyAll(Colors.transparent),
              elevation: WidgetStatePropertyAll(0),
              padding: WidgetStatePropertyAll(EdgeInsets.zero),
            ),
            children: children,
          ),
        ),
      ),
    );
  }

  Widget _entry(BuildContext context, DesktopMenuEntry entry, Map<String, AuraCommandItem> commands) {
    final palette = AuraPalette.of(context);
    final shortcutStyle = Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary);
    Widget? shortcut(String? keys) => keys == null
        ? null
        : Padding(
            padding: const EdgeInsetsDirectional.only(start: AuraSpacing.xl),
            // Key names read left to right in either language.
            child: Text(keys, style: shortcutStyle, textDirection: TextDirection.ltr),
          );

    switch (entry) {
      case MenuSeparator():
        return const Divider(height: 1);
      case MenuUnavailable(:final label, shortcut: final keys):
        return AuraUnavailable(
          label: label,
          child: MenuItemButton(
            onPressed: null,
            style: MenuItemButton.styleFrom(disabledForegroundColor: palette.textPrimary),
            trailingIcon: shortcut(keys),
            child: Text(label),
          ),
        );
      case MenuCommand(:final commandId, :final label):
        final command = commands[commandId];
        assert(command != null, 'menu entry $commandId is not a command');
        if (command == null) return const SizedBox.shrink();
        final button = MenuItemButton(
          onPressed: command.onInvoke,
          trailingIcon: shortcut(command.trailing),
          child: Text(label ?? command.title),
        );
        final reason = command.disabledReason;
        // A command that cannot run now says why, as it does in the palette.
        return command.isEnabled || reason == null ? button : Tooltip(message: reason, child: button);
    }
  }
}
