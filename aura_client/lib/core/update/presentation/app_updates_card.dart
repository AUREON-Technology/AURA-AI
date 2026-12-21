/// Settings › Updates (phone settings and the desktop IDE's settings): this build's version, the
/// channel it follows, background downloads and -- on the desktop -- the daemon's build.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/update/android_update.dart';
import 'package:aura_client/core/update/app_build_info.dart';
import 'package:aura_client/core/update/update_preferences.dart';
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/desktop/update/update_flow.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Whether this app has a Settings › Updates card at all: Android and the desktop apps.
bool get showsAppUpdates =>
    !kIsWeb &&
    const {TargetPlatform.android, TargetPlatform.windows, TargetPlatform.linux}.contains(defaultTargetPlatform);

class AppUpdatesCard extends ConsumerWidget {
  const AppUpdatesCard({super.key, this.desktop = false, this.appBuild = kAppBuild, this.appVersion = kAppVersion});

  /// The desktop IDE's card (desktop providers, daemon row); otherwise the phone's.
  final bool desktop;
  final int appBuild;
  final String appVersion;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final prefs = ref.watch(updatePreferencesProvider);
    final check = ref.watch(desktop ? desktopUpdateProvider : androidUpdateProvider);
    final download = ref.watch(desktop ? desktopUpdateDownloadProvider : androidUpdateDownloadProvider);
    final released = appBuild > 0;

    final String status;
    Color statusColor = palette.textSecondary;
    if (!released) {
      status = l10n.updatesSourceBuild;
    } else if (check.isLoading) {
      status = l10n.updatesChecking;
    } else if (check.hasError) {
      status = l10n.updatesCheckFailed('${check.error}');
      statusColor = palette.danger;
    } else if (check.value == null) {
      status = l10n.updatesUpToDate;
      statusColor = palette.success;
    } else if (download is DesktopUpdateReady) {
      status = l10n.updatesReady(check.value!.build);
      statusColor = palette.warning;
    } else {
      status = l10n.updatesAvailable(check.value!.build);
      statusColor = palette.warning;
    }
    final update = check.hasError ? null : check.value;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(l10n.updatesVersionLabel, style: text.labelSmall?.copyWith(color: palette.textSecondary)),
        const SizedBox(height: AuraSpacing.xs),
        Text(
          appVersionLabel(version: appVersion, build: appBuild).isEmpty
              ? '–'
              : appVersionLabel(version: appVersion, build: appBuild),
          style: text.titleMedium,
        ),
        const SizedBox(height: AuraSpacing.xs),
        Text(status, key: const ValueKey('updates-status'), style: text.bodySmall?.copyWith(color: statusColor)),
        if (released) ...[
          const SizedBox(height: AuraSpacing.md),
          Wrap(spacing: AuraSpacing.sm, runSpacing: AuraSpacing.sm, children: [
            AuraButton(
              label: l10n.updatesCheckNow,
              variant: AuraButtonVariant.secondary,
              loading: check.isLoading,
              onPressed: () => ref.invalidate(desktop ? desktopUpdateProvider : androidUpdateProvider),
            ),
            if (update != null)
              AuraButton(
                key: const ValueKey('updates-install'),
                label: desktop ? l10n.ideUpdateInstallRestart : l10n.appUpdateInstall,
                onPressed: () => unawaited(_install(context, ref, update)),
              ),
          ]),
          const SizedBox(height: AuraSpacing.lg),
          Text(l10n.updatesChannelLabel, style: text.titleSmall),
          const SizedBox(height: AuraSpacing.sm),
          SegmentedButton<UpdateChannel>(
            key: const ValueKey('updates-channel'),
            segments: [
              ButtonSegment(value: UpdateChannel.stable, label: Text(l10n.updatesChannelStable)),
              ButtonSegment(value: UpdateChannel.preview, label: Text(l10n.updatesChannelPreview)),
            ],
            selected: {prefs.channel},
            onSelectionChanged: (picked) =>
                unawaited(ref.read(updatePreferencesProvider.notifier).setChannel(picked.first)),
          ),
          const SizedBox(height: AuraSpacing.sm),
          Text(l10n.updatesChannelHelp, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
          const SizedBox(height: AuraSpacing.sm),
          SwitchListTile(
            key: const ValueKey('updates-auto-download'),
            contentPadding: EdgeInsets.zero,
            title: Text(l10n.updatesAutoDownload, style: text.bodyMedium),
            value: prefs.autoDownload,
            onChanged: (value) => unawaited(ref.read(updatePreferencesProvider.notifier).setAutoDownload(value)),
          ),
        ],
        if (desktop) ...[
          const SizedBox(height: AuraSpacing.sm),
          _DaemonVersionRow(appBuild: appBuild),
        ],
        const SizedBox(height: AuraSpacing.md),
        Text(l10n.updatesTrust, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
      ],
    );
  }

  Future<void> _install(BuildContext context, WidgetRef ref, AvailableUpdate update) async {
    if (desktop) return confirmDesktopUpdate(context, ref, update);
    final l10n = context.l10n;
    try {
      await installAndroidUpdate(ref, update);
    } on ApkInstallPermissionException {
      if (context.mounted) AuraSnackbar.show(context, message: l10n.appUpdateNeedsPermission);
    } on UpdateIntegrityException {
      if (context.mounted) {
        AuraSnackbar.show(context, message: l10n.appUpdateChecksumFailed, kind: AuraSnackbarKind.error);
      }
    } catch (error) {
      if (context.mounted) {
        AuraSnackbar.show(context, message: l10n.appUpdateFailed('$error'), kind: AuraSnackbarKind.error);
      }
    }
  }
}

/// The daemon's build next to the app's. The installer replaces both together, so a different
/// build means an old daemon is still running: restarting the one this app started picks up the
/// bundled build.
class _DaemonVersionRow extends ConsumerWidget {
  const _DaemonVersionRow({required this.appBuild});

  final int appBuild;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final status = ref.watch(hostdStatusProvider).value;
    final daemonBuild = status?.build;
    final label = status?.version == null && daemonBuild == null
        ? l10n.updatesDaemonUnknown
        : appVersionLabel(version: status?.version ?? '', build: daemonBuild ?? 0);
    final behind = appBuild > 0 && daemonBuild != null && daemonBuild != appBuild;
    final supervisor = ref.watch(hostdSupervisorProvider);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(l10n.updatesDaemonLabel, style: text.labelSmall?.copyWith(color: palette.textSecondary)),
        const SizedBox(height: AuraSpacing.xs),
        Text(label, key: const ValueKey('updates-daemon-version'), style: text.bodyMedium),
        if (behind) ...[
          const SizedBox(height: AuraSpacing.xs),
          Text(
            l10n.updatesDaemonBehind(daemonBuild, appBuild),
            style: text.bodySmall?.copyWith(color: palette.warning),
          ),
          if (supervisor.isSpawnedHere) ...[
            const SizedBox(height: AuraSpacing.sm),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: AuraButton(
                key: const ValueKey('updates-daemon-restart'),
                label: l10n.updatesDaemonRestart,
                variant: AuraButtonVariant.secondary,
                onPressed: () async {
                  final path = await ref.read(hostdExecutablePathProvider.future);
                  supervisor.stop();
                  if (path != null) await supervisor.start(path);
                },
              ),
            ),
          ],
        ],
      ],
    );
  }
}
