import 'package:flutter/widgets.dart';
import 'package:flutter_math_fork/ast.dart';
// The one type a custom node has to return is not exported by the package.
// ignore: implementation_imports
import 'package:flutter_math_fork/src/ast/syntax_tree.dart' show BuildResult;
import 'package:flutter_math_fork/tex.dart';

import 'package:aura_client/core/design_system/typography.dart';

/// LaTeX as models write it, read into what `flutter_math_fork` draws.
///
/// Two gaps in the package are filled here. It lacks the document-level environments (`align`,
/// `equation`, ...) and a few commands, which are rewritten to ones it has. And it draws text one
/// letter at a time in its own fonts, which breaks Arabic, so right-to-left words are drawn as
/// one piece of shaped text.

const _settings = TexParserSettings(strict: Strict.ignore);

/// Longer than any formula a person reads on a phone; parsing is on the UI thread.
const _maxLength = 4000;

/// [tex] ready to draw, or null when it cannot be read as maths.
SyntaxTree? readTex(String tex) => tex.length > _maxLength ? null : _parse(tex);

/// The formulas one widget draws, kept from one build to the next: an answer is laid out again for
/// every piece that streams in.
///
/// Never shared between widgets, nor between two looks. A tree holds the global keys of the widgets
/// it built, so a formula shown in two places would vanish from one of them; and it does not build
/// them again for a new font size, nor its large operators for a new colour.
class TexTrees {
  var _kept = <(String, Object, int), SyntaxTree?>{};
  var _used = <(String, Object, int), SyntaxTree?>{};

  /// Call before the formulas of a build are read; those the last build did not use are dropped.
  void startBuild() {
    _kept = _used;
    _used = {};
  }

  /// [tex] drawn in [look], its size and colour.
  SyntaxTree? read(String tex, Object look) {
    var n = 0;
    while (_used.containsKey((tex, look, n))) {
      n++;
    }
    final key = (tex, look, n);
    return _used[key] = _kept.containsKey(key) ? _kept[key] : readTex(tex);
  }
}

final _aligned = RegExp(r'\\(begin|end)\{(?:align|alignat|eqnarray|split)\*?\}(?:(?<=begin\{alignat\*?\})\{\d+\})?');
final _gathered = RegExp(r'\\(begin|end)\{(?:gather|multline)\*?\}');
final _dropped = RegExp(
  r'\\(?:begin|end)\{equation\*?\}|\\(?:nonumber|notag)(?![A-Za-z])|\\label\{[^}]*\}|\\require\{[^}]*\}',
);
final _tag = RegExp(r'\\tag\*?\{([^}]*)\}');
final _operators = RegExp(r'\\(sech|csch|arcsinh|arccosh|arctanh|erf|sgn|rank|tr|Var|Cov)(?![A-Za-z])');

const _rtlLetter = r'[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFC]';
final _hasRtl = RegExp(_rtlLetter);
final _rtlText = RegExp(r'\\(?:text|textbf|textit|textrm|mathrm|mbox)\{([^{}]*)\}');
final _rtlBare = RegExp('$_rtlLetter(?:$_rtlLetter|[ ،](?=$_rtlLetter))*');

/// Stands for one right-to-left phrase while the package reads the rest: characters it accepts in
/// text and nothing else here uses.
const _placeholder = 0x9000;

SyntaxTree? _parse(String raw) {
  final words = <String>[];
  String hold(String phrase) {
    words.add(phrase);
    return '\\text{${String.fromCharCode(_placeholder + words.length - 1)}}';
  }

  final tex = raw
      .replaceAllMapped(_aligned, (m) => '\\${m[1]}{aligned}')
      .replaceAllMapped(_gathered, (m) => '\\${m[1]}{matrix}')
      .replaceAll(_dropped, '')
      .replaceAllMapped(_tag, (m) => '\\qquad (\\text{${m[1]}})')
      .replaceAllMapped(_operators, (m) => '\\operatorname{${m[1]}}')
      .replaceAllMapped(_rtlText, (m) => _hasRtl.hasMatch(m[1]!) ? hold(m[1]!) : m[0]!)
      .replaceAllMapped(_rtlBare, (m) => hold(m[0]!));
  try {
    final row = TexParser(tex, _settings).parse();
    return SyntaxTree(greenRoot: words.isEmpty ? row : _withWords(row, words) as EquationRowNode);
  } catch (_) {
    // The package's own errors, and whatever an unusual input trips inside it.
    return null;
  }
}

GreenNode _withWords(GreenNode node, List<String> words) {
  if (node is SymbolNode) {
    final i = node.symbol.runes.first - _placeholder;
    return i >= 0 && i < words.length ? _RtlWordsNode(words[i]) : node;
  }
  if (node is LeafNode) return node;
  final children = [for (final c in node.children) c == null ? null : _withWords(c, words)];
  if (node is EquationRowNode) return node.updateChildren(children.cast<GreenNode>());
  return node.updateChildren(
    children.contains(null) ? children.cast<EquationRowNode?>() : children.cast<EquationRowNode>(),
  );
}

class _RtlWordsNode extends LeafNode {
  _RtlWordsNode(this.text);

  final String text;

  @override
  Mode get mode => Mode.text;

  @override
  AtomType get leftType => AtomType.ord;

  @override
  AtomType get rightType => AtomType.ord;

  @override
  bool shouldRebuildWidget(MathOptions oldOptions, MathOptions newOptions) =>
      oldOptions.color != newOptions.color || oldOptions.sizeMultiplier != newOptions.sizeMultiplier;

  @override
  BuildResult buildWidget(MathOptions options, List<BuildResult?> childBuildResults) => BuildResult(
        options: options,
        widget: Text(
          text,
          textDirection: TextDirection.rtl,
          textScaler: TextScaler.noScaling,
          style: TextStyle(
            fontFamily: AuraTypography.arabicFallback.first,
            color: options.color,
            fontSize: options.fontSize * options.sizeMultiplier * 0.86,
            height: 1.2,
          ),
        ),
      );
}
