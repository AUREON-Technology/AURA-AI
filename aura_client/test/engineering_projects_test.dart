// Phase 8 (UX-03): a plan, its revisions and the build it became are one project, and the
// Engineer page shows the projects still in progress.

import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:flutter_test/flutter_test.dart';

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

}
