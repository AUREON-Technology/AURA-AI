/// The phone side menu (navy redesign, PR 4; docs/plans/client-navy-redesign_plan.md decision 2):
/// on a phone it replaces the bottom bar. These drive the app's real router on Android at phone
/// width, so a destination that is not routed, or a page with no way back to the menu, shows up as
/// what a person would see.
library;

import 'package:aura_client/core/database/database.dart' show ChatConversation;
import 'package:aura_client/core/routing/router.dart';
import 'package:aura_client/core/routing/side_menu.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/presentation/open_conversation.dart';
import 'package:aura_client/features/chat/presentation/widgets/chats_list_view.dart';
import 'package:aura_client/features/engineering/presentation/engineer_session_page.dart';
import 'package:aura_client/features/inbox/data/inbox_items.dart';
import 'package:aura_client/features/settings/presentation/settings_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../desktop/ide_app_harness.dart';

const _phone = Size(400, 860);

final _en = lookupAppLocalizations(const Locale('en'));
final _ar = lookupAppLocalizations(const Locale('ar'));

/// Twelve conversations, newest first; the third is archived.
final _sessions = [for (var i = 1; i <= 12; i++) 'session_$i'];
final _recentsOverrides = [
  conversationsStreamProvider.overrideWith((ref) => Stream.value(_sessions)),
  conversationTitlesProvider.overrideWith(
    (ref) => Stream.value({for (final s in _sessions) s: 'Title of $s'}),
  ),
  conversationSettingsProvider.overrideWith(
    (ref) => Stream.value({
      'session_3': const ChatConversation(id: 'c3', conversationId: 'session_3', pinned: false, archived: true),
    }),
  ),
];

String _uri(GoRouter router) => router.routerDelegate.currentConfiguration.uri.toString();

Finder _row(String session) => find.byKey(ValueKey('chat-row-$session'));

Finder _item(String name) => find.byKey(ValueKey('side-menu-$name'));

bool _selected(WidgetTester tester, String name) => tester.widget<SideMenuItem>(_item(name)).selected;

Future<void> _openMenu(WidgetTester tester) async {
  await tester.tap(find.byKey(SideMenuButton.buttonKey).first);
  await settle(tester);
  expect(find.byKey(const ValueKey('side-menu')), findsOneWidget);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final app = IdeAppHarness()..register();

  testWidgets('a phone has no bottom bar and no rail; the menu button opens the side menu', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
      expect(location(router), '/chat');
      expect(find.byType(NavigationBar), findsNothing);
      expect(find.byType(NavigationRail), findsNothing);

      await _openMenu(tester);
      for (final label in [
        _en.sideMenuSearch,
        _en.sideMenuNewChat,
        _en.sideMenuCode,
        _en.sideMenuTasks,
        _en.sideMenuLibrary,
      ]) {
        expect(find.text(label), findsOneWidget, reason: label);
      }
      expect(_item('inbox'), findsOneWidget);
      // Three places (simpler app, step 2): the chats are the menu's own list, the Inbox its bell.
      expect(_item('chats'), findsNothing);
      expect(_item('projects'), findsNothing);
      expect(find.text(_en.chatNeedsAttentionHeader), findsNothing, reason: 'nothing waits');
      // The chat page's own drawer of chats is gone.
      expect(find.byType(Drawer), findsOneWidget);
      // The profile row: the signed-in person's initial and name.
      expect(find.descendant(of: _item('profile'), matching: find.text('A')), findsWidgets);
      expect(tester.takeException(), isNull);
    });
  });

  testWidgets('each item opens its page and marks itself; the profile row opens Settings', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
      for (final (name, path) in [
        ('code', '/engineer-history'),
        ('plan', '/planner'),
        ('library', '/library'),
      ]) {
        await _openMenu(tester);
        await tester.tap(_item(name));
        await settle(tester);
        expect(location(router), path, reason: name);
        // The menu closed, and the page has the button to open it again.
        expect(find.byKey(const ValueKey('side-menu')), findsNothing, reason: name);
        await _openMenu(tester);
        expect(_selected(tester, name), isTrue, reason: name);
        for (final other in {'code', 'plan', 'library'}.difference({name})) {
          expect(_selected(tester, other), isFalse, reason: '$name: $other');
        }
        Scaffold.of(tester.element(_item(name))).closeDrawer();
        await settle(tester);
      }

      await _openMenu(tester);
      await tester.tap(_item('profile'));
      await settle(tester);
      expect(location(router), '/settings');
      expect(find.byType(SettingsPage), findsOneWidget);
      expect(find.text(_en.settingsPageTitle), findsOneWidget);
      // Settings is a destination too: its own AppBar carries the menu button, no extra bar.
      expect(find.byKey(SideMenuButton.buttonKey), findsOneWidget);
      expect(find.byKey(const ValueKey('side-menu-fallback-bar')), findsNothing);
      tester.takeException();
    });
  });

  testWidgets('every chat is in the menu, the archive folded, and a tap opens one', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: const Size(400, 1600), overrides: _recentsOverrides,
        (router, container) async {
      await _openMenu(tester);
      for (final s in _sessions) {
        expect(_row(s), s == 'session_3' ? findsNothing : findsOneWidget, reason: s);
      }
      await tester.tap(find.byKey(const ValueKey('chat-archived-toggle')));
      await settle(tester);
      expect(_row('session_3'), findsOneWidget);

      await tester.tap(_row('session_2'));
      await settle(tester);
      expect(location(router), '/chat');
      expect(container.read(activeConversationIdProvider), 'session_2');
      expect(find.byKey(const ValueKey('side-menu')), findsNothing);

      // The chat that is open is marked, here only while the chat page is.
      await _openMenu(tester);
      expect(tester.widget<ChatsListRow>(_row('session_2')).selected, isTrue);
      expect(tester.widget<ChatsListRow>(_row('session_1')).selected, isFalse);
      tester.takeException();
    });
  });

  testWidgets('a long press opens the chat\'s menu: rename, pin, export, archive and delete', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: _phone, overrides: _recentsOverrides,
        (router, container) async {
      await _openMenu(tester);
      expect(find.byKey(const ValueKey('chat-actions-session_1')), findsNothing, reason: 'no button on a row');
      await tester.longPress(_row('session_1'));
      await settle(tester);
      for (final name in ['rename', 'pin', 'export', 'archive', 'delete']) {
        expect(find.byKey(ValueKey('chat-$name')), findsOneWidget, reason: name);
      }
      // A developer's tool; the phone app does not offer it.
      expect(find.byKey(const ValueKey('chat-checkpoint')), findsNothing);

      // The delete waits for Undo, which the menu must not cover.
      await tester.tap(find.byKey(const ValueKey('chat-delete')));
      await settle(tester);
      expect(find.byKey(const ValueKey('side-menu')), findsNothing);
      expect(container.read(undoableDeletesProvider), {chatSessionUndoKey('session_1')});
      await tester.tap(find.text(_en.commonUndo));
      await settle(tester);
      expect(container.read(undoableDeletesProvider), isEmpty);
      tester.takeException();
    });
  });

  testWidgets('what waits comes first, each thing once, with a way to the rest', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: const Size(400, 1600), overrides: [
      ..._recentsOverrides,
      needsYouItemsProvider.overrideWithValue([
        const InboxItem(
          kind: InboxItemKind.chat,
          title: 'Title of session_4',
          detail: 'send_email',
          route: null,
          conversationId: 'session_4',
          chatId: 'session_4',
        ),
        for (var i = 1; i <= 3; i++)
          InboxItem(kind: InboxItemKind.build, title: 'Build $i', detail: '', route: '/engineer-tasks/$i'),
      ]),
    ], (router, container) async {
      await _openMenu(tester);
      expect(find.text(_en.chatNeedsAttentionHeader), findsOneWidget);
      expect(find.byKey(const ValueKey('side-menu-waiting-0')), findsOneWidget);
      expect(_row('session_4'), findsNothing, reason: 'it is listed once, under Needs you');
      expect(find.text('Build 3'), findsNothing);
      expect(find.text(_en.sideMenuWaitingAll(4)), findsOneWidget);
      expect(
        tester.getTopLeft(find.text(_en.chatNeedsAttentionHeader)).dy,
        lessThan(tester.getTopLeft(_row('session_1')).dy),
      );
      // The bell counts the same four.
      expect(
        find.descendant(of: find.byKey(const ValueKey('side-menu-inbox-count')), matching: find.text('4')),
        findsOneWidget,
      );

      await tester.tap(find.byKey(const ValueKey('side-menu-waiting-0')));
      await settle(tester);
      expect(container.read(activeConversationIdProvider), 'session_4');

      await _openMenu(tester);
      await tester.tap(find.byKey(const ValueKey('side-menu-waiting-all')));
      await settle(tester);
      expect(location(router), '/inbox');
      // Stacked over the chat, so Back returns to it.
      expect(find.byType(BackButton), findsOneWidget);
      await tester.tap(find.byType(BackButton));
      await settle(tester);
      expect(location(router), '/chat');
      tester.takeException();
    });
  });

  testWidgets('the menu button carries a dot while something waits', (tester) async {
    for (final (waiting, shown) in [(0, false), (2, true)]) {
      await app.withApp(tester, TargetPlatform.android, size: _phone, overrides: [
        inboxBadgeCountProvider.overrideWithValue(waiting),
      ], (router, container) async {
        final dot = tester.widget<Badge>(find.byKey(const ValueKey('side-menu-button-dot')).first);
        expect(dot.isLabelVisible, shown, reason: '$waiting');
        tester.takeException();
      });
    }
  });

  testWidgets('a Code session among the chats is marked and opens on its Code page, not as a chat', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: _phone, overrides: [
      ..._recentsOverrides,
      codeConversationIdsProvider.overrideWithValue(const {'session_2'}),
    ], (router, container) async {
      final before = container.read(activeConversationIdProvider);
      await _openMenu(tester);
      expect(find.descendant(of: _row('session_2'), matching: find.byIcon(Icons.code)), findsOneWidget);
      expect(find.descendant(of: _row('session_1'), matching: find.byIcon(Icons.code)), findsNothing);
      await tester.tap(_row('session_2'));
      await settle(tester);
      expect(find.byType(EngineerSessionPage), findsOneWidget);
      expect(container.read(activeConversationIdProvider), before, reason: 'the open chat is not this one');
      tester.takeException();
    });
  });

  testWidgets('New chat starts a fresh conversation on the Chats page', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
      router.go('/engineer-history');
      await settle(tester);
      final before = container.read(activeConversationIdProvider);

      await _openMenu(tester);
      await tester.tap(_item('new-chat'));
      await settle(tester);
      expect(location(router), '/chat');
      expect(container.read(activeConversationIdProvider), isNot(before));
    });
  });

  testWidgets('a page reached with go gets a bar with the menu button; a pushed page keeps its back arrow',
      (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
      // Chats' Memory button and the command palette open pages this way.
      router.go('/appearance');
      await settle(tester);
      expect(find.byKey(const ValueKey('side-menu-fallback-bar')), findsOneWidget);
      await _openMenu(tester);

      Scaffold.of(tester.element(_item('code'))).closeDrawer();
      await settle(tester);
      router.go('/settings');
      await settle(tester);
      await tester.tap(find.text(_en.appearanceTitle).first);
      await settle(tester);
      expect(location(router), '/appearance');
      expect(find.byType(BackButton), findsOneWidget);
      expect(find.byKey(SideMenuButton.buttonKey), findsNothing);
      expect(find.byKey(const ValueKey('side-menu-fallback-bar')), findsNothing);

      await tester.tap(find.byType(BackButton));
      await settle(tester);
      expect(location(router), '/settings');
    });
  });

  testWidgets('/you, the old address of Settings, opens /settings with its query', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
      router.go('/you');
      await settle(tester);
      expect(_uri(router), '/settings');
      expect(find.byType(SettingsPage), findsOneWidget);

      router.go('/you?from=you');
      await settle(tester);
      expect(_uri(router), '/settings?from=you');
      tester.takeException();
    });
  });

  test('youRedirect keeps the query and nothing else', () {
    expect(youRedirect(Uri.parse('/you')), '/settings');
    expect(youRedirect(Uri.parse('/you?from=you&tab=2')), '/settings?from=you&tab=2');
  });

  testWidgets('Ctrl+1, Ctrl+2 and Ctrl+3 still open Chats, Code and Settings on a phone', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
      for (final (key, path) in [
        (LogicalKeyboardKey.digit2, '/engineer-history'),
        (LogicalKeyboardKey.digit3, '/settings'),
        (LogicalKeyboardKey.digit1, '/chat'),
      ]) {
        await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
        await tester.sendKeyEvent(key);
        await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
        await settle(tester);
        expect(location(router), path);
      }
      tester.takeException();
    });
  });

  testWidgets('a page Plan or Library gathers marks its menu item; an old address opens its tab', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
      for (final (address, item, landing) in [
        ('/tasks', 'plan', '/planner?tab=tasks'),
        ('/goals', 'plan', '/planner?tab=goals'),
        ('/projects', 'plan', '/planner?tab=projects'),
        ('/memory', 'library', '/library?tab=memory'),
        ('/knowledge', 'library', '/library?tab=knowledge'),
        ('/skills', 'library', '/library?tab=skills'),
        ('/custom-agents', 'library', '/library?tab=agents'),
        ('/tools', 'library', '/library?tab=tools'),
      ]) {
        router.go(address);
        await settle(tester);
        expect(_uri(router), landing, reason: address);
        tester.state<ScaffoldState>(find.byType(Scaffold).first).openDrawer();
        await settle(tester);
        expect(_selected(tester, item), isTrue, reason: address);
        Scaffold.of(tester.element(_item(item))).closeDrawer();
        await settle(tester);
      }
      tester.takeException();
    });
  });

  testWidgets('Arabic: the side menu opens from the right, in Arabic', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: _phone, locale: const Locale('ar'),
        (router, container) async {
      await _openMenu(tester);
      final menu = tester.getRect(find.byKey(const ValueKey('side-menu')));
      expect(menu.right, _phone.width);
      expect(menu.left, greaterThan(0));
      expect(Directionality.of(tester.element(_item('code'))), TextDirection.rtl);
      for (final label in [
        _ar.sideMenuSearch,
        _ar.sideMenuNewChat,
        _ar.sideMenuCode,
        _ar.sideMenuTasks,
        _ar.sideMenuLibrary,
      ]) {
        expect(find.text(label), findsOneWidget, reason: label);
      }
      // Each item's icon is on its right, before its label in reading order.
      final icon = tester.getCenter(find.descendant(of: _item('code'), matching: find.byIcon(Icons.code)));
      final label = tester.getCenter(find.text(_ar.sideMenuCode));
      expect(icon.dx, greaterThan(label.dx));

      await tester.tap(_item('code'));
      await settle(tester);
      expect(location(router), '/engineer-history');
      expect(tester.takeException(), isNull);
    });
  });
}
