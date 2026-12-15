// UX-12: the changed files of a session are grouped by folder with a totals line, and a diff can be
// read side by side where there is room for it. Both read what the server already sent.

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/presentation/widgets/side_by_side_diff_view.dart';
import 'package:aura_client/features/engineering/data/engineer_file_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_run_repository.dart';
import 'package:aura_client/features/engineering/presentation/changed_file_tree.dart';
import 'package:aura_client/features/engineering/presentation/engineer_changes_view.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

Widget _app(Widget child) => MaterialApp(
      theme: ThemeData(extensions: const [AuraPalette.light]),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: SingleChildScrollView(child: child)),
    );

void main() {
  group('buildChangedFileTree', () {
    test('groups by folder, sorts, and joins a folder that holds only one folder', () {
      final tree = buildChangedFileTree(const [
        ChangedFile(path: 'lib/src/b.dart'),
        ChangedFile(path: 'README.md'),
        ChangedFile(path: 'lib/src/a.dart'),
        ChangedFile(path: 'test/x_test.dart'),
      ]);
      expect(tree.files.map((f) => f.path), ['README.md']);
      expect(tree.folders.map((f) => (f.name, f.path)), [('lib/src', 'lib/src'), ('test', 'test')]);
      expect(tree.folders.first.files.map((f) => f.path), ['lib/src/a.dart', 'lib/src/b.dart']);
    });

    test('a Windows path groups the same way and keeps its full path', () {
      final tree = buildChangedFileTree(const [ChangedFile(path: r'src\app\main.py')]);
      expect(tree.folders.single.name, 'src/app');
      expect(tree.folders.single.files.single.path, r'src\app\main.py');
    });
  });

  group('changedFileTotals', () {
    test('adds up lines only when every file reported them', () {
      expect(
        changedFileTotals(const [ChangedFile(path: 'a', added: 3, removed: 1), ChangedFile(path: 'b', added: 2, removed: 0)]),
        (files: 2, added: 5, removed: 1),
      );
      // One file without counts: a sum over the others would read as the whole, so none is shown.
      expect(
        changedFileTotals(const [ChangedFile(path: 'a', added: 3, removed: 1), ChangedFile(path: 'b')]),
        (files: 2, added: null, removed: null),
      );
      expect(
        changedFileTotals(const [ChangedFile(path: 'a', added: 3)]),
        (files: 1, added: 3, removed: null),
      );
    });
  });

  testWidgets('the tree shows the totals, closes a folder on tap and opens a file', (tester) async {
    final opened = <String>[];
    await tester.pumpWidget(_app(ChangedFileTree(
      files: const [
        ChangedFile(path: 'lib/a.dart', added: 3, removed: 1),
        ChangedFile(path: 'lib/b.dart', added: 1, removed: 0),
        ChangedFile(path: 'main.py', status: 'added', added: 4, removed: 0),
      ],
      truncated: true,
      onOpen: (f) => opened.add(f.path),
      fileKey: (f) => Key('f-${f.path}'),
    )));
    expect(find.byKey(const Key('changed-files-totals')), findsOneWidget);
    expect(find.text(_en.engineerChangedFilesCount(3)), findsOneWidget);
    expect(find.text(_en.engineerChangeCounts(8, 1)), findsOneWidget);
    expect(find.text(_en.engineerChangedFilesCut), findsOneWidget);

    expect(find.byKey(const Key('f-lib/a.dart')), findsOneWidget);
    await tester.tap(find.byKey(const Key('changed-folder-lib')));
    await tester.pump();
    expect(find.byKey(const Key('f-lib/a.dart')), findsNothing);
    expect(find.byKey(const Key('f-main.py')), findsOneWidget);
    await tester.tap(find.byKey(const Key('changed-folder-lib')));
    await tester.pump();

    await tester.tap(find.byKey(const Key('f-lib/b.dart')));
    expect(opened, ['lib/b.dart']);
  });

  group('sideBySideRows', () {
    test('pairs removed and added lines and numbers them from the hunk header', () {
      const diff = 'diff --git a/x b/x\n'
          'index 1..2 100644\n'
          '--- a/x\n'
          '+++ b/x\n'
          '@@ -10,3 +10,4 @@ def f():\n'
          ' keep\n'
          '-old one\n'
          '-old two\n'
          '+new one\n'
          '+new two\n'
          '+new three\n'
          '\\ No newline at end of file\n';
      final rows = sideBySideRows(diff);
      expect(rows.first.header, '@@ -10,3 +10,4 @@ def f():');
      final keep = rows[1];
      expect((keep.left.kind, keep.left.text, keep.left.number, keep.right.number), (DiffCellKind.context, 'keep', 10, 10));
      expect((rows[2].left.text, rows[2].left.number, rows[2].right.text, rows[2].right.number), ('old one', 11, 'new one', 11));
      expect((rows[3].left.text, rows[3].right.text), ('old two', 'new two'));
      // The longer run leaves the other side blank.
      expect((rows[4].left.kind, rows[4].right.text, rows[4].right.number), (DiffCellKind.empty, 'new three', 13));
      expect(rows, hasLength(5));
    });

    test('an added line after a removed run does not pair with a later removal', () {
      final rows = sideBySideRows('@@ -1,2 +1,2 @@\n-a\n+b\n-c\n');
      expect(rows.skip(1).map((r) => (r.left.text, r.right.text)), [('a', 'b'), ('c', '')]);
    });
  });

  group('the diff layout toggle', () {
    tearDown(() => diffLayoutChoice.value = DiffLayout.unified);

    EngineerRun run() => EngineerRun(
          id: 'r1',
          turnId: 't',
          correlationId: 'c',
          persona: 'engineer',
          tool: 'edit_file',
          callId: 'step_1',
          status: 'succeeded',
          path: 'x.py',
          linesAdded: 1,
          linesRemoved: 1,
          createdAt: DateTime(2026, 12, 5),
          updatedAt: DateTime(2026, 12, 5),
        );

    Future<void> pump(WidgetTester tester, double width) async {
      tester.view.physicalSize = Size(width, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(ProviderScope(
        overrides: [
          engineerRunDiffProvider('r1').overrideWith(
            (ref) async => const RunDiff(path: 'x.py', diff: '--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-old\n+new\n', truncated: false),
          ),
        ],
        child: _app(EngineerChangesView(run: run())),
      ));
      await tester.pumpAndSettle();
    }

    testWidgets('a wide window offers side by side, starting on unified', (tester) async {
      await pump(tester, 1200);
      expect(find.byKey(const Key('diff-layout')), findsOneWidget);
      expect(find.byKey(const Key('side-by-side-diff')), findsNothing);
      await tester.tap(find.text(_en.diffLayoutSideBySide));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('side-by-side-diff')), findsOneWidget);
      expect(find.text('old'), findsOneWidget);
      expect(find.text('new'), findsOneWidget);
    });

    testWidgets('a narrow window shows only the unified diff, even after side by side was picked', (tester) async {
      diffLayoutChoice.value = DiffLayout.sideBySide;
      await pump(tester, 400);
      expect(find.byKey(const Key('diff-layout')), findsNothing);
      expect(find.byKey(const Key('side-by-side-diff')), findsNothing);
      expect(find.textContaining('+new'), findsOneWidget);
    });
  });
}
