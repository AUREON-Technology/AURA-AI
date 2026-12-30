// The message box: the + sheet, what one chat may draw on, the repository choice, and the desktop
// panel's row of settings.
import 'package:aura_client/core/account/account_client.dart';
import 'package:aura_client/core/ai/chat_files/chat_files.dart';
import 'package:aura_client/core/ai/chat_repo_choice.dart';
import 'package:aura_client/core/ai/chat_sources_choice.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart' show chatStreamBody;
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/features/chat/data/phone_photos.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_add_menu.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_repo_picker.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_settings_row.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

final en = AppLocalizationsEn();

const _vision = VisionCapabilities(enabled: true, available: true, maxImages: 2, maxImageBytes: 1024 * 1024);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() => SharedPreferences.setMockInitialValues({}));

  Future<ProviderContainer> pump(WidgetTester tester, Widget child, {VisionCapabilities? vision}) async {
    tester.view.physicalSize = const Size(900, 1600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final container = ProviderContainer(
      retry: (_, _) => null,
      overrides: [
        visionCapabilitiesProvider.overrideWith((ref) async => vision ?? _vision),
        chatFilesCapabilitiesProvider.overrideWith((ref) async => ChatFilesCapabilities.off),
        modelSettingsProvider.overrideWith(
          (ref) async => const ModelSettingsView(
            settings: ModelPreferences(),
            effective: ModelPreferences(),
            routingPolicies: [],
            models: [],
          ),
        ),
      ],
    );
    addTearDown(container.dispose);
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: Center(child: child)),
      ),
    ));
    await tester.pump();
    await tester.pump();
    return container;
  }

  group('repository choice', () {
    test('only owner/name is kept, and the request carries it only when chosen', () {
      expect(normaliseRepo(' acme/app '), 'acme/app');
      expect(normaliseRepo('acme'), isNull);
      expect(normaliseRepo('https://github.com/acme/app'), isNull);
      expect(repoRequestFields(null), isEmpty);
      expect(repoRequestFields('acme/app'), {'repo': 'acme/app'});
      final body = chatStreamBody(
        message: 'hi',
        sessionId: 's',
        agentId: 'orchestrator',
        repoFields: repoRequestFields('acme/app'),
      );
      expect(body['repo'], 'acme/app');
      expect(chatStreamBody(message: 'hi', sessionId: 's', agentId: 'orchestrator').containsKey('repo'), isFalse);
    });

    test('the choice is saved for its own conversation only', () async {
      const store = ChatRepoChoiceStore();
      await store.save('c1', 'acme/app');
      expect(await store.load('c1'), 'acme/app');
      expect(await store.load('c2'), isNull);
      await store.save('c1', null);
      expect(await store.load('c1'), isNull);
    });

    testWidgets('the chip says Repository, then the short name once one is chosen', (tester) async {
      final container = await pump(tester, const ChatRepoChip(conversationId: 'c1'));
      expect(find.text(en.chatRepoChip), findsOneWidget);
      await container.read(chatRepoChoiceProvider('c1').notifier).choose('acme/app');
      await tester.pump();
      expect(find.text('app'), findsOneWidget);
    });
  });

  group('what a chat may draw on', () {
    test('each chat keeps its own, and everything on is not stored', () async {
      const store = ChatSourcesChoiceStore();
      await store.save('c1', const ChatSourcesChoice(memory: false));
      expect(await store.load('c1'), const ChatSourcesChoice(memory: false));
      expect(await store.load('c2'), ChatSourcesChoice.all);
      await store.save('c1', ChatSourcesChoice.all);
      expect((await SharedPreferences.getInstance()).getKeys(), isEmpty);
      expect(ChatSourcesChoice.fromStored('not json'), ChatSourcesChoice.all);
    });

    test('a chat nobody touched follows the lasting memory switch; one that chose keeps its choice', () async {
      const store = ChatSourcesChoiceStore();
      await store.save('off', const ChatSourcesChoice(memory: false));
      expect((await store.load('new')).memory, isTrue);

      final container = ProviderContainer();
      addTearDown(container.dispose);
      await container.read(useMemoryProvider.notifier).set(false);
      expect((await store.load('new')).memory, isFalse);
      // Turned on in one chat, then lasting off is no longer what that chat does.
      await store.save('on', ChatSourcesChoice.all);
      expect((await store.load('on')).memory, isTrue);
      expect((await store.load('new')).memory, isFalse);

      await container.read(useMemoryProvider.notifier).set(true);
      expect((await store.load('new')).memory, isTrue);
      expect((await store.load('off')).memory, isFalse);
    });

    test('a switch turned at once keeps what was stored for the others', () async {
      SharedPreferences.setMockInitialValues({'chat.sources_choice.c1': '{"documents":false}'});
      final container = ProviderContainer();
      addTearDown(container.dispose);
      await container.read(chatSourcesChoiceProvider('c1').notifier).set(memory: false);
      expect(await const ChatSourcesChoiceStore().load('c1'), const ChatSourcesChoice(documents: false, memory: false));
    });
  });

  testWidgets('the row above the desktop panel\'s box holds sources and tools, the model and the repository',
      (tester) async {
    await pump(tester, const ChatSettingsRow(conversationId: 'c1', enabled: true));
    expect(find.byKey(const ValueKey('chat-options-button')), findsOneWidget);
    expect(find.text(en.chatSourcesChip), findsOneWidget);
    expect(find.byKey(const Key('chat-model-chip')), findsOneWidget);
    expect(find.byKey(const Key('chat-repo-chip')), findsOneWidget);
  });

  group('+ sheet', () {
    Future<void> open(WidgetTester tester) async {
      await tester.tap(find.byKey(const ValueKey('chat-add-button')));
      await tester.pumpAndSettle();
    }

    const add = ChatAddMenu(conversationId: 'c1', enabled: true);

    testWidgets('a phone gets Camera, Photos and Files, and each starts its own picker', (tester) async {
      final asked = <String>[];
      Future<List<PlatformFile>> pick(String what) async {
        asked.add(what);
        return const <PlatformFile>[];
      }

      await pump(
        tester,
        ChatAddMenu(
          conversationId: 'c1',
          enabled: true,
          takePhoto: () => pick('camera'),
          pickImages: () => pick('photos'),
          pickDocuments: () => pick('files'),
        ),
      );
      for (final key in ['chat-add-camera', 'chat-add-image', 'chat-add-file']) {
        await open(tester);
        await tester.tap(find.byKey(ValueKey(key)));
        await tester.pumpAndSettle();
        expect(find.byKey(const ValueKey('chat-add-sheet')), findsNothing);
      }
      expect(asked, ['camera', 'photos', 'files']);
    });

    testWidgets('a refused camera says what to check', (tester) async {
      await pump(
        tester,
        ChatAddMenu(conversationId: 'c1', enabled: true, takePhoto: () async => throw const PhotoAccessRefused()),
      );
      await open(tester);
      await tester.tap(find.byKey(const ValueKey('chat-add-camera')));
      await tester.pumpAndSettle();
      expect(find.text(en.chatCameraUnavailable), findsOneWidget);
    });

    testWidgets('leaves out photos and the camera when the server cannot read them', (tester) async {
      await pump(
        tester,
        add,
        vision: const VisionCapabilities(enabled: false, available: false, maxImages: 0, maxImageBytes: 0),
      );
      await open(tester);
      expect(find.byKey(const ValueKey('chat-add-camera')), findsNothing);
      expect(find.byKey(const ValueKey('chat-add-image')), findsNothing);
      expect(find.byKey(const ValueKey('chat-add-file')), findsOneWidget);
    });

    testWidgets('Windows has photos and files but no camera', (tester) async {
      debugDefaultTargetPlatformOverride = TargetPlatform.windows;
      await pump(tester, add);
      await open(tester);
      final camera = find.byKey(const ValueKey('chat-add-camera')).evaluate().length;
      final photos = find.byKey(const ValueKey('chat-add-image')).evaluate().length;
      debugDefaultTargetPlatformOverride = null;
      expect((camera, photos), (0, 1));
    });

    testWidgets('the two switches are this chat\'s, and the button shows a dot while one is off', (tester) async {
      final container = await pump(tester, add);
      Badge badge() => tester.widget<Badge>(
            find.descendant(of: find.byKey(const ValueKey('chat-add-button')), matching: find.byType(Badge)),
          );
      expect(badge().isLabelVisible, isFalse);
      await open(tester);
      expect(find.text(en.chatMyMemoryOn), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('chat-add-memory')));
      await tester.pumpAndSettle();
      expect(find.text(en.chatSourceOff), findsOneWidget);
      expect(container.read(chatSourcesChoiceProvider('c1')).memory, isFalse);
      expect(container.read(chatSourcesChoiceProvider('c2')).memory, isTrue);
      expect(badge().isLabelVisible, isTrue);
    });

    testWidgets('the repository row names the chosen one and opens the picker', (tester) async {
      final container = await pump(tester, add);
      await container.read(chatRepoChoiceProvider('c1').notifier).choose('acme/app');
      await open(tester);
      expect(find.text('acme/app'), findsOneWidget);
    });

    testWidgets('does nothing while the chat is locked', (tester) async {
      await pump(tester, const ChatAddMenu(conversationId: 'c1', enabled: false));
      final button = tester.widget<IconButton>(find.byKey(const ValueKey('chat-add-button')));
      expect(button.onPressed, isNull);
    });
  });

  group('photos from a phone', () {
    test('a photo is named by what its bytes are', () {
      final jpeg = Uint8List.fromList([0xFF, 0xD8, 0xFF, 0xE0]);
      final png = Uint8List.fromList([0x89, 0x50, 0x4E, 0x47, 0x0D]);
      expect(photoName('IMG_1.HEIC', jpeg), 'IMG_1.jpg');
      expect(photoName('scaled_photo.JPEG', jpeg), 'scaled_photo.JPEG');
      expect(photoName('shot', png), 'shot.png');
      expect(photoName('odd.bin', Uint8List.fromList([1, 2])), 'odd.bin');
    });
  });

  group('voice', () {
    test('live voice needs a yes; a voice note only a no', () {
      expect(VoiceCapabilities.fromJson(null).live, isFalse);
      expect(VoiceCapabilities.fromJson(null).notes, isTrue);
      expect(VoiceCapabilities.fromJson(const {'voice': {'notes': false, 'live': true}}).notes, isFalse);
      expect(VoiceCapabilities.fromJson(const {'voice': {'notes': false, 'live': true}}).live, isTrue);
    });
  });
}
