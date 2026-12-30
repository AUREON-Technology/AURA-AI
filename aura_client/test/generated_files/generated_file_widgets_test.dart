import 'dart:typed_data';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart' show saveDownloadProvider;
import 'package:aura_client/features/chat/presentation/widgets/chat_add_menu.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/features/generated_files/data/generated_file.dart';
import 'package:aura_client/features/generated_files/data/generated_files_repository.dart';
import 'package:aura_client/features/generated_files/presentation/generated_file_actions.dart';
import 'package:aura_client/features/generated_files/presentation/generated_file_card.dart';
import 'package:aura_client/features/generated_files/presentation/my_files_view.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

/// A 1x1 transparent PNG.
final _png = Uint8List.fromList(const [
  0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52, //
  0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01, 0x08, 0x06, 0x00, 0x00, 0x00, 0x1F, 0x15, 0xC4,
  0x89, 0x00, 0x00, 0x00, 0x0D, 0x49, 0x44, 0x41, 0x54, 0x78, 0x9C, 0x63, 0x00, 0x01, 0x00, 0x00,
  0x05, 0x00, 0x01, 0x0D, 0x0A, 0x2D, 0xB4, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4E, 0x44, 0xAE,
  0x42, 0x60, 0x82,
]);

class _FakeRepo implements GeneratedFilesRepository {
  _FakeRepo({this.pages = const [], this.gone = const {}, this.failList = false});

  final List<GeneratedFilesPage> pages;
  final Set<String> gone;
  final bool failList;
  final listCalls = <(String?, String?)>[];
  final deleted = <String>[];
  final downloaded = <String>[];

  @override
  Future<GeneratedFilesPage> list({String? kind, String? before, int limit = 50}) async {
    listCalls.add((kind, before));
    if (failList) throw Exception('offline');
    final index = before == null ? 0 : int.parse(before);
    return pages.isEmpty ? const GeneratedFilesPage(files: []) : pages[index];
  }

  @override
  Future<Uint8List> download(String id) async {
    downloaded.add(id);
    if (gone.contains(id)) throw const GeneratedFileGone();
    if (id == 'doc_img' || id == 'doc_chart') return _png;
    return Uint8List.fromList('name,city\nAnas,Cairo\n'.codeUnits);
  }

  @override
  Future<Uint8List?> preview(String id) async => _png;

  @override
  Future<void> delete(String id) async => deleted.add(id);

  @override
  Future<void> report(String id, {String? reason}) async {}

  @override
  Future<GeneratedMediaCapabilities> capabilities() async =>
      const GeneratedMediaCapabilities(files: true, images: true);
}

const _pdf = GeneratedFile(
  id: 'doc_pdf',
  name: 'Q4 sales by region.pdf',
  kind: 'document',
  mediaType: 'application/pdf',
  sizeBytes: 184000,
  pageCount: 1,
);
const _image = GeneratedFile(
  id: 'doc_img',
  name: 'Sunset.png',
  kind: 'image',
  mediaType: 'image/png',
  sizeBytes: 1258291,
  width: 1024,
  height: 576,
  aiGenerated: true,
  hasPreview: true,
);
const _chart = GeneratedFile(
  id: 'doc_chart',
  name: 'Sales.png',
  kind: 'chart',
  mediaType: 'image/png',
  sizeBytes: 40000,
  width: 800,
  height: 500,
  hasPreview: true,
);
const _video = GeneratedFile(
  id: 'doc_vid',
  name: 'Summary.mp4',
  kind: 'video',
  mediaType: 'video/mp4',
  sizeBytes: 3500000,
  durationS: 20,
  width: 1280,
  height: 720,
  hasPreview: true,
);
const _csv = GeneratedFile(id: 'doc_csv', name: 'people.csv', kind: 'sheet', mediaType: 'text/csv', sizeBytes: 22);

Future<void> _pump(WidgetTester tester, Widget child, {required _FakeRepo repo, List overrides = const [], Locale? locale}) {
  return tester.pumpWidget(
    ProviderScope(
      overrides: [generatedFilesRepositoryProvider.overrideWithValue(repo), ...overrides.cast()],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: SingleChildScrollView(child: child)),
      ),
    ),
  );
}

void main() {
  group('GeneratedFileCard', () {
    testWidgets('a document shows its type, pages and size, with Open and Download', (tester) async {
      await _pump(tester, const GeneratedFileCard(file: _pdf), repo: _FakeRepo());
      expect(find.text('Q4 sales by region.pdf'), findsOneWidget);
      expect(find.text('PDF · 1 page · 180 KB'), findsOneWidget);
      expect(find.byKey(const ValueKey('generated-file-open-doc_pdf')), findsOneWidget);
      expect(find.byKey(const ValueKey('generated-file-download-doc_pdf')), findsOneWidget);
      expect(find.byKey(const ValueKey('generated-file-ai-made')), findsNothing);
    });

    testWidgets('Download saves the bytes under the file name', (tester) async {
      final saved = <String>[];
      final repo = _FakeRepo();
      await _pump(
        tester,
        const GeneratedFileCard(file: _pdf),
        repo: repo,
        overrides: [
          saveDownloadProvider.overrideWithValue(({required String fileName, required Uint8List bytes, String? dialogTitle}) async {
            saved.add(fileName);
            return true;
          }),
        ],
      );
      await tester.tap(find.byKey(const ValueKey('generated-file-download-doc_pdf')));
      await tester.pumpAndSettle();
      expect(repo.downloaded, ['doc_pdf']);
      expect(saved, ['Q4 sales by region.pdf']);
      expect(find.text('Saved Q4 sales by region.pdf'), findsOneWidget);
    });

    testWidgets('Open on a PDF hands it to the system app', (tester) async {
      final opened = <String>[];
      await _pump(
        tester,
        const GeneratedFileCard(file: _pdf),
        repo: _FakeRepo(),
        overrides: [
          openDownloadedFileProvider.overrideWithValue((String name, Uint8List bytes) async {
            opened.add(name);
            return true;
          }),
        ],
      );
      await tester.tap(find.byKey(const ValueKey('generated-file-open-doc_pdf')));
      await tester.pumpAndSettle();
      expect(opened, ['Q4 sales by region.pdf']);
    });

    testWidgets('Open on a CSV shows it as a table in the app', (tester) async {
      await _pump(tester, const GeneratedFileCard(file: _csv), repo: _FakeRepo());
      await tester.tap(find.byKey(const ValueKey('generated-file-open-doc_csv')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('generated-file-csv-table')), findsOneWidget);
      expect(find.text('Cairo'), findsOneWidget);
    });

    testWidgets('a file that 404s says it was deleted or expired', (tester) async {
      await _pump(tester, const GeneratedFileCard(file: _pdf), repo: _FakeRepo(gone: {'doc_pdf'}));
      await tester.tap(find.byKey(const ValueKey('generated-file-download-doc_pdf')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('generated-file-gone-doc_pdf')), findsOneWidget);
      expect(find.byKey(const ValueKey('generated-file-download-doc_pdf')), findsNothing);
    });

    testWidgets('an expired file offers nothing to download', (tester) async {
      final expired = GeneratedFile(
        id: 'doc_old',
        name: 'old.pdf',
        kind: 'document',
        expiresAt: DateTime.utc(2026, 1, 1),
      );
      await _pump(tester, GeneratedFileCard(file: expired, now: DateTime.utc(2026, 12, 20)), repo: _FakeRepo());
      expect(find.text('This file was deleted or has expired.'), findsOneWidget);
    });

    testWidgets('an AI-made image shows its picture, the badge, Download and More', (tester) async {
      await _pump(tester, const GeneratedFileCard(file: _image), repo: _FakeRepo());
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('generated-file-ai-made')), findsOneWidget);
      expect(find.byType(Image), findsWidgets);
      expect(find.text('PNG · 1024 × 576 · 1.2 MB'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('generated-file-more-doc_img')));
      await tester.pumpAndSettle();
      expect(find.text('Report image'), findsOneWidget);
      expect(find.text('Delete image'), findsOneWidget);
    });

    testWidgets('a chart is not marked AI-made', (tester) async {
      await _pump(tester, const GeneratedFileCard(file: _chart), repo: _FakeRepo());
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('generated-file-ai-made')), findsNothing);
    });

    testWidgets('Delete asks first, then marks the card gone', (tester) async {
      final repo = _FakeRepo();
      await _pump(tester, const GeneratedFileCard(file: _image), repo: repo);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('generated-file-more-doc_img')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Delete image'));
      await tester.pumpAndSettle();
      expect(find.text('Delete Sunset.png?'), findsOneWidget);
      await tester.tap(find.widgetWithText(AuraButton, 'Delete image'));
      await tester.pumpAndSettle();
      expect(repo.deleted, ['doc_img']);
      expect(find.byKey(const ValueKey('generated-file-gone-doc_img')), findsOneWidget);
    });

    testWidgets('tapping the picture opens the full view with Make another', (tester) async {
      final asked = <String>[];
      await _pump(
        tester,
        GeneratedFileCard(file: _image, onMakeAnother: (f) => asked.add(f.name)),
        repo: _FakeRepo(),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('generated-file-picture-doc_img')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('generated-image-full-view')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('generated-image-make-another')));
      await tester.pumpAndSettle();
      expect(asked, ['Sunset.png']);
    });

    testWidgets('a video shows its poster, a play button and its length', (tester) async {
      await _pump(tester, const GeneratedFileCard(file: _video), repo: _FakeRepo());
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('generated-file-play-doc_vid')), findsOneWidget);
      expect(find.byKey(const ValueKey('generated-file-duration-doc_vid')), findsOneWidget);
      expect(find.text('MP4 · 0:20 · 3.3 MB'), findsOneWidget);
    });

    testWidgets('reads in Arabic, right to left', (tester) async {
      await _pump(tester, const GeneratedFileCard(file: _pdf), repo: _FakeRepo(), locale: const Locale('ar'));
      await tester.pumpAndSettle();
      expect(find.text('PDF · صفحة واحدة · 180 KB'), findsOneWidget);
      expect(find.text('افتح'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  group('My files', () {
    testWidgets('empty: says where files come from', (tester) async {
      await _pump(tester, const SizedBox(height: 800, child: MyFilesView()), repo: _FakeRepo());
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('my-files-empty')), findsOneWidget);
      expect(find.text('No files yet'), findsOneWidget);
    });

    testWidgets('a failed load offers to try again', (tester) async {
      await _pump(tester, const SizedBox(height: 800, child: MyFilesView()), repo: _FakeRepo(failList: true));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('my-files-error')), findsOneWidget);
    });

    testWidgets('the grid: storage, retention, files, Load more and a filter', (tester) async {
      final repo = _FakeRepo(pages: [
        GeneratedFilesPage(
          files: [_pdf, _image.copyForTest(createdAt: DateTime.utc(2026, 12, 20))],
          nextCursor: '1',
          usage: const GeneratedFilesUsage(
            usedBytes: 312 * 1024 * 1024,
            allowedBytes: 1024 * 1024 * 1024,
            retentionDays: 30,
            monthFiles: MonthlyCount(used: 18),
            monthImages: MonthlyCount(used: 7),
            monthVideos: MonthlyCount(used: 2),
          ),
        ),
        const GeneratedFilesPage(files: [_video]),
      ]);
      await _pump(tester, const SizedBox(height: 1200, child: MyFilesView()), repo: repo);
      await tester.pumpAndSettle();
      expect(find.text('312 MB of 1 GB used'), findsOneWidget);
      expect(find.text('Files are removed after 30 days on your plan.'), findsOneWidget);
      expect(find.byKey(const ValueKey('my-files-row-doc_pdf')), findsOneWidget);
      expect(find.byKey(const ValueKey('my-files-row-doc_img')), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('my-files-load-more')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('my-files-row-doc_vid')), findsOneWidget);
      expect(find.byKey(const ValueKey('my-files-load-more')), findsNothing);

      // Images spans images and charts: asked without a kind, narrowed here.
      await tester.tap(find.byKey(const ValueKey('my-files-filter')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('my-files-filter-images')));
      await tester.pumpAndSettle();
      expect(repo.listCalls.last, (null, null));
      expect(find.byKey(const ValueKey('my-files-row-doc_pdf')), findsNothing);
      expect(find.byKey(const ValueKey('my-files-row-doc_img')), findsOneWidget);

      // Videos is one kind: the server narrows it.
      await tester.tap(find.byKey(const ValueKey('my-files-filter')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('my-files-filter-videos')));
      await tester.pumpAndSettle();
      expect(repo.listCalls, contains(('video', null)));
    });
  });

  group('+ menu', () {
    testWidgets('Create image is offered only while the server makes images', (tester) async {
      var started = 0;
      Future<void> pumpMenu(bool images) async {
        await _pump(
          tester,
          ChatAddMenu(conversationId: 'c1', enabled: true, onCreateImage: () => started++),
          repo: _FakeRepo(),
          overrides: [
            visionCapabilitiesProvider.overrideWith((ref) async => VisionCapabilities.unavailable),
            generatedMediaCapabilitiesProvider.overrideWith((ref) async => GeneratedMediaCapabilities(images: images)),
          ],
        );
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('chat-add-button')));
        await tester.pumpAndSettle();
      }

      await pumpMenu(false);
      expect(find.byKey(const ValueKey('chat-add-create-image')), findsNothing);

      await tester.pumpWidget(const SizedBox());
      await pumpMenu(true);
      await tester.tap(find.byKey(const ValueKey('chat-add-create-image')));
      await tester.pumpAndSettle();
      expect(started, 1);
    });
  });
}

extension on GeneratedFile {
  GeneratedFile copyForTest({DateTime? createdAt}) => GeneratedFile(
        id: id,
        name: name,
        kind: kind,
        mediaType: mediaType,
        sizeBytes: sizeBytes,
        width: width,
        height: height,
        aiGenerated: aiGenerated,
        hasPreview: hasPreview,
        createdAt: createdAt,
      );
}
