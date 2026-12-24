/// Where the formulas are in a piece of markdown.
///
/// A model writes maths as LaTeX between `\( ... \)` or `$ ... $` in a sentence, and between
/// `\[ ... \]` or `$$ ... $$` on its own. Markdown reads those backslashes as escapes and drops
/// them, so every step that touches an answer's text has to know which parts are formulas and
/// leave them alone.
library;

/// Code first, so that maths inside it is left alone.
final _maths = RegExp(
  r'(```[\s\S]*?(?:```|$)|`[^`\n]*`)'
  r'|(?<!\\)\\\(([\s\S]+?)\\\)'
  r'|(?<!\\)\\\[([\s\S]+?)\\\]'
  r'|(?<!\\)\$\$([^$]+?)\$\$'
  r'|(?<![\\$\w])\$((?![\s$])(?:\\.|[^$\\\n])*?(?<!\s))\$(?![\d$])',
);

final _pureNumber = RegExp(r'^-?\d+(?:\.\d+)?$');
final _short = RegExp(r'^\d{0,3}(?:[A-Za-z]|[a-z]{2})(?:[+\-*/()\d\sA-Za-z,]{0,6})$');
final _openEnded = RegExp(r'[=<>+\-*/(,]$');
final _word = RegExp(r'[A-Za-z]{3,}');
final _mathMark = RegExp(r'[\^_=<>]');

/// Whether what stands between two dollar signs is maths, not "5 a month and the second".
/// The server's `is_dollar_maths` (`aura_core/text/maths.py`) is the same rule.
bool isDollarMaths(String content) {
  final text = content.trim();
  if (text.isEmpty) return false;
  if (text.contains(r'\')) return true;
  if (_word.hasMatch(text) || _openEnded.hasMatch(text)) return false;
  return _mathMark.hasMatch(text) || _pureNumber.hasMatch(text) || _short.hasMatch(text);
}

/// One formula in a text: where it is, its LaTeX, and whether it stands on its own.
class MathSpan {
  const MathSpan(this.start, this.end, this.tex, {required this.display});
  final int start;
  final int end;
  final String tex;
  final bool display;
}

/// The formulas in [text], in order. None inside code.
List<MathSpan> mathSpans(String text) {
  if (!text.contains(r'\(') && !text.contains(r'\[') && !text.contains(r'$')) return const [];
  final out = <MathSpan>[];
  for (final m in _maths.allMatches(text)) {
    if (m[1] != null) continue;
    final tex = m[2] ?? m[3] ?? m[4] ?? m[5]!;
    if ((m[4] != null || m[5] != null) && !isDollarMaths(tex)) continue;
    out.add(MathSpan(m.start, m.end, tex, display: m[3] != null || m[4] != null));
  }
  return out;
}

/// [text] with each formula replaced by what [math] gives, and the parts between by what [other]
/// gives (as they are when it is null).
String mapMaths(String text, {required String Function(MathSpan span) math, String Function(String part)? other}) {
  final spans = mathSpans(text);
  final keep = other ?? (String part) => part;
  if (spans.isEmpty) return keep(text);
  final out = StringBuffer();
  var at = 0;
  for (final span in spans) {
    out
      ..write(keep(text.substring(at, span.start)))
      ..write(math(span));
    at = span.end;
  }
  out.write(keep(text.substring(at)));
  return out.toString();
}

/// A formula that has started and not ended, at the end of a text that is still being written.
/// `$$` counts only with something like maths after it: "$$ - $$$" is a price range.
final openMath = RegExp(r'(?<!\\)(?:\\\(|\\\[|\$\$(?=\s*\\|\s*\n|[A-Za-z(])|\$(?=\\[A-Za-z]))[^$]*$');
