import 'package:flutter/material.dart';

import 'aura_palette.dart';

/// The code editor's syntax colours, one set per brightness. The field behind them is the
/// palette's `surface`: near-black in dark, white in light.
@immutable
class EditorSyntaxColors {
  const EditorSyntaxColors({
    required this.keyword,
    required this.string,
    required this.comment,
    required this.number,
    required this.functionName,
    required this.className,
    required this.operatorSign,
  });

  final Color keyword;
  final Color string;
  final Color comment;
  final Color number;
  final Color functionName;
  final Color className;
  final Color operatorSign;

  /// One Dark's colours, as the editor has always used.
  static const dark = EditorSyntaxColors(
    keyword: Color(0xFFC678DD),
    string: Color(0xFF98C379),
    comment: Color(0xFF5C6370),
    number: Color(0xFFD19A66),
    functionName: Color(0xFF61AFEF),
    className: Color(0xFFE5C07B),
    operatorSign: Color(0xFFC678DD),
  );

  /// The same hues, dark enough for white: every one is at least 6:1 on #FFFFFF (One Dark's
  /// coloured tokens are 1.7:1 to 2.9:1 there), and at least 4.5:1 on the light palette's greys.
  static const light = EditorSyntaxColors(
    keyword: Color(0xFFA626A4),
    string: Color(0xFF116329),
    comment: Color(0xFF57606A),
    number: Color(0xFF9A4A08),
    functionName: Color(0xFF0550AE),
    className: Color(0xFF7D5800),
    operatorSign: Color(0xFFA626A4),
  );

  static EditorSyntaxColors of(Brightness brightness) => brightness == Brightness.dark ? dark : light;

  /// Every colour, by the highlight token it paints.
  Map<String, Color> get byToken => {
        'keyword': keyword,
        'string': string,
        'comment': comment,
        'number': number,
        'function': functionName,
        'class': className,
        'operator': operatorSign,
      };
}

/// The colour of each highlight class in a code block of a chat answer, which sits on the
/// palette's `background`. The editor's hues are kept; comments take the palette's secondary
/// text colour, which is held to 4.5:1 on that background with the rest.
Map<String, Color> chatSyntaxColors(AuraPalette palette, Brightness brightness) {
  final syntax = EditorSyntaxColors.of(brightness);
  return {
    'keyword': syntax.keyword,
    'literal': syntax.keyword,
    'built_in': syntax.functionName,
    'selector-tag': syntax.keyword,
    'string': syntax.string,
    'regexp': syntax.string,
    'addition': syntax.string,
    'comment': palette.textSecondary,
    'quote': palette.textSecondary,
    'doctag': palette.textSecondary,
    'number': syntax.number,
    'symbol': syntax.number,
    'bullet': syntax.number,
    'attr': syntax.number,
    'attribute': syntax.number,
    'title': syntax.functionName,
    'section': syntax.functionName,
    'name': syntax.functionName,
    'type': syntax.className,
    'class': syntax.className,
    'meta': syntax.className,
    'deletion': syntax.keyword,
  };
}
