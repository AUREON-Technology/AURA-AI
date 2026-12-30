import 'package:flutter/material.dart';

import 'package:aura_client/features/goals/presentation/goals_page.dart';
import 'package:aura_client/features/projects/presentation/projects_page.dart';
import 'package:aura_client/features/tasks/presentation/tasks_page.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'hub_tabs_page.dart';

/// Tasks (`/planner`; `/plan` is the subscription page): the person's tasks, with goals and life
/// projects under one menu item. `/tasks`, `/goals` and `/projects` open its tabs.
class PlannerHubPage extends StatelessWidget {
  const PlannerHubPage({super.key, this.initialTab});

  static const path = '/planner';

  /// The tab ids, in order, as `?tab=` names them.
  static const tabIds = ['tasks', 'goals', 'projects'];

  final String? initialTab;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return HubTabsPage(
      title: l10n.sideMenuTasks,
      initialTab: initialTab,
      tabs: [
        HubTab(id: 'tasks', label: l10n.sideMenuTasks, builder: (_) => const TasksPage()),
        HubTab(id: 'goals', label: l10n.goalsPageTitle, builder: (_) => const GoalsPage(embedded: true)),
        HubTab(id: 'projects', label: l10n.projectsTitle, builder: (_) => const ProjectsPage(embedded: true)),
      ],
    );
  }
}
