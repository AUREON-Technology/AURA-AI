import 'dart:io';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/core/markdown/answer_segments.dart';
import 'package:aura_client/core/markdown/math_markdown.dart';
import 'package:aura_client/core/markdown/math_paragraph.dart';
import 'package:aura_client/core/markdown/math_tex.dart';
import 'package:aura_client/features/chat/data/answer_sources.dart';
import 'package:aura_client/features/chat/presentation/widgets/message_bubble.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_markdown/flutter_markdown.dart';
import 'package:flutter_math_fork/flutter_math.dart';
import 'package:flutter_test/flutter_test.dart';

/// The answer in the screenshot of 2026-12-24, which showed every formula as code.
const _tanh = r'''
The indefinite integral of \(\tanh(x)\) is:

\[
\int \tanh(x) \, dx = \ln|\cosh(x)| + C
\]

where \(C\) is the constant of integration. Since \(\cosh(x) > 0\) for all real \(x\), the absolute value can be omitted: \(\ln(\cosh(x)) + C\).
''';

Widget _app(Widget child, {ThemeData? theme, double width = 360, Locale locale = const Locale('en'), double scale = 1}) =>
    MaterialApp(
      theme: theme ?? AuraThemeV2.light,
      locale: locale,
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      supportedLocales: AppLocalizations.supportedLocales,
      home: Builder(
        builder: (context) => MediaQuery(
          data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(scale)),
          child: Scaffold(
            body: SingleChildScrollView(child: Align(alignment: Alignment.topLeft, child: SizedBox(width: width, child: child))),
          ),
        ),
      ),
    );

String _shownText(WidgetTester tester) =>
    tester.widgetList<RichText>(find.bySubtype<RichText>()).map((t) => t.text.toPlainText()).join('\n');

void main() {
  setUpAll(() async {
    final cairo = FontLoader('Cairo')
      ..addFont(Future.value(ByteData.sublistView(File('assets/fonts/cairo/Cairo-Regular.ttf').readAsBytesSync())));
    await cairo.load();
  });

  for (final (name, theme, color) in [
    ('light', () => AuraThemeV2.light, AuraPalette.light.textPrimary),
    ('dark', () => AuraThemeV2.dark, AuraPalette.dark.textPrimary),
  ]) {
    testWidgets('the tanh answer is drawn as maths, $name', (tester) async {
      await tester.pumpWidget(_app(const AnswerMarkdown(data: _tanh), theme: theme()));
      expect(tester.takeException(), isNull);
      expect(find.byType(DisplayMath), findsOneWidget);
      expect(find.byType(Math), findsNWidgets(6));
      expect(_shownText(tester), isNot(contains(r'\')));
      expect(tester.widget<Math>(find.byType(Math).first).textStyle?.color, color);
    });
  }

  testWidgets('text without a formula goes to MarkdownBody as before', (tester) async {
    await tester.pumpWidget(_app(const MathMarkdownBody(data: r'It costs $5 to $10. **Bold**.')));
    expect(tester.widget<MarkdownBody>(find.byType(MarkdownBody)).inlineSyntaxes, isNull);
    expect(_shownText(tester), contains(r'It costs $5 to $10. Bold.'));
  });

  testWidgets('prices stay beside a dollar formula, and code stays code', (tester) async {
    await tester.pumpWidget(_app(const MathMarkdownBody(
      data: r'It costs $5 to $10 for $n$ users, or $5n$. Type `\(x\)`.',
    )));
    expect(find.byType(Math), findsNWidgets(2));
    final text = _shownText(tester);
    expect(text, contains(r'It costs $5 to $10 for '));
    expect(text, contains(r'\(x\)'));
  });

  testWidgets('formulas keep a list and a table whole', (tester) async {
    await tester.pumpWidget(_app(
      const AnswerMarkdown(
        data: '1. First:\n   \\[ x = \\frac{a}{b} \\]\n2. Second \\(y\\)\n   \$\$\n   a^2\n   = b\n   \$\$\n3. Third\n\n'
            '| f | integral |\n|---|---|\n| \\(1/x\\) | \\(\\ln|x|\\) |',
      ),
      width: 700,
    ));
    expect(find.byType(DisplayMath), findsNWidgets(2));
    expect(find.byType(Math), findsNWidgets(5));
    for (final number in ['1.', '2.', '3.']) {
      expect(find.text(number, findRichText: true), findsOneWidget);
    }
  });

  testWidgets('a formula shown twice is drawn twice', (tester) async {
    await tester.pumpWidget(_app(
      const AnswerMarkdown(data: '| f | F |\n|---|---|\n| \\(e^x\\) | \\(e^x\\) |\n\nBoth \\(e^x\\) and \\(e^x\\).\n\n\\[ e^x \\]\n\n\\[ e^x \\]'),
      width: 700,
    ));
    expect(find.byType(Math), findsNWidgets(6));
    for (final e in find.byType(Math).evaluate()) {
      final math = find.byElementPredicate((other) => other == e);
      expect(tester.getSize(math).width, greaterThan(5));
      expect(find.descendant(of: math, matching: find.byType(RichText)), findsNWidgets(2));
    }
  });

  testWidgets('a full stop does not leave its formula for the next line', (tester) async {
    for (var width = 120.0; width < 260; width += 7) {
      await tester.pumpWidget(_app(MathMarkdownBody(key: ValueKey(width), data: r'It can be omitted here (\(\cosh(x)\)).'), width: width));
      final formula = tester.getRect(find.byType(Math));
      expect(tester.takeException(), isNull);
      for (final sign in ['(', ').']) {
        expect(tester.getCenter(find.text(sign)).dy, inInclusiveRange(formula.top, formula.bottom), reason: '$width');
      }
      expect(tester.getRect(find.text(').')).left, closeTo(formula.right, 1));
    }
  });

  test('the bars of a formula do not end a table cell', () {
    final table = splitAnswer('| f | F |\n|---|---|\n| \\(1/x\\) | \\(\\ln|x|\\) |').single as TableSegment;
    expect(table.rows.single, [r'\(1/x\)', r'\(\ln|x|\)']);
  });

  testWidgets('a formula that cannot be read stays as its LaTeX', (tester) async {
    await tester.pumpWidget(_app(const MathMarkdownBody(data: r'Water is \(\ce{H2O}\).' '\n\n' r'\[ \begin{foo} x \end{foo} \]')));
    expect(tester.takeException(), isNull);
    expect(find.byType(Math), findsNothing);
    expect(_shownText(tester), allOf(contains(r'\ce{H2O}'), contains(r'\begin{foo}')));
  });

  testWidgets('a formula still being written is a quiet block, and its text once the answer ends', (tester) async {
    for (final data in [r'The integral is \(\tan', 'The integral is:\n\n\\[ \\int \\tan', 'So:\n\n\$\$\nx^2']) {
      await tester.pumpWidget(_app(MathMarkdownBody(data: data, streaming: true)));
      expect(find.byKey(const Key('math-waiting')), findsOneWidget, reason: data);
      expect(_shownText(tester), isNot(contains(r'\')), reason: data);
      await tester.pumpWidget(_app(MathMarkdownBody(data: data)));
      expect(find.byKey(const Key('math-waiting')), findsNothing, reason: data);
    }
    await tester.pumpWidget(_app(const MathMarkdownBody(data: r'A $$ to $$$ place', streaming: true)));
    expect(find.byKey(const Key('math-waiting')), findsNothing);
  });

  testWidgets('a formula wider than the screen slides instead of overflowing', (tester) async {
    await tester.pumpWidget(_app(const MathMarkdownBody(
      data: r'\[ f(x) = \frac{a_0}{2} + \sum_{n=1}^{\infty}\left( a_n \cos\frac{n\pi x}{L} + b_n \sin\frac{n\pi x}{L}\right) + a + b + c + d + e + f \]'
          '\n\n'
          r'And in a sentence \(a_1x_1 + a_2x_2 + a_3x_3 + a_4x_4 + a_5x_5 + a_6x_6 + a_7x_7 = b_1 + b_2 + b_3\) it goes on.',
    )));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    final scroll = tester.state<ScrollableState>(
      find.descendant(of: find.byType(DisplayMath), matching: find.byType(Scrollable)),
    );
    expect(scroll.position.maxScrollExtent, greaterThan(0));
    for (final e in find.byType(Math).evaluate().skip(1)) {
      expect(tester.getRect(find.byWidget(e.widget)).right, lessThanOrEqualTo(360));
    }
  });

  testWidgets('the formulas of an Arabic line stand where they were written', (tester) async {
    await tester.pumpWidget(_app(
      const AnswerMarkdown(data: r'حيث \(C\) ثابت و \(\cosh(x) > 0\) دايما و \(a^2\) كمان'),
      width: 600,
      locale: const Locale('ar'),
    ));
    final boxes = [for (final e in find.byType(Math).evaluate()) tester.getRect(find.byWidget(e.widget))];
    expect(boxes, hasLength(3));
    // Right to left: each formula is to the left of the one before it, in a gap of its own width.
    expect(boxes[0].left, greaterThan(boxes[1].right));
    expect(boxes[1].left, greaterThan(boxes[2].right));
    final paragraph = tester.renderObject<RenderMathParagraph>(find.byType(MathRichText));
    final gaps = [
      for (final (i, unit) in paragraph.text.toPlainText(includeSemanticsLabels: false).split('').indexed)
        if (unit == '\uFFFC') paragraph.getBoxesForSelection(TextSelection(baseOffset: i, extentOffset: i + 1)).single,
    ];
    final widths = [for (final g in gaps) g.right - g.left]..sort();
    final drawn = [for (final b in boxes) b.width]..sort();
    for (final (i, w) in widths.indexed) {
      expect(w, closeTo(drawn[i], 0.01));
    }
  });

  testWidgets('an English line inside an Arabic answer reads left to right', (tester) async {
    await tester.pumpWidget(_app(
      const AnswerMarkdown(data: 'الشرح بالعربي\n\nThe value \\(a\\) then \\(b\\) here'),
      width: 600,
      locale: const Locale('ar'),
    ));
    final boxes = [for (final e in find.byType(Math).evaluate()) tester.getRect(find.byWidget(e.widget))];
    expect(boxes[0].right, lessThan(boxes[1].left));
  });

  test('a formula says nothing about the direction of a message', () {
    expect(directionOfText(r'\(\tanh(x)\) تكاملها'), TextDirection.rtl);
    expect(directionOfText(r'\[ \int \tan'), isNull);
    expect(directionOfText(r'\(x\) is small'), TextDirection.ltr);
  });

  testWidgets('Arabic words inside a formula are one piece of shaped text', (tester) async {
    await tester.pumpWidget(_app(
      const MathMarkdownBody(data: r'\[ \text{السرعة} = \frac{\text{المسافة}}{\text{الزمن}} \]'),
      locale: const Locale('ar'),
    ));
    expect(tester.takeException(), isNull);
    for (final word in ['السرعة', 'المسافة', 'الزمن']) {
      expect(find.text(word), findsOneWidget);
    }
  });

  testWidgets('the same formula in a heading, in the text and after a theme change has its own look', (tester) async {
    const body = AnswerMarkdown(data: '# Title \\(x\\)\n\nText \\(x\\)');
    await tester.pumpWidget(_app(body));
    final heights = [for (final e in find.byType(Math).evaluate()) tester.getSize(find.byWidget(e.widget)).height];
    expect(heights.first, greaterThan(heights.last * 1.1));
    Color? drawn() => tester.widgetList<RichText>(find.descendant(of: find.byType(Math), matching: find.byType(RichText))).last.text.style?.color;
    expect(drawn(), AuraPalette.light.textPrimary);
    await tester.pumpWidget(_app(body, theme: AuraThemeV2.dark));
    await tester.pumpAndSettle();
    expect(drawn(), AuraPalette.dark.textPrimary);
  });

  test('what models write is read', () {
    for (final tex in [
      r'\begin{align*} a &= b \\ &= c \end{align*}', r'\begin{equation} x \tag{1} \end{equation}',
      r'\begin{gather} x \\ y \end{gather}', r'\begin{cases} x & x>0 \\ -x & \text{otherwise} \end{cases}',
      r'\begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}', r'\begin{array}{c|c} a & b \\ \hline c & d \end{array}',
      r'\boxed{x=2}', r'\mathbb{R}', r'\sech x', r'\oint_C \mathbf{F}\cdot d\mathbf{r}', r'\xrightarrow{f}',
      r'90^\circ', r'\left\{ x \in \mathbb{R} \mid x > 0 \right\}', r'\underbrace{a+b}_{c}', r'\nonumber x',
    ]) {
      expect(readTex(tex), isNotNull, reason: tex);
    }
    expect(readTex(r'\frac{a}{'), isNull);
  });

  test('a source marker inside a formula is part of the formula', () {
    const sources = [TurnSource(n: 3, kind: 'web', title: 'Page')];
    expect(linkSourceMarkers(r'\(\sqrt[3]{x}\) as in [3]', sources), r'\(\sqrt[3]{x}\) as in [[3]](aura-source:3)');
    expect(linkSourceMarkers(r'`[3]` and \[ a[3] \]', sources), r'`[3]` and \[ a[3] \]');
  });

  testWidgets('a source marker beside a formula still opens its source', (tester) async {
    int? opened;
    await tester.pumpWidget(_app(AnswerMarkdown(data: r'So \(x\) holds [[3]](aura-source:3)', onSource: (n) => opened = n)));
    await tester.tapOnText(find.textRange.ofSubstring('[3]'));
    expect(opened, 3);
  });

  testWidgets('a screen reader hears words, and the font size is followed once', (tester) async {
    final semantics = tester.ensureSemantics();
    const data = r'The value \(x^2\) is' '\n\n' r'\[ \frac{a}{b} \]';
    await tester.pumpWidget(_app(const MathMarkdownBody(data: data)));
    expect(find.bySemanticsLabel(RegExp('x squared')), findsOneWidget);
    expect(find.bySemanticsLabel(RegExp('a over b')), findsOneWidget);
    semantics.dispose();
    final before = [for (final e in find.byType(Math).evaluate()) tester.getRect(find.byWidget(e.widget)).height];
    await tester.pumpWidget(_app(const MathMarkdownBody(data: data), scale: 2));
    final after = [for (final e in find.byType(Math).evaluate()) tester.getRect(find.byWidget(e.widget)).height];
    for (final (i, h) in before.indexed) {
      expect(after[i] / h, closeTo(2, 0.15));
    }
  });
}
