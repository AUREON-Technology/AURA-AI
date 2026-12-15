import 'package:flutter/painting.dart';
import 'package:highlight/highlight_core.dart' show Highlight, Mode, Node;
import 'package:highlight/languages/bash.dart' as lang_bash;
import 'package:highlight/languages/cpp.dart' as lang_cpp;
import 'package:highlight/languages/cs.dart' as lang_cs;
import 'package:highlight/languages/css.dart' as lang_css;
import 'package:highlight/languages/dart.dart' as lang_dart;
import 'package:highlight/languages/diff.dart' as lang_diff;
import 'package:highlight/languages/go.dart' as lang_go;
import 'package:highlight/languages/java.dart' as lang_java;
import 'package:highlight/languages/javascript.dart' as lang_javascript;
import 'package:highlight/languages/json.dart' as lang_json;
import 'package:highlight/languages/kotlin.dart' as lang_kotlin;
import 'package:highlight/languages/markdown.dart' as lang_markdown;
import 'package:highlight/languages/powershell.dart' as lang_powershell;
import 'package:highlight/languages/python.dart' as lang_python;
import 'package:highlight/languages/rust.dart' as lang_rust;
import 'package:highlight/languages/sql.dart' as lang_sql;
import 'package:highlight/languages/swift.dart' as lang_swift;
import 'package:highlight/languages/typescript.dart' as lang_typescript;
import 'package:highlight/languages/xml.dart' as lang_xml;
import 'package:highlight/languages/yaml.dart' as lang_yaml;

/// The languages a chat code block is highlighted in, by the name a fence gives them (each
/// language's own aliases, such as `py`, `sh` or `csharp`, are understood too).
///
/// Only a language the fence names is used: there is no guessing, because guessing runs every
/// grammar over the text and a wrong guess paints prose as code.
final Map<String, Mode> _chatLanguages = {
    'bash': lang_bash.bash,
    'cpp': lang_cpp.cpp,
    'cs': lang_cs.cs,
    'css': lang_css.css,
    'dart': lang_dart.dart,
    'diff': lang_diff.diff,
    'go': lang_go.go,
    'java': lang_java.java,
    'javascript': lang_javascript.javascript,
    'json': lang_json.json,
    'kotlin': lang_kotlin.kotlin,
    'markdown': lang_markdown.markdown,
    'powershell': lang_powershell.powershell,
    'python': lang_python.python,
    'rust': lang_rust.rust,
    'sql': lang_sql.sql,
    'swift': lang_swift.swift,
    'typescript': lang_typescript.typescript,
    'xml': lang_xml.xml,
    'yaml': lang_yaml.yaml,
};

final Highlight _chatHighlight = Highlight()..registerLanguages(_chatLanguages);

/// Every name a fence may use: each language's own name and its aliases, lower-cased.
final Set<String> _knownNames = {
  for (final entry in _chatLanguages.entries) ...[
    entry.key,
    for (final alias in entry.value.aliases ?? const <String>[]) alias.toLowerCase(),
  ],
};

/// Longer blocks stay plain: highlighting is a full parse on the UI thread, and a block this
/// large is better read by copying it out.
const int maxHighlightedCodeLength = 20000;

/// Whether a fence's language name is one [highlightCode] knows.
bool isHighlightableLanguage(String language) {
  final name = language.trim().toLowerCase();
  return _knownNames.contains(name);
}

/// [code] as coloured spans, or `null` when it should be shown plain: the language is unknown,
/// the block is too long, or the grammar fails on it. The spans' text is exactly [code].
List<TextSpan>? highlightCode(String code, String language, Map<String, Color> colors) {
  final name = language.trim().toLowerCase();
  if (code.length > maxHighlightedCodeLength || !isHighlightableLanguage(name)) return null;
  final List<Node>? nodes;
  try {
    nodes = _chatHighlight.parse(code, language: name).nodes;
  } catch (_) {
    return null;
  }
  if (nodes == null) return null;
  final spans = <TextSpan>[];
  void walk(List<Node> list, Color? inherited) {
    for (final node in list) {
      final color = colors[node.className] ?? inherited;
      final value = node.value;
      if (value != null) {
        spans.add(TextSpan(text: value, style: color == null ? null : TextStyle(color: color)));
      } else if (node.children != null) {
        walk(node.children!, color);
      }
    }
  }

  walk(nodes, null);
  return spans;
}
