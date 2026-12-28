// WP-09: the cloud variant of the session page -- a server-run turn followed by sequence number,
// Stop, and refusals in words. Approving a held call has its own file (cloud_approval_test.dart).
import 'dart:async';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/features/engineering/presentation/cloud_session_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

CloudRunFrame _tok(int seq, String text) =>
    CloudRunFrame(seq: seq, type: 'token', data: {'type': 'token', 'text': text});

class _FakeSessions implements CloudSessionsClient {
  _FakeSessions({this.session, this.error});

  CloudSession? session;
  Object? error;
  final archived = <String>[];
  final deleted = <String>[];
  Object? deleteError;

  @override
  Future<CloudSession> get(String id) async {
    if (error != null) throw error!;
    return session!;
  }

  @override
  Future<CloudSession> archive(String id) async {
    archived.add(id);
    return session!;
  }

  @override
  Future<CloudSession> create(String repo, {String title = ''}) => throw UnimplementedError();

  @override
  Future<List<CloudSession>> list() => throw UnimplementedError();

  @override
  Future<void> delete(String id) async {
    if (deleteError != null) throw deleteError!;
    deleted.add(id);
  }

  @override
  Future<CloudClone> startClone(String id) => throw UnimplementedError();

  @override
  Future<CloudClone?> cloneStatus(String id) => throw UnimplementedError();
}

class _NoApprovals implements CloudApprovalsClient {
  @override
  Future<List<CloudApproval>> list(String sessionId) async => const [];

  @override
  Future<void> reject(String sessionId, String approvalId) => throw UnimplementedError();
}

class _FakeRuns implements CloudRunsClient {
  Object? startError;
  Object? stopError;
  int startCalls = 0;

  /// Holds `start` open, like a server that has not answered yet.
  Completer<void>? startHold;
  final started = <String>[];
  final stops = <String>[];
  final eventRunIds = <String>[];

  /// Each events call answers the next entry (an exception is thrown); the last one repeats.
  final pages = <Object>[];
  final eventAfters = <int>[];
  Completer<void>? hold;

  @override
  Future<CloudRun> start({
    required String sessionId,
    required String message,
    List<String> approvalIds = const [],
  }) async {
    startCalls++;
    await startHold?.future;
    if (startError != null) throw startError!;
    started.add(message);
    return const CloudRun('run1');
  }

  @override
  Future<CloudRunPage> events(String runId, {int after = 0, Duration wait = CloudRunsClient.pollWait}) async {
    eventAfters.add(after);
    eventRunIds.add(runId);
    await hold?.future;
    final next = pages.length > 1 ? pages.removeAt(0) : pages.first;
    if (next is Exception) throw next;
    return next as CloudRunPage;
  }

  @override
  Future<String> stop(String runId) async {
    stops.add(runId);
    if (stopError != null) throw stopError!;
    return 'stopped';
  }
}

AuraApiError _refusal(String code, int status) =>
    AuraApiError(error: code, message: code, retryable: false, statusCode: status);

void main() {
  const record = CloudSession(sessionId: 's1', repo: 'acme/api', status: 'running');

  Future<void> open(
    WidgetTester tester, {
    required _FakeRuns runs,
    _FakeSessions? sessions,
    String? first,
    bool sendInitial = true,
  }) async {
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(ProviderScope(
      retry: (_, _) => null,
      overrides: [
        cloudSessionsClientProvider.overrideWithValue(sessions ?? _FakeSessions(session: record)),
        cloudRunsClientProvider.overrideWithValue(runs),
        cloudApprovalsClientProvider.overrideWithValue(_NoApprovals()),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: CloudSessionPage(
          sessionId: 's1',
          initialMessage: first,
          sendInitial: sendInitial,
          pollGap: Duration.zero,
        ),
      ),
    ));
    await tester.pumpAndSettle();
  }

  CloudRunPage page(List<CloudRunFrame> frames, {String status = 'running', bool done = false, bool gap = false}) =>
      CloudRunPage(status: status, frames: frames, lastSeq: frames.isEmpty ? 0 : frames.last.seq, gap: gap, done: done);

  testWidgets('the first message starts a server-run turn and its tokens are followed until done', (tester) async {
    final runs = _FakeRuns()
      ..pages.addAll([
        page([_tok(1, 'Reading '), _tok(2, 'server.js')]),
        page([_tok(3, '. Done.')], status: 'done', done: true),
      ]);
    await open(tester, runs: runs, first: 'Add pagination');

    expect(runs.started, ['Add pagination']);
    expect(find.text('Add pagination'), findsOneWidget);
    expect(find.text('Reading server.js. Done.'), findsOneWidget);
    expect(runs.eventAfters, [0, 2], reason: 'the second request resumes after the last sequence number seen');
    expect(find.text(_en.engineerCloudStatusDone), findsOneWidget);
    expect(find.byKey(const ValueKey('cloud-send')), findsOneWidget, reason: 'Stop is gone once the turn ended');
  });

  // The output guard runs after the tokens streamed (03-turn-pipeline §3.2): a `revision` frame
  // carries the whole corrected answer and replaces what was shown; an `error` frame with
  // `post_hoc` means the streamed answer was withheld, so it must not stay on screen.
  testWidgets('a revision frame replaces the streamed text instead of leaving it', (tester) async {
    final runs = _FakeRuns()
      ..pages.add(page([
        _tok(1, 'The key is sk-live-123'),
        const CloudRunFrame(
          seq: 2,
          type: 'revision',
          data: {'type': 'revision', 'reason': 'output_guard_redaction', 'text': 'The key is [REDACTED]'},
        ),
      ], status: 'done', done: true));
    await open(tester, runs: runs, first: 'Show me the config');

    expect(find.text('The key is [REDACTED]'), findsOneWidget);
    expect(find.textContaining('sk-live-123'), findsNothing);
  });

  testWidgets('a post-hoc error withholds the streamed answer rather than appending to it', (tester) async {
    final runs = _FakeRuns()
      ..pages.add(page([
        _tok(1, 'Here is how to bypass it'),
        const CloudRunFrame(
          seq: 2,
          type: 'error',
          data: {
            'type': 'error',
            'error': 'output_blocked',
            'message': 'The response was withheld by a safety guard.',
            'post_hoc': true,
          },
        ),
      ], status: 'failed', done: true));
    await open(tester, runs: runs, first: 'Do the thing');

    expect(find.textContaining('Here is how to bypass it'), findsNothing);
    expect(find.text(_en.chatWithheldNotice), findsOneWidget);
  });

  testWidgets('an ordinary error after some text is kept apart from it, not hidden', (tester) async {
    final runs = _FakeRuns()
      ..pages.add(page([
        _tok(1, 'Reading files'),
        const CloudRunFrame(
          seq: 2,
          type: 'error',
          data: {'type': 'error', 'error': 'provider_unavailable', 'message': 'The model is unavailable.'},
        ),
      ], status: 'failed', done: true));
    await open(tester, runs: runs, first: 'Go');

    expect(find.text('Reading files'), findsOneWidget);
    // Said under the reply, as an error, never written into the reply's own text.
    expect(find.text('The model is unavailable.'), findsOneWidget);
    expect(
      find.descendant(of: find.byKey(const ValueKey('cloud-reply-error')), matching: find.text('The model is unavailable.')),
      findsOneWidget,
    );
  });

  testWidgets('while a turn runs Stop is offered, and it asks the server to stop', (tester) async {
    final runs = _FakeRuns()..pages.add(page([_tok(1, 'Working')]));
    runs.hold = Completer<void>();
    await open(tester, runs: runs, first: 'Go');
    await tester.pump();

    expect(find.byKey(const ValueKey('cloud-stop')), findsOneWidget);
    expect(find.text(_en.engineerCloudStatusRunning), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('cloud-stop')));
    await tester.pump();
    expect(runs.stops, ['run1']);
    expect(find.text(_en.engineerCloudStatusStopped), findsOneWidget);

    // End the polling so the test can finish.
    runs.pages
      ..clear()
      ..add(page(const [], status: 'stopped', done: true));
    runs.hold!.complete();
    await tester.pumpAndSettle();
  });

  testWidgets('leaving the page never stops the turn', (tester) async {
    final runs = _FakeRuns()..pages.add(page([_tok(1, 'x')]));
    runs.hold = Completer<void>();
    await open(tester, runs: runs, first: 'Go');
    await tester.pump();
    await tester.pumpWidget(const SizedBox());
    runs.hold!.complete();
    await tester.pumpAndSettle();
    expect(runs.stops, isEmpty);
  });

  testWidgets('a lost connection says so, keeps the turn, and Check again resumes after the last frame',
      (tester) async {
    final runs = _FakeRuns()
      ..pages.addAll([
        page([_tok(1, 'Part ')]),
        Exception('offline'),
      ]);
    await open(tester, runs: runs, first: 'Go');
    expect(find.byKey(const ValueKey('cloud-lost')), findsOneWidget);
    expect(find.text(_en.engineerCloudFollowLost), findsOneWidget);
    expect(runs.stops, isEmpty);

    runs.pages
      ..clear()
      ..add(page([_tok(2, 'two')], status: 'done', done: true));
    await tester.tap(find.byKey(const ValueKey('cloud-recheck')));
    await tester.pumpAndSettle();
    expect(runs.eventAfters.last, 1);
    expect(find.text('Part two'), findsOneWidget);
    expect(find.byKey(const ValueKey('cloud-lost')), findsNothing);
  });

  testWidgets('a run\'s steps show under the reply, one row per step updated in place', (tester) async {
    CloudRunFrame step(int seq, String id, String status, String description) => CloudRunFrame(
          seq: seq,
          type: 'step',
          data: {'type': 'step', 'step_id': id, 'kind': 'tool', 'status': status, 'description': description},
        );
    final runs = _FakeRuns()
      ..pages.addAll([
        page([step(1, 's1', 'running', 'Read server.js'), _tok(2, 'Working')]),
        page(
          [step(3, 's1', 'succeeded', 'Read server.js'), step(4, 's2', 'running', 'Run tests'), step(5, 's2', 'failed', 'Run tests')],
          status: 'done',
          done: true,
        ),
      ]);
    await open(tester, runs: runs, first: 'Go');
    expect(find.byKey(const ValueKey('cloud-reply-steps')), findsOneWidget);
    expect(find.text('Read server.js'), findsOneWidget, reason: 'the same step_id is one row, not two');
    expect(find.text('Run tests'), findsOneWidget);
    expect(find.text('Working'), findsOneWidget);
    // a finished run spins nothing
    expect(find.byType(CircularProgressIndicator), findsNothing);
  });

  testWidgets('a gap in the retained frames is said, not hidden', (tester) async {
    final runs = _FakeRuns()..pages.add(page([_tok(9, 'tail')], status: 'done', done: true, gap: true));
    await open(tester, runs: runs, first: 'Go');
    expect(find.text(_en.engineerCloudGap), findsOneWidget);
  });

  testWidgets('refusals are shown in words and the message stays in the box', (tester) async {
    for (final (error, words) in [
      (_refusal('turn_in_progress', 409), _en.engineerCloudBusy),
      (_refusal('server_run_disabled', 400), _en.engineerCloudServerRunOff),
      (_refusal('engineer_not_entitled', 403), _en.engineerCloudReasonNotEntitled),
      (_refusal('cloud_unavailable', 503), _en.engineerCloudReasonUnavailable),
      (_refusal('github_not_connected', 403), _en.engineerCloudReasonGithub),
      (_refusal('cloud_consent_required', 403), _en.engineerCloudReasonConsent),
      (_refusal('sandbox_hours_exhausted', 429), _en.engineerCloudReasonHours),
      (_refusal('sandbox_capacity', 503), _en.engineerCloudReasonCapacity),
    ]) {
      final runs = _FakeRuns()
        ..startError = error
        ..pages.add(page(const []));
      await open(tester, runs: runs);
      await tester.enterText(find.byKey(const ValueKey('cloud-message')), 'Please fix');
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('cloud-send')));
      await tester.pumpAndSettle();
      expect(find.text(words), findsOneWidget, reason: error.error);
      expect(find.text('Please fix'), findsOneWidget, reason: 'kept in the composer');
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('a repository that already had a session opens with the message in the box, not sent', (tester) async {
    final runs = _FakeRuns()..pages.add(page(const []));
    await open(tester, runs: runs, first: 'Second idea', sendInitial: false);
    expect(runs.started, isEmpty);
    expect(find.text('Second idea'), findsOneWidget);
  });

  testWidgets('Delete asks first, then deletes the session; a failure says so', (tester) async {
    final sessions = _FakeSessions(session: record);
    final runs = _FakeRuns()..pages.add(page(const []));
    await open(tester, runs: runs, sessions: sessions);

    Future<void> chooseDelete() async {
      await tester.tap(find.byKey(const ValueKey('cloud-session-menu')));
      await tester.pumpAndSettle();
      await tester.tap(find.text(_en.engineerCloudDelete));
      await tester.pumpAndSettle();
    }

    Future<void> answer(String label) async {
      await tester.tap(find.descendant(of: find.byType(Dialog), matching: find.text(label)));
      await tester.pumpAndSettle();
    }

    await chooseDelete();
    expect(find.text(_en.engineerCloudDeleteTitle), findsOneWidget);
    await answer(_en.cancel);
    expect(sessions.deleted, isEmpty);

    sessions.deleteError = Exception('offline');
    await chooseDelete();
    await answer(_en.engineerCloudDelete);
    expect(find.text(_en.engineerCloudDeleteFailed), findsOneWidget);

    sessions.deleteError = null;
    await chooseDelete();
    await answer(_en.engineerCloudDelete);
    expect(sessions.deleted, ['s1']);
  });

  testWidgets('a session that is gone, and one that cannot be loaded, each say so', (tester) async {
    await open(tester,
        runs: _FakeRuns()..pages.add(page(const [])),
        sessions: _FakeSessions(error: _refusal('not_found', 404)));
    expect(find.text(_en.engineerCloudSessionNotFound), findsOneWidget);
    await tester.pumpWidget(const SizedBox());

    await open(tester,
        runs: _FakeRuns()..pages.add(page(const [])), sessions: _FakeSessions(error: Exception('boom')));
    expect(find.text(_en.engineerCloudLoadFailed), findsOneWidget);
  });

  testWidgets('a send that meets a running turn follows that turn instead of only saying it is busy', (tester) async {
    final runs = _FakeRuns()
      ..startError = AuraApiError(
        error: 'turn_in_progress',
        message: 'busy',
        retryable: false,
        statusCode: 409,
        details: const {'run_id': 'run-busy'},
      )
      ..pages.addAll([
        page([_tok(1, 'Still '), _tok(2, 'working')]),
        page([_tok(3, '.')], status: 'done', done: true),
      ]);
    await open(tester, runs: runs);
    await tester.enterText(find.byKey(const ValueKey('cloud-message')), 'Also add tests');
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('cloud-send')));
    await tester.pumpAndSettle();

    expect(runs.eventRunIds, ['run-busy', 'run-busy'], reason: 'the running turn is followed, from its first frame');
    expect(runs.eventAfters, [0, 2]);
    expect(find.text('Still working.'), findsOneWidget);
    expect(find.text('Also add tests'), findsOneWidget, reason: 'the unsent message stays in the box');
    expect(runs.started, isEmpty, reason: 'the message was not sent');
    expect(find.text(_en.engineerCloudStatusDone), findsOneWidget);
    expect(find.text(_en.engineerCloudBusy), findsNothing, reason: 'the busy notice goes when that turn ends');
  });

  testWidgets('a busy answer without a run id keeps only the notice', (tester) async {
    final runs = _FakeRuns()
      ..startError = _refusal('turn_in_progress', 409)
      ..pages.add(page(const []));
    await open(tester, runs: runs);
    await tester.enterText(find.byKey(const ValueKey('cloud-message')), 'More');
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('cloud-send')));
    await tester.pumpAndSettle();
    expect(runs.eventRunIds, isEmpty);
    expect(find.text(_en.engineerCloudBusy), findsOneWidget);
  });

  testWidgets('two quick taps on Send start one turn, not two', (tester) async {
    final runs = _FakeRuns()
      ..startHold = Completer<void>()
      ..pages.add(page([_tok(1, 'ok')], status: 'done', done: true));
    await open(tester, runs: runs);
    await tester.enterText(find.byKey(const ValueKey('cloud-message')), 'Do it once');
    await tester.pump();
    final send = find.byKey(const ValueKey('cloud-send'));
    await tester.tap(send);
    await tester.tap(send, warnIfMissed: false); // before the first request has answered
    await tester.pump();
    expect(runs.startCalls, 1);

    runs.startHold!.complete();
    await tester.pumpAndSettle();
    expect(runs.started, ['Do it once']);
  });

  testWidgets('a start that failed can be sent again', (tester) async {
    final runs = _FakeRuns()
      ..startError = _refusal('cloud_unavailable', 503)
      ..pages.add(page([_tok(1, 'ok')], status: 'done', done: true));
    await open(tester, runs: runs);
    await tester.enterText(find.byKey(const ValueKey('cloud-message')), 'Retry me');
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('cloud-send')));
    await tester.pumpAndSettle();
    runs.startError = null;
    await tester.tap(find.byKey(const ValueKey('cloud-send')));
    await tester.pumpAndSettle();
    expect(runs.startCalls, 2);
    expect(runs.started, ['Retry me']);
  });

  testWidgets('a Stop that fails says so and the turn is still followed', (tester) async {
    final runs = _FakeRuns()
      ..stopError = _refusal('boom', 500)
      ..pages.add(page([_tok(1, 'Working')]));
    runs.hold = Completer<void>();
    await open(tester, runs: runs, first: 'Go');
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('cloud-stop')));
    await tester.pump();
    expect(runs.stops, ['run1']);
    expect(find.text(_en.engineerCloudStopFailed), findsOneWidget);
    expect(find.byKey(const ValueKey('cloud-stop')), findsOneWidget, reason: 'the turn may still be running');
    expect(find.text(_en.engineerCloudStatusStopped), findsNothing);

    runs.pages
      ..clear()
      ..add(page(const [], status: 'done', done: true));
    runs.hold!.complete();
    await tester.pumpAndSettle();
  });

  testWidgets('the saved text stays above the lines of a turn sent from this page', (tester) async {
    final runs = _FakeRuns()..pages.add(page([_tok(1, 'new answer')], status: 'done', done: true));
    await open(
      tester,
      runs: runs,
      first: 'a follow-up',
      sessions: _FakeSessions(
        session: const CloudSession(sessionId: 's1', repo: 'acme/api', status: 'done', text: 'earlier work'),
      ),
    );
    expect(find.text('earlier work'), findsOneWidget);
    expect(find.text('a follow-up'), findsOneWidget);
    expect(find.text('new answer'), findsOneWidget);
    expect(tester.getTopLeft(find.text('earlier work')).dy, lessThan(tester.getTopLeft(find.text('a follow-up')).dy),
        reason: 'the saved record comes first, live lines below it');
  });

  testWidgets('the saved text of an existing session is shown as the server holds it', (tester) async {
    await open(
      tester,
      runs: _FakeRuns()..pages.add(page(const [])),
      sessions: _FakeSessions(session: const CloudSession(sessionId: 's1', repo: 'acme/api', status: 'done', text: 'earlier work')),
    );
    expect(find.text('earlier work'), findsOneWidget);
    expect(find.text(_en.engineerCloudStatusDone), findsOneWidget);
  });
}
