// ADR-047 (row 51): free-text feedback on a held plan, `POST /api/v3/chat/plan-feedback`.
//
// Contract from aura_core/api/v3.py (`chat_plan_feedback`) and planning/feedback.py
// (`PlanFeedbackResult.as_dict`): request {approval_ids, feedback, session_id}; answer {intent,
// revised, approved, plan[], pending_tool_calls[], actions, revision, note}. A revision issues NEW
// approval ids and the old ones stop working, so the client must swap them everywhere it holds
// them; every other outcome leaves the held plan as it was.
import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/engineer_confirmation_card.dart';
import 'package:drift/drift.dart' hide isNotNull, isNull;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _StubTokenManager extends TokenManager {
  _StubTokenManager(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

const _callOne = PendingToolCall(
  callId: 'step_s1',
  tool: 'run_command',
  arguments: {'command': 'migrate'},
  turnId: 'turn-1',
  approvalId: 'apr.old1.n1',
);
const _callTwo = PendingToolCall(
  callId: 'step_s2',
  tool: 'write_file',
  arguments: {'path': 'docs.md'},
  turnId: 'turn-1',
  approvalId: 'apr.old1.n2',
);
const _otherTurn = PendingToolCall(
  callId: 'step_s1',
  tool: 'run_command',
  arguments: {'command': 'other'},
  turnId: 'turn-2',
  approvalId: 'apr.other.n1',
);

Map<String, dynamic> _revisedAnswer() => {
      'intent': 'REVISE',
      'revised': true,
      'approved': false,
      'plan': [
        {'id': 's1', 'kind': 'tool', 'status': 'pending', 'description': 'Run the migration', 'tool': 'run_command'},
      ],
      'pending_tool_calls': [
        {
          'call_id': 'step_s1',
          'tool': 'run_command',
          'arguments': {'command': 'migrate'},
          'diff_preview': null,
          'approval_id': 'apr.new1.n1',
          'review': true,
          'headline': 'Run: migrate',
          'risk_flags': [],
        },
      ],
      'actions': ['removed step 2'],
      'revision': 1,
      'note': 'The plan was revised and is awaiting approval under new approval_ids; the old ones no longer work.',
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late ProviderContainer container;
  final requests = <http.Request>[];
  late http.Response Function(http.Request) respond;

  Future<void> insert(String id, String role, String content, int second, {String? turnId, TurnMeta? meta}) {
    return db.into(db.messages).insert(
          MessagesCompanion.insert(
            id: id,
            conversationId: 'conv-1',
            role: role,
            content: content,
            createdAt: DateTime(2026, 11, 30, 12, 0, second),
            turnMetaJson: Value(meta?.encode() ?? (turnId == null ? null : TurnMeta(turnId: turnId).encode())),
          ),
        );
  }

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    await EncryptionService.init();
    requests.clear();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    container = ProviderContainer(overrides: [
      databaseProvider.overrideWith((ref) => db),
      tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
      auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: MockClient((r) async {
            requests.add(r);
            return respond(r);
          }))),
    ]);
    await insert('u1', 'user', 'migrate then write docs', 1);
    await insert(
      'a1',
      'assistant',
      'Confirm?',
      2,
      meta: const TurnMeta(
        turnId: 'turn-1',
        needsConfirmation: true,
        pendingToolCalls: [_callOne, _callTwo],
      ),
    );
    container.read(pendingConfirmationProvider.notifier).addPending([_callOne, _callTwo, _otherTurn]);
  });

  tearDown(() async {
    container.dispose();
    await db.close();
  });

  Future<TurnMeta> savedTurn() async {
    final row = await (db.select(db.messages)..where((m) => m.id.equals('a1'))).getSingle();
    return TurnMeta.decode(row.turnMetaJson);
  }

  Future<PlanFeedbackOutcome> send(List<PendingToolCall> calls, [String text = 'do the migration first, drop the docs step']) {
    return container
        .read(chatRepositoryProvider)
        .revisePendingPlan(conversationId: 'conv-1', calls: calls, feedback: text);
  }

  test('sends every approval id of the turn with the feedback and the conversation as session', () async {
    respond = (_) => http.Response(jsonEncode(_revisedAnswer()), 200);
    await send([_callOne, _callTwo]);

    final request = requests.single;
    expect(request.method, 'POST');
    expect(request.url.path, '/api/v3/chat/plan-feedback');
    final body = jsonDecode(request.body) as Map<String, dynamic>;
    expect(body['approval_ids'], ['apr.old1.n1', 'apr.old1.n2']);
    expect(body['feedback'], 'do the migration first, drop the docs step');
    expect(body['session_id'], 'conv-1');
  });

  test('a revision replaces that turn\'s held calls with the new ids, in memory and on disk', () async {
    respond = (_) => http.Response(jsonEncode(_revisedAnswer()), 200);
    final outcome = await send([_callOne, _callTwo]);

    expect(outcome.status, PlanFeedbackStatus.revised);
    expect(outcome.calls.single.approvalId, 'apr.new1.n1');

    final inMemory = container.read(pendingConfirmationProvider);
    // The old ids are dead on the server, so neither may remain; the other turn is untouched.
    expect(inMemory.map((c) => c.approvalId), containsAll(['apr.other.n1', 'apr.new1.n1']));
    expect(inMemory.map((c) => c.approvalId), isNot(contains('apr.old1.n1')));
    expect(inMemory.map((c) => c.approvalId), isNot(contains('apr.old1.n2')));
    final fresh = inMemory.firstWhere((c) => c.approvalId == 'apr.new1.n1');
    expect(fresh.turnId, 'turn-1'); // still this bubble's turn
    expect(fresh.headline, 'Run: migrate');

    final saved = await savedTurn();
    expect(saved.pendingToolCalls.map((c) => c.approvalId), ['apr.new1.n1']);
    expect(saved.plan.single.description, 'Run the migration');
    expect(saved.revised, isTrue);
    expect(saved.confirmationResolved, isFalse);
  });

  test('a revised plan with nothing left to approve resolves the held turn', () async {
    respond = (_) => http.Response(jsonEncode({..._revisedAnswer(), 'pending_tool_calls': []}), 200);
    await send([_callOne, _callTwo]);

    expect((await savedTurn()).confirmationResolved, isTrue);
    expect(container.read(pendingConfirmationProvider).map((c) => c.turnId), ['turn-2']);
  });

  test('an approval or a question changes nothing and keeps the ids', () async {
    respond = (_) => http.Response(
          jsonEncode({
            'intent': 'APPROVE',
            'revised': false,
            'approved': true,
            'plan': [],
            'pending_tool_calls': [],
            'actions': [],
            'revision': 0,
            'note': 'Approved as written: send the approval_ids back to run it.',
            'approval_ids': ['apr.old1.n1', 'apr.old1.n2'],
          }),
          200,
        );
    final outcome = await send([_callOne, _callTwo], 'looks good');

    expect(outcome.status, PlanFeedbackStatus.unchanged);
    expect(outcome.approved, isTrue);
    expect(container.read(pendingConfirmationProvider), hasLength(3));
    expect((await savedTurn()).pendingToolCalls.map((c) => c.approvalId), ['apr.old1.n1', 'apr.old1.n2']);
  });

  test('409 confirmation_invalid (expired, used or not yours) is "expired" and changes nothing', () async {
    respond = (_) => http.Response(
          jsonEncode({'error': 'confirmation_invalid', 'message': 'that approval is no longer valid', 'retryable': false, 'details': {}}),
          409,
        );
    final outcome = await send([_callOne]);

    expect(outcome.status, PlanFeedbackStatus.expired);
    expect(container.read(pendingConfirmationProvider), hasLength(3));
  });

  test('500 planning_error (allowance used) leaves the original approvable', () async {
    respond = (_) => http.Response(
          jsonEncode({'error': 'planning_error', 'message': 'replanning limit reached', 'retryable': false, 'details': {}}),
          500,
        );
    final outcome = await send([_callOne]);

    expect(outcome.status, PlanFeedbackStatus.notRevisable);
    expect(container.read(pendingConfirmationProvider), hasLength(3));
    expect((await savedTurn()).pendingToolCalls.map((c) => c.approvalId), ['apr.old1.n1', 'apr.old1.n2']);
  });

  test('another failure is "failed" and changes nothing', () async {
    respond = (_) => http.Response('upstream down', 502);
    final outcome = await send([_callOne]);
    expect(outcome.status, PlanFeedbackStatus.failed);
    expect(container.read(pendingConfirmationProvider), hasLength(3));
  });

  test('nothing is sent for an empty note, a call with no approval id, or calls from two turns', () async {
    respond = (_) => http.Response('{}', 200);
    expect((await send([_callOne], '   ')).status, PlanFeedbackStatus.failed);
    expect((await send([const PendingToolCall(tool: 'x', turnId: 'turn-1')])).status, PlanFeedbackStatus.failed);
    expect((await send([_callOne, _otherTurn])).status, PlanFeedbackStatus.failed);
    expect(requests, isEmpty);
  });

  group('the card', () {
    Future<void> pump(WidgetTester tester, List<PendingToolCall> calls) async {
      await tester.pumpWidget(ProviderScope(
        overrides: [
          pendingConfirmationProvider.overrideWith(() => _Seeded(calls)),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.dark,
          home: Scaffold(body: SingleChildScrollView(child: EngineerConfirmationCard(turnId: 'turn-1'))),
        ),
      ));
      await tester.pumpAndSettle();
    }

    testWidgets('offers "Request changes" for a confirmable plan and opens a box with Send', (tester) async {
      await pump(tester, const [_callOne]);
      expect(find.text('Request changes'), findsOneWidget);

      await tester.tap(find.text('Request changes'));
      await tester.pumpAndSettle();
      expect(find.byType(TextField), findsOneWidget);
      expect(find.text('Send'), findsOneWidget);
    });

    testWidgets('does not offer it for a call the server gave no approval id', (tester) async {
      await pump(tester, const [PendingToolCall(callId: 'step_s1', tool: 'run_command', turnId: 'turn-1')]);
      expect(find.text('Request changes'), findsNothing);
    });

    testWidgets('does not offer it where the caller has its own confirm path (live voice)', (tester) async {
      await tester.pumpWidget(ProviderScope(
        child: MaterialApp(
          theme: AuraThemeV2.dark,
          home: Scaffold(
            body: EngineerConfirmationCard(calls: const [_callOne], onConfirm: () {}, onCancel: () {}),
          ),
        ),
      ));
      await tester.pumpAndSettle();
      expect(find.text('Request changes'), findsNothing);
    });

    testWidgets('the box stops at the 2000 characters the server accepts', (tester) async {
      await pump(tester, const [_callOne]);
      await tester.tap(find.text('Request changes'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), 'x' * 2500);
      expect(tester.widget<TextField>(find.byType(TextField)).controller!.text.length, 2000);
    });
  });
}

class _Seeded extends PendingConfirmation {
  _Seeded(this._seed);
  final List<PendingToolCall> _seed;
  @override
  List<PendingToolCall> build() => _seed;
}
