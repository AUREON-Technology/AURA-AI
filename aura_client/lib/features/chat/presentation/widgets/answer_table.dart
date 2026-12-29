import 'package:flutter/material.dart';
import 'package:flutter_markdown/flutter_markdown.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/markdown/answer_segments.dart';
import 'package:aura_client/core/markdown/math_markdown.dart';
import 'package:aura_client/core/markdown/math_spans.dart';

/// A table in an answer. Where there is room it is the usual markdown table. On a narrow screen a
/// table of three or more columns squeezed its columns until words broke into pieces on every line,
/// so there each row becomes its own block: the first cell as the block's title (a leading number
/// column joins the title, "1 · Goal definition") and the other cells as labelled lines under it.
/// A table whose cells hold line breaks or code blocks is drawn here at any width: a markdown table's
/// cell is a single line.
class AnswerTable extends StatelessWidget {
  const AnswerTable({
    super.key,
    required this.table,
    required this.styleSheet,
    required this.imageBuilder,
    required this.codeBuilder,
    this.onTapLink,
  });

  final TableSegment table;
  final MarkdownStyleSheet styleSheet;
  final MarkdownTapLinkCallback? onTapLink;

  /// The chat's gated image builder: a table's cells load no remote image either.
  final MarkdownSizedImageBuilder imageBuilder;

  /// Draws a code block found in a cell, as the chat draws any other.
  final Widget Function(String language, String code) codeBuilder;

  /// Below this width a table of [stackFrom] or more columns is drawn as stacked rows.
  static const narrowWidth = 600.0;
  static const stackFrom = 3;

  static final _number = RegExp(r'^\s*\d+[.)]?\s*$');

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final lines = table.header.any(cellHasLines) || table.rows.any((r) => r.any(cellHasLines));
        if (constraints.maxWidth < narrowWidth && (table.columns >= stackFrom || lines)) return _stacked(context);
        if (lines) return _grid(context);
        return MathMarkdownBody(data: table.source, styleSheet: styleSheet, onTapLink: onTapLink, sizedImageBuilder: imageBuilder);
      },
    );
  }

  /// One cell: its text with its line breaks, and its code blocks.
  Widget _cell(String cell, MarkdownStyleSheet style) {
    Widget part(AnswerSegment segment) => switch (segment) {
          CodeSegment(:final language, :final code) =>
            Padding(padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs), child: codeBuilder(language, code)),
          ProseSegment(:final text) =>
            MathMarkdownBody(data: text, styleSheet: style, onTapLink: onTapLink, sizedImageBuilder: imageBuilder),
          TableSegment() => const SizedBox.shrink(), // a cell holds none
        };
    final parts = cellSegments(cell);
    if (parts.length == 1) return part(parts.single);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
      for (final p in parts) part(p),
    ]);
  }

  /// The table drawn cell by cell, for the ones markdown's own table can't show.
  Widget _grid(BuildContext context) {
    final palette = AuraPalette.of(context);
    final body = styleSheet.p ?? const TextStyle(fontSize: 15);
    final header = styleSheet.copyWith(p: body.copyWith(fontWeight: FontWeight.w600));
    TableRow row(List<String> cells, MarkdownStyleSheet style) => TableRow(children: [
          for (final cell in cells) Padding(padding: const EdgeInsets.all(AuraSpacing.sm), child: _cell(cell, style)),
        ]);
    return Table(
      key: const Key('answer-table-grid'),
      border: TableBorder.all(color: palette.border),
      children: [row(table.header, header), for (final r in table.rows) row(r, styleSheet)],
    );
  }

  Widget _stacked(BuildContext context) {
    final palette = AuraPalette.of(context);
    // A first column of plain numbers ("#", "Step") is the row's number, not a line of its own.
    final numbered = table.columns > 2 &&
        table.rows.isNotEmpty &&
        table.rows.every((r) => r.first.isEmpty || _number.hasMatch(r.first));
    final titleCols = numbered ? 2 : 1;
    final body = styleSheet.p ?? const TextStyle(fontSize: 15);
    final label = body.copyWith(fontSize: 13, color: palette.textSecondary);
    final value = styleSheet.copyWith(p: body.copyWith(fontSize: 14));

    return Column(
      key: const Key('answer-table-stacked'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final row in table.rows)
          Container(
            padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
            decoration: BoxDecoration(border: Border(top: BorderSide(color: palette.border))),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                _cell(
                  row.take(titleCols).where((c) => c.isNotEmpty).join(' · '),
                  styleSheet.copyWith(p: body.copyWith(fontWeight: FontWeight.w600)),
                ),
                for (var c = titleCols; c < table.columns; c++)
                  if (cellSegments(row[c]).any((s) => s is CodeSegment))
                    // Code needs the whole width: beside its label it would be a strip.
                    Padding(
                      padding: const EdgeInsets.only(top: 4),
                      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                        Text(_plain(table.header[c]), style: label),
                        _cell(row[c], value),
                      ]),
                    )
                  else if (row[c].isNotEmpty)
                    Padding(
                      padding: const EdgeInsets.only(top: 4),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          SizedBox(
                            width: 104,
                            child: mathSpans(table.header[c]).isEmpty
                                ? Text(_plain(table.header[c]), style: label)
                                : MathMarkdownBody(data: table.header[c], styleSheet: styleSheet.copyWith(p: label)),
                          ),
                          const SizedBox(width: AuraSpacing.sm),
                          Expanded(
                            child: _cell(row[c], value),
                          ),
                        ],
                      ),
                    ),
              ],
            ),
          ),
      ],
    );
  }

  /// A header cell without its inline markdown marks, for a plain label.
  static String _plain(String cell) => cell.replaceAll(RegExp(r'[*_`]'), '').trim();
}
