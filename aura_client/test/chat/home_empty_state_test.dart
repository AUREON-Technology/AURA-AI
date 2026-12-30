// An empty chat (simpler app, step 3): one question, four short starts whose words go in the message
// box, the box itself and the disclaimer under it. A chat with messages has its name on top.
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/active_agent.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/presentation/chat_page.dart';
import 'package:aura_client/features/chat/presentation/widgets/empty_state_chat.dart';
import 'package:aura_client/features/generated_files/data/generated_file.dart';
import 'package:aura_client/features/generated_files/data/generated_files_repository.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _Tokens extends TokenManager {
  _Tokens(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

Widget _app(Widget home, {Locale locale = const Locale('en')}) => MaterialApp(
      theme: AuraThemeV2.light,
      darkTheme: AuraThemeV2.dark,
      themeMode: ThemeMode.dark,
      locale: locale,
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

void _phone(WidgetTester tester) {
  tester.view.physicalSize = const Size(390 * 3, 844 * 3);
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final en = lookupAppLocalizations(const Locale('en'));
  final ar = lookupAppLocalizations(const Locale('ar'));

  group('EmptyStateChat', () {
    Widget host({required ValueChanged<String> onStart, bool images = true, Locale locale = const Locale('en')}) =>
        ProviderScope(
          overrides: [
            generatedMediaCapabilitiesProvider.overrideWith((ref) async => GeneratedMediaCapabilities(images: images)),
          ],
          child: _app(Scaffold(body: EmptyStateChat(onSuggestionSelected: onStart)), locale: locale),
        );

    testWidgets('asks one question and offers four short starts; a tap hands over the opening words', (tester) async {
      _phone(tester);
      final picked = <String>[];
      await tester.pumpWidget(host(onStart: picked.add));
      await tester.pump(const Duration(seconds: 1));

      expect(tester.takeException(), isNull);
      expect(find.text(en.chatEmptyTitle), findsOneWidget);
      expect(find.byType(ActionChip), findsNWidgets(4));
      expect(find.byType(Image), findsNothing);
      for (final key in ['explain', 'write', 'image']) {
        await tester.tap(find.byKey(ValueKey('chat-start-$key')));
      }
      expect(picked, [en.chatStartExplainWords, en.chatStartWriteWords, en.chatCreateImagePrefix]);
      // They are openings to finish, so each ends ready for the next word.
      expect(picked.every((w) => w.endsWith(' ')), isTrue);
    });

    testWidgets('leaves out the image start where the server makes none', (tester) async {
      _phone(tester);
      await tester.pumpWidget(host(onStart: (_) {}, images: false));
      await tester.pump(const Duration(seconds: 1));
      expect(find.byKey(const ValueKey('chat-start-image')), findsNothing);
      expect(find.byKey(const ValueKey('chat-start-code')), findsOneWidget);
    });

    testWidgets('in Arabic the first start sits on the right', (tester) async {
      _phone(tester);
      await tester.pumpWidget(host(onStart: (_) {}, locale: const Locale('ar')));
      await tester.pump(const Duration(seconds: 1));
      expect(tester.takeException(), isNull);
      final first = tester.getCenter(find.text(ar.chatStartExplain));
      final second = tester.getCenter(find.text(ar.chatStartWrite));
      expect(first.dy, second.dy);
      expect(first.dx, greaterThan(second.dx));
    });
  });

  group('ChatPage as Home', () {
    late AppDatabase db;

    setUpAll(EncryptionService.init);

    Future<ProviderContainer> pump(WidgetTester tester, {List<Message> messages = const []}) async {
      _phone(tester);
      db = AppDatabase.forTesting(NativeDatabase.memory());
      addTearDown(db.close);
      final container = ProviderContainer(overrides: [
        databaseProvider.overrideWithValue(db),
        tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
        agentsProvider.overrideWith(
          (ref) async => const [AgentInfo(id: 'orchestrator', description: '', version: '1')],
        ),
        chatMessagesStreamProvider.overrideWith((ref, id) => Stream.value(messages)),
      ]);
      addTearDown(container.dispose);
      container.read(activeAgentIdProvider.notifier).setAgent('orchestrator');
      await tester.pumpWidget(UncontrolledProviderScope(container: container, child: _app(const ChatPage())));
      for (var i = 0; i < 10; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
      return container;
    }

    Future<void> unmount(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pump(const Duration(milliseconds: 1));
    }

    testWidgets('an empty chat shows the rounded composer and the disclaimer under it', (tester) async {
      await pump(tester);
      expect(find.byType(EmptyStateChat), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-composer-pill')), findsOneWidget);
      expect(find.text(en.homeDisclaimer), findsOneWidget);
      // Everything is in the box: + and the model under the words, and no row of settings above it.
      expect(find.byKey(const ValueKey('chat-settings-row')), findsNothing);
      for (final key in const [ValueKey('chat-add-button'), Key('chat-model-chip')]) {
        expect(
          find.descendant(of: find.byKey(const ValueKey('chat-composer-pill')), matching: find.byKey(key)),
          findsOneWidget,
        );
      }
      // An empty chat has no name, so the bar holds the menu alone.
      expect(find.byKey(const ValueKey('chat-title')), findsNothing);
      expect(find.byKey(const ValueKey('chat-more-button')), findsNothing);
      final field = tester.getRect(find.byKey(const ValueKey('chat-composer-field')));
      expect(tester.getTopLeft(find.text(en.homeDisclaimer)).dy, greaterThan(field.bottom));
      // The microphone, and Send (named for a screen reader) once there is text.
      expect(find.byKey(const ValueKey('chat-voice-button')), findsOneWidget);
      expect(find.byTooltip(en.chatSend), findsNothing);
      await tester.enterText(find.byKey(const ValueKey('chat-composer-field')), 'Hello');
      await tester.pump();
      expect(find.byTooltip(en.chatSend), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-voice-button')), findsOneWidget);
      await unmount(tester);
    });

    testWidgets('a suggestion fills the message box and sends nothing', (tester) async {
      final container = await pump(tester);
      await tester.tap(find.byKey(const ValueKey('chat-start-explain')));
      await tester.pump();
      final field = tester.widget<TextField>(find.byKey(const ValueKey('chat-composer-field')));
      expect(field.controller!.text, en.chatStartExplainWords);
      expect(field.focusNode!.hasFocus, isTrue);
      // Still Home: nothing was written to the conversation.
      final stored = await tester.runAsync(() => db.select(db.messages).get());
      expect(stored, isEmpty);
      expect(container.read(activeConversationIdProvider), isNotEmpty);
      expect(find.byType(EmptyStateChat), findsOneWidget);
      await unmount(tester);
    });

    testWidgets('a chat with messages keeps the box, names the chat on top and drops the disclaimer',
        (tester) async {
      await pump(tester, messages: [
        Message(
          id: 'm1',
          conversationId: 'default_session',
          role: 'user',
          content: 'Hello',
          createdAt: DateTime(2026, 12, 12, 9),
        ),
      ]);
      expect(find.byType(EmptyStateChat), findsNothing);
      // The same box; the bar now has the chat's own name, New chat and the three dots.
      expect(find.byKey(const ValueKey('chat-composer-pill')), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-title')), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-header-new')), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-more-button')), findsOneWidget);
      expect(find.text(en.homeDisclaimer), findsNothing);
      await unmount(tester);
    });
  });
}
