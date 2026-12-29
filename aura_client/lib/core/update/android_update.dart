/// The phone app's updates from GitHub Releases (release train, docs/guides/app-updates.md).
///
/// The same signed-manifest code as the desktop (`desktop/update/desktop_update.dart`), reading
/// `<feed>/channel-stable/android-update.json`: the manifest is checked against the pinned
/// Ed25519 key before it is read, the APK is hashed as it downloads and refused unless it matches,
/// and only then is it installed. Android also refuses any APK not signed with the same key as the
/// installed app.
///
/// Two ways to install. Android 12 and later let an app update itself with no question, once the
/// person has allowed AURA to install apps: `android_background_install.dart` does that after they
/// have left AURA. Otherwise Android's own installer opens and asks them to confirm.
///
/// Only Android installs this way, and only a released build (a source build has no build number or
/// feed). Google Play forbids apps that update themselves, so this goes when AURA moves to Play (see
/// the guide).
library;

import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:path_provider/path_provider.dart';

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

/// What this phone allows, as `AppUpdatePlugin.kt` reports it.
class AndroidInstallStatus {
  const AndroidInstallStatus({
    this.canInstall = false,
    this.installsQuietly = false,
    this.metered = false,
    this.confirmBuild = 0,
  });

  factory AndroidInstallStatus.fromMap(Map<Object?, Object?> map) => AndroidInstallStatus(
        canInstall: map['can_install'] == true,
        installsQuietly: map['installs_quietly'] == true,
        metered: map['metered'] == true,
        confirmBuild: map['confirm_build'] is int ? map['confirm_build']! as int : 0,
      );

  /// The person has allowed AURA to install apps ("Allow from this source").
  final bool canInstall;

  /// Android 12 or later: an app may update itself without asking.
  final bool installsQuietly;

  /// The connection is mobile data or a metered Wi-Fi.
  final bool metered;

  /// The build Android would not install quietly (it wants the person, or refused): that one is
  /// offered with the install sheet instead. 0 when there is none.
  final int confirmBuild;

  /// Whether [build] can install by itself after the person leaves AURA.
  bool quietFor(int build) => canInstall && installsQuietly && confirmBuild != build;
}

/// The bridge to `AppUpdatePlugin.kt`'s `aura/app_update` channel.
class AndroidApkInstaller {
  AndroidApkInstaller({MethodChannel? channel}) : _channel = channel ?? const MethodChannel('aura/app_update');

  final MethodChannel _channel;

  Future<ApkInstallResult> install(File apk) async {
    final answer = await _channel.invokeMethod<String>('installApk', {'path': apk.path});
    return answer == 'needs_permission' ? ApkInstallResult.needsPermission : ApkInstallResult.started;
  }

  Future<AndroidInstallStatus> status() async =>
      AndroidInstallStatus.fromMap(await _channel.invokeMapMethod<Object?, Object?>('status') ?? const {});

  /// Opens the page where the person allows AURA to install apps.
  Future<void> openPermissionPage() => _channel.invokeMethod<void>('openPermissionPage');

  /// Asks Android to install [apk] by itself after [delay], unless the person comes back first. The
  /// file is checked against [sha256] once more before it is installed.
  Future<void> installAfter(Duration delay, File apk, {required String sha256, required int build}) =>
      _channel.invokeMethod<void>('installAfter', {
        'path': apk.path,
        'sha256': sha256,
        'build': build,
        'delay_ms': delay.inMilliseconds,
      });

  Future<void> cancelInstall() => _channel.invokeMethod<void>('cancelInstall');
}

final androidApkInstallerProvider = Provider<AndroidApkInstaller>((ref) => AndroidApkInstaller());

@visibleForTesting
bool? isAndroidOverride;

bool get _isAndroid => isAndroidOverride ?? (!kIsWeb && Platform.isAndroid);

/// What this phone allows now. Read again after the person comes back to AURA, as that is how they
/// return from Android's settings.
final androidInstallStatusProvider = FutureProvider<AndroidInstallStatus>((ref) async {
  if (!_isAndroid) return const AndroidInstallStatus();
  return ref.watch(androidApkInstallerProvider).status();
}, retry: (_, _) => null);

final androidUpdaterProvider = Provider<DesktopUpdater>((ref) {
  final installer = ref.watch(androidApkInstallerProvider);
  return DesktopUpdater(
    kind: 'android',
    channel: kUpdateChannel,
    // The app's cache folder, the only one AppUpdatePlugin.kt installs from. (`Directory.systemTemp`
    // is another folder on Android, its code cache.)
    downloadDir: getTemporaryDirectory,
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
    return await checkForUpdate(ref, updater);
  } catch (error) {
    debugPrint('[AndroidUpdate] update check failed: $error');
    rethrow;
  }
}, retry: (_, _) => null);

/// Background download of the phone update, like the desktop's, but not over mobile data.
final androidUpdateDownloadProvider = NotifierProvider<DesktopUpdateDownloadNotifier, DesktopUpdateDownload>(
  () => DesktopUpdateDownloadNotifier(
    updater: androidUpdaterProvider,
    update: androidUpdateProvider,
    canInstall: () => _isAndroid,
    mayDownloadNow: (ref) async {
      try {
        return !(await ref.read(androidApkInstallerProvider).status()).metered;
      } catch (_) {
        return false;
      }
    },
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
