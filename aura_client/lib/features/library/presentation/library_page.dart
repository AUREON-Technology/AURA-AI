import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/features/generated_files/presentation/my_files_view.dart';
import 'package:aura_client/features/knowledge/presentation/add_document_sheet.dart';
import 'package:aura_client/features/knowledge/presentation/documents_view.dart';
import 'package:aura_client/features/knowledge/presentation/knowledge_view_model.dart';
import 'package:aura_client/features/search/presentation/search_page.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The two halves of Library, as `?tab=` names them.
enum LibraryTab {
  files,
  documents;

  /// The address that opens Library on this half.
  String get location => '${LibraryPage.path}?tab=$name';

  /// The half [name] stands for; `knowledge` is what Documents was called. Files when none does.
  static LibraryTab named(String? name) => switch (name) {
        'documents' || 'knowledge' => documents,
        _ => files,
      };
}

/// Library (`/library`): the files AURA made for the person, and the documents they gave it.
class LibraryPage extends ConsumerStatefulWidget {
  const LibraryPage({super.key, this.tab = LibraryTab.files});

  static const path = '/library';

  /// The half to open on. A later address that names the other one switches to it.
  final LibraryTab tab;

  @override
  ConsumerState<LibraryPage> createState() => _LibraryPageState();
}

class _LibraryPageState extends ConsumerState<LibraryPage> {
  late LibraryTab _tab = widget.tab;

  @override
  void initState() {
    super.initState();
    // What became of a document added on an earlier visit is no news now.
    Future.microtask(() {
      if (mounted && ref.exists(knowledgeViewModelProvider)) {
        ref.read(knowledgeViewModelProvider.notifier).clearIngestMessage();
      }
    });
  }

  @override
  void didUpdateWidget(LibraryPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.tab != widget.tab) _tab = widget.tab;
  }

  /// What is added is a document, so its half shows, with what became of it.
  Future<void> _add() async {
    final added = await showAddDocumentSheet(context);
    if (added && mounted) setState(() => _tab = LibraryTab.documents);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return Scaffold(
      backgroundColor: AuraPalette.of(context).background,
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        leading: sideMenuLeading(context),
        title: Text(l10n.sideMenuLibrary, style: Theme.of(context).textTheme.headlineMedium),
        actions: [
          IconButton(
            key: const ValueKey('library-search'),
            icon: const Icon(Icons.search),
            tooltip: l10n.sideMenuSearch,
            onPressed: () => unawaited(context.push(SearchPage.path)),
          ),
          IconButton(
            key: const ValueKey('library-add'),
            icon: const Icon(Icons.add),
            tooltip: l10n.knowledgeAddDocument,
            onPressed: _add,
          ),
          const SizedBox(width: AuraSpacing.xs),
        ],
      ),
      body: AuraReadableWidth(
        enabled: true,
        maxWidth: 960,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg, vertical: AuraSpacing.sm),
              child: Wrap(
                spacing: AuraSpacing.sm,
                children: [
                  for (final (tab, label) in [
                    (LibraryTab.files, l10n.libraryTabFiles),
                    (LibraryTab.documents, l10n.libraryTabDocuments),
                  ])
                    ChoiceChip(
                      key: ValueKey('library-tab-${tab.name}'),
                      label: Text(label),
                      selected: tab == _tab,
                      showCheckmark: false,
                      materialTapTargetSize: MaterialTapTargetSize.padded,
                      onSelected: (_) => setState(() => _tab = tab),
                    ),
                ],
              ),
            ),
            Expanded(
              child: switch (_tab) {
                LibraryTab.files => const MyFilesView(),
                LibraryTab.documents => DocumentsView(onAdd: _add),
              },
            ),
          ],
        ),
      ),
    );
  }
}
