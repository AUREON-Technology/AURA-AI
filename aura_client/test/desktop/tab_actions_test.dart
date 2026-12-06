import 'package:aura_client/desktop/editor/editor_tab.dart';
import 'package:aura_client/desktop/editor/tab_actions.dart';
import 'package:flutter_test/flutter_test.dart';

EditorTab _t(String id, {bool dirty = false, bool pinned = false}) => EditorTab(
      id: id,
      path: 'lib/$id.dart',
      title: '$id.dart',
      isDirty: dirty,
      isPinned: pinned,
      lastAccessed: DateTime(2026),
    );

void main() {
  final tabs = [_t('a'), _t('b', dirty: true), _t('c', pinned: true), _t('d')];

  test('next and previous wrap around', () {
    expect(adjacentTabId(tabs, 'a', 1), 'b');
    expect(adjacentTabId(tabs, 'd', 1), 'a');
    expect(adjacentTabId(tabs, 'a', -1), 'd');
    expect(adjacentTabId(tabs, null, 1), 'a');
    expect(adjacentTabId(tabs, null, -1), 'd');
    expect(adjacentTabId(const [], 'a', 1), isNull);
  });

  test('close scopes keep the target (others), skip pinned, and include unsaved', () {
    List<String> ids(TabCloseScope s, String target) =>
        tabsToClose(tabs, tabs.firstWhere((t) => t.id == target), s).map((t) => t.id).toList();
    expect(ids(TabCloseScope.others, 'a'), ['b', 'd']); // c is pinned
    expect(ids(TabCloseScope.toTheRight, 'a'), ['b', 'd']);
    expect(ids(TabCloseScope.toTheRight, 'd'), isEmpty);
    expect(ids(TabCloseScope.saved, 'a'), ['a', 'd']);
    expect(ids(TabCloseScope.all, 'a'), ['a', 'b', 'd']);
  });
}
