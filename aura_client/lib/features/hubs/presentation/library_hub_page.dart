import 'package:flutter/material.dart';

import 'package:aura_client/features/agents/presentation/custom_agents_page.dart';
import 'package:aura_client/features/generated_files/presentation/my_files_page.dart';
import 'package:aura_client/features/knowledge/presentation/knowledge_center_page.dart';
import 'package:aura_client/features/settings/presentation/tools_page.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'hub_tabs_page.dart';

/// Library (`/library`): the person's documents, their custom agents, the tools and the files AURA
/// made, under one menu item. `/knowledge`, `/custom-agents`, `/tools` and `/files` open its tabs.
/// Memory and skills are in Settings > Personalization.
class LibraryHubPage extends StatelessWidget {
  const LibraryHubPage({super.key, this.initialTab});

  static const path = '/library';

  /// The tab ids, in order, as `?tab=` names them.
  static const tabIds = ['knowledge', 'agents', 'tools', 'files'];

  final String? initialTab;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return HubTabsPage(
      title: l10n.sideMenuLibrary,
      initialTab: initialTab,
      tabs: [
        HubTab(id: 'knowledge', label: l10n.knowledgeTitle, builder: (_) => const KnowledgeCenterPage(embedded: true)),
        HubTab(id: 'agents', label: l10n.libraryTabAgents, builder: (_) => const CustomAgentsPage(embedded: true)),
        HubTab(id: 'tools', label: l10n.toolsTitle, builder: (_) => const ToolsPage(embedded: true)),
        HubTab(id: 'files', label: l10n.myFilesTitle, builder: (_) => const MyFilesPage(embedded: true)),
      ],
    );
  }
}
