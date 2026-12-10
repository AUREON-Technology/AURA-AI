// Audit C7: a person's own agents -- list, create, edit, duplicate, delete -- and that the chat's
// persona list names them, driven against a fake repository and a fixed /agents list.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/agents/data/custom_agents_repository.dart';
import 'package:aura_client/features/agents/presentation/custom_agents_page.dart';
import 'package:aura_client/features/chat/data/active_agent.dart';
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
      instruction: 'Use bullet points.', riskCeiling: a.riskCeiling, allowedTools: a.allowedTools,
    );
  }

  @override
  Future<CustomAgent> create({
    required String name,
    required String baseAgent,
    String description = '',
    String instruction = '',
    String? riskCeiling,
    List<String>? allowedTools,
  }) async {
    if (createError != null) throw createError!;
    created.add({
      'name': name, 'base': baseAgent, 'instruction': instruction, 'risk': riskCeiling, 'tools': allowedTools,
    });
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
    List<String>? allowedTools,
  }) async {
    updated.add({'id': id, 'name': name, 'instruction': instruction, 'risk': riskCeiling, 'tools': allowedTools});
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

Future<ProviderContainer> _pump(WidgetTester tester, _FakeRepo repo, {List<AgentInfo>? personas}) async {
  tester.view.physicalSize = const Size(1200, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final container = ProviderContainer(overrides: [
    customAgentsRepositoryProvider.overrideWithValue(repo),
    agentsProvider.overrideWith((ref) async => AgentList(personas ?? const [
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
      {'name': 'Citations only', 'base': 'research_agent', 'instruction': 'Always cite.', 'risk': null, 'tools': null},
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

  group('tools (G-21, INT-002)', () {
    const research = AgentInfo(
      id: 'research_agent',
      description: '',
      version: '1',
      availableTools: ['search_knowledge', 'recall_memory', 'summarize'],
      unavailableTools: [
        UnavailableTool(name: 'web_search', reason: 'not_registered', condition: 'AURA_WEB_SEARCH_URL is set'),
        UnavailableTool(name: 'read_file', reason: 'not_permitted'),
      ],
    );
    const personas = [AgentInfo(id: 'orchestrator', description: '', version: '1'), research];

    Future<void> openEditor(WidgetTester tester, _FakeRepo repo) async {
      await _pump(tester, repo, personas: personas);
      await _menu(tester, 'Edit');
      await tester.tap(find.byKey(const Key('custom-agent-tools')));
      await tester.pumpAndSettle();
    }

    testWidgets('lists the base tools on, and the ones it cannot use greyed out with why', (tester) async {
      await openEditor(tester, _FakeRepo());

      expect(find.text('Tools (3 of 3 on)'), findsOneWidget);
      for (final t in ['search_knowledge', 'recall_memory', 'summarize']) {
        expect(tester.widget<CheckboxListTile>(find.byKey(Key('custom-agent-tool-$t'))).value, isTrue);
      }
      final off = tester.widget<CheckboxListTile>(find.byKey(const Key('custom-agent-tool-unavailable-web_search')));
      expect(off.onChanged, isNull, reason: 'a tool this server does not offer cannot be switched on');
      expect(find.text('Not set up on this server'), findsOneWidget);
      expect(find.text('Not included in your plan or role'), findsOneWidget);
      // The operator's setting is for an operator, not for this person.
      expect(find.textContaining('AURA_WEB_SEARCH_URL'), findsNothing);
    });

    testWidgets('leaving every tool on saves no list', (tester) async {
      final repo = _FakeRepo();
      await openEditor(tester, repo);
      await tester.tap(find.byKey(const Key('custom-agent-save')));
      await tester.pumpAndSettle(const Duration(seconds: 5));
      expect(repo.updated.single['tools'], isNull, reason: 'null follows the base persona');
    });

    testWidgets('switching one off saves the rest', (tester) async {
      final repo = _FakeRepo();
      await openEditor(tester, repo);
      await tester.tap(find.byKey(const Key('custom-agent-tool-recall_memory')));
      await tester.pumpAndSettle();
      expect(find.text('Tools (2 of 3 on)'), findsOneWidget);
      await tester.tap(find.byKey(const Key('custom-agent-save')));
      await tester.pumpAndSettle(const Duration(seconds: 5));
      expect(repo.updated.single['tools'], ['search_knowledge', 'summarize']);
    });

    testWidgets('switching the last one back on returns to no list; "Turn all on" does too', (tester) async {
      final repo = _FakeRepo();
      await openEditor(tester, repo);
      await tester.tap(find.byKey(const Key('custom-agent-tool-summarize')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('custom-agent-tool-summarize')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('custom-agent-tools-all')), findsNothing);

      await tester.tap(find.byKey(const Key('custom-agent-tool-summarize')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('custom-agent-tools-all')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('custom-agent-save')));
      await tester.pumpAndSettle(const Duration(seconds: 5));
      expect(repo.updated.single['tools'], isNull);
    });

    testWidgets('an agent that already narrows its base opens with only those on', (tester) async {
      final repo = _FakeRepo()
        ..agents = [
          const CustomAgent(
            id: _id, name: 'Brief writer', baseAgent: 'research_agent', allowedTools: ['search_knowledge'],
          ),
        ];
      await openEditor(tester, repo);

      expect(find.text('Tools (1 of 3 on)'), findsOneWidget);
      expect(tester.widget<CheckboxListTile>(find.byKey(const Key('custom-agent-tool-recall_memory'))).value, isFalse);
    });

    testWidgets('a list longer than the server allows is said before the round trip', (tester) async {
      final repo = _FakeRepo();
      final many = [for (var i = 0; i < 70; i++) 'tool_${i.toString().padLeft(2, '0')}'];
      await _pump(tester, repo, personas: [
        const AgentInfo(id: 'orchestrator', description: '', version: '1'),
        AgentInfo(id: 'research_agent', description: '', version: '1', availableTools: many),
      ]);
      await _menu(tester, 'Edit');
      await tester.tap(find.byKey(const Key('custom-agent-tools')));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.byKey(const Key('custom-agent-tool-tool_00')));
      await tester.tap(find.byKey(const Key('custom-agent-tool-tool_00')));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.byKey(const Key('custom-agent-save')));
      await tester.tap(find.byKey(const Key('custom-agent-save')));
      await tester.pumpAndSettle();

      expect(find.text('An agent can keep at most 64 tools. Switch more off.'), findsOneWidget);
      expect(repo.updated, isEmpty);
    });

    testWidgets('a server that does not list tools shows no tools section', (tester) async {
      await _pump(tester, _FakeRepo());
      await _menu(tester, 'Edit');
      expect(find.byKey(const Key('custom-agent-tools')), findsNothing);
    });
  });

  test('AgentInfo reads available_tools and unavailable_tools, and an older server reads as empty', () {
    final info = AgentInfo.fromJson({
      'id': 'research_agent',
      'available_tools': ['a', 'b'],
      'unavailable_tools': [
        {'name': 'c', 'reason': 'not_registered', 'condition': 'X is set'},
        {'name': 'd', 'reason': 'not_permitted'},
        {'reason': 'nameless'},
      ],
    });
    expect(info.availableTools, ['a', 'b']);
    expect(info.unavailableTools.map((t) => (t.name, t.reason, t.condition)), [
      ('c', 'not_registered', 'X is set'),
      ('d', 'not_permitted', null),
    ]);
    final old = AgentInfo.fromJson({'id': 'research_agent'});
    expect(old.availableTools, isEmpty);
    expect(old.unavailableTools, isEmpty);
  });

  test('an unknown custom agent id never shows as a UUID', () {
    rememberCustomAgentNames(const {});
    expect(personaDisplay('9c858901-8a57-4791-81fe-4c455b099bc9').$1, 'Custom agent');
  });
}
