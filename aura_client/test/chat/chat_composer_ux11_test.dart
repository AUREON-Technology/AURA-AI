// UX-11: prompt history, a queued message while a reply streams, and the slash menu. All of it
// goes through the screen's own send (here, a recorder), and a queued message is sent only after
// a reply that finished on its own.

import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_message_queue.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_composer.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_slash_menu.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/drift.dart' hide isNotNull, isNull;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

const _conversation = 'c-1';
const _noVision = VisionCapabilities(enabled: false, available: false, maxImages: 0, maxImageBytes: 0);

void main() {
  late AppDatabase db;
  late ProviderContainer scope;
  late TextEditingController controller;
  late List<String> sent;

  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    // Real time passes in settle(): without this the voice button's recorder would reach for a
    // plugin this host does not have.
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(const MethodChannel('com.llfbandit.record/messages'), (call) async => null);
    await EncryptionService.init();
  });

  setUp(() {
    db = AppDatabase.forTesting(NativeDatabase.memory());
    scope = ProviderContainer(
      overrides: [
        databaseProvider.overrideWith((ref) => db),
        visionCapabilitiesProvider.overrideWith((ref) async => _noVision),
      ],
    );
    controller = TextEditingController();
    sent = [];
  });

  tearDown(() async {
    scope.dispose();
    await db.close();
    controller.dispose();
  });

  Future<void> insert(WidgetTester tester, String id, String role, String content, {TurnMeta? meta, int at = 0}) =>
      tester.runAsync(() => db.into(db.messages).insert(
            MessagesCompanion.insert(
              id: id,
              conversationId: _conversation,
              role: role,
              content: content,
              turnMetaJson: Value(meta?.encode()),
              createdAt: DateTime(2026, 12, 1, 9, 0, at),
              updatedAt: Value(DateTime(2026, 12, 1, 9, 0, at)),
            ),
          ));

  Future<void> settle(WidgetTester tester) async {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 50)));
    await tester.pump();
  }

  Future<void> pumpComposer(WidgetTester tester, {bool isMobile = false}) async {
    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: scope,
        child: MaterialApp(
          // The palette without the theme's web fonts, which a test host cannot fetch.
          theme: ThemeData(extensions: const [AuraPalette.light]),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: Align(
              alignment: Alignment.bottomCenter,
              child: ChatComposer(
                controller: controller,
                isMobile: isMobile,
                isWeb: false,
                onSend: () {
                  // As the screens do: read the field, then clear it.
                  sent.add(controller.text);
                  controller.clear();
                },
                conversationId: _conversation,
                agentId: 'copilot',
              ),
            ),
          ),
        ),
      ),
    );
    await settle(tester);
  }

  Future<void> focusField(WidgetTester tester) async {
    await tester.tap(find.byKey(const ValueKey('chat-composer-field')));
    await tester.pump();
  }

  group('matchSlashCommands', () {
    final commands = [
      ChatSlashCommand(keyword: 'plan', label: 'Plan and definition of done', icon: Icons.checklist, run: () {}),
      ChatSlashCommand(keyword: 'shortcuts', label: 'Keyboard shortcuts', icon: Icons.keyboard, run: () {}),
    ];

    test('a bare slash lists every command', () {
      expect(matchSlashCommands('/', commands).map((c) => c.keyword), ['plan', 'shortcuts']);
    });

    test('the typed part matches a keyword or a label, case ignored', () {
      expect(matchSlashCommands('/PL', commands).map((c) => c.keyword), ['plan']);
      expect(matchSlashCommands('/keyb', commands).map((c) => c.keyword), ['shortcuts']);
    });

    test('text that is not one slash word opens nothing', () {
      expect(matchSlashCommands('plan', commands), isEmpty);
      expect(matchSlashCommands('/plan this', commands), isEmpty);
      expect(matchSlashCommands('/zzz', commands), isEmpty);
    });
  });

  group('prompt history', () {
    testWidgets('Up in an empty field recalls earlier prompts, newest first; Down goes back', (tester) async {
      await insert(tester, 'u1', 'user', 'first question', at: 1);
      await insert(tester, 'a1', 'assistant', 'answer', at: 2);
      await insert(tester, 'u2', 'user', 'second question', at: 3);
      await pumpComposer(tester);
      await focusField(tester);

      await tester.sendKeyEvent(LogicalKeyboardKey.arrowUp);
      await settle(tester);
      expect(controller.text, 'second question');

      await tester.sendKeyEvent(LogicalKeyboardKey.arrowUp);
      await settle(tester);
      expect(controller.text, 'first question');

      await tester.sendKeyEvent(LogicalKeyboardKey.arrowDown);
      await settle(tester);
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowDown);
      await settle(tester);
      expect(controller.text, isEmpty, reason: 'back to the empty draft');
      expect(sent, isEmpty, reason: 'recalling never sends');
    });

    testWidgets('Up leaves a field with text in it alone', (tester) async {
      await insert(tester, 'u1', 'user', 'old prompt');
      await pumpComposer(tester);
      await focusField(tester);
      await tester.enterText(find.byKey(const ValueKey('chat-composer-field')), 'typing');
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowUp);
      await settle(tester);
      // The key goes on to the field's own caret handling; no earlier prompt replaces the text.
      expect(controller.text, isNot('old prompt'));
    });
  });

  group('slash menu', () {
    testWidgets('a slash lists the composer\'s own actions, and Enter opens one without sending', (tester) async {
      await pumpComposer(tester);
      await focusField(tester);

      await tester.enterText(find.byKey(const ValueKey('chat-composer-field')), '/');
      await tester.pump();
      expect(find.byKey(const ValueKey('chat-slash-menu')), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-slash-sources')), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-slash-plan')), findsNothing, reason: 'a plan is for work on code');
      expect(find.byKey(const ValueKey('chat-slash-shortcuts')), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-slash-image')), findsNothing, reason: 'no image support here');

      await tester.enterText(find.byKey(const ValueKey('chat-composer-field')), '/sh');
      await tester.pump();
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();

      expect(find.byKey(const ValueKey('shortcut-reference')), findsOneWidget);
      expect(controller.text, isEmpty);
      expect(sent, isEmpty);
    }, variant: TargetPlatformVariant.only(TargetPlatform.linux));

    testWidgets('Escape closes the menu and keeps the text', (tester) async {
      await pumpComposer(tester);
      await focusField(tester);
      await tester.enterText(find.byKey(const ValueKey('chat-composer-field')), '/mo');
      await tester.pump();
      expect(find.byKey(const ValueKey('chat-slash-menu')), findsOneWidget);

      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pump();
      expect(find.byKey(const ValueKey('chat-slash-menu')), findsNothing);
      expect(controller.text, '/mo');
    });
  });

  group('phone composer while a reply streams', () {
    testWidgets('the hint is one short line, so the field does not shrink to a column', (tester) async {
      await tester.binding.setSurfaceSize(const Size(400, 800));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      scope.read(streamingMessagesProvider.notifier).start(_conversation, 'reply-1');
      await pumpComposer(tester, isMobile: true);

      final field = tester.widget<TextField>(find.byKey(const ValueKey('chat-composer-field')));
      expect(field.decoration?.hintText, 'Type your next message…');
      expect(field.decoration?.hintMaxLines, 1);
    });
  });

  group('queued message', () {
    Future<void> queueWhileStreaming(WidgetTester tester, String text) async {
      scope.read(streamingMessagesProvider.notifier).start(_conversation, 'reply-1');
      await pumpComposer(tester);
      expect(tester.widget<TextField>(find.byKey(const ValueKey('chat-composer-field'))).enabled, isTrue);
      await tester.enterText(find.byKey(const ValueKey('chat-composer-field')), text);
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('chat-queue-button')));
      await tester.pump();
    }

    testWidgets('waits for the reply, then goes through the screen\'s send once', (tester) async {
      await queueWhileStreaming(tester, 'and then this');

      expect(controller.text, isEmpty);
      expect(find.byKey(const ValueKey('chat-queued-message')), findsOneWidget);
      expect(find.text('Queued. It sends when this reply finishes.'), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-queued-send-now')), findsNothing);
      expect(tester.widget<TextField>(find.byKey(const ValueKey('chat-composer-field'))).enabled, isFalse,
          reason: 'one queued message at a time');
      expect(sent, isEmpty, reason: 'nothing is sent while the reply streams');

      await insert(tester, 'reply-1', 'assistant', 'All done.');
      scope.read(streamingMessagesProvider.notifier).finish(_conversation, 'reply-1');
      await settle(tester);
      await settle(tester);

      expect(sent, ['and then this']);
      expect(scope.read(chatMessageQueueProvider(_conversation)), isNull);
      expect(find.byKey(const ValueKey('chat-queued-message')), findsNothing);
    });

    testWidgets('a stopped reply holds it back until the person sends it', (tester) async {
      await queueWhileStreaming(tester, 'follow up');

      await insert(tester, 'reply-1', 'assistant', 'Half an', meta: const TurnMeta(interrupted: true));
      scope.read(streamingMessagesProvider.notifier).finish(_conversation, 'reply-1');
      await settle(tester);
      await settle(tester);

      expect(sent, isEmpty);
      expect(scope.read(chatMessageQueueProvider(_conversation))?.held, isTrue);
      expect(find.text("Not sent. The last reply didn't finish, so this is waiting for you."), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('chat-queued-send-now')));
      await tester.pump();
      expect(sent, ['follow up']);
    });

    testWidgets('Edit puts it back in the field and Remove drops it, neither sends', (tester) async {
      await queueWhileStreaming(tester, 'draft text');
      await tester.tap(find.byKey(const ValueKey('chat-queued-edit')));
      await tester.pump();
      expect(controller.text, 'draft text');
      expect(scope.read(chatMessageQueueProvider(_conversation)), isNull);

      await tester.tap(find.byKey(const ValueKey('chat-queue-button')));
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('chat-queued-remove')));
      await tester.pump();
      expect(scope.read(chatMessageQueueProvider(_conversation)), isNull);
      expect(controller.text, isEmpty);
      expect(sent, isEmpty);
    });
  });

  group('replyFinishedCleanly', () {
    Message reply({TurnMeta? meta, String role = 'assistant', String content = 'ok'}) => Message(
          id: 'r',
          conversationId: _conversation,
          role: role,
          content: content,
          createdAt: DateTime(2026, 12, 1),
          updatedAt: DateTime(2026, 12, 1),
          turnMetaJson: meta?.encode(),
        );

    test('only a finished assistant reply lets a queued message go', () {
      final now = DateTime(2026, 12, 1, 0, 1);
      expect(replyFinishedCleanly(reply(), now), isTrue);
      expect(replyFinishedCleanly(null, now), isFalse);
      expect(replyFinishedCleanly(reply(role: 'user'), now), isFalse);
      expect(replyFinishedCleanly(reply(meta: const TurnMeta(interrupted: true)), now), isFalse);
    });
  });
}
