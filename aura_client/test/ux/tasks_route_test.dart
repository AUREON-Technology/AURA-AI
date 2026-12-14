/// Tasks came back for this release (owner decision F-8, 2026-12-10). Copilot's `add_task` still
/// runs (`pending_action_types.dart`), so a task it saves needs a page the person can reach. Since
/// the simpler app layout (2026-12-13) that is Plan's Tasks tab (`/planner?tab=tasks`): the phone
/// side menu and the rail open Plan, `/tasks` opens its Tasks tab, and the command palette's task
/// results go there instead of the hidden Life Hub. These drive the app's real router, signed in,
/// with an in-memory database.
library;

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/routing/router.dart';
import 'package:aura_client/core/routing/side_menu.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/features/hubs/presentation/plan_hub_page.dart';
import 'package:aura_client/features/tasks/presentation/tasks_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../desktop/ide_app_harness.dart';

const _phone = Size(400, 860);

final _en = lookupAppLocalizations(const Locale('en'));

String _uri(GoRouter router) => router.routerDelegate.currentConfiguration.uri.toString();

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

    test('the phone and web app show it (its own address opens Plan\'s Tasks tab)', () async {
      expect(await redirect('/tasks', desktop: false), isNull);
      expect(await redirect('/planner', desktop: false), isNull);
      expect(hubTabRedirect(PlannerHubPage.path, 'tasks', desktop: false), '/planner?tab=tasks');
    });

    test('the desktop app, which has no Copilot, sends it to the IDE', () async {
      expect(await redirect('/tasks', desktop: true), '/ide');
    });

    test('the calendar still has no page: its old link lands on Chats', () async {
      expect(await redirect('/life', desktop: false), '/chat');
    });
  });

  testWidgets('phone: the side menu opens Plan on Tasks, marks it, and the saved task is listed', (tester) async {
    await tester.runAsync(() => insertTask('t1', 'Call the bank'));
    await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
      await tester.tap(find.byKey(SideMenuButton.buttonKey).first);
      await settle(tester);
      expect(find.text(_en.sideMenuPlan), findsOneWidget);
      expect(find.byKey(const ValueKey('side-menu-tasks')), findsNothing);

      await tester.tap(find.byKey(const ValueKey('side-menu-plan')));
      await settle(tester);
      expect(location(router), PlannerHubPage.path);
      expect(find.byType(PlannerHubPage), findsOneWidget);
      expect(find.byType(TasksPage), findsOneWidget);
      expect(find.text('Call the bank'), findsOneWidget);
      // Plan is a menu destination: its own bar carries the menu button, no fallback bar.
      expect(find.byKey(const ValueKey('side-menu-fallback-bar')), findsNothing);
      // Tasks no longer greets the person or signs them out; Sign out is in Settings > Account.
      expect(find.byIcon(Icons.logout), findsNothing);
      // Like Knowledge, the page has no floating button of its own, so Ask Copilot shows.
      expect(ShellLayout.hasOwnFloatingButton(PlannerHubPage.path), isFalse);
      expect(find.byTooltip(_en.coreAskCopilotTooltip), findsOneWidget);

      await tester.tap(find.byKey(SideMenuButton.buttonKey).first);
      await settle(tester);
      expect(tester.widget<SideMenuItem>(find.byKey(const ValueKey('side-menu-plan'))).selected, isTrue);
      expect(tester.widget<SideMenuItem>(find.byKey(const ValueKey('side-menu-chats'))).selected, isFalse);
      expect(tester.takeException(), isNull);
    });
  });

  testWidgets('Plan\'s tabs: Tasks, Goals and Projects, each by its old address too', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
      for (final (address, tab) in [('/goals', 'goals'), ('/projects', 'projects'), ('/tasks', 'tasks')]) {
        router.go(address);
        await settle(tester);
        expect(_uri(router), '/planner?tab=$tab', reason: address);
        expect(find.byKey(ValueKey('hub-body-$tab')), findsOneWidget, reason: address);
      }
      for (final tab in ['tasks', 'goals', 'projects']) {
        expect(find.byKey(ValueKey('hub-tab-$tab')), findsOneWidget, reason: tab);
      }
      // A tap on a tab shows it without leaving Plan.
      await tester.tap(find.byKey(const ValueKey('hub-tab-goals')));
      await settle(tester);
      expect(find.byKey(const ValueKey('hub-body-goals')), findsOneWidget);
      expect(location(router), PlannerHubPage.path);
      tester.takeException();
    });
  });

  testWidgets('wide window: the rail opens Plan and marks it; /tasks opens its Tasks tab', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: const Size(1400, 1600), (router, container) async {
      router.go('/settings');
      await settle(tester);
      final rail = find.byType(NavigationRail);
      final plan = find.descendant(of: rail, matching: find.text(_en.sideMenuPlan));
      await tester.ensureVisible(plan);
      await settle(tester);
      await tester.tap(plan);
      await settle(tester);
      expect(location(router), PlannerHubPage.path);
      expect(find.byType(TasksPage), findsOneWidget);
      expect(tester.widget<NavigationRail>(rail).selectedIndex, 3);
      // The rail's old shortcuts under Settings are gone: Plan and Library are destinations.
      expect(find.descendant(of: rail, matching: find.text(_en.sideMenuTasks)), findsNothing);

      router.go('/tasks');
      await settle(tester);
      expect(_uri(router), '/planner?tab=tasks');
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
      expect(_uri(router), '/planner?tab=tasks');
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
      expect(_uri(router), '/planner?tab=tasks');
      tester.takeException();
    });
  });
}
