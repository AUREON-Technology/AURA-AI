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
class AnswerTable extends StatelessWidget {
  const AnswerTable({
    super.key,
    required this.table,
    required this.styleSheet,
    required this.imageBuilder,
    this.onTapLink,
  });

  final TableSegment table;
  final MarkdownStyleSheet styleSheet;
  final MarkdownTapLinkCallback? onTapLink;

  /// The chat's gated image builder: a table's cells load no remote image either.
  final MarkdownSizedImageBuilder imageBuilder;

  /// Below this width a table of [stackFrom] or more columns is drawn as stacked rows.
  static const narrowWidth = 600.0;
  static const stackFrom = 3;

  static final _number = RegExp(r'^\s*\d+[.)]?\s*$');

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        if (constraints.maxWidth >= narrowWidth || table.columns < stackFrom) {
          return MathMarkdownBody(data: table.source, styleSheet: styleSheet, onTapLink: onTapLink, sizedImageBuilder: imageBuilder);
        }
        return _stacked(context);
      },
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
                MathMarkdownBody(
                  data: row.take(titleCols).where((c) => c.isNotEmpty).join(' · '),
                  styleSheet: styleSheet.copyWith(p: body.copyWith(fontWeight: FontWeight.w600)),
                  onTapLink: onTapLink,
                  sizedImageBuilder: imageBuilder,
                ),
                for (var c = titleCols; c < table.columns; c++)
                  if (row[c].isNotEmpty)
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
                            child: MathMarkdownBody(data: row[c], styleSheet: value, onTapLink: onTapLink, sizedImageBuilder: imageBuilder),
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
