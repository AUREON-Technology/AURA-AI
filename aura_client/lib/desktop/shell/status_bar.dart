/// Status bar for Desktop IDE (docs/design/aura-ide/editor-file-open.jpg).
///
/// In the design's order: the remote button, the branch and the error and warning counts; then the
/// cursor position, tab settings, encoding, line ending and language of the open file, pending
/// approvals, the update offer and AURA. The server the computer is paired to follows the counts.
/// The bell that ended the bar is the title bar's inbox since 2026-12-13.
///
/// Both halves scroll sideways rather than overflow, so no window width, language or text size
/// breaks the bar. In a narrow window what is cut off first is what matters least: the left half
/// keeps its start (the remote button) and the right half its end (approvals, the update, AURA).
library;

import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/config/backend_url_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/desktop/diagnostics/diagnostics_notifier.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/shell/desktop_actions.dart';
import 'package:aura_client/desktop/shell/desktop_breakpoint.dart';
import 'package:aura_client/desktop/shell/editor_position.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/desktop/update/update_flow.dart';
import 'package:aura_client/features/engineering/presentation/hostd_pairing_flow.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Room kept for the left half before the right half starts to be cut off...
const double _kLeftReserve = 360;

/// ...in a window wide enough to afford it; below that the right half still gets this share.
const double _kMinRightShare = 0.4;

class StatusBar extends ConsumerWidget {
  const StatusBar({super.key, this.agentPanelFloating = false, this.sidebarFloating = false});

  /// The AI panel is floating over the content area (narrow windows), so what an item opens
  /// underneath it would not be visible.
  final bool agentPanelFloating;

  /// The primary sidebar is floating over the content area.
  final bool sidebarFloating;

  /// Shows a primary sidebar panel. Unlike the activity bar's items this never hides it: the
  /// status bar items say where to look, they do not toggle.
  void _showSidebar(WidgetRef ref, void Function(LayoutNotifier layout) show) {
    final layout = ref.read(layoutNotifierProvider.notifier);
    // A floating AI panel is drawn over the primary sidebar.
    if (agentPanelFloating) layout.toggleSecondarySidebar();
    show(layout);
  }

  void _showProblems(WidgetRef ref) {
    final layout = ref.read(layoutNotifierProvider.notifier);
    // The bottom panel is under whatever floats, and under the scrim.
    if (agentPanelFloating) layout.toggleSecondarySidebar();
    if (sidebarFloating) layout.togglePrimarySidebar();
    showBottomTab(ref, BottomTab.problems);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final ideDensity = context.ideDensity;
    // Same source as the sidebar's HostPanel (hostdStatusProvider actively
    // polls /status) — do not read a separately-tracked connection flag here,
    // or the two indicators can disagree (previously this watched
    // hostNotifierProvider, which nothing ever refreshed, so it showed
    // "Disconnected" even while HostPanel correctly showed the host running).
    final status = ref.watch(hostdStatusProvider).value;
    // Paired, but to a server other than the one this app is signed in to: the daemon will never
    // connect, so "Reconnecting..." would be a permanent lie. See
    // HostdStatusSnapshot.pairedToDifferentServer.
    final otherServer = status?.pairedToDifferentServer(ref.watch(backendUrlProvider)) ?? false;
    final pendingApprovals = ref.watch(approvalNotifierProvider).pendingApprovals;
    final updateCheck = ref.watch(desktopUpdateProvider);
    final update = updateCheck.hasError ? null : updateCheck.value;
    // Downloaded in the background (release train): the item says it is ready to install.
    final download = ref.watch(desktopUpdateDownloadProvider);
    final updateReady = download is DesktopUpdateReady;
    // `null` when no scan of the open folder has succeeded -- which is not "no problems". The
    // bar only reports: it is the Problems tab that scans.
    final folder = ref.watch(workspaceNotifierProvider.select((w) => w.activeWorkspace?.rootPath));
    final counts = ref.watch(diagnosticsNotifierProvider.select(
      (s) => s.scanned && s.rootPath == folder ? (s.errorCount, s.warningCount) : null,
    ));

    // Everything below used to be a literal: 'main', 'Ln 1, Col 1', 'LF'.
    // The status bar is the one always-visible readout in the IDE, and a
    // developer checks it right before a commit or a push -- a placeholder
    // branch name there is worse than no branch name at all.
    //
    // `null` covers both "no repository loaded yet" and a real detached HEAD (see
    // GitState.branch) -- neither is a branch name, so neither gets rendered as one.
    final branch = ref.watch(gitNotifierProvider.select((g) => g.branch));
    final editorState = ref.watch(editorNotifierProvider);
    final activeTab = editorState.activeTab;
    // `contentFor` is read rather than watched: the buffer lives outside
    // EditorState, so this rebuilds on cursor movement (which is what moves
    // Ln/Col) rather than on every keystroke.
    final content = activeTab == null
        ? null
        : ref.read(editorNotifierProvider.notifier).contentFor(activeTab.id);
    final position = (content == null || activeTab?.cursorPosition == null)
        ? null
        : lineColumnFor(content, activeTab!.cursorPosition!.offset);
    final lineEnding = content == null ? null : lineEndingLabelFor(content);

    return Material(
      color: palette.background,
      child: SizedBox(
        height: ideDensity.statusBarHeight,
        child: LayoutBuilder(
          builder: (context, constraints) {
            final width = constraints.maxWidth;
            // In a narrow window approvals and updates are an icon (and a count); the words are
            // in their tooltips.
            final compact = DesktopBreakpoint.of(width) == DesktopBreakpoint.compact;

            final left = <Widget>[
              _remoteItem(context, ref, status, otherServer: otherServer, compact: compact),
              _StatusItem(
                key: const ValueKey('status-bar-branch'),
                icon: Icons.source_outlined,
                text: branch ?? l10n.ideStatusNoBranch,
                textDirection: branch == null ? null : TextDirection.ltr,
                maxWidth: compact ? 140 : 240,
                tooltip: l10n.ideStatusBranchTooltip(branch ?? l10n.ideStatusNoBranch),
                onTap: () => _showSidebar(ref, (layout) => layout.showSourceControlPanel()),
              ),
              _StatusItem(
                key: const ValueKey('status-bar-problems'),
                icon: Icons.cancel_outlined,
                text: counts == null ? '–' : '${counts.$1}',
                secondIcon: Icons.warning_amber_outlined,
                secondText: counts == null ? '–' : '${counts.$2}',
                tooltip: counts == null
                    ? l10n.ideStatusProblemsUnchecked
                    : l10n.ideStatusProblems(counts.$1, counts.$2),
                // The tooltip alone would not say what was not checked.
                semanticLabel: counts == null ? l10n.ideBottomProblems : null,
                onTap: () => _showProblems(ref),
              ),
              if (status?.backendUrl != null)
                _StatusItem(
                  key: const ValueKey('status-bar-backend'),
                  icon: Icons.dns_outlined,
                  text: status!.backendUrl!,
                  textDirection: TextDirection.ltr,
                  maxWidth: compact ? 180 : 280,
                  tooltip: status.backendUrl,
                ),
            ];

            final right = <Widget>[
              // Cursor position, encoding, line ending and language describe the open
              // buffer -- with no tab open there is no buffer to describe, so
              // they are absent rather than showing a default.
              if (position != null)
                _StatusItem(
                  key: const ValueKey('status-bar-position'),
                  text: l10n.ideStatusLineColumn(position.line, position.column),
                ),
              AuraUnavailable(
                label: l10n.ideStatusTabSettings,
                child: _StatusItem(text: l10n.ideStatusTabSettings),
              ),
              // UTF-8 is a genuine constant, not another placeholder:
              // WorkspaceFileService reads and writes through readAsString /
              // writeAsString, whose default codec is UTF-8, so the IDE has no
              // other encoding to be in. Shown only alongside an open buffer.
              if (activeTab != null)
                const _StatusItem(
                  key: ValueKey('status-bar-encoding'),
                  text: 'UTF-8',
                  textDirection: TextDirection.ltr,
                ),
              if (lineEnding != null)
                _StatusItem(
                  key: const ValueKey('status-bar-line-ending'),
                  // `Mixed` is the one label that is a word rather than a
                  // terminator's conventional name (LF/CRLF/CR stay as they are).
                  text: lineEnding == 'Mixed' ? l10n.ideStatusLineEndingMixed : lineEnding,
                  textDirection: lineEnding == 'Mixed' ? null : TextDirection.ltr,
                ),
              if (activeTab != null)
                _StatusItem(
                  key: const ValueKey('status-bar-language'),
                  text: languageNameFor(languageIdFor(activeTab.path)) ?? l10n.ideStatusPlainText,
                ),
              // D5: pending interactive-approval count -- tap to review/approve/reject in the Agent
              // panel's Approvals tab.
              if (pendingApprovals.isNotEmpty)
                _StatusItem(
                  key: const ValueKey('status-bar-approvals'),
                  icon: Icons.pending_actions_outlined,
                  text: compact
                      ? '${pendingApprovals.length}'
                      : l10n.ideStatusPendingApprovals(pendingApprovals.length),
                  color: palette.warning,
                  tooltip: l10n.ideStatusPendingApprovals(pendingApprovals.length),
                  onTap: () => _showSidebar(ref, (layout) => layout.showAgentPanel(IdeAgentTab.approvals)),
                ),
              // M8.10: a newer release (or a deliberate rollback) on the update channel. Only
              // ever an offer -- nothing downloads until the person chooses it.
              if (update != null)
                _StatusItem(
                  key: const ValueKey('status-bar-update'),
                  icon: update.isRollback ? Icons.history : Icons.system_update_alt,
                  text: compact
                      ? null
                      : (updateReady && !update.isRollback ? l10n.ideStatusUpdateReady : desktopUpdateAction(l10n, update)),
                  color: palette.warning,
                  tooltip: desktopUpdateNotice(l10n, update),
                  onTap: () => confirmDesktopUpdate(context, ref, update),
                ),
              // Audit D2: a failed check (unreachable channel, bad signature, a build without a
              // signing key) is said, not shown as "up to date". Tap to check again.
              if (updateCheckFailed(updateCheck))
                _StatusItem(
                  key: const ValueKey('status-bar-update-failed'),
                  icon: Icons.sync_problem_outlined,
                  text: compact ? null : l10n.ideStatusUpdateCheckFailed,
                  tooltip: l10n.ideStatusUpdateCheckFailedTooltip('${updateCheck.error}'),
                  semanticLabel: l10n.ideStatusUpdateCheckFailed,
                  onTap: () => ref.invalidate(desktopUpdateProvider),
                ),
              _StatusItem(
                key: const ValueKey('status-bar-account'),
                text: l10n.ideStatusAccount,
                tooltip: l10n.settingsSectionAccount,
                semanticLabel: l10n.ideStatusAccount,
                onTap: () => ref
                    .read(ideEventBusProvider)
                    .publish(const ShowSettingsRequested(IdeSettingsCategory.account)),
              ),
            ];

            return Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Expanded(child: _Half(children: left)),
                ConstrainedBox(
                  constraints: BoxConstraints(
                    maxWidth: math.max(width * _kMinRightShare, width - _kLeftReserve),
                  ),
                  child: _Half(keepEnd: true, children: right),
                ),
              ],
            );
          },
        ),
      ),
    );
  }

  /// The remote button: the connection state is its label, and its tooltip.
  Widget _remoteItem(
    BuildContext context,
    WidgetRef ref,
    HostdStatusSnapshot? status, {
    required bool otherServer,
    required bool compact,
  }) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final reachable = status?.reachable ?? false;
    final authenticated = status?.authenticated ?? false;
    // Nullable on purpose -- null means the daemon never reported `backend_connected`, i.e. an
    // aura_hostd older than the field itself. See HostdStatusSnapshot.backendConnected.
    // `authenticated` (has a stored pairing token) and this (the daemon's socket to the backend
    // is actually open right now) can disagree for as long as a post-drop reconnect is in
    // backoff -- e.g. right after a backend redeploy -- during which every tool call still fails
    // with "no desktop app is connected". That gap reads "Reconnecting...", not "Connected".
    final backendConnected = status?.backendConnected;
    final maxWidth = compact ? 180.0 : 360.0;
    String withServer(String message) =>
        status?.backendUrl == null ? message : '$message\n${status!.backendUrl}';

    // G-12: a daemon the server no longer accepts (4401, credentials rejected) or one paired to
    // another server needs pairing again, and the Host panel offering that is hidden once the
    // daemon is authenticated -- so here the button is the way in.
    if ((status?.needsRepair ?? false) || (reachable && otherServer)) {
      final label = (status?.needsRepair ?? false)
          ? l10n.hostStatusRepairRequired
          : l10n.ideStatusHostOtherServer;
      return _StatusItem(
        key: const ValueKey('status-bar-repair'),
        icon: Icons.link_off,
        text: label,
        color: palette.danger,
        maxWidth: maxWidth,
        tooltip: '$label\n${l10n.ideStatusRepairTooltip}',
        semanticLabel: label,
        onTap: () => pairHostDaemon(context, ref),
      );
    }

    final label = !reachable
        ? l10n.ideStatusHostNotRunning
        : !authenticated
            ? l10n.ideStatusHostNotPaired
            : switch (backendConnected) {
                true => l10n.ideStatusHostConnected,
                false => l10n.ideStatusReconnecting,
                null => l10n.ideStatusHostUnknown,
              };
    // Filled as in the design while all is well; anything else keeps its own colour, so it
    // stands out.
    final connected = reachable && authenticated && backendConnected == true;
    return _StatusItem(
      key: const ValueKey('status-bar-remote'),
      icon: !reachable
          ? Icons.cloud_off
          : (authenticated && backendConnected != true ? Icons.cloud_sync : Icons.cloud_done),
      text: label,
      color: connected ? palette.onBrand : (!reachable ? palette.danger : palette.warning),
      fill: connected ? palette.brand : null,
      maxWidth: maxWidth,
      tooltip: withServer(label),
      semanticLabel: label,
      onTap: () => _showSidebar(ref, (layout) => layout.showExplorerPanel()),
    );
  }
}

/// One half of the bar. It scrolls sideways when it does not fit; [keepEnd] starts it at its end,
/// so the start is what goes out of sight.
class _Half extends StatelessWidget {
  const _Half({required this.children, this.keepEnd = false});

  final List<Widget> children;
  final bool keepEnd;

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      reverse: keepEnd,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: children,
      ),
    );
  }
}

/// One thing on the bar. With [onTap] it is a button, named for a screen reader by
/// [semanticLabel] (or else [tooltip]) rather than by its glyphs and numbers.
class _StatusItem extends StatelessWidget {
  const _StatusItem({
    super.key,
    this.icon,
    this.text,
    this.secondIcon,
    this.secondText,
    this.color,
    this.fill,
    this.tooltip,
    this.semanticLabel,
    this.textDirection,
    this.maxWidth = double.infinity,
    this.onTap,
  });

  final IconData? icon;
  final String? text;

  /// A second icon and text in the same item: the warning count beside the error count.
  final IconData? secondIcon;
  final String? secondText;

  final Color? color;

  /// Behind the item; the bar's own background when null.
  final Color? fill;

  final String? tooltip;
  final String? semanticLabel;

  /// Set for what reads left to right in any language: branch names, URLs, `UTF-8`.
  final TextDirection? textDirection;

  /// Longer text is cut short; the tooltip has it all.
  final double maxWidth;

  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final foreground = color ?? palette.textSecondary;
    final style = Theme.of(context).textTheme.bodySmall?.copyWith(color: foreground, fontSize: 11, height: 1.2);

    List<Widget> part(IconData? icon, String? text) => [
          if (icon != null) Icon(icon, size: 14, color: foreground),
          if (icon != null && text != null) const SizedBox(width: AuraSpacing.xs),
          if (text != null)
            Flexible(
              child: Text(
                text,
                maxLines: 1,
                softWrap: false,
                overflow: TextOverflow.ellipsis,
                textDirection: textDirection,
                style: style,
              ),
            ),
        ];

    final content = ConstrainedBox(
      constraints: BoxConstraints(maxWidth: maxWidth),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            ...part(icon, text),
            if (secondIcon != null) const SizedBox(width: AuraSpacing.sm),
            ...part(secondIcon, secondText),
          ],
        ),
      ),
    );

    final onTap = this.onTap;
    final tooltip = this.tooltip;
    if (onTap == null) {
      return tooltip == null ? content : Tooltip(message: tooltip, child: content);
    }
    return MergeSemantics(
      child: Semantics(
        button: true,
        label: semanticLabel ?? tooltip ?? text,
        child: Tooltip(
          message: tooltip ?? text ?? '',
          child: Material(
            color: fill ?? Colors.transparent,
            child: InkWell(
              onTap: onTap,
              child: ExcludeSemantics(child: content),
            ),
          ),
        ),
      ),
    );
  }
}
