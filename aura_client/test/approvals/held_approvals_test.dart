// The approval center (UX-07): every held call that waits on the person, across chats, from this
// device's replies and the server's pending list. It finds them; it never decides them.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/features/approvals/data/held_approvals.dart';
import 'package:aura_client/features/approvals/presentation/held_approvals_section.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final _now = DateTime(2026, 12, 11, 12);

Message _reply(String conversationId, TurnMeta meta, {Duration age = const Duration(minutes: 5)}) => Message(
      id: 'm-$conversationId',
      conversationId: conversationId,
      role: 'assistant',
      content: 'I need your approval.',
      createdAt: _now.subtract(age),
      turnMetaJson: meta.encode(),
    );

ServerApproval _server(String id, String? session, {String tool = 'delete_task', DateTime? expiresAt}) =>
    ServerApproval(approvalId: id, tool: tool, sessionId: session, turnId: 't', expiresAt: expiresAt);

void main() {
  test('a call held on this device is listed with its headline, until its window closes', () {
    final reply = _reply(
      'c1',
      const TurnMeta(pendingToolCalls: [
        PendingToolCall(tool: 'run_command', approvalId: 'a1', headline: 'Run: npm test'),
        PendingToolCall(tool: 'git_commit', approvalId: 'a2'),
      ]),
    );
    final groups = heldApprovalGroupsFrom(replies: {'c1': reply}, server: const [], titles: {'c1': 'Fix tests'}, now: _now);
    expect(groups, hasLength(1));
    expect(groups.single.title, 'Fix tests');
    expect(groups.single.calls, ['Run: npm test', 'git_commit']);
    expect(groups.single.onThisDevice, isTrue);
    expect(groups.single.expiresAt, reply.createdAt.add(kHeldTurnTtl));

    final old = _reply('c1', const TurnMeta(pendingToolCalls: [PendingToolCall(tool: 'x', approvalId: 'a1')]),
        age: kHeldTurnTtl + const Duration(minutes: 1));
    expect(heldApprovalGroupsFrom(replies: {'c1': old}, server: const [], titles: const {}, now: _now), isEmpty);
  });

  test('a decided call is not listed', () {
    final reply = _reply(
      'c1',
      const TurnMeta(pendingToolCalls: [PendingToolCall(tool: 'x', approvalId: 'a1')], confirmationResolved: true),
    );
    expect(heldApprovalGroupsFrom(replies: {'c1': reply}, server: const [], titles: const {}, now: _now), isEmpty);
  });

  test('a server row this device already holds is listed once; others say they came from another device', () {
    final reply = _reply('c1', const TurnMeta(pendingToolCalls: [PendingToolCall(tool: 'x', approvalId: 'a1')]));
    final groups = heldApprovalGroupsFrom(
      replies: {'c1': reply},
      server: [
        _server('a1', 'c1'),
        _server('b1', 'c2', tool: 'send_email', expiresAt: _now.add(const Duration(minutes: 2))),
        _server('b2', 'c2', tool: 'delete_task', expiresAt: _now.add(const Duration(minutes: 30))),
        _server('b3', 'c3', expiresAt: _now.subtract(const Duration(minutes: 1))),
      ],
      titles: const {'c1': 'Here'},
      now: _now,
    );
    // Soonest to expire first; the expired server row is gone.
    expect(groups.map((g) => g.conversationId), ['c2', 'c1']);
    expect(groups.first.onThisDevice, isFalse);
    expect(groups.first.calls, ['send_email', 'delete_task']);
    expect(groups.first.title, isNull);
    expect(groups.first.expiresAt, _now.add(const Duration(minutes: 2)));
  });

  Future<void> pump(WidgetTester tester, List<HeldApprovalGroup> groups) async {
    await tester.pumpWidget(ProviderScope(
      overrides: [heldApprovalsProvider.overrideWithValue(groups)],
      child: const MaterialApp(
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: Column(children: [HeldApprovalsSection()])),
      ),
    ));
    await tester.pumpAndSettle();
  }

  testWidgets('shows nothing when no call waits', (tester) async {
    await pump(tester, const []);
    expect(find.byKey(const Key('held-approvals')), findsNothing);
  });

  testWidgets('lists the waiting calls, says none has run, and offers only a way to the chat', (tester) async {
    await pump(tester, [
      HeldApprovalGroup(conversationId: 'c1', title: 'Fix tests', calls: const ['Run: npm test'], onThisDevice: true, expiresAt: _now),
      const HeldApprovalGroup(conversationId: 'c2', title: null, calls: ['send_email'], onThisDevice: false, expiresAt: null),
    ]);
    expect(find.text('Waiting for your answer'), findsOneWidget);
    expect(find.textContaining('None of these has run'), findsOneWidget);
    expect(find.text('Fix tests'), findsOneWidget);
    expect(find.text('A chat not on this device yet'), findsOneWidget);
    expect(find.textContaining('Raised on another device'), findsOneWidget);
    expect(find.text('Open chat'), findsNWidgets(2));
    // Nothing here approves, refuses or claims a call ran.
    expect(find.textContaining('Approve'), findsNothing);
    expect(find.textContaining('Approved'), findsNothing);
    expect(find.textContaining('Refuse'), findsNothing);
  });
}
