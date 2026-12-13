/// MOB-12: Goals and Projects are ordinary pages opened from Settings. Each has an app bar with
/// its title and the back button the navigator gives it, and neither shows a sign-out button or
/// a "Welcome back" greeting (those belong to Settings and Home).
library;

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/goals/data/goal_providers.dart';
import 'package:aura_client/features/goals/data/goal_repository.dart';
import 'package:aura_client/features/goals/presentation/goals_page.dart';
import 'package:aura_client/features/projects/data/project_providers.dart';
import 'package:aura_client/features/projects/data/project_repository.dart';
import 'package:aura_client/features/projects/presentation/projects_page.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final l10n = AppLocalizationsEn();
  late AppDatabase db;

  setUp(() => db = AppDatabase.forTesting(NativeDatabase.memory()));
  tearDown(() async => db.close());

  /// Opens [page] the way Settings does: pushed over another screen.
  Future<void> open(WidgetTester tester, Widget page, {ThemeData? theme}) async {
    tester.view.physicalSize = const Size(400, 860);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          databaseProvider.overrideWith((ref) => db),
          goalRepositoryProvider.overrideWith((ref) => GoalRepository(db)),
          projectRepositoryProvider.overrideWith((ref) => ProjectRepository(db)),
          goalsStreamProvider.overrideWith((ref) => Stream.value(const <Goal>[])),
          projectsStreamProvider.overrideWith((ref) => Stream.value(const <Project>[])),
        ],
        child: MaterialApp(
          theme: theme ?? AuraThemeV2.light,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const Scaffold(body: SizedBox.shrink()),
        ),
      ),
    );
    tester.state<NavigatorState>(find.byType(Navigator)).push(
      MaterialPageRoute<void>(builder: (_) => page),
    );
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
  }

  testWidgets('Goals has an app bar with its title and a back button', (tester) async {
    await open(tester, const GoalsPage());

    expect(
      find.descendant(of: find.byType(AppBar), matching: find.text(l10n.goalsPageTitle)),
      findsOneWidget,
    );
    expect(find.byType(BackButton), findsOneWidget);
    expect(find.byIcon(Icons.logout), findsNothing);
    expect(find.text(l10n.goalsWelcomeBack), findsNothing);
    expect(find.text(l10n.goalsPageSubtitle), findsOneWidget);
    expect(find.text(l10n.goalsNewGoal), findsOneWidget);
    expect(find.text(l10n.goalsEmptyTitle), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Projects has an app bar with its title and a back button', (tester) async {
    await open(tester, const ProjectsPage());

    expect(
      find.descendant(of: find.byType(AppBar), matching: find.text(l10n.projectsTitle)),
      findsOneWidget,
    );
    expect(find.byType(BackButton), findsOneWidget);
    expect(find.byIcon(Icons.logout), findsNothing);
    expect(find.text(l10n.projectsWelcomeBack), findsNothing);
    expect(find.text(l10n.projectsSubtitle), findsOneWidget);
    expect(find.text(l10n.projectsNew), findsOneWidget);
    expect(find.text(l10n.projectsEmptyTitle), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  for (final (name, page, title) in [
    ('Goals', const GoalsPage(), l10n.goalsPageTitle),
    ('Projects', const ProjectsPage(), l10n.projectsTitle),
  ]) {
    testWidgets('$name lays out in the dark theme too', (tester) async {
      await open(tester, page, theme: AuraThemeV2.dark);
      expect(
        find.descendant(of: find.byType(AppBar), matching: find.text(title)),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    });
  }
}
