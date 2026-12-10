// A person's own agents (audit C7, `aura_core/api/agents.py`): a built-in persona narrowed by a
// name, an extra instruction and, optionally, a lower risk ceiling. The server enforces every limit
// (at most 20, names unique, never built on the Engineer, never wider than the base); this file
// only carries them.
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';

/// The server's limits, mirrored so a form can say them before a round trip.
const int maxCustomAgents = 20;
const int maxCustomAgentNameChars = 60;
const int maxCustomAgentDescriptionChars = 280;
const int maxCustomAgentInstructionChars = 4000;

/// The most tools a narrowed list may name (`MAX_TOOLS`). "No narrowing" (null) has no limit, so an
/// agent on a base with more tools than this can only be narrowed to this many.
const int maxCustomAgentTools = 64;

/// Built-in personas a custom agent may not be built on (`FORBIDDEN_BASE_AGENTS`).
const Set<String> forbiddenBaseAgents = {'engineer'};

/// Lowest first, as `RISK_NAMES` on the server.
const List<String> riskCeilings = ['PUBLIC', 'PERSONAL', 'CONFIDENTIAL', 'SYSTEM'];

/// Whether [id] is shaped like a custom agent's id (a UUID), as `is_custom_agent_id` checks.
bool isCustomAgentId(String id) =>
    RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$').hasMatch(id);

class CustomAgent {
  const CustomAgent({
    required this.id,
    required this.name,
    required this.baseAgent,
    this.description = '',
    this.instruction,
    this.allowedTools,
    this.riskCeiling,
    this.updatedAt,
  });

  final String id;
  final String name;
  final String description;
  final String baseAgent;

  /// Only on `GET /agents/{id}`; the list leaves it out.
  final String? instruction;

  /// Null: every tool of the base persona.
  final List<String>? allowedTools;
  final String? riskCeiling;
  final DateTime? updatedAt;

  factory CustomAgent.fromJson(Map<String, dynamic> json) {
    final tools = json['allowed_tools'];
    return CustomAgent(
      id: json['id']?.toString() ?? '',
      name: json['name']?.toString() ?? '',
      description: json['description']?.toString() ?? '',
      baseAgent: json['base_agent']?.toString() ?? 'orchestrator',
      instruction: json['instruction'] as String?,
      allowedTools: tools is List ? [for (final t in tools) t.toString()] : null,
      riskCeiling: json['risk_ceiling'] as String?,
      updatedAt: DateTime.tryParse(json['updated_at']?.toString() ?? ''),
    );
  }
}

Map<String, dynamic> _map(Object? v) =>
    v is Map ? v.map((k, value) => MapEntry(k.toString(), value)) : const <String, dynamic>{};

class CustomAgentsRepository {
  CustomAgentsRepository(this._api);
  final AuraApiClient _api;

  /// The caller's agents, from `GET /agents` (without their instructions).
  Future<List<CustomAgent>> list() async {
    final decoded = await _api.json(method: 'GET', path: '/api/v3/agents');
    final rows = decoded['custom_agents'];
    return [
      for (final r in rows is List ? rows : const [])
        if (r is Map) CustomAgent.fromJson(_map(r)),
    ];
  }

  /// `GET /agents/{id}`, with the instruction.
  Future<CustomAgent> get(String id) async =>
      CustomAgent.fromJson(await _api.json(method: 'GET', path: '/api/v3/agents/${Uri.encodeComponent(id)}'));

  Future<CustomAgent> create({
    required String name,
    required String baseAgent,
    String description = '',
    String instruction = '',
    String? riskCeiling,
    List<String>? allowedTools,
  }) async =>
      CustomAgent.fromJson(await _api.json(method: 'POST', path: '/api/v3/agents', body: {
        'name': name,
        'base_agent': baseAgent,
        'description': description,
        'instruction': instruction,
        'risk_ceiling': ?riskCeiling,
        'allowed_tools': ?allowedTools,
      }));

  /// `PATCH /agents/{id}` with what the form edits. The risk ceiling and the tool list are always
  /// sent, so clearing either back to the base persona's (null) is a change too.
  Future<CustomAgent> update(
    String id, {
    required String name,
    required String description,
    required String instruction,
    required String? riskCeiling,
    List<String>? allowedTools,
  }) async =>
      CustomAgent.fromJson(await _api.json(
        method: 'PATCH',
        path: '/api/v3/agents/${Uri.encodeComponent(id)}',
        body: {
          'name': name,
          'description': description,
          'instruction': instruction,
          'risk_ceiling': riskCeiling,
          'allowed_tools': allowedTools,
        },
      ));

  /// `POST /agents/{id}/clone`: a copy named "`<name> (copy)`" by the server, or a built-in turned
  /// into an editable agent of one's own.
  Future<CustomAgent> clone(String id) async => CustomAgent.fromJson(
        await _api.json(method: 'POST', path: '/api/v3/agents/${Uri.encodeComponent(id)}/clone', body: const {}),
      );

  Future<void> delete(String id) => _api.json(method: 'DELETE', path: '/api/v3/agents/${Uri.encodeComponent(id)}');
}

final customAgentsRepositoryProvider =
    Provider<CustomAgentsRepository>((ref) => CustomAgentsRepository(ref.read(auraApiClientProvider)));

final customAgentsProvider = FutureProvider.autoDispose<List<CustomAgent>>((ref) async {
  final agents = await ref.read(customAgentsRepositoryProvider).list();
  // The chat picker shows these too, from the same response: keep the two in step.
  rememberCustomAgentNames({for (final a in agents) a.id: a.name});
  return agents;
});
