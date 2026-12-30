/// Riverpod wiring for desktop updates (M8.10) -- see `desktop_update.dart`.
library;

import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart' show debugPrint, visibleForTesting;
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/hostd/hostd_control_client.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/update/update_preferences.dart';
import 'package:aura_client/desktop/update/desktop_update.dart';

final desktopUpdaterProvider = Provider<DesktopUpdater>((ref) => DesktopUpdater(channel: kUpdateChannel));

/// When the last check for updates that got an answer finished, for Settings > Updates and for
/// `updateScheduleProvider`. `null` before the first.
class LastUpdateCheck extends Notifier<DateTime?> {
  @override
  DateTime? build() => null;

  void done(DateTime at) => state = at;
}

final lastUpdateCheckProvider = NotifierProvider<LastUpdateCheck, DateTime?>(LastUpdateCheck.new);

/// The clock updates are timed with. Tests override it.
final updateClockProvider = Provider<DateTime Function()>((ref) => DateTime.now);

/// Runs [updater]'s check and notes when it was answered.
Future<AvailableUpdate?> checkForUpdate(Ref ref, DesktopUpdater updater) async {
  final update = await updater.check();
  if (ref.mounted) ref.read(lastUpdateCheckProvider.notifier).done(ref.read(updateClockProvider)());
  return update;
}

/// The update this build should offer, checked at launch and every few hours after
/// (`core/update/update_schedule.dart`). `null` when there is none or updates are off (a source
/// build). A failed check is an error, not `null` (audit D2): reading it as "nothing to offer" left
/// every installed copy on its version with nobody able to tell -- a build without a signing key fails
/// every check. The status bar shows it as "Update check failed" (tap to retry); it never blocks using
/// the IDE.
final desktopUpdateProvider = FutureProvider<AvailableUpdate?>((ref) async {
  final updater = ref.watch(desktopUpdaterProvider);
  if (!updater.enabled) return null;
  try {
    return await checkForUpdate(ref, updater);
  } catch (error) {
    debugPrint('[DesktopUpdate] update check failed: $error');
    rethrow;
  }
}, retry: (_, _) => null);

/// Whether the last check went wrong. A channel with no release on it yet answered: that is said in
/// Settings > Updates, and is no alert on the status bar or in the bell.
bool updateCheckFailed(AsyncValue<AvailableUpdate?> check) =>
    check.hasError && check.error is! NoUpdatePublishedException;

/// Where an available update stands on this machine.
sealed class DesktopUpdateDownload {
  const DesktopUpdateDownload();
}

/// Nothing downloaded (no update, downloads are off, or not started).
class DesktopUpdateIdle extends DesktopUpdateDownload {
  const DesktopUpdateIdle();
}

class DesktopUpdateDownloading extends DesktopUpdateDownload {
  const DesktopUpdateDownloading(this.update, {this.received = 0, this.total});
  final AvailableUpdate update;
  final int received;
  final int? total;
}

/// Downloaded and checked against the signed manifest: ready to install.
class DesktopUpdateReady extends DesktopUpdateDownload {
  const DesktopUpdateReady(this.update, this.file, {this.installOnQuit = false});
  final AvailableUpdate update;
  final File file;

  /// The person chose "When I quit" with automatic updates off: the installer runs as the app
  /// closes, without reopening it.
  final bool installOnQuit;
}

class DesktopUpdateFailed extends DesktopUpdateDownload {
  const DesktopUpdateFailed(this.update, this.error);
  final AvailableUpdate update;
  final Object error;
}

/// Downloads an available update in the background when updates are automatic (Settings › Updates,
/// on by default). Desktop: only Windows installs in place; Linux keeps opening the download. The
/// phone app uses the same notifier with its own providers (`core/update/android_update.dart`).
class DesktopUpdateDownloadNotifier extends Notifier<DesktopUpdateDownload> {
  DesktopUpdateDownloadNotifier({
    Provider<DesktopUpdater>? updater,
    FutureProvider<AvailableUpdate?>? update,
    bool Function()? canInstall,
    Future<bool> Function(Ref ref)? mayDownloadNow,
  })  : _updater = updater ?? desktopUpdaterProvider,
        _update = update ?? desktopUpdateProvider,
        _canInstall = canInstall ?? (() => Platform.isWindows),
        _mayDownloadNow = mayDownloadNow;

  final Provider<DesktopUpdater> _updater;
  final FutureProvider<AvailableUpdate?> _update;
  final bool Function() _canInstall;

  /// Asked before an automatic download, never before one the person started: the phone app waits
  /// for a connection that is not metered. The next check asks again.
  final Future<bool> Function(Ref ref)? _mayDownloadNow;

  @override
  DesktopUpdateDownload build() {
    // Not watched: switching this must not forget a download that is ready.
    ref.listen(updatePreferencesProvider, (_, _) => _downloadIfAutomatic());
    ref.listen<AsyncValue<AvailableUpdate?>>(_update, (_, next) {
      if (!next.isLoading) _downloadIfAutomatic();
    }, fireImmediately: true);
    return const DesktopUpdateIdle();
  }

  void _downloadIfAutomatic() => unawaited(Future.microtask(() async {
        if (!ref.mounted) return;
        final check = ref.read(_update);
        final update = check.value;
        // Withdrawn (the channel was rolled back) after it was downloaded: it must not install later.
        final ready = state;
        if (ready is DesktopUpdateReady && check.hasValue && !check.hasError) {
          if (update == null || update.build < ready.update.build) state = const DesktopUpdateIdle();
        }
        final prefs = ref.read(updatePreferencesProvider);
        if (update == null || !prefs.loaded || !prefs.autoUpdate || !canInstallInApp) return;
        if (state is DesktopUpdateDownloading) return;
        if (_mayDownloadNow != null && !await _mayDownloadNow(ref)) return;
        if (ref.mounted) await download(update);
      }));

  @visibleForTesting
  static bool? canInstallInAppOverride;

  bool get canInstallInApp => canInstallInAppOverride ?? _canInstall();

  /// Downloads [update] unless it is already downloading or ready. Returns the checked file, or
  /// `null` when it failed or another download of it is under way.
  Future<File?> download(AvailableUpdate update) async {
    final current = state;
    if (current is DesktopUpdateReady && current.update.asset.url == update.asset.url) return current.file;
    if (current is DesktopUpdateDownloading && current.update.asset.url == update.asset.url) return null;
    state = DesktopUpdateDownloading(update);
    try {
      final file = await ref.read(_updater).download(
            update,
            onProgress: (received, total) {
              if (state is DesktopUpdateDownloading) {
                state = DesktopUpdateDownloading(update, received: received, total: total);
              }
            },
          );
      state = DesktopUpdateReady(update, file);
      return file;
    } catch (error) {
      debugPrint('[DesktopUpdate] download failed: $error');
      state = DesktopUpdateFailed(update, error);
      return null;
    }
  }

  /// "When I quit": install as the app closes, also with automatic updates off ([installPendingUpdateOnQuit]).
  void installWhenQuitting() {
    final current = state;
    if (current is DesktopUpdateReady) {
      state = DesktopUpdateReady(current.update, current.file, installOnQuit: true);
    }
  }
}

final desktopUpdateDownloadProvider =
    NotifierProvider<DesktopUpdateDownloadNotifier, DesktopUpdateDownload>(() => DesktopUpdateDownloadNotifier());

/// Whether an update may replace the app and its daemon as the window closes. Not while the agent is
/// running commands here, or while this computer is controlled from a phone or the web: the daemon
/// goes on serving those after the window is closed, and nothing would start it again. A daemon that
/// does not answer clearly counts as busy.
final updateMayReplaceDaemonProvider = Provider<Future<bool> Function()>((ref) {
  return () async {
    try {
      final body = await ref.read(hostdControlClientProvider).status().timeout(const Duration(milliseconds: 600));
      // Both are missing from an answer to someone without the daemon's token.
      return body['remote_control'] == false && body['running_commands'] == 0;
    } on HostdControlUnavailable {
      return true; // No daemon is running.
    } catch (_) {
      return false;
    }
  };
});

/// Run by the window's close handler (main.dart, after unsaved buffers are flushed): installs a
/// downloaded update without reopening the app, when updates are automatic or the person chose "When
/// I quit". Never throws, and stays well inside the time closing waits (`kBeforeCloseLimit`): a
/// failure here must not keep the window open, and the update is offered again at the next start.
Future<void> installPendingUpdateOnQuit(ProviderContainer container) async {
  try {
    if (!container.exists(desktopUpdateDownloadProvider)) return;
    final state = container.read(desktopUpdateDownloadProvider);
    if (state is! DesktopUpdateReady) return;
    if (!state.installOnQuit && !container.read(updatePreferencesProvider).autoUpdate) return;
    // Choosing "When I quit" settles it; an automatic update waits for a better moment.
    if (!state.installOnQuit && !await container.read(updateMayReplaceDaemonProvider)()) return;
    await stopDaemonForUpdate(container.read(hostdControlClientProvider));
    await container.read(desktopUpdaterProvider).install(state.file, relaunch: false);
  } catch (error) {
    debugPrint('[DesktopUpdate] install on quit failed: $error');
  }
}

/// Asks the daemon to stop, so that it ends cleanly; the installer stops one that did not.
Future<void> stopDaemonForUpdate(HostdControlClient client) async {
  try {
    await client.shutdown().timeout(const Duration(milliseconds: 600));
  } catch (_) {
    // None is running, or it refused.
  }
}
