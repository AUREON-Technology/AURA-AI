import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/knowledge/knowledge_center.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/files/file_words.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'knowledge_view_model.dart';

/// What a server from before ADR-095 accepts, by extension: PDF, Markdown, plain text and HTML.
/// A newer one takes every type and goes by the content ([knowledgeUploadRulesProvider]).
const List<String> kKnowledgeUploadExtensions = ['pdf', 'md', 'markdown', 'txt', 'text', 'html', 'htm'];

/// What this server takes: every type, and how big. Asked once for each visit to the sheet.
final knowledgeUploadRulesProvider = FutureProvider.autoDispose<({bool anyType, int maxBytes})>(
  (ref) => ref.read(knowledgeCenterProvider).uploadRules(),
  retry: (_, _) => null,
);

/// Opens the file picker for the library: any files where [anyType], else the four kinds an older
/// server takes, one at a time. A provider so tests can stand in for it.
final knowledgeFilePickerProvider = Provider<Future<List<PlatformFile>> Function({required bool anyType})>(
  (ref) => ({required anyType}) async {
    final picked = anyType
        ? await FilePicker.platform.pickFiles(allowMultiple: true, withData: true)
        : await FilePicker.platform.pickFiles(
            type: FileType.custom, allowedExtensions: kKnowledgeUploadExtensions, withData: true);
    return picked?.files ?? const <PlatformFile>[];
  },
);

/// Adds documents to the person's library: files, or text they paste. True once the server holds
/// at least one.
Future<bool> showAddDocumentSheet(BuildContext context) async =>
    await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      constraints: const BoxConstraints(maxWidth: 560),
      builder: (_) => const AddDocumentSheet(),
    ) ??
    false;

class AddDocumentSheet extends ConsumerStatefulWidget {
  const AddDocumentSheet({super.key});

  @override
  ConsumerState<AddDocumentSheet> createState() => _AddDocumentSheetState();
}

class _AddDocumentSheetState extends ConsumerState<AddDocumentSheet> {
  final _title = TextEditingController();
  final _content = TextEditingController();

  /// The person chose to paste text, so its two fields show.
  bool _pasting = false;
  bool _busy = false;
  String? _problem;

  /// The files picked together, while and after they are sent. Empty for a single file, whose
  /// outcome is the sheet closing or [_problem].
  final List<_Upload> _uploads = [];

  @override
  void dispose() {
    _title.dispose();
    _content.dispose();
    super.dispose();
  }

  /// Sends what [send] carries. What was typed stays until the server has it: it used to be cleared
  /// first, so a save that failed lost the text.
  Future<void> _run(Future<bool> Function(KnowledgeViewModel knowledge) send) async {
    setState(() {
      _busy = true;
      _problem = null;
    });
    final stored = await send(ref.read(knowledgeViewModelProvider.notifier));
    if (!mounted) return;
    if (stored) {
      Navigator.of(context).pop(true);
      return;
    }
    setState(() {
      _busy = false;
      _problem = ref.read(knowledgeViewModelProvider).ingestMessage;
    });
    // Said here; the list behind the sheet need not say it again.
    ref.read(knowledgeViewModelProvider.notifier).clearIngestMessage();
  }

  /// Scanned pages go through server-side OCR when the deployment has an engine configured (Phase F1).
  Future<void> _pickFile() async {
    final anyType = ref.read(knowledgeUploadRulesProvider).value?.anyType ?? false;
    final files = await ref.read(knowledgeFilePickerProvider)(anyType: anyType);
    final file = files.firstOrNull;
    if (file == null || !mounted) return;
    if (files.length > 1) return _sendAll(files);
    final bytes = file.bytes;
    if (bytes == null) {
      setState(() => _problem = context.l10n.knowledgeFileReadFailed);
      return;
    }
    await _run((knowledge) => knowledge.uploadPdf(title: file.name, bytes: bytes, filename: file.name));
  }

  /// Sends several files one after another and says what became of each. One that fails does not
  /// stop the others.
  Future<void> _sendAll(List<PlatformFile> files) async {
    setState(() {
      _busy = true;
      _problem = null;
      _uploads
        ..clear()
        ..addAll([for (final file in files) _Upload(file)]);
    });
    final knowledge = ref.read(knowledgeViewModelProvider.notifier);
    for (final upload in _uploads) {
      setState(() => upload.sending = true);
      final bytes = upload.file.bytes;
      final sent = bytes != null &&
          await knowledge.uploadPdf(title: upload.file.name, bytes: bytes, filename: upload.file.name);
      if (!mounted) return;
      setState(() {
        upload
          ..sending = false
          ..sent = sent
          ..problem = sent
              ? null
              : bytes == null
                  ? context.l10n.knowledgeFileReadFailed
                  : ref.read(knowledgeViewModelProvider).ingestMessage ?? context.l10n.knowledgeAddFailed;
      });
      knowledge.clearIngestMessage();
    }
    setState(() => _busy = false);
  }

  Future<void> _saveText() async {
    final title = _title.text.trim(), content = _content.text.trim();
    if (title.isEmpty || content.isEmpty) {
      setState(() => _problem = context.l10n.knowledgeTitleContentRequired);
      return;
    }
    await _run((knowledge) => knowledge.ingest(title: title, content: content));
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final rules = ref.watch(knowledgeUploadRulesProvider).value;
    final anyType = rules?.anyType ?? false;
    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.85),
        child: ListView(
          key: const ValueKey('add-document-sheet'),
          shrinkWrap: true,
          padding: EdgeInsets.fromLTRB(
              AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg + MediaQuery.viewInsetsOf(context).bottom),
          children: [
            Text(l10n.knowledgeAddDocument, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AuraSpacing.xs),
            Text(
              anyType ? l10n.libraryAddIntroAny((rules!.maxBytes / (1024 * 1024)).round()) : l10n.libraryAddIntro,
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: AuraSpacing.lg),
            if (_uploads.isNotEmpty) ...[
              for (final upload in _uploads) _UploadRow(upload: upload),
              const SizedBox(height: AuraSpacing.md),
              AuraButton(
                key: const ValueKey('add-document-done'),
                label: l10n.libraryUploadsDone,
                expand: true,
                loading: _busy,
                onPressed: _busy ? null : () => Navigator.of(context).pop(_uploads.any((u) => u.sent)),
              ),
            ] else if (_pasting) ...[
              AuraTextField(
                key: const ValueKey('add-document-title'),
                controller: _title,
                label: l10n.knowledgeTitleLabel,
                enabled: !_busy,
                autofocus: true,
                textInputAction: TextInputAction.next,
              ),
              const SizedBox(height: AuraSpacing.md),
              AuraTextField(
                key: const ValueKey('add-document-content'),
                controller: _content,
                label: l10n.libraryPasteLabel,
                enabled: !_busy,
                maxLines: 6,
              ),
              const SizedBox(height: AuraSpacing.lg),
              AuraButton(
                key: const ValueKey('add-document-save'),
                label: l10n.commonSave,
                expand: true,
                loading: _busy,
                onPressed: _busy ? null : _saveText,
              ),
            ] else ...[
              AuraButton(
                key: const ValueKey('add-document-file'),
                label: _busy ? l10n.knowledgeUploading : (anyType ? l10n.libraryAddFiles : l10n.libraryAddFile),
                icon: Icons.upload_file_outlined,
                expand: true,
                loading: _busy,
                onPressed: _busy ? null : _pickFile,
              ),
              const SizedBox(height: AuraSpacing.sm),
              AuraButton(
                key: const ValueKey('add-document-text'),
                label: l10n.libraryPasteText,
                icon: Icons.notes_outlined,
                variant: AuraButtonVariant.secondary,
                expand: true,
                onPressed: _busy
                    ? null
                    : () => setState(() {
                          _pasting = true;
                          _problem = null;
                        }),
              ),
            ],
            if (_problem != null) ...[
              const SizedBox(height: AuraSpacing.md),
              Semantics(
                liveRegion: true,
                child: Text(
                  _problem!,
                  key: const ValueKey('add-document-problem'),
                  style: TextStyle(color: palette.danger),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// One of several files on its way to the library.
class _Upload {
  _Upload(this.file);

  final PlatformFile file;
  bool sending = false;
  bool sent = false;
  String? problem;
}

class _UploadRow extends StatelessWidget {
  const _UploadRow({required this.upload});

  final _Upload upload;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final textTheme = Theme.of(context).textTheme;
    final problem = upload.problem;
    final (text, color) = problem != null
        ? (problem, palette.danger)
        : upload.sent
            ? (l10n.libraryUploadSent, palette.success)
            : (upload.sending ? l10n.knowledgeUploading : l10n.libraryUploadWaiting, palette.textSecondary);
    return Padding(
      key: ValueKey('add-document-upload-${upload.file.name}'),
      padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
      child: Row(
        children: [
          SizedBox(
            width: 24,
            height: 24,
            child: upload.sending
                ? const Padding(padding: EdgeInsets.all(2), child: CircularProgressIndicator(strokeWidth: 2))
                : Icon(
                    problem != null
                        ? Icons.error_outline
                        : (upload.sent ? Icons.check_circle_outline : Icons.schedule),
                    color: color,
                  ),
          ),
          const SizedBox(width: AuraSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(upload.file.name, overflow: TextOverflow.ellipsis, style: textTheme.titleSmall),
                Text([fileSize(l10n, upload.file.size), text].join(' · '),
                    style: textTheme.bodySmall?.copyWith(color: color)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
