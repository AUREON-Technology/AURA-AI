import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:aura_client/features/approvals/data/held_approvals.dart';
import 'package:aura_client/features/approvals/data/approvals_history.dart';
import 'package:aura_client/features/approvals/presentation/approvals_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';

Map<String, dynamic> row(String id, String status, {String tool = 'delete_task', String? decidedAt}) => {
      'approval_id': id,
      'status': status,
      'tool': tool,
      'created_at': '2026-12-01T10:00:00+00:00',
      'decided_at': decidedAt,
      'decided_via': decidedAt == null ? null : 'chat',
      'session_id': 's1',
    };

/// Answers from fixed pages; records the status and cursor each call asked for.
class FakeHistory implements ApprovalsHistoryClient {
  final calls = <(String?, String?)>[];
  final pages = <String?, ApprovalsPageResult>{};
  Object? failFirst;

  @override
  Future<ApprovalsPageResult> page({String? status, String? cursor, int limit = 30}) async {
    calls.add((status, cursor));
    if (failFirst != null && cursor == null) throw failFirst!;
    return pages[cursor] ?? const ApprovalsPageResult(records: [], nextCursor: null);
  }
}

ApprovalsPageResult pageOf(List<Map<String, dynamic>> rows, {String? next}) =>
    ApprovalsPageResult(records: rows.map(ApprovalRecord.fromJson).whereType<ApprovalRecord>().toList(), nextCursor: next);

Future<void> pump(WidgetTester tester, FakeHistory fake) async {
  await tester.pumpWidget(ProviderScope(
    overrides: [approvalsHistoryClientProvider.overrideWithValue(fake), heldApprovalsProvider.overrideWithValue(const [])],
    child: const MaterialApp(
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: ApprovalsPage(),
    ),
  ));
  await tester.pumpAndSettle();
}

void main() {
  group('ApprovalRecord', () {
    test('reads every status the ledger reports and keeps an unknown one as unknown', () {
      expect(approvalStateFromWire('pending'), ApprovalState.pending);
      expect(approvalStateFromWire('superseded'), ApprovalState.superseded);
      expect(approvalStateFromWire('something_new'), ApprovalState.unknown);
      expect(approvalStateFromWire(null), ApprovalState.unknown);
    });

    test('a row without an id is dropped, a row without dates still reads', () {
      expect(ApprovalRecord.fromJson({'status': 'pending'}), isNull);
      expect(ApprovalRecord.fromJson('nope'), isNull);
      final r = ApprovalRecord.fromJson({'approval_id': 'a1', 'status': 'approved', 'tool': 'x'})!;
      expect(r.createdAt, isNull);
      expect(r.decidedAt, isNull);
      expect(r.state, ApprovalState.approved);
    });
  });

  testWidgets('lists the ledger newest first with the word for each status', (tester) async {
    final fake = FakeHistory()
      ..pages[null] = pageOf([
        row('a1', 'pending'),
        row('a2', 'approved', tool: 'write_file', decidedAt: '2026-12-02T09:00:00+00:00'),
        row('a3', 'rejected', decidedAt: '2026-12-02T09:30:00+00:00'),
      ]);
    await pump(tester, fake);
    expect(find.text('Delete Task'), findsNWidgets(2));
    expect(find.text('Write a file'), findsOneWidget);
    // The filter chips use the same words, so look inside each row.
    Finder inRow(String id, String text) =>
        find.descendant(of: find.byKey(Key('approval-$id')), matching: find.textContaining(text));
    expect(inRow('a1', 'Waiting for you'), findsOneWidget);
    expect(inRow('a2', 'Approved'), findsOneWidget);
    expect(inRow('a3', 'Refused'), findsOneWidget);
    expect(find.byKey(const Key('approvals-load-more')), findsNothing);
  });

  testWidgets('an empty ledger says so', (tester) async {
    await pump(tester, FakeHistory());
    expect(find.byKey(const Key('approvals-empty')), findsOneWidget);
  });

  testWidgets('choosing a status asks the server for that status only', (tester) async {
    final fake = FakeHistory();
    await pump(tester, fake);
    await tester.tap(find.byKey(const Key('approvals-filter-rejected')));
    await tester.pumpAndSettle();
    expect(fake.calls.first, (null, null));
    expect(fake.calls.last, ('rejected', null));
  });

  testWidgets('load more follows the cursor and appends the next page', (tester) async {
    final fake = FakeHistory()
      ..pages[null] = pageOf([row('a1', 'pending')], next: 'c2')
      ..pages['c2'] = pageOf([row('a2', 'expired', tool: 'send_email')]);
    await pump(tester, fake);
    expect(find.text('Send Email'), findsNothing);
    await tester.tap(find.byKey(const Key('approvals-load-more')));
    await tester.pumpAndSettle();
    expect(find.text('Send Email'), findsOneWidget);
    expect(find.text('Delete Task'), findsOneWidget, reason: 'the first page stays');
    expect(find.byKey(const Key('approvals-load-more')), findsNothing, reason: 'no cursor left');
    expect(fake.calls.last, (null, 'c2'));
  });
}
