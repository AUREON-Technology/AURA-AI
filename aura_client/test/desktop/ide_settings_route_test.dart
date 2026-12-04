/// The Desktop IDE must have a way to Settings (and so to sign-out), and the desktop "You"
/// screen must offer only what the desktop build routes.
///
/// Both were broken: nothing under `lib/desktop/` navigated to `/you`, and most of You's rows
/// (and the "Ask Copilot" button) pointed at screens that `resolveAppRedirect` sends straight
/// back to the IDE.
///
/// These drive the app's real router, so a row that points outside the desktop screens shows up
/// as what a user would see: a tap that dumps them back on the IDE.
library;

import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client_io.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/routing/router.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/shell/desktop_shell.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/auth/presentation/profile_page.dart';
import 'package:aura_client/features/engineering/presentation/host_daemon_page.dart';
import 'package:aura_client/features/engineering/presentation/host_file_browser_page.dart';
import 'package:aura_client/features/onboarding/presentation/onboarding_gate.dart';
import 'package:aura_client/features/settings/presentation/settings_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

const _settingsTooltip = 'Settings and sign out';
const _paletteTitle = 'Open Settings';

class _SignedIn extends AuthNotifier {
  @override
  Future<UserProfile?> build() async => UserProfile(id: 'u1', email: 'a@example.com', displayName: 'A');

  @override
  Future<String?> getIdToken() async => null;
}

/// Profile asks who is signed in and how; the real one needs an initialised Firebase app.
class _Identity extends Fake implements IdentityService {
  @override
  IdentityUser? get current => null;

  @override
  List<String> linkedProviders() => const ['password'];
}

class _Onboarded extends OnboardingGate {
  @override
  bool? build() => true;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late IdeEventBus bus;
  final l10n = lookupAppLocalizations(const Locale('en'));

  /// Rows of You whose screens the desktop build does not route.
  List<String> mobileOnlyRows() => [
        l10n.devicesTitle,
        l10n.knowledgeTitle,
        l10n.memoryTitle,
        l10n.settingsAutomationsTitle,
        l10n.customAgentsTitle,
        l10n.feedbackTitle,
        l10n.settingsGithubTitle,
        l10n.engineStatusTitle,
        l10n.settingsUsageTitle,
      ];

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    bus = IdeEventBus();
  });

  tearDown(() async {
    await bus.close();
    await db.close();
  });

  /// Several short frames instead of `pumpAndSettle`: some of these pages show a spinner while
  /// a request that a test host cannot answer is in flight.
  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 10; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
  }

  String location(GoRouter router) => router.routerDelegate.currentConfiguration.last.matchedLocation;

  /// Runs [body] against the real app router, signed in, on [platform].
  Future<void> withApp(
    WidgetTester tester,
    TargetPlatform platform,
    Future<void> Function(GoRouter router) body, {
    Size size = const Size(1400, 900),
  }) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    debugDefaultTargetPlatformOverride = platform;
    try {
      final container = ProviderContainer(
        overrides: [
          authProvider.overrideWith(_SignedIn.new),
          identityServiceProvider.overrideWithValue(_Identity()),
          onboardingGateProvider.overrideWith(_Onboarded.new),
          databaseProvider.overrideWithValue(db),
          ideEventBusProvider.overrideWithValue(bus),
          parkedOutboxCountProvider.overrideWith((ref) => Stream.value(0)),
          hostdStatusProvider.overrideWith((ref) => Stream.value(HostdStatusSnapshot(reachable: false))),
          pendingApprovalsProvider.overrideWith((ref) => Stream.value(const [])),
          hostdControlClientProvider.overrideWithValue(
            HostdControlClient(discoverEndpoint: () async => null) as dynamic,
          ),
          workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
          layoutNotifierProvider.overrideWith((ref) => LayoutNotifier(db, bus)),
        ],
      );
      await container.read(authProvider.future);
      final router = container.read(routerProvider);
      await tester.pumpWidget(
        UncontrolledProviderScope(
          container: container,
          child: MaterialApp.router(
            theme: AuraThemeV2.dark,
            locale: const Locale('en'),
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            routerConfig: router,
          ),
        ),
      );
      await settle(tester);

      await body(router);

      // Unmount inside the test so Drift's stream-close timers fire before the binding checks.
      await tester.pumpWidget(const SizedBox.shrink());
      container.dispose();
      await tester.pump(const Duration(seconds: 1));
    } finally {
      debugDefaultTargetPlatformOverride = null;
    }
  }

  for (final platform in [TargetPlatform.windows, TargetPlatform.linux]) {
    testWidgets('the IDE activity bar opens Settings, and the rail returns to the same IDE — ${platform.name}',
        (tester) async {
      await withApp(tester, platform, (router) async {
        expect(location(router), '/ide');
        final shell = tester.state(find.byType(DesktopShell));

        await tester.tap(find.byTooltip(_settingsTooltip));
        await settle(tester);
        expect(location(router), '/you');
        expect(find.byType(SettingsPage), findsOneWidget);

        await tester.tap(find.text(l10n.settingsDesktopIdeTitle));
        await settle(tester);
        expect(location(router), '/ide');
        // The IDE was kept mounted, not rebuilt from scratch.
        expect(tester.state(find.byType(DesktopShell)), same(shell));
      });
    });
  }

  testWidgets('the IDE command palette has a Settings command that opens /you', (tester) async {
    await withApp(tester, TargetPlatform.windows, (router) async {
      bus.publish(const ShowCommandPaletteRequested());
      await settle(tester);
      await tester.enterText(find.byType(TextField).last, _paletteTitle);
      await settle(tester);
      await tester.tap(find.text(_paletteTitle).last);
      await settle(tester);

      expect(location(router), '/you');
    });
  });

  testWidgets('sign-out is reachable from the IDE: Settings, Profile, Sign out', (tester) async {
    await withApp(tester, TargetPlatform.windows, (router) async {
      await tester.tap(find.byTooltip(_settingsTooltip));
      await settle(tester);
      await tester.tap(find.text(l10n.settingsProfileTitle));
      await settle(tester);

      expect(location(router), '/profile');
      expect(find.byType(ProfilePage), findsOneWidget);
      expect(find.text(l10n.signOut), findsOneWidget);
      // The avatar is a NetworkImage, which a test host answers with an error.
      tester.takeException();
    });
  });

  testWidgets('no row on the desktop You screen is redirected back to the IDE', (tester) async {
    // Tall enough that every row is built.
    await withApp(tester, TargetPlatform.windows, size: const Size(1400, 3000), (router) async {
      router.go('/you');
      await settle(tester);

      final rows = find.descendant(of: find.byType(SettingsPage), matching: find.byType(AuraListTile));
      final titles = [
        for (final tile in tester.widgetList<AuraListTile>(rows))
          if (tile.onTap != null) tile.title,
      ];
      expect(titles, isNotEmpty);

      // Only where each tap lands matters here, not how the page it opens renders on a test
      // host with no server and no network images.
      // A tap that lands on something else would prove nothing about its row.
      WidgetController.hitTestWarningShouldBeFatal = true;
      addTearDown(() => WidgetController.hitTestWarningShouldBeFatal = false);
      final reportError = FlutterError.onError;
      FlutterError.onError = (_) {};
      final deadRows = <String>[];
      for (final title in titles) {
        router.go('/you');
        await settle(tester);
        await tester.tap(find.widgetWithText(AuraListTile, title).first);
        await settle(tester);
        if (location(router) == '/ide') deadRows.add(title);
        // A row may open a dialog or a sheet instead of a page, on either navigator; close it
        // before the next one.
        for (final navigator in tester.stateList<NavigatorState>(find.byType(Navigator)).toList()) {
          navigator.popUntil((route) => route is PageRoute);
        }
        await settle(tester);
      }
      FlutterError.onError = reportError;
      expect(deadRows, isEmpty);
    });
  });

  testWidgets('the desktop You screen offers nothing that is not routed there', (tester) async {
    await withApp(tester, TargetPlatform.windows, size: const Size(1400, 3000), (router) async {
      router.go('/you');
      await settle(tester);

      for (final title in mobileOnlyRows()) {
        expect(find.text(title), findsNothing, reason: title);
      }
      // The two sections that would now be empty are gone with their headings.
      expect(find.text(l10n.settingsSectionYourAura.toUpperCase()), findsNothing);
      expect(find.text(l10n.settingsSectionSystem.toUpperCase()), findsNothing);
      // "Ask Copilot" goes to /chat, which the desktop build does not show.
      expect(find.byType(FloatingActionButton), findsNothing);
      // What stays.
      expect(find.text(l10n.settingsProfileTitle), findsOneWidget);
      expect(find.text(l10n.appearanceTitle), findsOneWidget);
      expect(find.text(l10n.engineerPrefsTitle), findsOneWidget);
    });
  });

  testWidgets("the Host panel's Full settings opens the daemon page, and the rail returns to the IDE",
      (tester) async {
    await withApp(tester, TargetPlatform.windows, (router) async {
      final shell = tester.state(find.byType(DesktopShell));
      // The Explorer shows the Host panel once a folder is open and the daemon is not connected.
      await ProviderScope.containerOf(tester.element(find.byType(DesktopShell)))
          .read(workspaceNotifierProvider.notifier)
          .createWorkspace(id: 'ws-1', rootPath: '/tmp/ws-1', displayName: 'ws-1');
      await settle(tester);

      await tester.tap(find.text(l10n.hostFullSettings));
      await settle(tester);
      expect(location(router), '/engineer-daemon');
      expect(find.byType(HostDaemonPage), findsOneWidget);

      // The browser under it, opened as the page's own "browse" button does, with a way back.
      router.push('/engineer-daemon/browse', extra: '/tmp/ws-1');
      await settle(tester);
      expect(find.byType(HostFileBrowserPage), findsOneWidget);
      await tester.tap(find.byType(BackButton));
      await settle(tester);
      expect(location(router), '/engineer-daemon');

      await tester.tap(find.text(l10n.settingsDesktopIdeTitle));
      await settle(tester);
      expect(location(router), '/ide');
      expect(tester.state(find.byType(DesktopShell)), same(shell));
    });
  });

  testWidgets('mobile keeps every You row and the Ask Copilot button', (tester) async {
    await withApp(tester, TargetPlatform.android, size: const Size(700, 3000), (router) async {
      router.go('/you');
      await settle(tester);

      for (final title in mobileOnlyRows()) {
        expect(find.text(title), findsOneWidget, reason: title);
      }
      expect(find.byType(FloatingActionButton), findsOneWidget);
      tester.takeException();
    });
  });
}
