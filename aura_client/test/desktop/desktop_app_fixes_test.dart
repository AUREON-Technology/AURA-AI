// The faults of the desktop test of 2026-12-30 that show in the IDE and on the pages around it
// (docs/plans/desktop-app-fixes_plan.md).
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/core/update/presentation/app_updates_card.dart';
import 'package:aura_client/desktop/agent/agent_hub_panel.dart';
import 'package:aura_client/desktop/shell/status_bar.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/tasks/tasks_panel.dart' show waitingTaskCountProvider;
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/features/approvals/data/held_approvals.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/background_subtasks_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/features/engineering/data/run_history_repository.dart';
import 'package:aura_client/features/engineering/presentation/agent_activity_center_page.dart';
import 'package:aura_client/features/engineering/presentation/run_timeline_sheet.dart' show runTitle;
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'ide_app_harness.dart';

const _held = HeldApprovalGroup(
  conversationId: 'c1',
  title: 'Release notes',
  calls: ['run_command'],
  onThisDevice: true,
  expiresAt: null,
);

final _run = AgentRunSummary(
  id: 'r1',
  agent: 'engineer',
  status: 'completed',
  createdAt: DateTime(2020, 3, 4, 16, 10),
  elapsedSeconds: 3,
  iterations: 1,
  planStepsTotal: 0,
  planStepsSucceeded: 0,
  toolCalls: 6,
  toolCallsOk: 6,
  tokensUsed: 10,
);

List<Override> _lists() => [
      agentTasksProvider.overrideWith((ref) async => <AgentTask>[]),
      agentActivityRunsProvider.overrideWith(
        (ref) async => RunSearchResult(query: '', totalMatches: 1, runs: [_run], goalTextSearchable: false),
      ),
      backgroundSubtasksProvider.overrideWith((ref) async => const BackgroundSubtasks(tasks: [])),
      engineerSessionsProvider.overrideWithValue(const AsyncData([])),
    ];

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final app = IdeAppHarness()..register();
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    SharedPreferences.setMockInitialValues({});
  });

  for (final locale in [const Locale('en'), const Locale('ar')]) {
    final code = locale.languageCode;

    for (final width in [900.0, 1400.0]) {
      testWidgets('every full page has a way back to the IDE — $code, ${width.toInt()} wide', (tester) async {
        await app.withApp(tester, TargetPlatform.windows, locale: locale, size: Size(width, 900), (router, container) async {
          for (final page in ['/engineer-tasks/new', '/engineer-daemon', '/approvals', '/plan']) {
            router.push(page);
            await settle(tester);
            expect(location(router), page);
            final back = find.byKey(const ValueKey('back-to-ide'));
            expect(back, findsOneWidget, reason: page);
            await tester.tap(back);
            await settle(tester);
            expect(location(router), '/ide', reason: page);
            tester.takeException(); // A page may ask a server a test host does not have.
          }
        });
      });
    }

    testWidgets("the Agent panel's tabs keep their whole names at its narrowest — $code", (tester) async {
      await app.withApp(
        tester,
        TargetPlatform.windows,
        locale: locale,
        held: const [_held],
        overrides: _lists(),
        (router, container) async {
          container.read(layoutNotifierProvider.notifier)
            ..showAgentPanel(IdeAgentTab.chats)
            // The test font is about twice as wide as the app's, so this stands for the narrowest (180).
            ..setPrimarySidebarWidth(220);
          await settle(tester);
          final panel = tester.getRect(find.byType(AgentHubPanel));
          for (final tab in IdeAgentTab.values) {
            final finder = find.byKey(ValueKey('ide-agent-tab-${tab.name}'));
            final name = find.descendant(of: finder, matching: find.byType(Text)).first;
            final text = find.descendant(of: name, matching: find.byType(RichText));
            expect(tester.renderObject<RenderParagraph>(text).didExceedMaxLines, isFalse, reason: tab.name);
            final rect = tester.getRect(finder);
            expect(rect.left >= panel.left && rect.right <= panel.right, isTrue, reason: tab.name);
          }
          expect(find.byKey(const ValueKey('ide-agent-tab-count')), findsOneWidget);
          expect(tester.takeException(), isNull);
        },
      );
    });
  }

  final l10n = lookupAppLocalizations(const Locale('en'));

  test('a run the server keeps no request for is named by when it ran', () {
    String title({String? preview, String agent = 'engineer', DateTime? now}) => runTitle(
          l10n,
          goalPreview: preview,
          agent: agent,
          createdAt: DateTime(2026, 12, 30, 16, 10),
          now: now ?? DateTime(2026, 12, 30, 18),
        );
    // CLDR puts a narrow no-break space before "PM".
    String plain(String s) => s.replaceAll('\u202f', ' ');
    expect(title(preview: 'Fix the login bug'), 'Fix the login bug');
    expect(plain(title()), 'Code run, 4:10 PM');
    expect(plain(title(agent: 'analyst')), 'Run, 4:10 PM');
    expect(plain(title(now: DateTime(2026, 12, 31, 9))), 'Code run, Dec 30 4:10 PM');
  });

  testWidgets('a run in the Agent panel says when it ran and how much it did', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, overrides: _lists(), (router, container) async {
      container.read(layoutNotifierProvider.notifier).showAgentPanel(IdeAgentTab.tasks);
      await settle(tester);
      final row = find.byKey(const ValueKey('ide-agent-run-r1'));
      expect(find.descendant(of: row, matching: find.textContaining('Code run, ')), findsOneWidget);
      expect(find.descendant(of: row, matching: find.text('6 actions')), findsOneWidget);
      expect(find.descendant(of: row, matching: find.textContaining('engineer')), findsNothing);
      expect(find.text(l10n.ideAgentTasksNew), findsOneWidget);
    });
  });

  testWidgets('Profile leads to the sign-in methods page', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, size: const Size(1400, 1600), (router, container) async {
      router.push('/profile');
      await settle(tester);
      tester.takeException();
      await tester.tap(find.byKey(const Key('profile-sign-in-methods')));
      await settle(tester);
      expect(location(router), '/sign-in-methods');
      tester.takeException();
    });
  });

  group('a channel with no release yet', () {
    final nothingPublished = [
      desktopUpdateProvider.overrideWith((ref) async => throw const NoUpdatePublishedException()),
      waitingTaskCountProvider.overrideWith((ref) => 0),
    ];

    testWidgets('is no alert on the status bar or in the bell', (tester) async {
      await app.withApp(tester, TargetPlatform.windows, overrides: nothingPublished, (router, container) async {
        expect(find.byType(StatusBar), findsOneWidget);
        expect(find.byKey(const ValueKey('status-bar-update-failed')), findsNothing);
        await tester.tap(find.byTooltip(l10n.ideInboxTitle));
        await settle(tester);
        expect(find.byKey(const ValueKey('ide-inbox-empty')), findsOneWidget);
        expect(find.byKey(const ValueKey('ide-inbox-update-retry')), findsNothing);
      });
    });

    testWidgets('is what Settings, Updates says, not in red', (tester) async {
      debugDefaultTargetPlatformOverride = TargetPlatform.windows;
      try {
        await tester.pumpWidget(ProviderScope(
          overrides: [
            ...nothingPublished,
            hostdStatusProvider.overrideWith((ref) => Stream.value(HostdStatusSnapshot(reachable: false))),
          ],
          child: MaterialApp(
            theme: AuraThemeV2.dark,
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            home: const Scaffold(
              body: SingleChildScrollView(child: AppUpdatesCard(desktop: true, appBuild: 12, appVersion: '3.0.1')),
            ),
          ),
        ));
        await settle(tester);
        final status = tester.widget<Text>(find.byKey(const ValueKey('updates-status')));
        expect(status.data, l10n.updatesNonePublished);
        final palette = AuraPalette.of(tester.element(find.byKey(const ValueKey('updates-status'))));
        expect(status.style?.color, palette.textSecondary);
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.pump(const Duration(seconds: 1));
      } finally {
        debugDefaultTargetPlatformOverride = null;
      }
    });
  });
}
