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
}
