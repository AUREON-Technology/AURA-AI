// ADR-095: the Library takes every type, several files at once, says what each one is and how much of
// it was read, and follows a file the server is still reading. An older server keeps the old sheet.

import 'dart:convert';
import 'dart:typed_data';

import 'package:aura_client/core/ai/knowledge/knowledge_center.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/files/file_details.dart';
import 'package:aura_client/features/knowledge/domain/knowledge_document.dart';
import 'package:aura_client/features/knowledge/presentation/add_document_sheet.dart';
import 'package:aura_client/features/knowledge/presentation/documents_view.dart';
import 'package:aura_client/features/knowledge/presentation/knowledge_view_model.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

final _en = lookupAppLocalizations(const Locale('en'));

class _Token extends TokenManager {
  _Token(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

class _Knowledge extends KnowledgeViewModel {
  _Knowledge(this.start);

  final KnowledgeUiState start;
  final sent = <String>[];

  @override
  KnowledgeUiState build() => start;

  @override
  Future<bool> uploadPdf({
    required String title,
    required List<int> bytes,
    String filename = 'document.pdf',
    String? documentId,
  }) async {
    sent.add(filename);
    final ok = !filename.endsWith('.exe');
    state = state.copyWith(ingestMessage: ok ? 'Saved.' : 'AURA never opens programs.');
    return ok;
  }
}

PlatformFile _file(String name) => PlatformFile(name: name, size: 2048, bytes: Uint8List.fromList([1, 2]));

void main() {
  late _Knowledge knowledge;

  Future<void> pump(WidgetTester tester, Widget home,
      {KnowledgeUiState start = const KnowledgeUiState(),
      List<PlatformFile> picks = const [],
      bool anyType = true,
      Locale locale = const Locale('en')}) async {
    tester.view.physicalSize = const Size(400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(ProviderScope(
      retry: (_, _) => null,
      overrides: [
        knowledgeViewModelProvider.overrideWith(() => knowledge = _Knowledge(start)),
        knowledgeUploadRulesProvider.overrideWith((ref) async => (anyType: anyType, maxBytes: 25 * 1024 * 1024)),
        knowledgeFilePickerProvider.overrideWithValue(({required anyType}) async => picks),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: home),
      ),
    ));
    await tester.pumpAndSettle();
  }

  testWidgets('several files go one after another, and one that fails stops none', (tester) async {
    await pump(tester, const AddDocumentSheet(),
        picks: [_file('Budget.xls'), _file('setup.exe'), _file('Talk.m4a')]);
    expect(find.text(_en.libraryAddIntroAny(25)), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('add-document-file')));
    await tester.pumpAndSettle();
    expect(knowledge.sent, ['Budget.xls', 'setup.exe', 'Talk.m4a']);
    expect(find.textContaining(_en.libraryUploadSent), findsNWidgets(2));
    expect(find.textContaining('AURA never opens programs.'), findsOneWidget);
    expect(find.byKey(const ValueKey('add-document-done')), findsOneWidget);
  });

  testWidgets('an older server keeps its own four kinds', (tester) async {
    await pump(tester, const AddDocumentSheet(), anyType: false);
    expect(find.text(_en.libraryAddIntro), findsOneWidget);
    expect(find.text(_en.libraryAddFile), findsOneWidget);
  });

  testWidgets('a document says what it is and how much was read; one being read has no menu', (tester) async {
    final documents = [
      KnowledgeDocument.pending(const {
        'id': 'p1', 'name': 'Talk.m4a', 'state': 'reading',
        'details': {'type': 'm4a', 'family': 'audio', 'progress_done': 12, 'progress_total': 30, 'progress_unit': 'minutes'},
      }),
      KnowledgeDocument(
        id: 'd1', title: 'Budget.xls', version: 1, status: 'active',
        file: FileDetails.fromJson(const {'type': 'xls', 'family': 'sheet', 'rows': 20000, 'totals': 1}), readStatus: 'read'),
      KnowledgeDocument(
        id: 'd2', title: 'Logo.fig', version: 1, status: 'active',
        file: FileDetails.fromJson(const {'type': 'fig', 'family': 'design', 'reason': 'unsupported'}), readStatus: 'unreadable'),
    ];
    await pump(tester, DocumentsView(onAdd: () {}), start: KnowledgeUiState(documents: documents));
    String read(String id) => tester.widget<Text>(find.byKey(ValueKey('library-document-read-$id'))).data!;
    expect(read('p1'), 'Listened to 12 of 30 min…');
    expect(read('d1'), 'Read in full, totals worked out');
    expect(read('d2'), 'Name and details only');
    expect(find.textContaining('Excel 97'), findsOneWidget);
    expect(find.byKey(const ValueKey('library-document-menu-p1')), findsNothing);
    expect(find.byKey(const ValueKey('library-document-menu-d1')), findsOneWidget);

    await pump(tester, DocumentsView(onAdd: () {}), start: KnowledgeUiState(documents: documents), locale: const Locale('ar'));
    expect(read('p1'), 'سمعت 12 من 30 دقيقة…');
  });

  test('asks for any type only where the server says it takes it, and lists files being read first', () async {
    for (final anyType in [true, false]) {
      final asked = <http.BaseRequest>[];
      final client = MockClient((request) async {
        asked.add(request);
        if (request.url.path.endsWith('/capabilities')) {
          return http.Response(jsonEncode({'knowledge': {'max_upload_bytes': 1000, if (anyType) 'any_type': true}}), 200);
        }
        if (request.method == 'GET') {
          return http.Response(
              jsonEncode({
                'documents': [
                  {'id': 'd1', 'title': 'Budget', 'version': 1, 'status': 'active',
                   'file': {'type': 'xls', 'family': 'sheet', 'status': 'partly_read'}},
                ],
                if (anyType) 'reading': [{'id': 'p1', 'name': 'Talk.m4a', 'state': 'reading', 'details': {'type': 'm4a'}}],
              }),
              200);
        }
        return anyType
            ? http.Response('{"reading":{"id":"p1","name":"Budget.xls","state":"reading"}}', 202)
            : http.Response('{"document_id":"d1","chunks":1,"created":true}', 200);
      });
      final container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _Token(ref)),
        knowledgeCenterProvider.overrideWith((ref) => KnowledgeCenter(ref, httpClient: client)),
      ]);
      addTearDown(container.dispose);
      final center = container.read(knowledgeCenterProvider);
      expect(await center.uploadRules(), (anyType: anyType, maxBytes: 1000));
      final result = await center.uploadPdf(title: 'Budget', bytes: Uint8List.fromList([1]), filename: 'Budget.xls');
      expect((result.ok, result.beingRead), (true, anyType));
      expect(asked.last.url.queryParameters, anyType ? {'any_type': 'true'} : isEmpty);
      final documents = await center.listDocuments();
      expect([for (final d in documents) d.id], anyType ? ['p1', 'd1'] : ['d1']);
      expect(documents.last.readStatus, 'partly_read');
      expect(documents.first.isReading, anyType);
    }
  });
}
