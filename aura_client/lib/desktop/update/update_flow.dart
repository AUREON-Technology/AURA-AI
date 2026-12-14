/// The update offer's words and the flow that acts on it (M8.10), shared by the status bar and the
/// title bar's inbox.
library;

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/l10n/l10n.dart';

/// What [update] offers, in a sentence.
String desktopUpdateNotice(AppLocalizations l10n, AvailableUpdate update) => update.isRollback
    ? l10n.ideStatusRolledBackTooltip(update.version.toString())
    : l10n.ideStatusUpdateAvailableTooltip(update.version.toString());

/// The button that takes [update].
String desktopUpdateAction(AppLocalizations l10n, AvailableUpdate update) => update.isRollback
    ? l10n.ideStatusRollBackTo(update.version.toString())
    : l10n.ideStatusUpdateTo(update.version.toString());

/// M8.10: asks before updating. On Windows it downloads (checksum-verified), starts the installer
/// and quits so the installer can replace the app's files; it relaunches the app when done.
/// Unsaved buffers are flushed to the hot-exit backup first, so they come back after the update.
/// On Linux there is no in-app installer: this opens the download instead.
Future<void> confirmDesktopUpdate(BuildContext context, WidgetRef ref, AvailableUpdate update) async {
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
