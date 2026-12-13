import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';

/// One tab of a hub page: its id in the address (`?tab=<id>`), its label and its body.
class HubTab {
  const HubTab({required this.id, required this.label, required this.builder});

  final String id;
  final String label;
  final WidgetBuilder builder;
}

/// A menu destination that gathers several existing pages under tabs (Plan, Library). Each tab's
/// body is the page itself without its own app bar, so it keeps its list, its actions and its
/// floating button. The tab the address names (`?tab=`) is shown first, and a later address that
/// names another tab switches to it.
class HubTabsPage extends StatefulWidget {
  const HubTabsPage({super.key, required this.title, required this.tabs, this.initialTab});

  final String title;
  final List<HubTab> tabs;

  /// The id of the tab to show; the first tab when null or unknown.
  final String? initialTab;

  @override
  State<HubTabsPage> createState() => _HubTabsPageState();
}

class _HubTabsPageState extends State<HubTabsPage> with SingleTickerProviderStateMixin {
  late final TabController _controller = TabController(
    length: widget.tabs.length,
    initialIndex: _indexOf(widget.initialTab),
    vsync: this,
  );

  int _indexOf(String? id) {
    final index = widget.tabs.indexWhere((tab) => tab.id == id);
    return index < 0 ? 0 : index;
  }

  @override
  void didUpdateWidget(HubTabsPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.initialTab != widget.initialTab && widget.initialTab != null) {
      _controller.animateTo(_indexOf(widget.initialTab));
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        leading: sideMenuLeading(context),
        title: Text(widget.title, style: Theme.of(context).textTheme.headlineMedium),
        bottom: TabBar(
          controller: _controller,
          isScrollable: true,
          tabAlignment: TabAlignment.start,
          tabs: [
            for (final tab in widget.tabs) Tab(key: ValueKey('hub-tab-${tab.id}'), text: tab.label),
          ],
        ),
      ),
      body: TabBarView(
        controller: _controller,
        children: [
          for (final tab in widget.tabs) Builder(key: ValueKey('hub-body-${tab.id}'), builder: tab.builder),
        ],
      ),
    );
  }
}
