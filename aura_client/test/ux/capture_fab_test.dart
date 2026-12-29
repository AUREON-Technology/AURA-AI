// The shell's "Ask Copilot" button sat over the last row of 25 pages (Sign out on the profile page
// among them). It is shown on Inbox, Plan and the Settings menu, which leave room for it.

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
                for (final path in ['/inbox', '/planner', '/settings', '/profile', '/memory', '/custom-agents', '/life', '/knowledge'])
                  GoRoute(path: path, builder: (_, _) => Scaffold(body: Text('$path body'))),
              ],
            ),
          ],
        ),
      ),
    );

void main() {
  test('Ask Copilot belongs to Inbox, Plan and the Settings menu only', () {
    for (final path in ['/inbox', '/planner', '/settings', '/you']) {
      expect(ShellLayout.showsAskCopilot(path), isTrue, reason: path);
    }
    for (final path in ['/profile', '/appearance', '/plan', '/knowledge', '/memory', '/library', '/life/tasks',
        '/chat', '/engineer-history', '/settings/account']) {
      expect(ShellLayout.showsAskCopilot(path), isFalse, reason: path);
    }
  });

  for (final width in [400.0, 1200.0]) {
    testWidgets('Ask Copilot is on the menu pages and off the pages inside them ($width px)', (tester) async {
      tester.view.physicalSize = Size(width, 800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      for (final (path, shown) in [
        ('/inbox', true),
        ('/planner', true),
        ('/settings', true),
        ('/profile', false),
        ('/knowledge', false),
        ('/memory', false),
        ('/custom-agents', false),
        ('/life', false),
      ]) {
        await tester.pumpWidget(_app(path));
        await tester.pumpAndSettle();
        expect(find.byTooltip(_en.coreAskCopilotTooltip), shown ? findsOneWidget : findsNothing, reason: path);
        await tester.pumpWidget(const SizedBox());
      }
    });
  }
}
