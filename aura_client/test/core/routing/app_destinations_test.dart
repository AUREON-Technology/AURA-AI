/// The places of every build but the desktop app (simpler app, step 2, 2026-12-30): Chats, Code,
/// Tasks, Library, Notifications and Settings, and which of them each address belongs to.
library;

import 'package:aura_client/core/routing/app_destinations.dart';
import 'package:flutter_test/flutter_test.dart';

AppDestination _for(String location) => appDestinationFor(Uri.parse(location));

void main() {
  test('the places, in order, and where each item goes', () {
    expect(AppDestination.values.map((d) => d.location), [
      '/chat',
      '/engineer-history',
      '/planner',
      '/library',
      '/inbox',
      '/settings',
    ]);
  });

  test('Ctrl+1, 2 and 3 still open Chats, Code and Settings', () {
    expect(appShortcutDestinations, [AppDestination.chats, AppDestination.code, AppDestination.settings]);
  });

  test('each address belongs to its item', () {
    final expected = {
      '/inbox': AppDestination.inbox,
      // The history of approvals is a page of Settings > Permissions.
      '/approvals': AppDestination.settings,
      '/chat': AppDestination.chats,
      '/chat/abc': AppDestination.chats,
      '/search': AppDestination.chats,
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
      '/knowledge': AppDestination.library,
      '/knowledge/graph': AppDestination.library,
      '/custom-agents': AppDestination.library,
      '/tools': AppDestination.library,
      '/files': AppDestination.library,
      '/settings': AppDestination.settings,
      '/settings/apps': AppDestination.settings,
      // Settings > Personalization holds both.
      '/memory': AppDestination.settings,
      '/skills': AppDestination.settings,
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

  test('Notifications, Tasks and Library are pages of their own on the web, not beside Settings', () {
    for (final path in ['/inbox', '/search', '/planner', '/tasks', '/library', '/knowledge/graph']) {
      expect(isMenuHubPath(path), isTrue, reason: path);
    }
    for (final path in [
      '/settings', '/approvals', '/skills', '/profile', '/plan', '/chat', '/engineer-history', '/settings/help',
    ]) {
      expect(isMenuHubPath(path), isFalse, reason: path);
    }
  });
}
