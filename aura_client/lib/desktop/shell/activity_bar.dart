/// Activity bar (the rail) for the Desktop IDE (docs/design/aura-ide/main-window.jpg).
///
/// Explorer, Search, Source Control and Agent (chats, tasks and approvals in one panel), and Settings at the
/// foot (2026-12-13, docs/plans/simpler-ide-layout_plan.md). The greyed items the design drew but
/// nothing was built behind (Connectors, Test & Debug, Remote Explorer, Extensions) are gone from the
/// bar; Search came back once it was built (2026-12-30). Go to File and the bottom panel are in the menus, on the keyboard and in the
/// command palette; the chat and the panel also have title bar toggles.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/inbox/ide_inbox.dart';
import 'package:aura_client/desktop/tasks/tasks_panel.dart' show waitingTaskCountProvider;
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/l10n/l10n.dart';

class ActivityBar extends ConsumerWidget {
  const ActivityBar({super.key, this.agentPanelFloating = false});

  /// The AI panel is floating over the content area (narrow windows), so a
  /// primary sidebar opened underneath it would not be visible.
  final bool agentPanelFloating;

  /// Opens [panel] in the primary sidebar, or closes it if it is already the
  /// one showing.
  ///
  /// A floating AI panel is drawn over the primary sidebar, so opening a
  /// primary panel underneath it would change nothing the user can see.
  /// Instead the click closes the AI panel and makes sure [panel] is the one
  /// revealed: one click reaches the destination that was asked for.
  void _openPrimary(
    LayoutNotifier notifier,
    LayoutState layoutState,
    PrimarySidebarPanel panel,
    void Function() show,
  ) {
    if (agentPanelFloating) {
      notifier.toggleSecondarySidebar();
      show();
      return;
    }
    if (layoutState.showPrimarySidebar && layoutState.primarySidebarPanel == panel) {
      notifier.togglePrimarySidebar();
    } else {
      show();
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final ideDensity = context.ideDensity;
    final palette = AuraPalette.of(context);
    final layoutState = ref.watch(layoutNotifierProvider);
    // The git status is only the open folder's own: after a switch to a folder that has not been
    // read, the previous one's changes are not this one's.
    final folder = ref.watch(workspaceNotifierProvider.select((w) => w.activeWorkspaceId));
    final changedFiles = ref.watch(
      gitNotifierProvider.select((g) => folder != null && g.workspaceId == folder ? g.files.length : 0),
    );
    // What waits for the person behind the Agent item: approvals, and tasks with a plan to review
    // or a call to approve.
    final int approvals = ref.watch(ideApprovalCountProvider);
    final int waitingTasks = ref.watch(waitingTaskCountProvider);
    final needsYou = approvals + waitingTasks;
    final gap = SizedBox(height: ideDensity.spacingScale * AuraSpacing.md);

    return Material(
      color: palette.background,
      child: SizedBox(
        width: ideDensity.activityBarWidth,
        child: Column(
          children: [
            // The items scroll in a window too short for them; Settings stays at the foot.
            Expanded(
              child: ScrollConfiguration(
                behavior: ScrollConfiguration.of(context).copyWith(scrollbars: false),
                child: SingleChildScrollView(
                  child: Column(
                    children: [
                      gap,
                      _ActivityItem(
                        icon: Icons.folder_outlined,
                        selectedIcon: Icons.folder,
                        label: l10n.ideActivityExplorer,
                        tooltip: l10n.ideActivityExplorerTooltip,
                        isSelected: layoutState.showPrimarySidebar &&
                            layoutState.primarySidebarPanel == PrimarySidebarPanel.explorer,
                        onTap: () {
                          final notifier = ref.read(layoutNotifierProvider.notifier);
                          _openPrimary(
                              notifier, layoutState, PrimarySidebarPanel.explorer, notifier.showExplorerPanel);
                        },
                        density: ideDensity,
                      ),
                      _ActivityItem(
                        icon: Icons.search,
                        selectedIcon: Icons.search,
                        label: l10n.ideActivitySearch,
                        tooltip: l10n.ideSearchTitle,
                        isSelected: layoutState.showPrimarySidebar &&
                            layoutState.primarySidebarPanel == PrimarySidebarPanel.search,
                        onTap: () {
                          final notifier = ref.read(layoutNotifierProvider.notifier);
                          _openPrimary(notifier, layoutState, PrimarySidebarPanel.search, notifier.showSearchPanel);
                        },
                        density: ideDensity,
                      ),
                      _ActivityItem(
                        icon: Icons.source_outlined,
                        selectedIcon: Icons.source,
                        label: l10n.ideActivitySourceControl,
                        tooltip: l10n.ideActivitySourceControl,
                        badgeCount: changedFiles,
                        badgeSemanticLabel: l10n.ideActivitySourceControlBadge,
                        isSelected: layoutState.showPrimarySidebar &&
                            layoutState.primarySidebarPanel == PrimarySidebarPanel.sourceControl,
                        onTap: () {
                          final notifier = ref.read(layoutNotifierProvider.notifier);
                          _openPrimary(
                            notifier,
                            layoutState,
                            PrimarySidebarPanel.sourceControl,
                            notifier.showSourceControlPanel,
                          );
                        },
                        density: ideDensity,
                      ),
                      _ActivityItem(
                        icon: Icons.auto_awesome_outlined,
                        selectedIcon: Icons.auto_awesome,
                        label: l10n.ideActivityAgent,
                        tooltip: l10n.ideActivityAgent,
                        // Only what waits for the person, so the badge means "something needs you".
                        badgeCount: needsYou,
                        badgeSemanticLabel: l10n.ideActivityAgentBadge,
                        isSelected: layoutState.showPrimarySidebar &&
                            layoutState.primarySidebarPanel == PrimarySidebarPanel.agent,
                        onTap: () {
                          final notifier = ref.read(layoutNotifierProvider.notifier);
                          _openPrimary(notifier, layoutState, PrimarySidebarPanel.agent, notifier.showAgentPanel);
                        },
                        density: ideDensity,
                      ),
                    ],
                  ),
                ),
              ),
            ),
            // The IDE's only visible way to Settings, and so to Profile and sign-out.
            _ActivityItem(
              icon: Icons.settings_outlined,
              selectedIcon: Icons.settings,
              label: l10n.ideActivitySettings,
              tooltip: l10n.ideActivitySettings,
              isSelected: layoutState.showSettings,
              // Again while Settings is open: brought back in front of anything floating over it,
              // on the category it already shows rather than back on the first one.
              onTap: () => ref.read(ideEventBusProvider).publish(ShowSettingsRequested(
                    layoutState.showSettings ? layoutState.settingsCategory : IdeSettingsCategory.commonlyUsed,
                  )),
              density: ideDensity,
            ),
            gap,
          ],
        ),
      ),
    );
  }
}

class _ActivityItem extends StatelessWidget {
  const _ActivityItem({
    required this.icon,
    required this.selectedIcon,
    required this.label,
    required this.isSelected,
    required this.onTap,
    required this.density,
    this.tooltip,
    this.badgeCount = 0,
    this.badgeSemanticLabel,
  });

  final IconData icon;
  final IconData selectedIcon;
  final String label;
  final bool isSelected;

  final VoidCallback onTap;
  final AuraIdeDensity density;

  /// The bar is icon-only, so without this the label exists for screen
  /// readers but not for sighted users hovering an unfamiliar glyph.
  final String? tooltip;

  /// Count of things needing attention behind this item. `0` renders nothing.
  final int badgeCount;

  /// The whole semantic label for a non-zero [badgeCount], e.g. "Source Control,
  /// 3 pending items" (localized, so the plural is the language's own). A bare
  /// number read aloud says nothing about what it counts, and a coloured dot
  /// says nothing at all.
  final String Function(int count)? badgeSemanticLabel;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final iconColor = isSelected ? palette.brand : palette.textSecondary;

    final badgeText = badgeCount > 99 ? '99+' : '$badgeCount';
    final semanticLabel = badgeCount > 0 && badgeSemanticLabel != null
        ? badgeSemanticLabel!(badgeCount)
        : label;

    return Semantics(
      button: true,
      label: semanticLabel,
      // Selection is otherwise conveyed by a tint and a 6px dot -- i.e. by
      // colour and a shape a screen reader never sees.
      selected: isSelected,
      enabled: true,
      child: Tooltip(
        message: tooltip ?? label,
        waitDuration: AuraMotion.emphasized,
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(AuraRadius.sm),
          // Keyboard focus needs to be visible, not just present: without a
          // focus colour a Tab-only user cannot tell which item is targeted.
          focusColor: palette.brand.withValues(alpha: 0.24),
          hoverColor: palette.brand.withValues(alpha: 0.06),
          child: Container(
            width: density.activityBarWidth,
            height: density.activityBarWidth,
            margin: EdgeInsets.symmetric(
              vertical: density.spacingScale * AuraSpacing.xs,
              horizontal: density.spacingScale * AuraSpacing.xs,
            ),
            decoration: BoxDecoration(
              color: isSelected ? palette.brand.withValues(alpha: 0.1) : Colors.transparent,
              borderRadius: BorderRadius.circular(AuraRadius.sm),
            ),
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Stack(
                  clipBehavior: Clip.none,
                  children: [
                    Icon(
                      isSelected ? selectedIcon : icon,
                      size: 20,
                      color: iconColor,
                    ),
                    if (badgeCount > 0)
                      PositionedDirectional(
                        top: -4,
                        end: -8,
                        // The count itself is the signal, not the colour --
                        // a badge that is only a coloured dot tells a
                        // colour-blind user nothing it doesn't tell everyone.
                        child: Container(
                          padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 1),
                          constraints: const BoxConstraints(minWidth: 14),
                          decoration: BoxDecoration(
                            // A count of work waiting, not an error.
                            color: palette.brand,
                            borderRadius: BorderRadius.circular(AuraRadius.pill),
                          ),
                          child: Text(
                            badgeText,
                            textAlign: TextAlign.center,
                            style: TextStyle(
                              fontSize: 9,
                              height: 1.2,
                              fontWeight: FontWeight.w700,
                              color: palette.onBrand,
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
                if (isSelected)
                  Container(
                    margin: const EdgeInsets.only(top: 2),
                    width: 6,
                    height: 6,
                    decoration: BoxDecoration(
                      color: palette.brand,
                      shape: BoxShape.circle,
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
