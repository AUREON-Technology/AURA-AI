/// Settings (navy redesign, PR 4; docs/plans/client-navy-redesign_plan.md decision 2): You became
/// Settings, and everything that lived in You moves into it, so nothing is lost.
library;

import 'package:aura_client/core/config/backend_url_settings.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/auth/presentation/delete_account_confirmation.dart';
import 'package:aura_client/features/auth/presentation/legal_links_text.dart';
import 'package:aura_client/features/engineering/presentation/engineer_consent_tile.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/settings/presentation/settings_page.dart';
import 'package:aura_client/features/workspaces/presentation/workspace_tile.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

final _en = lookupAppLocalizations(const Locale('en'));
final _ar = lookupAppLocalizations(const Locale('ar'));

class _SignedIn extends AuthNotifier {
  /// How many times Sign out went through. The real one wipes this device's data.
  static int signOuts = 0;

  @override
  Future<UserProfile?> build() async => UserProfile(id: 'u1', email: 'sam@example.com', displayName: 'Sam');

  @override
  Future<void> signOut() async => signOuts++;
}

/// Every page the You screen opened before the redesign, by route, with the row that opens it.
/// Server environment is only offered where a build has more than one server to pick.
Map<String, String> _formerYouRows(AppLocalizations l10n) => {
      '/plan': l10n.planTitle,
      '/approvals': l10n.approvalsTitle,
      '/profile': l10n.settingsProfileTitle,
      '/appearance': l10n.appearanceTitle,
      if (BackendUrlSettings.offersEnvironmentChoice) '/server-environment': l10n.serverEnvironmentTitle,
      '/desktop-devices': l10n.devicesTitle,
      '/sign-in-methods': l10n.signInMethodsTitle,
      '/knowledge': l10n.knowledgeTitle,
      '/memory': l10n.memoryTitle,
      '/automations': l10n.settingsAutomationsTitle,
      '/projects': l10n.projectsTitle,
      '/goals': l10n.goalsPageTitle,
      '/custom-agents': l10n.customAgentsTitle,
      '/tools': l10n.toolsTitle,
      '/feedback': l10n.feedbackTitle,
      '/engineer-history': l10n.sideMenuCode,
      '/engineer-preferences': l10n.engineerPrefsTitle,
      '/engineer-remote-control': l10n.engineerRcTitle,
      '/github-connect': l10n.settingsGithubTitle,
      '/models': l10n.engineStatusTitle,
      '/analytics': l10n.settingsUsageTitle,
    };

GoRouter _router(Iterable<String> pages) => GoRouter(
      initialLocation: '/settings',
      routes: [
        GoRoute(path: '/settings', builder: (_, _) => const SettingsPage()),
        for (final path in pages) GoRoute(path: path, builder: (_, _) => Scaffold(body: Text('page $path'))),
      ],
    );

Future<void> _pump(
  WidgetTester tester,
  GoRouter router, {
  Locale locale = const Locale('en'),
  List<Override> overrides = const [],
}) async {
  await tester.binding.setSurfaceSize(const Size(420, 3200));
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        unreadNotificationCountProvider.overrideWithValue(0),
        authProvider.overrideWith(_SignedIn.new),
        ...overrides,
      ],
      child: MaterialApp.router(
        theme: AuraThemeV2.dark,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    ),
  );
  await tester.pumpAndSettle();
}

String _path(GoRouter router) => router.routerDelegate.currentConfiguration.last.matchedLocation;

void main() {
  testWidgets('every page You had is reachable from Settings, and nothing else is lost', (tester) async {
    final expected = _formerYouRows(_en);
    final router = _router(expected.keys);
    await _pump(tester, router);

    final reached = <String>{};
    for (final MapEntry(key: path, value: title) in expected.entries) {
      final row = find.widgetWithText(AuraListTile, title);
      expect(row, findsOneWidget, reason: path);
      await tester.tap(row);
      await tester.pumpAndSettle();
      reached.add(_path(router));
      // A phone stacks the page over Settings, so back returns to it.
      expect(router.canPop(), isTrue, reason: path);
      router.pop();
      await tester.pumpAndSettle();
      expect(_path(router), '/settings');
    }
    expect(reached, expected.keys.toSet());

    // The rows that act in place rather than open a page.
    for (final type in [WorkspaceTile, TeamChatsTile, DeleteAccountTile, EngineerConsentTile]) {
      expect(find.byType(type), findsOneWidget, reason: '$type');
    }
    // The sections, under uppercase headings, and the notification bell.
    for (final heading in [
      _en.settingsSectionAccount,
      _en.settingsSectionYourAura,
      _en.sideMenuCode,
      _en.settingsSectionSystem,
      _en.settingsSectionLegal,
      _en.settingsSectionAbout,
    ]) {
      expect(find.text(heading.toUpperCase()), findsOneWidget, reason: heading);
    }
    expect(find.byType(NotificationBellIcon), findsOneWidget);
  });

  testWidgets('the title is Settings, and the profile header shows the name and opens the profile', (tester) async {
    final router = _router(['/profile']);
    await _pump(tester, router);

    expect(find.text(_en.settingsPageTitle), findsOneWidget);
    expect(find.text(_en.youTitle), findsNothing);
    final header = find.byKey(const ValueKey('settings-profile-header'));
    expect(find.descendant(of: header, matching: find.text('Sam')), findsOneWidget);
    expect(find.descendant(of: header, matching: find.text('S')), findsOneWidget);
    expect(find.descendant(of: header, matching: find.text(_en.settingsEditProfile)), findsOneWidget);

    await tester.tap(header);
    await tester.pumpAndSettle();
    expect(_path(router), '/profile');
  });

  testWidgets('rows draw a bare accent icon, in rounded cards', (tester) async {
    await _pump(tester, _router(const []));
    final appearance = find.widgetWithText(AuraListTile, _en.appearanceTitle);
    expect(find.descendant(of: appearance, matching: find.byType(CircleAvatar)), findsNothing);
    expect(find.descendant(of: appearance, matching: find.byIcon(Icons.chevron_right)), findsOneWidget);
    expect(find.ancestor(of: appearance, matching: find.byType(AuraCard)), findsOneWidget);
  });

  testWidgets('Sign out sits at the foot in the danger colour, and asks before it signs out', (tester) async {
    _SignedIn.signOuts = 0;
    final router = _router(['/login']);
    await _pump(tester, router);

    final button = find.byKey(const ValueKey('settings-sign-out'));
    final label = find.descendant(of: button, matching: find.text(_en.signOut));
    expect(label, findsOneWidget);
    final palette = AuraPalette.of(tester.element(button));
    expect(DefaultTextStyle.of(tester.element(label)).style.color, palette.danger);

    // Cancel leaves the person signed in, on Settings.
    await tester.tap(button);
    await tester.pumpAndSettle();
    expect(find.text(_en.signOutConfirmTitle), findsOneWidget);
    await tester.tap(find.text(_en.cancel));
    await tester.pumpAndSettle();
    expect(_SignedIn.signOuts, 0);
    expect(_path(router), '/settings');

    // Confirming signs out and opens the login page.
    await tester.tap(button);
    await tester.pumpAndSettle();
    await tester.tap(find.descendant(of: find.byType(Dialog), matching: find.text(_en.signOut)));
    await tester.pumpAndSettle();
    expect(_SignedIn.signOuts, 1);
    expect(_path(router), '/login');
  });

  testWidgets('the desktop app keeps You as it was: no profile header, no Sign out, tinted icons',
      (tester) async {
    await _pump(tester, _router(const []));
    expect(find.text(_en.youTitle), findsOneWidget);
    expect(find.byKey(const ValueKey('settings-profile-header')), findsNothing);
    expect(find.byKey(const ValueKey('settings-sign-out')), findsNothing);
    final appearance = find.widgetWithText(AuraListTile, _en.appearanceTitle);
    expect(find.descendant(of: appearance, matching: find.byType(CircleAvatar)), findsOneWidget);
  }, variant: TargetPlatformVariant.only(TargetPlatform.windows));

  testWidgets('Arabic: Settings reads right to left, in Arabic', (tester) async {
    await _pump(tester, _router(const []), locale: const Locale('ar'));
    expect(find.text(_ar.settingsPageTitle), findsOneWidget);
    expect(find.text(_ar.settingsEditProfile), findsOneWidget);
    expect(Directionality.of(tester.element(find.byType(SettingsPage))), TextDirection.rtl);
    // The avatar sits on the right of the name.
    final header = find.byKey(const ValueKey('settings-profile-header'));
    final avatar = tester.getCenter(find.descendant(of: header, matching: find.byType(CircleAvatar)));
    final name = tester.getCenter(find.descendant(of: header, matching: find.text('Sam')));
    expect(avatar.dx, greaterThan(name.dx));
    expect(tester.takeException(), isNull);
  });

  testWidgets('Legal lists the terms, privacy and refund policies, each opening the live page', (tester) async {
    final opened = <Uri>[];
    await _pump(tester, _router(const []), overrides: [
      legalPageLauncherProvider.overrideWithValue((uri) async {
        opened.add(uri);
        return true;
      }),
    ]);

    expect(find.text(_en.settingsSectionLegal.toUpperCase()), findsOneWidget);
    for (final key in ['terms', 'privacy', 'refund']) {
      await tester.tap(find.byKey(Key('settings-legal-$key')));
      await tester.pumpAndSettle();
    }
    expect(opened, [
      Uri.parse('https://web.aureon-ai.tech/us#terms'),
      Uri.parse('https://web.aureon-ai.tech/us#privacy'),
      Uri.parse('https://web.aureon-ai.tech/us#refund'),
    ]);
    expect(find.widgetWithText(AuraListTile, _en.legalTerms), findsOneWidget);
    expect(find.widgetWithText(AuraListTile, _en.legalPrivacy), findsOneWidget);
    expect(find.widgetWithText(AuraListTile, _en.legalRefund), findsOneWidget);
    expect(find.text(_en.legalLinkOpenFailed), findsNothing);
  });

  testWidgets('a legal page the browser cannot open says so', (tester) async {
    await _pump(tester, _router(const []), overrides: [
      legalPageLauncherProvider.overrideWithValue((uri) async => false),
    ]);
    await tester.tap(find.byKey(const Key('settings-legal-privacy')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 750));
    expect(find.text(_en.legalLinkOpenFailed), findsOneWidget);
  });
}
