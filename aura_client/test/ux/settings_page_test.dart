/// Settings (navy redesign, PR 4; simpler app layout, 2026-12-13): You became Settings, and its
/// long list became six rows -- the profile, which opens Account, then Workspace and plan,
/// Connections, Code, Appearance, and Help and legal -- each group a page of its own. Nothing is
/// lost: every page the list opened is one tap from a group, or moved to the Inbox, Plan, Library
/// or Code (those are checked in side_menu_test and you_reconnects_dead_routes_test).
library;

import 'package:aura_client/core/config/backend_url_settings.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/update/presentation/app_updates_card.dart';
import 'package:aura_client/features/auth/presentation/app_lock.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/auth/presentation/delete_account_confirmation.dart';
import 'package:aura_client/features/auth/presentation/legal_links_text.dart';
import 'package:aura_client/features/engineering/presentation/engineer_consent_tile.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/settings/presentation/settings_group_page.dart';
import 'package:aura_client/features/settings/presentation/settings_groups.dart';
import 'package:aura_client/features/settings/presentation/settings_page.dart';
import 'package:aura_client/features/workspaces/presentation/workspace_tile.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/foundation.dart' show debugDefaultTargetPlatformOverride;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:local_auth/local_auth.dart';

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

/// A phone whose own prompt answers [confirms].
class _Phone implements LocalAuthentication {
  _Phone({required this.supported, required this.confirms});

  final bool supported;
  final bool confirms;
  int prompts = 0;

  @override
  Future<bool> isDeviceSupported() async => supported;

  @override
  Future<bool> authenticate({
    required String localizedReason,
    Iterable<dynamic> authMessages = const [],
    AuthenticationOptions options = const AuthenticationOptions(),
  }) async {
    prompts++;
    return confirms;
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// Each group's pages, by route, with the row that opens it. Server environment is only offered
/// where a build has more than one server to pick.
Map<SettingsGroup, Map<String, String>> _groupRows(AppLocalizations l10n) => {
      SettingsGroup.account: {
        '/profile': l10n.settingsProfileTitle,
        '/sign-in-methods': l10n.signInMethodsTitle,
        '/two-step': l10n.twoStepTitle,
        '/permissions': l10n.permTitle,
      },
      SettingsGroup.workspace: {
        '/plan': l10n.planTitle,
        '/usage': l10n.settingsCodeUsageTitle,
        '/analytics': l10n.settingsUsageTitle,
      },
      SettingsGroup.connections: {
        '/engineer-remote-control': l10n.engineerRcTitle,
        '/desktop-devices': l10n.devicesTitle,
        '/github-connect': l10n.settingsGithubTitle,
        '/automations': l10n.settingsAutomationsTitle,
        if (BackendUrlSettings.offersEnvironmentChoice) '/server-environment': l10n.serverEnvironmentTitle,
      },
      SettingsGroup.code: {
        '/engineer-preferences': l10n.engineerPrefsTitle,
        '/engineer-notifications': l10n.settingsCodeNotifications,
      },
      SettingsGroup.help: {
        '/feedback': l10n.feedbackTitle,
        '/models': l10n.engineStatusTitle,
      },
    };

GoRouter _router(Iterable<String> pages, {String initialLocation = '/settings'}) => GoRouter(
      initialLocation: initialLocation,
      routes: [
        GoRoute(path: '/settings', builder: (_, _) => const SettingsPage()),
        GoRoute(
          path: '/settings/:group',
          builder: (_, state) => SettingsGroupPage(group: SettingsGroup.named(state.pathParameters['group'])!),
        ),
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

/// The full location (with its query) of the page on top. A page a group row stacks with `push`
/// has a location of its own; the router's configuration keeps the group's, which it was pushed
/// over.
String _topLocation(GoRouter router) {
  final configuration = router.routerDelegate.currentConfiguration;
  final top = configuration.last;
  return (top is ImperativeRouteMatch ? top.matches.uri : configuration.uri).toString();
}

/// Opens [group] from the Settings list: the profile header for Account, a row for the rest.
Future<void> _openGroup(WidgetTester tester, SettingsGroup group) async {
  final opener = group == SettingsGroup.account
      ? find.byKey(const ValueKey('settings-profile-header'))
      : find.byKey(ValueKey('settings-group-${group.name}'));
  await tester.tap(opener);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('Settings is the profile and five group rows, with no bell and no long list', (tester) async {
    await _pump(tester, _router(const []));

    expect(find.byKey(const ValueKey('settings-profile-header')), findsOneWidget);
    for (final name in ['workspace', 'connections', 'code', 'appearance', 'help']) {
      expect(find.byKey(ValueKey('settings-group-$name')), findsOneWidget, reason: name);
    }
    expect(find.text(_en.settingsGroupWorkspace), findsOneWidget);
    expect(find.text(_en.settingsGroupConnections), findsOneWidget);
    expect(find.text(_en.settingsGroupHelp), findsOneWidget);
    // What moved to the Inbox, Plan and Library is not listed here any more.
    for (final title in [
      _en.approvalsTitle,
      _en.knowledgeTitle,
      _en.memoryTitle,
      _en.projectsTitle,
      _en.goalsPageTitle,
      _en.customAgentsTitle,
      _en.toolsTitle,
    ]) {
      expect(find.widgetWithText(AuraListTile, title), findsNothing, reason: title);
    }
    // Notifications are the Inbox's now.
    expect(find.byType(NotificationBellIcon), findsNothing);
    // Sign out is on the Account page.
    expect(find.byKey(const ValueKey('settings-sign-out')), findsNothing);
  });

  testWidgets('every group opens its page, and every row there opens the page it always did',
      (tester) async {
    final groups = _groupRows(_en);
    final router = _router([for (final rows in groups.values) ...rows.keys]);
    await _pump(tester, router);

    for (final MapEntry(key: group, value: rows) in groups.entries) {
      await _openGroup(tester, group);
      expect(_path(router), group.path, reason: group.name);
      expect(find.byKey(ValueKey('settings-group-page-${group.name}')), findsOneWidget);

      for (final MapEntry(key: path, value: title) in rows.entries) {
        final row = find.widgetWithText(AuraListTile, title);
        expect(row, findsOneWidget, reason: path);
        await tester.tap(row);
        await tester.pumpAndSettle();
        expect(_path(router), path, reason: path);
        // A phone stacks the page over the group, so back returns to it.
        router.pop();
        await tester.pumpAndSettle();
        expect(_path(router), group.path, reason: path);
      }

      router.pop();
      await tester.pumpAndSettle();
      expect(_path(router), '/settings', reason: group.name);
    }
  });

  testWidgets('a phone gets no row for the computer daemon, whose page only says a phone cannot do it',
      (tester) async {
    await _pump(tester, _router(const [], initialLocation: SettingsGroup.connections.path));
    expect(find.byKey(const Key('remote-control-tile')), findsOneWidget);
    expect(find.byKey(const Key('daemon-tile')), findsNothing);
  });

  testWidgets('Help shows the version, and on Android the updates "Later" promised', (tester) async {
    await _pump(tester, _router(const [], initialLocation: SettingsGroup.help.path));
    expect(find.byType(AppUpdatesCard), findsOneWidget);
    expect(find.byKey(const Key('settings-version')), findsNothing);
  });

  testWidgets('Help on an iPhone shows the version alone', (tester) async {
    debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
    await _pump(tester, _router(const [], initialLocation: SettingsGroup.help.path));
    debugDefaultTargetPlatformOverride = null;
    expect(find.byType(AppUpdatesCard), findsNothing);
    expect(find.byKey(const Key('settings-version')), findsOneWidget);
  });

  group('the check at launch', () {
    Future<_Phone> open(WidgetTester tester, {bool supported = true, bool confirms = true}) async {
      final phone = _Phone(supported: supported, confirms: confirms);
      await _pump(
        tester,
        _router(const [], initialLocation: SettingsGroup.account.path),
        overrides: [localAuthenticationProvider.overrideWithValue(phone)],
      );
      return phone;
    }

    bool on(WidgetTester tester) => tester.widget<SwitchListTile>(find.byKey(const Key('app-lock-switch'))).value;

    setUp(() => FlutterSecureStorage.setMockInitialValues({}));

    testWidgets('is off at first, and the phone confirms who it is before it changes either way', (tester) async {
      final phone = await open(tester);
      expect(on(tester), isFalse);
      await tester.tap(find.byKey(const Key('app-lock-switch')));
      await tester.pumpAndSettle();
      expect((on(tester), phone.prompts), (true, 1));
      expect(await readAppLock(), isTrue);
      await tester.tap(find.byKey(const Key('app-lock-switch')));
      await tester.pumpAndSettle();
      expect((on(tester), phone.prompts), (false, 2));
      expect(await readAppLock(), isFalse);
    });

    testWidgets('not confirmed: nothing changes, and it says so', (tester) async {
      await open(tester, confirms: false);
      await tester.tap(find.byKey(const Key('app-lock-switch')));
      await tester.pumpAndSettle();
      expect(on(tester), isFalse);
      expect(await readAppLock(), isFalse);
      expect(find.text(_en.accountLockUnchanged), findsOneWidget);
    });

    testWidgets('a phone with nothing to ask with is not offered it', (tester) async {
      await open(tester, supported: false);
      expect(find.byKey(const Key('app-lock-switch')), findsNothing);
    });
  });

  testWidgets('Appearance opens its page straight from the Settings list', (tester) async {
    final router = _router(['/appearance']);
    await _pump(tester, router);
    await tester.tap(find.byKey(const ValueKey('settings-group-appearance')));
    await tester.pumpAndSettle();
    expect(_path(router), '/appearance');
  });

  testWidgets('the rows that act in place sit on their group pages', (tester) async {
    for (final (group, types) in [
      (SettingsGroup.account, [DeleteAccountTile]),
      (SettingsGroup.workspace, [WorkspaceTile, TeamChatsTile]),
      (SettingsGroup.code, [EngineerConsentTile]),
    ]) {
      await _pump(tester, _router(const [], initialLocation: group.path));
      for (final type in types) {
        expect(find.byType(type), findsOneWidget, reason: '${group.name}: $type');
      }
    }
  });

  testWidgets('Code pages opened from a group carry the Settings flag', (tester) async {
    for (final (group, key, path) in [
      (SettingsGroup.code, 'engineer-preferences-tile', '/engineer-preferences'),
      (SettingsGroup.code, 'engineer-notifications-tile', '/engineer-notifications'),
      (SettingsGroup.connections, 'remote-control-tile', '/engineer-remote-control'),
      (SettingsGroup.connections, 'github-tile', '/github-connect'),
      (SettingsGroup.workspace, 'code-usage-tile', '/usage'),
    ]) {
      final router = _router([path], initialLocation: group.path);
      await _pump(tester, router);
      await tester.tap(find.byKey(Key(key)));
      await tester.pumpAndSettle();
      expect(find.text('page $path'), findsOneWidget, reason: path);
      expect(_topLocation(router), '$path?from=settings', reason: path);
      // Stacked over the group, so back returns to it.
      expect(router.routerDelegate.currentConfiguration.uri.toString(), group.path, reason: path);
    }
  });

  testWidgets('other pages opened from a group carry no flag', (tester) async {
    final router = _router(['/profile'], initialLocation: SettingsGroup.account.path);
    await _pump(tester, router);
    await tester.tap(find.text(_en.settingsProfileTitle));
    await tester.pumpAndSettle();
    expect(_topLocation(router), '/profile');
  });

  testWidgets('the title is Settings, and the profile header shows the name and opens Account', (tester) async {
    final router = _router(const []);
    await _pump(tester, router);

    expect(find.text(_en.settingsPageTitle), findsOneWidget);
    expect(find.text(_en.youTitle), findsNothing);
    final header = find.byKey(const ValueKey('settings-profile-header'));
    expect(find.descendant(of: header, matching: find.text('Sam')), findsOneWidget);
    expect(find.descendant(of: header, matching: find.text('S')), findsOneWidget);
    expect(find.descendant(of: header, matching: find.text(_en.settingsAccountSubtitle)), findsOneWidget);

    await tester.tap(header);
    await tester.pumpAndSettle();
    expect(_path(router), SettingsGroup.account.path);
    expect(find.byKey(const ValueKey('settings-group-page-account')), findsOneWidget);
  });

  testWidgets('rows draw a bare accent icon, in rounded cards', (tester) async {
    await _pump(tester, _router(const []));
    final appearance = find.widgetWithText(AuraListTile, _en.appearanceTitle);
    expect(find.descendant(of: appearance, matching: find.byType(CircleAvatar)), findsNothing);
    expect(find.descendant(of: appearance, matching: find.byIcon(Icons.chevron_right)), findsOneWidget);
    expect(find.ancestor(of: appearance, matching: find.byType(AuraCard)), findsOneWidget);
  });

  testWidgets('Sign out sits at the foot of Account in the danger colour, and asks before it signs out',
      (tester) async {
    _SignedIn.signOuts = 0;
    final router = _router(['/login'], initialLocation: SettingsGroup.account.path);
    await _pump(tester, router);

    final button = find.byKey(const ValueKey('settings-sign-out'));
    final label = find.descendant(of: button, matching: find.text(_en.signOut));
    expect(label, findsOneWidget);
    final palette = AuraPalette.of(tester.element(button));
    expect(DefaultTextStyle.of(tester.element(label)).style.color, palette.danger);

    // Cancel leaves the person signed in, on Account.
    await tester.tap(button);
    await tester.pumpAndSettle();
    expect(find.text(_en.signOutConfirmTitle), findsOneWidget);
    await tester.tap(find.text(_en.cancel));
    await tester.pumpAndSettle();
    expect(_SignedIn.signOuts, 0);
    expect(_path(router), SettingsGroup.account.path);

    // Confirming signs out and opens the login page.
    await tester.tap(button);
    await tester.pumpAndSettle();
    await tester.tap(find.descendant(of: find.byType(Dialog), matching: find.text(_en.signOut)));
    await tester.pumpAndSettle();
    expect(_SignedIn.signOuts, 1);
    expect(_path(router), '/login');
  });

  testWidgets('the desktop app keeps You as it was: one list, the bell, no profile header, tinted icons',
      (tester) async {
    await _pump(tester, _router(const []));
    expect(find.text(_en.youTitle), findsOneWidget);
    expect(find.byType(NotificationBellIcon), findsOneWidget);
    expect(find.byKey(const ValueKey('settings-profile-header')), findsNothing);
    expect(find.byKey(const ValueKey('settings-sign-out')), findsNothing);
    expect(find.byKey(const ValueKey('settings-group-workspace')), findsNothing);
    final appearance = find.widgetWithText(AuraListTile, _en.appearanceTitle);
    expect(find.descendant(of: appearance, matching: find.byType(CircleAvatar)), findsOneWidget);
  }, variant: TargetPlatformVariant.only(TargetPlatform.windows));

  testWidgets('Arabic: Settings and a group page read right to left, in Arabic', (tester) async {
    final router = _router(const []);
    await _pump(tester, router, locale: const Locale('ar'));
    expect(find.text(_ar.settingsPageTitle), findsOneWidget);
    expect(find.text(_ar.settingsAccountSubtitle), findsOneWidget);
    expect(find.text(_ar.settingsGroupConnections), findsOneWidget);
    expect(Directionality.of(tester.element(find.byType(SettingsPage))), TextDirection.rtl);
    // The avatar sits on the right of the name.
    final header = find.byKey(const ValueKey('settings-profile-header'));
    final avatar = tester.getCenter(find.descendant(of: header, matching: find.byType(CircleAvatar)));
    final name = tester.getCenter(find.descendant(of: header, matching: find.text('Sam')));
    expect(avatar.dx, greaterThan(name.dx));

    // A group row's icon is on its right too.
    final row = find.byKey(const ValueKey('settings-group-connections'));
    final icon = tester.getCenter(find.descendant(of: row, matching: find.byIcon(Icons.cable_outlined)));
    final title = tester.getCenter(find.text(_ar.settingsGroupConnections));
    expect(icon.dx, greaterThan(title.dx));

    await tester.tap(row);
    await tester.pumpAndSettle();
    expect(find.text(_ar.engineerRcTitle), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Help lists the terms, privacy and refund policies, each opening the live page', (tester) async {
    final opened = <Uri>[];
    await _pump(tester, _router(const [], initialLocation: SettingsGroup.help.path), overrides: [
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
    await _pump(tester, _router(const [], initialLocation: SettingsGroup.help.path), overrides: [
      legalPageLauncherProvider.overrideWithValue((uri) async => false),
    ]);
    await tester.tap(find.byKey(const Key('settings-legal-privacy')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 750));
    expect(find.text(_en.legalLinkOpenFailed), findsOneWidget);
  });

  test('a group is named by its address; anything else is no group', () {
    for (final group in SettingsGroup.values) {
      expect(SettingsGroup.named(group.name), group);
      expect(group.path, '/settings/${group.name}');
    }
    expect(SettingsGroup.named('appearance'), isNull);
    expect(SettingsGroup.named(null), isNull);
  });
}
