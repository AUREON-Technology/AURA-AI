// Audit E5 (2026-11-30): the Engineer tab showed pairing, GitHub and tasks to an account the
// server will not give the Engineer. It now says so, from the server's own `usable` verdict.
import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart' show AgentInfo, agentsProvider;
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/features/engineering/presentation/engineer_home_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _app(bool usable, {bool servable = true}) => ProviderScope(
      overrides: [
        agentsProvider.overrideWith((ref) async => [
              AgentInfo(id: 'engineer', description: 'Engineer', version: '1', usable: usable, servable: servable),
            ]),
        hostFoldersProvider.overrideWith((ref) async => const HostFolders(connected: false)),
        agentTasksProvider.overrideWith((ref) async => const []),
        engineerSessionsProvider.overrideWithValue(const AsyncData([])),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        locale: const Locale('en'),
        home: const EngineerHomePage(),
      ),
    );

void main() {
  // Simpler app layout (2026-12-13): Code's overflow menu became its Sessions, Projects and
  // Activity tabs and a New button, so those are what the gate shows or hides.
  testWidgets('an account without the Engineer is told so, with no tabs and no New', (tester) async {
    await tester.pumpWidget(_app(false));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('engineer-unavailable')), findsOneWidget);
    expect(find.byKey(const ValueKey('engineer-home-tabs')), findsNothing);
    expect(find.byKey(const ValueKey('engineer-new-session')), findsNothing);
  });

  testWidgets('an account with the Engineer sees the tab with its tabs and New', (tester) async {
    await tester.pumpWidget(_app(true));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('engineer-unavailable')), findsNothing);
    expect(find.byKey(const ValueKey('engineer-home-tabs')), findsOneWidget);
    final newButton = find.byKey(const ValueKey('engineer-new-session'));
    expect(newButton, findsOneWidget);
    expect(tester.widget<ButtonStyleButton>(newButton).onPressed, isNotNull, reason: 'New is live');
  });

  // Audit E1: the account has the Engineer, but this server has no model allowed to run it.
  testWidgets('a server that cannot run the Engineer says so before the first send', (tester) async {
    await tester.pumpWidget(_app(true, servable: false));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('engineer-unservable')), findsOneWidget);
    expect(find.byKey(const ValueKey('engineer-unavailable')), findsOneWidget, reason: 'the same notice frame');
  });
}
