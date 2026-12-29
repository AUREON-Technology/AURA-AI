// The card at the end of a coding turn, and the step details it is read from.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/files_changed_card.dart';
import 'package:aura_client/features/engineering/data/remote_sessions_repository.dart';
import 'package:aura_client/features/engineering/presentation/engineer_remote_session_page.dart';
import 'package:aura_client/features/engineering/presentation/turn_result_card.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

Map<String, dynamic> _tests(String id, int passed, int failed) => {
      'step_id': id, 'tool': 'run_command', 'status': failed > 0 ? 'failed' : 'succeeded',
      'blocks': [{'type': 'test', 'passed': passed, 'failed': failed, 'summary': 'x', 'command': 'pytest'}],
    };

const _several = {
  'step_id': 'w1', 'tool': 'write_files', 'status': 'succeeded', 'path': 'a.py',
  'blocks': [
    {'type': 'diff', 'path': 'a.py', 'added': 3, 'removed': 0, 'diff': '@@ -0,0 +1,3 @@\n+a'},
    {'type': 'diff', 'path': 'b.py', 'added': 1, 'removed': 4, 'diff': '@@ -1 +1 @@\n-b'},
  ],
};

void main() {
  Future<void> show(WidgetTester tester, Widget card) => tester.pumpWidget(ProviderScope(
        child: MaterialApp(
          theme: AuraThemeV2.light,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: SingleChildScrollView(child: card)),
        ),
      ));

  group('a step', () {
    test('keeps its test figures and each file of several, also after it is stored', () {
      for (final read in [(Map<String, dynamic> j) => TurnStep.fromJson(j), (Map<String, dynamic> j) => TurnStep.fromJson(TurnStep.fromJson(j).toJson())]) {
        final tests = read(_tests('t', 44, 2)).tests!;
        expect((tests.passed, tests.failed), (44, 2));
        final files = changedFiles([read(_several)]);
        expect(files.map((f) => (f.path, f.added, f.removed, f.isNew)), [('a.py', 3, 0, true), ('b.py', 1, 4, false)]);
      }
    });

    test('without them, or with ones it cannot read, has none', () {
      expect(TurnStep.fromJson({'step_id': 'x', 'blocks': 'nonsense'}).tests, isNull);
      expect(TurnStep.fromJson({'step_id': 'x', 'blocks': [{'type': 'test'}, 7]}).tests, isNull);
      final one = TurnStep.fromJson({
        'step_id': 'x', 'tool': 'edit_file', 'status': 'succeeded', 'path': 'a.py', 'added': 2, 'removed': 1,
        'blocks': [{'type': 'diff', 'path': 'a.py', 'added': 2, 'removed': 1}],
      });
      expect(one.changes, isEmpty, reason: 'one file is said by the step itself');
      expect(changedFiles([one]).single.added, 2);
    });
  });

  testWidgets('says how the last test run ended, not an earlier one', (tester) async {
    await show(tester, TurnResultCard.ofSteps([
      TurnStep.fromJson(_several),
      TurnStep.fromJson(_tests('t1', 40, 2)),
      TurnStep.fromJson(_tests('t2', 42, 0)),
    ]));
    expect(find.text(_en.codeTestsPassed(42)), findsOneWidget);
    await show(tester, TurnResultCard.ofSteps([TurnStep.fromJson(_tests('t1', 40, 2))]));
    expect(find.text(_en.codeTestsFailed(2, 42)), findsOneWidget);
    expect(find.byKey(const Key('turn-result-review')), findsNothing, reason: 'no file changed');
  });

  testWidgets('says nothing when nothing changed and no test ran', (tester) async {
    await show(tester, TurnResultCard.ofSteps([TurnStep.fromJson({'step_id': 'r', 'tool': 'read_file', 'status': 'succeeded'})]));
    expect(find.byKey(const Key('turn-result-card')), findsNothing);
  });

  testWidgets('lists the first files, counts the rest, and Review changes opens them all', (tester) async {
    await show(tester, TurnResultCard(files: [
      for (var i = 0; i < 9; i++) ChangedFile(path: 'f$i.py', added: 1, diffs: const ['@@ -1 +1 @@\n+x']),
    ]));
    expect(find.text(_en.chatFilesChangedCount(9)), findsOneWidget);
    expect(find.byKey(const Key('turn-result-file-f5.py')), findsOneWidget);
    expect(find.byKey(const Key('turn-result-file-f6.py')), findsNothing);
    expect(find.text(_en.codeMoreFiles(3)), findsOneWidget);
    expect(find.byKey(const Key('turn-result-draft-pr')), findsNothing, reason: 'nobody to ask');
    await tester.tap(find.byKey(const Key('turn-result-review')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('files-changed-sheet')), findsOneWidget);
  });

  group('a followed desktop session', () {
    RemoteEvent message(int seq, String role) =>
        RemoteEvent(seq: seq, kind: RemoteEventKind.message, role: role, text: '$seq');
    RemoteEvent file(int seq, String path, int added) =>
        RemoteEvent(seq: seq, kind: RemoteEventKind.fileChange, filePath: path, added: added, removed: 0);

    final events = [
      message(1, 'user'), file(2, 'a.py', 3), file(3, 'a.py', 5), message(4, 'assistant'),
      message(5, 'user'), file(6, 'b.py', 1),
    ];

    test('ends each turn that changed files with its result, a file by its latest report', () {
      final items = withRemoteResults(events, running: false);
      final results = items.whereType<RemoteTurnResult>().toList();
      expect(results.map((r) => r.files.map((f) => (f.path, f.added)).toList()), [
        [('a.py', 5)],
        [('b.py', 1)],
      ]);
      expect(items.indexOf(results.first), 4, reason: 'after the reply, before the next message');
    });

    test('gives none to a turn that is still running, nor to one that changed nothing', () {
      expect(withRemoteResults(events, running: true).whereType<RemoteTurnResult>(), hasLength(1));
      expect(withRemoteResults([message(1, 'user'), message(2, 'assistant')], running: false).whereType<RemoteTurnResult>(), isEmpty);
    });
  });
}
