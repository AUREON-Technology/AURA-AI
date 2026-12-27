/// An answer's markdown, cut into the parts the chat draws differently: prose, fenced code blocks
/// and tables.
///
/// Fences follow CommonMark: a fence opens on a line that starts (after up to three spaces) with
/// three or more backticks or tildes, and closes on a line of the same character at least as long.
/// So a block fenced with four backticks can hold a three-backtick block inside it, which a model
/// writes when it shows markdown that holds code. A fence that never closes runs to the end.
library;

import 'package:aura_client/core/markdown/math_spans.dart';

sealed class AnswerSegment {
  const AnswerSegment();
}

/// Markdown text with no fenced code block and no table in it.
class ProseSegment extends AnswerSegment {
  const ProseSegment(this.text);
  final String text;
}

/// One fenced code block: its language (the fence's info string, may be empty) and its code.
class CodeSegment extends AnswerSegment {
  const CodeSegment(this.language, this.code);
  final String language;
  final String code;
}

/// One table (GFM): its header cells and its rows, each cell still in inline markdown.
class TableSegment extends AnswerSegment {
  const TableSegment(this.header, this.rows, this.source);
  final List<String> header;
  final List<List<String>> rows;

  /// The table's own markdown, to draw it as a table where there is room.
  final String source;

  int get columns => header.length;
}

final _open = RegExp(r'^ {0,3}(`{3,}|~{3,})(.*)$');
final _delimiter = RegExp(r'^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$');

/// Cuts [markdown] into segments, in order. Empty prose is dropped.
List<AnswerSegment> splitAnswer(String markdown) {
  final lines = markdown.split('\n');
  final out = <AnswerSegment>[];
  final prose = <String>[];

  void flushProse() {
    final text = prose.join('\n');
    prose.clear();
    if (text.trim().isEmpty) return;
    out.addAll(_splitTables(text));
  }

  var i = 0;
  while (i < lines.length) {
    final open = _open.firstMatch(lines[i]);
    // A backtick fence's info string cannot hold a backtick (CommonMark).
    if (open != null && !(open.group(1)!.startsWith('`') && open.group(2)!.contains('`'))) {
      final fence = open.group(1)!;
      final char = fence[0];
      final close = RegExp('^ {0,3}${RegExp.escape(char)}{${fence.length},}\\s*\$');
      final code = <String>[];
      var j = i + 1;
      while (j < lines.length && !close.hasMatch(lines[j])) {
        code.add(lines[j]);
        j++;
      }
      flushProse();
      out.add(CodeSegment(open.group(2)!.trim(), code.join('\n').trimRight()));
      i = j + 1; // past the closing fence, or past the end when it never closed
      continue;
    }
    prose.add(lines[i]);
    i++;
  }
  flushProse();
  return out;
}

/// The cells of one table line: outer pipes dropped, `\|` kept as a pipe inside a cell.
List<String> tableCells(String line) {
  var t = line.trim();
  if (t.startsWith('|')) t = t.substring(1);
  if (t.endsWith('|') && !t.endsWith(r'\|')) t = t.substring(0, t.length - 1);
  final cells = <String>[];
  final cell = StringBuffer();
  for (var k = 0; k < t.length; k++) {
    if (t[k] == r'\' && k + 1 < t.length && t[k + 1] == '|') {
      cell.write('|');
      k++;
    } else if (t[k] == '|') {
      cells.add(cell.toString().trim());
      cell.clear();
    } else {
      cell.write(t[k]);
    }
  }
  cells.add(cell.toString().trim());
  return cells;
}

/// A table's line with the bars of its formulas (`\(|x|\)`) escaped, so that they do not end a cell.
String _tableLine(String line) => mapMaths(
      line,
      math: (span) => line
          .substring(span.start, span.end)
          .replaceAll(r'\|', r'\Vert ')
          .replaceAll('|', r'\|'),
    );

List<AnswerSegment> _splitTables(String text) {
  final lines = text.split('\n');
  final out = <AnswerSegment>[];
  final prose = <String>[];

  void flush() {
    final t = prose.join('\n');
    prose.clear();
    if (t.trim().isNotEmpty) out.add(ProseSegment(t));
  }

  var i = 0;
  while (i < lines.length) {
    final isHeader = lines[i].contains('|') &&
        i + 1 < lines.length &&
        _delimiter.hasMatch(lines[i + 1]) &&
        lines[i + 1].contains('-');
    if (isHeader) {
      final header = tableCells(_tableLine(lines[i]));
      if (header.length == tableCells(lines[i + 1]).length) {
        final rows = <List<String>>[];
        var j = i + 2;
        while (j < lines.length && lines[j].trim().isNotEmpty && lines[j].contains('|')) {
          final cells = tableCells(_tableLine(lines[j]));
          // GFM: a short row is padded, a long one cut to the header's width.
          rows.add([
            for (var c = 0; c < header.length; c++) c < cells.length ? cells[c] : '',
          ]);
          j++;
        }
        flush();
        out.add(TableSegment(header, rows, lines.sublist(i, j).map(_tableLine).join('\n')));
        i = j;
        continue;
      }
    }
    prose.add(lines[i]);
    i++;
  }
  flush();
  return out;
}
