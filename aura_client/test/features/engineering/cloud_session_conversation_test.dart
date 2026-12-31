// The one-screen Code session in the cloud: the conversation the server kept, joining a turn that is
// already running, adding to it or queueing for after it, and the result card.
import 'dart:async';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/chat/data/session_steer.dart';
import 'package:aura_client/features/chat/presentation/chat_message_queue.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/features/engineering/presentation/cloud_session_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));
final AppLocalizations _ar = lookupAppLocalizations(const Locale('ar'));

const _editStep = {
  'step_id': 's1', 'tool': 'edit_file', 'status': 'succeeded', 'title': 'Editing server.js',
  'path': 'server.js', 'added': 9, 'removed': 2,
  'blocks': [
    {'type': 'diff', 'path': 'server.js', 'added': 9, 'removed': 2, 'diff': '@@ -1 +1 @@\n-a\n+b'},
  ],
};
const _testStep = {
  'step_id': 's2', 'tool': 'run_command', 'status': 'succeeded', 'title': 'Running npm test',
  'blocks': [
    {'type': 'test', 'passed': 44, 'failed': 0, 'summary': '44 passed', 'command': 'npm test', 'exit_code': 0},
  ],
};

List<Map<String, dynamic>> _turn(String run, String message, String reply, {Map<String, dynamic> more = const {}}) => [
      {'id': '$run:message', 'kind': 'message', 'run_id': run, 'text': message},
      {'id': '$run:reply', 'kind': 'reply', 'run_id': run, 'text': reply, 'status': 'done', 'steps': <Object>[], ...more},
    ];

class _Sessions implements CloudSessionsClient {
  _Sessions(this.session);

  CloudSession session;
  int reads = 0;

  @override
  Future<CloudSession> get(String id) async {
    reads++;
    return session;
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _NoApprovals implements CloudApprovalsClient {
  @override
  Future<List<CloudApproval>> list(String sessionId) async => const [];

  @override
  Future<void> reject(String sessionId, String approvalId) => throw UnimplementedError();
}

/// Runs whose pages the test hands over one at a time: `events` waits until there is one.
class _Runs implements CloudRunsClient {
  final started = <String>[];
  final startErrors = <Object>[];
  final after = <(String, int)>[];
  final stops = <String>[];
  final _pages = <CloudRunPage>[];
  Completer<void> _arrived = Completer<void>();

  void send(List<(String, Map<String, dynamic>)> frames, {String status = 'running'}) {
    final from = _seq;
    _seq += frames.length;
    _pages.add(CloudRunPage(
      status: status,
      frames: [
        for (final (i, f) in frames.indexed) CloudRunFrame(seq: from + i + 1, type: f.$1, data: f.$2),
      ],
      lastSeq: _seq,
      gap: false,
      done: status != 'running',
    ));
    if (!_arrived.isCompleted) _arrived.complete();
  }

  int _seq = 0;

  @override
  Future<CloudRun> start({required String sessionId, required String message, List<String> approvalIds = const []}) async {
    if (startErrors.isNotEmpty) throw startErrors.removeAt(0);
    started.add(message);
    _seq = 0;
    return CloudRun('new${started.length}');
  }

  @override
  Future<CloudRunPage> events(String runId, {int after = 0, Duration wait = CloudRunsClient.pollWait}) async {
    this.after.add((runId, after));
    while (_pages.isEmpty) {
      await _arrived.future;
      _arrived = Completer<void>();
    }
    return _pages.removeAt(0);
  }

  @override
  Future<String> stop(String runId) async {
    stops.add(runId);
    return 'stopped';
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _Steer implements SteerClient {
  final sent = <(String, String, String)>[];
  bool reached = true;
  Object? error;

  @override
  Future<bool> steer({required String sessionId, required String id, required String text}) async {
    sent.add((sessionId, id, text));
    if (error != null) throw error!;
    return reached;
  }

  final stopped = <(String, String)>[];

  @override
  Future<void> stopPart({required String sessionId, required String stepId}) async => stopped.add((sessionId, stepId));
}

/// The follower waits between frames of its own, so one settled frame is not the end of it.
Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 6; i++) {
    await tester.pump(const Duration(milliseconds: 10));
  }
  await tester.pumpAndSettle();
}

void main() {
  late _Runs runs;
  late _Steer steer;
  late ProviderContainer container;

  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  CloudSession session({List<Map<String, dynamic>> events = const [], String? running, String text = '', String status = 'done'}) =>
      CloudSession(
        sessionId: 's1', repo: 'acme/api', status: running == null ? status : 'running', text: text, events: events,
        run: running == null ? null : CloudSessionRun(runId: running, status: 'running'),
      );

  Future<_Sessions> open(WidgetTester tester, CloudSession record, {String locale = 'en', Size size = const Size(420, 900)}) async {
    // Made in the test's own clock, which a completer made in setUp would not follow.
    runs = _Runs();
    steer = _Steer();
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final sessions = _Sessions(record);
    container = ProviderContainer(retry: (_, _) => null, overrides: [
      cloudSessionsClientProvider.overrideWithValue(sessions),
      cloudRunsClientProvider.overrideWithValue(runs),
      cloudApprovalsClientProvider.overrideWithValue(_NoApprovals()),
      steerClientProvider.overrideWithValue(steer),
    ]);
    addTearDown(container.dispose);
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp.router(
        theme: AuraThemeV2.light,
        locale: Locale(locale),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: GoRouter(routes: [
          GoRoute(path: '/', builder: (_, _) => const CloudSessionPage(sessionId: 's1', pollGap: Duration.zero)),
          GoRoute(
            path: '/engineer-cloud-files/:id',
            builder: (_, state) => Scaffold(body: Text('files of ${state.pathParameters['id']}')),
          ),
        ]),
      ),
    ));
    await settle(tester);
    return sessions;
  }

  Finder key(String k) => find.byKey(ValueKey(k));
  Future<void> type(WidgetTester tester, String text) async {
    await tester.enterText(key('cloud-message'), text);
    await tester.pump();
  }

  QueuedChatMessage? queued() => container.read(chatMessageQueueProvider('s1'));

  group('the conversation the server kept', () {
    testWidgets('is shown again, oldest first, with formatted replies, results and errors', (tester) async {
      await open(tester, session(events: [
        ..._turn('r1', 'Add pagination', '## Done\nIt takes a `limit` now.', more: {
          'steps': [_editStep, _testStep], 'steered': ['Use a cursor'],
          'context': {'used': 380, 'budget': 1000},
        }),
        ..._turn('r2', 'And /orders', '', more: {'status': 'failed', 'error': 'The model is busy'}),
      ]));

      expect(find.text('Add pagination'), findsOneWidget);
      expect(find.textContaining('Done', findRichText: true), findsWidgets);
      expect(find.textContaining('##', findRichText: true), findsNothing, reason: 'formatted, not raw marks');
      expect(find.text('Use a cursor'), findsOneWidget);
      expect(find.text(_en.codeSteered), findsOneWidget);
      expect(find.text(_en.chatFilesChangedCount(1)), findsOneWidget);
      expect(find.text(_en.codeTestsPassed(44)), findsOneWidget);
      expect(find.text('The model is busy'), findsOneWidget);
      expect(tester.getTopLeft(find.text('Add pagination')).dy, lessThan(tester.getTopLeft(find.text('And /orders')).dy));
      expect(find.text('38%'), findsOneWidget, reason: 'the last reply that said how full its context was');
      expect(runs.after, isEmpty, reason: 'nothing runs, so nothing is followed');
      expect(find.byKey(const Key('code-place-cloud')), findsOneWidget);
    });

    testWidgets('says when older messages are gone, and when a turn ended with nothing or was stopped', (tester) async {
      final events = [
        ..._turn('r1', 'one', ''),
        ..._turn('r2', 'two', 'Half', more: {'status': 'stopped', 'partial': true}),
      ];
      events[0]['trimmed'] = true;
      await open(tester, session(events: events));
      expect(find.text(_en.codeEarlierTrimmed), findsOneWidget);
      expect(find.text(_en.codeReplyNone), findsOneWidget);
      expect(find.text(_en.engineerCloudStatusStopped), findsOneWidget);
      expect(find.text(_en.engineerCloudGap), findsOneWidget);
    });

    testWidgets('a server that keeps none still shows the last reply', (tester) async {
      await open(tester, session(text: 'The last reply'));
      expect(key('cloud-record-text'), findsOneWidget);
    });

    testWidgets('an entry of an unknown kind or shape is left out', (tester) async {
      await open(tester, session(events: [
        {'kind': 'hologram'},
        {'kind': 'reply', 'run_id': 'r0', 'text': 'Fine', 'steps': 'x', 'steered': 3},
      ]));
      expect(tester.takeException(), isNull);
      expect(find.textContaining('Fine', findRichText: true), findsWidgets);
    });
  });

  group('a turn that left work undone', () {
    const failed = {'step_id': 's3', 'tool': 'run_command', 'status': 'failed', 'title': 'Reading the documents'};

    for (final locale in ['en', 'ar']) {
      testWidgets('reads "Stopped early", says why, and can go on without what was left out ($locale)', (tester) async {
        final l10n = locale == 'en' ? _en : _ar;
        await open(tester, session(events: _turn('r1', 'Review it', 'Five of six parts.', more: {
          'steps': [_editStep, failed], 'stopped_early': 'withheld',
        })), locale: locale);
        expect(find.text(l10n.engineerStatusStoppedEarly), findsOneWidget);
        expect(find.text(l10n.engineerCloudStatusDone), findsNothing);
        expect(find.text(l10n.codeStoppedEarlySteps(1)), findsOneWidget);
        expect(find.text(l10n.codeStoppedEarlyWithheld), findsOneWidget);
        await tester.ensureVisible(find.byKey(const Key('stopped-early-carry-on')));
        await tester.tap(find.byKey(const Key('stopped-early-carry-on')));
        await settle(tester);
        expect(runs.started, [l10n.codeCarryOnWithoutMessage]);
        expect(find.byKey(const Key('stopped-early-carry-on')), findsNothing, reason: 'the next turn runs');
        expect(find.text(l10n.engineerStatusStoppedEarly), findsNothing);
        runs.send([('token', {'text': 'All done.'}), ('done', {'stopped_early': null})], status: 'done');
        await settle(tester);
        expect(find.text(l10n.engineerCloudStatusDone), findsOneWidget, reason: 'only the newest reply counts');
      });
    }

    testWidgets('is said for a turn this page followed, and a limit has no such button', (tester) async {
      await open(tester, session());
      await type(tester, 'Go');
      await tester.tap(key('cloud-send'));
      await settle(tester);
      runs.send([('token', {'text': 'Half.'}), ('done', {'stopped_early': 'limit'})], status: 'done');
      await settle(tester);
      expect(find.text(_en.engineerStatusStoppedEarly), findsOneWidget);
      expect(find.text(_en.codeStoppedEarlySteps(0)), findsOneWidget);
      expect(find.text(_en.codeStoppedEarlyLimit), findsOneWidget);
      expect(find.byKey(const Key('stopped-early-carry-on')), findsNothing);
    });

    for (final locale in ['en', 'ar']) {
      testWidgets('with no allowance left the card is the answer, and says when it comes back ($locale)', (tester) async {
        final l10n = locale == 'en' ? _en : _ar;
        final resets = DateTime.utc(2026, 12, 30);
        await open(tester, session(status: 'failed', events: _turn('r1', 'Check the tests', '', more: {
          'status': 'failed', 'error': 'spent, in the server\'s words', 'stopped_early': 'allowance', 'allowance_resets_at': resets.toIso8601String(),
        })), locale: locale);
        final at = TimeOfDay.fromDateTime(resets.toLocal()).format(tester.element(find.byKey(const Key('stopped-early-card'))));
        expect(find.text(l10n.engineerStatusStoppedEarly), findsOneWidget);
        expect(find.text(l10n.codeStoppedEarlyAllowance), findsOneWidget);
        expect(find.text(l10n.codeStoppedEarlyAllowanceResets(at)), findsOneWidget);
        expect(find.textContaining('spent', findRichText: true), findsNothing);
        expect(find.text(l10n.engineerCloudStatusFailed), findsNothing);
        expect(find.byKey(const ValueKey('code-reply-note')), findsNothing);
        expect(find.byKey(const Key('stopped-early-carry-on')), findsNothing);
      });

      testWidgets('a cut answer says only the text is short, and can be carried on ($locale)', (tester) async {
        final l10n = locale == 'en' ? _en : _ar;
        await open(tester, session(events: _turn('r1', 'List it', 'Ten things: one, tw', more: {
          'steps': [_editStep], 'stopped_early': 'cut',
        })), locale: locale);
        expect(find.text(l10n.codeStoppedEarlyCut), findsOneWidget);
        expect(find.text(l10n.codeStoppedEarlyCutText), findsOneWidget);
        await tester.ensureVisible(find.byKey(const Key('stopped-early-carry-on')));
        await tester.tap(find.byKey(const Key('stopped-early-carry-on')));
        await settle(tester);
        expect(runs.started, [l10n.codeCarryOnMessage]);
      });
    }

    testWidgets('a followed turn with no allowance names the reset too', (tester) async {
      await open(tester, session());
      await type(tester, 'Go');
      await tester.tap(key('cloud-send'));
      await settle(tester);
      runs.send([
        ('error', {'error': 'user_quota_exhausted', 'message': 'spent', 'details': {'reset_at': null}}),
      ], status: 'failed');
      await settle(tester);
      expect(find.text(_en.codeStoppedEarlyAllowanceText), findsOneWidget);
      expect(find.text('spent'), findsNothing);
    });

    testWidgets('an allowance that ran out after some steps does not say that nothing was opened', (tester) async {
      await open(tester, session(status: 'failed', events: _turn('r1', 'Go', '', more: {
        'status': 'failed', 'steps': [_editStep], 'stopped_early': 'allowance',
      })));
      expect(find.text(_en.codeStoppedEarlyAllowanceMidText), findsOneWidget);
      expect(find.text(_en.codeStoppedEarlyAllowanceText), findsNothing);
    });

    testWidgets('the steps card keeps its distance from the text', (tester) async {
      await open(tester, session(events: _turn('r1', 'one', 'Done.', more: {'steps': [_editStep]})));
      final text = tester.getBottomLeft(find.textContaining('Done.', findRichText: true).first).dy;
      final card = tester.getTopLeft(find.byKey(const Key('step-log-panel'))).dy;
      expect(card - text, greaterThanOrEqualTo(AuraSpacing.md));
    });

    testWidgets('a finished turn has no card', (tester) async {
      await open(tester, session(events: _turn('r1', 'one', 'Done.')));
      expect(find.byKey(const Key('stopped-early-card')), findsNothing);
      expect(find.text(_en.engineerCloudStatusDone), findsOneWidget);
    });
  });

  testWidgets('a task divided between agents: one part is stopped from its sheet, and the limit asks', (tester) async {
    Map<String, dynamic> part(String status, {int limit = 20}) => {
          'step_id': 's1', 'kind': 'delegate', 'status': status, 'description': 'Export API',
          'part': {'job': 'Add it', 'model': 'Sonnet', 'files': ['a.py'], 'limit_percent': limit},
        };
    await open(tester, session());
    await type(tester, 'Add an export');
    await tester.tap(key('cloud-send'));
    await settle(tester);
    // A running part spins, so there is nothing to settle on.
    Future<void> frames() async {
      for (var i = 0; i < 20; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
    }

    runs.send([('step', part('running'))]);
    await frames();
    expect(find.text(_en.codeAgentsRunning(1, 1)), findsOneWidget);
    await tester.tap(find.text('Export API'));
    await frames();
    await tester.tap(find.byKey(const Key('agent-part-stop')));
    await frames();
    expect(steer.stopped, [('s1', 's1')]);
    await tester.tap(find.byKey(const Key('agent-part-close')));
    await frames();

    runs.send([('step', part('succeeded', limit: 100)), ('token', {'text': 'Two parts are ready.'}),
        ('done', {'stopped_early': 'task_limit'})], status: 'done');
    await settle(tester);
    expect(find.text(_en.engineerStatusStoppedEarly), findsOneWidget);
    expect(find.text(_en.codeStoppedEarlyTask), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('stopped-early-carry-on')));
    await tester.tap(find.byKey(const Key('stopped-early-carry-on')));
    await settle(tester);
    expect(runs.started.last, _en.codeFinishTheRestMessage);
  });

  group('a turn that is already running', () {
    testWidgets('is joined from its first frame, with Stop, and its stored copy replaces it at the end', (tester) async {
      final sessions = await open(
        tester,
        session(running: 'r2', events: [
          ..._turn('r1', 'one', 'First answer'),
          {'id': 'r2:message', 'kind': 'message', 'run_id': 'r2', 'text': 'two'},
        ]),
      );
      expect(runs.after.first, ('r2', 0));
      expect(find.text(_en.codeBackToRunning), findsOneWidget);
      expect(find.text(_en.codeWorking), findsOneWidget);
      expect(key('cloud-stop'), findsOneWidget);
      expect(find.text('two'), findsOneWidget);

      runs.send([('token', {'text': 'Second answer'})]);
      await settle(tester);
      expect(find.textContaining('Second answer', findRichText: true), findsWidgets);

      sessions.session = session(events: [..._turn('r1', 'one', 'First answer'), ..._turn('r2', 'two', 'Second answer.')]);
      runs.send([('done', {})], status: 'done');
      await settle(tester);
      expect(find.text('two'), findsOneWidget);
      expect(find.byKey(const ValueKey('cloud-line-r2-false')), findsOneWidget, reason: 'once, not twice');
      expect(find.text(_en.codeBackToRunning), findsNothing);
      expect(key('cloud-stop'), findsNothing);
    });

    testWidgets('coming back to the app reads the session again', (tester) async {
      final sessions = await open(tester, session(events: _turn('r1', 'one', 'First answer')));
      final reads = sessions.reads;
      sessions.session = session(running: 'r2', events: _turn('r1', 'one', 'First answer'));
      for (final s in [AppLifecycleState.inactive, AppLifecycleState.hidden, AppLifecycleState.paused, AppLifecycleState.hidden, AppLifecycleState.inactive, AppLifecycleState.resumed]) {
        tester.binding.handleAppLifecycleStateChanged(s);
      }
      await settle(tester);
      expect(sessions.reads, greaterThan(reads));
      expect(runs.after.first.$1, 'r2', reason: 'started on another device meanwhile');
      runs.send([], status: 'done');
      await settle(tester);
    });
  });

  group('a message while it works', () {
    testWidgets('Send now goes to this session, and leaves the queue once the run says it read it', (tester) async {
      await open(tester, session(running: 'r1'));
      await type(tester, 'Use a cursor');
      expect(find.text(_en.codeSteerHint), findsOneWidget);
      await tester.tap(key('steer-send-now'));
      await settle(tester);

      expect(steer.sent.single.$1, 's1');
      expect(steer.sent.single.$3, 'Use a cursor');
      expect(find.text(_en.codeSteerSent), findsOneWidget);
      expect(key('chat-queued-remove'), findsNothing, reason: 'the run may have it already');

      runs.send([('redirected', {'instructions': ['Use a cursor'], 'ids': [steer.sent.single.$2], 'iteration': 1})]);
      await settle(tester);
      expect(queued(), isNull);
      expect(find.text(_en.codeSteered), findsOneWidget);

      runs.send([('done', {})], status: 'done');
      await settle(tester);
      expect(runs.started, isEmpty, reason: 'taken, so not sent again');
    });

    testWidgets('one the turn ended before reading is sent as the next message', (tester) async {
      await open(tester, session(running: 'r1'));
      await type(tester, 'Use a cursor');
      await tester.tap(key('steer-send-now'));
      await settle(tester);
      runs.send([('done', {})], status: 'done');
      await settle(tester);
      expect(runs.started, ['Use a cursor']);
      expect(queued(), isNull);
      runs.send([], status: 'done');
      await settle(tester);
    });

    testWidgets('one the run would not take, or that did not arrive, waits for the end', (tester) async {
      await open(tester, session(running: 'r1'));
      await type(tester, 'Use a cursor');
      await tester.tap(key('steer-send-now'));
      await settle(tester);
      runs.send([('redirect_failed', {'ids': [steer.sent.single.$2], 'iteration': 1})]);
      await settle(tester);
      expect(find.text(_en.codeSteerFailed), findsOneWidget);

      steer.error = Exception('offline');
      await tester.tap(key('queued-steer'));
      await settle(tester);
      expect(find.text(_en.codeSteerFailed), findsOneWidget);
      expect(queued()?.text, 'Use a cursor');
      runs.send([], status: 'stopped');
      await settle(tester);
    });

    testWidgets('After this turn sends it when the turn ends, once, though the server is still closing it', (tester) async {
      await open(tester, session(running: 'r1'));
      await type(tester, 'Now /orders');
      await tester.tap(key('chat-queue-button'));
      await settle(tester);
      expect(find.text(_en.chatQueuedWaiting), findsOneWidget);
      expect(steer.sent, isEmpty);

      runs.startErrors.add(const AuraApiError(
        error: 'turn_in_progress', message: 'busy', retryable: true, statusCode: 409, details: {'run_id': 'r1'}));
      runs.send([('done', {})], status: 'done');
      await settle(tester);
      expect(runs.started, ['Now /orders']);
      expect(key('cloud-notice'), findsNothing);
      runs.send([], status: 'done');
      await settle(tester);
    });

    testWidgets('a stopped turn holds it for the person', (tester) async {
      await open(tester, session(running: 'r1'));
      await type(tester, 'Now /orders');
      await tester.tap(key('chat-queue-button'));
      await tester.pump();
      await tester.tap(key('cloud-stop'));
      runs.send([], status: 'stopped');
      await settle(tester);
      expect(runs.stops, ['r1']);
      expect(runs.started, isEmpty);
      expect(queued()?.held, isTrue);
      await tester.tap(key('chat-queued-send-now'));
      await settle(tester);
      expect(runs.started, ['Now /orders']);
      runs.send([], status: 'done');
      await settle(tester);
    });

    testWidgets('one over the length a run takes can only go after', (tester) async {
      await open(tester, session(running: 'r1'));
      await type(tester, 'x' * (kSteerMaxChars + 1));
      expect(find.text(_en.codeSteerTooLong), findsOneWidget);
      await tester.tap(key('steer-send-now'), warnIfMissed: false);
      await settle(tester);
      expect(steer.sent, isEmpty);
      runs.send([], status: 'done');
      await settle(tester);
    });
  });

  group('the result card', () {
    final events = _turn('r1', 'Add pagination', 'Done.', more: {'steps': [_editStep, _testStep]});

    testWidgets('Review changes opens the session\'s files', (tester) async {
      await open(tester, session(events: events));
      await tester.tap(find.byKey(const Key('turn-result-review')));
      await settle(tester);
      expect(find.text('files of s1'), findsOneWidget);
    });

    testWidgets('Draft pull request asks AURA, and leaves what is typed alone', (tester) async {
      await open(tester, session(events: events));
      await type(tester, 'half a thought');
      await tester.ensureVisible(find.byKey(const Key('turn-result-draft-pr')));
      await tester.tap(find.byKey(const Key('turn-result-draft-pr')));
      await settle(tester);
      expect(runs.started, [_en.codeDraftPullRequestMessage]);
      expect(find.byKey(const Key('turn-result-draft-pr')), findsNothing, reason: 'a turn runs');
      expect(find.widgetWithText(TextField, 'half a thought'), findsOneWidget);
      runs.send([], status: 'done');
      await settle(tester);
    });

    testWidgets('is not offered while a reply waits for an approval, nor once a pull request is open', (tester) async {
      await open(tester, session(status: 'waiting_approval', events: events));
      expect(find.byKey(const Key('turn-result-draft-pr')), findsNothing);
      await tester.pumpWidget(const SizedBox());
      await open(tester, session(events: _turn('r1', 'x', 'y', more: {'steps': [
        _editStep, {'step_id': 's3', 'tool': 'github_create_draft_pull_request', 'status': 'succeeded'},
      ]})));
      expect(find.byKey(const Key('turn-result-draft-pr')), findsNothing);
      expect(find.text(_en.codePullRequestOpened), findsOneWidget);
    });
  });

  group('what a step and the header say', () {
    const held = {
      'step_id': 's3', 'tool': 'run_command', 'status': 'blocked', 'title': 'Running git push',
      'outcome': 'awaiting_approval', 'command': 'git push',
      'detail': "This action requires the user's explicit confirmation.",
    };
    Map<String, dynamic> failed(String detail, {String? kind, String tool = 'edit_file'}) =>
        {'step_id': 'f1', 'tool': tool, 'status': 'failed', 'title': 'Editing a.cs', 'detail': detail, 'error_kind': ?kind};
    Map<String, dynamic> reply(String run, String text, Map<String, dynamic> more) =>
        {'id': '$run:reply', 'kind': 'reply', 'run_id': run, 'text': text, 'status': 'done', 'steps': <Object>[], ...more};

    for (final (code, l) in [('en', _en), ('ar', _ar)]) {
      testWidgets('a step says Approved once the work went on, and waits only while it does, in $code', (tester) async {
        final first = _turn('r1', 'Push it', 'I need your OK.', more: {'status': 'waiting_approval', 'steps': [held]});
        await open(tester, session(status: 'waiting_approval', events: first), locale: code);
        expect(find.text(l.codeStepApproved), findsNothing);
        expect(find.text(l.chatStepWaitingForOk), findsWidgets);
        await tester.pumpWidget(const SizedBox());
        await open(tester, session(events: [...first, reply('r2', 'Pushed.', {})]), locale: code);
        expect(find.text(l.codeStepApproved), findsOneWidget);
        expect(find.text(l.chatStepWaitingForOk), findsNothing);
        // Asked for something else instead: neither approved nor waiting.
        await tester.pumpWidget(const SizedBox());
        await open(tester, session(events: [...first, ..._turn('r2', 'Leave it', 'Fine.')]), locale: code);
        expect(find.text(l.codeStepApproved), findsNothing);
        expect(find.text(l.chatStepWaitingForOk), findsNothing);
      });

      testWidgets('a failed edit is one plain sentence, with the tool\'s words behind Details, in $code', (tester) async {
        const raw = "expected exactly one occurrence of 'old_text', found 0";
        await open(tester, session(events: _turn('r1', 'Fix it', 'Not done.', more: {
          'steps': [failed(raw), {'step_id': 'f2', 'tool': 'run_command', 'status': 'blocked', 'title': 'Running tests', 'detail': 'upstream_failed: f1'}],
          'stopped_early': 'unfinished',
        })), locale: code, size: const Size(320, 900));
        expect(tester.takeException(), isNull);
        expect(find.text(l.codeStepFailedTextMissing), findsOneWidget);
        expect(find.text(l.codeStepNotStarted), findsOneWidget);
        expect(find.textContaining('old_text'), findsNothing);
        expect(find.textContaining('upstream_failed'), findsNothing);
        await tester.ensureVisible(find.byKey(const Key('step-problem-details')));
        await tester.tap(find.byKey(const Key('step-problem-details')));
        await tester.pumpAndSettle();
        expect(find.text(raw), findsOneWidget);
        // Nothing changed: said as such, and asked for again with one press.
        expect(find.text(l.codeStoppedEarlyNotDone), findsOneWidget);
        expect(find.text(l.codeStoppedEarlyNothingChanged(1)), findsOneWidget);
        await tester.ensureVisible(find.text(l.codeTryAgain));
        await tester.tap(find.text(l.codeTryAgain));
        await settle(tester);
        expect(runs.started, [l.codeTryAgainMessage]);
        runs.send([], status: 'done');
        await settle(tester);
      });

      testWidgets('the header says a reply asks something, in $code', (tester) async {
        await open(tester, session(events: _turn('r1', 'Fix it', 'Which file do you mean**?**')), locale: code);
        expect(find.text(l.codeStatusQuestion), findsOneWidget);
        await tester.pumpWidget(const SizedBox());
        await open(tester, session(events: _turn('r1', 'صلّحها', 'تقصد أنهي ملف؟')), locale: code);
        expect(find.text(l.codeStatusQuestion), findsOneWidget);
        await tester.pumpWidget(const SizedBox());
        await open(tester, session(events: _turn('r1', 'Fix it', 'Why? A typo. Fixed.')), locale: code);
        expect(find.text(l.codeStatusQuestion), findsNothing);
      });

      testWidgets('the header says the workspace is waking, until it is, in $code', (tester) async {
        await open(tester, session(events: _turn('r1', 'x', 'y'), running: 'r2'), locale: code);
        runs.send([('step', {'step_id': 'waking', 'kind': 'workspace', 'status': 'running', 'title': 'Waking the workspace'})]);
        for (var i = 0; i < 6; i++) {
          await tester.pump(const Duration(milliseconds: 50));
        }
        expect(find.text(l.codeStatusWaking), findsOneWidget);
        runs.send([('step', {'step_id': 'waking', 'kind': 'workspace', 'status': 'succeeded', 'title': 'The workspace is awake'})]);
        for (var i = 0; i < 6; i++) {
          await tester.pump(const Duration(milliseconds: 50));
        }
        expect(find.text(l.codeStatusWaking), findsNothing);
        runs.send([], status: 'done');
        await settle(tester);
      });
    }

    testWidgets('each reason a step fails for has its own sentence', (tester) async {
      for (final (step, words) in [
        (failed('expected exactly one occurrence of the text, found 3'), _en.codeStepFailedTextTwice),
        (failed('no single file', kind: 'unresolved_argument'), _en.codeStepFailedNoSingleFile),
        (failed('stopped', kind: 'timeout'), _en.codeStepFailedTime),
        (failed('No such file: a.cs', kind: 'tool_error'), _en.codeStepFailedNoFile),
        (failed('boom', kind: 'tool_error'), _en.codeStepFailedOther),
      ]) {
        await open(tester, session(events: _turn('r1', 'x', 'y', more: {'steps': [step]})));
        expect(find.text(words), findsOneWidget, reason: step.toString());
        await tester.pumpWidget(const SizedBox());
      }
    });

    testWidgets('work left behind by a turn that did change files keeps its own card', (tester) async {
      await open(tester, session(events: _turn('r1', 'x', 'y', more: {
        'steps': [_editStep, failed('boom')], 'stopped_early': 'unfinished',
      })));
      expect(find.text(_en.codeStoppedEarlyNotDone), findsNothing);
      expect(find.text(_en.codeStoppedEarlyUnfinished), findsOneWidget);
    });
  });

  testWidgets('reads right to left in Arabic on a narrow phone, with paths left to right', (tester) async {
    await open(tester, session(events: _turn('r1', 'ضيف تقسيم', 'خلصت.', more: {'steps': [_editStep, _testStep]}), running: 'r2'),
        locale: 'ar', size: const Size(360, 740));
    await type(tester, 'استخدم cursor');
    expect(find.text(_ar.codeSteerNow), findsOneWidget);
    expect(find.text(_ar.codeSteerAfter), findsOneWidget);
    expect(tester.takeException(), isNull, reason: 'nothing overflows');
    expect(tester.widget<Text>(find.text('server.js').first).textDirection, TextDirection.ltr);
    runs.send([], status: 'done');
    await settle(tester);
  });
}
