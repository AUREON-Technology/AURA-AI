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

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/settings/ide_settings_view.dart';
import 'package:aura_client/desktop/shell/desktop_shell.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/auth/presentation/profile_page.dart';
import 'package:aura_client/features/engineering/presentation/host_daemon_page.dart';
import 'package:aura_client/features/engineering/presentation/host_file_browser_page.dart';
import 'package:aura_client/features/settings/presentation/settings_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'ide_app_harness.dart';

const _settingsTooltip = 'Settings and sign out';
const _paletteTitle = 'Open Settings';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final app = IdeAppHarness()..register();
  final l10n = lookupAppLocalizations(const Locale('en'));

  /// The row of the IDE's Settings view with this title.
  Finder settingsRow(String title) =>
      find.descendant(of: find.byType(IdeSettingsView), matching: find.widgetWithText(AuraListTile, title));

  /// Opens Settings from the rail and goes to its Account category.
  Future<void> openAccount(WidgetTester tester) async {
    await tester.tap(find.byTooltip(_settingsTooltip));
    await settle(tester);
    await tester.tap(find.byKey(const Key('ide-settings-category-account')));
    await settle(tester);
  }

  /// Rows of You whose screens the desktop build does not route.
  List<String> mobileOnlyRows() => [
        l10n.devicesTitle,
        l10n.knowledgeTitle,
        l10n.memoryTitle,
        l10n.settingsAutomationsTitle,
        l10n.customAgentsTitle,
        l10n.feedbackTitle,
        l10n.engineStatusTitle,
        l10n.settingsUsageTitle,
      ];

  for (final platform in [TargetPlatform.windows, TargetPlatform.linux]) {
    testWidgets('the IDE activity bar opens Settings inside the IDE — ${platform.name}', (tester) async {
      await app.withApp(tester, platform, (router, container) async {
        expect(location(router), '/ide');
        final shell = tester.state(find.byType(DesktopShell));
        expect(find.byType(IdeSettingsView), findsNothing);

        await tester.tap(find.byTooltip(_settingsTooltip));
        await settle(tester);

        // Drawn in the IDE, not pushed over it.
        expect(location(router), '/ide');
        expect(find.byType(IdeSettingsView), findsOneWidget);
        expect(find.byType(SettingsPage), findsNothing);
        expect(tester.state(find.byType(DesktopShell)), same(shell));
      });
    });

    testWidgets('All account settings opens You, and the rail returns to the same IDE — ${platform.name}',
        (tester) async {
      await app.withApp(tester, platform, size: const Size(1400, 2000), (router, container) async {
        final shell = tester.state(find.byType(DesktopShell));

        await openAccount(tester);
        await tester.tap(settingsRow(l10n.ideSettingsAllAccount));
        await settle(tester);
        expect(location(router), '/settings');
        expect(find.byType(SettingsPage), findsOneWidget);

        await tester.tap(find.text(l10n.settingsDesktopIdeTitle));
        await settle(tester);
        expect(location(router), '/ide');
        // The IDE was kept mounted, not rebuilt from scratch.
        expect(tester.state(find.byType(DesktopShell)), same(shell));
        expect(find.byType(IdeSettingsView), findsOneWidget);
      });
    });
  }

  testWidgets('the IDE command palette has a Settings command that opens Settings in the IDE', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      app.bus.publish(const ShowCommandPaletteRequested());
      await settle(tester);
      await tester.enterText(find.byType(TextField).last, _paletteTitle);
      await settle(tester);
      await tester.tap(find.text(_paletteTitle).last);
      await settle(tester);

      expect(location(router), '/ide');
      expect(find.byType(IdeSettingsView), findsOneWidget);
    });
  });

  testWidgets('sign-out is reachable from the IDE: Settings, Account, Profile, Sign out', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      await openAccount(tester);
      await tester.tap(settingsRow(l10n.settingsProfileTitle));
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
    await app.withApp(tester, TargetPlatform.windows, size: const Size(1400, 3000), (router, container) async {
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
    await app.withApp(tester, TargetPlatform.windows, size: const Size(1400, 3000), (router, container) async {
      router.go('/you');
      await settle(tester);

      for (final title in mobileOnlyRows()) {
        expect(find.text(title), findsNothing, reason: title);
      }
      // A section that would now be empty is gone with its heading.
      expect(find.text(l10n.settingsSectionSystem.toUpperCase()), findsNothing);
      // "Your AURA" keeps the one page the desktop build routes there: the Tools list (UX-TL-03).
      expect(find.text(l10n.settingsSectionYourAura.toUpperCase()), findsOneWidget);
      expect(find.text(l10n.toolsTitle), findsOneWidget);
      // "Ask Copilot" goes to /chat, which the desktop build does not show.
      expect(find.byType(FloatingActionButton), findsNothing);
      // What stays.
      expect(find.text(l10n.settingsProfileTitle), findsOneWidget);
      expect(find.text(l10n.appearanceTitle), findsOneWidget);
      expect(find.text(l10n.engineerPrefsTitle), findsOneWidget);
      // GitHub is routed on desktop since the IDE's Settings lists it under Connections
      // (simpler IDE layout, 2026-12-13), so You offers it too.
      expect(find.text(l10n.settingsGithubTitle), findsOneWidget);
    });
  });

  testWidgets("the Host panel's Full settings opens the daemon page, and the rail returns to the IDE",
      (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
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

  testWidgets('mobile keeps every one of those pages: in a Settings group or a Library tab', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: const Size(700, 3000), (router, container) async {
      router.go('/you');
      await settle(tester);
      expect(find.byType(FloatingActionButton), findsOneWidget);

      // Since the simpler app layout (2026-12-13) Settings is six rows, each group a page.
      final where = <String, String>{
        l10n.devicesTitle: '/settings/connections',
        l10n.settingsAutomationsTitle: '/settings/connections',
        l10n.settingsGithubTitle: '/settings/connections',
        l10n.feedbackTitle: '/settings/help',
        l10n.engineStatusTitle: '/settings/help',
        l10n.settingsUsageTitle: '/settings/workspace',
        l10n.memoryTitle: '/library',
        l10n.knowledgeTitle: '/library',
        l10n.libraryTabAgents: '/library',
      };
      for (final MapEntry(key: title, value: path) in where.entries) {
        router.go(path);
        await settle(tester);
        expect(find.text(title), findsWidgets, reason: '$title on $path');
      }
      tester.takeException();
    });
  });
}
