// UX-09: the agent activity page joins tasks, runs and background work by what each record's own
// status says, shows a run a task started once, and says which list failed rather than hiding it.

import 'dart:async';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/background_subtasks_repository.dart';
import 'package:aura_client/features/engineering/data/run_history_repository.dart';
import 'package:aura_client/features/engineering/presentation/agent_activity_center_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

AgentTask _task(String id, String status, {String? runId, int minute = 0}) => AgentTask(
      id: id,
      goal: 'goal $id',
      persona: 'engineer',
      status: status,
      createdAt: DateTime.utc(2026, 12, 10, 9, minute),
      runId: runId,
    );

AgentRunSummary _run(String id, String status, {int minute = 0, double elapsed = 0, List<String> tools = const []}) =>
    AgentRunSummary(
      id: id,
      agent: 'researcher',
      status: status,
      createdAt: DateTime.utc(2026, 12, 10, 9, minute),
      elapsedSeconds: elapsed,
      iterations: 1,
      planStepsTotal: 3,
      planStepsSucceeded: 3,
      toolCalls: 4,
      toolCallsOk: 4,
      tokensUsed: 10,
      tools: tools,
    );

BackgroundSubtask _sub(String id, String status, {int minute = 0}) => BackgroundSubtask(
      id: id,
      agent: 'analyst',
      status: status,
      subtask: 'sub $id',
      createdAt: DateTime.utc(2026, 12, 10, 9, minute),
    );

void main() {
  group('buckets come from each record\'s own status', () {
    test('tasks', () {
      expect(bucketForTask('queued'), ActivityBucket.working);
      expect(bucketForTask('running'), ActivityBucket.working);
      expect(bucketForTask('awaiting_approval'), ActivityBucket.needsYou);
      expect(bucketForTask('plan_ready'), ActivityBucket.needsYou);
      expect(bucketForTask('succeeded'), ActivityBucket.done);
      expect(bucketForTask('failed'), ActivityBucket.failed);
      expect(bucketForTask('cancelled'), ActivityBucket.failed);
      // An unknown status is never filed as done or failed on a guess.
      expect(bucketForTask('something_new'), ActivityBucket.working);
    });

    test('runs', () {
      expect(bucketForRun('running'), ActivityBucket.working);
      expect(bucketForRun('awaiting_approval'), ActivityBucket.needsYou);
      expect(bucketForRun('completed'), ActivityBucket.done);
      expect(bucketForRun('partial'), ActivityBucket.failed);
      expect(bucketForRun('budget_exhausted'), ActivityBucket.failed);
    });

    test('background work', () {
      expect(bucketForSubtask(_sub('a', 'queued')), ActivityBucket.working);
      expect(bucketForSubtask(_sub('a', 'succeeded')), ActivityBucket.done);
      expect(bucketForSubtask(_sub('a', 'interrupted')), ActivityBucket.failed);
    });
  });

  test('a run a task names is folded into the task; the rest are listed newest first', () {
    final items = joinActivity(
      tasks: [_task('t1', 'running', runId: 'r1', minute: 5)],
      runs: [_run('r1', 'running', minute: 5), _run('r2', 'completed', minute: 1)],
      subtasks: [_sub('s1', 'succeeded', minute: 9)],
    );
    expect(items.map((i) => '${i.kind.name}:${i.id}'), ['subtask:s1', 'task:t1', 'run:r2']);
    expect(items[1].linkedRun?.id, 'r1');
  });

  test('a recorded duration reads as minutes and seconds', () {
    expect(formatElapsed(5), '0:05');
    expect(formatElapsed(185.4), '3:05');
    expect(formatElapsed(3725), '1:02:05');
  });

  Future<void> pump(
    WidgetTester tester, {
    FutureOr<List<AgentTask>> Function()? tasks,
    FutureOr<RunSearchResult> Function()? runs,
    FutureOr<BackgroundSubtasks> Function()? subtasks,
  }) async {
    // Tall enough that every group is built at once.
    tester.view.physicalSize = const Size(1000, 3000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final router = GoRouter(routes: [
      GoRoute(path: '/', builder: (_, _) => const AgentActivityCenterPage(pollEvery: Duration(days: 1))),
      GoRoute(path: '/engineer-tasks/:id', builder: (_, s) => Text('task page ${s.pathParameters['id']}')),
    ]);
    await tester.pumpWidget(ProviderScope(
      retry: (_, _) => null,
      overrides: [
        agentTasksProvider.overrideWith((ref) async => (tasks ?? () => const <AgentTask>[])()),
        agentActivityRunsProvider.overrideWith((ref) async => (runs ??
            () => const RunSearchResult(query: '', totalMatches: 0, runs: [], goalTextSearchable: false))()),
        backgroundSubtasksProvider.overrideWith((ref) async => (subtasks ?? () => BackgroundSubtasks.unavailable)()),
      ],
      child: MaterialApp.router(
        theme: ThemeData(extensions: const [AuraPalette.light]),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    ));
    await tester.pump();
    await tester.pump();
  }

  testWidgets('groups the records, filters by group and opens a task', (tester) async {
    await pump(
      tester,
      tasks: () => [
        _task('t1', 'awaiting_approval', minute: 3),
        _task('t2', 'running', runId: 'r1', minute: 2),
      ],
      runs: () => RunSearchResult(
        query: '',
        totalMatches: 2,
        runs: [_run('r1', 'running', minute: 2, tools: const ['read_file']), _run('r2', 'failed', minute: 1, elapsed: 65)],
        goalTextSearchable: false,
      ),
      subtasks: () => BackgroundSubtasks(tasks: [_sub('s1', 'succeeded', minute: 4)]),
    );
    expect(find.byKey(const Key('activity-group-working')), findsOneWidget);
    expect(find.byKey(const Key('activity-group-needsYou')), findsOneWidget);
    expect(find.byKey(const Key('activity-group-done')), findsOneWidget);
    expect(find.byKey(const Key('activity-group-failed')), findsOneWidget);
    // r1 belongs to t2, so it is not listed again.
    expect(find.byKey(const Key('activity-run-r1')), findsNothing);
    expect(find.byKey(const Key('activity-task-t2')), findsOneWidget);
    expect(find.text('read_file'), findsOneWidget);
    expect(find.textContaining(_en.agentActivityRanFor('1:05')), findsOneWidget);
    // Something is working, so the page says it keeps itself up to date.
    expect(find.byKey(const Key('activity-live')), findsOneWidget);
    expect(find.text(_en.agentActivityChip(_en.agentActivityAll, 4)), findsOneWidget);

    await tester.tap(find.byKey(const Key('activity-filter-failed')));
    await tester.pump();
    expect(find.byKey(const Key('activity-run-r2')), findsOneWidget);
    expect(find.byKey(const Key('activity-task-t1')), findsNothing);

    await tester.tap(find.byKey(const Key('activity-filter-all')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('activity-task-t1')));
    await tester.pumpAndSettle();
    expect(find.text('task page t1'), findsOneWidget);
  });

  testWidgets('a list that fails says so and the others still show', (tester) async {
    await pump(
      tester,
      tasks: () => throw StateError('offline'),
      subtasks: () => BackgroundSubtasks(tasks: [_sub('s1', 'running')]),
    );
    expect(find.byKey(const Key('activity-tasks-failed')), findsOneWidget);
    expect(find.text(_en.agentActivityTasksFailed), findsOneWidget);
    expect(find.byKey(const Key('activity-subtask-s1')), findsOneWidget);
    // Background work being off on the server is not an error.
    expect(find.byKey(const Key('activity-subtasks-failed')), findsNothing);
  });

  testWidgets('nothing recorded says so, with no live note', (tester) async {
    await pump(tester);
    expect(find.byKey(const Key('activity-empty')), findsOneWidget);
    expect(find.byKey(const Key('activity-live')), findsNothing);
  });
}
