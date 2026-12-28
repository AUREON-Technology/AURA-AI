// KAN-314: approving and denying a cloud session's held calls from its page. The page and the card are
// the real ones; only the server's answers are scripted.
import 'dart:async';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/features/engineering/presentation/cloud_session_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

/// The server, as far as this page can tell: a session, its held calls, and the turns it runs.
class _Server implements CloudRunsClient {
  _Server({this.status = 'waiting_approval', List<CloudApproval> approvals = const []})
      : approvals = [...approvals];

  String status;
  List<CloudApproval> approvals;
  Object? listError;
  Object? rejectError;
  Object? startError;
  Completer<void>? startHold;

  /// (message, approval ids) of every turn started.
  final turns = <(String, List<String>)>[];
  final rejected = <String>[];

  /// What following a run answers, in order; the last repeats.
  final pages = <CloudRunPage>[];

  /// What each finished run leaves on the list, in order.
  final leaves = <List<CloudApproval>>[];

  void decide(String state) => approvals = [
        for (final a in approvals)
          CloudApproval(approvalId: a.approvalId, tool: a.tool, state: state, turnId: a.turnId, expiresAt: a.expiresAt),
      ];

  Future<void> reject(String approvalId) async {
    if (rejectError != null) throw rejectError!;
    rejected.add(approvalId);
    decide('rejected');
    status = 'stopped';
  }

  @override
  Future<CloudRun> start({
    required String sessionId,
    required String message,
    List<String> approvalIds = const [],
  }) async {
    turns.add((message, approvalIds));
    await startHold?.future;
    if (startError != null) throw startError!;
    if (approvalIds.isNotEmpty) decide('approved');
    return CloudRun('run${turns.length}');
  }

  @override
  Future<CloudRunPage> events(String runId, {int after = 0, Duration wait = CloudRunsClient.pollWait}) async {
    final next = pages.length > 1 ? pages.removeAt(0) : pages.first;
    if (next.done) {
      status = next.status;
      if (leaves.isNotEmpty) approvals = leaves.removeAt(0);
    }
    return next;
  }

  @override
  Future<String> stop(String runId) => throw UnimplementedError();
}

class _Sessions extends Fake implements CloudSessionsClient {
  _Sessions(this.server);

  final _Server server;

  @override
  Future<CloudSession> get(String id) async =>
      CloudSession(sessionId: 's1', repo: 'acme/api', status: server.status);
}

class _Approvals implements CloudApprovalsClient {
  _Approvals(this.server);

  final _Server server;

  @override
  Future<List<CloudApproval>> list(String sessionId) async {
    if (server.listError != null) throw server.listError!;
    return server.approvals;
  }

  @override
  Future<void> reject(String sessionId, String approvalId) => server.reject(approvalId);
}

CloudApproval _held(String id, {String tool = 'git_push', String state = 'pending', String turn = 't1', DateTime? expires}) =>
    CloudApproval(
      approvalId: id,
      tool: tool,
      state: state,
      turnId: turn,
      expiresAt: expires ?? DateTime.now().add(const Duration(hours: 20)),
    );

CloudRunPage _done({String status = 'done', String text = '', List<Map<String, dynamic>> holding = const []}) =>
    CloudRunPage(
      status: status,
      frames: [
        if (text.isNotEmpty) CloudRunFrame(seq: 1, type: 'token', data: {'text': text}),
        CloudRunFrame(seq: 2, type: 'done', data: {'type': 'done', 'pending_tool_calls': holding}),
      ],
      lastSeq: 2,
      gap: false,
      done: true,
    );

void main() {
  Future<void> open(
    WidgetTester tester,
    _Server server, {
    Object? preview = const [
      HeldCallPreview(
        approvalId: 'a1',
        tool: 'git_push',
        headline: 'Push fix/login to acme/api',
        riskFlags: [RiskFlag(code: 'remote_write', level: 'medium', text: 'publishes commits')],
      ),
    ],
    String? first,
    Locale locale = const Locale('en'),
  }) async {
    tester.view.physicalSize = const Size(420, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(ProviderScope(
      retry: (_, _) => null,
      overrides: [
        cloudSessionsClientProvider.overrideWithValue(_Sessions(server)),
        cloudRunsClientProvider.overrideWithValue(server),
        cloudApprovalsClientProvider.overrideWithValue(_Approvals(server)),
        serverApprovalPreviewProvider.overrideWith((ref, id) async {
          if (preview is List<HeldCallPreview>) return preview;
          throw preview!;
        }),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: CloudSessionPage(sessionId: 's1', initialMessage: first, pollGap: Duration.zero),
      ),
    ));
    await tester.pumpAndSettle();
  }

  final approve = find.widgetWithText(AuraButton, _en.engineerApprove);
  final deny = find.widgetWithText(AuraButton, _en.engineerDeny);

  testWidgets('a waiting session opened later says what would run, where, and until when', (tester) async {
    await open(tester, _Server(approvals: [_held('a1')]));
    expect(find.text('Push fix/login to acme/api'), findsOneWidget);
    expect(find.text(_en.engineerApprovalRunsOnServer), findsOneWidget);
    expect(find.byKey(const Key('approval-expiry')), findsOneWidget);
    expect(find.text(_en.chatConfirmDetails), findsNothing, reason: 'there is no detail to open');
    expect(approve, findsOneWidget);
    expect(deny, findsOneWidget);
  });

  testWidgets('Approve resumes the held turn and the page follows it to its end', (tester) async {
    final server = _Server(approvals: [_held('a1')])..pages.add(_done(text: 'Pushed.'));
    await open(tester, server);
    await tester.tap(approve);
    await tester.pumpAndSettle();
    expect(server.turns.single.$1, 'approve');
    expect(server.turns.single.$2, ['a1']);
    expect(find.text('Pushed.'), findsOneWidget);
    expect(find.text('approve'), findsNothing, reason: 'the person did not write that');
    expect(approve, findsNothing);
    expect(find.text(_en.engineerCloudStatusDone), findsOneWidget);
  });

  testWidgets('two quick taps on Approve start one turn', (tester) async {
    final server = _Server(approvals: [_held('a1')])
      ..pages.add(_done())
      ..startHold = Completer<void>();
    await open(tester, server);
    await tester.tap(approve);
    await tester.pump();
    await tester.tap(approve, warnIfMissed: false);
    await tester.pump();
    expect(server.turns, hasLength(1));
    server.startHold!.complete();
    await tester.pumpAndSettle();
    expect(server.turns, hasLength(1));
  });

  testWidgets('Deny refuses the turn, says nothing ran, and starts nothing', (tester) async {
    final server = _Server(approvals: [_held('a1')]);
    await open(tester, server);
    await tester.tap(deny);
    await tester.pumpAndSettle();
    expect(server.rejected, ['a1']);
    expect(server.turns, isEmpty);
    expect(find.text(_en.engineerCloudApprovalDenied), findsOneWidget);
    expect(find.text(_en.engineerCloudStatusStopped), findsOneWidget);
    expect(approve, findsNothing);
  });

  testWidgets('a No that did not reach the server says so and stays answerable', (tester) async {
    final server = _Server(approvals: [_held('a1')])..rejectError = Exception('offline');
    await open(tester, server);
    await tester.tap(deny);
    await tester.pumpAndSettle();
    expect(find.text(_en.engineerRejectNotDelivered), findsOneWidget);
    expect(approve, findsOneWidget);
  });

  testWidgets('a call decided on another device meanwhile shows what became of it', (tester) async {
    final server = _Server(approvals: [_held('a1')])
      ..rejectError =
          const AuraApiError(error: 'conflict', message: 'approved', retryable: false, statusCode: 409);
    await open(tester, server);
    server.decide('approved');
    await tester.tap(deny);
    await tester.pumpAndSettle();
    expect(find.text(_en.engineerCloudApprovalElsewhere), findsOneWidget);
    expect(find.text(_en.engineerRejectNotDelivered), findsNothing);

    server
      ..status = 'done'
      ..approvals = [];
    await tester.tap(find.byKey(const ValueKey('cloud-approval-again')));
    await tester.pumpAndSettle();
    expect(find.text(_en.engineerCloudStatusDone), findsOneWidget);
    expect(find.text(_en.engineerCloudApprovalElsewhere), findsNothing);
  });

  testWidgets('an approval that was refused keeps the card and gives the reason in words', (tester) async {
    final server = _Server(approvals: [_held('a1')])
      ..startError = const AuraApiError(
          error: 'sandbox_hours_exhausted', message: 'x', retryable: false, statusCode: 429);
    await open(tester, server);
    await tester.tap(approve);
    await tester.pumpAndSettle();
    expect(find.text(_en.engineerCloudReasonHours), findsOneWidget);
    expect(approve, findsOneWidget);

    server.startError = Exception('offline');
    await tester.tap(approve);
    await tester.pumpAndSettle();
    expect(find.text(_en.engineerCloudApproveFailed), findsOneWidget);
  });

  testWidgets('what cannot be described cannot be approved, only denied', (tester) async {
    final server = _Server(approvals: [_held('a1')]);
    await open(tester, server, preview: Exception('down'));
    expect(find.text(_en.engineerCloudApprovalTools('git_push')), findsOneWidget);
    expect(find.byKey(const ValueKey('cloud-approval-preview-failed')), findsOneWidget);
    expect(approve, findsNothing);
    await tester.tap(find.byKey(const ValueKey('cloud-approval-deny')));
    await tester.pumpAndSettle();
    expect(server.rejected, ['a1']);
  });

  testWidgets('a turn followed to its hold shows the whole command, and can hold again after Approve',
      (tester) async {
    Map<String, dynamic> call(String id, String command) => {
          'approval_id': id,
          'tool': 'run_command',
          'arguments': {'command': command},
          'headline': 'Run: ${command.split('\n').first}',
          'risk_flags': const [],
        };
    final server = _Server(status: 'running')
      ..pages.addAll([
        _done(status: 'waiting_approval', holding: [call('a1', 'npm ci\nnpm test')]),
        _done(status: 'waiting_approval', holding: [call('a2', 'git push')]),
        _done(text: 'All done.'),
      ])
      ..leaves.addAll([
        [_held('a1', tool: 'run_command')],
        [_held('a2', tool: 'run_command', turn: 't2'), _held('a1', tool: 'run_command', state: 'approved')],
      ]);
    await open(tester, server, first: 'Run the tests', preview: Exception('never needed'));
    expect(find.text('Run: npm ci'), findsOneWidget);
    await tester.tap(find.text(_en.chatConfirmDetails));
    await tester.pumpAndSettle();
    expect(find.textContaining('npm test', findRichText: true), findsWidgets);

    // The resumed turn stops at a second call: it needs its own yes.
    await tester.ensureVisible(approve);
    await tester.tap(approve);
    await tester.pumpAndSettle();
    expect(find.text('Run: git push'), findsOneWidget);
    await tester.ensureVisible(approve);
    await tester.tap(approve);
    await tester.pumpAndSettle();
    expect(server.turns.map((t) => t.$2), [
      isEmpty,
      ['a1'],
      ['a2'],
    ]);
    expect(find.text('All done.'), findsOneWidget);
  });

  testWidgets('with several calls, only the ticked ones are approved', (tester) async {
    final server = _Server(approvals: [_held('a1'), _held('a2', tool: 'run_command')])..pages.add(_done());
    await open(tester, server, preview: const [
      HeldCallPreview(approvalId: 'a1', tool: 'git_push', headline: 'Push fix/login'),
      HeldCallPreview(approvalId: 'a2', tool: 'run_command', headline: 'Run: rm -rf build'),
    ]);
    await tester.tap(find.byType(Checkbox).last);
    await tester.pumpAndSettle();
    await tester.tap(find.text(_en.chatConfirmSelected));
    await tester.pumpAndSettle();
    expect(server.turns.single.$2, ['a1']);
  });

  testWidgets('expired, already denied, gone, and unreadable each have their words and no Approve', (tester) async {
    for (final (approvals, error, words) in [
      ([_held('a1', state: 'expired')], null, _en.engineerCloudApprovalExpired),
      ([_held('a1', state: 'rejected')], null, _en.engineerCloudApprovalDenied),
      (<CloudApproval>[], null, _en.engineerCloudApprovalGone),
      (<CloudApproval>[], Exception('offline'), _en.engineerCloudApprovalLoadFailed),
    ]) {
      await open(tester, _Server(approvals: approvals)..listError = error);
      expect(find.text(words), findsOneWidget, reason: words);
      expect(approve, findsNothing, reason: words);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('a card left open past its time stops offering Approve', (tester) async {
    await open(tester, _Server(approvals: [_held('a1', expires: DateTime.now().subtract(const Duration(minutes: 1)))]));
    expect(find.text(_en.engineerApprovalExpired), findsOneWidget);
    expect(tester.widget<AuraButton>(approve).onPressed, isNull);
  });

  testWidgets('a session that waits for nothing shows nothing, even when the list cannot be read', (tester) async {
    await open(tester, _Server(status: 'done')..listError = Exception('offline'));
    expect(find.text(_en.engineerCloudApprovalLoadFailed), findsNothing);
    expect(find.byKey(const ValueKey('cloud-approval')), findsNothing);
  });

  testWidgets('an approval that could not be carried out stays approvable after the turn failed', (tester) async {
    await open(tester, _Server(status: 'failed', approvals: [_held('a1')]));
    expect(approve, findsOneWidget);
  });

  testWidgets('Arabic, right to left, on a narrow phone with large text: no overflow', (tester) async {
    tester.platformDispatcher.textScaleFactorTestValue = 1.6;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await open(tester, _Server(approvals: [_held('a1')]), locale: const Locale('ar'));
    tester.view.physicalSize = const Size(320, 700);
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    final ar = lookupAppLocalizations(const Locale('ar'));
    expect(find.text(ar.engineerApprove, skipOffstage: false), findsOneWidget);
  });
}
