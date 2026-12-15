import 'dart:collection';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/workspaces/active_workspace.dart';
import 'package:aura_client/features/engineering/data/cloud_execution.dart';
import 'package:aura_client/l10n/l10n.dart';

/// A tool a persona's grant names that this caller cannot use here (`unavailable_tools` of
/// `GET /api/v3/agents`, ADR-058). [reason] is `not_registered` (this server does not offer it) or
/// `not_permitted` (the caller's role or plan does not include it); anything else a newer server
/// sends is kept as it came. [condition] is the operator's setting that would turn the tool on: it
/// is for an operator, so no screen shows it to a person.
class UnavailableTool {
  const UnavailableTool({required this.name, required this.reason, this.condition});

  final String name;
  final String reason;
  final String? condition;

  static const notRegistered = 'not_registered';
  static const notPermitted = 'not_permitted';

  static List<UnavailableTool> listFrom(Object? raw) => [
        for (final t in raw is List ? raw : const [])
          if (t is Map && t['name'] is String)
            UnavailableTool(
              name: t['name'] as String,
              reason: t['reason']?.toString() ?? notRegistered,
              condition: t['condition'] as String?,
            ),
      ];
}

/// One persona from `GET /api/v3/agents` (`aura_core/agents/registry.py`'s
/// `AgentRegistry`, plus any `bp_*` agents a deployed blueprint adds).
class AgentInfo {
  final String id;

  /// A custom agent's own name (audit C7). Null for a built-in persona, whose label is localized
  /// by [personaDisplay].
  final String? name;
  final String description;
  final String version;
  // Whether *this caller's* granted capabilities satisfy the persona's required_capabilities
  // (backend-computed, `AgentRegistry.resolve()`'s own check mirrored for the client). A picker
  // must never let the user select a persona where this is false -- doing so doesn't error, it
  // silently answers as the orchestrator instead (see `requiredCapabilities` below).
  final bool usable;

  /// Whether this server has a model allowed to receive this persona's turns (audit E1). False
  /// for the Engineer on a server whose models may not see sensitive content: every turn would
  /// be refused. An older server does not say, which reads as true.
  final bool servable;
  // The capabilities `AgentRegistry.resolve()` requires before it will resolve to this persona
  // rather than silently falling back to the orchestrator. Empty for personas with no gate.
  final Set<String> requiredCapabilities;
  // Null means "no restriction beyond the caller's own capabilities" (the orchestrator); a list
  // is this persona's actual tool grant.
  final List<String>? allowedTools;

  /// What this caller can use as this persona (`available_tools`): for the orchestrator that is every
  /// tool it may call, for any other persona the usable part of its grant. Empty from a server that
  /// does not say.
  final List<String> availableTools;

  /// Tools the grant names but this caller cannot use here, with why (INT-002). Empty from a server
  /// that does not say.
  final List<UnavailableTool> unavailableTools;
  final String riskCeiling;
  // True on the `engineer` row while this caller has no current Anthropic consent (D-03). The
  // send gate asks `/api/v3/engineering/consent` itself, which also says which notice version
  // the server requires; this is the same fact for anything that only has the agent list.
  final bool consentRequired;

  const AgentInfo({
    required this.id,
    required this.description,
    required this.version,
    this.name,
    this.usable = true,
    this.servable = true,
    this.requiredCapabilities = const {},
    this.allowedTools,
    this.availableTools = const [],
    this.unavailableTools = const [],
    this.riskCeiling = '',
    this.consentRequired = false,
  });

  factory AgentInfo.fromJson(Map<String, dynamic> json) {
    final rawRequired = json['required_capabilities'];
    final rawAllowed = json['allowed_tools'];
    final rawAvailable = json['available_tools'];
    return AgentInfo(
      id: json['id'] as String? ?? '',
      description: json['description'] as String? ?? '',
      version: json['version'] as String? ?? '',
      // Absent on an un-upgraded backend -- default true so an older server's behavior (no
      // client-side gating at all) is unchanged rather than everything becoming unselectable.
      usable: json['usable'] as bool? ?? true,
      servable: json['servable'] as bool? ?? true,
      requiredCapabilities: rawRequired is List
          ? rawRequired.map((c) => c.toString()).toSet()
          : const {},
      allowedTools: rawAllowed is List ? rawAllowed.map((t) => t.toString()).toList() : null,
      availableTools: rawAvailable is List ? rawAvailable.map((t) => t.toString()).toList() : const [],
      unavailableTools: UnavailableTool.listFrom(json['unavailable_tools']),
      riskCeiling: json['risk_ceiling'] as String? ?? '',
      // Absent on a backend without consent (and on every persona but Engineer).
      consentRequired: json['consent_required'] as bool? ?? false,
    );
  }
}

/// Icon + display label for a known persona id. Falls back to a
/// title-cased id + generic icon for anything the backend adds later that
/// this map doesn't know about yet, so a new persona never breaks the UI.
Map<String, (String, IconData)> _knownPersonas(AppLocalizations l10n) => {
      // ADR-079: the server picks the agent for each message. Before a reply says who answered,
      // the chat is simply talking to AURA.
      'auto': (l10n.chatPersonaAuto, Icons.auto_awesome_outlined),
      'orchestrator': (l10n.chatPersonaOrchestrator, Icons.hub_outlined),
      'task_planner': (l10n.chatPersonaTaskPlanner, Icons.checklist_outlined),
      'finance_advisor': (l10n.chatPersonaFinanceAdvisor, Icons.account_balance_outlined),
      'health_companion': (l10n.chatPersonaHealthCompanion, Icons.favorite_outline),
      'research_agent': (l10n.chatPersonaResearchAgent, Icons.travel_explore_outlined),
      'coding_agent': (l10n.chatPersonaCodingAgent, Icons.code_outlined),
      'decision_agent': (l10n.chatPersonaDecisionAgent, Icons.balance_outlined),
      // The gated persona backing tools/coding.py's sandbox + GitHub tools -- distinct from the
      // much weaker 'coding_agent' above (read-only tools, no capability gate).
      'engineer': (l10n.chatPersonaEngineer, Icons.build_circle_outlined),
    };

/// Labels are read in the language on screen ([currentL10n]) when called, i.e. at build time.
/// Invalidates [ref]'s provider when the app resumes. No-op where no binding exists yet (a plain
/// unit test reading the provider), since there is no app lifecycle to follow there.
void _refetchOnResume(Ref ref) {
  final AppLifecycleListener listener;
  try {
    listener = AppLifecycleListener(onResume: ref.invalidateSelf);
  } on Object {
    return;
  }
  ref.onDispose(listener.dispose);
}

/// Names of the person's custom agents by id, as the last `GET /agents` listed them, so every
/// place that labels a persona (picker, composer, message bubbles) shows the name, not a UUID.
final Map<String, String> _customAgentNames = {};

void rememberCustomAgentNames(Map<String, String> names) {
  _customAgentNames
    ..clear()
    ..addAll(names);
}

(String label, IconData icon) personaDisplay(String agentId) {
  final known = _knownPersonas(currentL10n)[agentId];
  if (known != null) return known;
  final custom = _customAgentNames[agentId];
  if (custom != null) return (custom, Icons.tune);
  // A custom agent this device has not listed yet (or one since deleted): never show its UUID.
  if (_uuidShape.hasMatch(agentId)) return (currentL10n.customAgentFallbackName, Icons.tune);
  final label = agentId
      .split('_')
      .where((w) => w.isNotEmpty)
      .map((w) => '${w[0].toUpperCase()}${w.substring(1)}')
      .join(' ');
  return (label.isEmpty ? agentId : label, Icons.smart_toy_outlined);
}

/// Label + icon for an agent that answered or helped with a turn: a built-in persona id, a custom
/// agent's id, or `custom:<id>` as an automatic turn's route names it (ADR-079). [name] is the
/// name the server sent, used when this device has not listed that custom agent yet.
(String label, IconData icon) answeringAgentDisplay(String agentId, {String? name}) {
  const customPrefix = 'custom:';
  final id = agentId.startsWith(customPrefix) ? agentId.substring(customPrefix.length) : agentId;
  final (label, icon) = personaDisplay(id);
  final fromServer = name?.trim() ?? '';
  if (_customAgentNames[id] == null && _uuidShape.hasMatch(id) && fromServer.isNotEmpty) {
    return (fromServer, icon);
  }
  return (label, icon);
}

final _uuidShape = RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$');

/// Live persona list from the backend. Replaces the client's previously
/// hardcoded list, which named a non-existent "academic_coach" and was
/// missing research_agent/coding_agent/decision_agent -- verified against
/// aura_core/prompts/library.py's actual AGENT_PROMPT_IDS.
///
/// Through [AuraApiClient] (INT-024): attestation headers, one retry on 401, and a deadline --
/// a bare `http.get` had none of the three, so an expired token showed as "failed to load".
///
/// G-15: refetched when the app comes back to the foreground, so a capability granted (or
/// revoked) while it was in the background shows without a restart; the persona picker's error
/// view also offers Retry.
///
/// Fetched again when the active workspace changes: `usable` for the Engineer depends on the
/// active workspace's plan, so switching to a team that includes it must unlock it at once.
final agentsProvider = FutureProvider<List<AgentInfo>>((ref) async {
  _refetchOnResume(ref);
  // The id only: a rename or a changed role (ActiveWorkspace.reconcile) changes no plan.
  ref.watch(activeWorkspaceProvider.select((w) => w?.id));
  final decoded = await ref.read(auraApiClientProvider).json(
        method: 'GET',
        path: '/api/v3/agents',
      );
  final rows = decoded['agents'];
  final elsewhere = decoded['engineer_workspaces'];
  final builtins = (rows is List ? rows : const [])
      .whereType<Map>()
      .map((a) => AgentInfo.fromJson(a.map((k, v) => MapEntry(k.toString(), v))))
      .toList();
  // The person's own agents (audit C7) follow the built-ins. Each runs on its base persona, so it
  // is selectable exactly when that persona is.
  final custom = decoded['custom_agents'];
  final customs = <AgentInfo>[
    for (final c in custom is List ? custom : const [])
      if (c is Map && c['id'] is String && c['name'] is String)
        AgentInfo(
          id: c['id'] as String,
          name: c['name'] as String,
          description: c['description']?.toString() ?? '',
          version: '',
          usable: builtins.where((b) => b.id == c['base_agent']).firstOrNull?.usable ?? true,
        ),
  ];
  rememberCustomAgentNames({for (final c in customs) c.id: c.name!});
  return AgentList(
    [...builtins, ...customs],
    engineerWorkspaces: (elsewhere is List ? elsewhere : const [])
        .whereType<Map>()
        .map((w) => WorkspaceSummary.fromJson(w.map((k, v) => MapEntry(k.toString(), v))))
        .where((w) => w.id.isNotEmpty)
        .toList(),
    execution: CloudExecution.fromJson(decoded['execution']),
  );
});

/// The persona list, plus the caller's *other* workspaces whose plan includes the Engineer
/// (`engineer_workspaces` on `/api/v3/agents`). Sign-in and pairing accept any of them, but a
/// turn uses the active workspace, so a team member whose own workspace has no Engineer is told
/// where it is and offered a switch instead of a dead end.
class AgentList extends UnmodifiableListView<AgentInfo> {
  AgentList(super.source, {this.engineerWorkspaces = const [], this.execution = CloudExecution.unknown});

  final List<WorkspaceSummary> engineerWorkspaces;

  /// What the server says cloud sessions can do for this caller (ADR-072); [CloudExecution.unknown]
  /// from a server that sends no `execution` block.
  final CloudExecution execution;
}

/// [AgentList.engineerWorkspaces] of the current list; empty while it loads, on an error, on an
/// older backend, and whenever the Engineer is usable where the person is.
final engineerWorkspacesProvider = Provider<List<WorkspaceSummary>>((ref) {
  final agents = ref.watch(agentsProvider).value;
  return agents is AgentList ? agents.engineerWorkspaces : const [];
});
