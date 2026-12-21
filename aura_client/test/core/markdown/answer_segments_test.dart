// An answer cut into prose, fenced code and tables (2026-12-21 picture test: a four-backtick block
// holding a mermaid block spilled its code as prose, and a phone table broke words into pieces).
import 'package:aura_client/core/markdown/answer_segments.dart';
import 'package:aura_client/features/chat/presentation/widgets/answer_table.dart';
import 'package:flutter/material.dart';
import 'package:flutter_markdown/flutter_markdown.dart';
import 'package:flutter_test/flutter_test.dart';

const _table = '''| # | Stage | What happens | Key actors |
|---|---|---|---|
| 1 | Goal definition | The objective is captured | UI, prompt designer |
| 2 | Agent selection | Agents are created | Agent registry |''';

Widget _image(MarkdownImageConfig config) => const SizedBox.shrink();

void main() {
  test('a four-backtick block keeps the three-backtick block inside it', () {
    const answer = 'Here it is:\n````markdown\n```mermaid\nflowchart TD\nA-->B\n```\n````\nDone.';
    final segments = splitAnswer(answer);
    expect(segments, hasLength(3));
    final code = segments[1] as CodeSegment;
    expect(code.language, 'markdown');
    expect(code.code, '```mermaid\nflowchart TD\nA-->B\n```');
    expect((segments[2] as ProseSegment).text.trim(), 'Done.');
  });

  test('a fence that never closes runs to the end', () {
    final segments = splitAnswer('Text\n```python\nprint(1)');
    expect((segments.last as CodeSegment).code, 'print(1)');
  });

  test('a table is its own segment with its cells', () {
    final segments = splitAnswer('Intro\n\n$_table\n\nAfter');
    final table = segments.whereType<TableSegment>().single;
    expect(table.header, ['#', 'Stage', 'What happens', 'Key actors']);
    expect(table.rows[1], ['2', 'Agent selection', 'Agents are created', 'Agent registry']);
  });

  test('a pipe inside a code block is not a table', () {
    final segments = splitAnswer('```\n| a | b |\n|---|---|\n```');
    expect(segments.single, isA<CodeSegment>());
  });

  Future<void> pumpAt(WidgetTester tester, double width) async {
    final table = splitAnswer(_table).single as TableSegment;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: SingleChildScrollView(
          child: Center(
            child: SizedBox(
              width: width,
              child: AnswerTable(table: table, styleSheet: MarkdownStyleSheet(), imageBuilder: _image),
            ),
          ),
        ),
      ),
    ));
  }

  testWidgets('on a phone each row is a block titled with its number and first cell', (tester) async {
    await pumpAt(tester, 360);
    expect(find.byKey(const Key('answer-table-stacked')), findsOneWidget);
    expect(find.text('1 · Goal definition'), findsOneWidget);
    expect(find.text('What happens'), findsNWidgets(2));
  });

  testWidgets('with room it stays a table', (tester) async {
    tester.view.physicalSize = const Size(1600, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await pumpAt(tester, 900);
    expect(find.byKey(const Key('answer-table-stacked')), findsNothing);
    expect(find.byType(Table), findsOneWidget);
  });
}
