/// The menu of every build but the desktop app (simpler app layout, 2026-12-13): Inbox, Chats,
/// Code, Plan, Library and Settings, and which of them each address belongs to.
library;

import 'package:aura_client/core/routing/app_destinations.dart';
import 'package:flutter_test/flutter_test.dart';

AppDestination _for(String location) => appDestinationFor(Uri.parse(location));

void main() {
  test('the menu, in order, and where each item goes', () {
    expect(AppDestination.values.map((d) => d.location), [
      '/inbox',
      '/chat',
      '/engineer-history',
      '/planner',
      '/library',
      '/settings',
    ]);
  });

  test('Ctrl+1, 2 and 3 still open Chats, Code and Settings', () {
    expect(appShortcutDestinations, [AppDestination.chats, AppDestination.code, AppDestination.settings]);
  });

  test('each address belongs to its item', () {
    final expected = {
      '/inbox': AppDestination.inbox,
      '/approvals': AppDestination.inbox,
      '/chat': AppDestination.chats,
      '/chat/abc': AppDestination.chats,
      '/engineer-history': AppDestination.code,
      '/engineer-history?tab=projects': AppDestination.code,
      '/engineer-projects': AppDestination.code,
      '/engineer-session/s1': AppDestination.code,
      '/planner': AppDestination.plan,
      '/planner?tab=goals': AppDestination.plan,
      '/tasks': AppDestination.plan,
      '/goals': AppDestination.plan,
      '/projects': AppDestination.plan,
      '/library': AppDestination.library,
      '/memory': AppDestination.library,
      '/knowledge': AppDestination.library,
      '/knowledge/graph': AppDestination.library,
      '/skills': AppDestination.library,
      '/custom-agents': AppDestination.library,
      '/tools': AppDestination.library,
      '/files': AppDestination.library,
      '/settings': AppDestination.settings,
      '/settings/connections': AppDestination.settings,
      '/profile': AppDestination.settings,
      '/appearance': AppDestination.settings,
      // `/plan` is the subscription page, under Settings; Plan is `/planner`.
      '/plan': AppDestination.settings,
    };
    for (final MapEntry(key: location, value: destination) in expected.entries) {
      expect(_for(location), destination, reason: location);
    }
  });

  test('a Code page opened from Settings belongs to Settings', () {
    expect(_for('/engineer-preferences?from=settings'), AppDestination.settings);
    expect(_for('/engineer-preferences'), AppDestination.code);
    // The value from before Settings was called You still means the same.
    expect(_for('/github-connect?from=you'), AppDestination.settings);
  });

  test('the Inbox, Plan and Library are pages of their own on the web, not beside Settings', () {
    for (final path in ['/inbox', '/approvals', '/planner', '/tasks', '/library', '/memory', '/knowledge/graph']) {
      expect(isMenuHubPath(path), isTrue, reason: path);
    }
    for (final path in ['/settings', '/profile', '/plan', '/chat', '/engineer-history', '/settings/help']) {
      expect(isMenuHubPath(path), isFalse, reason: path);
    }
  });
}
