import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter_markdown/flutter_markdown.dart';
import 'package:flutter_math_fork/ast.dart' show SyntaxTree;
import 'package:flutter_math_fork/flutter_math.dart';
import 'package:markdown/markdown.dart' as md;

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/core/markdown/math_paragraph.dart';
import 'package:aura_client/core/markdown/math_spans.dart';
import 'package:aura_client/core/markdown/math_tex.dart';
import 'package:aura_client/core/markdown/math_words.dart';
import 'package:aura_client/l10n/l10n.dart';

/// [MarkdownBody] that draws formulas. Text without one is given to [MarkdownBody] as it is.
///
/// `\[ ... \]`, `$$ ... $$` and a bare `\begin{align}` are drawn on their own, centred, and slide
/// sideways when they are wider than the screen; `\( ... \)` and `$ ... $` are drawn in the
/// sentence. A formula that cannot be read stays as its LaTeX, in the code font. While [streaming],
/// one that has not ended yet is a quiet block, so that no code flashes by.
class MathMarkdownBody extends StatelessWidget {
  const MathMarkdownBody({
    super.key,
    required this.data,
    this.styleSheet,
    this.selectable = false,
    this.streaming = false,
    this.sizedImageBuilder,
    this.onTapLink,
  });

  final String data;
  final MarkdownStyleSheet? styleSheet;
  final bool selectable;
  final bool streaming;
  final MarkdownSizedImageBuilder? sizedImageBuilder;
  final MarkdownTapLinkCallback? onTapLink;

  static bool _hasMaths(String data, bool streaming) =>
      data.contains(r'\begin{') || mathSpans(data).isNotEmpty || (streaming && openMath.hasMatch(data));

  @override
  Widget build(BuildContext context) {
    if (!_hasMaths(data, streaming)) {
      return MarkdownBody(
        data: data,
        styleSheet: styleSheet,
        selectable: selectable,
        sizedImageBuilder: sizedImageBuilder,
        onTapLink: onTapLink,
      );
    }
    final sheet = MarkdownStyleSheet.fromTheme(Theme.of(context)).merge(styleSheet);
    return MarkdownBody(
      // It reads its text again only when the text changes, and an answer that stops inside a
      // formula ends without one more letter.
      key: ValueKey(streaming),
      data: data,
      styleSheet: styleSheet,
      selectable: selectable,
      sizedImageBuilder: sizedImageBuilder,
      onTapLink: onTapLink,
      blockSyntaxes: [_MathBlockSyntax(streaming: streaming)],
      inlineSyntaxes: [
        _MathLineSyntax(),
        _BracketMathSyntax(r'\\\(([\s\S]+?)\\\)', 0x5C, 'math'),
        _BracketMathSyntax(r'\\\[([\s\S]+?)\\\]', 0x5C, 'mathdisplay'),
        _DollarMathSyntax(r'\$\$([^$]+?)\$\$', 'mathdisplay'),
        _DollarMathSyntax(r'\$((?![\s$])(?:\\.|[^$\\\n])*?[^\s\\$])\$(?![\d$])', 'math'),
        if (streaming) _OpenMathSyntax(),
      ],
      builders: {
        'mathblock': _MathBlockBuilder(sheet),
        'mathblockopen': _MathBlockBuilder(sheet),
        'mathline': _MathLineBuilder(sheet, selectable, sizedImageBuilder, onTapLink),
      },
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Reading
// ---------------------------------------------------------------------------------------------

md.Element _element(String tag, [String tex = '']) => md.Element.empty(tag)..attributes['tex'] = tex.trim();

/// A formula on lines of its own. A block of its own, not a paragraph, because a line of it that
/// starts with "=", "-" or "+" is a heading or a list to markdown.
class _MathBlockSyntax extends md.BlockSyntax {
  const _MathBlockSyntax({required this.streaming});

  final bool streaming;

  static final _start = RegExp(
    r'^ {0,3}(\\\[|\$\$|\\begin\{(?:equation|align|alignat|gather|multline|eqnarray|cases|[pbBvV]?matrix|aligned|gathered|array)\*?\})',
  );
  static final _afterEnd = RegExp(r'^\s*[.,;:،؛]?\s*$');

  @override
  RegExp get pattern => _start;

  /// The formula that starts here and the lines it takes; `tex` is null while it is not finished.
  ({String? tex, int lines})? _read(md.BlockParser parser) {
    final first = parser.current.content;
    final match = _start.firstMatch(first);
    if (match == null) return null;
    final open = match[1]!;
    final environment = open.startsWith(r'\begin');
    final close = switch (open) {
      r'\[' => r'\]',
      r'$$' => r'$$',
      _ => open.replaceFirst('begin', 'end'),
    };
    final tex = StringBuffer(environment ? open : '');
    var line = first.substring(match.end);
    for (var n = 1;; n++) {
      final at = line.indexOf(close);
      if (at >= 0) {
        if (!_afterEnd.hasMatch(line.substring(at + close.length))) return null;
        tex.write(line.substring(0, at));
        if (environment) tex.write(close);
        if (open == r'$$' && !isDollarMaths('$tex')) return null;
        return '$tex'.trim().isEmpty ? null : (tex: '$tex', lines: n);
      }
      tex.writeln(line);
      final next = parser.peek(n);
      if (next == null) {
        final waiting = streaming && (open != r'$$' || openMath.hasMatch('$open$tex'));
        return waiting ? (tex: null, lines: n) : null;
      }
      line = next.content;
    }
  }

  @override
  bool canParse(md.BlockParser parser) => _read(parser) != null;

  @override
  bool canEndBlock(md.BlockParser parser) => true;

  @override
  md.Node? parse(md.BlockParser parser) {
    final (:tex, :lines) = _read(parser)!;
    for (var i = 0; i < lines; i++) {
      parser.advance();
    }
    return tex == null ? _element('mathblockopen') : _element('mathblock', tex);
  }
}

class _BracketMathSyntax extends md.InlineSyntax {
  _BracketMathSyntax(super.pattern, int start, this.tag) : super(startCharacter: start);

  final String tag;

  @override
  bool onMatch(md.InlineParser parser, Match match) {
    parser.addNode(_element(tag, match[1]!));
    return true;
  }
}

class _DollarMathSyntax extends md.InlineSyntax {
  _DollarMathSyntax(super.pattern, this.tag) : super(startCharacter: 0x24);

  final String tag;

  static final _wordBefore = RegExp(r'[\w$]');

  @override
  bool tryMatch(md.InlineParser parser, [int? startMatchPos]) {
    final at = startMatchPos ?? parser.pos;
    if (at > 0 && tag == 'math' && _wordBefore.hasMatch(parser.source[at - 1])) return false;
    final match = pattern.matchAsPrefix(parser.source, at);
    if (match == null || !isDollarMaths(match[1]!)) return false;
    return super.tryMatch(parser, startMatchPos);
  }

  @override
  bool onMatch(md.InlineParser parser, Match match) {
    parser.addNode(_element(tag, match[1]!));
    return true;
  }
}

/// The start of a formula whose end has not arrived.
class _OpenMathSyntax extends md.InlineSyntax {
  _OpenMathSyntax() : super(openMath.pattern);

  @override
  bool onMatch(md.InlineParser parser, Match match) {
    parser.addNode(_element('mathopen'));
    return true;
  }
}

/// Takes the whole text of a paragraph, list item, heading or cell when it holds a formula, so
/// that it is laid out as one [MathRichText].
class _MathLineSyntax extends md.InlineSyntax {
  _MathLineSyntax() : super(r'[\s\S]+');

  static final content = Expando<List<md.Node>>();
  bool _inside = false;

  static bool _hasMath(md.Node node) =>
      node is md.Element && (node.tag.startsWith('math') || (node.children ?? const []).any(_hasMath));

  @override
  bool tryMatch(md.InlineParser parser, [int? startMatchPos]) {
    if (_inside || parser.pos != 0 || !(parser.source.contains(r'\') || parser.source.contains(r'$'))) return false;
    _inside = true;
    final List<md.Node> nodes;
    try {
      nodes = md.InlineParser(parser.source, parser.document).parse();
    } finally {
      _inside = false;
    }
    if (!nodes.any(_hasMath)) return false;
    final line = _element('mathline');
    content[line] = nodes;
    parser
      ..addNode(line)
      ..consume(parser.source.length);
    return true;
  }

  @override
  bool onMatch(md.InlineParser parser, Match match) => true;
}

// ---------------------------------------------------------------------------------------------
// Drawing
// ---------------------------------------------------------------------------------------------

/// Computer Modern reads smaller than the app's fonts at the same size.
const _inlineScale = 1.1;
const _displayScale = 1.2;

/// A formula, with its words for a screen reader. [scaled] is off where the text around it already
/// scales it to the person's font size.
Widget _formula(SyntaxTree tree, String tex, TextStyle style, MathStyle mathStyle, {bool scaled = true}) => Math(
      ast: tree,
      mathStyle: mathStyle,
      textStyle: TextStyle(color: style.color, fontSize: style.fontSize, fontWeight: style.fontWeight),
      textScaleFactor: scaled ? null : 1,
      onErrorFallback: (_) => Text(tex, style: _codeStyle(style)),
    );

Object _look(TextStyle style, TextScaler scaler) => (scaler.scale(style.fontSize ?? 15), style.color, style.fontWeight);

TextStyle _codeStyle(TextStyle base) => base.copyWith(
      fontFamily: AuraTypography.monoFamily,
      fontFamilyFallback: AuraTypography.monoFallback,
      fontSize: (base.fontSize ?? 15) * 0.87,
    );

class _Waiting extends StatelessWidget {
  const _Waiting({required this.width, required this.height});

  final double width;
  final double height;

  @override
  Widget build(BuildContext context) => Semantics(
        label: context.l10n.chatFormulaWaiting,
        child: Container(
          key: const Key('math-waiting'),
          width: width,
          height: height,
          decoration: BoxDecoration(
            color: AuraPalette.of(context).surfaceVariant,
            borderRadius: BorderRadius.circular(AuraRadius.sm),
          ),
        ),
      );
}

class _MathBlockBuilder extends MarkdownElementBuilder {
  _MathBlockBuilder(this.sheet);

  final MarkdownStyleSheet sheet;

  @override
  bool isBlockElement() => true;

  @override
  Widget? visitElementAfterWithContext(
    BuildContext context,
    md.Element element,
    TextStyle? preferredStyle,
    TextStyle? parentStyle,
  ) {
    if (element.tag == 'mathblockopen') {
      return const Center(
        child: Padding(
          padding: EdgeInsets.symmetric(vertical: AuraSpacing.sm),
          child: _Waiting(width: 220, height: 40),
        ),
      );
    }
    return DisplayMath(tex: element.attributes['tex']!, style: sheet.p ?? const TextStyle(fontSize: 15));
  }
}

/// One formula on its own: centred, or sliding sideways under a faded edge when it is too wide.
class DisplayMath extends StatefulWidget {
  const DisplayMath({super.key, required this.tex, required this.style});

  final String tex;
  final TextStyle style;

  @override
  State<DisplayMath> createState() => _DisplayMathState();
}

class _DisplayMathState extends State<DisplayMath> {
  final _scroll = ScrollController();
  final _trees = TexTrees();
  bool _before = false;
  bool _after = false;

  bool _update(ScrollMetrics metrics) {
    final before = metrics.extentBefore > 1;
    final after = metrics.extentAfter > 1;
    if (before != _before || after != _after) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        setState(() {
          _before = before;
          _after = after;
        });
      });
    }
    return false;
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final style = DefaultTextStyle.of(context).style.merge(widget.style);
    _trees.startBuild();
    final tree = _trees.read(widget.tex, _look(style, MediaQuery.textScalerOf(context)));
    final language = Localizations.maybeLocaleOf(context)?.languageCode ?? 'en';
    final content = tree == null
        ? Text(widget.tex, key: const Key('math-source'), style: _codeStyle(style))
        : Semantics(
            label: spokenFormula(widget.tex, language: language),
            excludeSemantics: true,
            child: _formula(
              tree, widget.tex, style.copyWith(fontSize: (style.fontSize ?? 15) * _displayScale), MathStyle.display,
            ),
          );
    const clear = Color(0x00FFFFFF);
    const solid = Color(0xFFFFFFFF);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
      child: LtrContent(
        child: LayoutBuilder(
          builder: (context, box) => ShaderMask(
            blendMode: BlendMode.dstIn,
            shaderCallback: (bounds) => LinearGradient(
              colors: [_before ? clear : solid, solid, solid, _after ? clear : solid],
              stops: const [0, 0.08, 0.88, 1],
            ).createShader(bounds),
            child: NotificationListener<ScrollMetricsNotification>(
              onNotification: (n) => _update(n.metrics),
              child: NotificationListener<ScrollUpdateNotification>(
                onNotification: (n) => _update(n.metrics),
                child: SingleChildScrollView(
                  controller: _scroll,
                  scrollDirection: Axis.horizontal,
                  child: ConstrainedBox(
                    constraints: BoxConstraints(minWidth: box.maxWidth.isFinite ? box.maxWidth : 0),
                    child: Center(child: content),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _MathLineBuilder extends MarkdownElementBuilder {
  _MathLineBuilder(this.sheet, this.selectable, this.imageBuilder, this.onTapLink);

  final MarkdownStyleSheet sheet;
  final bool selectable;
  final MarkdownSizedImageBuilder? imageBuilder;
  final MarkdownTapLinkCallback? onTapLink;

  @override
  Widget? visitElementAfterWithContext(
    BuildContext context,
    md.Element element,
    TextStyle? preferredStyle,
    TextStyle? parentStyle,
  ) {
    final nodes = _MathLineSyntax.content[element];
    if (nodes == null) return null;
    return _MathLine(
      nodes: nodes,
      style: parentStyle ?? sheet.p ?? const TextStyle(fontSize: 15),
      sheet: sheet,
      selectable: selectable,
      imageBuilder: imageBuilder,
      onTapLink: onTapLink,
    );
  }
}

/// A line of an answer with formulas in it: the inline markdown the chat uses, in one paragraph.
class _MathLine extends StatefulWidget {
  const _MathLine({
    required this.nodes,
    required this.style,
    required this.sheet,
    required this.selectable,
    required this.imageBuilder,
    required this.onTapLink,
  });

  final List<md.Node> nodes;
  final TextStyle style;
  final MarkdownStyleSheet sheet;
  final bool selectable;
  final MarkdownSizedImageBuilder? imageBuilder;
  final MarkdownTapLinkCallback? onTapLink;

  @override
  State<_MathLine> createState() => _MathLineState();
}

class _MathLineState extends State<_MathLine> {
  final _recognizers = <TapGestureRecognizer>[];
  final _trees = TexTrees();

  void _clear() {
    for (final r in _recognizers) {
      r.dispose();
    }
    _recognizers.clear();
  }

  @override
  void dispose() {
    _clear();
    super.dispose();
  }

  static String _words(List<md.Node> nodes) => nodes.map((n) {
        if (n is md.Element) return n.tag.startsWith('math') || n.tag == 'code' ? ' ' : _words(n.children ?? const []);
        return n.textContent;
      }).join();

  @override
  Widget build(BuildContext context) {
    _clear();
    _trees.startBuild();
    final style = DefaultTextStyle.of(context).style.merge(widget.style);
    // A paragraph reads in the direction of its own words; the answer's holds when it has none.
    final direction = directionOfText(_words(widget.nodes)) ?? Directionality.of(context);
    final spans = _spans(widget.nodes, style, null, direction);
    Widget line(BuildContext context) => MathRichText(
          text: TextSpan(style: style, children: spans),
          textDirection: direction,
          textScaler: MediaQuery.textScalerOf(context),
          selectionRegistrar: SelectionContainer.maybeOf(context),
          selectionColor: DefaultSelectionStyle.of(context).selectionColor ??
              Theme.of(context).colorScheme.primary.withValues(alpha: 0.4),
        );
    if (!widget.selectable || SelectionContainer.maybeOf(context) != null) return line(context);
    return SelectionArea(child: Builder(builder: line));
  }

  static final _closes = RegExp(r'^[.,;:!?)\]}،؛؟»"”%]+');
  static final _opens = RegExp(r'[(\[{«"“]+$');

  /// A line may break on either side of a formula, whatever stands there. So the full stop after
  /// one, or the bracket before it, is drawn as part of it.
  List<InlineSpan> _spans(List<md.Node> nodes, TextStyle style, GestureRecognizer? tap, TextDirection direction) {
    bool maths(int i) => i >= 0 && i < nodes.length && nodes[i] is md.Element && (nodes[i] as md.Element).tag == 'math';
    String text(int i) => i >= 0 && i < nodes.length && nodes[i] is! md.Element ? nodes[i].textContent : '';
    String before(int i) => maths(i) ? _opens.stringMatch(text(i - 1)) ?? '' : '';
    String after(int i) => maths(i) ? _closes.stringMatch(text(i + 1)) ?? '' : '';
    return [
      for (final (i, node) in nodes.indexed)
        if (maths(i))
          _mathSpan(node as md.Element, style, direction, before: before(i), after: after(i))
        else if (text(i) case final words when words.isNotEmpty)
          _span(
            md.Text(words.substring(after(i - 1).length, math.max(after(i - 1).length, words.length - before(i + 1).length))),
            style, tap, direction,
          )
        else
          _span(node, style, tap, direction),
    ];
  }

  InlineSpan _span(md.Node node, TextStyle style, GestureRecognizer? tap, TextDirection direction) {
    if (node is! md.Element) {
      return TextSpan(text: node.textContent.replaceAll('\n', ' '), style: style, recognizer: tap);
    }
    final sheet = widget.sheet;
    TextSpan inside(TextStyle? more, [GestureRecognizer? recognizer]) => TextSpan(
          children: _spans(node.children ?? const [], style.merge(more), recognizer ?? tap, direction),
        );
    switch (node.tag) {
      case 'math' || 'mathdisplay':
        return _mathSpan(node, style, direction);
      case 'mathopen':
        return _placed(const _Waiting(width: 56, height: 16), direction, PlaceholderAlignment.middle);
      case 'strong':
        return inside(sheet.strong);
      case 'em':
        return inside(sheet.em);
      case 'del':
        return inside(sheet.del);
      case 'code':
        return TextSpan(text: node.textContent, style: style.merge(sheet.code), recognizer: tap);
      case 'br':
        return const TextSpan(text: '\n');
      case 'a':
        final open = widget.onTapLink;
        if (open == null) return inside(sheet.a);
        final recognizer = TapGestureRecognizer()
          ..onTap = () => open(node.textContent, node.attributes['href'], node.attributes['title'] ?? '');
        _recognizers.add(recognizer);
        return inside(sheet.a, recognizer);
      case 'img':
        final uri = Uri.tryParse(node.attributes['src'] ?? '');
        final build = widget.imageBuilder;
        final alt = node.attributes['alt'];
        if (uri == null || build == null) return TextSpan(text: alt ?? '', style: style);
        return _placed(
          build(MarkdownImageConfig(uri: uri, alt: alt, title: node.attributes['title'])),
          direction,
          PlaceholderAlignment.middle,
        );
      default:
        return inside(null);
    }
  }

  /// How long a formula looks, near enough to tell one that may need a second line.
  static int _looks(String tex) => tex.replaceAll(RegExp(r'\\[A-Za-z]+|[{}_^\s\\]'), '').length;

  InlineSpan _mathSpan(
    md.Element node,
    TextStyle style,
    TextDirection direction, {
    String before = '',
    String after = '',
  }) {
    final tex = node.attributes['tex']!;
    final tree = _trees.read(tex, _look(style, TextScaler.noScaling));
    if (tree == null) {
      return TextSpan(
        children: [
          TextSpan(text: before, style: style),
          TextSpan(text: tex, style: _codeStyle(style)),
          TextSpan(text: after, style: style),
        ],
      );
    }
    Widget sign(String text) => Text(text, style: style, textScaler: TextScaler.noScaling);
    Widget beside(Widget child, String before, String after) => before.isEmpty && after.isEmpty
        ? child
        : Row(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.baseline,
            textBaseline: TextBaseline.alphabetic,
            textDirection: direction,
            children: [
              if (before.isNotEmpty) Directionality(textDirection: direction, child: sign(before)),
              Flexible(child: child),
              if (after.isNotEmpty) Directionality(textDirection: direction, child: sign(after)),
            ],
          );
    final language = Localizations.maybeLocaleOf(context)?.languageCode ?? 'en';
    final size = style.copyWith(fontSize: (style.fontSize ?? 15) * _inlineScale);
    final whole = _formula(
      tree, tex, size, node.tag == 'math' ? MathStyle.text : MathStyle.display, scaled: false,
    ) as Math;
    final label = spokenFormula(tex, language: language);
    final parts = _looks(tex) < 22 ? const <Math>[] : whole.texBreak().parts;
    // Pieces of a formula read left to right, so a right-to-left line takes it whole.
    if (direction == TextDirection.rtl || parts.length < 2) {
      return _placed(_said(beside(FittedBox(fit: BoxFit.scaleDown, child: whole), before, after), label), direction);
    }
    return TextSpan(
      children: [
        for (final (i, part) in parts.indexed)
          _placed(
            _said(
              beside(
                Padding(
                  // The space after an operator belongs to neither piece.
                  padding: EdgeInsetsDirectional.only(end: i < parts.length - 1 ? size.fontSize! * 0.24 : 0),
                  child: FittedBox(fit: BoxFit.scaleDown, child: part),
                ),
                i == 0 ? before : '',
                i == parts.length - 1 ? after : '',
              ),
              i == 0 ? label : null,
            ),
            direction,
          ),
      ],
    );
  }

  Widget _said(Widget child, String? label) =>
      label == null ? ExcludeSemantics(child: child) : Semantics(label: label, excludeSemantics: true, child: child);

  /// [child] in the line. In a right-to-left line a mark on each side keeps it part of that line's
  /// direction even between two Latin words, which [MathRichText] counts on.
  InlineSpan _placed(Widget child, TextDirection direction, [PlaceholderAlignment? alignment]) {
    final span = WidgetSpan(
      alignment: alignment ?? PlaceholderAlignment.baseline,
      baseline: TextBaseline.alphabetic,
      child: LtrContent(child: child),
    );
    if (direction == TextDirection.ltr) return span;
    const mark = TextSpan(text: '\u200F', semanticsLabel: '');
    return TextSpan(children: [mark, span, mark]);
  }
}
