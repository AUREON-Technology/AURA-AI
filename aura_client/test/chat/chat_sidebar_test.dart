// The conversation list (audit F2/F5/F7): search narrows it by title, every conversation has its
// own Delete, deleting one that is not open leaves the open one alone, and the routing row only
// appears when the server cannot be reached.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_sidebar.dart';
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
    for (final (i, (conv, text)) in [
      ('chat_release', 'Plan the release'),
      ('chat_logs', 'Summarise the logs'),
    ].indexed) {
      await db.into(db.messages).insert(MessagesCompanion.insert(
            id: 'u$i',
            conversationId: conv,
            role: 'user',
            content: text,
            createdAt: DateTime(2026, 12, 1, 12, i),
          ));
    }
  });

  tearDown(() async {
    container.dispose();
    await db.close();
  });

  Future<void> pump(WidgetTester tester) async {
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
          body: Consumer(
            builder: (context, ref, _) => ChatSidebar(
              activeSessionId: ref.watch(activeConversationIdProvider),
              sessionsAsync: ref.watch(conversationsStreamProvider),
              isMobile: false,
            ),
          ),
        ),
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

  testWidgets('search narrows the list by title', (tester) async {
    await pump(tester);
    expect(find.text('Plan the release'), findsOneWidget);
    expect(find.text('Summarise the logs'), findsOneWidget);

    await tester.enterText(find.byKey(const ValueKey('chat-sidebar-search')).hitTestable().first, 'LOGS');
    await tester.pump();
    expect(find.text('Plan the release'), findsNothing);
    expect(find.text('Summarise the logs'), findsOneWidget);

    await tester.enterText(find.byKey(const ValueKey('chat-sidebar-search')).hitTestable().first, 'nothing like it');
    await tester.pump();
    expect(find.text(en.chatNoConversationMatches), findsOneWidget);
    await tearDownTree(tester);
  });

  testWidgets('a conversation that is not open can be deleted, and the open one stays', (tester) async {
    container.read(activeConversationIdProvider.notifier).setSession('chat_release');
    await pump(tester);
    // Every conversation has its own Delete, not just the open one.
    expect(find.byKey(const ValueKey('chat-delete-chat_release')), findsOneWidget);
    expect(find.byKey(const ValueKey('chat-delete-chat_logs')), findsOneWidget);
    expect(find.byKey(const ValueKey('chat-delete-default_session')), findsNothing);

    await tester.tap(find.byKey(const ValueKey('chat-delete-chat_logs')));
    await tester.pump();

    expect(container.read(undoableDeletesProvider), contains(chatSessionUndoKey('chat_logs')));
    expect(container.read(activeConversationIdProvider), 'chat_release');
    expect(find.text('Summarise the logs'), findsNothing);
    expect(find.text(en.chatConversationDeleted), findsOneWidget);
    await tearDownTree(tester);
  });

  testWidgets('the routing row stays hidden while the server is reachable', (tester) async {
    await pump(tester);
    expect(find.text(en.chatRoutingHeader), findsNothing);
    await tearDownTree(tester);
  });
}
