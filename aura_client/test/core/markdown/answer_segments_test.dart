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

  // The third cloud session (2026-12-29): commands in a table lost everything after their first `|`.
  group('code in a table', () {
    TableSegment table(String row, {String header = '| Test | How |\n|---|---|'}) =>
        splitAnswer('$header\n$row').single as TableSegment;

    test('keeps its pipes, and escaped ones lose the backslash', () {
      expect(table(r'| Model file | `assert "<|im_start|>" in text` |').rows.single,
          ['Model file', '`assert "<|im_start|>" in text`']);
      expect(table(r"| URL | `process.env.API_URL || 'http://localhost'` and `a \| b` |").rows.single,
          ['URL', "`process.env.API_URL || 'http://localhost'` and `a | b`"]);
      expect(table('| Run | ```bash cat a | sort``` |').rows.single, ['Run', '```bash cat a | sort```']);
    });

    test('a lone backtick in two cells does not join them', () {
      expect(table('| a ` b | c ` d |').rows.single, ['a ` b', 'c ` d']);
      expect(table('| `open | plain |').rows.single, ['`open', 'plain']);
    });

    test('a cell is read into its lines and its code blocks', () {
      expect((cellSegments('one<br>two<BR/>three').single as ProseSegment).text, 'one  \ntwo  \nthree');
      final parts = cellSegments(r'Add a test: ```python\ndef test_x():\n    assert a | b\n``` then run it');
      expect((parts[0] as ProseSegment).text, 'Add a test:');
      expect((parts[1] as CodeSegment).language, 'python');
      expect((parts[1] as CodeSegment).code, 'def test_x():\n    assert a | b');
      expect((parts[2] as ProseSegment).text, 'then run it');
    });

    test('a written new line that is part of the code, a formula or a path stays', () {
      expect((cellSegments(r'```printf("a\n")```').single as CodeSegment).code, r'printf("a\n")');
      for (final cell in [r'`split("\n")` and `<br>`', r'\(\nabla f\)', r'C:\new']) {
        expect((cellSegments(cell).single as ProseSegment).text, cell);
      }
      expect((cellSegments(r'first\n- second').single as ProseSegment).text, 'first  \n- second');
    });
  });

  Future<void> pumpAt(WidgetTester tester, double width, {String markdown = _table}) async {
    final table = splitAnswer(markdown).single as TableSegment;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: SingleChildScrollView(
          child: Center(
            child: SizedBox(
              width: width,
              child: AnswerTable(table: table, styleSheet: MarkdownStyleSheet(), imageBuilder: _image, codeBuilder: (_, code) => Text(code)),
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

  const code = r'''| # | Test | How |
|---|---|---|
| 1 | Model file | Check it<br>then: ```python\nassert "<|im_start|>" in text\n``` |''';

  for (final (width, key) in [(360.0, 'answer-table-stacked'), (900.0, 'answer-table-grid')]) {
    testWidgets('a cell with lines and code shows them, at $width', (tester) async {
      tester.view.physicalSize = const Size(1600, 1200);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await pumpAt(tester, width, markdown: code);
      expect(find.byKey(Key(key)), findsOneWidget);
      expect(find.text('assert "<|im_start|>" in text'), findsOneWidget);
      expect(find.textContaining('<br>', findRichText: true), findsNothing);
      expect(find.textContaining('```', findRichText: true), findsNothing);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('with room, a pipe inside inline code is drawn in its own cell', (tester) async {
    tester.view.physicalSize = const Size(1600, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await pumpAt(tester, 900, markdown: '| A | B | C |\n|---|---|---|\n| x | `cat a | sort` | z |');
    expect(find.byType(Table), findsOneWidget);
    expect(find.textContaining('cat a | sort', findRichText: true), findsWidgets);
    expect(find.textContaining('z', findRichText: true), findsWidgets);
  });
}
