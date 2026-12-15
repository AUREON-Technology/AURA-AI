import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/routing/router.dart' show hubTabRedirect;
import 'package:aura_client/features/hubs/presentation/plan_hub_page.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/settings/presentation/settings_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

/// UX-15: Projects, Goals and the notification bell were only reachable from screens no route shows
/// any more (the Life tab and the old home page). The owner chose to reconnect them, and the You
/// screen became their way in. Since the simpler app layout (2026-12-13) Projects and Goals are
/// tabs of Plan, and the notifications are the Inbox's, on every build but the desktop app, whose
/// You keeps the bell.
Future<void> _pumpYou(WidgetTester tester, {int unread = 0}) async {
  final router = GoRouter(
    initialLocation: '/you',
    routes: [
      GoRoute(path: '/you', builder: (_, _) => const SettingsPage()),
      GoRoute(path: '/projects', builder: (_, _) => const Scaffold(body: Text('projects page'))),
      GoRoute(path: '/goals', builder: (_, _) => const Scaffold(body: Text('goals page'))),
    ],
  );
  await tester.binding.setSurfaceSize(const Size(420, 2400));
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await tester.pumpWidget(
    ProviderScope(
      overrides: [unreadNotificationCountProvider.overrideWithValue(unread)],
      child: MaterialApp.router(
        theme: AuraThemeV2.light,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  test('Projects and Goals open as tabs of Plan, by their old addresses', () {
    expect(hubTabRedirect(PlannerHubPage.path, 'projects', desktop: false), '/planner?tab=projects');
    expect(hubTabRedirect(PlannerHubPage.path, 'goals', desktop: false), '/planner?tab=goals');
    expect(PlannerHubPage.tabIds, ['tasks', 'goals', 'projects']);
  });

  testWidgets('Settings no longer lists Projects, Goals or the bell: Plan and the Inbox have them',
      (tester) async {
    await _pumpYou(tester, unread: 3);
    expect(find.byKey(const Key('projects-tile')), findsNothing);
    expect(find.byKey(const Key('goals-tile')), findsNothing);
    expect(find.byType(NotificationBellIcon), findsNothing);
  });

  testWidgets('the desktop app keeps the bell on You, with the unread count', (tester) async {
    debugDefaultTargetPlatformOverride = TargetPlatform.windows;
    try {
      await _pumpYou(tester, unread: 3);
      expect(find.byType(NotificationBellIcon), findsOneWidget);
      expect(find.text('3'), findsOneWidget);
    } finally {
      debugDefaultTargetPlatformOverride = null;
    }
  });

  testWidgets('the desktop app: with nothing unread the bell shows no count', (tester) async {
    debugDefaultTargetPlatformOverride = TargetPlatform.windows;
    try {
      await _pumpYou(tester);
      expect(find.byType(NotificationBellIcon), findsOneWidget);
      expect(
        find.descendant(of: find.byType(NotificationBellIcon), matching: find.byType(Text)),
        findsNothing,
      );
    } finally {
      debugDefaultTargetPlatformOverride = null;
    }
  });

  testWidgets('the desktop app, which does not route Projects or Goals, shows no row for them', (tester) async {
    debugDefaultTargetPlatformOverride = TargetPlatform.windows;
    try {
      await _pumpYou(tester);
      expect(find.byKey(const Key('projects-tile')), findsNothing);
      expect(find.byKey(const Key('goals-tile')), findsNothing);
    } finally {
      debugDefaultTargetPlatformOverride = null;
    }
  });
}
