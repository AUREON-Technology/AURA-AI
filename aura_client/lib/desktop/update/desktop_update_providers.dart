/// Riverpod wiring for desktop updates (M8.10, release train) -- see `desktop_update.dart`.
library;

import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart' show debugPrint, visibleForTesting;
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/update/update_preferences.dart';
import 'package:aura_client/desktop/update/desktop_update.dart';

/// The updater for the channel the person follows. Changing the channel rebuilds it, and with it
/// the check below.
final desktopUpdaterProvider = Provider<DesktopUpdater>((ref) {
  final channel = ref.watch(updatePreferencesProvider.select((p) => p.channel));
  return DesktopUpdater(channel: channel.name);
});

/// The update this build should offer, checked once per launch (and again when the channel
/// changes). `null` when there is none or updates are off (a source build). A failed check is an
/// error, not `null` (audit D2): reading it as "nothing to offer" left every installed copy on its
/// version with nobody able to tell -- a build without a signing key fails every check. The status
/// bar shows it as "Update check failed" (tap to retry); it never blocks using the IDE.
final desktopUpdateProvider = FutureProvider<AvailableUpdate?>((ref) async {
  final updater = ref.watch(desktopUpdaterProvider);
  if (!updater.enabled) return null;
  try {
    return await updater.check();
  } catch (error) {
    debugPrint('[DesktopUpdate] update check failed: $error');
    rethrow;
  }
}, retry: (_, _) => null);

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

  /// The person chose "When I quit": the installer runs as the app closes, without reopening it.
  final bool installOnQuit;
}

class DesktopUpdateFailed extends DesktopUpdateDownload {
  const DesktopUpdateFailed(this.update, this.error);
  final AvailableUpdate update;
  final Object error;
}

/// Downloads an available update in the background when the person allows it (Settings ›
/// Updates, on by default), so installing starts at once. Desktop: only Windows installs in place;
/// Linux keeps opening the download. The phone app uses the same notifier with its own providers
/// (`core/update/android_update.dart`).
class DesktopUpdateDownloadNotifier extends Notifier<DesktopUpdateDownload> {
  DesktopUpdateDownloadNotifier({
    Provider<DesktopUpdater>? updater,
    FutureProvider<AvailableUpdate?>? update,
    bool Function()? canInstall,
  })  : _updater = updater ?? desktopUpdaterProvider,
        _update = update ?? desktopUpdateProvider,
        _canInstall = canInstall ?? (() => Platform.isWindows);

  final Provider<DesktopUpdater> _updater;
  final FutureProvider<AvailableUpdate?> _update;
  final bool Function() _canInstall;

  @override
  DesktopUpdateDownload build() {
    final auto = ref.watch(updatePreferencesProvider.select((p) => p.autoDownload));
    ref.listen<AsyncValue<AvailableUpdate?>>(_update, (_, next) {
      final update = next.value;
      if (update != null && auto && canInstallInApp) unawaited(Future.microtask(() => download(update)));
    }, fireImmediately: true);
    return const DesktopUpdateIdle();
  }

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

  /// "When I quit": install as the app closes ([installPendingUpdateOnQuit]).
  void installWhenQuitting() {
    final current = state;
    if (current is DesktopUpdateReady) {
      state = DesktopUpdateReady(current.update, current.file, installOnQuit: true);
    }
  }
}

final desktopUpdateDownloadProvider =
    NotifierProvider<DesktopUpdateDownloadNotifier, DesktopUpdateDownload>(() => DesktopUpdateDownloadNotifier());

/// Run by the window's close handler (main.dart, after unsaved buffers are flushed): starts a
/// downloaded installer the person deferred to quitting, without reopening the app afterwards.
/// Never throws: a failure here must not keep the window open.
Future<void> installPendingUpdateOnQuit(ProviderContainer container) async {
  try {
    final state = container.read(desktopUpdateDownloadProvider);
    if (state is! DesktopUpdateReady || !state.installOnQuit) return;
    await container.read(desktopUpdaterProvider).install(state.file, relaunch: false);
  } catch (error) {
    debugPrint('[DesktopUpdate] install on quit failed: $error');
  }
}
