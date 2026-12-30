import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_sources_choice.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/knowledge/presentation/knowledge_center_page.dart'
    show kKnowledgeUploadExtensions;
import 'package:aura_client/features/knowledge/presentation/knowledge_view_model.dart';
import 'package:aura_client/l10n/l10n.dart';

/// What one document upload came to: the message to show, and whether it is a failure.
typedef DocumentUploadOutcome = ({String message, bool error});

/// Adds a document to the person's Knowledge from the chat box, so it can be asked about in the
/// very next message instead of detouring through the Knowledge screen.
///
/// The file goes through the same path as Knowledge's own uploader (`POST
/// /api/v3/knowledge/documents/upload`: PDF, Markdown, text or HTML, with its size limit, idempotency
/// key and error wording), then the Knowledge toggle is switched on, since a document that the
/// next answer ignores would look like a failure.
class AttachDocumentButton extends ConsumerStatefulWidget {
  const AttachDocumentButton({super.key, required this.enabled, this.conversationId, this.pickFiles, this.upload, this.buttonBuilder});

  final bool enabled;

  /// The chat whose answers look in the documents again once one is added. Null changes no chat.
  final String? conversationId;

  /// Draws the button in place of the default icon, given the action that starts an upload
  /// (null while the button is off). The composer's + menu uses it. The spinner still shows
  /// while an upload runs.
  final Widget Function(BuildContext context, VoidCallback? attach)? buttonBuilder;

  /// Seam for tests: returns the picked files. Defaults to the platform file picker.
  final Future<List<PlatformFile>> Function()? pickFiles;

  /// Seam for tests: uploads one file. Defaults to the Knowledge view model.
  final Future<DocumentUploadOutcome> Function(String title, List<int> bytes, String filename)? upload;

  @override
  ConsumerState<AttachDocumentButton> createState() => AttachDocumentButtonState();
}

/// Public so the composer's slash menu can start the same upload ([attach]).
class AttachDocumentButtonState extends ConsumerState<AttachDocumentButton> {
  bool _uploading = false;

  static Future<List<PlatformFile>> _platformPick() async {
    final picked = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: kKnowledgeUploadExtensions,
      allowMultiple: true,
      withData: true,
    );
    return picked?.files ?? const <PlatformFile>[];
  }

  Future<DocumentUploadOutcome> _defaultUpload(String title, List<int> bytes, String filename) async {
    final model = ref.read(knowledgeViewModelProvider.notifier);
    model.clearIngestMessage();
    await model.uploadPdf(title: title, bytes: bytes, filename: filename);
    final state = ref.read(knowledgeViewModelProvider);
    model.clearIngestMessage();
    return (message: state.ingestMessage ?? '', error: state.ingestError);
  }

  /// Picks documents and uploads them. Does nothing while an upload runs or the button is off.
  Future<void> attach() async {
    if (_uploading || !widget.enabled) return;
    final files = await (widget.pickFiles ?? _platformPick)();
    if (files.isEmpty || !mounted) return;
    final l10n = context.l10n;
    setState(() => _uploading = true);

    var anySaved = false;
    for (final file in files) {
      final bytes = file.bytes;
      DocumentUploadOutcome outcome;
      if (bytes == null) {
        outcome = (message: l10n.knowledgeFileReadFailed, error: true);
      } else {
        outcome = await (widget.upload ?? _defaultUpload)(file.name, bytes, file.name);
      }
      if (!outcome.error) anySaved = true;
      if (!mounted) return;
      AuraSnackbar.show(
        context,
        message: outcome.message.isEmpty ? file.name : l10n.chatDocumentResult(file.name, outcome.message),
        kind: outcome.error ? AuraSnackbarKind.error : AuraSnackbarKind.success,
      );
    }

    // A document the next answer would not look in is a document that seems to have been lost.
    final id = widget.conversationId;
    if (anySaved && id != null) await ref.read(chatSourcesChoiceProvider(id).notifier).set(documents: true);
    if (mounted) setState(() => _uploading = false);
  }

  @override
  Widget build(BuildContext context) {
    if (_uploading) {
      return Semantics(
        label: context.l10n.chatDocumentUploading,
        child: const Padding(
          padding: EdgeInsets.all(AuraSpacing.md),
          child: SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2)),
        ),
      );
    }
    final builder = widget.buttonBuilder;
    if (builder != null) return builder(context, widget.enabled ? attach : null);
    return IconButton(
      tooltip: context.l10n.chatAttachDocument,
      icon: const Icon(Icons.note_add_outlined),
      onPressed: widget.enabled ? attach : null,
    );
  }
}
