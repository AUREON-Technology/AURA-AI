/// Editor tab bar for Desktop IDE.
///
/// Shows open tabs with close buttons, dirty indicators, pin support.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/editor/editor_tab.dart';
import 'package:aura_client/desktop/editor/tab_actions.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/shell/desktop_actions.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:path/path.dart' as p;

class EditorTabBar extends ConsumerWidget {
  const EditorTabBar({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final editorState = ref.watch(editorNotifierProvider);
    final palette = AuraPalette.of(context);
    final ideDensity = context.ideDensity;

    return Container(
      height: ideDensity.tabHeight,
      color: palette.surface,
      child: Row(
        children: [
          // Tabs
          Expanded(
            child: ListView.builder(
              scrollDirection: Axis.horizontal,
              itemCount: editorState.tabs.length,
              itemBuilder: (context, index) {
                final tab = editorState.tabs[index];
                final isActive = editorState.activeTabId == tab.id;
                return _EditorTabItem(
                  tab: tab,
                  isActive: isActive,
                  ideDensity: ideDensity,
                  onTap: () => ref
                      .read(editorNotifierProvider.notifier)
                      .setActiveTab(tab.id),
                  onClose: () => _closeTab(context, ref, tab),
                  onMenu: (at) => _showTabMenu(context, ref, tab, at),
                );
              },
            ),
          ),
          // New tab button
          _NewTabButton(ideDensity: ideDensity),
        ],
      ),
    );
  }

  /// The design's tab menu. Entries whose feature is not built (reveal in the Explorer, split)
  /// are drawn disabled with the reason as their tooltip; Material announces a disabled item as
  /// unavailable and keeps it out of keyboard focus.
  Future<void> _showTabMenu(
    BuildContext context,
    WidgetRef ref,
    EditorTab tab,
    Offset at,
  ) async {
    final l10n = context.l10n;
    final notifier = ref.read(editorNotifierProvider.notifier);
    final tabs = ref.read(editorNotifierProvider).tabs;
    final root = ref.read(workspaceNotifierProvider).activeWorkspace?.rootPath;
    final overlay =
        Overlay.of(context).context.findRenderObject()! as RenderBox;

    PopupMenuItem<String> item(
      String id,
      String label, {
      bool enabled = true,
    }) => PopupMenuItem<String>(
      value: id,
      enabled: enabled,
      child: enabled
          ? Text(label)
          : Tooltip(message: l10n.ideNotAvailableYet, child: Text(label)),
    );

    final choice = await showMenu<String>(
      context: context,
      position: RelativeRect.fromRect(
        at & const Size(1, 1),
        Offset.zero & overlay.size,
      ),
      items: [
        item('close', l10n.tabMenuClose),
        item(
          'others',
          l10n.tabMenuCloseOthers,
          enabled: tabsToClose(tabs, tab, TabCloseScope.others).isNotEmpty,
        ),
        item(
          'right',
          l10n.tabMenuCloseRight,
          enabled: tabsToClose(tabs, tab, TabCloseScope.toTheRight).isNotEmpty,
        ),
        item(
          'saved',
          l10n.tabMenuCloseSaved,
          enabled: tabsToClose(tabs, tab, TabCloseScope.saved).isNotEmpty,
        ),
        item(
          'all',
          l10n.tabMenuCloseAll,
          enabled: tabsToClose(tabs, tab, TabCloseScope.all).isNotEmpty,
        ),
        const PopupMenuDivider(),
        item('pin', tab.isPinned ? l10n.tabMenuUnpin : l10n.tabMenuPin),
        const PopupMenuDivider(),
        item('copyPath', l10n.tabMenuCopyPath, enabled: root != null),
        item('copyRelative', l10n.tabMenuCopyRelativePath),
        const PopupMenuDivider(),
        item('reveal', l10n.tabMenuRevealInExplorer, enabled: false),
        item('split', l10n.tabMenuSplitRight, enabled: false),
      ],
    );
    if (choice == null || !context.mounted) return;
    Future<void> closeAll(TabCloseScope scope) async {
      // A tab with unsaved edits stays open (closeTab's safe default); the bar's close button is
      // where the save-or-discard question is asked.
      for (final t in tabsToClose(
        ref.read(editorNotifierProvider).tabs,
        tab,
        scope,
      )) {
        await notifier.closeTab(t.id);
      }
    }

    switch (choice) {
      case 'close':
        await _closeTab(context, ref, tab);
      case 'others':
        await closeAll(TabCloseScope.others);
      case 'right':
        await closeAll(TabCloseScope.toTheRight);
      case 'saved':
        await closeAll(TabCloseScope.saved);
      case 'all':
        await closeAll(TabCloseScope.all);
      case 'pin':
        await notifier.updateTab(
          tab.id,
          (t) => t.copyWith(isPinned: !t.isPinned),
        );
      case 'copyPath':
        await Clipboard.setData(ClipboardData(text: p.join(root!, tab.path)));
      case 'copyRelative':
        await Clipboard.setData(ClipboardData(text: tab.path));
    }
  }

  Future<void> _closeTab(
    BuildContext context,
    WidgetRef ref,
    EditorTab tab,
  ) async {
    final notifier = ref.read(editorNotifierProvider.notifier);
    if (!tab.isDirty) {
      await notifier.closeTab(tab.id);
      return;
    }

    final choice = await showDialog<_UnsavedChoice>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text(dialogContext.l10n.editorUnsavedTitle),
        content: Text(dialogContext.l10n.editorUnsavedBody(tab.title)),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(),
            child: Text(dialogContext.l10n.cancel),
          ),
          TextButton(
            onPressed: () =>
                Navigator.of(dialogContext).pop(_UnsavedChoice.discard),
            child: Text(dialogContext.l10n.editorDiscard),
          ),
          FilledButton(
            onPressed: () =>
                Navigator.of(dialogContext).pop(_UnsavedChoice.save),
            child: Text(dialogContext.l10n.commonSave),
          ),
        ],
      ),
    );

    if (choice == null) return; // Cancel or dismissed — keep the tab open

    if (choice == _UnsavedChoice.save) {
      // Close only once the text is on disk. A failed or declined save (a locked file, a file
      // changed underneath, "Cancel") used to close the tab anyway, and the edits with it.
      if (!context.mounted) return;
      final saved = await saveEditorTab(ref, tab, context: context);
      if (!saved) return;
    }
    await notifier.closeTab(tab.id, force: true);
  }
}

enum _UnsavedChoice { save, discard }

class _EditorTabItem extends StatelessWidget {
  const _EditorTabItem({
    required this.tab,
    required this.isActive,
    required this.ideDensity,
    required this.onTap,
    required this.onClose,
    required this.onMenu,
  });

  final EditorTab tab;
  final bool isActive;
  final AuraIdeDensity ideDensity;
  final VoidCallback onTap;
  final VoidCallback onClose;

  /// Opens the tab's context menu at a global position.
  final void Function(Offset) onMenu;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);

    final l10n = context.l10n;
    final label = tab.isDirty
        ? l10n.tabSemanticsUnsaved(tab.title)
        : (tab.isPinned ? l10n.tabSemanticsPinned(tab.title) : tab.title);

    void openMenuFromKeyboard() {
      final box = context.findRenderObject() as RenderBox?;
      if (box == null) return;
      onMenu(box.localToGlobal(box.size.bottomLeft(Offset.zero)));
    }

    // A real focus target: Tab reaches it, Enter or Space activates it, the context-menu key or
    // Shift+F10 opens the menu, and a screen reader hears the file, its state and "selected".
    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.contextMenu):
            openMenuFromKeyboard,
        const SingleActivator(LogicalKeyboardKey.f10, shift: true):
            openMenuFromKeyboard,
      },
      child: Semantics(
        container: true,
        button: true,
        selected: isActive,
        label: label,
        child: InkWell(
          key: Key('editor-tab-${tab.id}'),
          mouseCursor: SystemMouseCursors.click,
          onTap: onTap,
          onSecondaryTapUp: (d) => onMenu(d.globalPosition),
          child: Container(
            constraints: const BoxConstraints(minWidth: 120, maxWidth: 240),
            margin: EdgeInsets.symmetric(
              horizontal: ideDensity.spacingScale * AuraSpacing.xs,
              vertical: ideDensity.spacingScale * AuraSpacing.xs,
            ),
            padding: EdgeInsets.symmetric(
              horizontal: ideDensity.spacingScale * AuraSpacing.md,
              vertical: ideDensity.spacingScale * AuraSpacing.xs,
            ),
            decoration: BoxDecoration(
              color: isActive ? palette.surfaceVariant : palette.surface,
              borderRadius: BorderRadius.vertical(
                top: Radius.circular(AuraRadius.sm),
              ),
              border: Border.all(
                color: isActive ? palette.brand : palette.border,
                width: isActive ? 1.5 : 1,
              ),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                // File icon
                Icon(
                  _getFileIcon(tab.path),
                  size: 14,
                  color: isActive ? palette.textPrimary : palette.textSecondary,
                ),
                const SizedBox(width: AuraSpacing.xs),
                // Title
                Flexible(
                  child: ExcludeSemantics(
                    child: Text(
                      tab.title,
                      style: TextStyle(
                        fontSize: 12,
                        color: isActive
                            ? palette.textPrimary
                            : palette.textSecondary,
                        fontWeight: isActive
                            ? FontWeight.w500
                            : FontWeight.w400,
                      ),
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                ),
                // Dirty indicator
                if (tab.isDirty)
                  Padding(
                    padding: const EdgeInsetsDirectional.only(start: 4),
                    child: Container(
                      width: 6,
                      height: 6,
                      decoration: BoxDecoration(
                        color: palette.warning,
                        shape: BoxShape.circle,
                      ),
                    ),
                  ),
                // Pinned indicator
                if (tab.isPinned)
                  Padding(
                    padding: const EdgeInsetsDirectional.only(start: 4),
                    child: Icon(Icons.push_pin, size: 12, color: palette.brand),
                  ),
                const SizedBox(width: AuraSpacing.xs),
                // Close button
                Semantics(
                  container: true,
                  button: true,
                  label: l10n.tabCloseTooltip(tab.title),
                  child: ExcludeSemantics(
                    child: Tooltip(
                      message: l10n.tabCloseTooltip(tab.title),
                      child: InkWell(
                        onTap: onClose,
                        borderRadius: BorderRadius.circular(AuraRadius.sm),
                        child: Padding(
                          padding: const EdgeInsets.all(2),
                          child: Icon(
                            Icons.close,
                            size: 14,
                            color: isActive
                                ? palette.textPrimary
                                : palette.textSecondary,
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  IconData _getFileIcon(String path) {
    final ext = path.split('.').last.toLowerCase();
    switch (ext) {
      case 'dart':
        return Icons.code;
      case 'py':
        return Icons.code;
      case 'js':
        return Icons.code;
      case 'ts':
        return Icons.code;
      case 'json':
        return Icons.data_object;
      case 'yaml':
      case 'yml':
        return Icons.settings;
      case 'md':
        return Icons.description;
      case 'txt':
        return Icons.text_snippet;
      case 'sh':
        return Icons.terminal;
      case 'ps1':
        return Icons.terminal;
      default:
        return Icons.insert_drive_file;
    }
  }
}

class _NewTabButton extends ConsumerWidget {
  const _NewTabButton({required this.ideDensity});

  final AuraIdeDensity ideDensity;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    return Padding(
      padding: EdgeInsets.all(ideDensity.spacingScale * AuraSpacing.xs),
      child: InkWell(
        onTap: () => _showQuickOpen(ref),
        borderRadius: BorderRadius.circular(AuraRadius.sm),
        child: Container(
          width: 28,
          height: 28,
          decoration: BoxDecoration(
            color: palette.surfaceVariant,
            borderRadius: BorderRadius.circular(AuraRadius.sm),
            border: Border.all(color: palette.border),
          ),
          child: Icon(Icons.add, size: 16, color: palette.textSecondary),
        ),
      ),
    );
  }

  void _showQuickOpen(WidgetRef ref) {
    ref.read(ideEventBusProvider).publish(const ShowQuickOpenRequested());
  }
}
