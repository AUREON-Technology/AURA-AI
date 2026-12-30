// The shell drew an "Ask Copilot" button over the last row of 25 pages, later of three. It sent what
// was typed once for each time the app was started and after that lost it, so it is gone
// (docs/plans/simpler-app-screens_plan.md, finding 2): New chat is in the menu.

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
                for (final path in ['/inbox', '/planner', '/settings', '/profile', '/memory', '/custom-agents', '/life', '/knowledge'])
                  GoRoute(path: path, builder: (_, _) => Scaffold(body: Text('$path body'))),
              ],
            ),
          ],
        ),
      ),
    );

void main() {
  for (final width in [400.0, 1200.0]) {
    testWidgets('no page has a floating button of the shell ($width px)', (tester) async {
      tester.view.physicalSize = Size(width, 800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      for (final path in ['/inbox', '/planner', '/settings', '/profile', '/knowledge', '/memory']) {
        await tester.pumpWidget(_app(path));
        await tester.pumpAndSettle();
        expect(find.text('$path body'), findsOneWidget);
        expect(find.byType(FloatingActionButton), findsNothing, reason: path);
        await tester.pumpWidget(const SizedBox());
      }
    });
  }
}
