// Plan mode and definition of done (ADR-040 `plan_mode`, ADR-047 `success_criteria`): what a
// conversation's choice puts on the request, how it is remembered per conversation on this device,
// what the sheet offers and says, and how the server's decision is read back from the `done` frame.
import 'dart:convert';

import 'package:aura_client/core/ai/chat_plan_choice.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_composer.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_plan_sheet.dart';
import 'package:aura_client/features/chat/presentation/widgets/turn_status_row.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final en = lookupAppLocalizations(const Locale('en'));

  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('request fields', () {
    test('Automatic adds nothing, so the body is what it was before the plan sheet', () {
      expect(ChatPlanChoice.automatic.toRequestFields(), isEmpty);
      final body = chatStreamBody(message: 'hi', sessionId: 's', agentId: 'orchestrator');
      expect(body.containsKey('plan_mode'), isFalse);
      expect(body.containsKey('success_criteria'), isFalse);
    });

    test('a mode goes as plan_mode and criteria as success_criteria', () {
      const choice = ChatPlanChoice(mode: 'review', criteria: ['All tests pass', 'No new lint errors']);
      expect(choice.toRequestFields(), {
        'plan_mode': 'review',
        'success_criteria': ['All tests pass', 'No new lint errors'],
      });
      final body = chatStreamBody(
        message: 'hi', sessionId: 's', agentId: 'engineer', planFields: choice.toRequestFields(),
      );
      expect(body['plan_mode'], 'review');
      expect(body['success_criteria'], ['All tests pass', 'No new lint errors']);
      expect(body['message'], 'hi', reason: 'the plan fields sit beside the rest, not over it');
    });

    test('criteria alone send no plan_mode, and a mode alone sends no criteria', () {
      expect(const ChatPlanChoice(criteria: ['done']).toRequestFields(), {'success_criteria': ['done']});
      expect(const ChatPlanChoice(mode: 'fast').toRequestFields(), {'plan_mode': 'fast'});
    });
  });

  group('criteria are bounded the way the server bounds them', () {
    test('trimmed, de-duplicated, blanks dropped, at most 20 of 300 characters', () {
      final out = normaliseCriteria([
        '  tests   pass ',
        'tests pass',
        '   ',
        'x' * 400,
        for (var i = 0; i < 30; i++) 'item $i',
      ]);
      expect(out.first, 'tests pass');
      expect(out[1].length, kMaxCriterionChars);
      expect(out.length, kMaxCriteria);
      expect(out.toSet().length, out.length);
    });
  });

  group('stored choice', () {
    test('a missing or unreadable value is Automatic, never an error', () {
      expect(ChatPlanChoice.fromStored(null), ChatPlanChoice.automatic);
      expect(ChatPlanChoice.fromStored(''), ChatPlanChoice.automatic);
      expect(ChatPlanChoice.fromStored('not json'), ChatPlanChoice.automatic);
      expect(ChatPlanChoice.fromStored('[1]'), ChatPlanChoice.automatic);
      expect(ChatPlanChoice.fromStored('{"plan_mode": 7, "success_criteria": "x"}'), ChatPlanChoice.automatic);
    });

    test('a mode this app does not offer is dropped, not sent', () {
      expect(ChatPlanChoice.fromStored('{"plan_mode":"auto"}').mode, isNull);
      expect(ChatPlanChoice.fromStored('{"plan_mode":"turbo"}').mode, isNull);
      expect(ChatPlanChoice.fromStored('{"plan_mode":"review"}').mode, 'review');
    });

    test('each conversation keeps its own, and Automatic removes the entry', () async {
      const store = ChatPlanChoiceStore();
      await store.save('a', const ChatPlanChoice(mode: 'plan'));
      await store.save('b', const ChatPlanChoice(mode: 'fast', criteria: ['ship it']));

      expect(await store.load('a'), const ChatPlanChoice(mode: 'plan'));
      expect(await store.load('b'), const ChatPlanChoice(mode: 'fast', criteria: ['ship it']));
      expect(await store.load('c'), ChatPlanChoice.automatic, reason: 'a new chat starts Automatic');

      await store.save('a', ChatPlanChoice.automatic);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getKeys().where((k) => k.contains('plan_choice')), ['chat.plan_choice.b']);
    });

    test('clearing the criteria keeps the mode', () async {
      const store = ChatPlanChoiceStore();
      await store.save('a', const ChatPlanChoice(mode: 'review', criteria: ['x']));
      expect(await store.clearCriteria('a'), isTrue);
      expect(await store.load('a'), const ChatPlanChoice(mode: 'review'));
      expect(await store.clearCriteria('a'), isFalse, reason: 'nothing left to clear');
    });

    test('the notifier loads what was stored and writes changes through', () async {
      SharedPreferences.setMockInitialValues({'chat.plan_choice.a': '{"plan_mode":"plan"}'});
      final container = ProviderContainer();
      addTearDown(container.dispose);

      container.listen(chatPlanChoiceProvider('a'), (_, _) {});
      expect(container.read(chatPlanChoiceProvider('a')), ChatPlanChoice.automatic, reason: 'until the device answers');
      await Future<void>.delayed(Duration.zero);
      await Future<void>.delayed(Duration.zero);
      expect(container.read(chatPlanChoiceProvider('a')).mode, 'plan');

      final notifier = container.read(chatPlanChoiceProvider('a').notifier);
      await notifier.setMode('review');
      await notifier.setCriteria(['  a ', 'a', 'b']);
      expect(await const ChatPlanChoiceStore().load('a'), const ChatPlanChoice(mode: 'review', criteria: ['a', 'b']));
      await notifier.setMode(null);
      expect(await const ChatPlanChoiceStore().load('a'), const ChatPlanChoice(criteria: ['a', 'b']));
      expect(container.read(chatPlanChoiceProvider('b')), ChatPlanChoice.automatic);
    });
  });

  group('what the server decided', () {
    test('the done frame carries plan_mode and the acceptance verdict', () {
      final meta = TurnMeta.fromJson({
        'turn_id': 't1',
        'plan_mode': {
          'requested': 'fast',
          'effective': 'plan',
          'reason': 'side_effecting_request',
          'planned': true,
          'escalated_from': 'fast',
          'awaiting_approval': false,
        },
        'agent_loop': {
          'stop_reason': 'completed',
          'acceptance': {
            'status': 'unmet',
            'met': ['a'],
            'unmet': ['b'],
            'unverified': ['c', 'd'],
            'basis': {'a': 'a tool result affirms it'},
          },
        },
      });
      expect(meta.planMode!.requested, 'fast');
      expect(meta.planMode!.effective, 'plan');
      expect(meta.planMode!.escalated, isTrue);
      expect(meta.acceptance!.status, 'unmet');
      expect((meta.acceptance!.met, meta.acceptance!.unmet, meta.acceptance!.unverified), (1, 1, 2));
      expect(meta.acceptance!.total, 4);
      expect(meta.loopStopReason, 'completed');
    });

    test('it survives being stored and read back, and carries counts, never the criteria text', () {
      final original = TurnMeta.fromJson({
        'plan_mode': {'requested': 'review', 'effective': 'review', 'reason': 'requested', 'planned': true,
            'awaiting_approval': true},
        'agent_loop': {'acceptance': {'status': 'met', 'met': ['secret criterion'], 'unmet': [], 'unverified': []}},
      });
      final encoded = original.encode();
      expect(encoded, isNot(contains('secret criterion')));
      final back = TurnMeta.decode(encoded);
      expect(back.planMode!.awaitingApproval, isTrue);
      expect(back.acceptance!.status, 'met');
      expect(back.acceptance!.met, 1);
    });

    test('a turn from a backend without either field has neither', () {
      final meta = TurnMeta.fromJson({'turn_id': 't1'});
      expect(meta.planMode, isNull);
      expect(meta.acceptance, isNull);
      expect(TurnMeta.decode(meta.encode()).planMode, isNull);
    });

    test('only a mode the person chose can be called escalated or unfulfilled', () {
      // Fast raised to planning because the request asks for an action.
      expect(const PlanModeDecision(requested: 'fast', effective: 'plan', planned: true, escalatedFrom: 'fast').escalated,
          isTrue);
      // A plan was asked for and the server could not plan (no tools, planning off).
      expect(const PlanModeDecision(requested: 'plan', effective: 'plan', planned: false, reason: 'no_tools_or_planner')
          .askedForPlanButNone, isTrue);
      expect(const PlanModeDecision(requested: 'review', effective: 'review', planned: false).askedForPlanButNone,
          isTrue);
      // Ordinary turns say nothing.
      expect(const PlanModeDecision(requested: null, effective: 'default', planned: false).askedForPlanButNone, isFalse);
      expect(const PlanModeDecision(requested: 'fast', effective: 'fast', planned: false).askedForPlanButNone, isFalse);
      expect(const PlanModeDecision(requested: 'plan', effective: 'plan', planned: true).askedForPlanButNone, isFalse);
    });
  });

  group('widgets', () {
    late AppDatabase db;
    late ProviderContainer container;

    setUp(() async {
      await EncryptionService.init();
      db = AppDatabase.forTesting(NativeDatabase.memory());
      container = ProviderContainer(overrides: [databaseProvider.overrideWith((ref) => db)]);
    });

    tearDown(() async {
      container.dispose();
      await db.close();
    });

    Future<void> pump(WidgetTester tester, Widget child) async {
      tester.view.physicalSize = const Size(900, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(UncontrolledProviderScope(
        container: container,
        child: MaterialApp(
          theme: AuraThemeV2.light,
          localizationsDelegates: const [
            AppLocalizations.delegate,
            GlobalMaterialLocalizations.delegate,
            GlobalWidgetsLocalizations.delegate,
            GlobalCupertinoLocalizations.delegate,
          ],
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: child),
        ),
      ));
      for (var i = 0; i < 5; i++) {
        await tester.pump(const Duration(milliseconds: 10));
      }
    }

    Future<void> tearDownTree(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 1));
    }

    testWidgets('the sheet picks a mode for this conversation only and stores it', (tester) async {
      await pump(tester, const ChatPlanSheet(conversationId: 'conv-1'));

      expect(find.text(en.chatPlanSheetTitle), findsOneWidget);
      for (final key in ['automatic', 'fast', 'plan', 'review']) {
        expect(find.byKey(Key('chat-plan-mode-$key')), findsOneWidget);
      }
      expect(container.read(chatPlanChoiceProvider('conv-1')).mode, isNull);

      await tester.tap(find.byKey(const Key('chat-plan-mode-review')));
      await tester.pump();
      expect(container.read(chatPlanChoiceProvider('conv-1')).mode, 'review');
      expect(container.read(chatPlanChoiceProvider('conv-2')).mode, isNull);
      expect((await const ChatPlanChoiceStore().load('conv-1')).mode, 'review');

      await tester.tap(find.byKey(const Key('chat-plan-mode-automatic')));
      await tester.pump();
      expect(await const ChatPlanChoiceStore().load('conv-1'), ChatPlanChoice.automatic);
      await tearDownTree(tester);
    });

    testWidgets('a definition of done is added, shown, removed, and capped at 20', (tester) async {
      await pump(tester, const ChatPlanSheet(conversationId: 'conv-1'));
      // The promise is limited to what the backend does.
      expect(find.textContaining('not against the answer'), findsOneWidget);

      await tester.enterText(find.byKey(const Key('chat-plan-criterion-field')), 'All tests pass');
      await tester.tap(find.byKey(const Key('chat-plan-criterion-add')));
      await tester.pump();
      expect(find.text('All tests pass'), findsOneWidget);
      expect(container.read(chatPlanChoiceProvider('conv-1')).criteria, ['All tests pass']);

      await tester.tap(find.byTooltip(en.chatPlanCriterionRemove('All tests pass')));
      await tester.pump();
      expect(find.text('All tests pass'), findsNothing);
      expect(container.read(chatPlanChoiceProvider('conv-1')).criteria, isEmpty);

      await container
          .read(chatPlanChoiceProvider('conv-1').notifier)
          .setCriteria([for (var i = 0; i < kMaxCriteria; i++) 'item $i']);
      await tester.pump();
      expect(find.byKey(const Key('chat-plan-criterion-field')), findsNothing, reason: 'the list is full');
      // Past twenty tiles: the note sits at the foot of a scrolling list.
      await tester.scrollUntilVisible(find.text(en.chatPlanCriteriaFull(kMaxCriteria)), 200);
      expect(find.text(en.chatPlanCriteriaFull(kMaxCriteria)), findsOneWidget);
      await tearDownTree(tester);
    });

    testWidgets('the sheet says when tools are off, because nothing is planned then', (tester) async {
      await pump(tester, const ChatPlanSheet(conversationId: 'conv-1'));
      expect(find.byKey(const Key('chat-plan-tools-off')), findsNothing);
      container.read(chatViewModelProvider.notifier).setUseTools(false);
      await tester.pump();
      expect(find.byKey(const Key('chat-plan-tools-off')), findsOneWidget);
      await tearDownTree(tester);
    });

    testWidgets('the composer menu opens the sheet, and a dot shows a non-default choice', (tester) async {
      await pump(tester, const Center(child: ContextOptionsButton(enabled: true, conversationId: 'conv-1')));
      Badge badge() => tester.widget<Badge>(
            find.descendant(of: find.byKey(const ValueKey('chat-options-button')), matching: find.byType(Badge)),
          );
      expect(badge().isLabelVisible, isFalse);

      await tester.tap(find.byKey(const ValueKey('chat-options-button')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('chat-option-plan')));
      await tester.pumpAndSettle();
      expect(find.text(en.chatPlanSheetTitle), findsOneWidget);

      await tester.tap(find.byKey(const Key('chat-plan-mode-plan')));
      await tester.pump();
      await tester.tapAt(const Offset(10, 10)); // dismiss the sheet
      await tester.pumpAndSettle();
      expect(badge().isLabelVisible, isTrue);
      await tearDownTree(tester);
    });

    testWidgets('without a conversation the menu has no plan entry', (tester) async {
      await pump(tester, const Center(child: ContextOptionsButton(enabled: true)));
      await tester.tap(find.byKey(const ValueKey('chat-options-button')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('chat-option-plan')), findsNothing);
      await tearDownTree(tester);
    });

    testWidgets('under an answer: Fast raised to planning, an unfulfilled plan, and the verdict', (tester) async {
      Future<void> show(TurnMeta meta) =>
          pump(tester, SingleChildScrollView(child: TurnStatusRow(meta: meta, hasCitations: true)));

      await show(const TurnMeta(
        planMode: PlanModeDecision(requested: 'fast', effective: 'plan', planned: true, escalatedFrom: 'fast'),
      ));
      expect(find.text(en.chatTurnPlanEscalated), findsOneWidget);

      await show(const TurnMeta(
        planMode: PlanModeDecision(requested: 'plan', effective: 'plan', planned: false, reason: 'no_tools_or_planner'),
      ));
      expect(find.text(en.chatTurnPlanUnavailable), findsOneWidget);

      await show(const TurnMeta(
        acceptance: AcceptanceResult(status: 'unmet', met: 1, unmet: 1, unverified: 1),
      ));
      expect(
        find.text('Definition of done: 1 of 3 shown met by the tool results (1 not met, 1 unverified).'),
        findsOneWidget,
      );

      // Nothing asked, nothing said: an ordinary turn shows none of these.
      await show(const TurnMeta(planMode: PlanModeDecision(effective: 'default', reason: 'heuristics')));
      expect(find.byKey(const Key('turn-plan-escalated')), findsNothing);
      expect(find.byKey(const Key('turn-plan-unavailable')), findsNothing);
      expect(find.byKey(const Key('turn-acceptance')), findsNothing);
      await tearDownTree(tester);
    });
  });

  test('the request body is valid JSON with the new fields', () {
    final body = jsonEncode(chatStreamBody(
      message: 'm',
      sessionId: 's',
      agentId: 'engineer',
      planFields: const ChatPlanChoice(mode: 'plan', criteria: ['x']).toRequestFields(),
    ));
    expect(jsonDecode(body), containsPair('plan_mode', 'plan'));
  });
}
