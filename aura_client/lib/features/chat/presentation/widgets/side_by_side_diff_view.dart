// UX-12: a unified diff laid out side by side, old on the left and new on the right, with line
// numbers taken from each hunk's `@@ -a,b +c,d @@` header. It reads the same diff text the unified
// view shows; nothing is fetched or worked out beyond pairing its lines.
import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/l10n/l10n.dart';

enum DiffCellKind { context, removed, added, empty }

@immutable
class DiffCell {
  const DiffCell(this.kind, [this.text = '', this.number]);

  static const empty = DiffCell(DiffCellKind.empty);

  final DiffCellKind kind;
  final String text;

  /// The line's number in its file, where the hunk header gave a start.
  final int? number;
}

/// One row: a hunk header ([header] set, cells empty) or a pair of cells.
@immutable
class DiffRow {
  const DiffRow.pair(this.left, this.right) : header = null;
  const DiffRow.header(String this.header)
      : left = DiffCell.empty,
        right = DiffCell.empty;

  final String? header;
  final DiffCell left;
  final DiffCell right;
}

final _hunk = RegExp(r'^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$');

/// Pairs a unified diff's lines into rows. Within a hunk, a run of removed lines and the run of
/// added lines straight after it are set side by side, line for line; the longer run leaves the
/// other side blank. File headers (`diff --git`, `index`, `---`, `+++`) are left out.
List<DiffRow> sideBySideRows(String unified) {
  final rows = <DiffRow>[];
  int? oldLine;
  int? newLine;
  final removed = <DiffCell>[];
  final added = <DiffCell>[];

  void flush() {
    final n = removed.length > added.length ? removed.length : added.length;
    for (var i = 0; i < n; i++) {
      rows.add(DiffRow.pair(
        i < removed.length ? removed[i] : DiffCell.empty,
        i < added.length ? added[i] : DiffCell.empty,
      ));
    }
    removed.clear();
    added.clear();
  }

  for (final line in unified.split('\n')) {
    if (line.startsWith('diff --git') ||
        line.startsWith('index ') ||
        line.startsWith('--- ') ||
        line.startsWith('+++ ') ||
        line == '---' ||
        line == '+++') {
      continue;
    }
    final hunk = _hunk.firstMatch(line);
    if (hunk != null) {
      flush();
      oldLine = int.parse(hunk.group(1)!);
      newLine = int.parse(hunk.group(2)!);
      rows.add(DiffRow.header(line));
      continue;
    }
    if (line.startsWith('\\')) continue; // "\ No newline at end of file"
    if (line.startsWith('-')) {
      // A removed line after added ones starts a new pairing run.
      if (added.isNotEmpty) flush();
      removed.add(DiffCell(DiffCellKind.removed, line.substring(1), oldLine));
      if (oldLine != null) oldLine++;
    } else if (line.startsWith('+')) {
      added.add(DiffCell(DiffCellKind.added, line.substring(1), newLine));
      if (newLine != null) newLine++;
    } else {
      flush();
      if (line.isEmpty && oldLine == null) continue;
      final text = line.startsWith(' ') ? line.substring(1) : line;
      rows.add(DiffRow.pair(DiffCell(DiffCellKind.context, text, oldLine), DiffCell(DiffCellKind.context, text, newLine)));
      if (oldLine != null) oldLine++;
      if (newLine != null) newLine++;
    }
  }
  flush();
  // A trailing newline in the diff text adds one empty context row; drop it.
  while (rows.isNotEmpty &&
      rows.last.header == null &&
      rows.last.left.kind == DiffCellKind.context &&
      rows.last.left.text.isEmpty &&
      rows.last.right.text.isEmpty) {
    rows.removeLast();
  }
  return rows;
}

/// The side-by-side layout. Shown only where there is room for two columns of code; the caller
/// offers the unified view everywhere else.
class SideBySideDiffView extends StatelessWidget {
  const SideBySideDiffView({super.key, required this.diffText, this.maxRows = 400});

  final String diffText;
  final int maxRows;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final rows = sideBySideRows(diffText);
    final truncated = rows.length > maxRows;
    final visible = truncated ? rows.take(maxRows).toList() : rows;
    final code = AuraTypography.code(palette, fontSize: 12).copyWith(height: 1.4);

    Widget cell(DiffCell c) {
      final (Color? background, Color foreground, String mark) = switch (c.kind) {
        DiffCellKind.removed => (palette.danger.withValues(alpha: 0.12), palette.textPrimary, '-'),
        DiffCellKind.added => (palette.success.withValues(alpha: 0.12), palette.textPrimary, '+'),
        DiffCellKind.context => (null, palette.textSecondary, ' '),
        DiffCellKind.empty => (palette.surfaceVariant.withValues(alpha: 0.5), palette.textSecondary, ' '),
      };
      return Container(
        color: background,
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.xs),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(
              width: 40,
              child: Text(
                c.kind == DiffCellKind.empty ? '' : (c.number?.toString() ?? ''),
                textAlign: TextAlign.end,
                style: code.copyWith(color: palette.textSecondary),
              ),
            ),
            const SizedBox(width: AuraSpacing.xs),
            SizedBox(width: 12, child: Text(mark, style: code.copyWith(color: foreground))),
            Expanded(
              child: Text(
                c.text,
                softWrap: true,
                // Removed and added lines carry their own meaning; color is not the only cue
                // (the mark column says - or +).
                style: code.copyWith(color: foreground),
              ),
            ),
          ],
        ),
      );
    }

    return LtrContent(
      child: Container(
        key: const Key('side-by-side-diff'),
        margin: const EdgeInsets.only(top: AuraSpacing.xs),
        decoration: BoxDecoration(
          color: palette.background,
          borderRadius: BorderRadius.circular(AuraRadius.sm),
          border: Border.all(color: palette.border),
        ),
        clipBehavior: Clip.hardEdge,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: [
            if (visible.isEmpty)
              Padding(
                padding: const EdgeInsets.all(AuraSpacing.sm),
                child: Text(context.l10n.sandboxNoChanges, style: TextStyle(color: palette.textSecondary, fontSize: 12)),
              ),
            for (final row in visible)
              if (row.header != null)
                Container(
                  color: palette.surfaceVariant,
                  padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: 2),
                  child: Text(row.header!, style: code.copyWith(color: palette.brand)),
                )
              else
                IntrinsicHeight(
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Expanded(child: cell(row.left)),
                      VerticalDivider(width: 1, thickness: 1, color: palette.border),
                      Expanded(child: cell(row.right)),
                    ],
                  ),
                ),
            if (truncated)
              Padding(
                padding: const EdgeInsets.all(AuraSpacing.xs),
                child: Text(
                  context.l10n.chatMoreLines(rows.length - maxRows),
                  style: TextStyle(fontSize: 11, color: palette.textSecondary),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
