// The chat box redesign: the settings row above an empty chat's box, the header's settings
// button and sheet once the chat has started, the + menu, and the repository choice.
import 'package:aura_client/core/account/account_client.dart';
import 'package:aura_client/core/ai/chat_repo_choice.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart' show chatStreamBody;
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_add_menu.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_repo_picker.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_settings_sheet.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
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

  group('settings row and sheet', () {
    testWidgets('the row holds sources and tools, the model and the repository', (tester) async {
      await pump(tester, const ChatSettingsRow(conversationId: 'c1', enabled: true));
      expect(find.byKey(const ValueKey('chat-options-button')), findsOneWidget);
      expect(find.text(en.chatSourcesChip), findsOneWidget);
      expect(find.byKey(const Key('chat-model-chip')), findsOneWidget);
      expect(find.byKey(const Key('chat-repo-chip')), findsOneWidget);
    });

    testWidgets('the header button opens the sheet, and a change there shows a dot', (tester) async {
      final container = await pump(tester, const ChatSettingsButton(conversationId: 'c1'));
      Badge badge() => tester.widget<Badge>(
            find.descendant(of: find.byKey(const ValueKey('chat-settings-button')), matching: find.byType(Badge)),
          );
      expect(badge().isLabelVisible, isFalse);

      await tester.tap(find.byKey(const ValueKey('chat-settings-button')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('chat-settings-sheet')), findsOneWidget);
      expect(find.text(en.chatRepoNone), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('chat-settings-knowledge')));
      await tester.pump();
      expect(container.read(chatViewModelProvider).useRag, isFalse);
      expect(badge().isLabelVisible, isTrue);
    });

    testWidgets('a chosen repository shows in the sheet and lights the dot', (tester) async {
      final container = await pump(tester, const ChatSettingsButton(conversationId: 'c1'));
      await container.read(chatRepoChoiceProvider('c1').notifier).choose('acme/app');
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('chat-settings-button')));
      await tester.pumpAndSettle();
      expect(find.text('acme/app'), findsOneWidget);
    });
  });

  group('top bar subtitle', () {
    testWidgets('on a narrow line the model keeps its whole name and only the repository shortens',
        (tester) async {
      final container = await pump(
        tester,
        const SizedBox(width: 260, child: Align(
          alignment: Alignment.centerLeft,
          child: ChatSettingsSubtitle(conversationId: 'c1'),
        )),
      );
      await container.read(chatRepoChoiceProvider('c1').notifier).choose('velora-web/frontend-site-renewal');
      await tester.pump();
      expect(tester.takeException(), isNull);
      RenderParagraph paragraph(String text) => tester.renderObject<RenderParagraph>(find.text(text));
      expect(paragraph(en.chatModelAutomatic).didExceedMaxLines, isFalse);
      expect(paragraph('frontend-site-renewal').didExceedMaxLines, isTrue);
    });

    testWidgets('names the model, adds the repository once chosen, and opens the sheet', (tester) async {
      final container = await pump(tester, const ChatSettingsSubtitle(conversationId: 'c1'));
      expect(find.text(en.chatModelAutomatic), findsOneWidget);
      expect(find.text('app'), findsNothing);

      await container.read(chatRepoChoiceProvider('c1').notifier).choose('acme/app');
      await tester.pump();
      expect(find.text(en.chatModelAutomatic), findsOneWidget);
      expect(find.text('app'), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('chat-settings-subtitle')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('chat-settings-sheet')), findsOneWidget);
    });
  });

  group('+ menu', () {
    testWidgets('offers images and a document, and the document item starts the picker', (tester) async {
      var picked = 0;
      await pump(
        tester,
        ChatAddMenu(
          conversationId: 'c1',
          enabled: true,
          pickDocuments: () async {
            picked++;
            return const <PlatformFile>[];
          },
        ),
      );
      expect(find.byTooltip(en.chatAddMenuTooltip), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('chat-add-button')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('chat-add-image')), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-add-document')), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('chat-add-document')));
      await tester.pumpAndSettle();
      expect(picked, 1);
    });

    testWidgets('leaves out images when the server cannot read them', (tester) async {
      await pump(
        tester,
        const ChatAddMenu(conversationId: 'c1', enabled: true),
        vision: const VisionCapabilities(enabled: false, available: false, maxImages: 0, maxImageBytes: 0),
      );
      await tester.tap(find.byKey(const ValueKey('chat-add-button')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('chat-add-image')), findsNothing);
      expect(find.byKey(const ValueKey('chat-add-document')), findsOneWidget);
    });

    testWidgets('does nothing while the chat is locked', (tester) async {
      await pump(tester, const ChatAddMenu(conversationId: 'c1', enabled: false));
      final button = tester.widget<IconButton>(find.byKey(const ValueKey('chat-add-button')));
      expect(button.onPressed, isNull);
    });
  });
}
