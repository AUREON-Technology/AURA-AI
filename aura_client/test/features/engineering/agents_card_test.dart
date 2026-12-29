// A task divided between agents (ADR-090), as a Code session's reply shows it: one row per part, the
// part's own sheet, and Stop for one part alone. In English and Arabic, light and dark, on a phone.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/files_changed_card.dart';
import 'package:aura_client/features/engineering/presentation/agents_card.dart';
import 'package:aura_client/features/engineering/presentation/code_turn_view.dart';
import 'package:aura_client/features/engineering/presentation/stopped_early_card.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));
final AppLocalizations _ar = lookupAppLocalizations(const Locale('ar'));

Map<String, dynamic> _frame(String id, String title, String status,
        {Map<String, dynamic> part = const {}, String? errorKind, String detail = ''}) =>
    {
      'type': 'step', 'step_id': id, 'kind': 'delegate', 'status': status, 'description': title, 'detail': detail,
      'error_kind': ?errorKind,
      'part': {
        'job': 'Add GET /orders/export', 'model': 'Sonnet', 'difficulty': 'medium', 'why': 'follows an example',
        'files': ['api/export.py'], 'activity': 'Writing api/export.py', 'did': ['Read routes.py'],
        'steps_done': 1, 'steps_total': 3, 'tries': 1, 'limit_percent': 31, 'waiting': <Object>[], 'changed': <Object>[],
        ...part,
      },
    };

TurnStep _step(String id, String title, String status,
        {Map<String, dynamic> part = const {}, String? errorKind, String detail = ''}) =>
    TurnStep.fromJson(_frame(id, title, status, part: part, errorKind: errorKind, detail: detail));

Future<void> _pump(WidgetTester tester, Widget child, {String locale = 'en', bool dark = false, bool settle = false}) async {
  tester.view
    ..physicalSize = const Size(360, 900)
    ..devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(ProviderScope(
    child: MaterialApp(
      locale: Locale(locale),
      theme: dark ? AuraThemeV2.dark : AuraThemeV2.light,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: SingleChildScrollView(child: child)),
    ),
  ));
  // A running part spins, so there is nothing to settle.
  settle ? await tester.pumpAndSettle() : await tester.pump(const Duration(milliseconds: 400));
}

/// Opens a part's sheet; its first frame only starts the animation.
Future<void> _open(WidgetTester tester, String title) async {
  await tester.tap(find.text(title));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 500));
}

void main() {
  final running = _step('s1', 'Export API', 'running', part: {
    'waiting': [{'step_id': 's2', 'title': 'Old report code'}, {'step_id': 's4', 'title': 'Tests'}],
  });
  final read = _step('s2', 'Old report code', 'succeeded', part: {'files': <String>[], 'model': 'Haiku'});

  for (final (locale, dark) in [('en', false), ('ar', true)]) {
    testWidgets('each part has its model, what it does and how far the task is ($locale)', (tester) async {
      final l10n = locale == 'en' ? _en : _ar;
      await _pump(tester, AgentsCard(steps: [running, read], live: true), locale: locale, dark: dark);
      expect(find.text(l10n.codeAgentsRunning(1, 3)), findsOneWidget);
      expect(find.text('Export API'), findsOneWidget);
      expect(find.text('Sonnet'), findsOneWidget);
      expect(find.text('Writing api/export.py'), findsOneWidget);
      expect(find.text(l10n.codeAgentReported), findsOneWidget);
      // One part waits; the other that waited then has a step of its own by now.
      expect(find.text('Tests'), findsOneWidget);
      expect(find.text(l10n.codeAgentWaiting), findsOneWidget);
      expect(find.text('Old report code'), findsOneWidget);
      expect(find.text(l10n.codeAgentsLimitUsed(31)), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('a turn that nobody divided has no card', (tester) async {
    await _pump(tester, AgentsCard(steps: [TurnStep.fromJson(const {'step_id': 's1', 'kind': 'tool', 'status': 'done'})]));
    expect(find.byKey(const Key('agents-card')), findsNothing);
  });

  testWidgets('a part opens: why that model, its files, its work, and Stop for it alone', (tester) async {
    final stopped = <String>[];
    await _pump(tester, AgentsCard(steps: [running, read], live: true, onStopPart: (id) async => stopped.add(id)));
    await _open(tester, 'Export API');
    final sheet = find.byKey(const Key('agent-part-sheet'));
    Finder inSheet(String text) => find.descendant(of: sheet, matching: find.text(text));
    expect(inSheet('Medium: follows an example'), findsOneWidget);
    expect(inSheet('api/export.py'), findsOneWidget);
    expect(inSheet('Add GET /orders/export'), findsOneWidget);
    expect(inSheet(_en.chatStepsDoneCount(1, 3)), findsOneWidget);
    expect(inSheet('Read routes.py'), findsOneWidget);
    await tester.tap(find.byKey(const Key('agent-part-stop')));
    await tester.pump(const Duration(milliseconds: 100));
    expect(stopped, ['s1']);
    expect(find.text(_en.codeAgentStopping), findsOneWidget);
  });

  testWidgets('an open sheet follows the part, and a finished one has no Stop', (tester) async {
    Widget card(TurnStep step) => AgentsCard(steps: [step], live: true, onStopPart: (_) async {});
    await _pump(tester, card(running));
    await _open(tester, 'Export API');
    expect(find.byKey(const Key('agent-part-stop')), findsOneWidget);
    await _pump(tester, card(_step('s1', 'Export API', 'failed', errorKind: 'part_failed', detail: 'It changed none of its files')));
    await tester.pump();
    expect(find.byKey(const Key('agent-part-stop')), findsNothing);
    expect(find.text('It changed none of its files'), findsOneWidget);
  });

  testWidgets('a stop that did not arrive says so and can be sent again', (tester) async {
    await _pump(tester, AgentsCard(steps: [running], live: true, onStopPart: (_) async => throw Exception('no network')));
    await _open(tester, 'Export API');
    await tester.tap(find.byKey(const Key('agent-part-stop')));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text(_en.codeAgentStopFailed), findsOneWidget);
    expect(find.text(_en.codeAgentStop), findsOneWidget);
  });

  testWidgets('after the turn nothing spins, and each end has its words', (tester) async {
    await _pump(tester, AgentsCard(steps: [
      running,
      _step('s2', 'B', 'failed', errorKind: 'part_stopped'),
      _step('s3', 'C', 'failed', errorKind: 'part_failed', part: {'tries': 2}),
    ]), settle: true);
    expect(find.byType(CircularProgressIndicator), findsNothing);
    expect(find.text(_en.codeAgentsDone(0, 4)), findsOneWidget);
    expect(find.text(_en.codeAgentStopped), findsOneWidget);
    expect(find.text(_en.codeAgentFailedTwice), findsOneWidget);
    expect(find.text(_en.codeAgentNotStarted), findsOneWidget);
    await tester.tap(find.text('B'));
    await tester.pumpAndSettle();
    expect(find.text(_en.codeAgentEnded), findsNothing);
  });

  group('the reply', () {
    final own = TurnStep.fromJson(const {
      'step_id': 's3', 'kind': 'tool', 'tool': 'run_command', 'status': 'succeeded', 'description': 'Run the tests',
    });
    final wrote = _step('s1', 'Export API', 'succeeded', part: {
      'changed': [{'path': 'api/export.py', 'added': 71, 'removed': 0}, {'path': 'api/routes.py', 'added': 6, 'removed': 1}],
    });

    testWidgets('lists a part once, and counts what helpers changed in the result', (tester) async {
      await _pump(tester, CodeReplyView(text: 'Done.', steps: [wrote, own]), settle: true);
      expect(find.text('Export API'), findsOneWidget);
      expect(find.text(_en.chatStepsAllDone(1)), findsOneWidget, reason: 'the main agent did one step itself');
      expect(find.text(_en.chatFilesChangedCount(2)), findsNWidgets(2), reason: 'on its row and in the result');
    });

    test('files stay counted when their part was stopped', () {
      final files = changedFiles([_step('s1', 'A', 'failed', errorKind: 'part_stopped', part: {
        'changed': [{'path': 'a.py', 'added': 3, 'removed': 0}],
      })]);
      expect(files.single.path, 'a.py');
      expect(files.single.isNew, isFalse, reason: 'nothing says that it is new');
    });

    test('a stored turn keeps its parts', () {
      final back = TurnStep.fromJson(wrote.toJson());
      expect(back.part!.toJson(), wrote.part!.toJson());
      expect(back.changes.length, 2);
    });
  });

  for (final locale in ['en', 'ar']) {
    testWidgets('at the task limit the person chooses ($locale)', (tester) async {
      final l10n = locale == 'en' ? _en : _ar;
      final sent = <String>[];
      await _pump(tester, StoppedEarlyCard(reason: 'task_limit', steps: [running], onCarryOn: sent.add),
          locale: locale, settle: true);
      expect(find.text(l10n.codeStoppedEarlyTask), findsOneWidget);
      await tester.tap(find.byKey(const Key('stopped-early-carry-on')));
      expect(sent, [l10n.codeFinishTheRestMessage]);
      await tester.tap(find.byKey(const Key('stopped-early-keep')));
      await tester.pumpAndSettle();
      expect(sent.length, 1, reason: 'keeping what is ready sends nothing');
      expect(find.text(l10n.codeStoppedEarlyTaskKept), findsOneWidget);
      expect(find.byKey(const Key('stopped-early-carry-on')), findsNothing);
    });
  }
}
