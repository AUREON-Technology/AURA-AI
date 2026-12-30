/// Plan and Library (simpler app layout, 2026-12-13): menu destinations that gather existing
/// pages under tabs. `?tab=` picks the tab, the old addresses open theirs, and each tab is the page
/// itself without its own app bar.
library;

import 'package:aura_client/core/routing/router.dart' show hubTabRedirect;
import 'package:aura_client/features/agents/presentation/custom_agents_page.dart';
import 'package:aura_client/features/goals/presentation/goals_page.dart';
import 'package:aura_client/features/generated_files/presentation/my_files_page.dart';
import 'package:aura_client/features/hubs/presentation/hub_tabs_page.dart';
import 'package:aura_client/features/hubs/presentation/library_hub_page.dart';
import 'package:aura_client/features/hubs/presentation/plan_hub_page.dart';
import 'package:aura_client/features/knowledge/presentation/knowledge_center_page.dart';
import 'package:aura_client/features/projects/presentation/projects_page.dart';
import 'package:aura_client/features/settings/presentation/tools_page.dart';
import 'package:aura_client/features/tasks/presentation/tasks_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../desktop/ide_app_harness.dart';

const _phone = Size(400, 860);

final _en = lookupAppLocalizations(const Locale('en'));

/// A hub of three plain tabs, inside [_Host] so a test can change the tab it names.
final _tabs = [
  for (final id in ['one', 'two', 'three']) HubTab(id: id, label: 'Tab $id', builder: (_) => Text('body $id')),
];

class _Host extends StatefulWidget {
  const _Host({required this.initialTab});

  final String? initialTab;

  @override
  State<_Host> createState() => _HostState();
}

class _HostState extends State<_Host> {
  late String? tab = widget.initialTab;

  /// What a new address naming [next] does: the same page, built again with another tab.
  void name(String next) => setState(() => tab = next);

  @override
  Widget build(BuildContext context) => HubTabsPage(title: 'Hub', tabs: _tabs, initialTab: tab);
}

Future<void> _pumpHub(WidgetTester tester, {String? initialTab, Locale locale = const Locale('en')}) async {
  await tester.pumpWidget(MaterialApp(
    locale: locale,
    localizationsDelegates: AppLocalizations.localizationsDelegates,
    supportedLocales: AppLocalizations.supportedLocales,
    home: _Host(initialTab: initialTab),
  ));
  await tester.pumpAndSettle();
}

void main() {
  group('HubTabsPage', () {
    testWidgets('shows the first tab when none or an unknown one is named', (tester) async {
      for (final tab in [null, 'nonsense']) {
        await _pumpHub(tester, initialTab: tab);
        expect(find.text('body one'), findsOneWidget, reason: '$tab');
        expect(find.text('body two'), findsNothing, reason: '$tab');
      }
    });

    testWidgets('opens on the named tab, and a tap switches tabs', (tester) async {
      await _pumpHub(tester, initialTab: 'three');
      expect(find.text('body three'), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('hub-tab-two')));
      await tester.pumpAndSettle();
      expect(find.text('body two'), findsOneWidget);
      expect(find.text('body three'), findsNothing);
    });

    testWidgets('a later address naming another tab switches to it', (tester) async {
      await _pumpHub(tester, initialTab: 'one');
      tester.state<_HostState>(find.byType(_Host)).name('three');
      await tester.pumpAndSettle();
      expect(find.text('body three'), findsOneWidget);
    });

    testWidgets('Arabic: the tabs run right to left', (tester) async {
      await _pumpHub(tester, locale: const Locale('ar'));
      final one = tester.getCenter(find.byKey(const ValueKey('hub-tab-one')));
      final two = tester.getCenter(find.byKey(const ValueKey('hub-tab-two')));
      expect(one.dx, greaterThan(two.dx));
      expect(tester.takeException(), isNull);
    });
  });

  group('the old addresses', () {
    test('open the hub tab that holds them, on every build but the desktop app', () {
      expect(hubTabRedirect(LibraryHubPage.path, 'agents', desktop: false), '/library?tab=agents');
      expect(hubTabRedirect(LibraryHubPage.path, 'files', desktop: false), '/library?tab=files');
      expect(hubTabRedirect(PlannerHubPage.path, 'goals', desktop: false), '/planner?tab=goals');
      // The desktop app keeps its own pages (it has no Plan or Library).
      expect(hubTabRedirect(LibraryHubPage.path, 'tools', desktop: true), isNull);
    });

    test('the tab ids, in order', () {
      expect(PlannerHubPage.tabIds, ['tasks', 'goals', 'projects']);
      expect(LibraryHubPage.tabIds, ['knowledge', 'agents', 'tools', 'files']);
    });
  });

  group('in the app', () {
    TestWidgetsFlutterBinding.ensureInitialized();
    final app = IdeAppHarness()..register();

    testWidgets('Library: each tab is the page it gathers', (tester) async {
      await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
        router.go(LibraryHubPage.path);
        await settle(tester);
        expect(find.text(_en.sideMenuLibrary), findsWidgets);
        for (final (id, type) in [
          ('knowledge', KnowledgeCenterPage),
          ('agents', CustomAgentsPage),
          ('tools', ToolsPage),
          ('files', MyFilesPage),
        ]) {
          // Five tabs scroll on a phone.
          await tester.ensureVisible(find.byKey(ValueKey('hub-tab-$id')));
          await settle(tester);
          await tester.tap(find.byKey(ValueKey('hub-tab-$id')));
          await settle(tester);
          expect(find.byType(type), findsOneWidget, reason: id);
        }
        tester.takeException();
      });
    });

    testWidgets('old addresses of Settings pages open the page that took over', (tester) async {
      await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
        for (final (from, to) in [
          ('/memory', '/settings/personalization'),
          ('/library?tab=memory', '/settings/personalization'),
          ('/library?tab=skills', '/skills'),
          ('/profile', '/settings/account'),
          ('/settings/workspace', '/plan'),
          ('/settings/connections', '/settings/apps'),
          ('/settings/code', '/permissions'),
          ('/settings/nothing', '/settings'),
          ('/usage', '/plan'),
          ('/analytics', '/plan'),
          ('/desktop-devices', '/engineer-remote-control'),
          ('/engineer-preferences', '/permissions'),
        ]) {
          router.go(from);
          await settle(tester);
          expect(router.state.uri.toString(), to, reason: from);
        }
        tester.takeException();
      });
    });

    testWidgets('old addresses of Code pages open the page that took over', (tester) async {
      await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
        for (final (from, to) in [
          ('/engineer-history?tab=sessions', '/engineer-history?tab=sessions'),
          ('/engineer-history?tab=projects', '/engineer-projects'),
          ('/engineer-activity', '/engineer-history'),
          ('/engineer-runs', '/engineer-history'),
          ('/engineer-subtasks', '/engineer-history'),
          ('/engineer-agent-activity', '/engineer-history'),
          ('/engineer-tasks', '/engineer-history'),
          ('/engineer-tasks/new', '/engineer-history?plan=first'),
          ('/engineer-tasks/describe', '/engineer-history'),
          // A build keeps its own page.
          ('/engineer-tasks/t1', '/engineer-tasks/t1'),
        ]) {
          router.go(from);
          await settle(tester);
          expect(router.state.uri.toString(), to, reason: from);
        }
        tester.takeException();
      });
    });

    testWidgets('Tasks: each tab is the page it gathers', (tester) async {
      await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
        router.go(PlannerHubPage.path);
        await settle(tester);
        expect(find.descendant(of: find.byType(AppBar), matching: find.text(_en.sideMenuTasks)), findsWidgets);
        for (final (id, type) in [
          ('goals', GoalsPage),
          ('projects', ProjectsPage),
          ('tasks', TasksPage),
        ]) {
          // Five tabs scroll on a phone.
          await tester.ensureVisible(find.byKey(ValueKey('hub-tab-$id')));
          await settle(tester);
          await tester.tap(find.byKey(ValueKey('hub-tab-$id')));
          await settle(tester);
          expect(find.byType(type), findsOneWidget, reason: id);
        }
        tester.takeException();
      });
    });
  });
}
