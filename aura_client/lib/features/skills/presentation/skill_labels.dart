// Words and icons for the built-in skills' groups and agents (2026-12-21). The server sends ids
// (`group`, `agents`); the app names them in the language on screen.
import 'package:flutter/material.dart';

import 'package:aura_client/l10n/l10n.dart';

/// The groups in the order the Skills page shows them. A group the server adds later shows after
/// these, under its own id.
const kSkillGroups = ['everyday', 'research', 'code', 'planning', 'money', 'decisions', 'health', 'product'];

String skillGroupLabel(AppLocalizations l10n, String group) => switch (group) {
      'everyday' => l10n.skillsGroupEveryday,
      'research' => l10n.skillsGroupResearch,
      'code' => l10n.skillsGroupCode,
      'planning' => l10n.skillsGroupPlanning,
      'money' => l10n.skillsGroupMoney,
      'decisions' => l10n.skillsGroupDecisions,
      'health' => l10n.skillsGroupHealth,
      'product' => l10n.skillsGroupProduct,
      _ => group,
    };

IconData skillGroupIcon(String group) => switch (group) {
      'research' => Icons.travel_explore_outlined,
      'code' => Icons.code_outlined,
      'planning' => Icons.checklist_outlined,
      'money' => Icons.account_balance_outlined,
      'decisions' => Icons.balance_outlined,
      'health' => Icons.favorite_outline,
      'product' => Icons.description_outlined,
      _ => Icons.auto_awesome_outlined,
    };

String skillAgentLabel(AppLocalizations l10n, String agent) => switch (agent) {
      'orchestrator' => l10n.chatPersonaOrchestrator,
      'task_planner' => l10n.chatPersonaTaskPlanner,
      'finance_advisor' => l10n.chatPersonaFinanceAdvisor,
      'health_companion' => l10n.chatPersonaHealthCompanion,
      'research_agent' => l10n.chatPersonaResearchAgent,
      'coding_agent' => l10n.chatPersonaCodingAgent,
      'decision_agent' => l10n.chatPersonaDecisionAgent,
      'engineer' => l10n.chatPersonaEngineer,
      'analyst' => l10n.skillsAnalyst,
      _ => agent,
    };

/// The language code the skill names follow: the app's own.
String skillLanguage(BuildContext context) => Localizations.localeOf(context).languageCode;

/// "Works with any agent" or "Works with Finance Advisor, Orchestrator".
String skillWorksWith(BuildContext context, List<String> agents) {
  final l10n = context.l10n;
  if (agents.isEmpty) return l10n.skillWorksWithAny;
  return l10n.skillWorksWith(agents.map((a) => skillAgentLabel(l10n, a)).join(', '));
}
