// Home (Copilot's empty chat) in the navy redesign's layout: the AURA mark, Copilot's greeting,
// three of Copilot's own suggestions as cards (a tap fills the message box, as before; nothing is
// sent), the composer drawn as a rounded box, and the disclaimer under it. A chat with messages
// keeps the ordinary composer and no disclaimer.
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
    testWidgets('shows the mark, the greeting and three suggestion cards; a tap hands over its prompt',
        (tester) async {
      _phone(tester);
      final picked = <String>[];
      await tester.pumpWidget(_app(Scaffold(body: EmptyStateChat(onSuggestionSelected: picked.add))));
      await tester.pump(const Duration(seconds: 1));

      expect(tester.takeException(), isNull);
      expect(find.byKey(const ValueKey('home-brand-mark')), findsOneWidget);
      expect(find.text(en.chatEmptyTitle), findsOneWidget);
      expect(find.text(en.chatEmptyMessage), findsOneWidget);
      expect(find.byType(HomeSuggestionCard), findsNWidgets(EmptyStateChat.shownSuggestions));
      expect(EmptyStateChat.shownSuggestions, 3);
      // Copilot's own suggestions, first ones first: the first card is Copilot's Explain.
      expect(
        find.descendant(of: find.byKey(const ValueKey('home-suggestion-0')), matching: find.text(en.chatSuggestExplainTitle)),
        findsOneWidget,
      );
      expect(find.byKey(const ValueKey('home-suggestion-3')), findsNothing);

      // Cards stack in one column.
      final first = tester.getRect(find.byKey(const ValueKey('home-suggestion-0')));
      final second = tester.getRect(find.byKey(const ValueKey('home-suggestion-1')));
      expect(second.top, greaterThan(first.bottom));
      expect(second.left, first.left);

      await tester.tap(find.byKey(const ValueKey('home-suggestion-0')));
      await tester.pump();
      expect(picked, [en.chatSuggestExplainPrompt]);
    });

    testWidgets('in Arabic the cards mirror: the icon sits right of the title', (tester) async {
      _phone(tester);
      await tester.pumpWidget(_app(
        Scaffold(body: EmptyStateChat(onSuggestionSelected: (_) {})),
        locale: const Locale('ar'),
      ));
      await tester.pump(const Duration(seconds: 1));
      expect(tester.takeException(), isNull);
      final card = find.byKey(const ValueKey('home-suggestion-0'));
      final icon = tester.getCenter(find.descendant(of: card, matching: find.byType(Icon))).dx;
      final title = tester.getCenter(find.descendant(of: card, matching: find.text(ar.chatSuggestExplainTitle))).dx;
      expect(icon, greaterThan(title));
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
      // The settings sit above the box, and the header has no settings button yet.
      expect(find.byKey(const ValueKey('chat-settings-row')), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-settings-button')), findsNothing);
      expect(
        tester.getRect(find.byKey(const ValueKey('chat-settings-row'))).bottom,
        lessThanOrEqualTo(tester.getRect(find.byKey(const ValueKey('chat-composer-pill'))).top),
      );
      final field = tester.getRect(find.byKey(const ValueKey('chat-composer-field')));
      expect(tester.getTopLeft(find.text(en.homeDisclaimer)).dy, greaterThan(field.bottom));
      // One button on the right: the mic while the box is empty, Send (named for a screen reader)
      // once there is text.
      expect(find.byKey(const ValueKey('chat-voice-button')), findsOneWidget);
      expect(find.byTooltip(en.chatSend), findsNothing);
      await tester.enterText(find.byKey(const ValueKey('chat-composer-field')), 'Hello');
      await tester.pump();
      expect(find.byTooltip(en.chatSend), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-voice-button')), findsNothing);
      await unmount(tester);
    });

    testWidgets('a suggestion fills the message box and sends nothing', (tester) async {
      final container = await pump(tester);
      await tester.tap(find.byKey(const ValueKey('home-suggestion-0')));
      await tester.pump();
      final field = tester.widget<TextField>(find.byKey(const ValueKey('chat-composer-field')));
      expect(field.controller!.text, en.chatSuggestExplainPrompt);
      // Still Home: nothing was written to the conversation.
      final stored = await tester.runAsync(() => db.select(db.messages).get());
      expect(stored, isEmpty);
      expect(container.read(activeConversationIdProvider), isNotEmpty);
      expect(find.byType(EmptyStateChat), findsOneWidget);
      await unmount(tester);
    });

    testWidgets('a chat with messages keeps the box, moves the settings to the header and drops the disclaimer',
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
      // The same rounded box, now without the settings row above it: on a phone they sit behind
      // the title's second line (model and repository), so the box takes the full width.
      expect(find.byKey(const ValueKey('chat-composer-pill')), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-settings-row')), findsNothing);
      expect(find.byKey(const ValueKey('chat-settings-subtitle')), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-settings-button')), findsNothing);
      expect(find.text(en.homeDisclaimer), findsNothing);
      await unmount(tester);
    });
  });
}
