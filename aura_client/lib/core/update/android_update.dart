/// The phone app's updates from GitHub Releases (release train, docs/guides/app-updates.md).
///
/// The same signed-manifest code as the desktop (`desktop/update/desktop_update.dart`), reading
/// `<feed>/channel-<channel>/android-update.json`: the manifest is checked against the pinned
/// Ed25519 key before it is read, the APK is hashed as it downloads and refused unless it matches,
/// and only then is it handed to Android's own installer, which asks the person to confirm. Android
/// also refuses any APK not signed with the same key as the installed app.
///
/// Only Android installs this way, and only a release-train build (a source build has no build
/// number or feed). Google Play forbids apps that update themselves, so this goes when AURA moves
/// to Play (see the guide).
library;

import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/update/update_preferences.dart';
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';

/// What Android answered when asked to install.
enum ApkInstallResult {
  /// The system's install prompt is open; the person confirms there.
  started,

  /// AURA may not install apps yet: the system settings page to allow it was opened instead.
  needsPermission,
}

class ApkInstallPermissionException implements Exception {
  const ApkInstallPermissionException();
  @override
  String toString() => 'ApkInstallPermissionException: allow AURA to install apps, then try again';
}

/// The bridge to `MainActivity.kt`'s `aura/app_update` channel.
class AndroidApkInstaller {
  AndroidApkInstaller({MethodChannel? channel}) : _channel = channel ?? const MethodChannel('aura/app_update');

  final MethodChannel _channel;

  Future<ApkInstallResult> install(File apk) async {
    final answer = await _channel.invokeMethod<String>('installApk', {'path': apk.path});
    return answer == 'needs_permission' ? ApkInstallResult.needsPermission : ApkInstallResult.started;
  }
}

final androidApkInstallerProvider = Provider<AndroidApkInstaller>((ref) => AndroidApkInstaller());

@visibleForTesting
bool? isAndroidOverride;

bool get _isAndroid => isAndroidOverride ?? (!kIsWeb && Platform.isAndroid);

/// The phone app's updater for the channel the person follows.
final androidUpdaterProvider = Provider<DesktopUpdater>((ref) {
  final channel = ref.watch(updatePreferencesProvider.select((p) => p.channel));
  final installer = ref.watch(androidApkInstallerProvider);
  return DesktopUpdater(
    kind: 'android',
    channel: channel.name,
    platformKey: _isAndroid ? 'android' : '',
    apkInstaller: (apk) async {
      if (await installer.install(apk) == ApkInstallResult.needsPermission) {
        throw const ApkInstallPermissionException();
      }
    },
  );
});

/// The update the phone app should offer. `null` off Android, in a source build, or when there is
/// nothing newer. A failed check is an error (shown in Settings › Updates), never "up to date".
final androidUpdateProvider = FutureProvider<AvailableUpdate?>((ref) async {
  if (!_isAndroid) return null;
  final updater = ref.watch(androidUpdaterProvider);
  if (!updater.enabled) return null;
  try {
    return await updater.check();
  } catch (error) {
    debugPrint('[AndroidUpdate] update check failed: $error');
    rethrow;
  }
}, retry: (_, _) => null);

/// Background download of the phone update, like the desktop's.
final androidUpdateDownloadProvider = NotifierProvider<DesktopUpdateDownloadNotifier, DesktopUpdateDownload>(
  () => DesktopUpdateDownloadNotifier(
    updater: androidUpdaterProvider,
    update: androidUpdateProvider,
    canInstall: () => _isAndroid,
  ),
);

/// Installs [update]: uses the background download when it is ready, otherwise downloads it now.
/// Throws [ApkInstallPermissionException] when Android first needs the person to allow AURA to
/// install apps (the settings page is open by then), [UpdateIntegrityException] on a checksum
/// mismatch, and the download's own error otherwise.
Future<void> installAndroidUpdate(WidgetRef ref, AvailableUpdate update) async {
  final downloads = ref.read(androidUpdateDownloadProvider.notifier);
  final ready = ref.read(androidUpdateDownloadProvider);
  final file = ready is DesktopUpdateReady && ready.update.asset.url == update.asset.url
      ? ready.file
      : await downloads.download(update);
  if (file == null) {
    final failed = ref.read(androidUpdateDownloadProvider);
    throw failed is DesktopUpdateFailed ? failed.error : StateError('the download did not finish');
  }
  await ref.read(androidUpdaterProvider).install(file);
}
