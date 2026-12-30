// The box on the Code page: where the work goes, what is sent there, and what it asks for when
// something is missing. The place sheet and the repository sheet it opens are tested here too.

import 'dart:typed_data';

import 'package:aura_client/core/ai/chat_repo_choice.dart';
import 'package:aura_client/core/ai/engineer/engineer_consent_repository.dart';
import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/features/chat/data/engineer_remote_folder.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/cloud_execution.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/features/engineering/data/code_start.dart';
import 'package:aura_client/features/engineering/data/github_integration_repository.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/features/engineering/presentation/cloud_consent_sheet.dart';
import 'package:aura_client/features/engineering/presentation/cloud_session_page.dart' show CloudSessionStart;
import 'package:aura_client/features/engineering/presentation/code_box.dart';
import 'package:aura_client/features/engineering/presentation/task_files.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));
final AppLocalizations _ar = lookupAppLocalizations(const Locale('ar'));

const _computer = HostFolders(
  connected: true,
  remoteControl: true,
  roots: [
    HostFolder(path: '/home/me/api', trusted: true, isGit: true),
    HostFolder(path: '/home/me/notes', trusted: true, isGit: false),
  ],
);
const _off = HostFolders(connected: false);

PairedComputers _pc({required bool online}) =>
    PairedComputers(computers: [PairedComputer(linkId: 'L1', name: 'Office PC', online: online)]);

CloudExecution _cloud({bool available = false, String? reason}) =>
    CloudExecution(known: true, cloudAvailable: available, reason: reason);

class _Tasks extends Fake implements AgentTaskRepository {
  final sent = <Map<String, dynamic>>[];
  Object? refusal;

  @override
  Future<AgentTaskAccepted> submit({
    required String goal,
    required String clientRequestId,
    String? persona,
    String? priority,
    List<String> attachments = const [],
    Map<String, dynamic>? delivery,
    String? workspaceRoot,
    bool desktopTaskIsolation = false,
  }) async {
    if (refusal case final Object no) throw no;
    sent.add({
      'goal': goal,
      'persona': persona,
      'attachments': attachments,
      'delivery': delivery,
      'folder': workspaceRoot,
      'isolated': desktopTaskIsolation,
    });
    return AgentTaskAccepted(
      task: AgentTask(id: 't1', goal: goal, persona: 'analyst', status: 'queued', createdAt: DateTime(2026, 12, 30)),
      idempotentReplay: false,
    );
  }
}

class _Sessions extends Fake implements CloudSessionsClient {
  _Sessions({this.created = true, this.refusal});

  final bool created;
  final Object? refusal;
  final repos = <String>[];

  @override
  Future<CloudSession> create(String repo, {String title = ''}) async {
    if (refusal case final Object no) throw no;
    repos.add(repo);
    return CloudSession(sessionId: 'c1', repo: repo, status: 'done', created: created);
  }
}

class _Agreed extends EngineerConsentNotifier {
  @override
  Future<EngineerConsent> build() async => const EngineerConsent(
      accepted: true, currentVersion: kEngineerConsentNoticeVersion, noticeVersion: kEngineerConsentNoticeVersion);
}

class _Consent implements CloudConsentClient {
  _Consent({this.placeholder = false, this.version = kCloudConsentNoticeVersion});

  final bool placeholder;
  final String version;
  final accepted = <String>[];

  CloudConsent _state(bool yes) =>
      CloudConsent(accepted: yes, currentVersion: version, noticeKey: 'k', noticeIsPlaceholder: placeholder);

  @override
  Future<CloudConsent> fetch() async => _state(false);

  @override
  Future<CloudConsent> accept(String noticeVersion) async {
    accepted.add(noticeVersion);
    return _state(true);
  }

  @override
  Future<CloudConsent> withdraw() async => _state(false);
}

void main() {
  late List<(String, NewSessionRequest)> opened;
  late _Tasks tasks;
  late _Sessions sessions;
  late HostFolders? answer;
  late int asked;
  late int agentFetches;
  late ProviderContainer container;

  setUp(() {
    SharedPreferences.setMockInitialValues({});
    opened = [];
    tasks = _Tasks();
    sessions = _Sessions();
    asked = 0;
    agentFetches = 0;
  });

  Future<void> open(
    WidgetTester tester, {
    HostFolders? folders = _computer,
    PairedComputers? paired,
    CloudExecution cloud = CloudExecution.unknown,
    List<GithubRepository>? repos = const [
      GithubRepository(fullName: 'acme/shop', defaultBranch: 'main'),
      GithubRepository(fullName: 'acme/web', defaultBranch: 'main', private: true),
    ],
    _Consent? consent,
    List<(String, Uint8List)> picks = const [],
    Locale locale = const Locale('en'),
    double width = 420,
  }) async {
    answer = folders;
    tester.view.physicalSize = Size(width, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final router = GoRouter(routes: [
      GoRoute(
        path: '/',
        builder: (_, _) => Scaffold(
          body: Column(children: [const Spacer(), CodeBox(onOpen: (id, start) => opened.add((id, start)))]),
        ),
      ),
      for (final path in ['/engineer-tasks/:id', '/engineer-cloud-session/:id', '/github-connect', '/engineer-remote-control'])
        GoRoute(
          path: path,
          builder: (_, state) => Scaffold(
            appBar: AppBar(),
            body: Column(children: [
              Text('at ${state.uri.path}'),
              if (state.extra case final CloudSessionStart start) Text('sends ${start.send}: ${start.message}'),
            ]),
          ),
        ),
    ]);
    addTearDown(router.dispose);
    await tester.pumpWidget(ProviderScope(
      retry: (_, _) => null,
      overrides: [
        hostFoldersProvider.overrideWith((ref) async {
          asked++;
          return answer ?? (throw StateError('unreachable'));
        }),
        pairedComputersProvider.overrideWith((ref) async => paired ?? _pc(online: true)),
        engineerFolderAccountProvider.overrideWithValue('u1'),
        agentsProvider.overrideWith((ref) async {
          agentFetches++;
          return AgentList(const [], execution: cloud);
        }),
        githubRepositoriesProvider.overrideWith((ref) async => repos),
        agentTaskRepositoryProvider.overrideWithValue(tasks),
        agentTasksProvider.overrideWith((ref) async => const []),
        cloudSessionsClientProvider.overrideWithValue(sessions),
        engineerConsentProvider.overrideWith(_Agreed.new),
        projectFilePickerProvider.overrideWithValue(() async => picks),
        taskAttachmentLimitProvider.overrideWith((ref) async => null),
        taskAttachmentUploaderProvider.overrideWithValue((name, bytes) async =>
            TaskAttachment(id: 'up-$name', name: name, bytes: bytes.length, kind: 'text', status: 'ready')),
        if (consent != null) cloudConsentClientProvider.overrideWithValue(consent),
      ],
      child: MaterialApp.router(
        theme: AuraThemeV2.light,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    ));
    await tester.pumpAndSettle();
    container = ProviderScope.containerOf(tester.element(find.byType(CodeBox)));
  }

  Finder key(String name) => find.byKey(ValueKey(name));

  Future<void> tap(WidgetTester tester, Finder what) async {
    await tester.ensureVisible(what);
    await tester.tap(what);
    await tester.pumpAndSettle();
  }

  Future<void> write(WidgetTester tester, String text) async {
    await tester.enterText(find.descendant(of: key('code-box'), matching: find.byType(TextField)), text);
    await tester.pumpAndSettle();
  }

  Future<void> send(WidgetTester tester) => tap(tester, find.byIcon(Icons.arrow_upward));

  String typed(WidgetTester tester) => tester
      .widget<TextField>(find.descendant(of: key('code-box'), matching: find.byType(TextField)))
      .controller!
      .text;

  Future<void> pickPlace(WidgetTester tester, String place) async {
    await tap(tester, key('code-place-pill'));
    await tap(tester, key('code-place-$place'));
  }

  group('sending', () {
    testWidgets('a ready computer is the place until the person picks another, and gets the folder', (tester) async {
      await open(tester);
      expect(find.descendant(of: key('code-place-pill'), matching: find.text('api')), findsOneWidget);
      expect(key('code-repo-pill'), findsNothing, reason: 'the folder says what it works on');

      await write(tester, '  Fix the login test  ');
      await send(tester);

      final (id, start) = opened.single;
      expect(id, startsWith('session_'));
      expect(start.message, 'Fix the login test');
      expect(start.workspaceRoot, '/home/me/api');
      expect(typed(tester), isEmpty);
      expect(container.read(codeDraftIdProvider), isNot(id), reason: 'the next session is another one');
    });

    testWidgets('with no computer it goes to GitHub, and asks for the repository first', (tester) async {
      await open(tester, folders: _off);
      expect(find.descendant(of: key('code-place-pill'), matching: find.text(_en.codePlaceGithub)), findsOneWidget);
      await write(tester, 'Add a health check');
      await send(tester);
      expect(opened, isEmpty);
      expect(key('code-repo-sheet'), findsOneWidget);
      expect(typed(tester), 'Add a health check', reason: 'the text waits');

      await tap(tester, find.text('acme/shop'));
      expect(find.descendant(of: key('code-repo-pill'), matching: find.text('shop')), findsOneWidget);
      await send(tester);
      final (id, start) = opened.single;
      expect(start.workspaceRoot, isNull);
      expect(container.read(chatRepoChoiceProvider(id)), 'acme/shop', reason: 'the session works in it');
    });

    testWidgets('an empty box has no send', (tester) async {
      await open(tester);
      await write(tester, '   ');
      expect(find.byIcon(Icons.arrow_upward), findsNothing);
      expect(opened, isEmpty);
    });

    testWidgets('a picked computer that has gone is not replaced by another place without a word', (tester) async {
      SharedPreferences.setMockInitialValues({'code_start.u1.place': 'desktop'});
      await open(tester, folders: _off);
      await write(tester, 'Hello');
      await send(tester);
      expect(opened, isEmpty);
      expect(key('code-place-sheet'), findsOneWidget);
      expect(key('code-place-computer-step'), findsOneWidget);
      expect(typed(tester), 'Hello');
    });

    testWidgets('the cloud: makes the session and sends the first message there', (tester) async {
      await open(tester, cloud: _cloud(available: true));
      await pickPlace(tester, 'cloud');
      expect(key('code-repo-sheet'), findsOneWidget, reason: 'a cloud session works on a repository');
      await tap(tester, find.text('acme/web'));
      await write(tester, 'Add pagination');
      await send(tester);

      expect(sessions.repos, ['acme/web']);
      expect(find.text('at /engineer-cloud-session/c1'), findsOneWidget);
      expect(find.text('sends true: Add pagination'), findsOneWidget);
    });

    testWidgets('the cloud: a repository that already has a session opens it with the message unsent', (tester) async {
      sessions = _Sessions(created: false);
      await open(tester, cloud: _cloud(available: true));
      await pickPlace(tester, 'cloud');
      await tap(tester, find.text('acme/web'));
      await write(tester, 'Add pagination');
      await send(tester);
      expect(find.text('sends false: Add pagination'), findsOneWidget);
      expect(find.text(_en.engineerCloudExistingSession('acme/web')), findsOneWidget);
    });

    testWidgets('the cloud: a refusal is said and the text stays', (tester) async {
      sessions = _Sessions(refusal: const AuraApiError(statusCode: 409, error: 'sandbox_hours_exhausted', message: 'no', retryable: false));
      await open(tester, cloud: _cloud(available: true));
      await pickPlace(tester, 'cloud');
      await tap(tester, find.text('acme/web'));
      await write(tester, 'Add pagination');
      await send(tester);
      expect(find.byType(SnackBar), findsOneWidget);
      expect(typed(tester), 'Add pagination');
    });

    testWidgets('the place, the repository and the plan switch are remembered for the account', (tester) async {
      await open(tester);
      await pickPlace(tester, 'github');
      await tap(tester, find.text('acme/shop'));
      await tap(tester, key('code-place-pill'));
      await tap(tester, key('code-plan-first'));
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('code_start.u1.place'), 'github');
      expect(prefs.getString('code_start.u1.repo'), 'acme/shop');
      expect(prefs.getBool('code_start.u1.plan'), isTrue);
    });

    testWidgets('what was typed is still there after the page is left and opened again', (tester) async {
      await open(tester);
      await write(tester, 'Half a thought');
      final router = GoRouter.of(tester.element(find.byType(CodeBox)));
      router.go('/engineer-remote-control');
      await tester.pumpAndSettle();
      router.go('/');
      await tester.pumpAndSettle();
      expect(typed(tester), 'Half a thought');
    });
  });

  group('show me the plan first', () {
    Future<void> planOn(WidgetTester tester) async {
      await tap(tester, key('code-place-pill'));
      await tap(tester, key('code-plan-first'));
      await tester.tapAt(const Offset(10, 10));
      await tester.pumpAndSettle();
      expect(find.text(_en.codeBoxPlanHint), findsOneWidget);
    }

    testWidgets('on the computer: a build that plans first, in its own copy of the folder', (tester) async {
      await open(tester);
      await planOn(tester);
      await write(tester, 'Build a todo service');
      await send(tester);

      expect(opened, isEmpty);
      expect(tasks.sent.single, {
        'goal': 'Build a todo service',
        'persona': 'analyst',
        'attachments': <String>[],
        'delivery': {'target': 'desktop'},
        'folder': '/home/me/api',
        'isolated': true,
      });
      expect(find.text('at /engineer-tasks/t1'), findsOneWidget);
    });

    testWidgets('a folder without git has no copy to work in', (tester) async {
      SharedPreferences.setMockInitialValues({EngineerRemoteFolderChoice.keyFor('u1'): '/home/me/notes'});
      await open(tester);
      await planOn(tester);
      await write(tester, 'Tidy up');
      await send(tester);
      expect(tasks.sent.single['folder'], '/home/me/notes');
      expect(tasks.sent.single['isolated'], isFalse);
    });

    testWidgets('on GitHub: names the repository, and never a folder of the computer', (tester) async {
      await open(tester);
      await planOn(tester);
      await pickPlace(tester, 'github');
      await tap(tester, find.text('acme/shop'));
      await write(tester, 'Add a health check');
      await send(tester);
      expect(tasks.sent.single['delivery'], {'target': 'github', 'repo': 'acme/shop'});
      expect(tasks.sent.single['folder'], isNull);
      expect(tasks.sent.single['isolated'], isFalse);
    });

    testWidgets('in the cloud it may start from nothing', (tester) async {
      await open(tester, cloud: _cloud(available: true));
      await planOn(tester);
      await pickPlace(tester, 'cloud');
      expect(key('code-repo-sheet'), findsNothing);
      await write(tester, 'Build a todo service');
      await send(tester);
      expect(tasks.sent.single['delivery'], {'target': 'cloud'});
    });

    testWidgets('files added go with it, and a photo picked before the switch becomes one', (tester) async {
      await open(tester, picks: [('spec.md', Uint8List.fromList([1, 2]))]);
      container.read(pendingChatImagesProvider(container.read(codeDraftIdProvider)).notifier).add(
            ChatImageAttachment(bytes: Uint8List.fromList([3]), name: 'sketch.png'),
            const VisionCapabilities(enabled: true, available: true, maxImages: 4, maxImageBytes: 0),
          );
      await planOn(tester);
      expect(find.text('sketch.png'), findsOneWidget);
      expect(container.read(pendingChatImagesProvider(container.read(codeDraftIdProvider))), isEmpty);
      await tap(tester, key('code-attach'));
      await write(tester, 'Build it like this');
      await send(tester);
      expect(tasks.sent.single['attachments'], ['up-sketch.png', 'up-spec.md']);
    });

    testWidgets('files with the switch turned off again are not dropped silently', (tester) async {
      await open(tester, picks: [('spec.md', Uint8List.fromList([1, 2]))]);
      await planOn(tester);
      await tap(tester, key('code-attach'));
      container.read(codeStartProvider.notifier).setPlanFirst(false);
      await write(tester, 'Build it like this');
      await send(tester);
      expect(opened, isEmpty);
      expect(find.text(_en.codeFilesNeedPlan), findsOneWidget);
    });

    testWidgets('a refusal says why and keeps the text', (tester) async {
      tasks.refusal = const AuraApiError(statusCode: 500, error: 'x', message: 'no', retryable: false);
      await open(tester);
      await planOn(tester);
      await write(tester, 'Build a todo service');
      await send(tester);
      expect(find.byType(SnackBar), findsOneWidget);
      expect(typed(tester), 'Build a todo service');
    });
  });

  group('where should it work?', () {
    testWidgets('one status for the computer with the step that is left, in both languages', (tester) async {
      for (final (locale, l10n) in [(const Locale('en'), _en), (const Locale('ar'), _ar)]) {
        for (final (folders, online, status, step) in [
          (_off, true, l10n.engineerComputerFileAccessOff, l10n.engineerComputerStepStart),
          (
            const HostFolders(connected: true, remoteControl: false),
            true,
            l10n.engineerComputerControlOff,
            l10n.engineerComputerStepControl,
          ),
          (
            const HostFolders(connected: true, remoteControl: true),
            true,
            l10n.engineerComputerNoFolder,
            l10n.engineerComputerStepFolder,
          ),
          (_off, false, l10n.engineerComputerIsOffline, l10n.engineerComputerStepOpen),
        ]) {
          await open(tester, folders: folders, paired: _pc(online: online), locale: locale, width: 320);
          await tap(tester, key('code-place-pill'));
          expect(find.text('Office PC'), findsOneWidget);
          expect(find.text(status), findsOneWidget, reason: status);
          expect(find.text(step), findsNothing, reason: 'the step shows on Set up');
          await tap(tester, key('code-place-set-up'));
          expect(find.text(step), findsOneWidget, reason: status);
          expect(tester.takeException(), isNull);
          await tester.pumpWidget(const SizedBox());
        }
      }
    });

    testWidgets('several shared folders: the folder is the pick', (tester) async {
      await open(tester);
      await tap(tester, key('code-place-pill'));
      expect(find.text(_en.engineerComputerReady), findsOneWidget);
      await tap(tester, key('code-place-folder-/home/me/notes'));
      expect(find.descendant(of: key('code-place-pill'), matching: find.text('notes')), findsOneWidget);
      await write(tester, 'Tidy up');
      await send(tester);
      expect(opened.single.$2.workspaceRoot, '/home/me/notes');
    });

    testWidgets('Check again finds the computer ready', (tester) async {
      await open(tester, folders: _off);
      await tap(tester, key('code-place-pill'));
      final before = asked;
      await tap(tester, key('code-place-set-up'));
      answer = _computer;
      await tap(tester, key('code-place-check-again'));
      expect(asked, before + 1);
      expect(find.text(_en.engineerComputerReady), findsOneWidget);
      expect(key('code-place-computer-step'), findsNothing);
    });

    testWidgets('the sheet asks the computer again each time it opens', (tester) async {
      await open(tester);
      final before = asked;
      await tap(tester, key('code-place-pill'));
      expect(asked, before + 1);
    });

    testWidgets('a check that cannot reach the server says so', (tester) async {
      await open(tester, folders: null);
      await tap(tester, key('code-place-pill'));
      expect(find.text(_en.engineerDesktopCheckFailed), findsOneWidget);
    });

    testWidgets('no computer yet: offers to pair one', (tester) async {
      await open(tester, folders: _off, paired: const PairedComputers(computers: []));
      await tap(tester, key('code-place-pill'));
      expect(find.text(_en.engineerComputerNonePaired), findsOneWidget);
      await tap(tester, key('code-place-set-up'));
      await tap(tester, key('code-place-pair'));
      expect(find.text('at /engineer-remote-control'), findsOneWidget);
    });

    testWidgets('the cloud says it is coming when it is not open here, and cannot be picked', (tester) async {
      for (final cloud in [CloudExecution.unknown, _cloud(reason: 'cloud_unavailable')]) {
        await open(tester, cloud: cloud);
        await tap(tester, key('code-place-pill'));
        expect(find.text(_en.codePlaceCloudSoon), findsOneWidget);
        await tap(tester, key('code-place-cloud'));
        expect(key('code-place-sheet'), findsOneWidget);
        await tester.pumpWidget(const SizedBox());
      }
    });

    testWidgets('each refusal of the cloud is said in words', (tester) async {
      for (final (code, words) in [
        ('engineer_not_entitled', _en.engineerCloudReasonNotEntitled),
        ('sandbox_hours_exhausted', _en.engineerCloudReasonHours),
        ('sandbox_capacity', _en.engineerCloudReasonCapacity),
        ('cloud_not_in_plan', _en.engineerCloudReasonPlan),
        ('a_code_from_a_newer_server', _en.engineerCloudReasonOther),
      ]) {
        await open(tester, cloud: _cloud(reason: code));
        await tap(tester, key('code-place-pill'));
        expect(find.text(words), findsOneWidget, reason: code);
        await tap(tester, key('code-place-cloud'));
        expect(key('code-place-sheet'), findsOneWidget, reason: code);
        await tester.pumpWidget(const SizedBox());
      }
    });

    testWidgets('the cloud needs GitHub: connects it, then asks the server again', (tester) async {
      await open(tester, cloud: _cloud(reason: 'github_not_connected'));
      await tap(tester, key('code-place-pill'));
      expect(find.text(_en.engineerCloudReasonGithub), findsOneWidget);
      await tap(tester, key('cloud-connect-github'));
      expect(find.text('at /github-connect'), findsOneWidget);
      final before = agentFetches;
      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(agentFetches, greaterThan(before));
    });

    testWidgets('the cloud notice: a placeholder and a newer version cannot be agreed to', (tester) async {
      for (final (consent, words) in [
        (_Consent(placeholder: true), _en.engineerCloudConsentPending),
        (_Consent(version: 'a-newer-version'), _en.engineerCloudConsentUpdate),
      ]) {
        await open(tester, cloud: _cloud(reason: 'cloud_consent_required'), consent: consent);
        await pickPlace(tester, 'cloud');
        expect(find.text(words), findsOneWidget);
        expect(tester.widget<AuraButton>(key('cloud-consent-agree')).onPressed, isNull);
        expect(consent.accepted, isEmpty);
        await tester.pumpWidget(const SizedBox());
      }
    });

    testWidgets('the cloud notice: agreeing records it and picks the cloud', (tester) async {
      final consent = _Consent();
      await open(tester, cloud: _cloud(reason: 'cloud_consent_required'), consent: consent);
      await pickPlace(tester, 'cloud');
      for (final point in cloudConsentPoints(_en)) {
        expect(find.text(point), findsOneWidget);
      }
      await tap(tester, key('cloud-consent-agree'));
      expect(consent.accepted, [kCloudConsentNoticeVersion]);
      expect(container.read(codeStartProvider).place, CodePlace.cloud);
    });

    testWidgets('no repositories, and no linked GitHub, each say what to do', (tester) async {
      await open(tester, folders: _off, repos: const []);
      await tap(tester, key('code-repo-pill'));
      expect(find.text(_en.engineerCloudRepoEmpty), findsOneWidget);
      await tester.pumpWidget(const SizedBox());

      await open(tester, folders: _off, repos: null);
      await tap(tester, key('code-repo-pill'));
      expect(find.text(_en.engineerCloudRepoNotConnected), findsOneWidget);
      expect(key('cloud-repo-connect'), findsOneWidget);
    });
  });

  test('a turn says where it works; the desktop app and other agents leave it to the server', () {
    expect(turnPlace(agentId: 'engineer', workspaceRoot: '/home/me/api', repo: 'acme/shop'), 'desktop');
    expect(turnPlace(agentId: 'engineer', repo: 'acme/shop'), 'github');
    expect(turnPlace(agentId: 'engineer'), isNull);
    expect(turnPlace(agentId: 'orchestrator', repo: 'acme/shop'), isNull);
    expect(turnPlace(agentId: 'engineer', workspaceRoot: '/home/me/api', desktopApp: true), isNull);
  });

  test('every cloud string has an Arabic translation that is not the English one', () {
    final points = cloudConsentPoints(_ar), english = cloudConsentPoints(_en);
    expect(points, hasLength(english.length));
    for (final (i, point) in points.indexed) {
      expect(point, isNot(english[i]));
    }
    expect(_ar.engineerCloudReasonHours, isNot(_en.engineerCloudReasonHours));
    expect(_ar.engineerCloudReasonPlan, isNot(_en.engineerCloudReasonPlan));
    expect(_ar.engineerCloudExistingSession('acme/api'), contains('acme/api'));
  });
}
