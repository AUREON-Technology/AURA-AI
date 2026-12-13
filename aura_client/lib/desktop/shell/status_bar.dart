/// Status bar for Desktop IDE (docs/design/aura-ide/editor-file-open.jpg).
///
/// In the design's order: the remote button, the branch and the error and warning counts; then the
/// cursor position, tab settings, encoding, line ending and language of the open file, pending
/// approvals, the update offer, AURA and notifications. The server the computer is paired to
/// follows the counts.
///
/// Both halves scroll sideways rather than overflow, so no window width, language or text size
/// breaks the bar. In a narrow window what is cut off first is what matters least: the left half
/// keeps its start (the remote button) and the right half its end (approvals, AURA, the bell).
library;

import 'dart:io';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';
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
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/features/chat/presentation/widgets/sandbox_diff_view.dart';
import 'package:aura_client/features/engineering/presentation/hostd_pairing_flow.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Room kept for the left half before the right half starts to be cut off...
const double _kLeftReserve = 360;

/// ...in a window wide enough to afford it; below that the right half still gets this share.
const double _kMinRightShare = 0.4;

const double _kNotificationsWidth = 300;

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
              // D5: pending interactive-approval count -- tap to review/approve/reject.
              if (pendingApprovals.isNotEmpty)
                _StatusItem(
                  key: const ValueKey('status-bar-approvals'),
                  icon: Icons.pending_actions_outlined,
                  text: compact
                      ? '${pendingApprovals.length}'
                      : l10n.ideStatusPendingApprovals(pendingApprovals.length),
                  color: palette.warning,
                  tooltip: l10n.ideStatusPendingApprovals(pendingApprovals.length),
                  onTap: () => _showApprovalsDialog(context, ref),
                ),
              // M8.10: a newer release (or a deliberate rollback) on the update channel. Only
              // ever an offer -- nothing downloads until the person chooses it.
              if (update != null)
                _StatusItem(
                  key: const ValueKey('status-bar-update'),
                  icon: update.isRollback ? Icons.history : Icons.system_update_alt,
                  text: compact ? null : _updateAction(l10n, update),
                  color: palette.warning,
                  tooltip: _updateNotice(l10n, update),
                  onTap: () => _confirmUpdate(context, ref, update),
                ),
              // Audit D2: a failed check (unreachable channel, bad signature, a build without a
              // signing key) is said, not shown as "up to date". Tap to check again.
              if (updateCheck.hasError)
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
              _Notifications(
                update: update,
                checkFailed: updateCheck.hasError,
                onUpdate: (offer) => _confirmUpdate(context, ref, offer),
                onRetry: () => ref.invalidate(desktopUpdateProvider),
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

String _updateNotice(AppLocalizations l10n, AvailableUpdate update) => update.isRollback
    ? l10n.ideStatusRolledBackTooltip(update.version.toString())
    : l10n.ideStatusUpdateAvailableTooltip(update.version.toString());

String _updateAction(AppLocalizations l10n, AvailableUpdate update) => update.isRollback
    ? l10n.ideStatusRollBackTo(update.version.toString())
    : l10n.ideStatusUpdateTo(update.version.toString());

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

/// The bell: what there is to tell, which today is the update channel. The same offer stays on the
/// bar next to it.
class _Notifications extends StatefulWidget {
  const _Notifications({
    required this.update,
    required this.checkFailed,
    required this.onUpdate,
    required this.onRetry,
  });

  final AvailableUpdate? update;
  final bool checkFailed;
  final void Function(AvailableUpdate update) onUpdate;
  final VoidCallback onRetry;

  @override
  State<_Notifications> createState() => _NotificationsState();
}

class _NotificationsState extends State<_Notifications> {
  final _menu = MenuController();

  Widget _entry(String message, {required Key key, required String action, required VoidCallback onPressed}) {
    return Padding(
      padding: const EdgeInsets.only(top: AuraSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(message, style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: AuraSpacing.sm),
          AuraButton(
            key: key,
            label: action,
            expand: true,
            onPressed: () {
              _menu.close();
              onPressed();
            },
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final update = widget.update;
    final hasNotice = update != null || widget.checkFailed;
    return MenuAnchor(
      controller: _menu,
      menuChildren: [
        SizedBox(
          width: _kNotificationsWidth,
          child: Padding(
            padding: const EdgeInsets.all(AuraSpacing.md),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(l10n.ideStatusNotifications, style: Theme.of(context).textTheme.titleSmall),
                if (!hasNotice)
                  Padding(
                    padding: const EdgeInsets.only(top: AuraSpacing.md),
                    child: Text(l10n.ideStatusNoNotifications, style: Theme.of(context).textTheme.bodySmall),
                  ),
                if (update != null)
                  _entry(
                    _updateNotice(l10n, update),
                    key: const ValueKey('status-bar-notification-update'),
                    action: _updateAction(l10n, update),
                    onPressed: () => widget.onUpdate(update),
                  ),
                // Audit D2 again: a check that failed is not "no new notifications".
                if (widget.checkFailed)
                  _entry(
                    l10n.ideStatusUpdateCheckFailed,
                    key: const ValueKey('status-bar-notification-retry'),
                    action: l10n.retry,
                    onPressed: widget.onRetry,
                  ),
              ],
            ),
          ),
        ),
      ],
      child: _StatusItem(
        key: const ValueKey('status-bar-notifications'),
        icon: hasNotice ? Icons.notifications_active_outlined : Icons.notifications_none,
        tooltip: l10n.ideStatusNotifications,
        onTap: () => _menu.isOpen ? _menu.close() : _menu.open(),
      ),
    );
  }
}

/// M8.10: asks before updating. On Windows it downloads (checksum-verified), starts the installer
/// and quits so the installer can replace the app's files; it relaunches the app when done.
/// Unsaved buffers are flushed to the hot-exit backup first, so they come back after the update.
/// On Linux there is no in-app installer: this opens the download instead.
Future<void> _confirmUpdate(BuildContext context, WidgetRef ref, AvailableUpdate update) async {
  final updater = ref.read(desktopUpdaterProvider);
  final windows = Platform.isWindows;
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (dialogContext) => AlertDialog(
      title: Text(
        update.isRollback
            ? dialogContext.l10n.ideUpdateRollbackTitle(update.version.toString())
            : dialogContext.l10n.ideUpdateTitle(update.version.toString()),
      ),
      content: Text(
        windows
            ? (update.isRollback
                ? dialogContext.l10n.ideUpdateWindowsRollbackBody(update.version.toString())
                : dialogContext.l10n.ideUpdateWindowsBody(update.version.toString()))
            : dialogContext.l10n.ideUpdateLinuxBody(update.version.toString()),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(dialogContext).pop(false),
          child: Text(dialogContext.l10n.ideNotNow),
        ),
        TextButton(
          onPressed: () => Navigator.of(dialogContext).pop(true),
          child: Text(windows ? dialogContext.l10n.ideUpdateInstallRestart : dialogContext.l10n.ideUpdateDownload),
        ),
      ],
    ),
  );
  if (confirmed != true || !context.mounted) return;

  if (!windows) {
    await launchUrl(update.asset.url, mode: LaunchMode.externalApplication);
    return;
  }

  showDialog<void>(
    context: context,
    barrierDismissible: false,
    builder: (progressContext) => AlertDialog(
      content: Row(children: [
        const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2)),
        const SizedBox(width: AuraSpacing.md),
        Expanded(child: Text(progressContext.l10n.ideUpdateDownloading)),
      ]),
    ),
  );
  try {
    final installer = await updater.download(update);
    await ref.read(editorNotifierProvider.notifier).flushBackups();
    await updater.install(installer);
    exit(0);
  } catch (error) {
    if (!context.mounted) return;
    Navigator.of(context, rootNavigator: true).pop();
    AuraSnackbar.show(
      context,
      message: error is UpdateIntegrityException
          ? context.l10n.ideUpdateChecksumFailed
          : context.l10n.ideUpdateFailed(error.toString()),
      kind: AuraSnackbarKind.error,
    );
  }
}

/// D5's approval review UI: every currently-pending approval, stacked (not a single blocking
/// modal that would hide the others while more than one is queued), each with its own
/// Approve/Reject.
void _showApprovalsDialog(BuildContext context, WidgetRef ref) {
  showDialog<void>(
    context: context,
    builder: (dialogContext) => Consumer(
      builder: (context, dialogRef, _) {
        final approvalState = dialogRef.watch(approvalNotifierProvider);
        final approvals = approvalState.pendingApprovals;
        // Audit C3: why the daemon refused an answer (or could not list the approvals at all)
        // is shown, not swallowed, so the person is not left with an agent that stays blocked.
        final fetchError = dialogRef.watch(approvalsFetchErrorProvider);
        final palette = AuraPalette.of(context);
        if (approvals.isEmpty) Navigator.of(dialogContext).pop();
        return AlertDialog(
          backgroundColor: palette.surface,
          title: Text(context.l10n.idePendingApprovalsTitle),
          content: SizedBox(
            width: 480,
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxHeight: 400),
              child: ListView.separated(
                shrinkWrap: true,
                itemCount: approvals.length + (fetchError == null ? 0 : 1),
                separatorBuilder: (_, _) => const Divider(height: AuraSpacing.lg),
                itemBuilder: (context, index) {
                  if (fetchError != null && index == 0) {
                    return Text(
                      fetchError,
                      key: const ValueKey('approvals-fetch-error'),
                      style: TextStyle(fontSize: 12, color: palette.danger),
                    );
                  }
                  final approval = approvals[index - (fetchError == null ? 0 : 1)];
                  final root = approval.arguments['root'] as String?;
                  // D6: a write-kind approval (queued by aura_hostd's write-gating retrofit, C.3)
                  // carries a diff instead of a command string -- render it with the same
                  // SandboxDiffView the Git panel and chat's own pending-tool-call previews use,
                  // rather than a new widget.
                  final isWrite = approval.tool == 'write_files';
                  final paths = isWrite ? (approval.arguments['paths'] as List?)?.cast<String>() : null;
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      if (isWrite) ...[
                        Text(
                          root != null
                              ? context.l10n.ideApprovalFilesInRoot(paths?.length ?? 0, root)
                              : context.l10n.ideApprovalFiles(paths?.length ?? 0),
                          style: TextStyle(fontSize: 12, color: palette.textSecondary, fontWeight: FontWeight.w600),
                        ),
                        const SizedBox(height: AuraSpacing.xs),
                        SandboxDiffView(diffText: approval.arguments['diff_preview'] as String? ?? '', maxLines: 60),
                      ] else ...[
                        Text(
                          approval.arguments['command'] as String? ?? approval.tool,
                          style: AuraTypography.code(palette, fontSize: 13),
                        ),
                        if (root != null)
                          Padding(
                            padding: const EdgeInsets.only(top: 4),
                            child: Text(root, style: TextStyle(fontSize: 11, color: palette.textSecondary)),
                          ),
                      ],
                      if (approvalState.errors[approval.id] case final error?)
                        Padding(
                          padding: const EdgeInsets.only(top: AuraSpacing.xs),
                          child: Text(
                            error,
                            key: ValueKey('approval-error-${approval.id}'),
                            style: TextStyle(fontSize: 12, color: palette.danger),
                          ),
                        ),
                      const SizedBox(height: AuraSpacing.sm),
                      Row(
                        children: [
                          AuraButton(
                            label: context.l10n.ideApprove,
                            onPressed: () => dialogRef.read(approvalNotifierProvider.notifier).respond(approval.id, true),
                          ),
                          const SizedBox(width: AuraSpacing.sm),
                          AuraButton(
                            label: context.l10n.pendingActionsReject,
                            variant: AuraButtonVariant.destructive,
                            onPressed: () => dialogRef.read(approvalNotifierProvider.notifier).respond(approval.id, false),
                          ),
                        ],
                      ),
                    ],
                  );
                },
              ),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.of(dialogContext).pop(), child: Text(context.l10n.close)),
          ],
        );
      },
    ),
  );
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
