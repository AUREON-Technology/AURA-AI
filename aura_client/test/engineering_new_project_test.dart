// The New project composer (ADR-064, UX-01/02/09): spec with a counter, files of any type with a
// status each, the repository and base, where it runs -- sent to the analyst.

import 'dart:convert';
import 'dart:typed_data';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/files/file_details.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/cloud_execution.dart';
import 'package:aura_client/features/engineering/data/github_integration_repository.dart';
import 'package:aura_client/features/engineering/presentation/new_project_page.dart';
import 'package:aura_client/features/engineering/presentation/task_files.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _Token extends TokenManager {
  _Token(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt';
}

class _SignedIn extends AuthNotifier {
  @override
  Future<UserProfile?> build() async => UserProfile(id: 'user-1', email: 'a@example.com', displayName: 'A');

  @override
  Future<String?> getIdToken() async => null;
}

class _DirectApi extends AuraApiClient {
  _DirectApi(super.ref, this._client);
  final http.Client _client;

  @override
  Future<http.Response> request({
    required String method,
    required String path,
    Map<String, dynamic>? body,
    String? correlationId,
    Duration? timeout,
    String? idempotencyKey,
  }) async {
    final req = http.Request(method, Uri.parse('http://test.invalid$path'));
    if (idempotencyKey != null) req.headers['Idempotency-Key'] = idempotencyKey;
    if (body != null) req.body = jsonEncode(body);
    return http.Response.fromStream(await _client.send(req));
  }
}

class _Rig {
  final List<Map<String, dynamic>> submitted = [];
  final List<String> uploaded = [];
  List<(String, Uint8List)> picks = [];
  bool failUploads = false;

  /// What an upload throws instead of the generic failure, when set.
  Object? uploadError;

  /// `GET /capabilities`' `agent_tasks.max_attachment_bytes`; null answers without it (older server).
  int? attachmentLimit;

  /// `GET /runtime/status`'s `connected`; null answers 403 (no Engineer grant).
  bool? connected;

  /// `GET /agents`' `execution`: what the server says of the cloud for this person.
  CloudExecution cloud = const CloudExecution(known: true, cloudAvailable: true);

  /// `GET /engineering/consent`'s `accepted`; null answers 404 (the gate then lets it through).
  bool? consented;
  List<GithubRepository>? repos = const [GithubRepository(fullName: 'acme/app', defaultBranch: 'main')];

  http.Client client() => MockClient((request) async {
        if (request.method == 'GET' && request.url.path == '/api/v3/engineering/consent') {
          return consented == null
              ? http.Response('{"error":"not_found","message":"no route"}', 404)
              : http.Response(jsonEncode({
                  'accepted': consented, 'notice_version': consented! ? '2026-11-17' : null,
                  'current_version': '2026-11-17', 'accepted_at': null,
                }), 200);
        }
        if (request.method == 'GET' && request.url.path == '/api/v3/runtime/status') {
          return connected == null
              ? http.Response('{"error":"forbidden","message":"no"}', 403)
              : http.Response(jsonEncode({'connected': connected, 'device_id': null, 'connected_since': null}), 200);
        }
        if (request.method == 'GET' && request.url.path == '/api/v3/capabilities') {
          return http.Response(
            jsonEncode({
              if (attachmentLimit != null)
                'agent_tasks': {'max_attachment_bytes': attachmentLimit, if (anyType) 'any_type': true},
            }),
            200,
          );
        }
        if (request.method == 'POST' && request.url.path == '/api/v3/agents/tasks') {
          submitted.add(jsonDecode(request.body) as Map<String, dynamic>);
          return http.Response(
            jsonEncode({
              'task': {'id': 't9', 'goal': 'g', 'persona': 'analyst', 'status': 'queued', 'created_at': '2026-12-01T10:00:00Z'},
              'idempotent_replay': false,
            }),
            202,
          );
        }
        return http.Response('{"error":"not_found","message":"no route"}', 404);
      });

  bool anyType = false;

  /// What a server that says more about a file answers, by name; and what it says when asked again.
  Map<String, TaskAttachment> known = {};
  TaskAttachment? finished;

  Future<TaskAttachment> upload(String name, Uint8List bytes) async {
    uploaded.add(name);
    if (failUploads) throw Exception('offline');
    if (uploadError != null) throw uploadError!;
    if (known[name] case final file?) return file;
    final unreadable = name.endsWith('.png');
    return TaskAttachment(
      id: 'att-$name', name: name, bytes: bytes.length, kind: unreadable ? 'binary' : 'text',
      status: unreadable ? 'unreadable' : 'read',
    );
  }
}

Widget _app(_Rig rig, {Locale locale = const Locale('en')}) {
  final router = GoRouter(
    initialLocation: '/engineer-tasks/new',
    routes: [
      GoRoute(path: '/engineer-tasks/new', builder: (_, _) => const NewProjectPage()),
      GoRoute(path: '/engineer-tasks/:id', builder: (_, state) => Scaffold(body: Text('task ${state.pathParameters['id']}'))),
      GoRoute(path: '/engineer-remote-control', builder: (_, _) => const Scaffold(body: Text('computers page'))),
      GoRoute(path: '/github-connect', builder: (_, _) => const Scaffold(body: Text('connect page'))),
    ],
  );
  return ProviderScope(
    retry: (_, _) => null,
    overrides: [
      authProvider.overrideWith(_SignedIn.new),
      tokenManagerProvider.overrideWith((ref) => _Token(ref)),
      auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, rig.client())),
      projectFilePickerProvider.overrideWithValue(() async => rig.picks),
      taskAttachmentUploaderProvider.overrideWithValue(rig.upload),
      taskAttachmentReaderProvider.overrideWithValue((id) async => rig.finished!),
      githubRepositoriesProvider.overrideWith((ref) async => rig.repos),
      agentsProvider.overrideWith((ref) async => AgentList(const [], execution: rig.cloud)),
    ],
    child: MaterialApp.router(
      theme: AuraThemeV2.dark,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      locale: locale,
      routerConfig: router,
    ),
  );
}

/// The page's own list -- not a long text field's inner scroller.
final _pageScroll = find.descendant(of: find.byKey(const ValueKey('new-project-list')), matching: find.byType(Scrollable)).first;

Future<void> _tapKey(WidgetTester tester, String key) async {
  final finder = find.byKey(ValueKey(key));
  await tester.scrollUntilVisible(finder, 200, scrollable: _pageScroll);
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> _scrollTo(WidgetTester tester, Finder finder) async {
  await tester.scrollUntilVisible(finder, 200, scrollable: _pageScroll);
  await tester.pumpAndSettle();
}

AuraButton _submit(WidgetTester tester) => tester.widget<AuraButton>(find.byKey(const ValueKey('new-project-submit')));

/// Arabic at a small phone's width: any overflow fails the test (FlutterError), so scrolling the
/// whole page through checks every row in right-to-left.
Future<void> _arabicPhone(WidgetTester tester) async {
  tester.view.physicalSize = const Size(360, 740);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

Future<void> _scrollThrough(WidgetTester tester) async {
  for (var i = 0; i < 12 && find.byType(Scrollable).evaluate().isNotEmpty; i++) {
    await tester.drag(find.byType(Scrollable).first, const Offset(0, -300), warnIfMissed: false);
    await tester.pumpAndSettle();
  }
  final error = tester.takeException();
  expect(error, isNull, reason: error is FlutterError ? error.toStringDeep() : '$error');
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({}));

  testWidgets('files get a status each, including attached-but-unreadable', (tester) async {
    final rig = _Rig()..picks = [('spec.docx', Uint8List.fromList([1, 2])), ('mockup.png', Uint8List.fromList([3]))];
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await _tapKey(tester, 'new-project-attach');
    expect(rig.uploaded, ['spec.docx', 'mockup.png']);
    expect(tester.widget<Text>(find.byKey(const ValueKey('new-project-file-spec.docx-status'))).data, 'Read');
    expect(tester.widget<Text>(find.byKey(const ValueKey('new-project-file-mockup.png-status'))).data, 'Attached, not readable');
  });

  TaskAttachment known(String name, String status, Map<String, Object?> details, {String state = 'ready'}) =>
      TaskAttachment(
        id: 'att-$name', name: name, bytes: 3, kind: 'text', status: status, state: state,
        details: FileDetails.fromJson(details),
      );

  testWidgets('a file says what it is and how much was read (ADR-095)', (tester) async {
    final one = Uint8List.fromList([1]);
    final rig = _Rig()
      ..attachmentLimit = 25 * 1024 * 1024
      ..anyType = true
      ..picks = [('Suppliers.zip', one), ('Logo.fig', one), ('Old.xls', one)]
      ..known = {
        'Suppliers.zip': known('Suppliers.zip', 'partly_read',
            {'type': 'zip', 'family': 'archive', 'files': 23, 'files_read': 22, 'reason': 'members'}),
        'Logo.fig': known('Logo.fig', 'unreadable', {'type': 'fig', 'family': 'design', 'reason': 'unsupported'}),
        'Old.xls': known('Old.xls', 'read', {'type': 'xls', 'family': 'sheet', 'rows': 9}),
      };
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    expect(find.textContaining('Any file, up to 25 MB each.'), findsOneWidget);
    await _tapKey(tester, 'new-project-attach');
    String status(String name) => tester.widget<Text>(find.byKey(ValueKey('new-project-file-$name-status'))).data!;
    expect(status('Suppliers.zip'), 'Partly read: 1 by name only');
    expect(status('Logo.fig'), 'Name and details only');
    expect(status('Old.xls'), 'Read');
    expect(find.text('23 files'), findsOneWidget);
    expect(find.text('Figma design'), findsOneWidget);
    expect(find.text('Excel 97'), findsOneWidget);
  });

  testWidgets('a build waits for a file the server is still reading', (tester) async {
    final rig = _Rig()
      ..picks = [('Brief.m4a', Uint8List.fromList([1]))]
      ..known = {
        'Brief.m4a': known('Brief.m4a', 'unreadable',
            {'type': 'm4a', 'family': 'audio', 'progress_done': 2, 'progress_total': 9, 'progress_unit': 'minutes'},
            state: 'reading'),
      }
      ..finished = known('Brief.m4a', 'read', {'type': 'm4a', 'family': 'audio', 'seconds': 540});
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-project-spec')), 'Build what the recording asks for');
    await tester.ensureVisible(find.byKey(const ValueKey('new-project-attach')));
    await tester.tap(find.byKey(const ValueKey('new-project-attach')));
    await tester.pump();
    await tester.pump();
    final status = find.byKey(const ValueKey('new-project-file-Brief.m4a-status'));
    expect(tester.widget<Text>(status).data, 'Listened to 2 of 9 min…');
    await tester.pump(TaskFiles.pollEvery);
    await tester.pumpAndSettle();
    expect(tester.widget<Text>(status).data, 'Read');
    await _tapKey(tester, 'new-project-submit');
    expect(rig.submitted.single['attachments'], ['att-Brief.m4a']);
  });

  testWidgets('submit sends the spec, the attachments, the delivery and the analyst', (tester) async {
    final rig = _Rig()..picks = [('spec.md', Uint8List.fromList([1]))];
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-project-spec')), 'Build a todo API');
    await _tapKey(tester, 'new-project-attach');
    await _tapKey(tester, 'new-project-use-repo');
    await _tapKey(tester, 'new-project-repo');
    await tester.tap(find.text('acme/app').last);
    await tester.pumpAndSettle();
    await _scrollTo(tester, find.byKey(const ValueKey('new-project-base')));
    await tester.enterText(find.byKey(const ValueKey('new-project-base')), 'develop');
    await tester.pumpAndSettle();
    await _tapKey(tester, 'new-project-submit');
    expect(rig.submitted.single, containsPair('persona', 'analyst'));
    expect(rig.submitted.single['goal'], 'Build a todo API');
    expect(rig.submitted.single['attachments'], ['att-spec.md']);
    expect(rig.submitted.single['delivery'], {'target': 'cloud', 'repo': 'acme/app', 'base': 'develop'});
    expect(find.text('task t9'), findsOneWidget, reason: 'it opens the new task');
  });

  // The status call answers 403 here (no Engineer grant): unknown, so nothing is blocked.
  testWidgets('without a repository, desktop: the delivery is the folder', (tester) async {
    final rig = _Rig();
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-project-spec')), 'Build it');
    await _scrollTo(tester, find.text('This computer'));
    await tester.tap(find.text('This computer'));
    await tester.pumpAndSettle();
    final note = find.text('Without a repository, the files are written into your folder on this computer.');
    await _scrollTo(tester, note);
    expect(note, findsOneWidget);
    await _tapKey(tester, 'new-project-submit');
    expect(rig.submitted.single['delivery'], {'target': 'desktop'});
  });

  testWidgets('no computer connected: This computer is disabled, with the reason', (tester) async {
    final rig = _Rig()..connected = false;
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-project-spec')), 'Build it');
    final reason = find.byKey(const ValueKey('new-project-desktop-offline'));
    await _scrollTo(tester, reason);
    expect(find.textContaining('No computer is connected'), findsOneWidget);
    await tester.tap(find.text('This computer'));
    await tester.pumpAndSettle();
    await _tapKey(tester, 'new-project-submit');
    expect(rig.submitted.single['delivery'], {'target': 'cloud'});
  });

  testWidgets('cloud refused, computer connected: the build goes to the computer, and Cloud says why', (tester) async {
    final rig = _Rig()
      ..connected = true
      ..cloud = const CloudExecution(known: true, cloudAvailable: false, reason: 'cloud_not_in_plan');
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-project-spec')), 'Build it');
    await _scrollTo(tester, find.byKey(const ValueKey('new-project-cloud-refused')));
    expect(find.text('Cloud sessions come with Pro and Team'), findsOneWidget);
    await tester.tap(find.text('Cloud'));
    await tester.pumpAndSettle();
    await _tapKey(tester, 'new-project-submit');
    expect(rig.submitted.single['delivery'], {'target': 'desktop'});
  });

  testWidgets('nowhere to run: nothing is chosen, it cannot be sent, and it leads to connecting a computer',
      (tester) async {
    final rig = _Rig()
      ..connected = false
      ..cloud = const CloudExecution(known: true, cloudAvailable: false, reason: 'cloud_unavailable');
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-project-spec')), 'Build it');
    await tester.pumpAndSettle();
    final target = find.byKey(const ValueKey('new-project-target'));
    await _scrollTo(tester, target);
    expect(tester.widget<SegmentedButton<String>>(target).selected, isEmpty);
    await _scrollTo(tester, find.byKey(const ValueKey('new-project-submit')));
    expect(_submit(tester).onPressed, isNull);
    await _tapKey(tester, 'new-project-connect-computer');
    expect(find.text('computers page'), findsOneWidget);
    expect(rig.submitted, isEmpty);
  });

  testWidgets('cloud waiting on GitHub offers to connect it', (tester) async {
    final rig = _Rig()
      ..connected = false
      ..cloud = const CloudExecution(known: true, cloudAvailable: false, reason: 'github_not_connected');
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await _tapKey(tester, 'new-project-cloud-github');
    expect(find.text('connect page'), findsOneWidget);
  });

  testWidgets('a connected computer can be chosen, with no offline reason', (tester) async {
    final rig = _Rig()..connected = true;
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-project-spec')), 'Build it');
    await _scrollTo(tester, find.text('This computer'));
    expect(find.byKey(const ValueKey('new-project-desktop-offline')), findsNothing);
    await tester.tap(find.text('This computer'));
    await tester.pumpAndSettle();
    await _tapKey(tester, 'new-project-submit');
    expect(rig.submitted.single['delivery'], {'target': 'desktop'});
  });

  testWidgets('without the Engineer consent, submitting asks for it; Not now sends nothing', (tester) async {
    final rig = _Rig()..consented = false;
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-project-spec')), 'Build it');
    await _tapKey(tester, 'new-project-submit');
    expect(find.text('The Engineer uses Claude, by Anthropic'), findsOneWidget);
    await tester.tap(find.text('Not now'));
    await tester.pumpAndSettle();
    expect(rig.submitted, isEmpty, reason: 'the analyst can reach the Engineer\'s model');
  });

  testWidgets('with the consent current, submitting goes straight through', (tester) async {
    final rig = _Rig()..consented = true;
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-project-spec')), 'Build it');
    await _tapKey(tester, 'new-project-submit');
    expect(find.text('The Engineer uses Claude, by Anthropic'), findsNothing);
    expect(rig.submitted, hasLength(1));
  });

  testWidgets('not linked to GitHub shows Connect GitHub', (tester) async {
    final rig = _Rig()..repos = null;
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await _tapKey(tester, 'new-project-use-repo');
    await _tapKey(tester, 'new-project-connect-github');
    expect(find.text('connect page'), findsOneWidget);
  });

  testWidgets('over the limit the counter warns and submit is disabled', (tester) async {
    // A drag at the list's centre would land on the long text field and scroll its own text, so
    // the screen is made tall enough to hold the whole page instead.
    tester.view.physicalSize = const Size(800, 3000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final rig = _Rig();
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-project-spec')), 'x' * (kProjectSpecMaxChars + 1));
    await tester.pumpAndSettle();
    expect(find.text('The description is over the 32000-character limit.'), findsOneWidget);
    expect(_submit(tester).onPressed, isNull);
  });

  testWidgets('a bad base branch is named and blocks submit', (tester) async {
    final rig = _Rig();
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-project-spec')), 'ok');
    await _tapKey(tester, 'new-project-use-repo');
    await _tapKey(tester, 'new-project-repo');
    await tester.tap(find.text('acme/app').last);
    await tester.pumpAndSettle();
    await _scrollTo(tester, find.byKey(const ValueKey('new-project-base')));
    await tester.enterText(find.byKey(const ValueKey('new-project-base')), '-x..y');
    await tester.pumpAndSettle();
    expect(find.text('That is not a valid branch name.'), findsOneWidget);
    await _scrollTo(tester, find.byKey(const ValueKey('new-project-submit')));
    expect(_submit(tester).onPressed, isNull);
  });

  testWidgets('a failed upload can be retried, and submit waits for nothing uploading', (tester) async {
    final rig = _Rig()
      ..picks = [('notes.txt', Uint8List.fromList([1]))]
      ..failUploads = true;
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-project-spec')), 'Build it');
    await _tapKey(tester, 'new-project-attach');
    expect(tester.widget<Text>(find.byKey(const ValueKey('new-project-file-notes.txt-status'))).data, 'Upload failed');
    rig.failUploads = false;
    await tester.tap(find.byTooltip('Retry'));
    await tester.pumpAndSettle();
    expect(tester.widget<Text>(find.byKey(const ValueKey('new-project-file-notes.txt-status'))).data, 'Read');
    await _tapKey(tester, 'new-project-submit');
    expect(rig.submitted.single['attachments'], ['att-notes.txt']);
  });

  testWidgets('INT-001: a file over the advertised limit is not sent, and says why', (tester) async {
    final rig = _Rig()
      ..attachmentLimit = 2500000
      ..picks = [('big.zip', Uint8List(2500001))];
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await _tapKey(tester, 'new-project-attach');
    expect(rig.uploaded, isEmpty);
    expect(tester.widget<Text>(find.byKey(const ValueKey('new-project-file-big.zip-status'))).data, 'Upload failed');
    expect(
      tester.widget<Text>(find.byKey(const ValueKey('new-project-file-big.zip-error'))).data,
      contains('2.5 MB'),
    );
  });

  testWidgets('INT-001: a 413 from the edge names the limit the server advertised', (tester) async {
    final rig = _Rig()
      ..attachmentLimit = 25000000
      ..uploadError = const AuraApiError(error: 'unknown', message: 'Request Entity Too Large', retryable: false, statusCode: 413)
      ..picks = [('a.pdf', Uint8List.fromList([1]))];
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await _tapKey(tester, 'new-project-attach');
    expect(rig.uploaded, ['a.pdf']);
    expect(tester.widget<Text>(find.byKey(const ValueKey('new-project-file-a.pdf-error'))).data, contains('25 MB'));
  });

  testWidgets('INT-001: a 422 with limit_bytes reports that limit even when /capabilities did not', (tester) async {
    final rig = _Rig()
      ..uploadError = const AuraApiError(
        error: 'validation_error',
        message: 'the file is larger than the upload limit',
        retryable: false,
        statusCode: 422,
        details: {'limit_bytes': 1500000},
      )
      ..picks = [('a.pdf', Uint8List.fromList([1]))];
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await _tapKey(tester, 'new-project-attach');
    expect(tester.widget<Text>(find.byKey(const ValueKey('new-project-file-a.pdf-error'))).data, contains('1.5 MB'));
  });

  testWidgets('INT-001: any other failure shows its own reason, not a size message', (tester) async {
    final rig = _Rig()
      ..attachmentLimit = 25000000
      ..uploadError = const AuraApiError(error: 'unknown', message: 'boom', retryable: true, statusCode: 500)
      ..picks = [('a.pdf', Uint8List.fromList([1]))];
    await tester.pumpWidget(_app(rig));
    await tester.pumpAndSettle();
    await _tapKey(tester, 'new-project-attach');
    final error = tester.widget<Text>(find.byKey(const ValueKey('new-project-file-a.pdf-error'))).data!;
    expect(error, isNot(contains('MB')));
    expect(error, isNotEmpty);
  });

  testWidgets('UX-10: the composer fits an Arabic phone, with files and a repository', (tester) async {
    await _arabicPhone(tester);
    final rig = _Rig()
      ..connected = false
      ..picks = [('spec.pdf', Uint8List.fromList([1, 2, 3])), ('mockup.png', Uint8List.fromList([4]))];
    await tester.pumpWidget(_app(rig, locale: const Locale('ar')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('new-project-spec')), 'ابني تطبيق مهام');
    await _tapKey(tester, 'new-project-attach');
    await _tapKey(tester, 'new-project-use-repo');
    await _scrollThrough(tester);
  });
}
