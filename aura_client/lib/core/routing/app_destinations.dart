import 'router.dart' show ShellLayout;

/// The menu of every build but the desktop IDE (simpler app layout, 2026-12-13): the side menu's
/// items on a phone and the rail's on a wider window, in this order. Settings is the profile row on
/// a phone and the last item of the rail.
enum AppDestination {
  inbox('/inbox'),
  chats('/chat'),
  code('/engineer-history'),
  plan('/planner'),
  library('/library'),
  settings('/settings');

  const AppDestination(this.location);

  /// Where choosing it goes.
  final String location;
}

/// The destinations Ctrl+1, Ctrl+2 and Ctrl+3 open, as before the Inbox, Plan and Library were
/// added: Chats, Code and Settings.
const appShortcutDestinations = [AppDestination.chats, AppDestination.code, AppDestination.settings];

/// The pages Plan gathers under its tabs, by their own addresses.
const _planRoots = ['/planner', '/tasks', '/goals', '/projects'];

/// The pages Library gathers under its tabs, by their own addresses.
const _libraryRoots = ['/library', '/knowledge', '/memory', '/skills', '/custom-agents', '/tools', '/files'];

/// The pages the Inbox opens that belong to it.
const _inboxRoots = ['/inbox', '/approvals'];

/// The destination [uri] belongs to, for the selected item. A Code page opened from Settings
/// (`?from=settings`) belongs to Settings; anything no other item stands for belongs to Settings.
AppDestination appDestinationFor(Uri uri) {
  final path = uri.path;
  bool under(String root) => path == root || path.startsWith('$root/');
  if (_inboxRoots.any(under)) return AppDestination.inbox;
  if (path.startsWith('/chat')) return AppDestination.chats;
  if (ShellLayout.isEngineerPath(path) && !ShellLayout.isOpenedFromSettings(uri)) return AppDestination.code;
  if (_planRoots.any(under)) return AppDestination.plan;
  if (_libraryRoots.any(under)) return AppDestination.library;
  return AppDestination.settings;
}

/// Whether [path] is one of the menu's own pages that is not Settings: the web layout shows these
/// in a column of their own rather than beside the Settings menu.
bool isMenuHubPath(String path) {
  bool under(String root) => path == root || path.startsWith('$root/');
  return [..._inboxRoots, ..._planRoots, ..._libraryRoots].any(under);
}
