// WP-09: the Cloud row of the new-session sheet, driven by `GET /agents` `execution`
// (ADR-072 decision 7): available, each refusal reason, an older server, GitHub not connected,
// the consent notice, and the repository picker including an empty list.
import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/features/chat/data/engineer_remote_folder.dart';
import 'package:aura_client/features/engineering/data/cloud_execution.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/features/engineering/data/github_integration_repository.dart';
import 'package:aura_client/features/engineering/presentation/cloud_consent_sheet.dart';
import 'package:aura_client/features/engineering/presentation/github_connection_page.dart'
    show githubAuthorizeLauncherProvider;
import 'package:aura_client/features/engineering/presentation/new_session_sheet.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_ar.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

const _computer = HostFolders(
  connected: true,
  remoteControl: true,
  roots: [HostFolder(path: '/home/me/api', trusted: true, isGit: true)],
);

const _start = ValueKey('new-session-start');
const _message = ValueKey('new-session-message');

CloudExecution _exec({bool available = false, String? reason, bool? github, bool? consent}) =>
    CloudExecution(
      known: true,
      cloudAvailable: available,
      reason: reason,
      githubConnected: github,
      consentRequired: consent,
    );

class _FakeConsent implements CloudConsentClient {
  _FakeConsent({this.placeholder = true, this.version = kCloudConsentNoticeVersion});

  final bool placeholder;
  final String version;
  final accepted = <String>[];

  CloudConsent get _state =>
      CloudConsent(accepted: false, currentVersion: version, noticeKey: 'k', noticeIsPlaceholder: placeholder);

  @override
  Future<CloudConsent> fetch() async => _state;

  @override
  Future<CloudConsent> accept(String noticeVersion) async {
    accepted.add(noticeVersion);
    return CloudConsent(
        accepted: true, currentVersion: version, noticeKey: 'k', noticeIsPlaceholder: placeholder);
  }

  @override
  Future<CloudConsent> withdraw() async => _state;
}

void main() {
  late Future<NewSessionRequest?> result;
  late int launches;
  late int agentFetches;

  setUp(() {
    SharedPreferences.setMockInitialValues({});
    launches = 0;
    agentFetches = 0;
  });

  /// Opens the sheet on a server whose agents answer [execution] (null: an older server, no block).
  Future<void> open(
    WidgetTester tester, {
    CloudExecution? execution,
    List<GithubRepository>? repos = const [],
    HostFolders folders = _computer,
    _FakeConsent? consent,
  }) async {
    tester.view.physicalSize = const Size(420, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(ProviderScope(
      retry: (_, _) => null,
      overrides: [
        hostFoldersProvider.overrideWith((ref) async => folders),
        engineerFolderAccountProvider.overrideWithValue('u1'),
        agentsProvider.overrideWith((ref) async {
          agentFetches++;
          return AgentList(const [], execution: execution ?? CloudExecution.unknown);
        }),
        githubRepositoriesProvider.overrideWith((ref) async => repos),
        githubAuthorizeLauncherProvider.overrideWithValue(() async {
          launches++;
          return (opened: true, url: 'https://github.test/x');
        }),
        if (consent != null) cloudConsentClientProvider.overrideWithValue(consent),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: Builder(
            builder: (context) => TextButton(
              onPressed: () => result = showNewSessionSheet(context),
              child: const Text('open'),
            ),
          ),
        ),
      ),
    ));
    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
  }

  Finder cloudRow() => find.widgetWithText(ListTile, _en.engineerWhereCloud);

  bool cloudEnabled(WidgetTester tester) => tester.widget<ListTile>(cloudRow()).enabled;

  testWidgets('an older server (no execution block) keeps today\'s greyed row and does not crash', (tester) async {
    await open(tester);
    expect(
      find.ancestor(of: find.text(_en.engineerWhereCloud), matching: find.byType(AuraUnavailable)),
      findsOneWidget,
    );
    expect(find.text(_en.engineerCloudNotOnServer), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('each refusal greys the row with the server\'s reason in words', (tester) async {
    for (final (code, words) in [
      ('engineer_not_entitled', _en.engineerCloudReasonNotEntitled),
      ('cloud_unavailable', _en.engineerCloudReasonUnavailable),
      ('sandbox_hours_exhausted', _en.engineerCloudReasonHours),
      ('sandbox_capacity', _en.engineerCloudReasonCapacity),
      ('a_code_from_a_newer_server', _en.engineerCloudReasonOther),
    ]) {
      await open(tester, execution: _exec(reason: code));
      expect(find.text(words), findsOneWidget, reason: code);
      expect(cloudEnabled(tester), isFalse, reason: code);
      await tester.tap(cloudRow(), warnIfMissed: false);
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('cloud-repo-list')), findsNothing, reason: code);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('GitHub not connected: greyed with the reason and a Connect GitHub action', (tester) async {
    await open(tester, execution: _exec(reason: 'github_not_connected', github: false));
    expect(find.text(_en.engineerCloudReasonGithub), findsOneWidget);
    expect(cloudEnabled(tester), isFalse);

    await tester.tap(find.byKey(const ValueKey('cloud-connect-github')));
    await tester.pumpAndSettle();
    expect(launches, 1, reason: 'the existing connect flow is used');

    final before = agentFetches;
    await tester.tap(find.byKey(const ValueKey('cloud-recheck')));
    await tester.pumpAndSettle();
    expect(agentFetches, greaterThan(before), reason: 'Check again asks the server again');
  });

  testWidgets('a plan without cloud sessions (Free) says which plans have them, and offers nothing to press',
      (tester) async {
    await open(tester, execution: _exec(reason: 'cloud_not_in_plan'));
    expect(find.text(_en.engineerCloudReasonPlan), findsOneWidget);
    expect(cloudEnabled(tester), isFalse);
  });

  testWidgets('consent needed: the row opens the notice; a placeholder notice cannot be agreed to', (tester) async {
    final consent = _FakeConsent(); // the server still calls its notice a placeholder
    await open(tester, execution: _exec(reason: 'cloud_consent_required', consent: true), consent: consent);
    expect(find.text(_en.engineerCloudReasonConsent), findsOneWidget);
    expect(cloudEnabled(tester), isTrue, reason: 'the sheet opens it');

    await tester.tap(cloudRow());
    await tester.pumpAndSettle();
    for (final point in cloudConsentPoints(_en)) {
      expect(find.text(point), findsOneWidget);
    }
    expect(find.text(_en.engineerCloudConsentPending), findsOneWidget);
    expect(tester.widget<AuraButton>(find.byKey(const ValueKey('cloud-consent-agree'))).onPressed, isNull);
    expect(consent.accepted, isEmpty);
  });

  testWidgets('consent: a notice the server requires a newer version of says update, not agree', (tester) async {
    final consent = _FakeConsent(placeholder: false, version: 'a-newer-version');
    await open(tester, execution: _exec(reason: 'cloud_consent_required'), consent: consent);
    await tester.tap(cloudRow());
    await tester.pumpAndSettle();
    expect(find.text(_en.engineerCloudConsentUpdate), findsOneWidget);
    expect(tester.widget<AuraButton>(find.byKey(const ValueKey('cloud-consent-agree'))).onPressed, isNull);
  });

  testWidgets('consent: once the server holds approved wording of the version the app carries, Agree records it',
      (tester) async {
    final consent = _FakeConsent(placeholder: false);
    await open(tester, execution: _exec(reason: 'cloud_consent_required'), consent: consent);
    await tester.tap(cloudRow());
    await tester.pumpAndSettle();
    final before = agentFetches;
    await tester.tap(find.byKey(const ValueKey('cloud-consent-agree')));
    await tester.pumpAndSettle();
    expect(consent.accepted, [kCloudConsentNoticeVersion]);
    expect(agentFetches, greaterThan(before), reason: 'the server is asked again whether cloud is open');
  });

  testWidgets('available: the row is enabled, lists repositories, and returns the chosen one', (tester) async {
    await open(tester, execution: _exec(available: true), repos: const [
      GithubRepository(fullName: 'acme/api', defaultBranch: 'main'),
      GithubRepository(fullName: 'acme/web', defaultBranch: 'main', private: true),
    ]);
    expect(cloudEnabled(tester), isTrue);
    await tester.tap(cloudRow());
    await tester.pumpAndSettle();
    expect(find.text('acme/api'), findsOneWidget);
    expect(find.text('/home/me/api'), findsNothing, reason: 'computer folders are not shown for a cloud session');

    await tester.enterText(find.byKey(_message), 'Add pagination');
    await tester.pump();
    expect(tester.widget<AuraButton>(find.byKey(_start)).onPressed, isNull, reason: 'a repository is needed');

    await tester.tap(find.text('acme/web'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(_start));
    await tester.tap(find.byKey(_start));
    await tester.pumpAndSettle();
    final request = await result;
    expect(request!.cloudRepo, 'acme/web');
    expect(request.workspaceRoot, isNull);
    expect(request.message, 'Add pagination');
  });

  testWidgets('available but the person\'s account has no repositories: says to install the GitHub App',
      (tester) async {
    await open(tester, execution: _exec(available: true), repos: const []);
    await tester.tap(cloudRow());
    await tester.pumpAndSettle();
    expect(find.text(_en.engineerCloudRepoEmpty), findsOneWidget);
    expect(find.byKey(const ValueKey('cloud-repo-recheck')), findsOneWidget);
  });

  testWidgets('available but GitHub reports no linked account: offers Connect GitHub', (tester) async {
    await open(tester, execution: _exec(available: true), repos: null);
    await tester.tap(cloudRow());
    await tester.pumpAndSettle();
    expect(find.text(_en.engineerCloudRepoNotConnected), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('cloud-repo-connect')));
    await tester.pumpAndSettle();
    expect(launches, 1);
  });

  testWidgets('the computer and no code paths are unchanged, and send no cloud repository', (tester) async {
    await open(tester, execution: _exec(available: true));
    await tester.enterText(find.byKey(_message), 'Fix the test');
    await tester.pump();
    await tester.ensureVisible(find.byKey(_start));
    await tester.tap(find.byKey(_start));
    await tester.pumpAndSettle();
    final request = await result;
    expect(request!.workspaceRoot, '/home/me/api');
    expect(request.cloudRepo, isNull);
  });

  test('every cloud string has an Arabic translation that is not the English one', () {
    final ar = AppLocalizationsAr();
    expect(ar.engineerCloudReasonHours, isNot(_en.engineerCloudReasonHours));
    final points = cloudConsentPoints(ar), english = cloudConsentPoints(_en);
    expect(points, hasLength(english.length));
    for (final (i, point) in points.indexed) {
      expect(point, isNot(english[i]));
    }
    expect(ar.engineerCloudReasonPlan, isNot(_en.engineerCloudReasonPlan));
    expect(ar.engineerCloudExistingSession('acme/api'), contains('acme/api'));
  });
}
