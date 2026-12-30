import 'router.dart' show ShellLayout;

/// The places of every build but the desktop IDE (simpler app, step 2, 2026-12-30), in the rail's
/// order on a wide window. On a phone the side menu shows Code, Tasks and Library as items; the chats
/// are the menu's own list, Notifications ([inbox]) its bell, and Settings the profile row.
enum AppDestination {
  chats('/chat'),
  code('/engineer-history'),
  plan('/planner'),
  library('/library'),
  inbox('/inbox'),
  settings('/settings');

  const AppDestination(this.location);

  /// Where choosing it goes.
  final String location;
}

/// The destinations Ctrl+1, Ctrl+2 and Ctrl+3 open: Chats, Code and Settings.
const appShortcutDestinations = [AppDestination.chats, AppDestination.code, AppDestination.settings];

/// The pages Tasks gathers under its tabs, by their own addresses.
const _planRoots = ['/planner', '/tasks', '/goals', '/projects'];

/// The pages Library gathers under its tabs, by their own addresses.
const _libraryRoots = ['/library', '/knowledge', '/memory', '/skills', '/custom-agents', '/tools', '/files'];

/// Notifications. What was approved and refused is a page of Settings > Permissions.
const _inboxRoots = ['/inbox'];

/// The destination [uri] belongs to, for the selected item. A Code page opened from Settings
/// (`?from=settings`) belongs to Settings; anything no other item stands for belongs to Settings.
AppDestination appDestinationFor(Uri uri) {
  final path = uri.path;
  bool under(String root) => path == root || path.startsWith('$root/');
  if (_inboxRoots.any(under)) return AppDestination.inbox;
  // The search opens from the chats' menu.
  if (path.startsWith('/chat') || path == '/search') return AppDestination.chats;
  if (ShellLayout.isEngineerPath(path) && !ShellLayout.isOpenedFromSettings(uri)) return AppDestination.code;
  if (_planRoots.any(under)) return AppDestination.plan;
  if (_libraryRoots.any(under)) return AppDestination.library;
  return AppDestination.settings;
}

/// Whether [path] is one of the menu's own pages that is not Settings: the web layout shows these
/// in a column of their own rather than beside the Settings menu.
bool isMenuHubPath(String path) {
  bool under(String root) => path == root || path.startsWith('$root/');
  return ['/search', ..._inboxRoots, ..._planRoots, ..._libraryRoots].any(under);
}
