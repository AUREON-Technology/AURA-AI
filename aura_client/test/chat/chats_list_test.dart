// The restyled Chats list: chats under Today, Yesterday and Earlier by the local date of their
// newest message (pinned ones first, in their own section), each row with its time and a line of
// that message, and a New chat pill. Rendered once in English and once in Arabic (right to left),
// with a fixed clock so the groups never depend on when the suite runs.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/presentation/chats_list_grouping.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_sidebar.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _NoApprovals implements ServerApprovalsClient {
  @override
  Future<List<ServerApproval>> pending() async => const [];
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final en = lookupAppLocalizations(const Locale('en'));
  final ar = lookupAppLocalizations(const Locale('ar'));
  // Saturday 12 December 2026, 00:20 local: just after midnight, so 23:50 is already Yesterday.
  final now = DateTime(2026, 12, 12, 0, 20);
  late AppDatabase db;
  late ProviderContainer container;

  Future<void> message(String id, String conv, String role, String content, DateTime at) =>
      db.into(db.messages).insert(MessagesCompanion.insert(
            id: id,
            conversationId: conv,
            role: role,
            content: content,
            createdAt: at,
          ));

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    container = ProviderContainer(overrides: [
      databaseProvider.overrideWith((ref) => db),
      serverApprovalsClientProvider.overrideWithValue(_NoApprovals()),
      chatsListClockProvider.overrideWithValue(() => now),
    ]);
    await message('u1', 'chat_loop', 'user', 'Fix the infinite loop', DateTime(2026, 12, 12, 0, 5));
    await message('a1', 'chat_loop', 'assistant', 'The dependency array changes every render.',
        DateTime(2026, 12, 12, 0, 6));
    await message('u2', 'chat_auth', 'user', 'Refactor auth middleware', DateTime(2026, 12, 11, 23, 50));
    await message('u3', 'chat_sql', 'user', 'Optimise a slow query', DateTime(2026, 11, 17, 9, 0));
    await message('u4', 'chat_pinned', 'user', 'Pinned long ago', DateTime(2026, 10, 1, 9, 0));
    await container.read(chatRepositoryProvider).setConversationPinned('chat_pinned', true);
  });

  tearDown(() async {
    container.dispose();
    await db.close();
  });

  Future<void> pump(WidgetTester tester, Locale locale, {bool isMobile = false}) async {
    tester.view.physicalSize = const Size(390 * 3, 844 * 3);
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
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
        home: Scaffold(
          body: Consumer(
            builder: (context, ref, _) => ChatSidebar(
              activeSessionId: ref.watch(activeConversationIdProvider),
              sessionsAsync: ref.watch(conversationsStreamProvider),
              isMobile: isMobile,
            ),
          ),
        ),
      ),
    ));
    for (var i = 0; i < 5; i++) {
      await tester.pump(const Duration(milliseconds: 10));
    }
  }

  Future<void> tearDownTree(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 1));
  }

  double top(WidgetTester tester, Finder f) => tester.getTopLeft(f).dy;

  testWidgets('pinned first, then Today, Yesterday and Earlier by local date', (tester) async {
    await pump(tester, const Locale('en'));
    expect(tester.takeException(), isNull);

    final pinnedHeader = top(tester, find.text(en.chatPinnedHeader));
    final pinned = top(tester, find.text('Pinned long ago'));
    final today = top(tester, find.text(en.chatsListToday));
    final loop = top(tester, find.text('Fix the infinite loop'));
    final yesterday = top(tester, find.text(en.chatsListYesterday));
    final auth = top(tester, find.text('Refactor auth middleware'));
    final earlier = top(tester, find.text(en.chatsListEarlier));
    final sql = top(tester, find.text('Optimise a slow query'));
    expect(
      [pinnedHeader, pinned, today, loop, yesterday, auth, earlier, sql],
      orderedEquals([pinnedHeader, pinned, today, loop, yesterday, auth, earlier, sql]..sort()),
    );
    // A pinned chat is not repeated in its day's section.
    expect(find.text('Pinned long ago'), findsOneWidget);

    // The newest message is the line under the title; a chat with only its first message has none.
    final loopRow = find.byKey(const ValueKey('chat-row-chat_loop'));
    expect(find.descendant(of: loopRow, matching: find.text('The dependency array changes every render.')),
        findsOneWidget);
    expect(find.descendant(of: loopRow, matching: find.textContaining('12:06')), findsOneWidget);
    final sqlRow = find.byKey(const ValueKey('chat-row-chat_sql'));
    expect(find.descendant(of: sqlRow, matching: find.text('Nov 17')), findsOneWidget);
    expect(find.descendant(of: sqlRow, matching: find.text('Optimise a slow query')), findsOneWidget);
    // The default chat has no message on this device, so it is under Earlier with no time.
    expect(top(tester, find.byKey(const ValueKey('chat-row-default_session'))), greaterThan(earlier));

    // Every row keeps its menu.
    expect(find.byKey(const ValueKey('chat-actions-chat_loop')), findsOneWidget);
    await tearDownTree(tester);
  });

  testWidgets('New chat is a pill that starts a new conversation', (tester) async {
    container.read(activeConversationIdProvider.notifier).setSession('chat_loop');
    await pump(tester, const Locale('en'));
    final button = find.byKey(const ValueKey('chats-list-new-chat'));
    expect(find.descendant(of: button, matching: find.text(en.chatsListNewChat)), findsOneWidget);
    final style = tester.widget<FilledButton>(button).style!;
    expect(style.shape!.resolve({}), isA<StadiumBorder>());

    await tester.tap(button);
    await tester.pump();
    expect(container.read(activeConversationIdProvider), isNot('chat_loop'));
    await tearDownTree(tester);
  });

  testWidgets('in Arabic the list reads right to left without overflow', (tester) async {
    await pump(tester, const Locale('ar'), isMobile: true);
    expect(tester.takeException(), isNull);
    expect(find.text(ar.chatsListTitle), findsOneWidget);
    expect(find.text(ar.chatsListToday), findsOneWidget);
    expect(find.text(ar.chatsListYesterday), findsOneWidget);
    expect(find.text(ar.chatsListEarlier), findsOneWidget);
    expect(find.text(ar.chatsListNewChat), findsOneWidget);

    // Mirrored: the section header starts at the right, a row's time sits left of its title, and
    // the New chat pill floats at the bottom left.
    final width = tester.view.physicalSize.width / tester.view.devicePixelRatio;
    expect(tester.getTopRight(find.text(ar.chatsListToday)).dx, greaterThan(width / 2));
    final loopRow = find.byKey(const ValueKey('chat-row-chat_loop'));
    final title = tester.getCenter(find.descendant(of: loopRow, matching: find.text('Fix the infinite loop'))).dx;
    final time = tester.getCenter(find.descendant(of: loopRow, matching: find.byWidgetPredicate(
          (w) => w is Text && w.data != null && w.data!.contains(RegExp(r'[0-9٠-٩]')),
        ))).dx;
    expect(time, lessThan(title));
    expect(tester.getCenter(find.byKey(const ValueKey('chats-list-new-chat'))).dx, lessThan(width / 2));
    await tearDownTree(tester);
  });
}
