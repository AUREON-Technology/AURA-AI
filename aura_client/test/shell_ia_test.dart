import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/routing/router.dart';
import 'package:aura_client/core/routing/side_menu.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/core/database/database.dart' show ChatConversation;
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/chat_session_status.dart';
import 'package:aura_client/features/chat/data/chats_list_activity.dart';
import 'package:aura_client/features/chat/presentation/open_conversation.dart';
import 'package:aura_client/features/inbox/data/inbox_items.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

GoRouter _shellRouter(String initialLocation) => GoRouter(
      initialLocation: initialLocation,
      routes: [
        ShellRoute(
          builder: (context, state, child) => ShellLayout(child: child),
          routes: [
            GoRoute(path: '/chat', builder: (_, _) => const Text('Chat body')),
            GoRoute(
              path: '/engineer-history',
              builder: (_, _) => const Text('Engineer body'),
            ),
            GoRoute(path: '/settings', builder: (_, _) => const Text('Settings body')),
          ],
        ),
        // As in the app: Settings' old address.
        GoRoute(path: '/you', redirect: (_, state) => youRedirect(state.uri)),
      ],
    );

Widget _app(GoRouter router, {int waiting = 0, int unread = 0}) => ProviderScope(
      // ShellLayout now carries SyncAlertBanner, which reads the parked
      // outbox count from the database. Left to the real provider that opens
      // sqlite and leaves a pending timer behind, which fails this test at
      // teardown; this test is about shell IA, so the count is stubbed —
      // same reason overflow_layout_test stubs it for ChatHeader.
      overrides: [
        parkedOutboxCountProvider.overrideWith((ref) => Stream.value(0)),
        // What the side menu reads: its Recents and the profile row.
        conversationsStreamProvider.overrideWith((ref) => Stream.value(const ['s1'])),
        conversationTitlesProvider.overrideWith((ref) => Stream.value(const {'s1': 'First chat'})),
        conversationSettingsProvider.overrideWith((ref) => Stream.value(const <String, ChatConversation>{})),
        codeConversationIdsProvider.overrideWithValue(const {}),
        authProvider.overrideWith(_SignedIn.new),
        chatsListActivityProvider.overrideWith((ref) => Stream.value(const <String, ChatActivity>{})),
        chatSessionStatusesProvider.overrideWithValue(const {}),
        // What waits, and the updates: read from the chats, the Code lists and the server.
        inboxBadgeCountProvider.overrideWithValue(waiting),
        needsYouItemsProvider.overrideWithValue([
          for (var i = 1; i <= waiting; i++)
            InboxItem(kind: InboxItemKind.build, title: 'Build $i', detail: '', route: '/engineer-tasks/$i'),
        ]),
        serverInboxProvider.overrideWith((ref) async => ServerInbox(items: const [], unread: unread)),
      ],
      child: MaterialApp.router(
        theme: AuraThemeV2.light,
        darkTheme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    );

final _en = lookupAppLocalizations(const Locale('en'));

class _SignedIn extends AuthNotifier {
  @override
  Future<UserProfile?> build() async => UserProfile(id: 'u1', email: 'sam@example.com', displayName: 'Sam');
}

/// Opens the phone shell's side menu. Only the destinations' own pages carry its button, and
/// these test pages are bare text, so this opens it the way the button does.
Future<void> _openSideMenu(WidgetTester tester) async {
  tester.state<ScaffoldState>(find.byType(Scaffold).first).openDrawer();
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('mobile shell: the side menu offers Code, Tasks and Library, the chats and the bell, not Today or Life Hub',
      (tester) async {
    tester.view.physicalSize = const Size(400, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);

    await tester.pumpWidget(_app(_shellRouter('/chat')));
    await tester.pumpAndSettle();
    // The bottom bar is gone on a phone (navy redesign, plan decision 2).
    expect(find.byType(NavigationBar), findsNothing);
    expect(find.byType(NavigationRail), findsNothing);

    await _openSideMenu(tester);
    for (final label in ['Search', 'New chat', 'Code', 'Tasks', 'Library', 'First chat']) {
      expect(find.text(label), findsOneWidget, reason: label);
    }
    expect(find.byKey(const ValueKey('side-menu-inbox')), findsOneWidget);
    // The five places of 2026-12-13 are three (simpler app, step 2).
    for (final label in ['Inbox', 'Chats', 'Plan', 'Projects']) {
      expect(find.text(label), findsNothing, reason: label);
    }
    expect(find.text('Copilot'), findsNothing);
    expect(find.text('Engineer'), findsNothing);
    expect(find.text('Today'), findsNothing);
    expect(find.text('Life Hub'), findsNothing);
    expect(find.text('Desktop IDE'), findsNothing);
  });

  testWidgets('Windows shell exposes only the Desktop IDE and You', (tester) async {
    tester.view.physicalSize = const Size(400, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);

    // Foundation debug variables must be restored inside the test body.
    debugDefaultTargetPlatformOverride = TargetPlatform.windows;
    try {
      await tester.pumpWidget(_app(_shellRouter('/you')));
      await tester.pumpAndSettle();

      // The desktop app keeps its two tabs, as a bottom bar at this width, and no side menu.
      expect(find.byType(NavigationBar), findsOneWidget);
      expect(find.byType(Drawer), findsNothing);
      expect(find.text('Desktop IDE'), findsOneWidget);
      expect(find.text('You'), findsOneWidget);
      expect(find.text('Copilot'), findsNothing);
      expect(find.text('Engineer'), findsNothing);
      expect(find.text('Today'), findsNothing);
      expect(find.text('Life Hub'), findsNothing);
    } finally {
      debugDefaultTargetPlatformOverride = null;
    }
  });

  testWidgets('the side menu fits a 360px phone, in the panel colour, with the open place marked', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(360, 640);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);

    await tester.pumpWidget(_app(_shellRouter('/engineer-history')));
    await tester.pumpAndSettle();
    await _openSideMenu(tester);

    expect(tester.takeException(), isNull);
    final menu = find.byKey(const ValueKey('side-menu'));
    final palette = AuraPalette.of(tester.element(menu));
    expect(tester.widget<Drawer>(menu).backgroundColor, palette.panel);
    final rect = tester.getRect(menu);
    expect(rect.left, 0);
    expect(rect.right, lessThan(360));
    for (final name in ['search', 'inbox', 'new-chat', 'code', 'tasks', 'library', 'profile']) {
      final item = tester.getRect(find.byKey(ValueKey('side-menu-$name')));
      expect(item.left, greaterThanOrEqualTo(rect.left), reason: name);
      expect(item.right, lessThanOrEqualTo(rect.right), reason: name);
      expect(item.bottom, lessThanOrEqualTo(640), reason: name);
    }
    expect(tester.widget<SideMenuItem>(find.byKey(const ValueKey('side-menu-code'))).selected, isTrue);
    expect(tester.widget<SideMenuItem>(find.byKey(const ValueKey('side-menu-tasks'))).selected, isFalse);
  });

  testWidgets('a wide window keeps the rail: Chats, Code, Tasks, Library, Notifications and Settings', (tester) async {
    tester.view.physicalSize = const Size(1200, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);

    await tester.pumpWidget(_app(_shellRouter('/settings')));
    await tester.pumpAndSettle();

    expect(find.byType(NavigationRail), findsOneWidget);
    expect(find.byType(Drawer), findsNothing);
    final rail = find.byType(NavigationRail);
    for (final label in [
      _en.sideMenuChats,
      _en.sideMenuCode,
      _en.sideMenuTasks,
      _en.sideMenuLibrary,
      _en.sideMenuInbox,
      _en.sideMenuSettings,
    ]) {
      expect(find.descendant(of: rail, matching: find.text(label)), findsOneWidget, reason: label);
    }
    expect(find.descendant(of: rail, matching: find.text('Copilot')), findsNothing);
    expect(find.descendant(of: rail, matching: find.text('You')), findsNothing);
    expect(tester.widget<NavigationRail>(rail).destinations, hasLength(6));
    expect(tester.widget<NavigationRail>(rail).selectedIndex, 5);
  });

  testWidgets('Ctrl+2 still opens Code and Ctrl+/ shows the shortcut reference', (tester) async {
    tester.view.physicalSize = const Size(1200, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);

    await tester.pumpWidget(_app(_shellRouter('/chat')));
    await tester.pumpAndSettle();
    expect(find.text('Chat body'), findsOneWidget);

    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.digit2);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    expect(find.text('Engineer body'), findsOneWidget);

    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.slash);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('shortcut-reference')), findsOneWidget);
  });

  testWidgets('Notifications counts what waits, on the rail and on the bell of the side menu', (tester) async {
    tester.view.physicalSize = const Size(1200, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);

    await tester.pumpWidget(_app(_shellRouter('/chat'), waiting: 3));
    await tester.pumpAndSettle();
    final badge = find.byKey(const ValueKey('rail-inbox-count'));
    expect(badge, findsOneWidget);
    expect(find.descendant(of: badge, matching: find.text('3')), findsOneWidget);

    tester.view.physicalSize = const Size(400, 800);
    await tester.pumpAndSettle();
    await _openSideMenu(tester);
    final bell = find.byKey(const ValueKey('side-menu-inbox-count'));
    expect(find.descendant(of: bell, matching: find.text('3')), findsOneWidget);
  });

  testWidgets('unread news alone is a dot without a number', (tester) async {
    tester.view.physicalSize = const Size(1200, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);

    await tester.pumpWidget(_app(_shellRouter('/chat'), unread: 2));
    await tester.pumpAndSettle();
    expect(tester.widget<Badge>(find.byKey(const ValueKey('rail-inbox-count'))).label, isNull);
  });

  testWidgets('nothing waiting: no count on Notifications', (tester) async {
    tester.view.physicalSize = const Size(1200, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);

    await tester.pumpWidget(_app(_shellRouter('/chat')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('rail-inbox-count')), findsNothing);
  });
}
