import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/settings/presentation/settings_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

/// UX-15: Projects, Goals and the notification bell were only reachable from screens no route shows
/// any more (the Life tab and the old home page). The owner chose to reconnect them, so the You
/// screen is now their way in.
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
  testWidgets('You links to Projects and Goals, and each opens its page', (tester) async {
    await _pumpYou(tester);

    expect(find.byKey(const Key('projects-tile')), findsOneWidget);
    expect(find.byKey(const Key('goals-tile')), findsOneWidget);

    await tester.tap(find.byKey(const Key('projects-tile')));
    await tester.pumpAndSettle();
    expect(find.text('projects page'), findsOneWidget);

    await _pumpYou(tester);
    await tester.tap(find.byKey(const Key('goals-tile')));
    await tester.pumpAndSettle();
    expect(find.text('goals page'), findsOneWidget);
  });

  testWidgets('the bell is on the You screen and shows the unread count', (tester) async {
    await _pumpYou(tester, unread: 3);
    expect(find.byType(NotificationBellIcon), findsOneWidget);
    expect(find.text('3'), findsOneWidget);
  });

  testWidgets('with nothing unread the bell shows no count', (tester) async {
    await _pumpYou(tester);
    expect(find.byType(NotificationBellIcon), findsOneWidget);
    expect(
      find.descendant(of: find.byType(NotificationBellIcon), matching: find.byType(Text)),
      findsNothing,
    );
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
