/// Updates that install by themselves (docs/guides/app-updates.md): when the app looks for one, when
/// it downloads, and when it may install without the person.
library;

import 'dart:io';

import 'package:aura_client/core/hostd/hostd_control_client.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/update/android_background_install.dart';
import 'package:aura_client/core/update/android_update.dart';
import 'package:aura_client/core/update/update_preferences.dart';
import 'package:aura_client/core/update/update_schedule.dart';
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

AvailableUpdate _update(int build) => AvailableUpdate(
      version: AppVersion.tryParse('3.0.${build - 1998}')!,
      build: build,
      isRollback: false,
      asset: UpdateAsset(url: Uri.parse('https://example.test/build-$build/aura'), sha256: '$build' * 16, size: 9),
    );

/// Offers [offer] and "downloads" it without a network or a disk.
class _Updater extends DesktopUpdater {
  _Updater({super.kind = 'android'})
      : super(
          appVersion: '3.0.2',
          appBuild: 2000,
          feedBase: 'https://example.test/releases/download',
          platformKey: kind == 'android' ? 'android' : 'windows-x64',
        );

  AvailableUpdate? offer = _update(2001);
  Object? checkError;
  int checks = 0;
  final downloaded = <int>[];
  final installed = <(String, bool)>[];

  @override
  Future<AvailableUpdate?> check() async {
    checks++;
    if (checkError != null) throw checkError!;
    return offer;
  }

  @override
  Future<File> download(AvailableUpdate update, {void Function(int, int?)? onProgress}) async {
    downloaded.add(update.build);
    return File('/cache/aura-updates/${update.build}');
  }

  @override
  Future<void> install(File installer, {bool relaunch = true}) async => installed.add((installer.path, relaunch));
}

class _Installer extends AndroidApkInstaller {
  AndroidInstallStatus answer = const AndroidInstallStatus(canInstall: true, installsQuietly: true);
  final calls = <String>[];

  @override
  Future<AndroidInstallStatus> status() async => answer;

  @override
  Future<void> installAfter(Duration delay, File apk, {required String sha256, required int build}) async {
    if (sha256 != '$build' * 16) throw StateError('wrong checksum');
    calls.add('install $build after ${delay.inMinutes} min');
  }

  @override
  Future<void> cancelInstall() async => calls.add('cancel');
}

class _Hostd implements HostdControlClient {
  _Hostd(this.answer);
  final Object answer;
  int shutdowns = 0;

  @override
  Future<Map<String, dynamic>> status() async =>
      answer is Map<String, dynamic> ? answer as Map<String, dynamic> : throw answer;

  @override
  Future<void> shutdown() async => shutdowns++;

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('on a phone', () {
    late _Updater updater;
    late _Installer installer;
    late bool busy;

    setUp(() {
      debugDefaultTargetPlatformOverride = TargetPlatform.android;
      isAndroidOverride = true;
      updater = _Updater();
      installer = _Installer();
      busy = false;
    });
    tearDown(() {
      debugDefaultTargetPlatformOverride = null;
      isAndroidOverride = null;
    });

    ProviderContainer start() {
      final container = ProviderContainer(overrides: [
        androidUpdaterProvider.overrideWithValue(updater),
        androidApkInstallerProvider.overrideWithValue(installer),
        updateWouldInterruptProvider.overrideWithValue(() => busy),
      ]);
      addTearDown(container.dispose);
      container.listen(androidUpdateDownloadProvider, (_, _) {});
      return container;
    }

    test('downloads by itself on Wi-Fi', () async {
      final container = start();
      await pumpEventQueue();
      expect(updater.downloaded, [2001]);
      expect(container.read(androidUpdateDownloadProvider), isA<DesktopUpdateReady>());
    });

    test('waits on mobile data, and tries again at the next check', () async {
      installer.answer = const AndroidInstallStatus(canInstall: true, installsQuietly: true, metered: true);
      final container = start();
      await pumpEventQueue();
      expect(updater.downloaded, isEmpty);
      installer.answer = const AndroidInstallStatus(canInstall: true, installsQuietly: true);
      container.invalidate(androidUpdateProvider);
      await pumpEventQueue();
      expect(updater.downloaded, [2001]);
    });

    test('"Install update" downloads on any connection', () async {
      installer.answer = const AndroidInstallStatus(metered: true);
      final container = start();
      await container.read(androidUpdateDownloadProvider.notifier).download(_update(2001));
      expect(updater.downloaded, [2001]);
    });

    test('does nothing by itself when the switch is off', () async {
      SharedPreferences.setMockInitialValues({'aura.update.autoDownload': false});
      start();
      await pumpEventQueue();
      expect(updater.checks, 1);
      expect(updater.downloaded, isEmpty);
    });

    test('installs after the person has left, and not once they are back', () async {
      final container = start();
      await pumpEventQueue();
      final install = container.read(androidBackgroundInstallProvider);
      await install.left();
      expect(installer.calls, ['install 2001 after 15 min']);
      await install.returned();
      expect(installer.calls.last, 'cancel');
    });

    test('coming straight back calls it off, however the two calls overlap', () async {
      final container = start();
      await pumpEventQueue();
      final install = container.read(androidBackgroundInstallProvider);
      final leaving = install.left();
      await install.returned();
      await leaving;
      expect(installer.calls.where((c) => c.startsWith('install')), isEmpty);
    });

    test('never while something is unfinished', () async {
      final container = start();
      await pumpEventQueue();
      busy = true;
      await container.read(androidBackgroundInstallProvider).left();
      expect(installer.calls, isEmpty);
    });

    test('never without the permission, on Android 11, with the switch off, or after Android refused', () async {
      final container = start();
      await pumpEventQueue();
      final install = container.read(androidBackgroundInstallProvider);
      for (final answer in const [
        AndroidInstallStatus(installsQuietly: true),
        AndroidInstallStatus(canInstall: true),
        AndroidInstallStatus(canInstall: true, installsQuietly: true, confirmBuild: 2001),
      ]) {
        installer.answer = answer;
        await install.left();
      }
      installer.answer = const AndroidInstallStatus(canInstall: true, installsQuietly: true);
      await container.read(updatePreferencesProvider.notifier).setAutoUpdate(false);
      await install.left();
      expect(installer.calls.where((c) => c.startsWith('install')), isEmpty);
    });

    testWidgets('leaving the app sets it up, and opening it again calls it off', (tester) async {
      final container = start();
      container.listen(androidBackgroundInstallDriverProvider, (_, _) {});
      await tester.pumpAndSettle();
      for (final state in [AppLifecycleState.inactive, AppLifecycleState.hidden, AppLifecycleState.paused]) {
        tester.binding.handleAppLifecycleStateChanged(state);
      }
      await tester.pumpAndSettle();
      expect(installer.calls, ['install 2001 after 15 min']);
      for (final state in [AppLifecycleState.hidden, AppLifecycleState.inactive, AppLifecycleState.resumed]) {
        tester.binding.handleAppLifecycleStateChanged(state);
      }
      await tester.pumpAndSettle();
      expect(installer.calls.last, 'cancel');
      debugDefaultTargetPlatformOverride = null;
    });

    testWidgets('looks again every four hours, and sooner after a failed check', (tester) async {
      var now = DateTime(2026, 12, 29, 9);
      updater.offer = null;
      final container = ProviderContainer(overrides: [
        androidUpdaterProvider.overrideWithValue(updater),
        androidApkInstallerProvider.overrideWithValue(installer),
        updateClockProvider.overrideWithValue(() => now),
      ]);
      container.listen(updateScheduleProvider, (_, _) {});
      Future<void> pass(Duration time) async {
        for (var gone = Duration.zero; gone < time; gone += kUpdateCheckTick) {
          now = now.add(kUpdateCheckTick);
          await tester.pump(kUpdateCheckTick);
        }
        await tester.pump();
      }

      await tester.pump();
      expect(updater.checks, 1);
      expect(container.read(lastUpdateCheckProvider), now);
      await pass(const Duration(hours: 3, minutes: 30));
      expect(updater.checks, 1);
      updater.checkError = const SocketException('offline');
      await pass(kUpdateCheckTick);
      expect(updater.checks, 2);
      updater.checkError = null;
      await pass(kUpdateCheckTick);
      expect(updater.checks, 3);
      container.dispose();
      debugDefaultTargetPlatformOverride = null;
    });
  });

  group('on Windows, as AURA closes', () {
    const idle = {'remote_control': false, 'running_commands': 0};
    late _Updater updater;

    setUp(() {
      updater = _Updater(kind: 'desktop');
      DesktopUpdateDownloadNotifier.canInstallInAppOverride = true;
    });
    tearDown(() => DesktopUpdateDownloadNotifier.canInstallInAppOverride = null);

    Future<(ProviderContainer, _Hostd)> running(Object hostd) async {
      final client = _Hostd(hostd);
      final container = ProviderContainer(overrides: [
        desktopUpdaterProvider.overrideWithValue(updater),
        hostdControlClientProvider.overrideWithValue(client),
      ]);
      addTearDown(container.dispose);
      container.listen(desktopUpdateDownloadProvider, (_, _) {});
      await pumpEventQueue();
      expect(updater.downloaded, [2001]);
      return (container, client);
    }

    test('it installs without reopening, after the local service has stopped', () async {
      final (container, hostd) = await running(Map<String, dynamic>.of(idle));
      await installPendingUpdateOnQuit(container);
      expect(updater.installed, [('/cache/aura-updates/2001', false)]);
      expect(hostd.shutdowns, 1);
    });

    test('and when no local service is running', () async {
      final (container, _) = await running(HostdControlUnavailable('not running'));
      await installPendingUpdateOnQuit(container);
      expect(updater.installed, hasLength(1));
    });

    test('not while the computer is controlled from elsewhere, a command runs, or that is unclear', () async {
      for (final busy in <Object>[
        {...idle, 'remote_control': true},
        {...idle, 'running_commands': 1},
        <String, dynamic>{'remote_control': false},
        const HttpException('odd'),
      ]) {
        updater = _Updater(kind: 'desktop');
        final (container, hostd) = await running(busy is Map ? Map<String, dynamic>.of(busy.cast()) : busy);
        await installPendingUpdateOnQuit(container);
        expect(updater.installed, isEmpty, reason: '$busy');
        expect(hostd.shutdowns, 0);
      }
    });

    test('"When I quit" installs it anyway: the person chose it', () async {
      final (container, _) = await running({...idle, 'remote_control': true});
      container.read(desktopUpdateDownloadProvider.notifier).installWhenQuitting();
      await installPendingUpdateOnQuit(container);
      expect(updater.installed, hasLength(1));
    });

    test('with the switch off, only what the person chose', () async {
      final (container, _) = await running(Map<String, dynamic>.of(idle));
      await container.read(updatePreferencesProvider.notifier).setAutoUpdate(false);
      await installPendingUpdateOnQuit(container);
      expect(updater.installed, isEmpty);
      container.read(desktopUpdateDownloadProvider.notifier).installWhenQuitting();
      await installPendingUpdateOnQuit(container);
      expect(updater.installed, hasLength(1));
    });

    test('an update that was withdrawn after it was downloaded is not installed', () async {
      final (container, _) = await running(Map<String, dynamic>.of(idle));
      updater.offer = null;
      container.invalidate(desktopUpdateProvider);
      await pumpEventQueue();
      expect(container.read(desktopUpdateDownloadProvider), isA<DesktopUpdateIdle>());
      await installPendingUpdateOnQuit(container);
      expect(updater.installed, isEmpty);
    });

    test('a newer one replaces it', () async {
      final (container, _) = await running(Map<String, dynamic>.of(idle));
      updater.offer = _update(2002);
      container.invalidate(desktopUpdateProvider);
      await pumpEventQueue();
      await installPendingUpdateOnQuit(container);
      expect(updater.installed.single.$1, endsWith('2002'));
    });
  });
}
