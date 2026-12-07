// WP-05 / A11Y-005: panel dividers resize from the keyboard and a screen reader; the Git graph
// gutter says which branch line a commit is on.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/git/git_graph_layout.dart';
import 'package:aura_client/desktop/git/git_graph_view.dart';
import 'package:aura_client/desktop/shell/resize_handle.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _app(Widget child) => MaterialApp(
      theme: AuraThemeV2.engineerDark,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: child),
    );

void main() {
  group('ResizeHandle', () {
    testWidgets('arrow keys along its axis move it and save; Shift moves further', (tester) async {
      final deltas = <double>[];
      var ended = 0;
      await tester.pumpWidget(_app(SizedBox(
        height: 100,
        child: ResizeHandle(axis: ResizeHandleAxis.horizontal, onDelta: deltas.add, onDragEnd: () => ended++),
      )));
      await tester.sendKeyEvent(LogicalKeyboardKey.tab); // focus the handle
      await tester.pump();
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowRight);
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowLeft);
      await tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowRight);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowDown); // wrong axis: ignored
      expect(deltas, [16, -16, 64]);
      expect(ended, 3, reason: 'each move is saved, as the end of a drag is');
    });

    testWidgets('vertical handle answers to Up and Down', (tester) async {
      final deltas = <double>[];
      await tester.pumpWidget(_app(SizedBox(
        width: 100,
        child: ResizeHandle(axis: ResizeHandleAxis.vertical, onDelta: deltas.add),
      )));
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pump();
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowDown);
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowUp);
      expect(deltas, [16, -16]);
    });

    testWidgets('a screen reader can increase and decrease it', (tester) async {
      final handle = tester.ensureSemantics();
      final deltas = <double>[];
      await tester.pumpWidget(_app(SizedBox(
        height: 100,
        child: ResizeHandle(axis: ResizeHandleAxis.horizontal, onDelta: deltas.add),
      )));
      final node = tester.getSemantics(find.bySemanticsLabel('Resize panel'));
      expect(node.label, 'Resize panel');
      final target = find.semantics.byLabel('Resize panel');
      tester.semantics.increase(target);
      tester.semantics.decrease(target);
      expect(deltas, [16, -16]);
      handle.dispose();
    });
  });

  testWidgets('Git graph gutter names its branch line, and says when the commit merges', (tester) async {
    final handle = tester.ensureSemantics();
    GraphRow row({required List<String> parents, int lane = 1}) => GraphRow(
          commit: GitCommit(
            sha: 'h',
            author: 'a',
            date: '2026-12-06',
            subject: 's',
            parents: parents,
          ),
          lane: lane,
          laneCount: 3,
          passing: const [],
          entering: const [],
          exiting: const [],
        );
    await tester.pumpWidget(_app(Column(children: [
      GitGraphGutter(row: row(parents: ['p']), maxLanes: 3),
      GitGraphGutter(row: row(parents: ['p', 'q'], lane: 0), maxLanes: 3),
    ])));
    expect(find.bySemanticsLabel('Branch line 2 of 3'), findsOneWidget);
    expect(find.bySemanticsLabel('Branch line 1 of 3, merge commit'), findsOneWidget);
    handle.dispose();
  });
}
