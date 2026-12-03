// Composer options folded into one menu (audit F5) and Retry on the newest answer (audit F4).
import 'dart:convert';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_composer.dart';
import 'package:aura_client/features/chat/presentation/widgets/message_bubble.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final en = lookupAppLocalizations(const Locale('en'));
  late AppDatabase db;
  late ProviderContainer container;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    container = ProviderContainer(overrides: [databaseProvider.overrideWith((ref) => db)]);
  });

  tearDown(() async {
    container.dispose();
    await db.close();
  });

  Future<void> pump(WidgetTester tester, Widget child) async {
    tester.view.physicalSize = const Size(900, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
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
        home: Scaffold(body: child),
      ),
    ));
    // Let the in-memory database's streams answer (fake clock: no real fetches, e.g. fonts).
    for (var i = 0; i < 5; i++) {
      await tester.pump(const Duration(milliseconds: 10));
    }
  }

  Future<void> tearDownTree(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 1));
  }

  group('composer options', () {
    testWidgets('Knowledge, Memory and Tools live in one menu', (tester) async {
      // The button alone: the full composer also builds the voice recorder, whose plugin a
      // headless test has no channel for.
      await pump(tester, const Center(child: ContextOptionsButton(enabled: true)));

      expect(find.byTooltip(en.chatSourcesAndTools), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('chat-options-button')));
      await tester.pumpAndSettle();
      expect(find.text(en.chatToggleKnowledge), findsOneWidget);

      await tester.tap(find.text(en.chatToggleKnowledge));
      await tester.pumpAndSettle();
      expect(container.read(chatViewModelProvider).useRag, isFalse);
      expect(container.read(chatViewModelProvider).useMemory, isTrue);

      // A dot on the button says one of them is off.
      final badge = tester.widget<Badge>(
        find.descendant(of: find.byKey(const ValueKey('chat-options-button')), matching: find.byType(Badge)),
      );
      expect(badge.isLabelVisible, isTrue);
      await tearDownTree(tester);
    });
  });

  group('Retry on the newest answer', () {
    Message assistant(String id, int minute, {Map<String, Object?>? meta}) => Message(
          id: id,
          conversationId: 'conv-1',
          role: 'assistant',
          content: 'An answer.',
          createdAt: DateTime(2026, 12, 1, 12, minute),
          turnMetaJson: meta == null ? null : jsonEncode(meta),
        );

    Future<void> store(Message m) => db.into(db.messages).insert(m);

    testWidgets('a successful newest answer offers Retry', (tester) async {
      final m = assistant('a1', 1);
      await store(m);
      await pump(tester, SingleChildScrollView(child: MessageBubble(message: m, isUser: false)));
      expect(find.byKey(const ValueKey('chat-retry-answer')), findsOneWidget);
      expect(find.byTooltip(en.chatRetryAnswer), findsOneWidget);
      await tearDownTree(tester);
    });

    testWidgets('an older answer does not', (tester) async {
      final older = assistant('a1', 1);
      await store(older);
      await store(assistant('a2', 2));
      await pump(tester, SingleChildScrollView(child: MessageBubble(message: older, isUser: false)));
      expect(find.byKey(const ValueKey('chat-retry-answer')), findsNothing);
      await tearDownTree(tester);
    });

    testWidgets('an answer waiting on an approval does not', (tester) async {
      final m = assistant('a1', 1, meta: {'needs_confirmation': true});
      await store(m);
      await pump(tester, SingleChildScrollView(child: MessageBubble(message: m, isUser: false)));
      expect(find.byKey(const ValueKey('chat-retry-answer')), findsNothing);
      await tearDownTree(tester);
    });
  });
}
