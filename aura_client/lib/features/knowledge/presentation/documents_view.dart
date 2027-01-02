import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/files/file_words.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../domain/knowledge_document.dart';
import 'knowledge_view_model.dart';
import 'passage_search_sheet.dart';

/// The documents the person gave AURA, which it reads when it answers: Library's second half.
/// [onAdd] opens the sheet that adds one.
class DocumentsView extends ConsumerWidget {
  const DocumentsView({super.key, required this.onAdd});

  final VoidCallback onAdd;

  /// Hidden at once and deleted when the Undo window closes (F-34).
  void _delete(BuildContext context, WidgetRef ref, KnowledgeDocument doc) {
    final knowledge = ref.read(knowledgeViewModelProvider.notifier);
    deleteWithUndo(
      context,
      ref,
      key: documentUndoKey(doc.id),
      message: context.l10n.knowledgeDocumentDeleted,
      commit: () => knowledge.remove(doc.id),
    );
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final state = ref.watch(knowledgeViewModelProvider);
    final knowledge = ref.read(knowledgeViewModelProvider.notifier);
    // One waiting out its Undo is already gone from the list.
    final leaving = ref.watch(undoableDeletesProvider);
    final documents = [for (final d in state.documents) if (!leaving.contains(documentUndoKey(d.id))) d];
    final message = state.ingestMessage;
    return RefreshIndicator(
      onRefresh: knowledge.refresh,
      child: ListView(
        key: const ValueKey('library-documents'),
        padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
        children: [
          if (message != null) ...[
            Semantics(
              liveRegion: true,
              child: Text(
                message,
                key: const ValueKey('library-document-message'),
                style: TextStyle(color: state.ingestError ? palette.danger : palette.success),
              ),
            ),
            const SizedBox(height: AuraSpacing.md),
          ],
          if (state.loading && documents.isEmpty)
            const AuraSkeletonCard()
          else if (state.error != null)
            AuraFailureView(
              failure: state.error!,
              // Never the gateway's own text: a failed load must not print what a server said.
              showDetail: false,
              onRetry: () => unawaited(knowledge.refresh()),
            )
          else if (documents.isEmpty)
            AuraEmptyState(
              icon: Icons.folder_open_outlined,
              title: l10n.knowledgeEmptyTitle,
              message: l10n.libraryDocumentsEmpty,
              actionLabel: l10n.knowledgeAddDocument,
              onAction: onAdd,
            )
          else ...[
            Text(l10n.libraryDocumentsLead, style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: AuraSpacing.md),
            AuraCard(
              padding: EdgeInsets.zero,
              child: Column(
                children: [
                  for (final (index, doc) in documents.indexed) ...[
                    if (index > 0) Divider(height: 1, color: palette.border),
                    _DocumentRow(
                      doc: doc,
                      cag: state.cag,
                      onPin: () => unawaited(knowledge.toggleCagPin(doc)),
                      onDelete: () => _delete(context, ref, doc),
                    ),
                  ],
                ],
              ),
            ),
            const SizedBox(height: AuraSpacing.md),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: AuraButton(
                key: const ValueKey('library-passage-search'),
                label: l10n.libraryFindPassage,
                icon: Icons.manage_search,
                variant: AuraButtonVariant.ghost,
                onPressed: () => unawaited(showPassageSearchSheet(context)),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _DocumentRow extends StatelessWidget {
  const _DocumentRow({required this.doc, required this.cag, required this.onPin, required this.onDelete});

  final KnowledgeDocument doc;

  /// What the server puts in front of AURA in every chat; null until it is known.
  final CagPreview? cag;
  final VoidCallback onPin;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final style = Theme.of(context).textTheme;
    final added = doc.createdAt == null
        ? null
        : DateFormat.yMMMd(Localizations.localeOf(context).toLanguageTag()).format(doc.createdAt!.toLocal());
    final cag = this.cag;
    // Pinned, but the server left it out: the documents before it fill the room there is.
    final left = cag != null && cag.enabled && !cag.documents.any((d) => d['document_id'] == doc.id);
    final line = [
      if (doc.isQuarantined) l10n.libraryDocumentHeldBack,
      // A server with this off reads none of them in every chat.
      if (doc.cagPinned && (cag?.enabled ?? true)) left ? l10n.libraryDocumentTooLong : l10n.libraryDocumentAlwaysRead,
      if (doc.file.isKnown) fileTypeLine(l10n, doc.file),
      ?added,
    ].join(' · ');
    final read = doc.file.isKnown ? fileReadState(l10n, doc.readStatus, doc.file, state: doc.readState) : null;
    return Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.lg, AuraSpacing.sm, AuraSpacing.xs, AuraSpacing.sm),
      child: Row(
        key: ValueKey('library-document-${doc.id}'),
        children: [
          Icon(
            doc.isQuarantined
                ? Icons.shield_outlined
                : (doc.cagPinned ? Icons.push_pin : fileIcon(doc.file)),
            color: doc.isQuarantined
                ? palette.warning
                : (doc.cagPinned ? palette.brandOnSurfaceText : palette.textSecondary),
          ),
          const SizedBox(width: AuraSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(doc.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: style.titleSmall),
                if (line.isNotEmpty) Text(line, style: style.bodySmall),
                if (read != null)
                  Text(
                    read.text,
                    key: ValueKey('library-document-read-${doc.id}'),
                    style: style.bodySmall?.copyWith(color: fileToneColor(palette, read.tone)),
                  ),
              ],
            ),
          ),
          // Nothing to pin or delete until it is a document.
          if (!doc.isPending) PopupMenuButton<String>(
            key: ValueKey('library-document-menu-${doc.id}'),
            tooltip: l10n.myFilesRowActions(doc.title),
            icon: const Icon(Icons.more_vert),
            onSelected: (choice) => choice == 'pin' ? onPin() : onDelete(),
            itemBuilder: (_) => [
              if (doc.cagPinned || (cag?.enabled ?? true))
                PopupMenuItem(
                  value: 'pin',
                  child: Text(doc.cagPinned ? l10n.libraryDocumentUnpin : l10n.libraryDocumentPin),
                ),
              PopupMenuItem(value: 'delete', child: Text(l10n.commonDelete)),
            ],
          ),
        ],
      ),
    );
  }
}
