// ADR-079: chat no longer asks the person to pick a persona. It sends `agent: "auto"`, tells the
// server who answered last (`previous_agent`), and labels each reply with the agent the server
// picked and the helpers that answered parts of it.
import 'package:aura_client/core/ai/chat_previous_agent.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/features/chat/data/active_agent.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/persona_badge.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

const _teamRoute = {
  'method': 'model',
  'lead': 'finance_advisor',
  'agents': [
    {'id': 'finance_advisor', 'name': 'Finance Advisor', 'role': 'lead', 'status': 'done'},
    {'id': 'research_agent', 'name': 'Research Agent', 'role': 'helper', 'status': 'done', 'task': 'Find rates'},
    {'id': 'task_planner', 'name': 'Task Planner', 'role': 'helper', 'status': 'timeout', 'task': 'Plan it'},
  ],
};

void main() {
  group('the chat sends every message for automatic routing', () {
    test('the active persona is "auto" unless a surface pins one', () {
      final container = ProviderContainer();
      addTearDown(container.dispose);
      expect(container.read(activeAgentIdProvider), kAutoAgentId);
    });

    test('an automatic turn names the agent that answered last', () {
      final body = chatStreamBody(message: 'and next week?', sessionId: 's', agentId: 'auto', previousAgent: 'task_planner');
      expect(body['agent'], 'auto');
      expect(body['previous_agent'], 'task_planner');
    });

    test('a turn that names its persona, or has no earlier reply, sends no previous agent', () {
      expect(
        chatStreamBody(message: 'x', sessionId: 's', agentId: 'engineer', previousAgent: 'task_planner'),
        isNot(contains('previous_agent')),
      );
      expect(chatStreamBody(message: 'x', sessionId: 's', agentId: 'auto'), isNot(contains('previous_agent')));
    });

    test('the previous agent is used by exactly one send', () {
      final container = ProviderContainer();
      addTearDown(container.dispose);
      final store = container.read(chatPreviousAgentsProvider.notifier);
      store.set('c1', 'finance_advisor');
      expect(store.consume('c2'), isNull);
      expect(store.consume('c1'), 'finance_advisor');
      expect(store.consume('c1'), isNull);
    });
  });

  group('the reply says who answered and who helped', () {
    test('the done frame\'s route is read and survives storage', () {
      final meta = TurnMeta.fromJson({'turn_id': 't', 'resolved_agent': 'finance_advisor', 'route': _teamRoute});
      final route = meta.route!;
      expect(route.lead, 'finance_advisor');
      expect(route.method, 'model');
      expect(route.leadAgent!.name, 'Finance Advisor');
      expect(route.helpers.map((h) => h.id), ['research_agent', 'task_planner']);
      expect(route.helpers.where((h) => h.helped).map((h) => h.id), ['research_agent']);
      expect(TurnMeta.decode(meta.encode()).route!.toJson(), route.toJson());
    });

    test('a turn without a route, or with a malformed one, has none', () {
      expect(TurnMeta.fromJson({'turn_id': 't'}).route, isNull);
      expect(TurnMeta.fromJson({'route': 'finance_advisor'}).route, isNull);
      expect(TurnMeta.fromJson({'route': {'agents': []}}).route, isNull);
    });

    test('a helper step shows its task, and the route step no raw detail', () {
      final helper = TurnStep.fromJson({
        'step_id': 'agent.1', 'kind': 'agent', 'status': 'running',
        'description': 'Research Agent: Find rates',
        'detail': {'agent': 'research_agent', 'name': 'Research Agent', 'task': 'Find rates'},
      });
      expect(helper.detail, 'Find rates');
      final routeStep = TurnStep.fromJson({
        'step_id': 'route', 'kind': 'route', 'status': 'succeeded',
        'description': 'Finance Advisor answers', 'detail': _teamRoute,
      });
      expect(routeStep.detail, isNull);
      expect(routeStep.label, 'Finance Advisor answers');
    });

    test('a custom agent the device has not listed keeps the name the server sent', () {
      const id = 'custom:0b8c6f8e-4c55-4a51-9a7e-2a0c1e9b2f11';
      expect(answeringAgentDisplay(id, name: 'My Coach').$1, 'My Coach');
      expect(answeringAgentDisplay('finance_advisor').$1, isNot(contains('_')));
    });

    testWidgets('the badge names the helpers after the lead', (tester) async {
      await tester.pumpWidget(MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const Scaffold(
          body: PersonaBadge(label: 'Finance Advisor', icon: Icons.account_balance_outlined, helpers: ['Research Agent']),
        ),
      ));
      expect(find.text('Finance Advisor, with help from Research Agent'), findsOneWidget);
    });
  });
}
