// ADR-082: files attached to one chat stay in its context. The + menu offers "Attach file" only
// when the server keeps chat files, the files sheet shows how each file reaches an answer and
// removes it, and the line under an answer says which files were read.

import 'dart:typed_data';

import 'package:aura_client/core/ai/chat_files/chat_files.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/core/files/file_details.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_add_menu.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_files_widgets.dart';
import 'package:aura_client/features/chat/presentation/widgets/turn_status_row.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_ar.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

final en = AppLocalizationsEn();
final ar = AppLocalizationsAr();

const _on = ChatFilesCapabilities(enabled: true, maxFileBytes: 10 * 1024 * 1024, maxFiles: 3);

class _FakeClient extends ChatFilesClient {
  _FakeClient(super.ref);

  List<ChatFile> files = const [
    ChatFile(id: 'f1', name: 'Lease-2026.pdf', kind: 'pdf', bytes: 210 * 1024, mode: ChatFileMode.parts),
    ChatFile(id: 'f2', name: 'Budget.xlsx', kind: 'office', bytes: 48 * 1024, mode: ChatFileMode.whole),
  ];
  final removed = <String>[];
  final attached = <String>[];
  Object? attachError;
  final anyTypes = <bool>[];
  final reads = <int>[];

  /// What `GET .../files/{id}` answers, a part at a time.
  List<String> parts = const ['The notice period is two months.'];

  ChatFilesListing _listing() => ChatFilesListing(files: files, usedShare: 0.62, maxFiles: 3);

  @override
  Future<ChatFilesCapabilities> capabilities() async => _on;

  @override
  Future<ChatFilesListing> list(String chat) async => _listing();

  @override
  Future<ChatFilesListing> remove(String chat, String fileId) async {
    removed.add(fileId);
    files = files.where((f) => f.id != fileId).toList();
    return _listing();
  }

  @override
  Future<ChatFileText> read(String chat, String fileId, {int offset = 0}) async {
    reads.add(offset);
    return ChatFileText(
      file: files.firstWhere((f) => f.id == fileId),
      text: parts[offset],
      nextOffset: offset + 1 < parts.length ? offset + 1 : null,
    );
  }

  @override
  Future<ChatFilesListing> attach(String chat, String name, Uint8List bytes, {bool anyType = false}) async {
    anyTypes.add(anyType);
    if (attachError != null) throw attachError!;
    attached.add(name);
    files = [...files, ChatFile(id: 'n${attached.length}', name: name, mode: ChatFileMode.whole)];
    return _listing();
  }

  @override
  Future<ChatFile> saveToKnowledge(String chat, String fileId) async =>
      ChatFile(id: fileId, name: 'x', inKnowledge: true);
}

const _any = ChatFilesCapabilities(enabled: true, maxFileBytes: 25 * 1024 * 1024, maxFiles: 10, anyType: true, readsMedia: true);

ChatFile _known(String id, String name, Map<String, Object?> details,
        {String status = 'read', String state = 'ready', ChatFileMode mode = ChatFileMode.whole, int bytes = 2202010}) =>
    ChatFile(
        id: id, name: name, bytes: bytes, status: status, state: state, mode: mode,
        details: FileDetails.fromJson(details));

final _sixFiles = [
  _known('a', 'Budget 2019.xls', {'type': 'xls', 'family': 'sheet', 'rows': 20000, 'totals': 2}, mode: ChatFileMode.parts),
  _known('b', 'Team meeting.m4a', {'type': 'm4a', 'family': 'audio', 'seconds': 1860, 'progress_done': 12,
      'progress_total': 30, 'progress_unit': 'minutes'}, status: 'unreadable', state: 'reading', mode: ChatFileMode.leftOut),
  _known('c', 'Suppliers.rar', {'type': 'rar', 'family': 'archive', 'files': 23, 'files_read': 22, 'reason': 'members'},
      status: 'partly_read'),
  _known('d', 'Logo.fig', {'type': 'fig', 'family': 'design', 'reason': 'unsupported'},
      status: 'unreadable', mode: ChatFileMode.leftOut),
  _known('e', 'Invoice.pdf', {'type': 'exe', 'family': 'program', 'reason': 'program', 'claimed': 'pdf'},
      status: 'unreadable', mode: ChatFileMode.leftOut),
];

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({}));

  Future<(ProviderContainer, _FakeClient)> pump(
    WidgetTester tester,
    Widget child, {
    ChatFilesCapabilities caps = _on,
    Locale locale = const Locale('en'),
    List<ChatFile>? files,
    VisionCapabilities vision =
        const VisionCapabilities(enabled: true, available: true, maxImages: 2, maxImageBytes: 1024),
  }) async {
    tester.view.physicalSize = const Size(900, 1600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    late _FakeClient client;
    final container = ProviderContainer(
      retry: (_, _) => null,
      overrides: [
        chatFilesClientProvider.overrideWith((ref) => client = _FakeClient(ref)),
        chatFilesCapabilitiesProvider.overrideWith((ref) async => caps),
        visionCapabilitiesProvider.overrideWith((ref) async => vision),
      ],
    );
    addTearDown(container.dispose);
    container.read(chatFilesClientProvider);
    if (files != null) client.files = files;
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: Center(child: child)),
      ),
    ));
    await tester.pump();
    await tester.pump();
    return (container, client);
  }

  group('data', () {
    test('a listing reads the files, their modes and how full the room is', () {
      final listing = ChatFilesListing.fromJson({
        'files': [
          {'id': 'a', 'name': 'a.pdf', 'mode': 'parts', 'in_knowledge': true},
          {'id': 'b', 'name': 'b.txt', 'mode': 'left_out'},
        ],
        'room': {'used_share': 0.5},
        'max_files': 2,
      });
      expect(listing.files.map((f) => f.mode), [ChatFileMode.parts, ChatFileMode.leftOut]);
      expect(listing.files.first.inKnowledge, isTrue);
      expect(listing.usedShare, 0.5);
      expect(listing.isFull, isTrue);
    });

    test('capabilities from an older server mean off', () {
      expect(ChatFilesCapabilities.fromCapabilities({}).enabled, isFalse);
      expect(ChatFilesCapabilities.fromCapabilities({'chat_files': {'enabled': true, 'max_files': 3}}).maxFiles, 3);
    });

    test('server refusals become a reason the composer can word', () {
      AuraApiError err(int status, Map<String, dynamic> details) =>
          AuraApiError(error: 'x', message: 'x', retryable: false, statusCode: status, details: details);
      expect(chatFileFailureFrom(err(413, {})), ChatFileAttachFailure.tooLarge);
      expect(chatFileFailureFrom(err(402, {'limit': 'chat_files'})), ChatFileAttachFailure.chatFull);
      expect(chatFileFailureFrom(err(402, {'limit': 'storage'})), ChatFileAttachFailure.storageFull);
      expect(chatFileFailureFrom(err(422, {'reason': 'chat_file_unreadable'})), ChatFileAttachFailure.unreadable);
      expect(chatFileFailureFrom(StateError('x')), ChatFileAttachFailure.other);
    });

    test('the done frame\'s chat_files survive a save and a reload of the turn', () {
      final meta = TurnMeta.fromJson({
        'chat_files': [
          {'id': 'f1', 'name': 'Lease-2026.pdf', 'mode': 'parts', 'chars_used': 4000},
          {'id': 'f2', 'name': 'Budget.xlsx', 'mode': 'whole', 'chars_used': 900},
        ],
      });
      final again = TurnMeta.decode(meta.encode());
      expect(again.chatFiles.map((f) => f.mode), [ChatFileMode.parts, ChatFileMode.whole]);
      expect(meta.copyWith(revised: true).chatFiles, hasLength(2));
    });

    test('the image name rides along, cut to what the server takes', () {
      final wire = ChatImageAttachment(bytes: Uint8List(1), name: 'meter.jpg').toWire();
      expect(wire['name'], 'meter.jpg');
      final long = ChatImageAttachment(bytes: Uint8List(1), name: 'a' * 300).toWire();
      expect((long['name'] as String).length, 200);
    });
  });

  group('the line under an answer', () {
    test('says how many files were read, and when some only in parts', () {
      const whole = TurnChatFile(name: 'a', mode: ChatFileMode.whole);
      const parts = TurnChatFile(name: 'b', mode: ChatFileMode.parts);
      expect(chatFilesNote(en, const TurnMeta()), isNull);
      expect(chatFilesNote(en, const TurnMeta(chatFiles: [whole, whole])), en.chatTurnFilesRead(2));
      expect(chatFilesNote(en, const TurnMeta(chatFiles: [whole, parts])), en.chatTurnFilesReadSomeInParts(2));
      expect(
        chatFilesNote(en, const TurnMeta(chatFiles: [TurnChatFile(name: 'c', mode: ChatFileMode.leftOut)])),
        en.chatTurnFilesNoRoom,
      );
    });

    test('files left out for privacy are the degraded note', () {
      const meta = TurnMeta(
        degraded: true,
        degradedReasons: ['chat_files_skipped'],
        chatFiles: [TurnChatFile(name: 'a', mode: ChatFileMode.leftOut)],
      );
      expect(TurnStatusRow.degradedNote(en, meta.degradedReasons), en.chatTurnFilesSkipped);
      expect(chatFilesNote(en, meta), en.chatTurnFilesSkipped);
    });

    test('Arabic counts its forms', () {
      expect(ar.chatTurnFilesRead(2), contains('الملفين'));
      expect(ar.chatFilesCount(5), contains('5'));
    });
  });

  group('+ menu', () {
    testWidgets('Files keeps the pick in the chat when the server does that',
        (tester) async {
      final (container, client) = await pump(
        tester,
        ChatAddMenu(
          conversationId: 'c1',
          enabled: true,
          pickChatFiles: () async => [PlatformFile(name: 'notes.txt', size: 5, bytes: Uint8List.fromList([1, 2, 3, 4, 5]))],
        ),
      );
      await tester.tap(find.byKey(const ValueKey('chat-add-button')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('chat-add-file')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('chat-add-file')));
      await tester.pumpAndSettle();
      expect(client.attached, ['notes.txt']);
      expect(container.read(chatFilesProvider('c1')).value!.files.map((f) => f.name), contains('notes.txt'));
    });

    testWidgets('Files adds to the documents on a server without chat files', (tester) async {
      var picked = 0;
      final (_, client) = await pump(
        tester,
        ChatAddMenu(
          conversationId: 'c1',
          enabled: true,
          pickDocuments: () async {
            picked++;
            return const [];
          },
        ),
        caps: ChatFilesCapabilities.off,
      );
      await tester.tap(find.byKey(const ValueKey('chat-add-button')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('chat-add-file')));
      await tester.pumpAndSettle();
      expect(picked, 1);
      expect(client.attached, isEmpty);
    });

    testWidgets('says why a file was refused', (tester) async {
      final (_, client) = await pump(
        tester,
        ChatAddMenu(
          conversationId: 'c1',
          enabled: true,
          pickChatFiles: () async => [PlatformFile(name: 'tool.exe', size: 2, bytes: Uint8List.fromList([1, 2]))],
        ),
      );
      client.attachError = const AuraApiError(
        error: 'validation_error', message: 'x', retryable: false, statusCode: 422,
        details: {'reason': 'chat_file_unreadable'},
      );
      await tester.tap(find.byKey(const ValueKey('chat-add-button')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('chat-add-file')));
      await tester.pumpAndSettle();
      expect(find.text(en.chatFileUnreadable('tool.exe')), findsOneWidget);
    });
  });

  group('files sheet', () {
    testWidgets('shows each file with how it is read, and removes one', (tester) async {
      final (_, client) = await pump(tester, const ChatFilesSheet(conversationId: 'c1'));
      await tester.pumpAndSettle();
      expect(find.text(en.chatFilesTitle), findsOneWidget);
      expect(find.text('Lease-2026.pdf'), findsOneWidget);
      expect(find.text(en.chatFileModeParts), findsOneWidget);
      expect(find.text(en.chatFileModeWhole), findsOneWidget);
      expect(find.text(en.chatFilesRoom(62)), findsOneWidget);
      await tester.tap(find.byTooltip(en.chatFileRemove('Lease-2026.pdf')));
      await tester.pumpAndSettle();
      expect(client.removed, ['f1']);
      expect(find.text('Lease-2026.pdf'), findsNothing);
    });

    testWidgets('the header button counts the files', (tester) async {
      await pump(tester, const ChatFilesButton(conversationId: 'c1'));
      await tester.pumpAndSettle();
      expect(find.text(en.chatFilesCount(2)), findsOneWidget);
    });

    testWidgets('lays out right to left in Arabic', (tester) async {
      await pump(tester, const ChatFilesSheet(conversationId: 'c1'), locale: const Locale('ar'));
      await tester.pumpAndSettle();
      expect(find.text(ar.chatFilesTitle), findsOneWidget);
      expect(Directionality.of(tester.element(find.text(ar.chatFilesTitle))), TextDirection.rtl);
    });
  });

  group('any file type (ADR-095)', () {
    testWidgets('every file says what it is and what AURA got from it', (tester) async {
      await pump(tester, const ChatFilesSheet(conversationId: 'c'), caps: _any, files: _sixFiles);
      for (final text in [
        '2.1 MB · Excel 97', 'Read in parts. Totals cover all 20000 rows',
        '2.1 MB · recording · 31 min', 'Listened to 12 of 30 min…',
        '2.1 MB · 23 files', '22 read, 1 by name only',
        '2.1 MB · Figma design', 'Name and details only',
        '2.1 MB · Windows program', 'Not a PDF. AURA never opens programs',
        en.chatFilesKeptNote,
      ]) {
        expect(find.text(text), findsOneWidget, reason: text);
      }
      await tester.pumpWidget(const SizedBox()); // stops looking at the file being read
    });

    testWidgets('in Arabic', (tester) async {
      await pump(tester, const ChatFilesSheet(conversationId: 'c'),
          caps: _any, files: _sixFiles, locale: const Locale('ar'));
      expect(find.text('سمعت 12 من 30 دقيقة…'), findsOneWidget);
      expect(find.text('ده مش PDF. AURA عمره ما بيفتح برامج'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('a file being read is looked at again until it is done', (tester) async {
      final (_, client) = await pump(tester, const ChatFilesSheet(conversationId: 'c'), caps: _any, files: [_sixFiles[1]]);
      expect(find.text('Listened to 12 of 30 min…'), findsOneWidget);
      client.files = [_known('b', 'Team meeting.m4a', {'type': 'm4a', 'family': 'audio', 'seconds': 1860})];
      await tester.pump(ChatFilesNotifier.pollEvery);
      await tester.pump();
      expect(find.text('Read in full'), findsOneWidget);
      await tester.pump(ChatFilesNotifier.pollEvery * 3); // and no timer is left behind
    });

    testWidgets('a tap shows what was read, the next part on request, and saves it to Knowledge', (tester) async {
      final (_, client) = await pump(tester, const ChatFilesSheet(conversationId: 'c'),
          caps: _any, files: [_known('a', 'Lease.docx', {'type': 'docx', 'family': 'document'})]);
      client.parts = const ['First part.', 'الجزء التاني.'];
      await tester.tap(find.byKey(const ValueKey('chat-file-open-a')));
      await tester.pumpAndSettle();
      expect(find.text(en.fileReadTitle), findsOneWidget);
      expect(find.text('First part.'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('chat-file-read-more')));
      await tester.pumpAndSettle();
      final arabic = tester.widget<SelectableText>(find.byWidgetPredicate((w) => w is SelectableText && w.data == 'الجزء التاني.'));
      expect(arabic.textDirection, TextDirection.rtl, reason: 'the file\'s direction, not the app\'s');
      expect(find.byKey(const ValueKey('chat-file-read-more')), findsNothing);
      await tester.tap(find.byKey(const ValueKey('chat-file-knowledge-a')));
      await tester.pumpAndSettle();
      expect(find.text(en.chatFileSavedToKnowledge), findsOneWidget);
    });

    testWidgets('a file AURA cannot read says so, with a way to get it read, and offers nothing to save', (tester) async {
      final (_, client) = await pump(tester, const ChatFilesSheet(conversationId: 'c'), caps: _any, files: _sixFiles.sublist(3));
      await tester.tap(find.byKey(const ValueKey('chat-file-open-d')));
      await tester.pumpAndSettle();
      expect(find.text(en.fileReadNothing), findsOneWidget);
      expect(find.text('Figma design'), findsOneWidget);
      expect(find.text(en.fileAdviceFigma), findsOneWidget);
      expect(find.byType(SwitchListTile), findsNothing);
      expect(client.reads, isEmpty);
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('chat-file-open-e')));
      await tester.pumpAndSettle();
      expect(find.text(en.fileReadProgramWarning('PDF')), findsOneWidget);
    });

    testWidgets('the + sheet says any file works, and a photo goes in as a file where no model sees pictures', (tester) async {
      final (_, client) = await pump(
        tester,
        ChatAddMenu(
          conversationId: 'c',
          enabled: true,
          pickImages: () async => [PlatformFile(name: 'sign.jpg', size: 3, bytes: Uint8List.fromList([1, 2, 3]))],
        ),
        caps: _any,
        files: const [],
        vision: const VisionCapabilities(enabled: false, available: false, maxImages: 0, maxImageBytes: 0),
      );
      await tester.tap(find.byKey(const ValueKey('chat-add-button')));
      await tester.pumpAndSettle();
      expect(find.text(en.chatAddAnyFile(25)), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('chat-add-image')));
      await tester.pumpAndSettle();
      expect(client.attached, ['sign.jpg']);
      expect(client.anyTypes, [true], reason: 'this app can show a file known only by its name');
    });

    testWidgets('an older server keeps the screen it had', (tester) async {
      final (_, client) = await pump(tester, const ChatFilesSheet(conversationId: 'c'));
      expect(find.text(en.chatFileModeParts), findsOneWidget);
      expect(find.text(en.chatFilesPrivacyNote), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-file-open-f1')), findsNothing);
      expect(client.reads, isEmpty);
    });

    testWidgets('under an answer: a file that was still being read is named, a name-only one is not "no room"', (tester) async {
      final meta = TurnMeta.decode(TurnMeta.fromJson({
        'chat_files': [
          {'id': 'b', 'name': 'Team meeting.m4a', 'mode': 'left_out', 'reason': 'reading'},
          {'id': 'd', 'name': 'Logo.fig', 'mode': 'left_out', 'reason': 'name_only'},
        ],
      }).encode());
      await pump(tester, TurnStatusRow(meta: meta));
      expect(find.text(en.chatTurnFileReading('Team meeting.m4a')), findsOneWidget);
      expect(find.text(en.chatTurnFilesNoRoom), findsNothing);
      expect(chatFilesNote(en, meta), isNull);
    });
  });
}
