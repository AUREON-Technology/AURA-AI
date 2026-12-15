import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';

Map<String, dynamic> _asMap(Object? value) =>
    value is Map ? value.map((k, v) => MapEntry(k.toString(), v)) : <String, dynamic>{};

/// One agent run from `GET /api/v3/agents/runs/search` or `GET /api/v3/agents/runs/{id}`
/// (ADR-043 section 5). Distinct from [EngineerRun], which is one engineer *tool call*; this is a
/// whole run of an agent with its plan and tool counts.
class AgentRunSummary {
  const AgentRunSummary({
    required this.id,
    required this.agent,
    required this.status,
    required this.createdAt,
    required this.elapsedSeconds,
    required this.iterations,
    required this.planStepsTotal,
    required this.planStepsSucceeded,
    required this.toolCalls,
    required this.toolCallsOk,
    required this.tokensUsed,
    this.stopReason,
    this.exhaustedBudget,
    this.retryOf,
    this.goalPreview,
    this.tools = const [],
    this.matchedOn = const [],
  });

  final String id;
  final String agent;

  /// running | completed | partial | failed | awaiting_approval | budget_exhausted | ... (an
  /// unknown status is shown as sent).
  final String status;
  final DateTime createdAt;
  final double elapsedSeconds;
  final int iterations;
  final int planStepsTotal;
  final int planStepsSucceeded;
  final int toolCalls;
  final int toolCallsOk;
  final int tokensUsed;
  final String? stopReason;

  /// Which budget (`iterations`, `tokens`, ...) ended the run early (`exhausted_budget`); null when none did.
  final String? exhaustedBudget;

  /// The earlier run this one retries (`retry_of`), if any.
  final String? retryOf;

  /// Only present when the operator turned previews on; otherwise goal text is not stored.
  final String? goalPreview;
  final List<String> tools;
  final List<String> matchedOn;

  /// A run that did not do what it set out to. Rendered red *and* with words.
  bool get isFailed => status == 'failed' || status == 'budget_exhausted';

  factory AgentRunSummary.fromJson(Map<String, dynamic> json) {
    int asInt(Object? v) => v is num ? v.toInt() : 0;
    final preview = json['goal_preview']?.toString();
    String? text(Object? v) {
      final s = v?.toString();
      return s == null || s.isEmpty ? null : s;
    }

    return AgentRunSummary(
      id: json['id']?.toString() ?? '',
      agent: (json['agent_id'] ?? json['agent'])?.toString() ?? '',
      status: json['status']?.toString() ?? '',
      createdAt: DateTime.tryParse(json['created_at']?.toString() ?? '') ?? DateTime.now(),
      elapsedSeconds: json['elapsed_s'] is num ? (json['elapsed_s'] as num).toDouble() : 0,
      iterations: asInt(json['iterations']),
      planStepsTotal: asInt(json['plan_steps_total'] ?? json['plan_steps']),
      planStepsSucceeded: asInt(json['plan_steps_succeeded']),
      toolCalls: asInt(json['tool_calls']),
      toolCallsOk: asInt(json['tool_calls_ok']),
      tokensUsed: asInt(json['tokens_used']),
      stopReason: text(json['stop_reason']),
      exhaustedBudget: text(json['exhausted_budget']),
      retryOf: text(json['retry_of']),
      goalPreview: preview == null || preview.isEmpty ? null : preview,
      tools: (json['tools'] is List ? json['tools'] as List : const []).map((t) => t.toString()).toList(),
      matchedOn: (json['matched_on'] is List ? json['matched_on'] as List : const []).map((t) => t.toString()).toList(),
    );
  }
}

/// One step of a run: the timeline entry (`steps[]` of `GET /agents/runs/{id}`).
class AgentRunStep {
  const AgentRunStep({
    required this.seq,
    required this.iteration,
    required this.phase,
    required this.kind,
    required this.status,
    required this.createdAt,
    this.tool,
    this.errorKind,
  });

  final int seq;
  final int iteration;
  final String phase;
  final String kind;
  final String status;
  final DateTime createdAt;
  final String? tool;
  final String? errorKind;

  bool get isFailed => status == 'failed' || status == 'error' || errorKind != null;

  factory AgentRunStep.fromJson(Map<String, dynamic> json) {
    int asInt(Object? v) => v is num ? v.toInt() : 0;
    final tool = json['tool']?.toString();
    final errorKind = json['error_kind']?.toString();
    return AgentRunStep(
      seq: asInt(json['seq']),
      iteration: asInt(json['iteration']),
      phase: json['phase']?.toString() ?? '',
      kind: json['kind']?.toString() ?? '',
      status: json['status']?.toString() ?? '',
      createdAt: DateTime.tryParse(json['created_at']?.toString() ?? '') ?? DateTime.now(),
      tool: tool == null || tool.isEmpty ? null : tool,
      errorKind: errorKind == null || errorKind.isEmpty ? null : errorKind,
    );
  }
}

/// A run with its steps, in order (`GET /agents/runs/{id}`).
class AgentRunTimeline {
  const AgentRunTimeline({required this.run, required this.steps});

  final AgentRunSummary run;
  final List<AgentRunStep> steps;
}

/// One read of a run's step log (`GET /agents/runs/{id}/logs`): the steps after the `after_seq` that
/// was asked for, oldest first. A step here has the fields a step of `GET /agents/runs/{id}` has.
class RunLogPage {
  const RunLogPage({
    required this.runId,
    required this.status,
    required this.terminal,
    required this.steps,
    this.nextAfterSeq,
  });

  factory RunLogPage.fromJson(Map<String, dynamic> json) {
    final logs = json['logs'];
    final next = json['next_after_seq'];
    return RunLogPage(
      runId: json['run_id']?.toString() ?? '',
      status: json['status']?.toString() ?? '',
      terminal: json['terminal'] == true,
      steps: [
        if (logs is List)
          for (final row in logs)
            if (row is Map) AgentRunStep.fromJson(_asMap(row)),
      ]..sort((a, b) => a.seq.compareTo(b.seq)),
      nextAfterSeq: next is num ? next.toInt() : null,
    );
  }

  final String runId;
  final String status;

  /// The run has ended (any final status). Once it has and [nextAfterSeq] is null, nothing more comes.
  final bool terminal;
  final List<AgentRunStep> steps;

  /// More steps are waiting past this page: read again with this as `after_seq`, at once.
  final int? nextAfterSeq;

  /// Everything has been read: the run ended and no further page is waiting.
  bool get finished => terminal && nextAfterSeq == null;
}

/// What `POST /agents/runs/{id}/cancel` came to.
enum RunCancelOutcome {
  /// 202: the run was told to stop and does so at its next step boundary (a model call or tool already
  /// running finishes first).
  requested,

  /// 200 `orphaned`: no worker had touched the run for longer than any live run goes between saves,
  /// so the server closed it directly.
  orphaned,

  /// 409 `already_finished`: it ended before the request arrived.
  alreadyFinished,

  /// 409 `unavailable`: this deployment cannot cancel runs.
  unavailable,
}

/// One run in a [RunDay] (`items[]` of `GET /agents/runs/timeline`).
class RunDayItem {
  const RunDayItem({
    required this.id,
    required this.agent,
    required this.status,
    required this.createdAt,
    required this.elapsedSeconds,
    this.goalPreview,
  });

  factory RunDayItem.fromJson(Map<String, dynamic> json) {
    final preview = json['goal_preview']?.toString();
    return RunDayItem(
      id: json['id']?.toString() ?? '',
      agent: json['agent']?.toString() ?? '',
      status: json['status']?.toString() ?? '',
      createdAt: DateTime.tryParse(json['created_at']?.toString() ?? '') ?? DateTime.now(),
      elapsedSeconds: json['elapsed_s'] is num ? (json['elapsed_s'] as num).toDouble() : 0,
      goalPreview: preview == null || preview.isEmpty ? null : preview,
    );
  }

  final String id;
  final String agent;
  final String status;
  final DateTime createdAt;
  final double elapsedSeconds;
  final String? goalPreview;
}

/// One UTC day of runs with its totals (`days[]` of `GET /agents/runs/timeline`).
class RunDay {
  const RunDay({
    required this.date,
    required this.runs,
    required this.byStatus,
    required this.toolCalls,
    required this.tokensUsed,
    required this.elapsedSeconds,
    required this.items,
  });

  factory RunDay.fromJson(Map<String, dynamic> json) {
    int asInt(Object? v) => v is num ? v.toInt() : 0;
    final byStatus = _asMap(json['by_status']);
    final items = json['items'];
    return RunDay(
      // `YYYY-MM-DD`, a UTC day.
      date: DateTime.tryParse('${json['date']}T00:00:00Z') ?? DateTime.fromMillisecondsSinceEpoch(0, isUtc: true),
      runs: asInt(json['runs']),
      byStatus: {for (final e in byStatus.entries) e.key: asInt(e.value)},
      toolCalls: asInt(json['tool_calls']),
      tokensUsed: asInt(json['tokens_used']),
      elapsedSeconds: json['elapsed_s'] is num ? (json['elapsed_s'] as num).toDouble() : 0,
      items: [
        if (items is List)
          for (final i in items)
            if (i is Map) RunDayItem.fromJson(_asMap(i)),
      ],
    );
  }

  /// Midnight UTC of the day.
  final DateTime date;
  final int runs;
  final Map<String, int> byStatus;
  final int toolCalls;
  final int tokensUsed;
  final double elapsedSeconds;
  final List<RunDayItem> items;
}

/// `GET /agents/runs/timeline`: the person's runs grouped by UTC day, newest day first (the last 14
/// days unless asked otherwise).
class RunDayTimeline {
  const RunDayTimeline({required this.days, required this.totalRuns});

  final List<RunDay> days;
  final int totalRuns;
}

class RunSearchResult {
  const RunSearchResult({
    required this.query,
    required this.totalMatches,
    required this.runs,
    required this.goalTextSearchable,
    this.scopeNote,
  });

  final String query;
  final int totalMatches;
  final List<AgentRunSummary> runs;

  /// False unless the operator stores goal previews: the screen says what is being searched.
  final bool goalTextSearchable;
  final String? scopeNote;
}

/// What `POST /api/v3/agents/stop-all` reports (ADR-041): how many of the caller's turns it cancelled
/// and how many paired-desktop sessions it closed. [scope] is `this_process`: a turn held by another
/// gateway worker is not reached.
class StopAllResult {
  const StopAllResult({
    required this.turnsStopped,
    required this.desktopSessionsClosed,
    required this.scope,
    this.otherWorkersSignalled = false,
    this.tasksCancelled = 0,
    this.tasksCancelledByStatus = const {},
    this.tasksCancelFailed = 0,
  });

  final int turnsStopped;
  final int desktopSessionsClosed;
  final String scope;

  /// The server also told its other workers (a shared cache is configured), so a turn running there
  /// stops within about a second even though this process had none.
  final bool otherWorkersSignalled;

  /// Tasks of the person's task queue cancelled by the same press (queued, scheduled, running,
  /// awaiting approval, plan ready), and how many were in each state beforehand. A task that could
  /// not be cancelled is counted in [tasksCancelFailed], never silently dropped.
  final int tasksCancelled;
  final Map<String, int> tasksCancelledByStatus;
  final int tasksCancelFailed;

  bool get stoppedAnything =>
      turnsStopped > 0 || desktopSessionsClosed > 0 || tasksCancelled > 0;

  factory StopAllResult.fromJson(Map<String, dynamic> json) => StopAllResult(
        turnsStopped: json['turns_stopped'] is num ? (json['turns_stopped'] as num).toInt() : 0,
        desktopSessionsClosed:
            json['desktop_sessions_closed'] is num ? (json['desktop_sessions_closed'] as num).toInt() : 0,
        scope: json['scope']?.toString() ?? '',
        otherWorkersSignalled: json['other_workers_signalled'] == true,
        tasksCancelled: _intOf(json['tasks_cancelled']),
        tasksCancelledByStatus: _countsOf(json['tasks_cancelled_by_status']),
        tasksCancelFailed: _intOf(json['tasks_cancel_failed']),
      );

  static int _intOf(Object? v) => v is num ? v.toInt() : 0;

  static Map<String, int> _countsOf(Object? v) => v is Map
      ? {for (final e in v.entries) if (e.value is num) e.key.toString(): (e.value as num).toInt()}
      : const {};
}

/// How many turns a pause / resume / redirect reached. The server counts only the turns of the process
/// that answered; with a shared cache it also tells the other workers, which it reports as `flag: true`
/// with a count of 0 here. That is still "reached something", so it reads as at least one.
int _reached(Map<String, dynamic> decoded, String flag, String countKey) {
  final count = decoded[countKey] is num ? (decoded[countKey] as num).toInt() : 0;
  return count == 0 && decoded[flag] == true ? 1 : count;
}

class RunHistoryRepository {
  RunHistoryRepository(this._api);

  final AuraApiClient _api;

  /// `POST /agents/stop-all`: stop everything the person's agent is doing, now. Idempotent on the
  /// server (nothing running answers zeros), so it is safe to press twice. Never revokes devices from
  /// here: that is a separate, deliberate action.
  Future<StopAllResult> stopAll() async {
    final decoded = await _api.json(method: 'POST', path: '/api/v3/agents/stop-all', body: const {});
    return StopAllResult.fromJson(decoded);
  }

  /// `POST /agents/pause`: hold running turns at their next checkpoint (ADR-059). Returns how many.
  Future<int> pause() async {
    final decoded = await _api.json(method: 'POST', path: '/api/v3/agents/pause', body: const {});
    return _reached(decoded, 'paused', 'turns_paused');
  }

  /// `POST /agents/resume`: let paused turns carry on. Returns how many.
  Future<int> resume() async {
    final decoded = await _api.json(method: 'POST', path: '/api/v3/agents/resume', body: const {});
    return _reached(decoded, 'resumed', 'turns_resumed');
  }

  /// `POST /agents/redirect`: send [instruction] to running turns; they replan with it at the next
  /// checkpoint. Returns how many turns it reached (0 when nothing is running here).
  Future<int> redirect(String instruction) async {
    final decoded = await _api.json(
      method: 'POST', path: '/api/v3/agents/redirect', body: {'instruction': instruction});
    return _reached(decoded, 'redirected', 'turns_redirected');
  }

  /// `GET /agents/runs/search?q=&status=&limit=`. An empty [query] lists the newest runs.
  Future<RunSearchResult> search({String query = '', String? status, int limit = 30}) async {
    final params = <String, String>{
      if (query.trim().isNotEmpty) 'q': query.trim(),
      if (status != null && status.isNotEmpty) 'status': status,
      'limit': '$limit',
    };
    final decoded = await _api.json(
      method: 'GET',
      path: '/api/v3/agents/runs/search?${Uri(queryParameters: params).query}',
    );
    final scope = _asMap(decoded['search_scope']);
    final rows = decoded['runs'];
    return RunSearchResult(
      query: decoded['query']?.toString() ?? query,
      totalMatches: decoded['total_matches'] is num ? (decoded['total_matches'] as num).toInt() : 0,
      runs: (rows is List ? rows : const []).whereType<Map>().map((r) => AgentRunSummary.fromJson(_asMap(r))).toList(),
      goalTextSearchable: scope['goal_text_searchable'] == true,
      scopeNote: scope['note']?.toString(),
    );
  }

  /// `GET /agents/runs/timeline`: runs grouped by UTC day, newest day first. Empty (not an error) on a
  /// deployment that records no runs.
  Future<RunDayTimeline> daysTimeline() async {
    final decoded = await _api.json(method: 'GET', path: '/api/v3/agents/runs/timeline');
    final days = decoded['days'];
    final totals = _asMap(decoded['totals']);
    return RunDayTimeline(
      days: [
        if (days is List)
          for (final d in days)
            if (d is Map) RunDay.fromJson(_asMap(d)),
      ],
      totalRuns: totals['runs'] is num ? (totals['runs'] as num).toInt() : 0,
    );
  }

  /// `GET /agents/runs/{id}/logs?after_seq=`: the steps recorded after [afterSeq] (-1 for all), to
  /// follow a live run by passing the last `seq` back. Throws [AuraApiError] (404 for a run that is
  /// not the caller's or does not exist).
  Future<RunLogPage> logs(String runId, {int afterSeq = -1}) async {
    final decoded = await _api.json(
      method: 'GET',
      path: '/api/v3/agents/runs/${Uri.encodeComponent(runId)}/logs?after_seq=$afterSeq',
    );
    return RunLogPage.fromJson(decoded);
  }

  /// `POST /agents/runs/{id}/cancel`: asks a running run to stop at its next step boundary. The two
  /// 409s the server answers with are outcomes, not failures; anything else throws [AuraApiError].
  Future<RunCancelOutcome> cancel(String runId) async {
    final response = await _api.request(
      method: 'POST',
      path: '/api/v3/agents/runs/${Uri.encodeComponent(runId)}/cancel',
      body: const {},
    );
    if (response.statusCode == 202) return RunCancelOutcome.requested;
    if (response.statusCode == 200) return RunCancelOutcome.orphaned;
    final error = AuraApiError.fromResponse(
      statusCode: response.statusCode,
      body: response.body,
      retryAfterHeader: response.headers['retry-after'],
      correlationId: response.headers['x-correlation-id'],
    );
    if (response.statusCode == 409) {
      final reason = error.details['reason'];
      if (reason == 'already_finished') return RunCancelOutcome.alreadyFinished;
      if (reason == 'unavailable') return RunCancelOutcome.unavailable;
    }
    throw error;
  }

  /// `GET /agents/runs/{id}`: the run and its steps, oldest first.
  Future<AgentRunTimeline> timeline(String runId) async {
    final decoded = await _api.json(
      method: 'GET',
      path: '/api/v3/agents/runs/${Uri.encodeComponent(runId)}',
    );
    final steps = decoded['steps'];
    final parsed = (steps is List ? steps : const [])
        .whereType<Map>()
        .map((s) => AgentRunStep.fromJson(_asMap(s)))
        .toList()
      ..sort((a, b) => a.seq.compareTo(b.seq));
    return AgentRunTimeline(run: AgentRunSummary.fromJson(decoded), steps: parsed);
  }
}

final runHistoryRepositoryProvider = Provider<RunHistoryRepository>(
  (ref) => RunHistoryRepository(ref.read(auraApiClientProvider)),
);

/// The run timeline for one run id.
final agentRunTimelineProvider = FutureProvider.autoDispose.family<AgentRunTimeline, String>(
  (ref, runId) => ref.read(runHistoryRepositoryProvider).timeline(runId),
  retry: (_, _) => null,
);
