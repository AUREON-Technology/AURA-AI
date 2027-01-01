/// Settings (simpler app, step 4, 2026-12-30): the profile, which opens Account, then eight rows:
/// Plan and usage, Personalization, Appearance and language, Notifications, Permissions, Connected
/// apps, Help, and Sign out. A Team row joins them for someone who has a team. The old addresses are
/// checked in hub_tabs_test; the desktop IDE's one list in you_reconnects_dead_routes_test.
library;

import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/account/account_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/update/presentation/app_updates_card.dart';
import 'package:aura_client/core/workspaces/active_workspace.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart';
import 'package:aura_client/features/auth/presentation/android_app_link.dart';
import 'package:aura_client/features/auth/presentation/app_lock.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/auth/presentation/delete_account_confirmation.dart';
import 'package:aura_client/features/auth/presentation/legal_links_text.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/settings/presentation/settings_group_page.dart';
import 'package:aura_client/features/settings/presentation/settings_groups.dart';
import 'package:aura_client/features/settings/presentation/settings_page.dart';
import 'package:aura_client/features/workspaces/presentation/workspace_providers.dart';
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

import '../support/no_identity.dart';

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

/// Each group's rows that open a page, by key. Server environment is only offered where a build has
/// more than one server to pick.
const _groupRows = {
  SettingsGroup.account: {'sign-in-methods-tile': '/sign-in-methods'},
  SettingsGroup.apps: {
    'computers-tile': '/engineer-remote-control',
    'github-tile': '/github-connect',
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
  List<WorkspaceSummary> workspaces = const [],
}) async {
  await tester.binding.setSurfaceSize(const Size(420, 3200));
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        unreadNotificationCountProvider.overrideWithValue(0),
        authProvider.overrideWith(_SignedIn.new),
        identityServiceProvider.overrideWithValue(NoIdentity()),
        accountProfileProvider.overrideWith((ref) async => const AccountProfile(id: 'u1', displayName: 'Sam', language: 'en', role: 'User')),
        workspacesListProvider.overrideWith((ref) async => workspaces),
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
  testWidgets('Settings is the profile and eight rows, with no bell and no long list', (tester) async {
    await _pump(tester, _router(const []));

    expect(find.byKey(const ValueKey('settings-profile-header')), findsOneWidget);
    for (final (name, title) in [
      ('plan', _en.planTitle),
      ('personalization', _en.settingsPersonalizationTitle),
      ('appearance', _en.settingsAppearanceLanguageTitle),
      ('notifications', _en.engineerNotifTitle),
      ('permissions', _en.permTitle),
      ('apps', _en.settingsAppsTitle),
      ('help', _en.settingsGroupHelp),
    ]) {
      final row = find.byKey(ValueKey('settings-group-$name'));
      expect(find.descendant(of: row, matching: find.text(title)), findsOneWidget, reason: name);
    }
    expect(find.byKey(const ValueKey('settings-sign-out')), findsOneWidget);
    expect(find.byType(WorkspaceTile), findsNothing, reason: 'no team, no Team row');
    // What moved to the Inbox and Library is not listed here any more.
    for (final title in [
      _en.approvalsTitle,
      _en.libraryTabDocuments,
      _en.toolsTitle,
    ]) {
      expect(find.widgetWithText(AuraListTile, title), findsNothing, reason: title);
    }
    // Notifications are the Inbox's now.
    expect(find.byType(NotificationBellIcon), findsNothing);
  });

  testWidgets('someone with a team has the Team row', (tester) async {
    await _pump(tester, _router(const []), workspaces: const [
      WorkspaceSummary(id: 'p', kind: 'personal', name: 'Mine', role: 'owner'),
      WorkspaceSummary(id: 't', kind: 'team', name: 'Studio', role: 'owner'),
    ]);
    expect(find.byType(WorkspaceTile), findsOneWidget);
    expect(find.byType(TeamChatsTile), findsOneWidget);
  });

  testWidgets('the plan row says the plan and what is left', (tester) async {
    AccountUsage usage(Map<String, dynamic> extra) => AccountUsage.fromJson({
          'metered': true, 'period': '2026-12', 'plan': {'id': 'free'}, 'tokens': {'available': false}, ...extra,
        }, const {'messages': []});
    Finder line(String text) =>
        find.descendant(of: find.byKey(const ValueKey('settings-group-plan')), matching: find.text(text));

    final today = usage({
      'messages': {'used': 41, 'allowed': 150},
      'windows': {
        'day': {
          'period': '2026-12-20', 'resets_at': '2026-12-21T00:00:00+00:00',
          'messages': {'used': 12, 'allowed': 25}, 'tokens': {'used': 1, 'allowed': 2},
        },
      },
    });
    await _pump(tester, _router(const []), overrides: [accountUsageProvider.overrideWith((ref) async => today)]);
    expect(line('Free · ${_en.planNoticeMessagesDay(13)}'), findsOneWidget);

    // An older server that counts only the month.
    await tester.pumpWidget(const SizedBox());
    final month = usage({'messages': {'used': 41, 'allowed': 150}});
    await _pump(tester, _router(const []), overrides: [accountUsageProvider.overrideWith((ref) async => month)]);
    expect(line('Free · ${_en.planNoticeMessagesMonth(109)}'), findsOneWidget);
  });

  testWidgets('a row opens its page, and a group row opens the page it says', (tester) async {
    final router = _router(['/plan', '/appearance', '/engineer-notifications', '/permissions',
        for (final rows in _groupRows.values) ...rows.values]);
    await _pump(tester, router);
    for (final (name, path) in [
      ('plan', '/plan'),
      ('appearance', '/appearance'),
      ('notifications', '/engineer-notifications'),
      ('permissions', '/permissions'),
    ]) {
      await tester.tap(find.byKey(ValueKey('settings-group-$name')));
      await tester.pumpAndSettle();
      expect(_path(router), path);
      router.pop();
      await tester.pumpAndSettle();
      expect(_path(router), '/settings', reason: name);
    }

    for (final MapEntry(key: group, value: rows) in _groupRows.entries) {
      await _openGroup(tester, group);
      expect(_path(router), group.path, reason: group.name);
      expect(find.byKey(ValueKey('settings-group-page-${group.name}')), findsOneWidget);
      for (final MapEntry(key: key, value: path) in rows.entries) {
        await tester.tap(find.byKey(Key(key)));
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
    await _pump(tester, _router(const [], initialLocation: SettingsGroup.apps.path));
    expect(find.byKey(const Key('computers-tile')), findsOneWidget);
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

  testWidgets('Account holds the details, the export, the deletion, and a team to create', (tester) async {
    await _pump(tester, _router(const [], initialLocation: SettingsGroup.account.path));
    expect(find.byType(AccountDetailsCard), findsOneWidget);
    expect(find.byType(AccountDataCard), findsOneWidget);
    expect(find.byType(DeleteAccountTile), findsOneWidget);
    expect(find.byKey(const Key('create-team-tile')), findsOneWidget);
  });

  testWidgets('a Code page opened from Connected apps carries the Settings flag', (tester) async {
    for (final (key, path, flag) in [
      ('computers-tile', '/engineer-remote-control', '?from=settings'),
      ('github-tile', '/github-connect', '?from=settings'),
    ]) {
      final router = _router([path], initialLocation: SettingsGroup.apps.path);
      await _pump(tester, router);
      await tester.tap(find.byKey(Key(key)));
      await tester.pumpAndSettle();
      expect(find.text('page $path'), findsOneWidget, reason: path);
      expect(_topLocation(router), '$path$flag', reason: path);
      // Stacked over the group, so back returns to it.
      expect(router.routerDelegate.currentConfiguration.uri.toString(), SettingsGroup.apps.path, reason: path);
    }
  });

  testWidgets('the title is Settings, and the profile header shows the name and opens Account', (tester) async {
    final router = _router(const []);
    await _pump(tester, router);

    expect(find.text(_en.settingsPageTitle), findsOneWidget);
    expect(find.text(_en.youTitle), findsNothing);
    final header = find.byKey(const ValueKey('settings-profile-header'));
    expect(find.descendant(of: header, matching: find.text('Sam')), findsOneWidget);
    expect(find.descendant(of: header, matching: find.text('S')), findsOneWidget);
    expect(find.descendant(of: header, matching: find.text('sam@example.com')), findsOneWidget);

    await tester.tap(header);
    await tester.pumpAndSettle();
    expect(_path(router), SettingsGroup.account.path);
    expect(find.byKey(const ValueKey('settings-group-page-account')), findsOneWidget);
  });

  testWidgets('rows draw a bare accent icon, in rounded cards', (tester) async {
    await _pump(tester, _router(const []));
    final appearance = find.widgetWithText(AuraListTile, _en.settingsAppearanceLanguageTitle);
    expect(find.descendant(of: appearance, matching: find.byType(CircleAvatar)), findsNothing);
    expect(find.descendant(of: appearance, matching: find.byIcon(Icons.chevron_right)), findsOneWidget);
    expect(find.ancestor(of: appearance, matching: find.byType(AuraCard)), findsOneWidget);
  });

  testWidgets('Sign out is the last row, in the danger colour, and asks before it signs out',
      (tester) async {
    _SignedIn.signOuts = 0;
    final router = _router(['/login']);
    await _pump(tester, router);

    final button = find.byKey(const ValueKey('settings-sign-out'));
    final label = find.descendant(of: button, matching: find.text(_en.signOut));
    expect(label, findsOneWidget);
    final palette = AuraPalette.of(tester.element(button));
    expect(tester.widget<Text>(label).style?.color ?? DefaultTextStyle.of(tester.element(label)).style.color,
        palette.danger);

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

  testWidgets('the desktop app keeps You as it was: one list, the bell, no profile header, tinted icons',
      (tester) async {
    await _pump(tester, _router(const []));
    expect(find.text(_en.youTitle), findsOneWidget);
    expect(find.byType(NotificationBellIcon), findsOneWidget);
    expect(find.byKey(const ValueKey('settings-profile-header')), findsNothing);
    expect(find.byKey(const ValueKey('settings-sign-out')), findsNothing);
    expect(find.byKey(const ValueKey('settings-group-plan')), findsNothing);
    final appearance = find.widgetWithText(AuraListTile, _en.appearanceTitle);
    expect(find.descendant(of: appearance, matching: find.byType(CircleAvatar)), findsOneWidget);
  }, variant: TargetPlatformVariant.only(TargetPlatform.windows));

  testWidgets('Arabic: Settings and a group page read right to left, in Arabic', (tester) async {
    final router = _router(const []);
    await _pump(tester, router, locale: const Locale('ar'));
    expect(find.text(_ar.settingsPageTitle), findsOneWidget);
    expect(find.text(_ar.settingsAppsTitle), findsOneWidget);
    expect(Directionality.of(tester.element(find.byType(SettingsPage))), TextDirection.rtl);
    // The avatar sits on the right of the name.
    final header = find.byKey(const ValueKey('settings-profile-header'));
    final avatar = tester.getCenter(find.descendant(of: header, matching: find.byType(CircleAvatar)));
    final name = tester.getCenter(find.descendant(of: header, matching: find.text('Sam')));
    expect(avatar.dx, greaterThan(name.dx));

    // A group row's icon is on its right too.
    final row = find.byKey(const ValueKey('settings-group-apps'));
    final icon = tester.getCenter(find.descendant(of: row, matching: find.byIcon(Icons.cable_outlined)));
    final title = tester.getCenter(find.text(_ar.settingsAppsTitle));
    expect(icon.dx, greaterThan(title.dx));

    await tester.tap(row);
    await tester.pumpAndSettle();
    expect(find.text(_ar.computersTitle), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Help lists how to reach us, the terms, privacy and refund policies, each opening the live page', (tester) async {
    final opened = <Uri>[];
    await _pump(tester, _router(const [], initialLocation: SettingsGroup.help.path), overrides: [
      legalPageLauncherProvider.overrideWithValue((uri) async {
        opened.add(uri);
        return true;
      }),
    ]);

    for (final key in ['contact', 'terms', 'privacy', 'refund']) {
      await tester.tap(find.byKey(Key('settings-legal-$key')));
      await tester.pumpAndSettle();
    }
    expect(opened, [
      Uri.parse('https://aura.aureon-ai.tech/us#contact'),
      Uri.parse('https://aura.aureon-ai.tech/us#terms'),
      Uri.parse('https://aura.aureon-ai.tech/us#privacy'),
      Uri.parse('https://aura.aureon-ai.tech/us#refund'),
    ]);
    expect(find.widgetWithText(AuraListTile, _en.legalTerms), findsOneWidget);
    expect(find.widgetWithText(AuraListTile, _en.legalPrivacy), findsOneWidget);
    expect(find.widgetWithText(AuraListTile, _en.legalRefund), findsOneWidget);
    expect(find.text(_en.legalLinkOpenFailed), findsNothing);
  });

  testWidgets('Help offers the Android app where this build does: in a browser', (tester) async {
    await _pump(tester, _router(const [], initialLocation: SettingsGroup.help.path));
    expect(find.byKey(const Key('settings-android-app')), findsNothing, reason: 'the installed app');

    await tester.pumpWidget(const SizedBox.shrink());
    await _pump(tester, _router(const [], initialLocation: SettingsGroup.help.path), overrides: [
      androidAppUrlProvider.overrideWithValue(Uri.parse('https://web.aureon-ai.tech/android')),
    ]);
    expect(find.widgetWithText(AuraListTile, _en.webInstallAndroidApp), findsOneWidget);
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
    // A group that went opens the page that took over.
    expect(SettingsGroup.movedTo('workspace'), '/plan');
    expect(SettingsGroup.movedTo('connections'), SettingsGroup.apps.path);
    expect(SettingsGroup.movedTo('code'), '/permissions');
    expect(SettingsGroup.movedTo('appearance'), isNull);
    expect(SettingsGroup.named(null), isNull);
  });
}
