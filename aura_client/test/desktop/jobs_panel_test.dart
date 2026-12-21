// ADR-085: the desktop IDE's Jobs tab. Rows show a live dot, the command and, once ended, its exit
// code; View opens the job's output as it arrives; Stop asks first, then stops; Stop all stops
// every running job; a server without the routes shows the empty state.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/jobs/jobs_panel.dart';
import 'package:aura_client/features/engineering/data/engineer_jobs_repository.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

const _scope = EngineerJobsScope(sessionId: 'conv-1', workspaceRoot: '/w');

class _FakeJobs implements EngineerJobsRepository {
  _FakeJobs(this.jobs, {this.supported = true});

  List<BackgroundJob> jobs;
  final bool supported;
  final stopped = <String>[];
  final outputCalls = <int>[];
  final scopes = <EngineerJobsScope>[];
  String outputText = '\x1b[32mready\x1b[0m on :3000\n';

  @override
  Future<BackgroundJobList> list(EngineerJobsScope scope) async {
    scopes.add(scope);
    return supported ? BackgroundJobList(jobs: List.of(jobs), limit: 3) : BackgroundJobList.unsupported;
  }

  @override
  Future<BackgroundJobOutput?> output(String jobId, EngineerJobsScope scope, {int offset = 0}) async {
    outputCalls.add(offset);
    final text = offset == 0 ? outputText : '';
    return BackgroundJobOutput(
      jobId: jobId,
      running: jobs.firstWhere((j) => j.id == jobId).running,
      offset: offset,
      nextOffset: offset + text.length,
      output: text,
    );
  }

  @override
  Future<BackgroundJobStop?> stop(String jobId, EngineerJobsScope scope) async {
    stopped.add(jobId);
    jobs = [
      for (final j in jobs)
        j.id == jobId ? BackgroundJob(id: j.id, running: false, command: j.command, exitCode: 143) : j,
    ];
    return BackgroundJobStop(jobId: jobId, stopped: true, exitCode: 143);
  }
}

void main() {
  Future<void> pump(WidgetTester tester, _FakeJobs repo, {EngineerJobsScope? scope = _scope, Locale? locale}) async {
    tester.view.physicalSize = const Size(1200, 500);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(ProviderScope(
      overrides: [
        engineerJobsRepositoryProvider.overrideWithValue(repo),
        engineerJobsScopeProvider.overrideWithValue(scope),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.engineerDark,
        locale: locale ?? const Locale('en'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const Scaffold(body: SizedBox(height: 300, child: JobsPanel())),
      ),
    ));
    await tester.pump();
    await tester.pump();
  }

  // Ends the panel's timers before the test does.
  Future<void> unmount(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox());
  }

  final twoJobs = [
    const BackgroundJob(id: 'j1', running: true, command: 'npm run dev'),
    const BackgroundJob(id: 'j2', running: false, command: 'pytest -q', exitCode: 1),
  ];

  testWidgets('rows show the command, running or the exit code, View and Stop for running ones', (tester) async {
    final repo = _FakeJobs(List.of(twoJobs));
    await pump(tester, repo);

    expect(repo.scopes.first, _scope);
    expect(find.byKey(const Key('jobs-row-j1')), findsOneWidget);
    expect(find.text('npm run dev'), findsOneWidget);
    expect(find.text('pytest -q'), findsOneWidget);
    expect(find.byKey(const Key('jobs-status-j1')), findsOneWidget);
    expect(tester.widget<Text>(find.byKey(const Key('jobs-status-j1'))).data, 'Running');
    expect(tester.widget<Text>(find.byKey(const Key('jobs-status-j2'))).data, 'Exit 1');
    expect(find.byKey(const Key('jobs-stop-j1')), findsOneWidget);
    expect(find.byKey(const Key('jobs-stop-j2')), findsNothing, reason: 'an ended job cannot be stopped');
    expect(find.byKey(const Key('jobs-view-j2')), findsOneWidget);
    expect(find.text('1 background command running'), findsOneWidget);
    await unmount(tester);
  });

  testWidgets('the list is fetched again every few seconds', (tester) async {
    final repo = _FakeJobs(List.of(twoJobs));
    await pump(tester, repo);
    final before = repo.scopes.length;
    await tester.pump(const Duration(seconds: 3));
    expect(repo.scopes.length, greaterThan(before));
    await unmount(tester);
  });

  testWidgets('Stop asks first; Cancel stops nothing, Stop stops the job', (tester) async {
    final repo = _FakeJobs(List.of(twoJobs));
    await pump(tester, repo);

    await tester.tap(find.byKey(const Key('jobs-stop-j1')));
    await tester.pumpAndSettle();
    expect(find.text('Stop this background command?'), findsOneWidget);
    await tester.tap(find.byKey(const Key('jobs-confirm-cancel')));
    await tester.pumpAndSettle();
    expect(repo.stopped, isEmpty);

    await tester.tap(find.byKey(const Key('jobs-stop-j1')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('jobs-confirm-stop')));
    await tester.pumpAndSettle();
    expect(repo.stopped, ['j1']);
    expect(tester.widget<Text>(find.byKey(const Key('jobs-status-j1'))).data, 'Exit 143');
    expect(find.byKey(const Key('jobs-stop-j1')), findsNothing);
    await unmount(tester);
  });

  testWidgets('Stop all stops every running job after one question', (tester) async {
    final repo = _FakeJobs([
      const BackgroundJob(id: 'a', running: true, command: 'npm run dev'),
      const BackgroundJob(id: 'b', running: true, command: 'celery worker'),
      const BackgroundJob(id: 'c', running: false, command: 'ls', exitCode: 0),
    ]);
    await pump(tester, repo);
    await tester.tap(find.byKey(const Key('jobs-stop-all')));
    await tester.pumpAndSettle();
    expect(find.text('Stop 2 running commands?'), findsOneWidget);
    await tester.tap(find.byKey(const Key('jobs-confirm-stop')));
    await tester.pumpAndSettle();
    expect(repo.stopped, ['a', 'b']);
    final stopAll = tester.widget<ButtonStyleButton>(find.byKey(const Key('jobs-stop-all')));
    expect(stopAll.onPressed, isNull, reason: 'nothing left running');
    await unmount(tester);
  });

  testWidgets('View opens the output, without escape codes, and reads on from the last offset', (tester) async {
    final repo = _FakeJobs(List.of(twoJobs));
    await pump(tester, repo);
    await tester.tap(find.byKey(const Key('jobs-view-j1')));
    await tester.pump();
    await tester.pump();
    expect(find.byKey(const Key('jobs-output-pane')), findsOneWidget);
    final text = tester.widget<Text>(find.byKey(const Key('live-terminal-text')));
    expect(text.textSpan!.toPlainText(), 'ready on :3000\n');
    expect(repo.outputCalls, [0]);

    await tester.pump(const Duration(seconds: 1));
    expect(repo.outputCalls.last, repo.outputText.length, reason: 'the next read starts where the last ended');

    await tester.tap(find.byKey(const Key('jobs-output-close')));
    await tester.pump();
    expect(find.byKey(const Key('jobs-output-pane')), findsNothing);
    await unmount(tester);
  });

  testWidgets('a server without the routes (404) shows the empty state, no error', (tester) async {
    await pump(tester, _FakeJobs(const [], supported: false));
    expect(find.text('No background commands in this chat.'), findsOneWidget);
    await unmount(tester);
  });

  testWidgets('with no workspace open nothing is fetched', (tester) async {
    final repo = _FakeJobs(List.of(twoJobs));
    await pump(tester, repo, scope: null);
    expect(repo.scopes, isEmpty);
    expect(find.byKey(const Key('jobs-empty')), findsOneWidget);
    await unmount(tester);
  });

  testWidgets('Arabic: labels translate, the command stays left to right', (tester) async {
    await pump(tester, _FakeJobs(List.of(twoJobs)), locale: const Locale('ar'));
    final ar = lookupAppLocalizations(const Locale('ar'));
    expect(find.text(ar.jobsStopAll), findsOneWidget);
    final cmd = tester.widget<Text>(find.text('npm run dev'));
    expect(cmd.textDirection, TextDirection.ltr);
    expect(tester.takeException(), isNull);
    await unmount(tester);
  });
}
