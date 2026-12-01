// Audit C7: a person's own agents -- list, create, edit, duplicate, delete -- and that the chat's
// persona list names them, driven against a fake repository and a fixed /agents list.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/agents/data/custom_agents_repository.dart';
import 'package:aura_client/features/agents/presentation/custom_agents_page.dart';
import 'package:aura_client/features/chat/data/agent_config_repository.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

const _id = '1b4e28ba-2fa1-41d2-883f-0016d3cca427';

class _FakeRepo implements CustomAgentsRepository {
  List<CustomAgent> agents = [
    const CustomAgent(id: _id, name: 'Brief writer', baseAgent: 'research_agent', description: 'Short answers'),
  ];
  final List<Map<String, Object?>> created = [];
  final List<Map<String, Object?>> updated = [];
  final List<String> cloned = [];
  final List<String> deleted = [];
  Object? createError;

  @override
  Future<List<CustomAgent>> list() async => agents;

  @override
  Future<CustomAgent> get(String id) async {
    final a = agents.firstWhere((a) => a.id == id);
    return CustomAgent(
      id: a.id, name: a.name, baseAgent: a.baseAgent, description: a.description,
      instruction: 'Use bullet points.', riskCeiling: a.riskCeiling,
    );
  }

  @override
  Future<CustomAgent> create({
    required String name,
    required String baseAgent,
    String description = '',
    String instruction = '',
    String? riskCeiling,
  }) async {
    if (createError != null) throw createError!;
    created.add({'name': name, 'base': baseAgent, 'instruction': instruction, 'risk': riskCeiling});
    final agent = CustomAgent(id: '00000000-0000-4000-8000-000000000001', name: name, baseAgent: baseAgent);
    agents = [...agents, agent];
    return agent;
  }

  @override
  Future<CustomAgent> update(
    String id, {
    required String name,
    required String description,
    required String instruction,
    required String? riskCeiling,
  }) async {
    updated.add({'id': id, 'name': name, 'instruction': instruction, 'risk': riskCeiling});
    return agents.first;
  }

  @override
  Future<CustomAgent> clone(String id) async {
    cloned.add(id);
    return agents.first;
  }

  @override
  Future<void> delete(String id) async {
    deleted.add(id);
    agents = agents.where((a) => a.id != id).toList();
  }
}

Future<ProviderContainer> _pump(WidgetTester tester, _FakeRepo repo) async {
  tester.view.physicalSize = const Size(1200, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final container = ProviderContainer(overrides: [
    customAgentsRepositoryProvider.overrideWithValue(repo),
    agentsProvider.overrideWith((ref) async => AgentList(const [
          AgentInfo(id: 'orchestrator', description: '', version: '1'),
          AgentInfo(id: 'research_agent', description: '', version: '1'),
          AgentInfo(id: 'engineer', description: '', version: '1'),
        ])),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(
    UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const CustomAgentsPage(),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return container;
}

Finder _field(String key) => find.descendant(of: find.byKey(Key(key)), matching: find.byType(TextField));

Future<void> _menu(WidgetTester tester, String action) async {
  await tester.tap(find.byKey(const Key('custom-agent-menu-$_id')));
  await tester.pumpAndSettle();
  await tester.tap(find.text(action).last);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('lists the agents with what each is built on, and names them everywhere', (tester) async {
    await _pump(tester, _FakeRepo());

    expect(find.text('Brief writer'), findsOneWidget);
    expect(find.text('Built on Research Agent'), findsOneWidget);
    // The chat's labels (composer, bubbles, picker) show the name, never the UUID.
    expect(personaDisplay(_id).$1, 'Brief writer');
  });

  testWidgets('creating an agent sends its fields; the Engineer is not offered as a base', (tester) async {
    final repo = _FakeRepo();
    await _pump(tester, repo);

    await tester.tap(find.byKey(const Key('custom-agent-new')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('custom-agent-base')));
    await tester.pumpAndSettle();
    expect(find.text('Engineer'), findsNothing);
    await tester.tap(find.text('Research Agent').last);
    await tester.pumpAndSettle();

    await tester.enterText(_field('custom-agent-name'), 'Citations only');
    await tester.enterText(_field('custom-agent-instruction'), 'Always cite.');
    await tester.tap(find.byKey(const Key('custom-agent-save')));
    await tester.pumpAndSettle();

    expect(repo.created, [
      {'name': 'Citations only', 'base': 'research_agent', 'instruction': 'Always cite.', 'risk': null},
    ]);
    expect(find.byType(AlertDialog), findsNothing);
    expect(find.text('Citations only'), findsOneWidget);
  });

  testWidgets('a name already in use is said plainly and the form stays open', (tester) async {
    final repo = _FakeRepo()
      ..createError = const AuraApiError(
        error: 'conflict', message: 'conflict', retryable: false, statusCode: 409, details: {'reason': 'name'},
      );
    await _pump(tester, repo);

    await tester.tap(find.byKey(const Key('custom-agent-new')));
    await tester.pumpAndSettle();
    await tester.enterText(_field('custom-agent-name'), 'Brief writer');
    await tester.tap(find.byKey(const Key('custom-agent-save')));
    await tester.pumpAndSettle();

    expect(find.text('You already have an agent with this name.'), findsOneWidget);
    expect(find.byType(AlertDialog), findsOneWidget);
  });

  testWidgets('editing loads the instruction first and saves the changes', (tester) async {
    final repo = _FakeRepo();
    await _pump(tester, repo);

    await _menu(tester, 'Edit');
    expect(tester.widget<TextField>(_field('custom-agent-instruction')).controller!.text, 'Use bullet points.');

    await tester.enterText(_field('custom-agent-instruction'), 'Use numbered steps.');
    await tester.tap(find.byKey(const Key('custom-agent-save')));
    await tester.pumpAndSettle();

    expect(repo.updated.single['instruction'], 'Use numbered steps.');
    expect(repo.updated.single['name'], 'Brief writer');
  });

  testWidgets('duplicate asks the server for a copy', (tester) async {
    final repo = _FakeRepo();
    await _pump(tester, repo);
    await _menu(tester, 'Duplicate');
    expect(repo.cloned, [_id]);
  });

  testWidgets('deleting the agent chat is using hands chat back to the main assistant', (tester) async {
    final repo = _FakeRepo();
    final container = await _pump(tester, repo);
    container.read(activeAgentIdProvider.notifier).setAgent(_id);

    await _menu(tester, 'Delete');
    await tester.tap(find.text('Delete').last); // confirm
    await tester.pumpAndSettle();

    expect(repo.deleted, [_id]);
    expect(container.read(activeAgentIdProvider), 'orchestrator');
    expect(find.byKey(const Key('custom-agents-empty')), findsOneWidget);
  });

  test('an unknown custom agent id never shows as a UUID', () {
    rememberCustomAgentNames(const {});
    expect(personaDisplay('9c858901-8a57-4791-81fe-4c455b099bc9').$1, 'Custom agent');
  });
}
