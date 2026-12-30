// A reply's steps in three views (UX-06). Summary is short but never hides a failed, blocked or
// partly done step; Detailed adds status, kind and time; the choice is remembered.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/step_view_mode.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/step_log_panel.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _steps = [
  TurnStep(stepId: 's1', kind: 'tool', status: 'succeeded', label: 'Read main.py', elapsedMs: 1200),
  TurnStep(stepId: 's2', kind: 'tool', status: 'failed', label: 'Run tests', detail: 'Exit code 1', elapsedMs: 800),
  TurnStep(stepId: 's3', kind: 'generate', status: 'skipped', label: 'Write the summary'),
  TurnStep(stepId: 's4', kind: 'tool', status: 'running', label: 'Lint'),
];

// The skill check that found nothing: no step of the work.
const _idle = TurnStep(stepId: 'skill', kind: 'skill', status: 'skipped', label: 'No skill matched this request');

Future<void> _pump(WidgetTester tester, StepViewMode mode,
        {bool live = false, ValueChanged<StepViewMode>? onChanged, List<TurnStep> steps = _steps, bool count = false}) =>
    tester.pumpWidget(MaterialApp(
      theme: AuraThemeV2.light,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: StepLogPanel(steps: steps, live: live, mode: mode, onModeChanged: onChanged, showCount: count)),
    ));

void main() {
  testWidgets('Normal lists every step and shows only a failure\'s detail', (tester) async {
    await _pump(tester, StepViewMode.normal);
    for (final label in ['Read main.py', 'Run tests', 'Write the summary', 'Lint']) {
      expect(find.text(label), findsOneWidget);
    }
    expect(find.text('Exit code 1'), findsOneWidget);
    expect(find.byKey(const Key('step-log-summary')), findsNothing);
    expect(find.byKey(const Key('step-view-mode')), findsNothing);
  });

  testWidgets('Summary is one line of counts, and still shows the failed step', (tester) async {
    await _pump(tester, StepViewMode.summary);
    expect(find.text('1 of 4 steps done · 1 failed'), findsOneWidget);
    expect(find.text('Run tests'), findsOneWidget);
    expect(find.text('Exit code 1'), findsOneWidget);
    expect(find.text('Read main.py'), findsNothing);
    expect(find.text('Write the summary'), findsNothing);
    // A step stored as running in a finished turn is not shown as running.
    expect(find.text('Lint'), findsNothing);
  });

  testWidgets('Summary of a live turn also shows the step running now', (tester) async {
    await _pump(tester, StepViewMode.summary, live: true);
    expect(find.text('Lint'), findsOneWidget);
    expect(find.byType(CircularProgressIndicator), findsOneWidget);
  });

  testWidgets('Detailed adds status, kind and time, and never calls an unfinished step running', (tester) async {
    await _pump(tester, StepViewMode.detailed);
    expect(find.text('Done · tool · 1.2 s'), findsOneWidget);
    expect(find.text('Failed · tool · 0.8 s'), findsOneWidget);
    expect(find.text('Skipped · generate'), findsOneWidget);
    expect(find.text('Not finished · tool'), findsOneWidget);
    expect(find.text('2.0 s in all'), findsOneWidget);
  });

  testWidgets('a check with nothing to do is not counted, and only Detailed lists it', (tester) async {
    final steps = [_idle, _steps.first];
    await _pump(tester, StepViewMode.normal, steps: steps, count: true);
    expect(find.text('1 step done'), findsOneWidget);
    expect(find.text(_idle.label!), findsNothing);
    await _pump(tester, StepViewMode.detailed, steps: steps, count: true);
    expect(find.text('1 step done'), findsOneWidget);
    expect(find.text(_idle.label!), findsOneWidget);
    await _pump(tester, StepViewMode.normal, steps: const [_idle], count: true);
    expect(find.byKey(const Key('step-log-panel')), findsNothing, reason: 'nothing else to show');
  });

  testWidgets('the menu offers the three views and reports the pick', (tester) async {
    StepViewMode? picked;
    await _pump(tester, StepViewMode.normal, onChanged: (m) => picked = m);
    await tester.tap(find.byKey(const Key('step-view-mode')));
    await tester.pumpAndSettle();
    expect(find.text('Summary'), findsOneWidget);
    expect(find.text('Detailed'), findsOneWidget);
    await tester.tap(find.text('Detailed'));
    await tester.pumpAndSettle();
    expect(picked, StepViewMode.detailed);
  });

  group('a step held for the person\'s OK', () {
    const held = [
      TurnStep(stepId: 'folder', kind: 'folder', status: 'succeeded', label: 'Looked in your folder'),
      TurnStep(
        stepId: 's1', kind: 'tool', status: 'blocked', label: 'List the files', tool: 'run_command',
        outcome: 'awaiting_approval', detail: "run_command requires the user's explicit confirmation: remote_device"),
    ];

    Future<void> pump(WidgetTester tester, {bool awaiting = true, bool approved = false, Locale? locale}) =>
        tester.pumpWidget(MaterialApp(
          theme: AuraThemeV2.light,
          locale: locale,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: StepLogPanel(steps: held, showCount: true, awaitingApproval: awaiting, approved: approved)),
        ));

    testWidgets('says that it waits, never that it is blocked or why the rule holds it', (tester) async {
      await pump(tester);
      expect(find.text('1 of 2 steps done · 1 waiting for your OK'), findsOneWidget);
      expect(find.text('Waiting for your OK'), findsOneWidget);
      expect(find.textContaining('Blocked'), findsNothing);
      expect(find.textContaining('explicit confirmation'), findsNothing);
    });

    testWidgets('in Arabic', (tester) async {
      await pump(tester, locale: const Locale('ar'));
      expect(find.text('مستنية موافقتك'), findsOneWidget);
      expect(find.textContaining('خطوة مستنية موافقتك'), findsOneWidget);
    });

    testWidgets('no longer waits once it was approved, or can no longer be', (tester) async {
      await pump(tester, approved: true);
      expect(find.text('Approved, made below'), findsOneWidget);
      expect(find.textContaining('waiting for your OK'), findsNothing);
      await pump(tester, awaiting: false);
      expect(find.text('Not finished'), findsOneWidget);
    });
  });

  testWidgets('a command the computer refused says which switch to turn on', (tester) async {
    await _pump(tester, StepViewMode.normal, steps: const [
      TurnStep(
        stepId: 's1', kind: 'tool', status: 'failed', label: 'Run the tests',
        detail: 'remote_terminal_disabled: Terminal commands from the phone are off on this computer.'),
    ]);
    expect(find.textContaining('Allow terminal commands from phone'), findsOneWidget);
    expect(find.textContaining('remote_terminal_disabled'), findsNothing);
  });

  test('the choice is remembered on this device', () async {
    SharedPreferences.setMockInitialValues({});
    final first = ProviderContainer();
    addTearDown(first.dispose);
    expect(first.read(stepViewModeProvider), StepViewMode.normal);
    await first.read(stepViewModeProvider.notifier).choose(StepViewMode.summary);

    final second = ProviderContainer();
    addTearDown(second.dispose);
    second.read(stepViewModeProvider);
    await Future<void>.delayed(Duration.zero);
    expect(second.read(stepViewModeProvider), StepViewMode.summary);
  });
}
