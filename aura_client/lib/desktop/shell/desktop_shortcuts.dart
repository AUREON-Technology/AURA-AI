/// Keyboard shortcuts for Desktop IDE.
///
/// Handles Ctrl+S, Ctrl+W, Ctrl+P, Ctrl+`, Ctrl+B, Ctrl+, Ctrl+L, F10 etc.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/desktop/shell/desktop_actions.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/events/ide_event.dart';

/// Widget that wraps the desktop shell with keyboard shortcuts.
class DesktopShortcuts extends ConsumerWidget {
  const DesktopShortcuts({super.key, required this.child, this.onDismissOverlay, this.onOpenMenuBar});

  final Widget child;

  /// Dismisses whatever panel is currently floating over the editor, or
  /// `null` when nothing is. Escape is bound only while this is non-null, so
  /// the key keeps its ordinary meaning (and reaches whatever else wants it)
  /// the rest of the time.
  ///
  /// This lives here rather than in the shell's own subtree because shortcut
  /// resolution walks *up* from the focused node, and the [Focus] below
  /// autofocuses the entire shell — a Shortcuts widget inside it would never
  /// be reached.
  final VoidCallback? onDismissOverlay;

  /// Enters the menu bar (F10, as on Windows) by opening its first menu, from where the arrow
  /// keys and Enter drive the menus. Bound only when there is a menu bar.
  final VoidCallback? onOpenMenuBar;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final shortcuts = <ShortcutActivator, Intent>{
      // Save
      const SingleActivator(LogicalKeyboardKey.keyS, control: true): const _SaveIntent(),
      const SingleActivator(LogicalKeyboardKey.keyS, meta: true): const _SaveIntent(),
      // Close tab
      const SingleActivator(LogicalKeyboardKey.keyW, control: true): const _CloseTabIntent(),
      const SingleActivator(LogicalKeyboardKey.keyW, meta: true): const _CloseTabIntent(),
      // Next and previous editor tab (A11Y-005). Ctrl+Tab and Ctrl+PageDown/PageUp as in other
      // editors; on macOS Cmd+Option+Arrow, since Ctrl+Tab is the system's.
      const SingleActivator(LogicalKeyboardKey.tab, control: true): const _NextTabIntent(),
      const SingleActivator(LogicalKeyboardKey.pageDown, control: true): const _NextTabIntent(),
      const SingleActivator(LogicalKeyboardKey.arrowRight, meta: true, alt: true): const _NextTabIntent(),
      const SingleActivator(LogicalKeyboardKey.tab, control: true, shift: true): const _PreviousTabIntent(),
      const SingleActivator(LogicalKeyboardKey.pageUp, control: true): const _PreviousTabIntent(),
      const SingleActivator(LogicalKeyboardKey.arrowLeft, meta: true, alt: true): const _PreviousTabIntent(),
      // Quick open
      const SingleActivator(LogicalKeyboardKey.keyP, control: true): const _QuickOpenIntent(),
      const SingleActivator(LogicalKeyboardKey.keyP, meta: true): const _QuickOpenIntent(),
      // Command palette. Ctrl/Cmd+Shift+P rather than Ctrl/Cmd+K, which the
      // mobile shell already uses for its own palette -- the two are separate
      // surfaces today (see desktop_commands.dart) and giving them the same
      // binding would imply otherwise.
      const SingleActivator(LogicalKeyboardKey.keyP, control: true, shift: true):
          const _CommandPaletteIntent(),
      const SingleActivator(LogicalKeyboardKey.keyP, meta: true, shift: true):
          const _CommandPaletteIntent(),
      // Search in files
      const SingleActivator(LogicalKeyboardKey.keyF, control: true, shift: true): const _SearchFilesIntent(),
      const SingleActivator(LogicalKeyboardKey.keyF, meta: true, shift: true): const _SearchFilesIntent(),
      // Focus terminal
      const SingleActivator(LogicalKeyboardKey.backquote, control: true): const _FocusTerminalIntent(),
      const SingleActivator(LogicalKeyboardKey.backquote, meta: true): const _FocusTerminalIntent(),
      // Settings
      const SingleActivator(LogicalKeyboardKey.comma, control: true): const _OpenSettingsIntent(),
      const SingleActivator(LogicalKeyboardKey.comma, meta: true): const _OpenSettingsIntent(),
      // Toggle sidebar
      const SingleActivator(LogicalKeyboardKey.keyB, control: true): const _ToggleSidebarIntent(),
      const SingleActivator(LogicalKeyboardKey.keyB, meta: true): const _ToggleSidebarIntent(),
      // Toggle secondary sidebar
      const SingleActivator(LogicalKeyboardKey.keyJ, control: true): const _ToggleSecondarySidebarIntent(),
      const SingleActivator(LogicalKeyboardKey.keyJ, meta: true): const _ToggleSecondarySidebarIntent(),
      // Open the chat ("Code with Agent Ctrl+L"). Opens only; Ctrl/Cmd+J above still toggles.
      const SingleActivator(LogicalKeyboardKey.keyL, control: true): const _OpenChatIntent(),
      const SingleActivator(LogicalKeyboardKey.keyL, meta: true): const _OpenChatIntent(),
      // Toggle bottom panel
      const SingleActivator(LogicalKeyboardKey.keyJ, control: true, shift: true): const _ToggleBottomPanelIntent(),
      const SingleActivator(LogicalKeyboardKey.keyJ, meta: true, shift: true): const _ToggleBottomPanelIntent(),
      // D6 Part D: request an inline completion at the cursor (explicit-trigger, not
      // continuous -- see the D6 plan's Part D decision 3). Ctrl/Cmd+Space matches the
      // "trigger suggestion" binding most editors already use.
      const SingleActivator(LogicalKeyboardKey.space, control: true): const _RequestInlineCompletionIntent(),
      const SingleActivator(LogicalKeyboardKey.space, meta: true): const _RequestInlineCompletionIntent(),
      if (onDismissOverlay != null)
        const SingleActivator(LogicalKeyboardKey.escape): const _DismissOverlayIntent(),
      if (onOpenMenuBar != null) const SingleActivator(LogicalKeyboardKey.f10): const _OpenMenuBarIntent(),
    };

    return Actions(
      actions: {
        _SaveIntent: CallbackAction<_SaveIntent>(onInvoke: (_) => saveActiveFile(ref, context: context)),
        _CloseTabIntent: CallbackAction<_CloseTabIntent>(onInvoke: (_) => closeActiveEditor(ref)),
        _NextTabIntent: CallbackAction<_NextTabIntent>(onInvoke: (_) => switchEditorTab(ref, 1)),
        _PreviousTabIntent: CallbackAction<_PreviousTabIntent>(onInvoke: (_) => switchEditorTab(ref, -1)),
        _OpenSettingsIntent: CallbackAction<_OpenSettingsIntent>(
          onInvoke: (_) => ref.read(ideEventBusProvider).publish(const ShowSettingsRequested()),
        ),
        _QuickOpenIntent: CallbackAction<_QuickOpenIntent>(onInvoke: (_) => _handleQuickOpen(ref)),
        _CommandPaletteIntent: CallbackAction<_CommandPaletteIntent>(
          onInvoke: (_) =>
              ref.read(ideEventBusProvider).publish(const ShowCommandPaletteRequested()),
        ),
        _SearchFilesIntent: CallbackAction<_SearchFilesIntent>(
          onInvoke: (_) => ref.read(layoutNotifierProvider.notifier).showSearchPanel(),
        ),
        _FocusTerminalIntent: CallbackAction<_FocusTerminalIntent>(onInvoke: (_) => _handleFocusTerminal(ref)),
        _ToggleSidebarIntent: CallbackAction<_ToggleSidebarIntent>(onInvoke: (_) => _handleToggleSidebar(ref)),
        _ToggleSecondarySidebarIntent: CallbackAction<_ToggleSecondarySidebarIntent>(onInvoke: (_) => _handleToggleSecondarySidebar(ref)),
        _OpenChatIntent: CallbackAction<_OpenChatIntent>(onInvoke: (_) => openChat(ref)),
        _ToggleBottomPanelIntent: CallbackAction<_ToggleBottomPanelIntent>(onInvoke: (_) => _handleToggleBottomPanel(ref)),
        _RequestInlineCompletionIntent: CallbackAction<_RequestInlineCompletionIntent>(onInvoke: (_) => _handleRequestInlineCompletion(ref)),
        if (onDismissOverlay != null)
          _DismissOverlayIntent: CallbackAction<_DismissOverlayIntent>(
            onInvoke: (_) => onDismissOverlay!(),
          ),
        if (onOpenMenuBar != null)
          _OpenMenuBarIntent: CallbackAction<_OpenMenuBarIntent>(onInvoke: (_) => onOpenMenuBar!()),
      },
      child: Shortcuts(shortcuts: shortcuts, child: Focus(autofocus: true, child: child)),
    );
  }

  void _handleQuickOpen(WidgetRef ref) {
    ref.read(ideEventBusProvider).publish(const ShowQuickOpenRequested());
  }

  void _handleFocusTerminal(WidgetRef ref) {
    ref.read(layoutNotifierProvider.notifier).toggleBottomPanel();
    ref.read(ideEventBusProvider).publish(const FocusTerminalRequested());
  }

  void _handleToggleSidebar(WidgetRef ref) {
    ref.read(layoutNotifierProvider.notifier).togglePrimarySidebar();
  }

  void _handleToggleSecondarySidebar(WidgetRef ref) {
    ref.read(layoutNotifierProvider.notifier).toggleSecondarySidebar();
  }

  void _handleToggleBottomPanel(WidgetRef ref) {
    ref.read(layoutNotifierProvider.notifier).toggleBottomPanel();
  }

  void _handleRequestInlineCompletion(WidgetRef ref) {
    ref.read(ideEventBusProvider).publish(const RequestInlineCompletionRequested());
  }
}

// Intent classes
class _SaveIntent extends Intent { const _SaveIntent(); }
class _CloseTabIntent extends Intent { const _CloseTabIntent(); }
class _NextTabIntent extends Intent { const _NextTabIntent(); }
class _PreviousTabIntent extends Intent { const _PreviousTabIntent(); }
class _QuickOpenIntent extends Intent { const _QuickOpenIntent(); }
class _OpenSettingsIntent extends Intent { const _OpenSettingsIntent(); }
class _CommandPaletteIntent extends Intent { const _CommandPaletteIntent(); }
class _SearchFilesIntent extends Intent { const _SearchFilesIntent(); }
class _FocusTerminalIntent extends Intent { const _FocusTerminalIntent(); }
class _ToggleSidebarIntent extends Intent { const _ToggleSidebarIntent(); }
class _ToggleSecondarySidebarIntent extends Intent { const _ToggleSecondarySidebarIntent(); }
class _ToggleBottomPanelIntent extends Intent { const _ToggleBottomPanelIntent(); }
class _RequestInlineCompletionIntent extends Intent { const _RequestInlineCompletionIntent(); }
class _DismissOverlayIntent extends Intent { const _DismissOverlayIntent(); }
class _OpenChatIntent extends Intent { const _OpenChatIntent(); }
class _OpenMenuBarIntent extends Intent { const _OpenMenuBarIntent(); }