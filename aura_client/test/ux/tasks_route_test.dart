/// Tasks came back for this release (owner decision F-8, 2026-12-10). Copilot's `add_task` still
/// runs (`pending_action_types.dart`), so a task it saves needs a page the person can reach: the
/// phone side menu, the wide window's rail shortcut and Settings all open `/tasks`, and the command
/// palette's task results go there instead of the hidden Life Hub. These drive the app's real
/// router, signed in, with an in-memory database.
library;

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/routing/router.dart';
import 'package:aura_client/core/routing/side_menu.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/features/tasks/presentation/tasks_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import '../desktop/ide_app_harness.dart';

const _phone = Size(400, 860);

final _en = lookupAppLocalizations(const Locale('en'));

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final app = IdeAppHarness()..register();

  Future<void> insertTask(String id, String title) => app.db.into(app.db.tasks).insert(TasksCompanion.insert(
        id: id,
        title: title,
        priority: 'medium',
        isCompleted: false,
        category: 'personal',
        createdAt: DateTime(2026, 12, 13),
      ));

  group('which builds route the Tasks page', () {
    Future<String?> redirect(String location, {required bool desktop}) =>
        resolveAppRedirect(isLoggedIn: true, onboarded: true, location: location, desktop: desktop);

    test('the phone and web app show it', () async {
      expect(await redirect('/tasks', desktop: false), isNull);
    });

    test('the desktop app, which has no Copilot, sends it to the IDE', () async {
      expect(await redirect('/tasks', desktop: true), '/ide');
    });

    test('the calendar still has no page: its old link lands on Chats', () async {
      expect(await redirect('/life', desktop: false), '/chat');
    });
  });

  testWidgets('phone: the side menu opens Tasks, marks it, and the saved task is listed', (tester) async {
    await tester.runAsync(() => insertTask('t1', 'Call the bank'));
    await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
      await tester.tap(find.byKey(SideMenuButton.buttonKey).first);
      await settle(tester);
      expect(find.text(_en.sideMenuTasks), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('side-menu-tasks')));
      await settle(tester);
      expect(location(router), '/tasks');
      expect(find.byType(TasksPage), findsOneWidget);
      expect(find.text('Call the bank'), findsOneWidget);
      // Reached with go: the slim bar gives it the way back to the menu.
      expect(find.byKey(const ValueKey('side-menu-fallback-bar')), findsOneWidget);
      // Like Knowledge, the page has no floating button of its own, so Ask Copilot shows.
      expect(ShellLayout.hasOwnFloatingButton('/tasks'), isFalse);
      expect(find.byTooltip(_en.coreAskCopilotTooltip), findsOneWidget);

      await tester.tap(find.byKey(SideMenuButton.buttonKey).first);
      await settle(tester);
      expect(tester.widget<SideMenuItem>(find.byKey(const ValueKey('side-menu-tasks'))).selected, isTrue);
      expect(tester.widget<SideMenuItem>(find.byKey(const ValueKey('side-menu-chats'))).selected, isFalse);
      expect(tester.takeException(), isNull);
    });
  });

  testWidgets('wide window: the rail shortcut and the Settings row both open Tasks', (tester) async {
    // Tall enough that the Settings list shows the Tasks row without scrolling.
    await app.withApp(tester, TargetPlatform.android, size: const Size(1400, 1600), (router, container) async {
      router.go('/settings');
      await settle(tester);
      final rail = find.byType(NavigationRail);
      final shortcut = find.descendant(of: rail, matching: find.text(_en.sideMenuTasks));
      await tester.ensureVisible(shortcut);
      await settle(tester);
      await tester.tap(shortcut);
      await settle(tester);
      expect(location(router), '/tasks');
      expect(find.byType(TasksPage), findsOneWidget);
      // Tasks is one of the pages under Settings, as Projects and Goals are.
      expect(tester.widget<NavigationRail>(rail).selectedIndex, 2);

      router.go('/settings');
      await settle(tester);
      await tester.ensureVisible(find.byKey(const Key('tasks-tile')));
      await tester.tap(find.byKey(const Key('tasks-tile')));
      await settle(tester);
      expect(location(router), '/tasks');
      expect(find.byType(TasksPage), findsOneWidget);
      tester.takeException();
    });
  });

  testWidgets('the command palette finds a task and opens Tasks; calendar events are not offered',
      (tester) async {
    await tester.runAsync(() async {
      await insertTask('t1', 'Water the plants');
      await app.db.into(app.db.calendarEvents).insert(CalendarEventsCompanion.insert(
            id: 'e1',
            title: 'Plants fair',
            startTime: DateTime(2026, 12, 14, 10),
            endTime: DateTime(2026, 12, 14, 11),
            isAllDay: false,
            createdAt: DateTime(2026, 12, 13),
          ));
    });
    await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyK);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await settle(tester);
      final field = find.descendant(of: find.byType(Dialog), matching: find.byType(TextField));
      expect(field, findsOneWidget);

      await tester.enterText(field, 'plants');
      await settle(tester);
      expect(find.text('Water the plants'), findsOneWidget);
      expect(find.text('Plants fair'), findsNothing);
      expect(find.text(_en.lifeHubFilterCalendar.toUpperCase()), findsNothing);

      await tester.tap(find.text('Water the plants'));
      await settle(tester);
      expect(location(router), '/tasks');
      expect(find.byType(TasksPage), findsOneWidget);
      tester.takeException();
    });
  });

  testWidgets('the command palette lists Tasks among its destinations', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyK);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await settle(tester);
      final field = find.descendant(of: find.byType(Dialog), matching: find.byType(TextField));
      await tester.enterText(field, _en.sideMenuTasks);
      await settle(tester);
      // The typed query is text too, so find the destination by its icon.
      final entry = find.descendant(of: find.byType(Dialog), matching: find.byIcon(Icons.task_alt));
      expect(entry, findsOneWidget);

      await tester.tap(entry);
      await settle(tester);
      expect(location(router), '/tasks');
      tester.takeException();
    });
  });
}
