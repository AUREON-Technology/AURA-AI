/// What the editor tab bar's keyboard shortcuts and context menu decide, as plain functions.
library;

import 'package:aura_client/desktop/editor/editor_tab.dart';

/// The tab [delta] places from [activeId], wrapping at both ends; null with no tabs. With no
/// active tab, forwards starts at the first and backwards at the last.
String? adjacentTabId(List<EditorTab> tabs, String? activeId, int delta) {
  if (tabs.isEmpty) return null;
  final at = tabs.indexWhere((t) => t.id == activeId);
  if (at < 0) return delta >= 0 ? tabs.first.id : tabs.last.id;
  return tabs[(at + delta) % tabs.length].id;
}

enum TabCloseScope { others, toTheRight, saved, all }

/// The tabs a "Close ..." entry on [target] should try to close. Pinned tabs stay for every
/// scope but the tab's own Close. Unsaved tabs are included: closing them is the notifier's
/// call, and it keeps a dirty tab open rather than lose its edits.
List<EditorTab> tabsToClose(List<EditorTab> tabs, EditorTab target, TabCloseScope scope) {
  final at = tabs.indexWhere((t) => t.id == target.id);
  return [
    for (var i = 0; i < tabs.length; i++)
      if (!tabs[i].isPinned &&
          switch (scope) {
            TabCloseScope.others => tabs[i].id != target.id,
            TabCloseScope.toTheRight => at >= 0 && i > at,
            TabCloseScope.saved => !tabs[i].isDirty,
            TabCloseScope.all => true,
          })
        tabs[i],
  ];
}
