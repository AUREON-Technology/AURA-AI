// Phone Engineer tab, phase 1, Task 3: the Engineer screens are grey with #3170DC; the shell
// around them, Copilot and You keep the app's own theme. The palette's values themselves are
// pinned by test/desktop/engineer_theme_test.dart.

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/routing/router.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _engineerBlue = Color(0xFF3170DC);
const _indigo = Color(0xFF6366F1);

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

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
          GoRoute(path: '/you', builder: (_, _) => const Text('You body')),
          GoRoute(path: '/chat', builder: (_, _) => const Text('Chat body')),
        ],
      ),
    ],
  );
  return ProviderScope(
    overrides: [parkedOutboxCountProvider.overrideWith((ref) => Stream.value(0))],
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

void _phone(WidgetTester tester) {
  tester.view.physicalSize = const Size(400, 800);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  for (final mode in [ThemeMode.light, ThemeMode.dark]) {
    testWidgets('an Engineer screen reads the engineer palette in ${mode.name}', (tester) async {
      final engineer = mode == ThemeMode.light ? AuraPalette.engineerLight : AuraPalette.engineerDark;
      await tester.pumpWidget(MaterialApp(
        theme: AuraThemeV2.light,
        darkTheme: AuraThemeV2.dark,
        themeMode: mode,
        home: const EngineerTheme(child: Scaffold(body: Text('page'))),
      ));
      await tester.pumpAndSettle();

      final palette = _paletteAt(tester, find.text('page'));
      expect(palette.brand, _engineerBlue);
      expect(palette.background, engineer.background);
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

  testWidgets('the bottom bar keeps the app theme on the Engineer tab', (tester) async {
    _phone(tester);
    await tester.pumpWidget(_shell('/engineer-history'));
    await tester.pumpAndSettle();

    expect(_paletteAt(tester, find.text('Engineer body')).brand, _engineerBlue);
    expect(_paletteAt(tester, find.byType(NavigationBar)).brand, _indigo);
  });

  testWidgets('Copilot and You keep the indigo palette', (tester) async {
    _phone(tester);
    for (final (path, body) in [('/you', 'You body'), ('/chat', 'Chat body')]) {
      await tester.pumpWidget(_shell(path));
      await tester.pumpAndSettle();
      expect(_paletteAt(tester, find.text(body)).brand, _indigo, reason: path);
      await tester.pumpWidget(const SizedBox());
    }
  });

  // It would cover the session composer.
  testWidgets('the Ask Copilot button is hidden on Engineer screens and still shown on You', (tester) async {
    _phone(tester);
    for (final path in ['/engineer-history', '/engineer-activity', '/usage', '/engineer-session/s1']) {
      await tester.pumpWidget(_shell(path));
      await tester.pumpAndSettle();
      expect(find.byTooltip(_en.coreAskCopilotTooltip), findsNothing, reason: path);
      expect(tester.widget<NavigationBar>(find.byType(NavigationBar)).selectedIndex, 1, reason: path);
      await tester.pumpWidget(const SizedBox());
    }
    await tester.pumpWidget(_shell('/you'));
    await tester.pumpAndSettle();
    expect(find.byTooltip(_en.coreAskCopilotTooltip), findsOneWidget);
  });
}
