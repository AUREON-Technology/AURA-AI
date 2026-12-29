/// The update offer's words and the flow that acts on it (M8.10), shared by the status bar and the
/// title bar's inbox.
library;

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/update/update_preferences.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/features/chat/data/chat_opening.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart' show activeConversationIdProvider;
import 'package:aura_client/l10n/l10n.dart';

/// What [update] offers, in a sentence.
String desktopUpdateNotice(AppLocalizations l10n, AvailableUpdate update) => update.isRollback
    ? l10n.ideStatusRolledBackTooltip(update.version.toString())
    : l10n.ideStatusUpdateAvailableTooltip(update.version.toString());

/// The button that takes [update].
String desktopUpdateAction(AppLocalizations l10n, AvailableUpdate update) => update.isRollback
    ? l10n.ideStatusRollBackTo(update.version.toString())
    : l10n.ideStatusUpdateTo(update.version.toString());

/// What the person chose in the update dialog.
enum _UpdateChoice { later, whenQuitting, now }

/// M8.10: asks before updating. On Windows it installs the checked download (fetching it first if
/// the background download has not finished), and either quits now so the installer can replace the
/// app's files and reopen it, or waits for the person to quit ("When I quit", which does not reopen
/// it and is what happens anyway while updates are automatic). Unsaved buffers are flushed to the
/// hot-exit backup first, so they come back after the update.
/// On Linux there is no in-app installer: this opens the download instead.
Future<void> confirmDesktopUpdate(BuildContext context, WidgetRef ref, AvailableUpdate update) async {
  final updater = ref.read(desktopUpdaterProvider);
  final windows = Platform.isWindows;
  final automatic = ref.read(updatePreferencesProvider).autoUpdate;
  final choice = await showDialog<_UpdateChoice>(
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
        // Closing AURA installs it anyway while updates are automatic, so "Not now" would mislead.
        if (!windows || !automatic)
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(_UpdateChoice.later),
            child: Text(dialogContext.l10n.ideNotNow),
          ),
        if (windows)
          TextButton(
            key: const ValueKey('update-when-quitting'),
            onPressed: () => Navigator.of(dialogContext).pop(_UpdateChoice.whenQuitting),
            child: Text(dialogContext.l10n.ideUpdateWhenQuitting),
          ),
        TextButton(
          onPressed: () => Navigator.of(dialogContext).pop(_UpdateChoice.now),
          child: Text(windows ? dialogContext.l10n.ideUpdateInstallRestart : dialogContext.l10n.ideUpdateDownload),
        ),
      ],
    ),
  );
  if (choice == null || choice == _UpdateChoice.later || !context.mounted) return;

  if (!windows) {
    await launchUrl(update.asset.url, mode: LaunchMode.externalApplication);
    return;
  }

  final opening = ref.read(desktopChatOpeningProvider);
  final downloads = ref.read(desktopUpdateDownloadProvider.notifier);
  final ready = ref.read(desktopUpdateDownloadProvider);
  final alreadyDownloaded = ready is DesktopUpdateReady && ready.update.asset.url == update.asset.url;
  if (!alreadyDownloaded) {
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
  }
  try {
    final installer = alreadyDownloaded ? ready.file : await downloads.download(update);
    if (installer == null) {
      final failed = ref.read(desktopUpdateDownloadProvider);
      throw failed is DesktopUpdateFailed ? failed.error : StateError('the download did not finish');
    }
    if (choice == _UpdateChoice.whenQuitting) {
      downloads.installWhenQuitting();
      if (!context.mounted) return;
      if (!alreadyDownloaded) Navigator.of(context, rootNavigator: true).pop();
      AuraSnackbar.show(context, message: context.l10n.ideUpdateWillInstallOnQuit);
      return;
    }
    await ref.read(editorNotifierProvider.notifier).flushBackups();
    // Restarting to update is not an opening: the app comes back to the chat that is open now.
    await opening.reopenAfterRestart(ref.read(activeConversationIdProvider));
    await stopDaemonForUpdate(ref.read(hostdControlClientProvider));
    await updater.install(installer);
    exit(0);
  } catch (error) {
    await opening.cancelReopen();
    if (!context.mounted) return;
    if (!alreadyDownloaded) Navigator.of(context, rootNavigator: true).pop();
    AuraSnackbar.show(
      context,
      message: error is UpdateIntegrityException
          ? context.l10n.ideUpdateChecksumFailed
          : context.l10n.ideUpdateFailed(error.toString()),
      kind: AuraSnackbarKind.error,
    );
  }
}
