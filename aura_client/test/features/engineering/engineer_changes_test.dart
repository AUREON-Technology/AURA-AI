// Phone Engineer tab: a recorded file change shows its counts and a diff, and says so when it
// cannot (secret file, cut, none).

import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/engineering/data/engineer_run_repository.dart';
import 'package:aura_client/features/engineering/presentation/engineer_changes_view.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

EngineerRun _run({int? added = 9, int? removed = 2, String? path = 'src/app.py'}) => EngineerRun(
      id: 'r1',
      turnId: 't',
      correlationId: 'c',
      persona: 'engineer',
      tool: 'edit_file',
      callId: 'step_1',
      status: 'succeeded',
      path: path,
      linesAdded: added,
      linesRemoved: removed,
      createdAt: DateTime(2026, 12, 5),
      updatedAt: DateTime(2026, 12, 5),
    );

void main() {
  test('a run row carries its path and counts; an older row has none', () {
    final r = EngineerRun.fromJson({
      'id': 'r', 'tool': 'edit_file', 'path': 'a.py', 'lines_added': 3, 'lines_removed': null,
      'created_at': '2026-12-05T10:00:00+00:00', 'updated_at': '2026-12-05T10:00:00+00:00',
    });
    expect((r.path, r.linesAdded, r.linesRemoved), ('a.py', 3, null));
    final old = EngineerRun.fromJson({'id': 'r', 'tool': 'edit_file'});
    expect((old.path, old.linesAdded), (null, null));
  });

  Future<void> pump(WidgetTester tester, EngineerRun run, Future<RunDiff> Function() diff) =>
      tester.pumpWidget(ProviderScope(
        overrides: [engineerRunDiffProvider('r1').overrideWith((ref) => diff())],
        child: MaterialApp(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: SingleChildScrollView(child: EngineerChangesView(run: run))),
        ),
      ));

  testWidgets('counts and the diff are shown, with the basis said in words', (tester) async {
    await pump(tester, _run(), () async => const RunDiff(path: 'src/app.py', diff: '--- a/x\n+++ b/x\n-old\n+new\n', truncated: false));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('change-counts')), findsOneWidget);
    expect(tester.widget<Text>(find.byKey(const Key('change-counts'))).data, '+9 −2');
    expect(find.textContaining('+new'), findsOneWidget);
    expect(find.text(_en.engineerChangesBasis), findsOneWidget);
    expect(find.byKey(const Key('changes-cut')), findsNothing);
  });

  testWidgets('a removed count the server could not know shows only the added count', (tester) async {
    await pump(tester, _run(removed: null), () async => const RunDiff(path: 'p', diff: '+x\n', truncated: false));
    await tester.pumpAndSettle();
    expect(tester.widget<Text>(find.byKey(const Key('change-counts'))).data, '+9');
  });

  testWidgets('a cut diff says so', (tester) async {
    await pump(tester, _run(), () async => const RunDiff(path: 'p', diff: '+x\n', truncated: true));
    await tester.pumpAndSettle();
    expect(find.text(_en.engineerChangesCut), findsOneWidget);
  });

  testWidgets('a secret file says it is not shown, with no diff and no copy button', (tester) async {
    await pump(tester, _run(path: '.env'), () async => throw const AuraApiError(
          statusCode: 403, error: 'authorization_failed', message: 'x', retryable: false, details: {'reason': 'secret_file'}));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('changes-secret')), findsOneWidget);
    expect(find.byKey(const Key('copy-diff')), findsNothing);
  });

  testWidgets('an empty diff says no change was recorded', (tester) async {
    await pump(tester, _run(), () async => const RunDiff(path: 'p', diff: '', truncated: false));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('changes-none')), findsOneWidget);
  });
}
