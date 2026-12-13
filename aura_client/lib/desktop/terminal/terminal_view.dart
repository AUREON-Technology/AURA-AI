/// Live, interactive terminal view for Desktop IDE (D4, upgraded to a real VT100 emulator).
///
/// Renders through the `xterm` package's [xterm.Terminal]/[xterm.TerminalView] rather than
/// dumping raw PTY text into a `SelectableText` -- the previous approach showed escape sequences
/// (cursor moves, clears, colors, OSC title-sets) as literal characters instead of interpreting
/// them, since nothing parsed them. `TerminalNotifier` (`state_notifiers.dart`) owns one
/// [xterm.Terminal] per session (`terminalFor`); this widget only renders it and forwards
/// layout/keyboard/mouse events, which the package widget already implements in full -- this
/// also resolves the "full xterm keymap is an explicit v1 scope cut" limitation D4 had, since the
/// package's own input handler covers Home/End/PageUp/F-keys/Alt combos that the old hand-rolled
/// `_translateKey` never did.
library;

import 'dart:async';

import 'package:aura_client/desktop/host/host_access.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:xterm/xterm.dart' as xterm;

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/l10n/l10n.dart';

const _bg = Color(0xFF14161B);
const _fg = Color(0xFFD4D4D4);

/// Matches the rest of the Desktop IDE's dark chrome rather than the package's own
/// `TerminalThemes.defaultTheme` (a very similar but not identical near-black) -- the ANSI
/// 16-color entries are the package's own defaults, since Aura has no design-system opinion on
/// terminal syntax colors.
const _theme = xterm.TerminalTheme(
  cursor: Color(0xAAD4D4D4),
  selection: Color(0xAAD4D4D4),
  foreground: _fg,
  background: _bg,
  black: Color(0xFF000000),
  red: Color(0xFFCD3131),
  green: Color(0xFF0DBC79),
  yellow: Color(0xFFE5E510),
  blue: Color(0xFF2472C8),
  magenta: Color(0xFFBC3FBC),
  cyan: Color(0xFF11A8CD),
  white: Color(0xFFE5E5E5),
  brightBlack: Color(0xFF666666),
  brightRed: Color(0xFFF14C4C),
  brightGreen: Color(0xFF23D18B),
  brightYellow: Color(0xFFF5F543),
  brightBlue: Color(0xFF3B8EEA),
  brightMagenta: Color(0xFFD670D6),
  brightCyan: Color(0xFF29B8DB),
  brightWhite: Color(0xFFFFFFFF),
  searchHitBackground: Color(0xFFFFFF2B),
  searchHitBackgroundCurrent: Color(0xFF31FF26),
  searchHitForeground: Color(0xFF000000),
);

class TerminalView extends ConsumerStatefulWidget {
  const TerminalView({super.key});

  @override
  ConsumerState<TerminalView> createState() => _TerminalViewState();
}

class _TerminalViewState extends ConsumerState<TerminalView> {
  /// True from the moment the first shell is claimed until its session exists, so the one frame in
  /// between reads "Starting terminal..." rather than the empty state.
  bool _starting = false;

  /// Starts the workspace's **first** shell once per app run (the notifier decides, `claimAutoStart`).
  /// After that a terminal only opens when the person asks for one: closing the last tab leaves the
  /// empty state rather than a shell that comes back on the next rebuild (FR-003).
  void _maybeAutoStart(String workspaceId, String rootPath, bool trusted) {
    final notifier = ref.read(terminalNotifierProvider.notifier);
    final hasSession = ref.read(terminalNotifierProvider).sessions.any((s) => s.workspaceId == workspaceId);
    // Until the folder is trusted there is nothing to start, and nothing is claimed either: the
    // first shell should still come up by itself the moment it is.
    if (!hasSession && !trusted) return;
    if (!notifier.claimAutoStart(workspaceId)) return;
    _starting = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      // `start` adds the session before its first await, so it exists once this returns.
      unawaited(notifier.start(workspaceId: workspaceId, rootPath: rootPath));
      setState(() => _starting = false);
    });
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final workspace = ref.watch(workspaceNotifierProvider).activeWorkspace;
    final hostdRoots = ref.watch(workspaceNotifierProvider).hostdRoots;

    if (workspace == null) {
      return _CenteredMessage(text: context.l10n.terminalOpenWorkspace, palette: palette);
    }

    final rootPath = workspace.rootPath;
    final matchingRoot = hostdRoots.where((r) => r.path == rootPath).firstOrNull;
    final trusted = matchingRoot?.trusted ?? false;

    _maybeAutoStart(workspace.id, rootPath, trusted);

    final notifier = ref.read(terminalNotifierProvider.notifier);
    // Watched only for session bookkeeping (which session is active, whether it's still
    // running) -- the terminal's actual screen content is driven by xterm.Terminal's own
    // Observable/render-object plumbing below, not by rebuilding this widget per output byte.
    final terminalState = ref.watch(terminalNotifierProvider);
    final workspaceSessions = terminalState.sessions.where((s) => s.workspaceId == workspace.id).toList();
    // The active session is global across workspaces; show it only when it is this workspace's.
    final session =
        workspaceSessions.where((s) => s.id == terminalState.activeSessionId).firstOrNull ??
        workspaceSessions.firstOrNull;

    Future<void> openNew() async {
      await notifier.start(workspaceId: workspace.id, rootPath: rootPath);
    }

    if (session == null) {
      if (matchingRoot == null) {
        return HostAccessNotice(
          workspaceRoot: rootPath,
          grantMessage: context.l10n.terminalGrantWorkspace,
          background: _bg,
          textStyle: const TextStyle(color: Color(0xFF808080), fontFamily: AuraTypography.monoFamily, fontFamilyFallback: AuraTypography.monoFallback, fontSize: 13),
        );
      }
      if (!trusted) {
        // The trust switch is on the daemon's settings page; the Explorer's Host panel is not
        // shown once the daemon is paired, so the button goes straight there.
        return _CenteredMessage(
          text: context.l10n.terminalUntrusted,
          palette: palette,
          action: TextButton(
            onPressed: () => context.push('/engineer-daemon'),
            child: Text(context.l10n.hostFullSettings),
          ),
        );
      }
      if (_starting) return _CenteredMessage(text: context.l10n.terminalStarting, palette: palette);
      // Every terminal was closed on purpose: say so, and let the person open one.
      return _CenteredMessage(
        text: context.l10n.terminalNoneOpen,
        palette: palette,
        action: TextButton(onPressed: openNew, child: Text(context.l10n.terminalNew)),
      );
    }

    final terminal = notifier.terminalFor(session.id);
    if (terminal == null) {
      return _CenteredMessage(text: context.l10n.terminalStarting, palette: palette);
    }

    return Container(
      color: _bg,
      child: Column(
        children: [
          // Real chrome: it follows the UI language. Only the grid below is forced left-to-right.
          _TerminalTabStrip(
            sessions: workspaceSessions,
            activeId: session.id,
            palette: palette,
            onSelect: notifier.setActive,
            onClose: (id) => unawaited(notifier.closeSession(id)),
            onNew: () => unawaited(openNew()),
          ),
          Expanded(
            child: LtrContent(
              child: Column(
                children: [
                  Expanded(
                    // xterm.TerminalView emits a semantics node per visible cell/row, and repaints
                    // (output bursts, resizes) faster than the Windows embedder's native ui::AXTree
                    // bridge can reconcile within one update -- logged as "Nodes left pending by the
                    // update". Those per-cell nodes carry no meaningful label for a screen reader
                    // anyway, so excluding the whole grid from the semantics tree removes the churn
                    // at its source instead of just silencing the symptom.
                    child: ExcludeSemantics(
                      // Clipped: the grid paints the line it is scrolled half-way through outside
                      // its own box, over the tab strip's underline.
                      child: ClipRect(
                        key: const ValueKey('terminalGridClip'),
                        child: xterm.TerminalView(
                          terminal,
                          theme: _theme,
                          textStyle: const xterm.TerminalStyle(fontFamily: AuraTypography.monoFamily, fontFamilyFallback: AuraTypography.monoFallback, fontSize: 12, height: 1.4),
                          autofocus: true,
                          padding: const EdgeInsets.all(AuraSpacing.sm),
                        ),
                      ),
                    ),
                  ),
                  if (!session.isRunning)
                    Padding(
                      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: AuraSpacing.xs),
                      child: Row(
                        children: [
                          Text(
                            session.startFailed
                                ? context.l10n.terminalCouldNotStart
                                : session.exitCode != null
                                ? context.l10n.terminalSessionEndedWithCode(session.exitCode!)
                                : context.l10n.terminalSessionEnded,
                            style: TextStyle(color: palette.textDisabled, fontSize: 12),
                          ),
                          const SizedBox(width: AuraSpacing.sm),
                          TextButton(
                            onPressed: () => notifier.restart(session.id, rootPath: rootPath),
                            child: Text(context.l10n.terminalRestart),
                          ),
                        ],
                      ),
                    ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// One tab per terminal of the workspace, a close button on each, and a "+" at the end.
class _TerminalTabStrip extends StatelessWidget {
  const _TerminalTabStrip({
    required this.sessions,
    required this.activeId,
    required this.palette,
    required this.onSelect,
    required this.onClose,
    required this.onNew,
  });

  final List<TerminalSessionState> sessions;
  final String activeId;
  final AuraPalette palette;
  final ValueChanged<String> onSelect;
  final ValueChanged<String> onClose;
  final VoidCallback onNew;

  @override
  Widget build(BuildContext context) {
    return Container(
      height: 32,
      decoration: BoxDecoration(
        border: Border(bottom: BorderSide(color: palette.border)),
      ),
      child: Row(
        children: [
          Expanded(
            child: ListView(
              scrollDirection: Axis.horizontal,
              children: [
                for (var i = 0; i < sessions.length; i++)
                  _TerminalTab(
                    key: ValueKey('terminalTab:${sessions[i].id}'),
                    label: context.l10n.terminalTabLabel(i + 1),
                    active: sessions[i].id == activeId,
                    palette: palette,
                    onSelect: () => onSelect(sessions[i].id),
                    onClose: () => onClose(sessions[i].id),
                  ),
              ],
            ),
          ),
          IconButton(
            tooltip: context.l10n.terminalNew,
            onPressed: onNew,
            icon: Icon(Icons.add, size: 16, color: palette.textSecondary),
            visualDensity: VisualDensity.compact,
          ),
        ],
      ),
    );
  }
}

class _TerminalTab extends StatelessWidget {
  const _TerminalTab({
    super.key,
    required this.label,
    required this.active,
    required this.palette,
    required this.onSelect,
    required this.onClose,
  });

  final String label;
  final bool active;
  final AuraPalette palette;
  final VoidCallback onSelect;
  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onSelect,
      child: Container(
        padding: const EdgeInsetsDirectional.only(start: AuraSpacing.sm),
        decoration: BoxDecoration(
          border: Border(bottom: BorderSide(color: active ? palette.brand : Colors.transparent, width: 2)),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(label, style: TextStyle(color: active ? palette.textPrimary : palette.textSecondary, fontSize: 12)),
            IconButton(
              tooltip: context.l10n.terminalClose,
              onPressed: onClose,
              icon: Icon(Icons.close, size: 14, color: palette.textSecondary),
              visualDensity: VisualDensity.compact,
              constraints: const BoxConstraints.tightFor(width: 28, height: 28),
              padding: EdgeInsets.zero,
            ),
          ],
        ),
      ),
    );
  }
}

class _CenteredMessage extends StatelessWidget {
  const _CenteredMessage({required this.text, required this.palette, this.action});

  final String text;
  final AuraPalette palette;

  /// An optional button under the text (the empty state's "New terminal").
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    return Container(
      color: _bg,
      child: Center(
        child: Padding(
          padding: const EdgeInsets.all(AuraSpacing.lg),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                text,
                textAlign: TextAlign.center,
                style: const TextStyle(color: Color(0xFF808080), fontFamily: AuraTypography.monoFamily, fontFamilyFallback: AuraTypography.monoFallback, fontSize: 13),
              ),
              ?action,
            ],
          ),
        ),
      ),
    );
  }
}
