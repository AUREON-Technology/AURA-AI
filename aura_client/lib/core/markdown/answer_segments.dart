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

/// The cells of one table line: outer pipes dropped, `\|` kept as a pipe inside a cell. A pipe inside a
/// code span (or a fence written on one line) belongs to the code: GFM ends the cell there, which threw
/// away the rest of commands and conditions a model had written without escaping them.
/// [codeKeepsPipes] off reads the line as GFM does.
List<String> tableCells(String line, {bool codeKeepsPipes = true}) {
  var t = line.trim();
  if (t.startsWith('|')) t = t.substring(1);
  if (t.endsWith('|') && !t.endsWith(r'\|')) t = t.substring(0, t.length - 1);
  final cells = <String>[];
  final cell = StringBuffer();
  for (var k = 0; k < t.length; k++) {
    if (t[k] == r'\' && k + 1 < t.length && t[k + 1] == '|') {
      cell.write('|');
      k++;
    } else if (codeKeepsPipes && t[k] == '`') {
      final end = _codeEnd(t, k);
      cell.write(t.substring(k, end).replaceAll(r'\|', '|'));
      k = end - 1;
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

/// Where the code span that opens at [start] ends (past its closing backticks), or, when it never
/// closes, past its opening ones.
int _codeEnd(String t, int start) {
  int runEnd(int from) {
    var e = from;
    while (e < t.length && t[e] == '`') {
      e++;
    }
    return e;
  }

  final opened = runEnd(start);
  final length = opened - start;
  for (var k = t.indexOf('`', opened); k >= 0; k = t.indexOf('`', k)) {
    final e = runEnd(k);
    if (e - k == length) return e;
    k = e;
    if (k >= t.length) break;
  }
  return opened;
}

/// A row's cells. A backtick alone in two cells would read as one code span over both: where that leaves
/// too few cells and the plain reading gives exactly [columns], the plain reading is right.
List<String> _rowCells(String line, int columns) {
  final cells = tableCells(line);
  if (cells.length >= columns) return cells;
  final plain = tableCells(line, codeKeepsPipes: false);
  return plain.length == columns ? plain : cells;
}

/// [cells] as one line of markdown again, with every pipe inside a cell escaped.
String _asLine(List<String> cells) => '| ${cells.map((c) => c.replaceAll('|', r'\|')).join(' | ')} |';

final _break = RegExp(r'<br\s*/?>', caseSensitive: false);
final _cellFence = RegExp(r'(`{3,}|~{3,})(.*?)\1');
// A `\n` a model wrote for a new line. Not the start of a word: `\nabla`, `C:\new`.
final _newline = RegExp(r'(?<!\\)\\n(?=[\s\d\-*`]|$)');
final _codeNewline = RegExp(r'(?<!\\)\\n');
final _codeSpan = RegExp(r'(`+)(?!`).*?(?<!`)\1(?!`)');
final _info = RegExp(r'^\s*([\w+#.-]*)\s*(?:\\n|<br\s*/?>)', caseSensitive: false);

/// A table cell as what it stands for. A cell is one line of markdown, so a model writes a line break as
/// `<br>` or `\n` and a code block as a fence on that line; none of them means anything to the renderer,
/// which showed the marks themselves.
List<AnswerSegment> cellSegments(String cell) {
  final out = <AnswerSegment>[];
  void prose(String text) {
    final broken = StringBuffer();
    var at = 0;
    String lines(String s) => s.replaceAll(_break, '  \n').replaceAll(_newline, '  \n');
    for (final code in _codeSpan.allMatches(text)) {
      broken
        ..write(lines(text.substring(at, code.start)))
        ..write(code.group(0));
      at = code.end;
    }
    broken.write(lines(text.substring(at)));
    final t = broken.toString().trim();
    if (t.isNotEmpty) out.add(ProseSegment(t));
  }

  var at = 0;
  for (final fence in _cellFence.allMatches(cell)) {
    prose(cell.substring(at, fence.start));
    at = fence.end;
    var code = fence.group(2)!;
    final info = _info.firstMatch(code);
    // Only a fence whose first line ends in a written `\n` uses them for its lines; in any other, `\n` is
    // part of the code.
    final written = info != null && info.group(0)!.endsWith(r'\n');
    if (info != null) code = code.substring(info.end);
    code = code.replaceAll(_break, '\n');
    if (written) code = code.replaceAll(_codeNewline, '\n');
    if (code.trim().isNotEmpty) out.add(CodeSegment(info?.group(1) ?? '', code.trim()));
  }
  prose(cell.substring(at));
  return out;
}

/// Whether [cell] holds a line break or a code block, which the one-line markdown table can't draw.
bool cellHasLines(String cell) =>
    cellSegments(cell).any((s) => s is CodeSegment || (s is ProseSegment && s.text.contains('\n')));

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
          final cells = _rowCells(_tableLine(lines[j]), header.length);
          // GFM: a short row is padded, a long one cut to the header's width.
          rows.add([
            for (var c = 0; c < header.length; c++) c < cells.length ? cells[c] : '',
          ]);
          j++;
        }
        flush();
        out.add(TableSegment(header, rows, [_asLine(header), lines[i + 1], ...rows.map(_asLine)].join('\n')));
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
