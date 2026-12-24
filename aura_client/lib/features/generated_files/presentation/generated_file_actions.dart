// What a made file's buttons do, shared by the chat card, the image view and My files: download,
// open (in the app or the system's own app), report and delete. Every failure becomes one plain
// snackbar; a file the server no longer has is marked gone so its card stops offering it.

import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/markdown/gated_markdown_image.dart';
import 'package:aura_client/core/markdown/gated_markdown_link.dart';
import 'package:aura_client/core/markdown/math_markdown.dart';
import 'package:aura_client/core/platform/open_downloaded_file.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart' show saveDownloadProvider;
import 'package:aura_client/l10n/l10n.dart';

import '../data/generated_file.dart';
import '../data/generated_files_repository.dart';
import 'image_full_view_page.dart';

/// Hands downloaded bytes to the system's own app (the browser's download on the web). A provider
/// so tests can see what would open.
final openDownloadedFileProvider = Provider<Future<bool> Function(String name, Uint8List bytes)>(
  (ref) => (name, bytes) => openDownloadedFile(fileName: name, bytes: bytes),
);

/// Whether this build plays a video inside the app: Android, iOS and the web. The desktop builds
/// have no player backend, so there a video opens in the system player.
bool get playsVideoInline =>
    kIsWeb || defaultTargetPlatform == TargetPlatform.android || defaultTargetPlatform == TargetPlatform.iOS;

void _snack(BuildContext context, String text) {
  if (!context.mounted) return;
  ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(text)));
}

/// Downloads [file]'s bytes, telling the person when it fails. Null on failure.
Future<Uint8List?> fetchGeneratedFile(BuildContext context, WidgetRef ref, GeneratedFile file) async {
  final l10n = context.l10n;
  try {
    return await ref.read(generatedFilesRepositoryProvider).download(file.id);
  } on GeneratedFileGone {
    ref.read(goneGeneratedFilesProvider.notifier).mark(file.id);
    if (context.mounted) _snack(context, l10n.generatedFileGone);
  } catch (_) {
    if (context.mounted) _snack(context, l10n.generatedFileDownloadFailed(file.name));
  }
  return null;
}

/// Saves [file] where the person chooses (a browser download on the web).
Future<void> downloadGeneratedFile(BuildContext context, WidgetRef ref, GeneratedFile file) async {
  final l10n = context.l10n;
  final bytes = await fetchGeneratedFile(context, ref, file);
  if (bytes == null || !context.mounted) return;
  try {
    final saved = await ref.read(saveDownloadProvider)(fileName: file.name, bytes: bytes);
    if (saved && context.mounted) _snack(context, l10n.generatedFileSaved(file.name));
  } catch (_) {
    if (context.mounted) _snack(context, l10n.generatedFileDownloadFailed(file.name));
  }
}

/// Opens [file] the way its kind reads best: an image or chart in the full view, Markdown and CSV
/// in the app's preview sheet, anything else (PDF, Word, Excel, a video on desktop) in the system's
/// own app. [onMakeAnother] is offered in the image view when given.
Future<void> openGeneratedFile(
  BuildContext context,
  WidgetRef ref,
  GeneratedFile file, {
  ValueChanged<GeneratedFile>? onMakeAnother,
}) async {
  if (file.isImageLike) {
    await Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (_) => ImageFullViewPage(file: file, onMakeAnother: onMakeAnother)),
    );
    return;
  }
  final l10n = context.l10n;
  final bytes = await fetchGeneratedFile(context, ref, file);
  if (bytes == null || !context.mounted) return;
  if (file.previewsInApp) {
    await showGeneratedTextPreview(context, file, bytes);
    return;
  }
  try {
    final opened = await ref.read(openDownloadedFileProvider)(file.name, bytes);
    if (!opened && context.mounted) _snack(context, l10n.generatedFileNoApp(file.name));
  } catch (_) {
    if (context.mounted) _snack(context, l10n.generatedFileOpenFailed(file.name));
  }
}

/// Asks for an optional reason and reports [file]. True once the server took the report.
Future<bool> reportGeneratedFile(BuildContext context, WidgetRef ref, GeneratedFile file) async {
  final l10n = context.l10n;
  final reason = await showDialog<String>(
    context: context,
    builder: (context) => _ReportDialog(file: file),
  );
  if (reason == null || !context.mounted) return false;
  try {
    await ref.read(generatedFilesRepositoryProvider).report(file.id, reason: reason);
    if (context.mounted) _snack(context, l10n.generatedFileReportSent);
    return true;
  } on GeneratedFileGone {
    ref.read(goneGeneratedFilesProvider.notifier).mark(file.id);
    if (context.mounted) _snack(context, l10n.generatedFileGone);
  } catch (_) {
    if (context.mounted) _snack(context, l10n.generatedFileReportFailed);
  }
  return false;
}

/// Confirms, then deletes [file]. True once it is gone.
Future<bool> deleteGeneratedFile(BuildContext context, WidgetRef ref, GeneratedFile file) async {
  final l10n = context.l10n;
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (dialogContext) => AuraDialog(
      title: l10n.generatedFileDeleteTitle(file.name),
      cancelLabel: l10n.generatedFileCancel,
      confirmLabel: file.isImageLike ? l10n.generatedImageDelete : l10n.generatedFileDelete,
      confirmDestructive: true,
      onConfirm: () => Navigator.of(dialogContext).pop(true),
      child: Text(l10n.generatedFileDeleteBody),
    ),
  );
  if (confirmed != true || !context.mounted) return false;
  try {
    await ref.read(generatedFilesRepositoryProvider).delete(file.id);
    ref.read(goneGeneratedFilesProvider.notifier).mark(file.id);
    if (context.mounted) _snack(context, l10n.generatedFileDeleted(file.name));
    return true;
  } catch (_) {
    if (context.mounted) _snack(context, l10n.generatedFileDeleteFailed(file.name));
    return false;
  }
}

class _ReportDialog extends StatefulWidget {
  const _ReportDialog({required this.file});

  final GeneratedFile file;

  @override
  State<_ReportDialog> createState() => _ReportDialogState();
}

class _ReportDialogState extends State<_ReportDialog> {
  final _reason = TextEditingController();

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return AuraDialog(
      title: l10n.generatedFileReportTitle(widget.file.name),
      cancelLabel: l10n.generatedFileCancel,
      confirmLabel: l10n.generatedFileReportSend,
      onConfirm: () => Navigator.of(context).pop(_reason.text),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(l10n.generatedFileReportBody),
          const SizedBox(height: AuraSpacing.md),
          TextField(
            key: const ValueKey('generated-file-report-reason'),
            controller: _reason,
            maxLength: 500,
            maxLines: 3,
            minLines: 1,
            decoration: InputDecoration(hintText: l10n.generatedFileReportHint),
          ),
        ],
      ),
    );
  }
}

/// The most CSV rows the preview draws; the rest is in the download.
const kCsvPreviewRows = 200;

/// Markdown rendered, or a CSV as a simple table, in a bottom sheet.
Future<void> showGeneratedTextPreview(BuildContext context, GeneratedFile file, Uint8List bytes) {
  final text = utf8.decode(bytes, allowMalformed: true);
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (sheetContext) {
      final palette = AuraPalette.of(sheetContext);
      final l10n = sheetContext.l10n;
      return SafeArea(
        child: ConstrainedBox(
          constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(sheetContext).height * 0.85),
          child: Column(
            key: const ValueKey('generated-file-preview-sheet'),
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Padding(
                padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.lg, 0, AuraSpacing.sm, AuraSpacing.sm),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        file.name,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: Theme.of(sheetContext).textTheme.titleMedium?.copyWith(color: palette.textPrimary),
                      ),
                    ),
                    IconButton(
                      tooltip: l10n.generatedFileClose,
                      icon: const Icon(Icons.close),
                      onPressed: () => Navigator.of(sheetContext).pop(),
                    ),
                  ],
                ),
              ),
              Flexible(
                child: SingleChildScrollView(
                  padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
                  child: file.isCsv
                      ? CsvPreview(text: text)
                      : MathMarkdownBody(
                          data: text,
                          selectable: true,
                          sizedImageBuilder: gatedMarkdownImage,
                          onTapLink: (linkText, href, _) => openGatedMarkdownLink(sheetContext, linkText, href),
                        ),
                ),
              ),
            ],
          ),
        ),
      );
    },
  );
}

/// Splits CSV text into rows of cells: commas, double-quoted cells with `""` for a quote, and
/// CRLF or LF line ends.
List<List<String>> parseCsv(String text) {
  final rows = <List<String>>[];
  var row = <String>[];
  final cell = StringBuffer();
  var quoted = false;
  var i = 0;
  if (text.startsWith('\uFEFF')) i = 1;
  void endCell() {
    row.add(cell.toString());
    cell.clear();
  }

  void endRow() {
    endCell();
    if (!(row.length == 1 && row.first.isEmpty)) rows.add(row);
    row = <String>[];
  }

  for (; i < text.length; i++) {
    final c = text[i];
    if (quoted) {
      if (c == '"') {
        if (i + 1 < text.length && text[i + 1] == '"') {
          cell.write('"');
          i++;
        } else {
          quoted = false;
        }
      } else {
        cell.write(c);
      }
    } else if (c == '"') {
      quoted = true;
    } else if (c == ',') {
      endCell();
    } else if (c == '\n' || c == '\r') {
      if (c == '\r' && i + 1 < text.length && text[i + 1] == '\n') i++;
      endRow();
    } else {
      cell.write(c);
    }
  }
  if (cell.isNotEmpty || row.isNotEmpty) endRow();
  return rows;
}

/// A CSV as a scrollable table, the first row as its header.
class CsvPreview extends StatelessWidget {
  const CsvPreview({super.key, required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final rows = parseCsv(text);
    if (rows.isEmpty) return Text(l10n.generatedFileCsvEmpty, style: TextStyle(color: palette.textSecondary));
    final width = rows.fold<int>(0, (w, r) => r.length > w ? r.length : w);
    final shown = rows.take(kCsvPreviewRows + 1).toList();
    List<String> padded(List<String> r) => [...r, for (var i = r.length; i < width; i++) ''];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: DataTable(
            key: const ValueKey('generated-file-csv-table'),
            headingTextStyle: TextStyle(fontWeight: FontWeight.w600, color: palette.textPrimary),
            dataTextStyle: TextStyle(color: palette.textPrimary),
            columns: [for (final h in padded(shown.first)) DataColumn(label: Text(h))],
            rows: [
              for (final r in shown.skip(1)) DataRow(cells: [for (final c in padded(r)) DataCell(Text(c))]),
            ],
          ),
        ),
        if (rows.length > kCsvPreviewRows + 1) ...[
          const SizedBox(height: AuraSpacing.sm),
          Text(l10n.generatedFileCsvFirstRows(kCsvPreviewRows), style: TextStyle(color: palette.textSecondary)),
        ],
      ],
    );
  }
}
