/// The update screens: Update required, Settings › Updates and the phone's sheets, in English and
/// Arabic.
library;

import 'dart:io';

import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/update/android_update.dart';
import 'package:aura_client/core/update/presentation/app_update_overlays.dart';
import 'package:aura_client/core/update/presentation/app_updates_card.dart';
import 'package:aura_client/core/update/update_required.dart';
import 'package:aura_client/core/update/update_schedule.dart';
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

final _update = AvailableUpdate(
  version: AppVersion.tryParse('3.0.3')!,
  build: 2001,
  isRollback: false,
  asset: UpdateAsset(url: Uri.parse('https://example.test/aura-android-b2001.apk'), sha256: 'a' * 64, size: 9),
);
final _ready = DesktopUpdateReady(_update, File('/nowhere/aura.apk'));

class _Download extends DesktopUpdateDownloadNotifier {
  _Download(this.initial);
  final DesktopUpdateDownload initial;
  @override
  DesktopUpdateDownload build() => initial;
}

class _Checked extends LastUpdateCheck {
  _Checked(this.at);
  final DateTime at;
  @override
  DateTime? build() => at;
}

class _Auth extends AuthNotifier {
  _Auth(this.signedIn);
  final bool signedIn;
  @override
  Future<UserProfile?> build() async =>
      signedIn ? UserProfile(id: 'u1', displayName: 'Mona', email: 'mona@example.test') : null;
}

class _Installer extends AndroidApkInstaller {
  _Installer([this.answer = const AndroidInstallStatus()]);
  final AndroidInstallStatus answer;
  int openedPermission = 0;
  @override
  Future<AndroidInstallStatus> status() async => answer;
  @override
  Future<void> openPermissionPage() async => openedPermission++;
}

DesktopUpdater _androidUpdater() => DesktopUpdater(
      kind: 'android',
      appVersion: '3.0.2',
      appBuild: 2000,
      feedBase: 'https://example.test/releases/download',
      platformKey: 'android',
    );

Widget _app(Widget child, {Locale locale = const Locale('en'), List<Override> overrides = const []}) => ProviderScope(
      overrides: overrides,
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: SingleChildScrollView(child: child)),
      ),
    );

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
    isAndroidOverride = true;
    DesktopUpdateDownloadNotifier.canInstallInAppOverride = true;
  });
  tearDown(() {
    isAndroidOverride = null;
    DesktopUpdateDownloadNotifier.canInstallInAppOverride = null;
  });

  testWidgets('Update required names both builds and keeps a way out', (tester) async {
    await tester.binding.setSurfaceSize(const Size(400, 860));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(_app(const SizedBox(height: 800, child: UpdateRequiredScreen(minBuild: 1050, currentBuild: 1042))));
    expect(find.text('Update AURA to keep going'), findsOneWidget);
    expect(find.textContaining('build 1042'), findsOneWidget);
    expect(find.textContaining('build 1050 or newer'), findsOneWidget);
    expect(find.byKey(const ValueKey('update-required-primary')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Update required reads right to left in Arabic', (tester) async {
    await tester.binding.setSurfaceSize(const Size(400, 860));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(_app(
      const SizedBox(height: 800, child: UpdateRequiredScreen(minBuild: 1050, currentBuild: 1042)),
      locale: const Locale('ar'),
    ));
    await tester.pumpAndSettle();
    expect(find.text('حدّث AURA عشان تكمل'), findsOneWidget);
    expect(Directionality.of(tester.element(find.byType(UpdateRequiredScreen))), TextDirection.rtl);
    expect(tester.takeException(), isNull);
  });

  testWidgets('a source build says it does not update itself and offers no switch', (tester) async {
    await tester.pumpWidget(_app(const AppUpdatesCard(appBuild: 0, appVersion: '')));
    await tester.pump();
    expect(find.text("This build was made from source, so it doesn't update itself."), findsOneWidget);
    expect(find.byKey(const ValueKey('updates-auto')), findsNothing);
  });

  group('Settings › Updates', () {
    Future<void> card(
      WidgetTester tester,
      Widget child, {
      List<Override> overrides = const [],
      Locale locale = const Locale('en'),
    }) async {
      await tester.binding.setSurfaceSize(const Size(400, 1200));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(_app(child, locale: locale, overrides: overrides));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    }

    const phoneCard = AppUpdatesCard(appBuild: 2000, appVersion: '3.0.2');
    const desktopCard = AppUpdatesCard(desktop: true, appBuild: 2000, appVersion: '3.0.2');
    final now = DateTime(2026, 12, 29, 12);

    List<Override> phone(AndroidInstallStatus status, {AvailableUpdate? update, bool ready = false}) => [
          androidUpdateProvider.overrideWith((ref) async => update),
          androidUpdateDownloadProvider.overrideWith(() => _Download(ready ? _ready : const DesktopUpdateIdle())),
          androidInstallStatusProvider.overrideWith((ref) async => status),
          updateClockProvider.overrideWithValue(() => now),
        ];

    testWidgets('a phone: up to date, when it last looked, and one switch', (tester) async {
      await card(tester, phoneCard, overrides: [
        ...phone(const AndroidInstallStatus(canInstall: true, installsQuietly: true)),
        lastUpdateCheckProvider.overrideWith(() => _Checked(now.subtract(const Duration(minutes: 12)))),
      ]);
      expect(find.text('3.0.2 (2000)'), findsOneWidget);
      expect(find.text('Up to date · checked 12 minutes ago'), findsOneWidget);
      expect(find.text('Downloads on Wi-Fi and installs after you leave AURA.'), findsOneWidget);
      expect(find.byKey(const ValueKey('updates-permission')), findsNothing);

      await tester.tap(find.byKey(const ValueKey('updates-auto')));
      await tester.pumpAndSettle();
      expect((await SharedPreferences.getInstance()).getBool('aura.update.autoDownload'), isFalse);
    });

    testWidgets('in Arabic', (tester) async {
      await card(tester, phoneCard, locale: const Locale('ar'), overrides: [
        ...phone(const AndroidInstallStatus(canInstall: true, installsQuietly: true)),
        lastUpdateCheckProvider.overrideWith(() => _Checked(now.subtract(const Duration(minutes: 5)))),
      ]);
      expect(find.text('محدّث · اتراجع من 5 دقايق'), findsOneWidget);
      expect(find.text('بينزّل على Wi-Fi ويثبّت بعد ما تسيب AURA.'), findsOneWidget);
    });

    testWidgets('a phone says what an update is waiting for', (tester) async {
      await card(tester, phoneCard,
          overrides: phone(const AndroidInstallStatus(canInstall: true, installsQuietly: true, metered: true),
              update: _update));
      expect(find.text("Build 2001 is available. It downloads when you're on Wi-Fi."), findsOneWidget);
    });

    testWidgets('a downloaded update installs after leaving, or waits for the person', (tester) async {
      await card(tester, phoneCard,
          overrides: phone(const AndroidInstallStatus(canInstall: true, installsQuietly: true),
              update: _update, ready: true));
      expect(find.text('3.0.3 is ready. It installs after you leave AURA.'), findsOneWidget);
    });

    testWidgets('without the permission it says so and opens the setting', (tester) async {
      final installer = _Installer();
      await card(tester, phoneCard, overrides: [
        ...phone(const AndroidInstallStatus(installsQuietly: true), update: _update, ready: true),
        androidApkInstallerProvider.overrideWithValue(installer),
      ]);
      expect(find.text('Build 2001 is downloaded and ready to install'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('updates-permission')));
      expect(installer.openedPermission, 1);
    });

    testWidgets('Windows installs on close, unless this computer is controlled from a phone', (tester) async {
      for (final (remote, words) in [
        (false, '3.0.3 is ready. It installs when you close AURA.'),
        (true, 'While this computer can be controlled from your phone, it waits for you to install it here.'),
      ]) {
        await tester.pumpWidget(const SizedBox());
        await card(tester, desktopCard, overrides: [
          desktopUpdateProvider.overrideWith((ref) async => _update),
          desktopUpdateDownloadProvider.overrideWith(() => _Download(_ready)),
          hostdStatusProvider.overrideWith(
              (ref) => Stream.value(HostdStatusSnapshot(reachable: true, remoteControl: remote))),
        ]);
        expect(find.textContaining(words), findsOneWidget);
      }
    });
  });

  group('the phone sheets', () {
    late _Installer installer;

    Future<void> gate(
      WidgetTester tester, {
      required AndroidInstallStatus status,
      DesktopUpdateDownload download = const DesktopUpdateIdle(),
      bool signedIn = true,
      Locale locale = const Locale('en'),
    }) async {
      await tester.binding.setSurfaceSize(const Size(400, 860));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      installer = _Installer(status);
      await tester.pumpWidget(_app(
        const SizedBox(height: 800, child: AppUpdateGate(child: SizedBox.expand())),
        locale: locale,
        overrides: [
          clientUpdatePolicyCheckProvider.overrideWith((ref) async {}),
          updateScheduleProvider.overrideWithValue(null),
          androidUpdaterProvider.overrideWithValue(_androidUpdater()),
          androidApkInstallerProvider.overrideWithValue(installer),
          androidInstallStatusProvider.overrideWith((ref) => installer.status()),
          androidUpdateDownloadProvider.overrideWith(() => _Download(download)),
          authProvider.overrideWith(() => _Auth(signedIn)),
        ],
      ));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    }

    testWidgets('the permission is asked for once, and never again after an answer', (tester) async {
      await gate(tester, status: const AndroidInstallStatus(installsQuietly: true));
      expect(find.text('Let AURA update itself'), findsOneWidget);
      expect(find.textContaining('new versions install when you leave AURA'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('update-permission-open')));
      await tester.pumpAndSettle();
      expect(installer.openedPermission, 1);
      expect(find.text('Let AURA update itself'), findsNothing);

      await tester.pumpWidget(const SizedBox());
      await gate(tester, status: const AndroidInstallStatus(installsQuietly: true));
      expect(find.text('Let AURA update itself'), findsNothing);
    });

    testWidgets('Android 11 and earlier are told each install is confirmed', (tester) async {
      await gate(tester, status: const AndroidInstallStatus());
      expect(find.textContaining('Android asks you to confirm each one'), findsOneWidget);
      await tester.tap(find.text('Not now'));
      await tester.pumpAndSettle();
      expect(installer.openedPermission, 0);
      expect(find.text('Let AURA update itself'), findsNothing);
    });

    testWidgets('in Arabic, right to left', (tester) async {
      await gate(tester, status: const AndroidInstallStatus(installsQuietly: true), locale: const Locale('ar'));
      expect(find.text('خلّي AURA يحدّث نفسه'), findsOneWidget);
      expect(Directionality.of(tester.element(find.text('افتح الإعداد'))), TextDirection.rtl);
    });

    testWidgets('nobody is asked before signing in, or once it is allowed', (tester) async {
      await gate(tester, status: const AndroidInstallStatus(installsQuietly: true), signedIn: false);
      expect(find.text('Let AURA update itself'), findsNothing);
      await tester.pumpWidget(const SizedBox());
      await gate(tester, status: const AndroidInstallStatus(canInstall: true, installsQuietly: true));
      expect(find.text('Let AURA update itself'), findsNothing);
    });

    testWidgets('an update that installs by itself shows no sheet', (tester) async {
      await gate(tester,
          status: const AndroidInstallStatus(canInstall: true, installsQuietly: true), download: _ready);
      expect(find.byKey(const ValueKey('phone-update-install')), findsNothing);
    });

    testWidgets('one that Android would not install quietly is offered', (tester) async {
      await gate(tester,
          status: const AndroidInstallStatus(canInstall: true, installsQuietly: true, confirmBuild: 2001),
          download: _ready);
      expect(find.text('AURA 3.0.3 is ready'), findsOneWidget);
      await tester.tap(find.text('Later'));
      await tester.pumpAndSettle();
      expect(find.text('AURA 3.0.3 is ready'), findsNothing);
    });
  });
}
