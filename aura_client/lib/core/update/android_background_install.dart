/// Android 12 and later: installs a downloaded update by itself once the person has left AURA
/// (docs/guides/app-updates.md, "Android").
///
/// Installing replaces the running app, so it closes whatever is open. That is why it waits until AURA
/// has been out of sight for [kInstallAfterAway], is called off the moment the person comes back, and is
/// never set up while something is unfinished: a reply being written, a voice call, unsent text or
/// pictures, a file being read, an action waiting for approval. The wait itself is Android's
/// (`UpdateInstallJob.kt`), because a phone freezes an app soon after it is left.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/update/android_update.dart';
import 'package:aura_client/core/update/update_preferences.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/features/chat/presentation/chat_return.dart';

/// Long enough that a trip to another app (a photo, a sign-in page, a copied code) never loses its
/// place. After 5 minutes a phone opens on a new chat anyway (`kNewChatAfterAway`).
const kInstallAfterAway = Duration(minutes: 15);

/// Whether closing AURA now would lose something. A provider so that tests can answer for it.
final updateWouldInterruptProvider = Provider<bool Function()>((ref) => () => ref.read(chatReturnProvider).unfinished);

class AndroidBackgroundInstall {
  AndroidBackgroundInstall(this._ref);

  final Ref _ref;
  bool _set = false;

  /// The app went out of sight.
  Future<void> left() async {
    final download = _ref.read(androidUpdateDownloadProvider);
    if (download is! DesktopUpdateReady || !_ref.read(updatePreferencesProvider).autoUpdate) return;
    if (_ref.read(updateWouldInterruptProvider)()) return;
    final installer = _ref.read(androidApkInstallerProvider);
    try {
      _set = true;
      if (!(await installer.status()).quietFor(download.update.build) || !_set) return;
      await installer.installAfter(
        kInstallAfterAway,
        download.file,
        sha256: download.update.asset.sha256,
        build: download.update.build,
      );
      // Back already, while that was on its way.
      if (!_set) await installer.cancelInstall();
    } catch (error) {
      debugPrint('[AndroidUpdate] could not set up the background install: $error');
    }
  }

  /// The person is back: nothing installs under them.
  Future<void> returned() async {
    final wasSet = _set;
    _set = false;
    try {
      if (wasSet) await _ref.read(androidApkInstallerProvider).cancelInstall();
    } catch (error) {
      debugPrint('[AndroidUpdate] could not call off the background install: $error');
    }
    if (_ref.mounted) _ref.invalidate(androidInstallStatusProvider);
  }
}

final androidBackgroundInstallProvider = Provider<AndroidBackgroundInstall>(AndroidBackgroundInstall.new);

/// Watched by `AppUpdateGate` for the life of the app.
final androidBackgroundInstallDriverProvider = Provider<void>((ref) {
  if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) return;
  if (!ref.watch(androidUpdaterProvider).enabled) return;
  final install = ref.read(androidBackgroundInstallProvider);
  // Hidden, not inactive: the notification shade or a permission dialog over AURA is not leaving.
  final listener = AppLifecycleListener(
    onHide: () => unawaited(install.left()),
    onShow: () => unawaited(install.returned()),
  );
  ref.onDispose(listener.dispose);
});
