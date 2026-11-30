import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';

/// One task as `GET /api/v3/agents/tasks` and `POST /api/v3/agents/tasks` return it (ADR-043).
class AgentTask {
  const AgentTask({
    required this.id,
    required this.goal,
    required this.persona,
    required this.status,
    required this.createdAt,
    this.queuePosition,
    this.errorMessage,
    this.runId,
    this.resultMessage,
    this.resultTruncated = false,
    this.delivery,
    this.handoff,
    this.complexity,
  });

  final String id;
  final String goal;
  final String persona;

  /// queued | running | awaiting_approval | succeeded | failed | cancelled, and for an analyst's
  /// project plan plan_ready | plan_approved | plan_revised | plan_rejected (ADR-061); an unknown
  /// status is kept as the server sent it.
  final String status;
  final DateTime createdAt;
  final int? queuePosition;
  final String? errorMessage;
  final String? runId;

  /// `result.message`: the answer, or for `plan_ready` the analyst's plan. Only `GET` of one task
  /// carries it; the list carries a summary instead.
  final String? resultMessage;

  /// The answer was cut short by the server (a truncated plan cannot be approved).
  final bool resultTruncated;

  /// `{repo, base, target, mode, agent_branch?}` for a project task; null otherwise.
  final Map<String, dynamic>? delivery;

  /// `{to_task_id, kind}` on a decided plan, `{from_task_id, kind}` on the task it led to.
  final Map<String, dynamic>? handoff;

  /// `low` / `medium` / `high` from the approved plan (ADR-062); null otherwise.
  final String? complexity;

  /// The rating to show: the task's own, or for a plan awaiting review, read from the plan, so
  /// the person sees which model tier will build it before approving.
  String? get shownComplexity => complexity ?? (isPlanReady ? planComplexity(resultMessage ?? '') : null);

  bool get isFailed => status == 'failed';
  bool get isPlanReady => status == 'plan_ready';

  /// Still moving on the server: worth refreshing while someone looks at it.
  bool get isActive => status == 'queued' || status == 'running';

  factory AgentTask.fromJson(Map<String, dynamic> json, {Map<String, dynamic>? queue}) {
    final error = json['error'];
    final position = queue?['position'];
    final result = json['result'];
    final delivery = json['delivery'];
    final handoff = json['handoff'];
    return AgentTask(
      id: json['id']?.toString() ?? '',
      goal: json['goal']?.toString() ?? '',
      persona: json['persona']?.toString() ?? '',
      status: json['status']?.toString() ?? 'queued',
      createdAt: DateTime.tryParse(json['created_at']?.toString() ?? '') ?? DateTime.now(),
      queuePosition: position is int ? position : null,
      errorMessage: error is Map ? error['message']?.toString() : null,
      runId: json['run_id']?.toString(),
      resultMessage: result is Map ? result['message']?.toString() : null,
      resultTruncated: result is Map && result['truncated'] == true,
      delivery: delivery is Map ? _asMap(delivery) : null,
      handoff: handoff is Map ? _asMap(handoff) : null,
      complexity: const {'low', 'medium', 'high'}.contains(json['complexity']) ? json['complexity'] as String : null,
    );
  }
}

/// What the server said to a submission that it accepted.
class AgentTaskAccepted {
  const AgentTaskAccepted({required this.task, required this.idempotentReplay});

  final AgentTask task;

  /// True when the server had already accepted this `client_request_id` (HTTP 200): the earlier
  /// attempt got through and only its answer was lost, so nothing ran a second time.
  final bool idempotentReplay;
}

/// `low` / `medium` / `high` from a plan's Complexity section, read the way the server reads it
/// (`aura_core/domain/project.py`): any case, a `## Complexity` heading or a `Complexity:` label,
/// the first word after it. Anything else is null -- never a guessed tier.
String? planComplexity(String plan) {
  final match = RegExp(
    r'(?:^\s{0,3}#{1,6}\s*complexity\b[^\n]*\n|\bcomplexity\s*:)\s*\W*([A-Za-z]+)',
    caseSensitive: false,
    multiLine: true,
  ).firstMatch(plan);
  final word = match?.group(1)?.toLowerCase();
  return const {'low', 'medium', 'high'}.contains(word) ? word : null;
}

/// What a plan action answered: the task it created (`task`) and the plan task as it now is.
class PlanActionResult {
  const PlanActionResult({required this.task, this.planTask});

  final AgentTask task;
  final AgentTask? planTask;
}

Map<String, dynamic> _asMap(Object? value) =>
    value is Map ? value.map((k, v) => MapEntry(k.toString(), v)) : <String, dynamic>{};

/// Thin client for the agent task gateway (`/api/v3/agents/tasks`, ADR-043).
class AgentTaskRepository {
  AgentTaskRepository(this._api);

  final AuraApiClient _api;

  /// `POST /agents/tasks` with [clientRequestId] as the body field *and* the `Idempotency-Key`
  /// header (the server requires them to agree). The same id on every replay is what makes a
  /// double submit impossible: a repeat answers 200 with the same task instead of running again.
  ///
  /// Throws [AuraApiError] for every refusal (the caller decides what a 4xx versus a 5xx means)
  /// and for an unreachable server.
  Future<AgentTaskAccepted> submit({
    required String goal,
    required String clientRequestId,
    String? persona,
    String? priority,
  }) async {
    final response = await _api.request(
      method: 'POST',
      path: '/api/v3/agents/tasks',
      idempotencyKey: clientRequestId,
      body: {
        'goal': goal,
        'persona': ?persona,
        'priority': ?priority,
        'client_request_id': clientRequestId,
      },
    );
    if (response.statusCode != 200 && response.statusCode != 202) {
      throw AuraApiError.fromResponse(
        statusCode: response.statusCode,
        body: response.body,
        retryAfterHeader: response.headers['retry-after'],
        correlationId: response.headers['x-correlation-id'],
      );
    }
    Map<String, dynamic> map;
    try {
      map = _asMap(jsonDecode(response.body));
    } catch (_) {
      map = <String, dynamic>{};
    }
    return AgentTaskAccepted(
      task: AgentTask.fromJson(_asMap(map['task']), queue: _asMap(map['queue'])),
      idempotentReplay: map['idempotent_replay'] == true || response.statusCode == 200,
    );
  }

  /// `GET /agents/tasks/{id}`: one of the caller's tasks, with its full result. Throws
  /// [AuraApiError] (404 for a task that expired or is not the caller's).
  Future<AgentTask> get(String id) async {
    final decoded = await _api.json(method: 'GET', path: '/api/v3/agents/tasks/${Uri.encodeComponent(id)}');
    return AgentTask.fromJson(_asMap(decoded['task']), queue: _asMap(decoded['queue']));
  }

  /// `POST /agents/tasks/{id}/plan/approve`: the plan becomes an Engineer task (ADR-061). The
  /// same [clientRequestId] on a retry returns the same Engineer task instead of a second one.
  Future<PlanActionResult> approvePlan(String id, {String? clientRequestId}) =>
      _planAction(
        '/api/v3/agents/tasks/${Uri.encodeComponent(id)}/plan/approve',
        {'client_request_id': ?clientRequestId},
        clientRequestId,
      );

  /// `POST /agents/tasks/{id}/plan/feedback`: a revised plan is written as a new analyst task.
  Future<PlanActionResult> sendPlanFeedback(String id, String feedback, {String? clientRequestId}) =>
      _planAction(
        '/api/v3/agents/tasks/${Uri.encodeComponent(id)}/plan/feedback',
        {'feedback': feedback, 'client_request_id': ?clientRequestId},
        clientRequestId,
      );

  /// `POST /agents/tasks/{id}/plan/reject`: nothing runs.
  Future<AgentTask> rejectPlan(String id) async {
    final decoded = await _api.json(
      method: 'POST',
      path: '/api/v3/agents/tasks/${Uri.encodeComponent(id)}/plan/reject',
      body: const {},
    );
    return AgentTask.fromJson(_asMap(decoded['task']));
  }

  /// [path] is written out at each call site (not assembled here) so the API reachability scan
  /// (`aura_backend/scripts/api_reachability.py`) can see which routes the app calls.
  Future<PlanActionResult> _planAction(
    String path,
    Map<String, dynamic> body,
    String? clientRequestId,
  ) async {
    final decoded = await _api.json(
      method: 'POST',
      path: path,
      body: body,
      idempotencyKey: clientRequestId,
    );
    final plan = decoded['plan_task'];
    return PlanActionResult(
      task: AgentTask.fromJson(_asMap(decoded['task']), queue: _asMap(decoded['queue'])),
      planTask: plan is Map ? AgentTask.fromJson(_asMap(plan)) : null,
    );
  }

  /// `GET /agents/tasks`: the caller's own tasks, newest first.
  Future<List<AgentTask>> list({int limit = 20}) async {
    final decoded = await _api.json(method: 'GET', path: '/api/v3/agents/tasks?limit=$limit');
    final rows = decoded['tasks'];
    return (rows is List ? rows : const []).whereType<Map>().map((r) => AgentTask.fromJson(_asMap(r))).toList();
  }
}

final agentTaskRepositoryProvider = Provider<AgentTaskRepository>(
  (ref) => AgentTaskRepository(ref.read(auraApiClientProvider)),
);

/// Recent tasks the server holds for this person; `autoDispose` so the screen always reads fresh.
final agentTasksProvider = FutureProvider.autoDispose<List<AgentTask>>(
  (ref) => ref.read(agentTaskRepositoryProvider).list(),
);

/// One task by id, with its full result (the plan, for an analyst task).
final agentTaskProvider = FutureProvider.autoDispose.family<AgentTask, String>(
  (ref, id) => ref.read(agentTaskRepositoryProvider).get(id),
);
