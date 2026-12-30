import 'dart:typed_data';
// The chat box can add a document to Knowledge: it uploads, says how it went, and turns the
// Knowledge toggle on so the next answer uses it.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/ai/chat_sources_choice.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_document_upload.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

PlatformFile _file(String name, {List<int>? bytes}) =>
    PlatformFile(name: name, size: bytes?.length ?? 0, bytes: bytes == null ? null : Uint8List.fromList(bytes));

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));
  final en = lookupAppLocalizations(const Locale('en'));

  late ProviderContainer container;
  final uploads = <({String title, List<int> bytes, String filename})>[];

  Future<void> pump(
    WidgetTester tester, {
    required List<PlatformFile> files,
    required DocumentUploadOutcome Function(String filename) outcome,
    bool enabled = true,
  }) async {
    uploads.clear();
    container = ProviderContainer();
    addTearDown(container.dispose);
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
        theme: AuraThemeV2.light,
        localizationsDelegates: const [
          AppLocalizations.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
        ],
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: AttachDocumentButton(
            enabled: enabled,
            conversationId: 'c1',
            pickFiles: () async => files,
            upload: (title, bytes, filename) async {
              uploads.add((title: title, bytes: bytes, filename: filename));
              return outcome(filename);
            },
          ),
        ),
      ),
    ));
  }

  testWidgets('uploads the picked file under its own name, reports it and turns Knowledge on', (tester) async {
    await pump(tester, files: [_file('plan.pdf', bytes: [1, 2, 3])], outcome: (_) => (message: 'Uploaded.', error: false));
    await container.read(chatSourcesChoiceProvider('c1').notifier).set(documents: false);
    expect(container.read(chatSourcesChoiceProvider('c1')).documents, isFalse);

    await tester.tap(find.byTooltip(en.chatAttachDocument));
    await tester.pumpAndSettle();

    expect(uploads.single.filename, 'plan.pdf');
    expect(uploads.single.title, 'plan.pdf');
    expect(uploads.single.bytes, [1, 2, 3]);
    expect(find.text(en.chatDocumentResult('plan.pdf', 'Uploaded.')), findsOneWidget);
    expect(container.read(chatSourcesChoiceProvider('c1')).documents, isTrue);
    await tester.pump(const Duration(seconds: 5));
  });

  testWidgets('a failed upload says why and leaves the Knowledge toggle alone', (tester) async {
    await pump(
      tester,
      files: [_file('huge.pdf', bytes: [1])],
      outcome: (_) => (message: 'This PDF is larger than the server\'s 10 MB limit.', error: true),
    );
    await container.read(chatSourcesChoiceProvider('c1').notifier).set(documents: false);

    await tester.tap(find.byTooltip(en.chatAttachDocument));
    await tester.pumpAndSettle();

    expect(find.textContaining('larger than the server'), findsOneWidget);
    expect(container.read(chatSourcesChoiceProvider('c1')).documents, isFalse);
    await tester.pump(const Duration(seconds: 5));
  });

  testWidgets('a file whose bytes could not be read is reported, not uploaded', (tester) async {
    await pump(tester, files: [_file('locked.md')], outcome: (_) => (message: 'never', error: false));

    await tester.tap(find.byTooltip(en.chatAttachDocument));
    await tester.pumpAndSettle();

    expect(uploads, isEmpty);
    expect(find.textContaining(en.knowledgeFileReadFailed), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
  });

  testWidgets('several files upload one after another, each reported', (tester) async {
    await pump(
      tester,
      files: [_file('a.md', bytes: [1]), _file('b.txt', bytes: [2])],
      outcome: (name) => (message: name == 'a.md' ? 'Uploaded.' : 'Already saved, unchanged.', error: false),
    );

    await tester.tap(find.byTooltip(en.chatAttachDocument));
    await tester.pumpAndSettle();

    expect(uploads.map((u) => u.filename), ['a.md', 'b.txt']);
    await tester.pump(const Duration(seconds: 5));
  });

  testWidgets('cancelling the picker uploads nothing', (tester) async {
    await pump(tester, files: const [], outcome: (_) => (message: 'never', error: false));
    await tester.tap(find.byTooltip(en.chatAttachDocument));
    await tester.pumpAndSettle();
    expect(uploads, isEmpty);
  });

  testWidgets('while the chat is locked the button is disabled', (tester) async {
    await pump(tester, files: [_file('a.md', bytes: [1])], outcome: (_) => (message: 'x', error: false), enabled: false);
    final button = tester.widget<IconButton>(find.byType(IconButton));
    expect(button.onPressed, isNull);
  });
}
