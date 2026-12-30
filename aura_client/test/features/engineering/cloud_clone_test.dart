// Cloud session repository checkout (ADR-072 WP-10): `POST|GET /cloud/sessions/{id}/clone`.
//
// Contract from aura_core/api/cloud_sessions.py and domain/cloud_clone.py: POST answers 202 with
// `{session_id, clone}` when a clone was started and 200 when one is already running or done; GET
// answers `{session_id, clone}` with `clone: null` before any start; `clone` is `{state (queued |
// cloning | ready | failed), phase, percent, reason_code, message, attempts, ...}`; both 404 when the
// deployment has no cloning. The record of a session carries the same `clone` map.
import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/features/engineering/presentation/cloud_session_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

class _Token extends TokenManager {
  _Token(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt';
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
    if (body != null) req.body = jsonEncode(body);
    return http.Response.fromStream(await _client.send(req));
  }
}

/// A sessions client whose clone calls are scripted; everything else is unused by these tests.
class _FakeSessions implements CloudSessionsClient {
  _FakeSessions({required this.record});

  CloudSession record;
  final starts = <String>[];
  int reads = 0;

  /// What `startClone` answers (or throws); one per call, the last repeats.
  final startAnswers = <Object>[];

  /// What `cloneStatus` answers (or throws); one per call, the last repeats.
  final statusAnswers = <Object?>[];

  @override
  Future<CloudSession> get(String id) async => record;

  @override
  Future<CloudClone> startClone(String id) async {
    starts.add(id);
    final next = startAnswers.length > 1 ? startAnswers.removeAt(0) : startAnswers.first;
    if (next is Exception) throw next;
    return next as CloudClone;
  }

  @override
  Future<CloudClone?> cloneStatus(String id) async {
    reads++;
    final next = statusAnswers.length > 1 ? statusAnswers.removeAt(0) : statusAnswers.first;
    if (next is Exception) throw next;
    return next as CloudClone?;
  }

  @override
  Future<CloudSession> archive(String id) => throw UnimplementedError();

  @override
  Future<CloudSession> create(String repo, {String title = ''}) => throw UnimplementedError();

  @override
  Future<List<CloudSession>> list() => throw UnimplementedError();

  @override
  Future<void> delete(String id) => throw UnimplementedError();
}

class _NoApprovals implements CloudApprovalsClient {
  @override
  Future<List<CloudApproval>> list(String sessionId) async => const [];

  @override
  Future<void> reject(String sessionId, String approvalId) => throw UnimplementedError();
}

class _NoRuns implements CloudRunsClient {
  @override
  Future<CloudRun> start({required String sessionId, required String message, List<String> approvalIds = const []}) =>
      throw UnimplementedError();

  @override
  Future<CloudRunPage> events(String runId, {int after = 0, Duration wait = CloudRunsClient.pollWait}) =>
      throw UnimplementedError();

  @override
  Future<String> stop(String runId) => throw UnimplementedError();
}

CloudClone _clone(String state, {int? percent, String? reason, int attempts = 1}) =>
    CloudClone(state: state, percent: percent, reasonCode: reason, attempts: attempts);

AuraApiError _error(String code, int status) =>
    AuraApiError(error: code, message: code, retryable: false, statusCode: status);

const _poll = Duration(seconds: 1);

void main() {
  group('the model', () {
    test('a session record carries its clone state', () {
      final session = CloudSession.fromJson({
        'session_id': 's1',
        'repo': 'acme/api',
        'status': 'running',
        'clone': {'state': 'cloning', 'phase': 'receiving', 'percent': 42, 'reason_code': null, 'message': null, 'attempts': 2},
      });
      expect(session.clone!.state, 'cloning');
      expect(session.clone!.percent, 42);
      expect(session.clone!.attempts, 2);
      expect(session.clone!.isActive, isTrue);
    });

    test('no clone, an older server, and an unknown state all read as "no clone"', () {
      expect(CloudSession.fromJson({'session_id': 's1', 'repo': 'a/b'}).clone, isNull);
      expect(CloudSession.fromJson({'session_id': 's1', 'repo': 'a/b', 'clone': null}).clone, isNull);
      expect(CloudClone.tryParse({'state': 'paused'}), isNull);
      expect(CloudClone.tryParse('cloning'), isNull);
    });

    test('a failure keeps its reason code; the percent is kept inside 0 to 100', () {
      final failed = CloudClone.tryParse({'state': 'failed', 'reason_code': 'clone_repo_too_large', 'message': 'too big'})!;
      expect(failed.isFailed, isTrue);
      expect(failed.reasonCode, 'clone_repo_too_large');
      expect(CloudClone.tryParse({'state': 'cloning', 'percent': 250})!.percent, 100);
    });
  });

  group('the client', () {
    late List<http.Request> requests;

    Future<CloudSessionsClient> clientFor(WidgetTester tester, http.Response Function(http.Request) answer) async {
      requests = [];
      final mock = MockClient((request) async {
        requests.add(request);
        return answer(request);
      });
      late CloudSessionsClient client;
      await tester.pumpWidget(ProviderScope(
        overrides: [
          tokenManagerProvider.overrideWith((ref) => _Token(ref)),
          auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, mock)),
        ],
        child: Consumer(builder: (context, ref, _) {
          client = ref.read(cloudSessionsClientProvider);
          return const SizedBox();
        }),
      ));
      return client;
    }

    testWidgets('startClone posts to the session\'s clone path and reads the 202 state', (tester) async {
      final client = await clientFor(
        tester,
        (_) => http.Response(jsonEncode({'session_id': 's 1', 'clone': {'state': 'queued', 'phase': 'queued', 'attempts': 1}}), 202),
      );
      final started = await client.startClone('s 1');
      expect(requests.single.method, 'POST');
      expect(requests.single.url.path, '/api/v3/cloud/sessions/s%201/clone');
      expect(started.state, 'queued');
    });

    testWidgets('a 200 (already running or done) is the same answer', (tester) async {
      final client = await clientFor(
        tester,
        (_) => http.Response(jsonEncode({'session_id': 's1', 'clone': {'state': 'ready', 'phase': 'done', 'percent': 100}}), 200),
      );
      expect((await client.startClone('s1')).isReady, isTrue);
    });

    testWidgets('cloneStatus reads null before any start, and the state after', (tester) async {
      Map<String, Object?> body = {'session_id': 's1', 'clone': null};
      final client = await clientFor(tester, (_) => http.Response(jsonEncode(body), 200));
      expect(await client.cloneStatus('s1'), isNull);
      expect(requests.single.method, 'GET');
      expect(requests.single.url.path, '/api/v3/cloud/sessions/s1/clone');
      body = {'session_id': 's1', 'clone': {'state': 'failed', 'reason_code': 'clone_timeout'}};
      expect((await client.cloneStatus('s1'))!.reasonCode, 'clone_timeout');
    });

    testWidgets('a 404 (no cloning on this deployment) is thrown with its status', (tester) async {
      final client = await clientFor(
        tester,
        (_) => http.Response(jsonEncode({'error': 'not_found', 'message': 'cloning is not available on this deployment', 'retryable': false}), 404),
      );
      await expectLater(
        client.cloneStatus('s1'),
        throwsA(isA<AuraApiError>().having((e) => e.statusCode, 'statusCode', 404)),
      );
    });
  });

  group('the page', () {
    CloudSession record({CloudClone? clone, bool archived = false}) => CloudSession(
          sessionId: 's1',
          repo: 'acme/api',
          status: 'running',
          clone: clone,
        );

    Future<void> open(WidgetTester tester, _FakeSessions sessions, {Locale locale = const Locale('en')}) async {
      tester.view.physicalSize = const Size(420, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(ProviderScope(
        retry: (_, _) => null,
        overrides: [
          cloudSessionsClientProvider.overrideWithValue(sessions),
          cloudRunsClientProvider.overrideWithValue(_NoRuns()),
          cloudApprovalsClientProvider.overrideWithValue(_NoApprovals()),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.light,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          locale: locale,
          home: const CloudSessionPage(sessionId: 's1', clonePollEvery: _poll),
        ),
      ));
      await tester.pump();
      await tester.pump();
    }

    /// "Copy repository" is in the menu: work starts without a copy, so nothing asks for one.
    Future<void> menu(WidgetTester tester) async {
      await tester.tap(find.byType(PopupMenuButton<String>));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
    }

    Future<void> start(WidgetTester tester) async {
      await menu(tester);
      await tester.tap(find.byKey(const ValueKey('cloud-clone-start')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
    }

    Future<void> noStartInMenu(WidgetTester tester) async {
      await menu(tester);
      expect(find.byKey(const ValueKey('cloud-clone-start')), findsNothing);
      await tester.tapAt(const Offset(5, 500));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
    }

    Future<void> close(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox());
      await tester.pump(_poll * 3);
    }

    testWidgets('no copy yet: no card; the menu starts one and follows it until it is ready', (tester) async {
      final sessions = _FakeSessions(record: record())
        ..startAnswers.add(_clone('queued'))
        ..statusAnswers.addAll([_clone('cloning', percent: 40), _clone('ready', percent: 100)]);
      await open(tester, sessions);

      expect(find.byKey(const ValueKey('cloud-clone-card')), findsNothing);

      await start(tester);
      expect(sessions.starts, ['s1']);
      expect(find.byKey(const ValueKey('cloud-clone-running')), findsOneWidget);

      await tester.pump(_poll);
      await tester.pump();
      expect(find.text('40%'), findsOneWidget, reason: 'the figure is written, not only drawn');

      await tester.pump(_poll);
      await tester.pump();
      expect(find.byKey(const ValueKey('cloud-clone-card')), findsNothing, reason: 'a copy that is ready needs no words');
      final readsWhenReady = sessions.reads;
      await tester.pump(_poll * 5);
      expect(sessions.reads, readsWhenReady, reason: 'polling stops once it is ready');
      await close(tester);
    });

    testWidgets('a record that says a clone is running is followed without anyone tapping', (tester) async {
      final sessions = _FakeSessions(record: record(clone: _clone('cloning', percent: 10)))
        ..statusAnswers.addAll([_clone('cloning', percent: 70), _clone('ready')]);
      await open(tester, sessions);
      expect(find.byKey(const ValueKey('cloud-clone-running')), findsOneWidget);

      await tester.pump(_poll);
      await tester.pump();
      expect(find.text('70%'), findsOneWidget);
      await tester.pump(_poll);
      await tester.pump();
      expect(find.byKey(const ValueKey('cloud-clone-card')), findsNothing, reason: 'a copy that is ready needs no words');
      await close(tester);
    });

    testWidgets('a copy that is ready shows nothing, offers no second copy and is not polled', (tester) async {
      final sessions = _FakeSessions(record: record(clone: _clone('ready')))..statusAnswers.add(null);
      await open(tester, sessions);
      await tester.pump(_poll * 3);
      expect(find.byKey(const ValueKey('cloud-clone-card')), findsNothing, reason: 'a copy that is ready needs no words');
      await noStartInMenu(tester);
      expect(sessions.reads, 0);
      await close(tester);
    });

    for (final (code, text) in [
      ('clone_repo_too_large', _en.cloudCloneFailedTooLarge),
      ('clone_too_many_files', _en.cloudCloneFailedTooManyFiles),
      ('clone_timeout', _en.cloudCloneFailedTimeout),
      ('clone_interrupted', _en.cloudCloneFailedInterrupted),
      ('clone_failed', _en.cloudCloneFailedOther),
      ('a_code_from_a_newer_server', _en.cloudCloneFailedOther),
    ]) {
      testWidgets('failed with $code: says why in words and offers Retry, which starts it again', (tester) async {
        final sessions = _FakeSessions(record: record(clone: _clone('failed', reason: code)))
          ..startAnswers.add(_clone('queued', attempts: 2))
          ..statusAnswers.add(_clone('queued'));
        await open(tester, sessions);

        expect(tester.widget<Text>(find.byKey(const ValueKey('cloud-clone-failed'))).data, text);
        await tester.tap(find.byKey(const ValueKey('cloud-clone-retry')));
        await tester.pump();
        await tester.pump();
        expect(sessions.starts, ['s1']);
        expect(find.byKey(const ValueKey('cloud-clone-running')), findsOneWidget);
        await close(tester);
      });
    }

    testWidgets('the gate\'s refusal is said in its own words and the button stays', (tester) async {
      final sessions = _FakeSessions(record: record())..startAnswers.add(_error('github_not_connected', 409));
      await open(tester, sessions);
      await start(tester);
      expect(find.text(_en.engineerCloudReasonGithub), findsOneWidget);
      await menu(tester);
      expect(find.byKey(const ValueKey('cloud-clone-start')), findsOneWidget);
      await close(tester);
    });

    testWidgets('a server without cloning (404) says it is not available and offers no button', (tester) async {
      final sessions = _FakeSessions(record: record())..startAnswers.add(_error('not_found', 404));
      await open(tester, sessions);
      await start(tester);
      expect(find.byKey(const ValueKey('cloud-clone-unavailable')), findsOneWidget);
      await noStartInMenu(tester);
      await close(tester);
    });

    testWidgets('any other start failure is a plain sentence and the button stays', (tester) async {
      final sessions = _FakeSessions(record: record())..startAnswers.add(_error('internal', 500));
      await open(tester, sessions);
      await start(tester);
      expect(find.text(_en.cloudCloneStartFailed), findsOneWidget);
      await menu(tester);
      expect(find.byKey(const ValueKey('cloud-clone-start')), findsOneWidget);
      await close(tester);
    });

    testWidgets('a failed progress read stops the polling, says so, and Check again resumes', (tester) async {
      final sessions = _FakeSessions(record: record(clone: _clone('cloning')))
        ..statusAnswers.addAll([_error('internal', 500), _clone('ready')]);
      await open(tester, sessions);
      await tester.pump(_poll);
      await tester.pump();

      expect(find.byKey(const ValueKey('cloud-clone-lost')), findsOneWidget);
      final reads = sessions.reads;
      await tester.pump(_poll * 5);
      expect(sessions.reads, reads, reason: 'no retry loop');

      await tester.tap(find.byKey(const ValueKey('cloud-clone-recheck')));
      await tester.pump();
      await tester.pump();
      expect(find.byKey(const ValueKey('cloud-clone-card')), findsNothing, reason: 'a copy that is ready needs no words');
      expect(find.byKey(const ValueKey('cloud-clone-lost')), findsNothing);
      await close(tester);
    });

    testWidgets('leaving the page stops the polling', (tester) async {
      final sessions = _FakeSessions(record: record(clone: _clone('cloning')))..statusAnswers.add(_clone('cloning'));
      await open(tester, sessions);
      await tester.pump(_poll);
      await tester.pump();
      final reads = sessions.reads;
      await tester.pumpWidget(const SizedBox());
      await tester.pump(_poll * 10);
      expect(sessions.reads, reads);
    });

    testWidgets('an archived session has no checkout section', (tester) async {
      final sessions = _FakeSessions(
        record: CloudSession.fromJson({'session_id': 's1', 'repo': 'acme/api', 'status': 'done', 'archived_at': '2026-11-01T00:00:00Z'}),
      );
      await open(tester, sessions);
      expect(find.byKey(const ValueKey('cloud-clone-card')), findsNothing);
      await close(tester);
    });

    testWidgets('renders in Arabic', (tester) async {
      final sessions = _FakeSessions(record: record(clone: _clone('failed', reason: 'clone_timeout')));
      await open(tester, sessions, locale: const Locale('ar'));
      final ar = lookupAppLocalizations(const Locale('ar'));
      expect(find.text(ar.cloudCloneFailedTimeout), findsOneWidget);
      expect(find.text(ar.retry), findsOneWidget);
      await close(tester);
    });
  });
}
