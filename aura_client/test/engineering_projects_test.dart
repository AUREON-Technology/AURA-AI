// Phase 8 (UX-03): a plan, its revisions and the build it became are one project, and the
// Engineer page shows the projects still in progress.

import 'package:aura_client/core/ai/engineer/engineer_workspaces.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_run_repository.dart';
import 'package:aura_client/features/engineering/presentation/engineer_history_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

AgentTask _t(String id, String persona, String status, int minute, {String? to, String? from}) => AgentTask(
      id: id,
      goal: 'Build a Todo API ($id)',
      persona: persona,
      status: status,
      createdAt: DateTime.utc(2026, 12, 1, 10, minute),
      handoff: {
        'to_task_id': ?to,
        'from_task_id': ?from,
      },
    );

// Newest first, as the server lists them: a plan revised once, approved, and being built; and an
// unrelated chat task in between.
final _tasks = [
  _t('e1', 'engineer', 'running', 30, from: 'a2'),
  _t('o1', 'orchestrator', 'succeeded', 25),
  _t('a2', 'analyst', 'plan_approved', 20, to: 'e1', from: 'a1'),
  _t('a1', 'analyst', 'plan_revised', 10, to: 'a2'),
];

Widget _history(List<AgentTask> tasks) {
  final router = GoRouter(
    initialLocation: '/engineer-history',
    routes: [
      GoRoute(path: '/engineer-history', builder: (_, _) => const EngineerHistoryPage(isWeb: false)),
      GoRoute(path: '/engineer-tasks', builder: (_, _) => const Scaffold(body: Text('projects page'))),
      GoRoute(path: '/engineer-tasks/:id', builder: (_, s) => Scaffold(body: Text('task ${s.pathParameters['id']}'))),
    ],
  );
  return ProviderScope(
    retry: (_, _) => null,
    overrides: [
      parkedOutboxCountProvider.overrideWith((ref) => Stream.value(0)),
      engineerRunsProvider.overrideWith((ref) async => const <EngineerRun>[]),
      engineerWorkspacesProvider.overrideWith((ref) async => EngineerWorkspaceList.empty),
      agentTasksProvider.overrideWith((ref) async => tasks),
    ],
    child: MaterialApp.router(
      theme: AuraThemeV2.dark,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      locale: const Locale('en'),
      routerConfig: router,
    ),
  );
}

void main() {
  group('groupProjects', () {
    test('a plan, its revision and its build are one project; a chat task is its own', () {
      final projects = groupProjects(_tasks);
      expect(projects.map((p) => p.tasks.map((t) => t.id).toList()).toList(), [
        ['a1', 'a2', 'e1'],
        ['o1'],
      ]);
      final project = projects.first;
      expect(project.goal, 'Build a Todo API (a1)', reason: 'the goal the person wrote');
      expect(project.latest.id, 'e1');
      expect(project.built, isTrue);
      expect(project.revisions, 1);
      expect(project.inProgress, isTrue);
      expect(projects.last.inProgress, isFalse);
    });

    test('a link to a task outside the list starts its own chain; nothing is dropped', () {
      final projects = groupProjects([_t('e9', 'engineer', 'succeeded', 5, from: 'gone')]);
      expect(projects.single.tasks.single.id, 'e9');
    });

    test('a cycle cannot loop', () {
      final projects = groupProjects([
        _t('x', 'analyst', 'plan_revised', 1, to: 'y', from: 'y'),
        _t('y', 'analyst', 'plan_revised', 2, to: 'x', from: 'x'),
      ]);
      expect(projects.expand((p) => p.tasks).map((t) => t.id).toSet(), {'x', 'y'});
    });
  });

  group('the Engineer page', () {
    testWidgets('shows a project in progress, which opens its latest task', (tester) async {
      await tester.pumpWidget(_history(_tasks));
      await tester.pumpAndSettle();
      expect(find.text('Projects in progress'), findsOneWidget);
      expect(find.text('Build a Todo API (a1)'), findsOneWidget);
      expect(find.text('Build a Todo API (o1)'), findsNothing, reason: 'finished: not in progress');
      await tester.tap(find.text('Build a Todo API (a1)'));
      await tester.pumpAndSettle();
      expect(find.text('task e1'), findsOneWidget);
    });

    testWidgets('See all opens the projects list', (tester) async {
      await tester.pumpWidget(_history(_tasks));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('history-see-all-projects')));
      await tester.pumpAndSettle();
      expect(find.text('projects page'), findsOneWidget);
    });

    testWidgets('nothing in progress: no section', (tester) async {
      await tester.pumpWidget(_history([_t('o1', 'orchestrator', 'succeeded', 1)]));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('history-projects-in-progress')), findsNothing);
    });
  });
}
