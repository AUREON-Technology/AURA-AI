/// Library (simpler app, step 6): the files AURA made and the documents the person gave it, with one
/// button that adds a document.
library;

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/removed_secrets.dart';
import 'package:aura_client/features/generated_files/data/generated_file.dart';
import 'package:aura_client/features/generated_files/data/generated_files_repository.dart';
import 'package:aura_client/features/generated_files/presentation/my_files_view.dart';
import 'package:aura_client/features/knowledge/domain/knowledge_document.dart';
import 'package:aura_client/features/knowledge/presentation/documents_view.dart';
import 'package:aura_client/features/knowledge/presentation/knowledge_view_model.dart';
import 'package:aura_client/features/library/presentation/library_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final _en = lookupAppLocalizations(const Locale('en'));

class _NoFiles extends Fake implements GeneratedFilesRepository {
  @override
  Future<GeneratedFilesPage> list({String? kind, String? before, int limit = 50}) async =>
      const GeneratedFilesPage(files: []);
}

class _Knowledge extends KnowledgeViewModel {
  _Knowledge(this.start);

  final KnowledgeUiState start;
  final pinned = <String>[];
  final searched = <String>[];

  @override
  KnowledgeUiState build() => start;

  @override
  Future<bool> ingest({required String title, required String content, String? documentId}) async {
    state = state.copyWith(ingestMessage: 'Saved.', documents: [
      ...state.documents,
      KnowledgeDocument(id: 'new', title: title, version: 1, status: 'active'),
    ]);
    return true;
  }

  @override
  Future<void> toggleCagPin(KnowledgeDocument doc) async => pinned.add(doc.id);

  @override
  Future<void> search(String query) async {
    searched.add(query);
    state = state.copyWith(
      search: const KnowledgeSearchResult(results: [
        {'content': 'The rent is due on the first.'},
      ], searchedButEmpty: false),
    );
  }
}

const _cag = CagPreview(enabled: true, tokens: 10, budget: 10, documents: [
  {'document_id': 'd1'},
]);

KnowledgeUiState _documents({CagPreview? cag = _cag}) => KnowledgeUiState(cag: cag, documents: [
      KnowledgeDocument(
          id: 'd1', title: 'Lease', version: 3, status: 'active', cagPinned: true, createdAt: DateTime(2026, 12, 3)),
      const KnowledgeDocument(id: 'd2', title: 'Handbook', version: 1, status: 'active', cagPinned: true),
      const KnowledgeDocument(id: 'd3', title: 'Odd one', version: 1, status: 'quarantined'),
    ]);

void main() {
  late _Knowledge knowledge;

  Future<void> pump(WidgetTester tester, Widget home,
      {KnowledgeUiState start = const KnowledgeUiState(), Locale locale = const Locale('en')}) async {
    tester.view.physicalSize = const Size(400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(ProviderScope(
      retry: (_, _) => null,
      overrides: [
        generatedFilesRepositoryProvider.overrideWithValue(_NoFiles()),
        knowledgeViewModelProvider.overrideWith(() => knowledge = _Knowledge(start)),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: home,
      ),
    ));
    await tester.pumpAndSettle();
  }

  testWidgets('opens on Files; Documents is one tap away; an address picks a half', (tester) async {
    await pump(tester, const LibraryPage());
    expect(find.byType(MyFilesView), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('library-tab-documents')));
    await tester.pumpAndSettle();
    expect(find.byType(DocumentsView), findsOneWidget);
    expect(find.byType(MyFilesView), findsNothing);

    // A later address naming the other half switches to it.
    await pump(tester, const LibraryPage(tab: LibraryTab.documents));
    await pump(tester, const LibraryPage());
    expect(find.byType(MyFilesView), findsOneWidget);
  });

  testWidgets('no documents: the empty page adds one, and says so once', (tester) async {
    await pump(tester, const LibraryPage());
    await tester.tap(find.byKey(const ValueKey('library-add')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('add-document-file')), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('add-document-text')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('add-document-save')));
    await tester.pump();
    expect(find.text(_en.knowledgeTitleContentRequired), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('add-document-title')), 'Shop rules');
    await tester.enterText(find.byKey(const ValueKey('add-document-content')), 'No returns after a week.');
    await tester.tap(find.byKey(const ValueKey('add-document-save')));
    await tester.pumpAndSettle();
    // Documents shows, with the new one and what became of it.
    expect(find.byKey(const ValueKey('add-document-sheet')), findsNothing);
    expect(find.text('Shop rules'), findsOneWidget);
    expect(find.text('Saved.'), findsOneWidget);
  });

  testWidgets('a document says only what matters: read in every chat, no room, held back', (tester) async {
    await pump(tester, const LibraryPage(tab: LibraryTab.documents), start: _documents());
    expect(find.text('${_en.libraryDocumentAlwaysRead} · Dec 3, 2026'), findsOneWidget);
    expect(find.text(_en.libraryDocumentTooLong), findsOneWidget);
    expect(find.text(_en.libraryDocumentHeldBack), findsOneWidget);
    // Not the version, the status or the token budget.
    expect(find.textContaining('v3'), findsNothing);
    expect(find.textContaining('active'), findsNothing);
    expect(find.textContaining('CAG'), findsNothing);

    await tester.tap(find.byKey(const ValueKey('library-document-menu-d1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text(_en.libraryDocumentUnpin));
    await tester.pumpAndSettle();
    expect(knowledge.pinned, ['d1']);
  });

  testWidgets('a server that keeps nothing in every chat offers no Read in every chat', (tester) async {
    await pump(tester, const LibraryPage(tab: LibraryTab.documents),
        start: _documents(cag: const CagPreview(enabled: false, tokens: 0, budget: 0)));
    await tester.tap(find.byKey(const ValueKey('library-document-menu-d3')));
    await tester.pumpAndSettle();
    expect(find.text(_en.libraryDocumentPin), findsNothing);
    expect(find.text(_en.commonDelete), findsOneWidget);
  });

  testWidgets('Find a passage looks inside the documents', (tester) async {
    await pump(tester, const LibraryPage(tab: LibraryTab.documents), start: _documents());
    await tester.tap(find.byKey(const ValueKey('library-passage-search')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('passage-search-field')), 'rent');
    await tester.tap(find.byKey(const ValueKey('passage-search-go')));
    await tester.pumpAndSettle();
    expect(knowledge.searched, ['rent']);
    expect(find.text('The rent is due on the first.'), findsOneWidget);
  });

  testWidgets('Arabic lays out right to left', (tester) async {
    await pump(tester, const LibraryPage(tab: LibraryTab.documents), start: _documents(), locale: const Locale('ar'));
    final files = tester.getCenter(find.byKey(const ValueKey('library-tab-files')));
    final documents = tester.getCenter(find.byKey(const ValueKey('library-tab-documents')));
    expect(files.dx, greaterThan(documents.dx));
    expect(tester.takeException(), isNull);
  });

  group('the GitHub token Automations kept', () {
    test('is deleted from the device', () async {
      final deleted = <String>[];
      await forgetRemovedSecrets(delete: (key) async => deleted.add(key));
      expect(deleted, ['github_pat']);
    });

    test('a storage that refuses does not stop the app from starting', () async {
      await forgetRemovedSecrets(delete: (_) async => throw StateError('locked'));
    });
  });
}
