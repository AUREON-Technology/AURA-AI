/// Old addresses of pages another page took over, or that the app no longer has (simpler app, steps 4
/// to 6): saved links, older alerts and the search of an older build still name them, and each opens
/// the page that has the thing now. These drive the app's real router, signed in.
library;

import 'package:aura_client/core/routing/router.dart';
import 'package:aura_client/features/library/presentation/library_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../desktop/ide_app_harness.dart';

const _phone = Size(400, 860);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final app = IdeAppHarness()..register();

  test('a half of Library, by its name or its old one', () {
    expect(LibraryTab.named('documents'), LibraryTab.documents);
    expect(LibraryTab.named('knowledge'), LibraryTab.documents);
    expect(LibraryTab.named('files'), LibraryTab.files);
    expect(LibraryTab.named(null), LibraryTab.files);
    expect(LibraryTab.named('nonsense'), LibraryTab.files);
  });

  test('the desktop app shows none of the moved pages, but keeps Tools', () async {
    Future<String?> redirect(String location) =>
        resolveAppRedirect(isLoggedIn: true, onboarded: true, location: location, desktop: true);
    for (final from in [...kMovedAddresses.keys, '/tasks', '/library']) {
      expect(await redirect(from), '/ide', reason: from);
    }
    expect(await redirect('/tools'), isNull);
    expect(movedRedirect('/permissions', desktop: true), isNull);
  });

  testWidgets('old addresses of Tasks and Library pages open the page that took over', (tester) async {
    await app.withApp(tester, TargetPlatform.android, size: _phone, (router, container) async {
      for (final (from, to) in [
        ('/planner', '/tasks'),
        ('/planner?tab=goals', '/tasks'),
        ('/goals', '/tasks'),
        ('/projects', '/tasks'),
        ('/knowledge', '/library?tab=documents'),
        ('/knowledge/graph', '/library?tab=documents'),
        ('/library?tab=knowledge', '/library?tab=knowledge'),
        ('/files', '/library?tab=files'),
      ]) {
        router.go(from);
        await settle(tester);
        expect(router.state.uri.toString(), to, reason: from);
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
        ('/library?tab=agents', '/settings/personalization'),
        ('/library?tab=tools', '/permissions'),
        ('/tools', '/permissions'),
        ('/custom-agents', '/settings/personalization'),
        ('/automations', '/settings/apps'),
        ('/feedback', '/settings/personalization'),
        ('/learning', '/settings/personalization'),
        ('/models', '/settings'),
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
}
