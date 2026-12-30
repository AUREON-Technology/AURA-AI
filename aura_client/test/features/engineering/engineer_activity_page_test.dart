// Phone Engineer tab, phase 1, Task 5: today's list of what the Engineer did (Activity) and the
// cloud workspaces each have a page of their own, behaving as they did on the history page.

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
import 'package:aura_client/features/engineering/data/engineer_run_repository.dart';
import 'package:aura_client/features/engineering/presentation/engineer_activity_page.dart';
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

EngineerRun _run(
  String id, {
  String status = 'succeeded',
  String tool = 'run_command',
  String? branch,
  String? commitSha,
  String? prUrl,
  String? output,
  String? path,
  int? added,
  int? removed,
  int hour = 10,
}) =>
    EngineerRun(
      id: id,
      turnId: 't$id',
      correlationId: 'c$id',
      persona: 'engineer',
      tool: tool,
      callId: 'call-$id',
      status: status,
      branch: branch,
      commitSha: commitSha,
      prUrl: prUrl,
      sandboxTranscript: output,
      path: path,
      linesAdded: added,
      linesRemoved: removed,
      createdAt: DateTime(2026, 12, 4, hour),
      updatedAt: DateTime(2026, 12, 4, hour),
    );

List<Override> _overrides(
  List<EngineerRun> runs, {
  EngineerWorkspaceList workspaces = EngineerWorkspaceList.empty,
  bool workspacesFail = false,
}) =>
    [
      parkedOutboxCountProvider.overrideWith((ref) => Stream.value(0)),
      inboxBadgeCountProvider.overrideWithValue(0),
      engineerRunsProvider.overrideWith((ref) async => runs),
      engineerWorkspacesProvider.overrideWith(
        (ref) async => workspacesFail ? throw StateError('offline') : workspaces,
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
  testWidgets('runs are listed newest first, as the server sends them', (tester) async {
    _size(tester, 390, 800);
    await tester.pumpWidget(_host(
      const EngineerActivityPage(isWeb: false),
      _overrides([_run('2', branch: 'feature/new', hour: 11), _run('1', branch: 'feature/old', hour: 9)]),
    ));
    await tester.pumpAndSettle();

    expect(find.text(_en.engineerActivityTitle), findsOneWidget);
    expect(
      tester.getTopLeft(find.text('feature/new')).dy,
      lessThan(tester.getTopLeft(find.text('feature/old')).dy),
    );
  });

  testWidgets('a failed run says so in words, with an icon', (tester) async {
    _size(tester, 390, 800);
    await tester.pumpWidget(_host(const EngineerActivityPage(isWeb: false), _overrides([_run('1', status: 'failed')])));
    await tester.pumpAndSettle();

    expect(
      tester.widget<Text>(find.byKey(const ValueKey('engineer-run-failed-label'))).data,
      _en.engineeringRunStatusFailed,
    );
    expect(find.byIcon(Icons.error_outline), findsOneWidget);
  });

  testWidgets('tapping a run shows branch, commit, pull request link and output', (tester) async {
    _size(tester, 390, 800);
    await tester.pumpWidget(_host(
      const EngineerActivityPage(isWeb: false),
      _overrides([
        _run('1',
            branch: 'feature/zod', commitSha: 'abc1234', prUrl: 'https://example.test/pr/1', output: 'Tests: 12 passed'),
      ]),
    ));
    await tester.pumpAndSettle();

    await tester.tap(find.text('https://example.test/pr/1'));
    await tester.pumpAndSettle();

    final sheet = find.byType(BottomSheet);
    expect(sheet, findsOneWidget);
    for (final text in [
      _en.engineeringRunBranch('feature/zod'),
      _en.engineeringRunCommit('abc1234'),
      'https://example.test/pr/1',
    ]) {
      expect(find.descendant(of: sheet, matching: find.text(text)), findsOneWidget, reason: text);
    }
    expect(find.descendant(of: sheet, matching: find.textContaining('Tests: 12 passed')), findsOneWidget);
  });

  testWidgets('a file change shows its path and +added −removed, and opens its diff', (tester) async {
    _size(tester, 390, 800);
    await tester.pumpWidget(_host(
      const EngineerActivityPage(isWeb: false),
      [
        ..._overrides([_run('1', tool: 'edit_file', path: 'src/server.js', added: 9, removed: 2)]),
        engineerRunDiffProvider('1').overrideWith(
          (ref) async => const RunDiff(path: 'src/server.js', diff: '-old\n+new\n', truncated: false),
        ),
      ],
    ));
    await tester.pumpAndSettle();

    expect(find.textContaining('src/server.js'), findsOneWidget);
    expect(find.textContaining('+9 −2'), findsOneWidget);
    await tester.tap(find.textContaining('src/server.js'));
    await tester.pumpAndSettle();
    final sheet = find.byType(BottomSheet);
    expect(find.descendant(of: sheet, matching: find.textContaining('+new')), findsOneWidget);
    expect(find.descendant(of: sheet, matching: find.byKey(const Key('change-counts'))), findsOneWidget);
    // The file view (phone spec 6.4) opens from the run's file.
    expect(find.descendant(of: sheet, matching: find.byKey(const ValueKey('engineer-open-file'))), findsOneWidget);
  });

  testWidgets('a wide web window keeps the list beside the open run', (tester) async {
    _size(tester, 1280);
    await tester.pumpWidget(_host(
      const EngineerActivityPage(isWeb: true),
      _overrides([_run('1', branch: 'feature/one'), _run('2', branch: 'feature/two')]),
    ));
    await tester.pumpAndSettle();
    expect(find.text(_en.webEngineerPaneTitle), findsOneWidget);

    await tester.tap(find.text('feature/two'));
    await tester.pumpAndSettle();
    expect(find.text(_en.engineeringRunBranch('feature/two')), findsOneWidget);
    expect(find.text('feature/one'), findsOneWidget);
    expect(find.byType(BottomSheet), findsNothing);
  });

  testWidgets('the workspaces page shows the panel, and says when workspaces are off', (tester) async {
    _size(tester, 390, 800);
    await tester.pumpWidget(_host(const EngineerWorkspacesPage(), _overrides(const [])));
    await tester.pumpAndSettle();

    expect(find.text(_en.engineerCloudWorkspacesTitle), findsOneWidget);
    expect(find.byType(EngineerWorkspacesPanel), findsOneWidget);
    expect(find.text(_en.coreEngineerWorkspacesDisabledTitle), findsOneWidget);
    expect(find.byType(RefreshIndicator), findsOneWidget);
  });

  testWidgets('the workspaces page says when they could not be loaded, and offers a retry', (tester) async {
    _size(tester, 390, 800);
    await tester.pumpWidget(_host(const EngineerWorkspacesPage(), _overrides(const [], workspacesFail: true)));
    await tester.pumpAndSettle();

    expect(find.text(_en.coreEngineerWorkspacesUnavailableTitle), findsOneWidget);
    expect(find.text(_en.retry), findsOneWidget);
  });

  // Both pages belong to the Engineer tab.
  for (final path in ['/engineer-activity', '/engineer-workspaces']) {
    testWidgets('$path keeps the Engineer tab selected', (tester) async {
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

  // Activity lays out its own two panes, so the shell must not squeeze it into a reading column.
  testWidgets('on a wide web window the shell gives Activity the whole width', (tester) async {
    _size(tester, 1280);
    final router = GoRouter(
      initialLocation: '/engineer-activity',
      routes: [
        ShellRoute(
          builder: (context, state, child) => ShellLayout(isWeb: true, child: child),
          routes: [
            GoRoute(path: '/engineer-activity', builder: (_, _) => const EngineerActivityPage(isWeb: true)),
          ],
        ),
      ],
    );
    await tester.pumpWidget(ProviderScope(
      overrides: _overrides([_run('1', branch: 'feature/one')]),
      child: MaterialApp.router(
        theme: AuraThemeV2.light,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    ));
    await tester.pumpAndSettle();

    expect(find.text(_en.webEngineerPaneTitle), findsOneWidget, reason: 'list and detail panes');
  });
}
