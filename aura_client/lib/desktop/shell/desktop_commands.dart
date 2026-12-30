/// The Desktop IDE's command set, for the command palette.
///
/// UX_BASELINE_AUDIT.md F-07: the desktop had Quick Open (files only) and nine
/// keyboard shortcuts with no discoverable list, so every action that was not
/// a visible button in some panel was unreachable unless you already knew it
/// existed. This is the list that fixes that.
///
/// Two rules hold for everything registered here:
///
/// 1. **A command that cannot run right now is listed with its reason, not
///    hidden.** A palette that quietly omits "Go to File" when no workspace is
///    open teaches the user it does not exist; one that greys it out with "No
///    workspace is open" teaches them what to do first.
/// 2. **Every command carries its keyboard shortcut** where it has one. The
///    palette is where somebody learns the shortcut for the thing they just
///    did the slow way.
library;

import 'package:flutter/material.dart';
// The package's own Find and comment actions are what its Ctrl+F and Ctrl+/ shortcuts invoke; the
// menu sends the same intents through the same actions, so there is one code path per command.
// ignore: implementation_imports
import 'package:flutter_code_editor/src/code_field/actions/comment_uncomment.dart';
// ignore: implementation_imports
import 'package:flutter_code_editor/src/code_field/actions/search.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/components/aura_command_palette.dart';
import 'package:aura_client/core/shortcuts/shortcut_reference.dart';
import 'package:aura_client/desktop/debug/debug_notifier.dart';
import 'package:aura_client/desktop/editor/editor_tab.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/shell/desktop_actions.dart';
import 'package:aura_client/desktop/shell/editor_position.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart' show IdeAgentTab;
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/workspace/open_folder.dart';
import 'package:aura_client/desktop/workspace/workspace_welcome_page.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Platform-appropriate modifier name for the shortcut hints.
String modifierLabel(TargetPlatform platform) =>
    platform == TargetPlatform.macOS ? 'Cmd' : 'Ctrl';

/// Builds the palette's contents against current state.
///
/// Rebuilt per open rather than held as a provider: a command's *enabled*
/// state is a snapshot of the moment the palette was summoned, and the palette
/// does not outlive that moment.
///
/// The desktop app is the IDE, so there is no "Leave IDE" command. Settings is
/// drawn inside it, and has its own command.
///
/// The menus (`menu/desktop_menus.dart`) are built from this same list, so a command is live or
/// greyed in one place.
List<AuraCommandItem> buildDesktopCommands(
  WidgetRef ref, {
  required TargetPlatform platform,
  // Lets Save show a failure or a changed-on-disk question, and Open Folder its dialogs; without
  // one Save still works, it just cannot ask, so it never overwrites a changed file. It and [ref]
  // must outlive whatever showed the command: Open Folder uses both after its picker returns.
  BuildContext? context,
  // What the Edit commands act on: the focus from just before the menu opened. `null` (the
  // palette, which takes that focus itself) leaves them disabled, saying where they work.
  BuildContext? editTarget,
}) {
  final mod = modifierLabel(platform);
  final layout = ref.read(layoutNotifierProvider);
  final layoutNotifier = ref.read(layoutNotifierProvider.notifier);
  final workspace = ref.read(workspaceNotifierProvider).activeWorkspace;
  final hasRecent = ref.read(workspaceNotifierProvider).workspaces.isNotEmpty;
  final editor = ref.read(editorNotifierProvider);
  final eventBus = ref.read(ideEventBusProvider);
  final hasWorkspace = workspace != null;
  final activeTab = editor.activeTab;
  // No BuildContext here: the palette is built at the moment it opens, so the
  // strings of the language on screen right now are the right ones.
  final l10n = currentL10n;

  final noWorkspace = l10n.ideCmdNoWorkspace;
  final noFileOpen = l10n.ideCmdNoFileOpen;
  final groupFile = l10n.ideCmdGroupFile;
  final groupView = l10n.ideCmdGroupView;
  final groupEdit = l10n.ideCmdGroupEdit;
  final target = _TextTarget.of(editTarget);

  AuraCommandItem edit(String id, String title, IconData icon, String? shortcut, Intent intent) {
    final reason = editTarget == null ? l10n.ideCmdEditUseMenu : target.whyNot(intent, l10n);
    return AuraCommandItem(
      id: id,
      group: groupEdit,
      title: title,
      icon: icon,
      trailing: shortcut,
      disabledReason: reason,
      // The same intent the field's own keyboard shortcut sends, through the same actions, so a
      // field that handles the key differently (the code editor's undo history) does the same here.
      // The menu runs it after closing; a field gone by then is left alone.
      onInvoke: reason == null
          ? () {
              if (editTarget!.mounted) Actions.maybeInvoke(editTarget, intent);
            }
          : null,
    );
  }

  return [
    AuraCommandItem(
      id: 'file.openFolder',
      group: groupFile,
      title: l10n.ideMenuOpenFolder,
      icon: Icons.folder_open_outlined,
      disabledReason: context == null ? l10n.ideCmdNeedsWindow : null,
      onInvoke: context == null ? null : () => openFolderFlow(context, ref),
    ),
    AuraCommandItem(
      id: 'file.openRecent',
      group: groupFile,
      title: l10n.ideMenuOpenRecent,
      icon: Icons.history,
      disabledReason: context == null ? l10n.ideCmdNeedsWindow : (hasRecent ? null : l10n.workspaceNoRecent),
      onInvoke: context == null || !hasRecent ? null : () => showRecentFolders(context),
    ),
    AuraCommandItem(
      id: 'file.goToFile',
      group: groupFile,
      title: l10n.ideCmdGoToFile,
      icon: Icons.insert_drive_file_outlined,
      trailing: '$mod+P',
      disabledReason: hasWorkspace ? null : noWorkspace,
      onInvoke: hasWorkspace
          ? () => eventBus.publish(const ShowQuickOpenRequested())
          : null,
    ),
    AuraCommandItem(
      id: 'file.save',
      group: groupFile,
      title: l10n.ideCmdSaveFile,
      icon: Icons.save_outlined,
      trailing: '$mod+S',
      disabledReason: activeTab == null
          ? noFileOpen
          : (!activeTab.isDirty ? l10n.ideCmdNoUnsavedChanges : null),
      onInvoke: activeTab != null && activeTab.isDirty
          // The same function Ctrl/Cmd+S runs -- see desktop_actions.dart.
          ? () => saveActiveFile(ref, context: context)
          : null,
    ),
    AuraCommandItem(
      id: 'file.closeTab',
      group: groupFile,
      title: l10n.ideCmdCloseEditor,
      icon: Icons.close,
      trailing: '$mod+W',
      // Settings counts as an editor to close: it is what covers the files while it is open.
      disabledReason: activeTab == null && !layout.showSettings ? noFileOpen : null,
      onInvoke: activeTab == null && !layout.showSettings ? null : () => closeActiveEditor(ref),
    ),
    AuraCommandItem(
      id: 'app.exit',
      group: groupFile,
      title: l10n.ideCmdExit,
      icon: Icons.exit_to_app,
      // Through the window, so unsaved buffers are backed up first, as the close button does.
      onInvoke: () => closeIdeWindow(ref),
    ),
    edit('edit.undo', l10n.ideMenuUndo, Icons.undo, '$mod+Z', const UndoTextIntent(SelectionChangedCause.keyboard)),
    edit('edit.redo', l10n.ideMenuRedo, Icons.redo, '$mod+Shift+Z', const RedoTextIntent(SelectionChangedCause.keyboard)),
    edit('edit.cut', l10n.ideMenuCut, Icons.content_cut, '$mod+X', const CopySelectionTextIntent.cut(SelectionChangedCause.keyboard)),
    edit('edit.copy', l10n.ideMenuCopy, Icons.content_copy, '$mod+C', CopySelectionTextIntent.copy),
    edit('edit.paste', l10n.ideMenuPaste, Icons.content_paste, '$mod+V', const PasteTextIntent(SelectionChangedCause.keyboard)),
    edit('edit.selectAll', l10n.ideMenuSelectAll, Icons.select_all, '$mod+A', const SelectAllTextIntent(SelectionChangedCause.keyboard)),
    edit('edit.find', l10n.ideMenuFind, Icons.search, '$mod+F', const SearchIntent()),
    edit('edit.toggleLineComment', l10n.ideMenuToggleLineComment, Icons.comment_outlined, '$mod+/',
        const CommentUncommentIntent()),
    AuraCommandItem(
      id: 'editor.nextTab',
      group: groupFile,
      title: l10n.ideCmdNextTab,
      icon: Icons.arrow_forward,
      trailing: 'Ctrl+Tab',
      disabledReason: editor.tabs.length > 1 ? null : noFileOpen,
      onInvoke: editor.tabs.length > 1 ? () => switchEditorTab(ref, 1) : null,
    ),
    AuraCommandItem(
      id: 'editor.previousTab',
      group: groupFile,
      title: l10n.ideCmdPreviousTab,
      icon: Icons.arrow_back,
      trailing: 'Ctrl+Shift+Tab',
      disabledReason: editor.tabs.length > 1 ? null : noFileOpen,
      onInvoke: editor.tabs.length > 1 ? () => switchEditorTab(ref, -1) : null,
    ),
    AuraCommandItem(
      id: 'file.saveAll',
      group: groupFile,
      title: l10n.ideMenuSaveAll,
      icon: Icons.save_alt_outlined,
      disabledReason: editor.tabs.any((t) => t.isDirty) ? null : l10n.ideCmdNoUnsavedChanges,
      onInvoke: editor.tabs.any((t) => t.isDirty)
          ? () async {
              // Each through the same save as Ctrl/Cmd+S, so a changed-on-disk file still asks.
              for (final tab in editor.tabs.where((t) => t.isDirty)) {
                await saveEditorTab(ref, tab, context: context);
              }
            }
          : null,
    ),
    ..._runCommands(ref, l10n: l10n, hasWorkspace: hasWorkspace, activeTab: activeTab),
    AuraCommandItem(
      id: 'view.commandPalette',
      group: groupView,
      title: l10n.ideMenuShowAllCommands,
      icon: Icons.keyboard_command_key,
      trailing: '$mod+Shift+P',
      onInvoke: () => eventBus.publish(const ShowCommandPaletteRequested()),
    ),
    AuraCommandItem(
      id: 'view.explorer',
      group: groupView,
      title: l10n.ideCmdShowExplorer,
      icon: Icons.folder_outlined,
      trailing: '$mod+B',
      onInvoke: layoutNotifier.showExplorerPanel,
    ),
    AuraCommandItem(
      id: 'view.search',
      group: groupView,
      title: l10n.ideSearchTitle,
      icon: Icons.search,
      trailing: '$mod+Shift+F',
      disabledReason: hasWorkspace ? null : noWorkspace,
      onInvoke: hasWorkspace ? layoutNotifier.showSearchPanel : null,
    ),
    AuraCommandItem(
      id: 'view.sourceControl',
      group: groupView,
      title: l10n.ideCmdShowSourceControl,
      icon: Icons.source_outlined,
      onInvoke: layoutNotifier.showSourceControlPanel,
    ),
    AuraCommandItem(
      id: 'view.agent',
      group: groupView,
      title: l10n.ideCmdShowAgentPanel,
      icon: Icons.auto_awesome_outlined,
      onInvoke: () => layoutNotifier.showAgentPanel(),
    ),
    AuraCommandItem(
      id: 'view.approvals',
      group: groupView,
      title: l10n.ideCmdShowApprovals,
      icon: Icons.pending_actions_outlined,
      onInvoke: () => layoutNotifier.showAgentPanel(IdeAgentTab.approvals),
    ),
    // The Tasks panel and Source Control's "Agent tasks" are both in the Agent panel's Tasks tab
    // now (2026-12-13). Both commands stay, under the ids and names people know, and go there.
    AuraCommandItem(
      id: 'view.tasks',
      group: groupView,
      title: l10n.ideCmdShowTasks,
      icon: Icons.task_alt_outlined,
      onInvoke: layoutNotifier.showTasksPanel,
    ),
    AuraCommandItem(
      // The id predates the move into Source Control and stays, so nothing keyed on it breaks.
      id: 'view.controlCenter',
      group: groupView,
      title: l10n.ideCmdShowAgentTasks,
      icon: Icons.account_tree_outlined,
      onInvoke: layoutNotifier.showTasksPanel,
    ),
    AuraCommandItem(
      id: 'view.toggleSidebar',
      group: groupView,
      title: layout.showPrimarySidebar ? l10n.ideCmdHideSidebar : l10n.ideCmdShowSidebar,
      icon: Icons.vertical_split_outlined,
      trailing: '$mod+B',
      onInvoke: layoutNotifier.togglePrimarySidebar,
    ),
    AuraCommandItem(
      id: 'view.togglePanel',
      group: groupView,
      title: layout.showBottomPanel ? l10n.ideCmdHidePanel : l10n.ideCmdShowPanel,
      icon: Icons.terminal_outlined,
      trailing: '$mod+Shift+J',
      onInvoke: layoutNotifier.toggleBottomPanel,
    ),
    AuraCommandItem(
      id: 'view.focusTerminal',
      group: groupView,
      title: l10n.ideCmdFocusTerminal,
      icon: Icons.keyboard_command_key,
      trailing: '$mod+`',
      onInvoke: () {
        if (!ref.read(layoutNotifierProvider).showBottomPanel) {
          layoutNotifier.toggleBottomPanel();
        }
        eventBus.publish(const FocusTerminalRequested());
      },
    ),
    AuraCommandItem(
      id: 'view.problems',
      group: groupView,
      title: l10n.ideCmdShowProblems,
      icon: Icons.error_outline,
      onInvoke: () => showBottomTab(ref, BottomTab.problems),
    ),
    AuraCommandItem(
      id: 'view.output',
      group: groupView,
      title: l10n.ideCmdShowOutput,
      icon: Icons.notes,
      onInvoke: () => showBottomTab(ref, BottomTab.output),
    ),
    AuraCommandItem(
      id: 'view.debugConsole',
      group: groupView,
      title: l10n.ideCmdShowDebugConsole,
      icon: Icons.bug_report_outlined,
      onInvoke: () => showBottomTab(ref, BottomTab.debugConsole),
    ),
    AuraCommandItem(
      id: 'view.settings',
      group: groupView,
      title: l10n.ideCmdOpenSettings,
      icon: Icons.settings_outlined,
      trailing: '$mod+,',
      onInvoke: () => eventBus.publish(const ShowSettingsRequested()),
    ),
    AuraCommandItem(
      id: 'view.shortcuts',
      group: groupView,
      title: l10n.shortcutsTitle,
      icon: Icons.keyboard_outlined,
      disabledReason: context == null ? l10n.ideCmdNeedsWindow : null,
      onInvoke: context == null ? null : () => showShortcutReference(context),
    ),
    AuraCommandItem(
      id: 'aura.toggleAgentPanel',
      group: 'AURA',
      title: layout.showSecondarySidebar ? l10n.ideCmdHideAgent : l10n.ideCmdShowAgent,
      icon: Icons.smart_toy_outlined,
      trailing: '$mod+J',
      onInvoke: layoutNotifier.toggleSecondarySidebar,
    ),
    AuraCommandItem(
      id: 'aura.inlineCompletion',
      group: 'AURA',
      title: l10n.ideCmdInlineCompletion,
      icon: Icons.auto_fix_high_outlined,
      trailing: '$mod+Space',
      disabledReason: activeTab == null
          ? noFileOpen
          : (layout.showSettings ? l10n.ideCmdSettingsCoversFile : null),
      onInvoke: activeTab == null || layout.showSettings
          ? null
          : () => eventBus.publish(const RequestInlineCompletionRequested()),
    ),
    AuraCommandItem(
      id: 'git.refresh',
      group: 'Git',
      title: l10n.ideCmdRefreshSourceControl,
      icon: Icons.refresh,
      disabledReason: hasWorkspace ? null : noWorkspace,
      onInvoke: hasWorkspace
          ? () {
              layoutNotifier.showSourceControlPanel();
              ref.read(gitNotifierProvider.notifier).refresh(workspace.id, workspace.rootPath);
            }
          : null,
    ),
  ];
}

/// The text field an Edit command would act on, read from its [EditableText] without registering
/// any dependency on it.
class _TextTarget {
  const _TextTarget(this._field);

  factory _TextTarget.of(BuildContext? context) {
    if (context == null || !context.mounted) return const _TextTarget(null);
    final field = context is StatefulElement && context.state is EditableTextState
        ? context.state as EditableTextState
        : context.findAncestorStateOfType<EditableTextState>();
    return _TextTarget(field);
  }

  final EditableTextState? _field;

  /// Why [intent] cannot run on this field, or `null` when it can. Mirrors what EditableText
  /// itself allows, so nothing is offered that the field would then ignore.
  String? whyNot(Intent intent, AppLocalizations l10n) {
    final field = _field;
    if (field == null || !field.mounted) return l10n.ideCmdNoTextFocus;
    final readOnly = field.widget.readOnly;
    final selection = field.textEditingValue.selection;
    final hasSelection = selection.isValid && !selection.isCollapsed;
    return switch (intent) {
      CopySelectionTextIntent(collapseSelection: false) =>
        hasSelection && !field.widget.obscureText ? null : l10n.ideCmdNothingSelected,
      CopySelectionTextIntent() => readOnly
          ? l10n.ideCmdReadOnlyText
          : (hasSelection && !field.widget.obscureText ? null : l10n.ideCmdNothingSelected),
      SelectAllTextIntent() => null,
      _ => readOnly ? l10n.ideCmdReadOnlyText : null,
    };
  }
}


/// The Run menu's debugging commands. They drive the same [DebugNotifier] as the Debug Console's
/// own start and step buttons, and show that console when they start something, so what they do
/// is visible. Shortcuts are not shown: none is bound yet, and a hint for a key that does nothing
/// would be wrong.
List<AuraCommandItem> _runCommands(
  WidgetRef ref, {
  required AppLocalizations l10n,
  required bool hasWorkspace,
  required EditorTab? activeTab,
}) {
  final debug = ref.read(debugNotifierProvider);
  final notifier = ref.read(debugNotifierProvider.notifier);
  final rootPath = ref.read(workspaceNotifierProvider).activeWorkspace?.rootPath;
  final script = debug.scriptPath ?? activeTab?.path;
  final group = l10n.ideMenuRun;
  final paused = debug.status == DebugStatus.paused;

  Future<void> startOn(String root, String path) async {
    showBottomTab(ref, BottomTab.debugConsole);
    await notifier.start(rootPath: root, scriptPath: path);
  }

  AuraCommandItem item(String id, String title, IconData icon, String? why, VoidCallback? run) =>
      AuraCommandItem(id: id, group: group, title: title, icon: icon, disabledReason: why, onInvoke: why == null ? run : null);

  final startWhy = !hasWorkspace
      ? l10n.ideCmdNoWorkspace
      : debug.isActive
          ? l10n.ideCmdDebugAlreadyRunning
          : script == null
              ? l10n.ideCmdNoFileOpen
              : null;
  final restartWhy = !hasWorkspace ? l10n.ideCmdNoWorkspace : (script == null ? l10n.ideCmdNoFileOpen : null);
  final stopWhy = debug.isActive ? null : l10n.ideCmdDebugNoSession;
  final stepWhy = paused ? null : l10n.ideCmdDebugNotPaused;

  String? breakpointWhy() {
    if (activeTab == null) return l10n.ideCmdNoFileOpen;
    final text = ref.read(editorNotifierProvider.notifier).contentFor(activeTab.id);
    return text == null || activeTab.cursorPosition == null ? l10n.ideCmdNoFileOpen : null;
  }

  return [
    item('run.start', l10n.ideMenuStartDebugging, Icons.play_arrow, startWhy, () => startOn(rootPath!, script!)),
    item('run.stop', l10n.ideMenuStopDebugging, Icons.stop, stopWhy, notifier.stop),
    item('run.restart', l10n.ideMenuRestartDebugging, Icons.restart_alt, restartWhy, () async {
      await notifier.stop();
      await startOn(rootPath!, script!);
    }),
    item('run.stepOver', l10n.ideMenuStepOver, Icons.redo, stepWhy, notifier.stepOver),
    item('run.stepInto', l10n.ideMenuStepInto, Icons.subdirectory_arrow_right, stepWhy, notifier.stepIn),
    item('run.stepOut', l10n.ideMenuStepOut, Icons.subdirectory_arrow_left, stepWhy, notifier.stepOut),
    item('run.toggleBreakpoint', l10n.ideMenuToggleBreakpoint, Icons.circle_outlined, breakpointWhy(), () {
      final tab = activeTab!;
      final text = ref.read(editorNotifierProvider.notifier).contentFor(tab.id)!;
      final line = lineColumnFor(text, tab.cursorPosition!.offset).line;
      notifier.toggleBreakpoint(tab.path, line);
    }),
  ];
}
