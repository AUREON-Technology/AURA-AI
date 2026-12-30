import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'knowledge_view_model.dart';

/// What `POST /api/v3/knowledge/documents/upload` accepts, by extension (backend `UPLOAD_TYPES`
/// and `upload_kind`): PDF, Markdown, plain text and HTML. The server picks the parser from the
/// file name, so the name must be sent as it is. `GET /api/v3/knowledge` lists the same set as
/// `upload_types`.
const List<String> kKnowledgeUploadExtensions = ['pdf', 'md', 'markdown', 'txt', 'text', 'html', 'htm'];

/// Adds one document to the person's library: a file, or text they paste. True once the server
/// holds it.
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
    final picked = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: kKnowledgeUploadExtensions,
      withData: true,
    );
    final file = (picked?.files ?? const <PlatformFile>[]).firstOrNull;
    if (file == null || !mounted) return;
    final bytes = file.bytes;
    if (bytes == null) {
      setState(() => _problem = context.l10n.knowledgeFileReadFailed);
      return;
    }
    await _run((knowledge) => knowledge.uploadPdf(title: file.name, bytes: bytes, filename: file.name));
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
            Text(l10n.libraryAddIntro, style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: AuraSpacing.lg),
            if (_pasting) ...[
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
                label: _busy ? l10n.knowledgeUploading : l10n.libraryAddFile,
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
