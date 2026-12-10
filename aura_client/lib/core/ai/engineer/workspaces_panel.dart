import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../design_system/design_system.dart';
import '../../network/aura_api_error.dart';
import 'engineer_workspaces.dart';

/// Panel listing the engineer agent's persistent workspaces.
///
/// Exists because a workspace is server-side state with a deadline on it, and until now the
/// only way to know one existed was to ask the agent. Three things are worth a user's attention
/// and all three are shown: which repository each workspace holds, whether it is running, and
/// how long before it is deleted for inactivity.
class EngineerWorkspacesPanel extends ConsumerWidget {
  const EngineerWorkspacesPanel({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final async = ref.watch(engineerWorkspacesProvider);

    return async.when(
      loading: () => const AuraSkeleton(height: 96),
      // A failed fetch is an error, not "not enabled" (INT-025): the client used to fold every
      // failure into an empty, disabled list. Kept quiet -- this is a secondary panel -- but it
      // says the right thing and offers a retry.
      error: (_, _) => AuraEmptyState(
        icon: Icons.cloud_off_outlined,
        title: context.l10n.coreEngineerWorkspacesUnavailableTitle,
        message: context.l10n.coreEngineerWorkspacesLoadFailed,
        actionLabel: context.l10n.retry,
        onAction: () => ref.invalidate(engineerWorkspacesProvider),
      ),
      data: (list) => _body(context, ref, list),
    );
  }

  Widget _body(BuildContext context, WidgetRef ref, EngineerWorkspaceList list) {
    if (!list.enabled) {
      // Not an error: this deployment simply has not switched the engineer agent on.
      return AuraEmptyState(
        icon: Icons.terminal_outlined,
        title: context.l10n.coreEngineerWorkspacesDisabledTitle,
        message: context.l10n.coreEngineerWorkspacesDisabledMessage,
      );
    }
    if (list.workspaces.isEmpty) {
      return AuraEmptyState(
        icon: Icons.folder_off_outlined,
        title: context.l10n.coreEngineerWorkspacesEmptyTitle,
        message: context.l10n.coreEngineerWorkspacesEmptyMessage(list.ttlHours.round()),
      );
    }

    final now = DateTime.now();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        AuraSectionHeader(title: context.l10n.coreEngineerWorkspacesHeader),
        for (final workspace in list.workspaces)
          Padding(
            padding: const EdgeInsets.only(bottom: AuraSpacing.md),
            child: _WorkspaceCard(workspace: workspace, now: now),
          ),
      ],
    );
  }
}

class _WorkspaceCard extends ConsumerWidget {
  const _WorkspaceCard({required this.workspace, required this.now});

  final EngineerWorkspace workspace;
  final DateTime now;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);

    return AuraCard(
      semanticLabel: context.l10n.coreEngineerWorkspaceSemanticLabel(workspace.repo),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  workspace.repo,
                  style: Theme.of(context).textTheme.titleMedium,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
              _StatusChip(running: workspace.isRunning),
            ],
          ),
          const SizedBox(height: AuraSpacing.sm),
          Text(
            _expiryLabel(context.l10n, workspace, now),
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: _isUrgent(workspace, now) ? palette.danger : palette.textSecondary,
                ),
          ),
          if (workspace.branch != null) ...[
            const SizedBox(height: AuraSpacing.xs),
            Text(
              context.l10n.coreEngineerWorkspaceBranch(workspace.branch!),
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
          _DiskLine(workspaceId: workspace.id),
          const SizedBox(height: AuraSpacing.md),
          Wrap(
            alignment: WrapAlignment.end,
            spacing: AuraSpacing.sm,
            runSpacing: AuraSpacing.xs,
            children: [
              if (workspace.isRunning) ...[
                AuraButton(
                  label: context.l10n.coreEngineerWorkspaceRestart,
                  icon: Icons.restart_alt,
                  variant: AuraButtonVariant.ghost,
                  onPressed: () => _lifecycle(context, ref, 'restart'),
                ),
                AuraButton(
                  label: context.l10n.coreEngineerWorkspaceStop,
                  icon: Icons.stop_circle_outlined,
                  variant: AuraButtonVariant.ghost,
                  onPressed: () => _lifecycle(context, ref, 'stop'),
                ),
              ] else
                AuraButton(
                  label: context.l10n.coreEngineerWorkspaceStart,
                  icon: Icons.play_arrow_outlined,
                  variant: AuraButtonVariant.ghost,
                  onPressed: () => _lifecycle(context, ref, 'start'),
                ),
              AuraButton(
                label: context.l10n.commonDelete,
                icon: Icons.delete_outline,
                variant: AuraButtonVariant.ghost,
                onPressed: () => _confirmDelete(context, ref),
              ),
            ],
          ),
        ],
      ),
    );
  }

  /// Start, stop or restart. The server refuses a start the host has no room for (409
  /// `workspace_capacity`); that is said in plain words, since nothing is wrong with the workspace.
  Future<void> _lifecycle(BuildContext context, WidgetRef ref, String action) async {
    final l10n = context.l10n;
    String message;
    var kind = AuraSnackbarKind.success;
    try {
      final result = await ref.read(engineerWorkspacesClientProvider).lifecycle(workspace.id, action);
      message = !result.changed && action != 'restart'
          ? l10n.coreEngineerWorkspaceAlready
          : (action == 'stop' ? l10n.coreEngineerWorkspaceStopped : l10n.coreEngineerWorkspaceStarted);
      if (result.pausedYours.isNotEmpty) {
        message = '$message ${l10n.coreEngineerWorkspacePausedMine(result.pausedYours.join(', '))}';
      }
    } on WorkspaceCapacityRefused {
      message = l10n.coreEngineerWorkspaceCapacity;
      kind = AuraSnackbarKind.error;
    } on AuraApiError {
      message = l10n.coreEngineerWorkspaceActionFailed;
      kind = AuraSnackbarKind.error;
    }
    // Whatever happened, the list is what the server now says.
    ref.invalidate(engineerWorkspacesProvider);
    ref.invalidate(workspaceDiskUsageProvider(workspace.id));
    if (!context.mounted) return;
    AuraSnackbar.show(context, message: message, kind: kind);
  }

  /// Deleting throws away a checkout including anything uncommitted, and the server will not ask
  /// again -- so the confirmation says what is lost rather than "are you sure?".
  Future<void> _confirmDelete(BuildContext context, WidgetRef ref) async {
    // Act only on what the dialog returns. AuraDialog never closes itself on confirm, so the
    // confirm button pops it with `true`; Keep, the barrier and back all return null, and a
    // side-effect flag set in `onConfirm` would leave the dialog open and let a later dismissal
    // still run the irreversible `destroy()`.
    final confirmed = await AuraDialog.show<bool>(
      context: context,
      title: context.l10n.coreEngineerWorkspaceDeleteTitle,
      confirmLabel: context.l10n.commonDelete,
      cancelLabel: context.l10n.coreEngineerWorkspaceKeep,
      confirmDestructive: true,
      onConfirm: () => Navigator.of(context, rootNavigator: true).pop(true),
      child: Text(context.l10n.coreEngineerWorkspaceDeleteBody(workspace.repo)),
    );
    if (confirmed != true || !context.mounted) return;

    final ok = await ref.read(engineerWorkspacesClientProvider).destroy(workspace.id);
    if (!context.mounted) return;
    AuraSnackbar.show(
      context,
      message: ok
          ? context.l10n.coreEngineerWorkspaceDeleted
          : context.l10n.coreEngineerWorkspaceDeleteFailed,
      kind: ok ? AuraSnackbarKind.success : AuraSnackbarKind.error,
    );
    // Refreshed either way (audit E8): a failed delete is often a workspace already gone (the
    // reaper removed it), and the list must stop showing it.
    ref.invalidate(engineerWorkspacesProvider);
  }

  static bool _isUrgent(EngineerWorkspace workspace, DateTime now) =>
      workspace.timeUntilExpiry(now).inHours < 12;

  static String _expiryLabel(AppLocalizations l10n, EngineerWorkspace workspace, DateTime now) {
    final left = workspace.timeUntilExpiry(now);
    if (left.isNegative) return l10n.coreEngineerWorkspaceExpiryOverdue;
    if (left.inHours < 1) return l10n.coreEngineerWorkspaceExpiryUnderHour;
    if (left.inHours < 24) return l10n.coreEngineerWorkspaceExpiryHours(left.inHours);
    return l10n.coreEngineerWorkspaceExpiryDays(left.inDays);
  }
}

/// Disk use against the quota, when the server can read it. A missing figure shows nothing.
class _DiskLine extends ConsumerWidget {
  const _DiskLine({required this.workspaceId});

  final String workspaceId;

  static String _size(double mb) => mb >= 1024 ? '${(mb / 1024).toStringAsFixed(1)} GB' : '${mb.round()} MB';

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final usage = ref.watch(workspaceDiskUsageProvider(workspaceId)).value;
    if (usage == null) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: AuraSpacing.xs),
      child: Text(
        usage.overQuota
            ? context.l10n.coreEngineerWorkspaceDiskFull
            : context.l10n.coreEngineerWorkspaceDisk(
                _size(usage.usedMb), _size(usage.quotaMb), usage.percent.round().toString()),
        style: Theme.of(context).textTheme.bodySmall?.copyWith(
              color: usage.overQuota ? palette.danger : palette.textSecondary,
            ),
      ),
    );
  }
}

class _StatusChip extends StatelessWidget {
  const _StatusChip({required this.running});

  final bool running;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    // "Running" and "Idle" rather than the server's hot/warm: the distinction that matters to
    // the user is only whether their work is still there, and it always is.
    final color = running ? palette.success : palette.textSecondary;
    return Container(
      padding: const EdgeInsets.symmetric(
        horizontal: AuraSpacing.sm,
        vertical: AuraSpacing.xs,
      ),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(AuraRadius.sm),
      ),
      child: Text(
        running ? context.l10n.coreEngineerWorkspaceRunning : context.l10n.coreEngineerWorkspaceIdle,
        style: Theme.of(context).textTheme.labelSmall?.copyWith(color: color),
      ),
    );
  }
}
