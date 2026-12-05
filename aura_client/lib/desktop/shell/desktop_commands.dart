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
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/components/aura_command_palette.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/shell/desktop_actions.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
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
List<AuraCommandItem> buildDesktopCommands(
  WidgetRef ref, {
  required TargetPlatform platform,
  // Lets Save show a failure or a changed-on-disk question; without one Save still works, it just
  // cannot ask, so it never overwrites a changed file.
  BuildContext? context,
}) {
  final mod = modifierLabel(platform);
  final layout = ref.read(layoutNotifierProvider);
  final layoutNotifier = ref.read(layoutNotifierProvider.notifier);
  final workspace = ref.read(workspaceNotifierProvider).activeWorkspace;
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

  return [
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
      id: 'view.explorer',
      group: groupView,
      title: l10n.ideCmdShowExplorer,
      icon: Icons.folder_outlined,
      trailing: '$mod+B',
      onInvoke: layoutNotifier.showExplorerPanel,
    ),
    AuraCommandItem(
      id: 'view.sourceControl',
      group: groupView,
      title: l10n.ideCmdShowSourceControl,
      icon: Icons.source_outlined,
      onInvoke: layoutNotifier.showSourceControlPanel,
    ),
    AuraCommandItem(
      // The id predates the move into Source Control and stays, so nothing keyed on it breaks.
      id: 'view.controlCenter',
      group: groupView,
      title: l10n.ideCmdShowAgentTasks,
      icon: Icons.auto_awesome_outlined,
      onInvoke: layoutNotifier.showSourceControlPanel,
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
      id: 'view.settings',
      group: groupView,
      title: l10n.ideCmdOpenSettings,
      icon: Icons.settings_outlined,
      trailing: '$mod+,',
      onInvoke: () => eventBus.publish(const ShowSettingsRequested()),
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
