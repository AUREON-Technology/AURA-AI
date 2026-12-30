// ADR-082: files attached to one chat stay in its context. The + menu offers "Attach file" only
// when the server keeps chat files, the files sheet shows how each file reaches an answer and
// removes it, and the line under an answer says which files were read.

import 'dart:typed_data';

import 'package:aura_client/core/ai/chat_files/chat_files.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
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
  Future<ChatFilesListing> attach(String chat, String name, Uint8List bytes) async {
    if (attachError != null) throw attachError!;
    attached.add(name);
    files = [...files, ChatFile(id: 'n${attached.length}', name: name, mode: ChatFileMode.whole)];
    return _listing();
  }

  @override
  Future<ChatFile> saveToKnowledge(String chat, String fileId) async =>
      ChatFile(id: fileId, name: 'x', inKnowledge: true);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({}));

  Future<(ProviderContainer, _FakeClient)> pump(
    WidgetTester tester,
    Widget child, {
    ChatFilesCapabilities caps = _on,
    Locale locale = const Locale('en'),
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
        visionCapabilitiesProvider.overrideWith(
          (ref) async => const VisionCapabilities(enabled: true, available: true, maxImages: 2, maxImageBytes: 1024),
        ),
      ],
    );
    addTearDown(container.dispose);
    container.read(chatFilesClientProvider);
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
}
