// The phone and web app's Code screens are built in their own theme: the app's navy palette set
// in Inter (navy redesign plan). The desktop IDE keeps its grey Engineer palette, pinned by
// test/desktop/engineer_theme_test.dart.

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/routing/router.dart';
import 'package:aura_client/core/routing/side_menu.dart';
import 'package:aura_client/core/database/database.dart' show ChatConversation;
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/chat_session_status.dart';
import 'package:aura_client/features/chat/data/chats_list_activity.dart';
import 'package:aura_client/features/chat/presentation/open_conversation.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/features/inbox/data/inbox_items.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _engineerBlue = Color(0xFF3170DC);

class _SignedOut extends AuthNotifier {
  @override
  Future<UserProfile?> build() async => null;
}

AuraPalette _paletteAt(WidgetTester tester, Finder finder) => AuraPalette.of(tester.element(finder));

Widget _shell(String start) {
  final router = GoRouter(
    initialLocation: start,
    routes: [
      ShellRoute(
        builder: (context, state, child) => ShellLayout(child: child),
        routes: [
          for (final path in ['/engineer-history', '/engineer-activity', '/usage', '/engineer-session/:id'])
            EngineerRoute(path: path, page: (_, _) => const Text('Engineer body')),
          GoRoute(path: '/settings', builder: (_, _) => const Text('You body')),
          GoRoute(path: '/chat', builder: (_, _) => const Text('Chat body')),
        ],
      ),
    ],
  );
  return ProviderScope(
    overrides: [
      parkedOutboxCountProvider.overrideWith((ref) => Stream.value(0)),
      inboxBadgeCountProvider.overrideWithValue(0),
      // What the phone side menu reads.
      conversationsStreamProvider.overrideWith((ref) => Stream.value(const <String>[])),
      conversationTitlesProvider.overrideWith((ref) => Stream.value(const <String, String?>{})),
      conversationSettingsProvider.overrideWith((ref) => Stream.value(const <String, ChatConversation>{})),
      codeConversationIdsProvider.overrideWithValue(const {}),
      chatsListActivityProvider.overrideWith((ref) => Stream.value(const <String, ChatActivity>{})),
      chatSessionStatusesProvider.overrideWithValue(const {}),
      needsYouItemsProvider.overrideWithValue(const []),
      serverInboxProvider.overrideWith((ref) async => const ServerInbox(items: [], unread: 0)),
      authProvider.overrideWith(_SignedOut.new),
    ],
    child: MaterialApp.router(
      theme: AuraThemeV2.light,
      darkTheme: AuraThemeV2.dark,
      themeMode: ThemeMode.light,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      routerConfig: router,
    ),
  );
}

Future<void> _openSideMenu(WidgetTester tester) async {
  tester.state<ScaffoldState>(find.byType(Scaffold).first).openDrawer();
  await tester.pumpAndSettle();
}

void _phone(WidgetTester tester) {
  tester.view.physicalSize = const Size(400, 800);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  for (final mode in [ThemeMode.light, ThemeMode.dark]) {
    testWidgets('a Code screen reads the app palette in Inter in ${mode.name}', (tester) async {
      final app = mode == ThemeMode.light ? AuraPalette.light : AuraPalette.dark;
      final code = mode == ThemeMode.light ? AuraThemeV2.codeLight : AuraThemeV2.codeDark;
      await tester.pumpWidget(MaterialApp(
        theme: AuraThemeV2.light,
        darkTheme: AuraThemeV2.dark,
        themeMode: mode,
        home: const EngineerTheme(child: Scaffold(body: Text('page'))),
      ));
      await tester.pumpAndSettle();

      final palette = _paletteAt(tester, find.text('page'));
      expect(palette, same(app));
      expect(palette.brand, isNot(_engineerBlue));
      expect(Theme.of(tester.element(find.text('page'))).textTheme.bodyMedium?.fontFamily,
          code.textTheme.bodyMedium?.fontFamily);
    });
  }

  // The wiring: every page the Engineer tab opens, and no other, is built in the Engineer theme.
  testWidgets('every Engineer route of the app is an Engineer route, and no other is', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final container = ProviderContainer(overrides: [authProvider.overrideWith(_SignedOut.new)]);
    addTearDown(container.dispose);
    final routes = <GoRoute>[];
    void collect(List<RouteBase> list) {
      for (final route in list) {
        if (route is GoRoute) routes.add(route);
        collect(route.routes);
      }
    }

    collect(container.read(routerProvider).configuration.routes);

    final themed = {for (final r in routes) if (r is EngineerRoute) r.path};
    final shouldBe = {
      for (final r in routes)
        // A page that only guards its own entry (a redirect plus a builder) is still a page.
        if ((r.redirect == null || r is EngineerRoute) && ShellLayout.isEngineerPath(r.path)) r.path,
    };
    expect(themed, shouldBe);
    expect(
      themed,
      containsAll([
        '/engineer-history',
        '/engineer-activity',
        '/engineer-workspaces',
        '/engineer-preferences',
        '/engineer-tasks',
        '/engineer-tasks/new',
        '/engineer-tasks/:id',
        '/engineer-runs',
        '/usage',
        '/github-connect',
        '/engineer-daemon',
        '/engineer-daemon/browse',
      ]),
    );
  });

  testWidgets('the side menu and the Code tab share the navy palette', (tester) async {
    _phone(tester);
    await tester.pumpWidget(_shell('/engineer-history'));
    await tester.pumpAndSettle();
    await _openSideMenu(tester);

    expect(_paletteAt(tester, find.text('Engineer body')), same(AuraPalette.light));
    expect(_paletteAt(tester, find.byKey(const ValueKey('side-menu'))), same(AuraPalette.light));
  });

  testWidgets('Copilot and You use the navy palette', (tester) async {
    _phone(tester);
    for (final (path, body) in [('/settings', 'You body'), ('/chat', 'Chat body')]) {
      await tester.pumpWidget(_shell(path));
      await tester.pumpAndSettle();
      expect(_paletteAt(tester, find.text(body)), same(AuraPalette.light), reason: path);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('the side menu marks Code on the pages that belong to it', (tester) async {
    _phone(tester);
    for (final path in ['/engineer-history', '/engineer-activity', '/usage', '/engineer-session/s1']) {
      await tester.pumpWidget(_shell(path));
      await tester.pumpAndSettle();
      await _openSideMenu(tester);
      expect(tester.widget<SideMenuItem>(find.byKey(const ValueKey('side-menu-code'))).selected, isTrue, reason: path);
      await tester.pumpWidget(const SizedBox());
    }
  });
}
