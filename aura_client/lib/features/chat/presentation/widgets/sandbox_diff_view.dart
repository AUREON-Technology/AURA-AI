import 'package:aura_client/core/locale/text_direction.dart';
import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Renders a real unified diff (`+`/`-`/context lines) with the usual green/red/neutral
/// coloring. Used for the sandbox `git_diff` tool's output and for a pending commit
/// confirmation's `diffPreview` (attached server-side only when a sandbox session was active --
/// see `PendingToolCall.diffPreview`). Falls back to [SandboxDiffView.fromBeforeAfter] when only
/// old/new text is available (e.g. `edit_file`'s `find`/`replace` arguments), synthesizing a
/// minimal two-hunk diff rather than a real line-by-line one.
class SandboxDiffView extends StatelessWidget {
  const SandboxDiffView({
    super.key,
    required this.diffText,
    this.maxLines = 300,
    this.lineNumbers = false,
    this.hunkHeaders = true,
  });

  final String diffText;
  final int maxLines;

  /// The file view's look: a line-number gutter, added and removed rows tinted, and the file
  /// header lines (`diff --git`, `index`, `---`, `+++`) left out.
  final bool lineNumbers;

  /// Whether the file view shows its `@@ … @@` lines. A short preview leaves them out: the line
  /// numbers already say where the change is.
  final bool hunkHeaders;

  static final _hunk = RegExp(r'^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@');

  static bool _isFileHeader(String line) =>
      line.startsWith('diff --git') ||
      line.startsWith('index ') ||
      line.startsWith('--- ') ||
      line.startsWith('+++ ') ||
      line == '---' ||
      line == '+++';

  factory SandboxDiffView.fromBeforeAfter({
    Key? key,
    required String before,
    required String after,
    int maxLines = 300,
  }) {
    final synthesized = StringBuffer();
    for (final line in before.split('\n')) {
      synthesized.writeln('-$line');
    }
    for (final line in after.split('\n')) {
      synthesized.writeln('+$line');
    }
    return SandboxDiffView(key: key, diffText: synthesized.toString(), maxLines: maxLines);
  }

  Color _lineColor(String line, AuraPalette palette) {
    if (line.startsWith('+') && !line.startsWith('+++')) return palette.success;
    if (line.startsWith('-') && !line.startsWith('---')) return palette.danger;
    if (line.startsWith('@@')) return palette.brand;
    return palette.textSecondary;
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final lines = diffText.split('\n').where((l) => l.isNotEmpty).toList();
    final truncated = lines.length > maxLines;
    final visible = truncated ? lines.take(maxLines).toList() : lines;
    final more = truncated
        ? Padding(
            padding: const EdgeInsets.only(top: AuraSpacing.xs),
            child: Text(
              context.l10n.chatMoreLines(lines.length - maxLines),
              style: TextStyle(fontSize: 11, color: palette.textSecondary),
            ),
          )
        : null;

    if (lineNumbers && visible.isNotEmpty) return _numbered(context, palette, visible, more);

    return LtrContent(child: Container(
      margin: const EdgeInsets.only(top: AuraSpacing.xs),
      width: double.infinity,
      decoration: BoxDecoration(
        color: palette.background,
        borderRadius: BorderRadius.circular(AuraRadius.sm),
        border: Border.all(color: palette.border),
      ),
      padding: const EdgeInsets.all(AuraSpacing.sm),
      child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: ConstrainedBox(
          constraints: BoxConstraints(minWidth: MediaQuery.sizeOf(context).width),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              if (visible.isEmpty)
                Text(context.l10n.sandboxNoChanges, style: TextStyle(color: palette.textSecondary, fontSize: 12))
              else
                for (final line in visible)
                  Text(
                    line,
                    style: AuraTypography.code(palette, fontSize: 12, color: _lineColor(line, palette)).copyWith(height: 1.4),
                  ),
              ?more,
            ],
          ),
        ),
      ),
    ));
  }

  /// The file view's diff: a gutter of line numbers (the old file's for a removed line, the new
  /// file's otherwise), the `+`/`-` sign in its colour, then the line; an added row is tinted green
  /// and a removed one red, edge to edge. Scrolls sideways as one block, so every row's tint is as
  /// wide as the longest line or the view, whichever is wider.
  Widget _numbered(BuildContext context, AuraPalette palette, List<String> visible, Widget? more) {
    final hasHunks = visible.any((l) => l.startsWith('@@'));
    // A diff made from before and after text has no hunk headers: count both sides from 1.
    int? oldNo = hasHunks ? null : 1;
    int? newNo = hasHunks ? null : 1;
    final rows = <Widget>[];
    TextStyle code(Color color) => AuraTypography.code(palette, fontSize: 12, color: color).copyWith(height: 1.5);
    final numberStyle = code(palette.textDisabled);
    for (final line in visible) {
      if (_isFileHeader(line)) continue;
      final hunk = _hunk.firstMatch(line);
      if (hunk != null) {
        oldNo = int.parse(hunk.group(1)!);
        newNo = int.parse(hunk.group(2)!);
      }
      int? number;
      Color? tint;
      var sign = ' ';
      var body = line;
      var kind = 'context';
      if (hunk != null) {
        kind = 'hunk';
      } else if (line.startsWith(r'\')) {
        kind = 'note';
      } else if (line.startsWith('-')) {
        number = oldNo;
        oldNo = oldNo == null ? null : oldNo + 1;
        tint = palette.danger.withValues(alpha: 0.14);
        sign = '-';
        body = line.substring(1);
        kind = 'removed';
      } else if (line.startsWith('+')) {
        number = newNo;
        newNo = newNo == null ? null : newNo + 1;
        tint = palette.success.withValues(alpha: 0.14);
        sign = '+';
        body = line.substring(1);
        kind = 'added';
      } else {
        number = newNo;
        oldNo = oldNo == null ? null : oldNo + 1;
        newNo = newNo == null ? null : newNo + 1;
        if (line.startsWith(' ')) body = line.substring(1);
      }
      if (kind == 'hunk' && !hunkHeaders) continue;
      final isMeta = kind == 'hunk' || kind == 'note';
      rows.add(Container(
        key: ValueKey('diff-row-${rows.length}-$kind'),
        color: tint,
        padding: const EdgeInsetsDirectional.only(end: AuraSpacing.lg),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(
              width: 44,
              child: Text(number?.toString() ?? '', textAlign: TextAlign.end, style: numberStyle),
            ),
            SizedBox(
              width: 24,
              child: Text(
                sign,
                textAlign: TextAlign.center,
                style: code(sign == '+' ? palette.success : sign == '-' ? palette.danger : palette.textDisabled),
              ),
            ),
            Text(
              body,
              style: code(isMeta ? palette.brandOnSurfaceText : palette.textPrimary),
            ),
          ],
        ),
      ));
    }
    return LtrContent(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          LayoutBuilder(
            builder: (context, constraints) => SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: ConstrainedBox(
                constraints: BoxConstraints(minWidth: constraints.maxWidth),
                child: IntrinsicWidth(
                  child: Column(
                    key: const Key('diff-numbered'),
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: rows,
                  ),
                ),
              ),
            ),
          ),
          if (more != null) Padding(padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg), child: more),
        ],
      ),
    );
  }
}
