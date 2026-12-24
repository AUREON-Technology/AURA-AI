// The conversation list (audit F2/F5/F7): search narrows it by title, every conversation has a
// menu to rename, pin or delete it, pinned chats sit in their own section at the top, deleting one
// that is not open leaves the open one alone, and the routing row only appears when the server
// cannot be reached.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';
import 'package:aura_client/features/chat/data/chat_connection_error.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chats_list_grouping.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_sidebar.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

/// The server's held approvals, as a test sets them; none unless a test adds one.
class _Approvals implements ServerApprovalsClient {
  final rows = <ServerApproval>[];

  @override
  Future<List<ServerApproval>> pending() async => rows;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final en = lookupAppLocalizations(const Locale('en'));
  late AppDatabase db;
  late ProviderContainer container;
  late _Approvals approvals;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    approvals = _Approvals();
    container = ProviderContainer(overrides: [
      databaseProvider.overrideWith((ref) => db),
      serverApprovalsClientProvider.overrideWithValue(approvals),
      // A fixed "now": the two chats below (1 December) are Earlier whenever the suite runs.
      chatsListClockProvider.overrideWithValue(() => DateTime(2026, 12, 12, 9)),
    ]);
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
    await tester.runAsync(() => db.into(db.messages).insert(MessagesCompanion.insert(
          id: 'u_default',
          conversationId: 'default_session',
          role: 'user',
          content: 'Hello',
          createdAt: DateTime(2026, 11, 1, 12),
        )));
    await pump(tester);
    // Every conversation has its own menu, not just the open one; the chat every start used to open
    // on has no Delete.
    expect(find.byKey(const ValueKey('chat-actions-chat_release')), findsOneWidget);
    expect(find.byKey(const ValueKey('chat-actions-chat_logs')), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('chat-actions-default_session')));
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.byKey(const ValueKey('chat-rename')), findsOneWidget);
    expect(find.byKey(const ValueKey('chat-delete')), findsNothing);
    // The button toggles its menu.
    await tester.tap(find.byKey(const ValueKey('chat-actions-default_session')));
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.byKey(const ValueKey('chat-rename')), findsNothing);

    await tester.tap(find.byKey(const ValueKey('chat-actions-chat_logs')));
    await tester.pump(const Duration(milliseconds: 300));
    await tester.tap(find.byKey(const ValueKey('chat-delete')));
    // The list hides the row once the pending-delete set reaches its stream.
    for (var i = 0; i < 5; i++) {
      await tester.pump(const Duration(milliseconds: 10));
    }

    expect(container.read(undoableDeletesProvider), contains(chatSessionUndoKey('chat_logs')));
    expect(container.read(activeConversationIdProvider), 'chat_release');
    expect(find.text('Summarise the logs'), findsNothing);
    expect(find.text(en.chatConversationDeleted), findsOneWidget);
    await tearDownTree(tester);
  });

  testWidgets('a pinned chat moves to its own section at the top', (tester) async {
    await pump(tester);
    expect(find.text(en.chatPinnedHeader), findsNothing);

    await tester.tap(find.byKey(const ValueKey('chat-actions-chat_release')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('chat-pin')));
    for (var i = 0; i < 5; i++) {
      await tester.pump(const Duration(milliseconds: 10));
    }

    expect(find.text(en.chatPinnedHeader), findsOneWidget);
    final pinnedHeader = tester.getTopLeft(find.text(en.chatPinnedHeader)).dy;
    final release = tester.getTopLeft(find.text('Plan the release')).dy;
    final sessionsHeader = tester.getTopLeft(find.text(en.chatsListEarlier)).dy;
    final logs = tester.getTopLeft(find.text('Summarise the logs')).dy;
    expect(pinnedHeader < release && release < sessionsHeader && sessionsHeader < logs, isTrue);
    await tearDownTree(tester);
  });

  testWidgets('a rename replaces the automatic title and is searchable', (tester) async {
    await pump(tester);
    await tester.tap(find.byKey(const ValueKey('chat-actions-chat_logs')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('chat-rename')));
    await tester.pumpAndSettle();

    expect(find.text(en.chatRenameTitle), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('chat-rename-field')).hitTestable().first, 'Incident review');
    await tester.tap(find.text(en.commonSave));
    await tester.pumpAndSettle();
    for (var i = 0; i < 5; i++) {
      await tester.pump(const Duration(milliseconds: 10));
    }

    expect(find.text('Incident review'), findsOneWidget);
    // The first message no longer names the chat; it is now the line under the new title.
    final row = find.byKey(const ValueKey('chat-row-chat_logs'));
    expect(find.descendant(of: row, matching: find.text('Summarise the logs')), findsOneWidget);
    expect(
      tester.getTopLeft(find.text('Incident review')).dy < tester.getTopLeft(find.text('Summarise the logs')).dy,
      isTrue,
    );

    await tester.enterText(find.byKey(const ValueKey('chat-sidebar-search')).hitTestable().first, 'incident');
    await tester.pump();
    expect(find.text('Incident review'), findsOneWidget);
    expect(find.text('Plan the release'), findsNothing);
    await tearDownTree(tester);
  });

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 5; i++) {
      await tester.pump(const Duration(milliseconds: 10));
    }
  }

  testWidgets('an archived chat leaves the list for a collapsed Archived section, and comes back', (tester) async {
    await pump(tester);
    await tester.tap(find.byKey(const ValueKey('chat-actions-chat_logs')));
    await tester.pump(const Duration(milliseconds: 300));
    await tester.tap(find.byKey(const ValueKey('chat-archive')));
    await settle(tester);

    expect(find.text(en.chatConversationArchived), findsOneWidget);
    expect(find.text('Summarise the logs'), findsNothing, reason: 'collapsed by default');
    expect(find.text(en.chatArchivedHeader(1)), findsOneWidget);
    expect(find.text('Plan the release'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('chat-archived-toggle')));
    await settle(tester);
    expect(find.text('Summarise the logs'), findsOneWidget);

    // Its menu offers Unarchive and no Pin.
    await tester.tap(find.byKey(const ValueKey('chat-actions-chat_logs')));
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.byKey(const ValueKey('chat-pin')), findsNothing);
    expect(find.text(en.chatUnarchive), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('chat-archive')));
    await settle(tester);

    expect(find.text(en.chatArchivedHeader(1)), findsNothing);
    expect(find.text('Summarise the logs'), findsOneWidget);
    await tearDownTree(tester);
  });

  testWidgets('a search also finds archived chats, without opening the section', (tester) async {
    await container.read(chatRepositoryProvider).setConversationArchived('chat_logs', true);
    await pump(tester);
    expect(find.text('Summarise the logs'), findsNothing);

    await tester.enterText(find.byKey(const ValueKey('chat-sidebar-search')).hitTestable().first, 'logs');
    await tester.pump();
    expect(find.text('Summarise the logs'), findsOneWidget);
    await tearDownTree(tester);
  });

  testWidgets('the routing row stays hidden while the server is reachable', (tester) async {
    await pump(tester);
    expect(find.text(en.chatRoutingHeader), findsNothing);
    await tearDownTree(tester);
  });

  /// An assistant reply in [conversation], written just now.
  Future<void> reply(String conversation, String content, {TurnMeta? meta}) => db.into(db.messages).insert(
        MessagesCompanion.insert(
          id: 'a-$conversation',
          conversationId: conversation,
          role: 'assistant',
          content: content,
          turnMetaJson: Value(meta?.encode()),
          createdAt: DateTime.now(),
        ),
      );

  testWidgets('chats that need the person, or failed or stopped, get their own sections with a status',
      (tester) async {
    for (final (i, (conv, text)) in [('chat_deploy', 'Deploy the site'), ('chat_tests', 'Run the tests')].indexed) {
      await db.into(db.messages).insert(MessagesCompanion.insert(
            id: 'v$i',
            conversationId: conv,
            role: 'user',
            content: text,
            createdAt: DateTime(2026, 12, 1, 13, i),
          ));
    }
    await reply('chat_release', 'Here is the plan.');
    await reply('chat_logs', 'Summary so', meta: const TurnMeta(interrupted: true));
    await reply('chat_deploy', '$kChatConnectionErrorPrefix: timed out');
    approvals.rows.add(const ServerApproval(
      approvalId: 'apr.1',
      tool: 'run_command',
      sessionId: 'chat_tests',
      turnId: 't1',
      expiresAt: null,
    ));
    await pump(tester);

    double top(Finder f) => tester.getTopLeft(f).dy;
    final attention = top(find.byKey(const ValueKey('chat-group-needs-attention')));
    final tests = top(find.text('Run the tests'));
    final failedHeader = top(find.byKey(const ValueKey('chat-group-failed')));
    final deploy = top(find.text('Deploy the site'));
    final logs = top(find.text('Summarise the logs'));
    // The finished chat replied just now, so it is under Today, below the status sections.
    final sessions = top(find.byKey(const ValueKey('chat-group-today')));
    final release = top(find.text('Plan the release'));
    expect(attention < tests && tests < failedHeader, isTrue);
    expect(failedHeader < deploy && failedHeader < logs, isTrue);
    expect(deploy < sessions && logs < sessions && sessions < release, isTrue);
    // Nothing is replying, so there is no Working section.
    expect(find.byKey(const ValueKey('chat-group-working')), findsNothing);

    // The status is said in words on each row; a finished chat carries none.
    expect(find.byKey(const ValueKey('chat-status-needs-attention')), findsOneWidget);
    expect(find.byKey(const ValueKey('chat-status-failed')), findsOneWidget);
    expect(find.byKey(const ValueKey('chat-status-stopped')), findsOneWidget);
    expect(find.text(en.chatStatusCompleted), findsNothing);
    await tearDownTree(tester);
  });

  testWidgets('a reply in progress puts its chat under Working', (tester) async {
    await reply('chat_logs', '');
    container.read(streamingMessagesProvider.notifier).start('chat_logs', 'a-chat_logs');
    await pump(tester);
    expect(find.byKey(const ValueKey('chat-group-working')), findsOneWidget);
    expect(find.byKey(const ValueKey('chat-status-working')), findsOneWidget);
    expect(
      tester.getTopLeft(find.text('Summarise the logs')).dy < tester.getTopLeft(find.text(en.chatsListEarlier)).dy,
      isTrue,
    );
    container.read(streamingMessagesProvider.notifier).finish('chat_logs', 'a-chat_logs');
    await tearDownTree(tester);
  });
}
