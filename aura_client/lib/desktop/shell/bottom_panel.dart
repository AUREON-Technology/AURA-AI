/// Bottom panel for Desktop IDE (docs/design/aura-ide/bottom-panels.jpg).
///
/// Tabs for Terminal, Problems, Debug Console, Output and Jobs (the Engineer's background commands,
/// ADR-085); Ports and Comments, which are not built
/// yet, greyed beside them; and the button that hides the panel.
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/debug/debug_console_view.dart';
import 'package:aura_client/desktop/diagnostics/diagnostics_notifier.dart';
import 'package:aura_client/desktop/diagnostics/problems_panel.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/jobs/jobs_panel.dart';
import 'package:aura_client/desktop/output/output_panel.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/terminal/terminal_view.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Where [tab] sits in the tab strip below -- must match the order the tabs are declared in. The
/// enum's own order is not the strip's, so every value is mapped by name.
int bottomTabIndex(BottomTab tab) => switch (tab) {
      BottomTab.terminal => 0,
      BottomTab.problems => 1,
      BottomTab.debugConsole => 2,
      BottomTab.output => 3,
      BottomTab.jobs => 4,
    };

class BottomPanel extends ConsumerStatefulWidget {
  const BottomPanel({super.key});

  @override
  ConsumerState<BottomPanel> createState() => _BottomPanelState();
}

class _BottomPanelState extends ConsumerState<BottomPanel> with SingleTickerProviderStateMixin {
  late TabController _tabController;
  StreamSubscription<IdeEvent>? _eventSub;

  @override
  void initState() {
    super.initState();
    _tabController = TabController(length: 5, vsync: this);
    // `FocusTerminalRequested` was previously published (the Ctrl+`/Cmd+` shortcut,
    // "Open in Terminal" from the Explorer's context menu) with nothing ever subscribed to it --
    // this is that missing subscriber.
    _eventSub = ref.read(ideEventBusProvider).stream.listen((event) {
      if (event is FocusTerminalRequested) _tabController.animateTo(bottomTabIndex(BottomTab.terminal));
      if (event is ShowBottomTabRequested) _tabController.animateTo(bottomTabIndex(event.tab));
    });
  }

  @override
  void dispose() {
    _eventSub?.cancel();
    _tabController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final ideDensity = context.ideDensity;
    final problemsCount = ref.watch(diagnosticsNotifierProvider.select((s) => s.totalCount));

    // A tab's own padding and type, so the two that cannot be chosen sit level with the rest.
    Widget unavailable(String label) => AuraUnavailable(
          label: label,
          child: Padding(
            padding: kTabLabelPadding,
            child: Text(
              label,
              style: Theme.of(context).textTheme.titleSmall?.copyWith(color: palette.textSecondary),
            ),
          ),
        );

    return Material(
      color: palette.panel,
      child: Column(
        children: [
          // Tab bar
          Container(
            height: ideDensity.tabHeight,
            decoration: BoxDecoration(
              border: Border(bottom: BorderSide(color: palette.border, width: 1)),
            ),
            child: LayoutBuilder(
              builder: (context, constraints) => Row(
                children: [
                  Expanded(
                    child: Row(
                      children: [
                        Flexible(
                          child: TabBar(
                            controller: _tabController,
                            tabs: [
                              Tab(text: context.l10n.ideBottomTerminal),
                              Tab(
                                text: problemsCount > 0
                                    ? context.l10n.ideBottomProblemsCount(problemsCount)
                                    : context.l10n.ideBottomProblems,
                              ),
                              Tab(text: context.l10n.ideBottomDebugConsole),
                              Tab(text: context.l10n.ideBottomOutput),
                              Tab(text: context.l10n.ideBottomJobs),
                            ],
                            labelColor: palette.textPrimary,
                            unselectedLabelColor: palette.textSecondary,
                            indicatorColor: palette.brand,
                            indicatorWeight: 2,
                            tabAlignment: TabAlignment.start,
                            isScrollable: true,
                            dividerColor: Colors.transparent,
                            // With no divider to draw, the bar is only as wide as its tabs.
                            dividerHeight: 0,
                          ),
                        ),
                        // At most a third, scrolling past that: in a narrow panel the tabs that
                        // work keep the room.
                        ConstrainedBox(
                          constraints: BoxConstraints(maxWidth: constraints.maxWidth / 3),
                          child: SingleChildScrollView(
                            scrollDirection: Axis.horizontal,
                            child: Row(
                              children: [
                                unavailable(context.l10n.ideBottomPorts),
                                unavailable(context.l10n.ideBottomComments),
                              ],
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    tooltip: context.l10n.ideClosePanel,
                    onPressed: () => ref.read(layoutNotifierProvider.notifier).toggleBottomPanel(),
                    iconSize: 16,
                    visualDensity: VisualDensity.compact,
                    constraints: const BoxConstraints.tightFor(width: 32, height: 28),
                    padding: EdgeInsets.zero,
                    color: palette.textSecondary,
                    icon: const Icon(Icons.close),
                  ),
                ],
              ),
            ),
          ),
          // Tab content
          Expanded(
            child: TabBarView(
              controller: _tabController,
              children: const [
                TerminalView(),
                ProblemsPanel(),
                DebugConsoleView(),
                OutputPanel(),
                JobsPanel(),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
