// Plan decision 12 (docs/plans/client-navy-redesign_plan.md): the shell's "Ask Copilot" button sat
// over the floating button of the pages that have their own (Memory's Add, Custom agents' New
// agent, Life hub's add), so it is left off those pages.

import 'package:aura_client/core/database/database.dart' show ChatConversation;
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/routing/router.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/features/inbox/data/inbox_items.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

final _en = lookupAppLocalizations(const Locale('en'));

Widget _app(String start) => ProviderScope(
      overrides: [
        parkedOutboxCountProvider.overrideWith((ref) => Stream.value(0)),
        inboxBadgeCountProvider.overrideWithValue(0),
        conversationsStreamProvider.overrideWith((ref) => Stream.value(const <String>[])),
        conversationTitlesProvider.overrideWith((ref) => Stream.value(const <String, String?>{})),
        conversationSettingsProvider.overrideWith((ref) => Stream.value(const <String, ChatConversation>{})),
      ],
      child: MaterialApp.router(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: GoRouter(
          initialLocation: start,
          routes: [
            ShellRoute(
              builder: (context, state, child) => ShellLayout(child: child),
              routes: [
                GoRoute(path: '/chat', builder: (_, _) => const Text('Chat body')),
                for (final path in ['/memory', '/custom-agents', '/life', '/knowledge', '/settings'])
                  GoRoute(
                    path: path,
                    // Each of the three has its own button, as the real pages do.
                    builder: (_, _) => Scaffold(
                      body: Text('$path body'),
                      floatingActionButton: ShellLayout.hasOwnFloatingButton(path)
                          ? FloatingActionButton(heroTag: path, onPressed: () {}, child: const Icon(Icons.add))
                          : null,
                    ),
                  ),
              ],
            ),
          ],
        ),
      ),
    );

void main() {
  test('the pages with a floating button of their own are listed by route', () {
    // Library's tabs are Memory and Custom agents among others, so it counts as one of them.
    expect(ShellLayout.ownFloatingButtonPaths, ['/memory', '/custom-agents', '/life', '/library']);
    for (final path in ['/memory', '/custom-agents', '/life', '/life/tasks', '/library']) {
      expect(ShellLayout.hasOwnFloatingButton(path), isTrue, reason: path);
    }
    for (final path in ['/settings', '/knowledge', '/memory-graph', '/chat', '/inbox', '/planner']) {
      expect(ShellLayout.hasOwnFloatingButton(path), isFalse, reason: path);
    }
  });

  for (final width in [400.0, 1200.0]) {
    testWidgets('Ask Copilot is hidden on Memory, Custom agents and Life hub, shown elsewhere ($width px)',
        (tester) async {
      tester.view.physicalSize = Size(width, 800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      for (final (path, shown) in [
        ('/memory', false),
        ('/custom-agents', false),
        ('/life', false),
        ('/knowledge', true),
        ('/settings', true),
      ]) {
        await tester.pumpWidget(_app(path));
        await tester.pumpAndSettle();
        expect(find.byTooltip(_en.coreAskCopilotTooltip), shown ? findsOneWidget : findsNothing, reason: path);
        // The page's own button is the only one on screen where Ask Copilot is left off.
        expect(find.byType(FloatingActionButton), findsOneWidget, reason: path);
        await tester.pumpWidget(const SizedBox());
      }
    });
  }
}
