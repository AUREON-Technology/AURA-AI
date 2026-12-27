// A reply's steps as one message each: titles in the tense of where each step stands, the
// command and file they name, folding once the reply has finished, and the merge of a step's
// running and finished frames.
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/step_messages.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

final en = AppLocalizationsEn();

Widget _app(Widget child) => MaterialApp(
      theme: AuraThemeV2.dark,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: SingleChildScrollView(child: child)),
    );

const _command = TurnStep(
  stepId: 's1',
  status: 'succeeded',
  tool: 'run_command',
  label: 'Run tests',
  command: 'pytest -q',
  elapsedMs: 2400,
);
const _edit = TurnStep(
  stepId: 's2',
  status: 'succeeded',
  tool: 'edit_file',
  label: 'Edit file',
  path: 'app/main.py',
  added: 3,
  removed: 1,
  elapsedMs: 600,
  diff: '@@ -1 +1 @@\n-old\n+new\n',
);
const _failed = TurnStep(
  stepId: 's3',
  status: 'failed',
  tool: 'fetch_url',
  label: 'Fetch Url',
  detail: 'The page did not answer',
);

void main() {
  testWidgets('while live, each step is a message with its command or file', (tester) async {
    await tester.pumpWidget(_app(const StepMessages(
      live: true,
      steps: [
        _command,
        TurnStep(stepId: 's2', status: 'running', tool: 'write_file', path: 'docs/readme.md'),
        TurnStep(stepId: 's4', status: 'running', tool: 'web_search'),
      ],
    )));
    expect(find.text(en.chatStepRanCommand), findsOneWidget);
    expect(find.text(r'$ pytest -q'), findsOneWidget);
    expect(find.text(en.chatStepCreatingFile), findsOneWidget);
    expect(find.text('docs/readme.md'), findsOneWidget);
    expect(find.text(en.chatStepSearchingWeb), findsOneWidget);
    expect(find.text(en.chatStepElapsed('2.4')), findsOneWidget);
    expect(find.byKey(const Key('step-messages-fold')), findsNothing);
  });

  testWidgets('a finished reply folds its steps into one line, but keeps a failure in view', (tester) async {
    await tester.pumpWidget(_app(const StepMessages(steps: [_command, _edit, _failed])));
    expect(find.text(en.chatStepsWorkedThrough(3, '3.0')), findsOneWidget);
    expect(find.text(en.chatStepRanCommand), findsNothing);
    expect(find.text(en.chatStepReadPageFailed), findsOneWidget);
    expect(find.text('The page did not answer'), findsOneWidget);

    await tester.tap(find.byKey(const Key('step-messages-fold')));
    await tester.pump();
    expect(find.text(en.chatStepRanCommand), findsOneWidget);
    expect(find.text(en.chatStepEditedFile), findsOneWidget);
    expect(find.text('app/main.py'), findsOneWidget);
    expect(find.text('+3'), findsOneWidget);
    expect(find.text('−1'), findsOneWidget);

    await tester.tap(find.byKey(const Key('step-messages-hide')));
    await tester.pump();
    expect(find.text(en.chatStepRanCommand), findsNothing);
  });

  testWidgets('Open the change shows the diff', (tester) async {
    await tester.pumpWidget(_app(const StepMessage(step: _edit)));
    await tester.tap(find.byKey(const Key('step-message-open-change')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('step-change-sheet')), findsOneWidget);
  });

  testWidgets('a step stored as running in a finished reply is not shown as running', (tester) async {
    await tester.pumpWidget(_app(const StepMessage(
      step: TurnStep(stepId: 's1', status: 'running', tool: 'run_command', label: 'Run tests'),
    )));
    expect(find.text(en.chatStepRunningCommand), findsNothing);
    expect(find.text('Run tests'), findsOneWidget);
    expect(find.byType(CircularProgressIndicator), findsNothing);
  });

  test('a finished frame keeps the command and file its running frame named', () {
    final steps = <TurnStep>[];
    upsertStep(steps, TurnStep.fromJson({
      'step_id': 's1', 'status': 'running', 'tool': 'run_command', 'description': 'Run', 'command': 'ls',
    }));
    upsertStep(steps, TurnStep.fromJson({'step_id': 's1', 'status': 'succeeded', 'tool': 'run_command'}));
    expect(steps, hasLength(1));
    expect(steps.single.status, 'succeeded');
    expect(steps.single.command, 'ls');
    expect(steps.single.label, 'Run');
  });

  test('a diff block is read, kept with the turn and bounded', () {
    final step = TurnStep.fromJson({
      'step_id': 's2',
      'status': 'succeeded',
      'tool': 'edit_file',
      'blocks': [
        {'type': 'diff', 'path': 'a.py', 'added': 1, 'removed': 0, 'diff': '+x\n' * 20000},
      ],
    });
    expect(step.diff!.length, kStepDiffMaxChars);
    expect(TurnStep.fromJson(step.toJson()).diff, step.diff);
  });

  testWidgets('while live, the steps share one card joined by a line, and the running one counts', (tester) async {
    await tester.pumpWidget(_app(const StepMessages(
      live: true,
      steps: [
        _command,
        TurnStep(stepId: 's9', status: 'running', tool: 'run_command', command: 'flutter test'),
      ],
    )));
    expect(find.byKey(const Key('step-messages-card')), findsOneWidget);
    // One line between two steps.
    expect(find.byKey(const Key('step-connector')), findsOneWidget);
    expect(find.byKey(const Key('step-message-live-seconds')), findsOneWidget);
    expect(find.text(en.chatStepElapsed('0')), findsOneWidget);
    await tester.pump(const Duration(seconds: 2));
    expect(find.text(en.chatStepElapsed('2')), findsOneWidget);
  });

  testWidgets('after folding, a failure stays in its own card that says it needs a look', (tester) async {
    await tester.pumpWidget(_app(const StepMessages(steps: [_command, _failed])));
    expect(find.byKey(const Key('step-messages-trouble')), findsOneWidget);
    expect(find.text(en.chatStepsNeedLook(1)), findsOneWidget);
    expect(find.byKey(const Key('step-messages-card')), findsNothing);
  });

  testWidgets('a finished edit shows its first changed lines before Open the change', (tester) async {
    await tester.pumpWidget(_app(const StepMessage(step: _edit)));
    expect(find.byKey(const Key('step-message-diff-preview')), findsOneWidget);
    expect(find.text('old'), findsOneWidget);
    expect(find.text('new'), findsOneWidget);
    // The @@ line is left out of the preview.
    expect(find.textContaining('@@'), findsNothing);
  });

  group('previewDiff', () {
    test('keeps the first changes of the first hunk, with one line of context before them', () {
      const diff = 'diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -10,6 +10,7 @@\n a\n b\n c\n-d\n+e\n+f\n g\n';
      final preview = previewDiff(diff)!;
      // Two context lines were dropped, so the numbers start two lines later.
      expect(preview, '@@ -12 +12 @@\nc\n-d\n+e\n+f\n g\n'.replaceFirst('\nc', '\n c'));
    });

    test('stops at four changed lines', () {
      final diff = '@@ -1,0 +1,8 @@\n${List.generate(8, (i) => '+line$i').join('\n')}\n';
      final preview = previewDiff(diff)!;
      expect(preview.split('\n').where((l) => l.startsWith('+')).length, 4);
    });

    test('is null when nothing changed', () {
      expect(previewDiff('@@ -1 +1 @@\n same\n'), isNull);
    });
  });

  group('the folded line counts the plan, not how the turn was set up', () {
    const route = TurnStep(stepId: 'route', kind: 'route', status: 'succeeded', label: 'Picked Coding Agent');
    const skill = TurnStep(stepId: 'skill', kind: 'skill', status: 'succeeded', label: 'Used a skill');

    testWidgets('picking the agent and the skill are not counted as steps', (tester) async {
      await tester.pumpWidget(_app(const StepMessages(steps: [route, skill, _command, _edit])));
      expect(find.text(en.chatStepsWorkedThrough(2, stepSeconds(3000))), findsOneWidget);
    });

    testWidgets('while the plan waits for an OK, it says how many steps were planned', (tester) async {
      await tester.pumpWidget(_app(const StepMessages(
        steps: [route, skill],
        plannedSteps: 5,
        awaitingApproval: true,
      )));
      expect(find.text(en.chatStepsPlannedWaiting(5)), findsOneWidget);
      expect(find.textContaining('Worked through'), findsNothing);
    });

    testWidgets('a reply that ran no tool, search or helper has no line (2026-12-24)', (tester) async {
      const recall = TurnStep(stepId: 'p1', kind: 'recall', status: 'succeeded', elapsedMs: 120);
      const write = TurnStep(stepId: 'p2', kind: 'respond', status: 'succeeded', elapsedMs: 80);
      await tester.pumpWidget(_app(const StepMessages(steps: [route, skill, recall, write], elapsedMs: 46000)));
      expect(find.byKey(const Key('step-messages-fold')), findsNothing);
      expect(find.byType(Text), findsNothing);
    });

    testWidgets('its time is the whole wait, not the sum of the steps', (tester) async {
      await tester.pumpWidget(_app(const StepMessages(steps: [_command, _edit], elapsedMs: 46012)));
      expect(find.text(en.chatStepsWorkedThrough(2, '46')), findsOneWidget);
    });

    testWidgets('a reply that only searched documents says so, if it used them', (tester) async {
      const search = TurnStep(stepId: 'p1', kind: 'retrieve', status: 'succeeded', elapsedMs: 200);
      await tester.pumpWidget(_app(const StepMessages(steps: [search], elapsedMs: 6000, usedDocuments: true)));
      expect(find.text(en.chatStepsSearchedDocuments('6.0')), findsOneWidget);
      await tester.pumpWidget(_app(const StepMessages(steps: [search], elapsedMs: 6000)));
      expect(find.byKey(const Key('step-messages-fold')), findsNothing);
    });

    testWidgets('a search that failed stays in view', (tester) async {
      const broken = TurnStep(stepId: 'p1', kind: 'retrieve', status: 'failed', label: 'Search', detail: 'No index');
      await tester.pumpWidget(_app(const StepMessages(steps: [broken])));
      expect(find.byKey(const Key('step-messages-trouble')), findsOneWidget);
    });
  });

  group('a step held for the OK (2026-12-21 picture test)', () {
    const held = TurnStep(
      stepId: 's1',
      status: 'blocked',
      tool: 'create_image',
      outcome: 'awaiting_approval',
      label: 'Make the picture',
      detail: "The 'create_image' tool requires the user's explicit confirmation before it can run "
          '(prompt_leaves_aura_with_private_content). Ask the user to confirm.',
    );

    testWidgets('reads as waiting, never as trouble with the hold message', (tester) async {
      await tester.pumpWidget(_app(const StepMessages(steps: [held])));
      expect(find.text(en.chatStepWaitingForOk), findsOneWidget);
      expect(find.byKey(const Key('step-messages-trouble')), findsNothing);
      expect(find.textContaining('prompt_leaves_aura'), findsNothing);
    });

    testWidgets('reads as approved once the work went on below', (tester) async {
      await tester.pumpWidget(_app(const StepMessages(steps: [held], approved: true)));
      expect(find.text(en.chatStepApprovedBelow), findsOneWidget);
    });

    testWidgets('a reply saved before the outcome field is held too', (tester) async {
      const old = TurnStep(
        stepId: 's1',
        status: 'blocked',
        label: 'Make the picture',
        detail: "The 'create_image' tool requires the user's explicit confirmation before it can run (x).",
      );
      expect(StepMessages.isHeld(old), isTrue);
      expect(StepMessages.isHeld(_failed), isFalse);
    });
  });
}
