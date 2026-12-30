// The cloud workspaces have a page of their own, and it belongs to Code in the menu.

import 'package:aura_client/core/ai/engineer/engineer_workspaces.dart';
import 'package:aura_client/core/ai/engineer/workspaces_panel.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/routing/router.dart';
import 'package:aura_client/core/routing/side_menu.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/core/database/database.dart' show ChatConversation;
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/chat_session_status.dart';
import 'package:aura_client/features/chat/data/chats_list_activity.dart';
import 'package:aura_client/features/chat/presentation/open_conversation.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/engineering/presentation/engineer_workspaces_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/features/inbox/data/inbox_items.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

class _NoProfile extends AuthNotifier {
  @override
  Future<UserProfile?> build() async => null;
}

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

List<Override> _overrides({bool workspacesFail = false}) =>
    [
      parkedOutboxCountProvider.overrideWith((ref) => Stream.value(0)),
      inboxBadgeCountProvider.overrideWithValue(0),
      engineerWorkspacesProvider.overrideWith(
        (ref) async => workspacesFail ? throw StateError('offline') : EngineerWorkspaceList.empty,
      ),
    ];

Widget _host(Widget home, List<Override> overrides) => ProviderScope(
      retry: (_, _) => null,
      overrides: overrides,
      child: MaterialApp(
        theme: AuraThemeV2.light,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: home,
      ),
    );

void _size(WidgetTester tester, double width, [double height = 900]) {
  tester.view.physicalSize = Size(width, height);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  testWidgets('the workspaces page shows the panel, and says when workspaces are off', (tester) async {
    _size(tester, 390, 800);
    await tester.pumpWidget(_host(const EngineerWorkspacesPage(), _overrides()));
    await tester.pumpAndSettle();

    expect(find.text(_en.engineerCloudWorkspacesTitle), findsOneWidget);
    expect(find.byType(EngineerWorkspacesPanel), findsOneWidget);
    expect(find.text(_en.coreEngineerWorkspacesDisabledTitle), findsOneWidget);
    expect(find.byType(RefreshIndicator), findsOneWidget);
  });

  testWidgets('the workspaces page says when they could not be loaded, and offers a retry', (tester) async {
    _size(tester, 390, 800);
    await tester.pumpWidget(_host(const EngineerWorkspacesPage(), _overrides(workspacesFail: true)));
    await tester.pumpAndSettle();

    expect(find.text(_en.coreEngineerWorkspacesUnavailableTitle), findsOneWidget);
    expect(find.text(_en.retry), findsOneWidget);
  });

  // Both pages belong to Code.
  for (final path in ['/engineer-projects', '/engineer-workspaces']) {
    testWidgets('$path keeps Code selected in the menu', (tester) async {
      _size(tester, 400, 800);
      final router = GoRouter(
        initialLocation: path,
        routes: [
          ShellRoute(
            builder: (context, state, child) => ShellLayout(child: child),
            routes: [GoRoute(path: path, builder: (_, _) => const Text('Page body'))],
          ),
        ],
      );
      await tester.pumpWidget(ProviderScope(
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
          authProvider.overrideWith(_NoProfile.new),
        ],
        child: MaterialApp.router(
          theme: AuraThemeV2.light,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      ));
      await tester.pumpAndSettle();

      // A page reached with go: the shell's bar carries the menu button, and the menu marks Code.
      await tester.tap(find.byKey(SideMenuButton.buttonKey));
      await tester.pumpAndSettle();
      expect(tester.widget<SideMenuItem>(find.byKey(const ValueKey('side-menu-code'))).selected, isTrue);
    });
  }
}
