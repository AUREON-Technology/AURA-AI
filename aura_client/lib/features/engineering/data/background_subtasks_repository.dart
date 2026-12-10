// Background sub-tasks: the work the model hands to another agent with `delegate_to_agent`
// (`background=true`) and that keeps running after the turn that started it (ADR-040, AG-016).
//
// Not the same thing as `/agents/tasks` (the person's own task queue, `AgentTaskRepository`):
// these are started by the model, live in the server's cache for about an hour
// (`AURA_REASONING_AGENT_TASK_TTL_S`) and are owner-scoped. The routes are `GET /agents/subtasks`,
// `GET /agents/subtasks/{id}` and `POST /agents/subtasks/{id}/cancel` (aura_core/api/v3.py).
//
// Off by default on the server (`AURA_REASONING_BACKGROUND_DELEGATION`): with it off every route
// answers 404 ("background delegation is not enabled on this deployment"), which is a normal
// state here, never a failure ([BackgroundSubtasks.available] is false).

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';

/// One background sub-task as the server shows it.
class BackgroundSubtask {
  const BackgroundSubtask({
    required this.id,
    required this.agent,
    required this.status,
    required this.subtask,
    this.createdAt,
    this.finishedAt,
    this.cancelRequested = false,
    this.result,
    this.error,
  });

  /// Null when the row is not usable (no id), so one bad row cannot hide the rest.
  static BackgroundSubtask? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['agent_task_id']?.toString() ?? '';
    if (id.isEmpty) return null;
    String? text(Object? v) {
      final s = v?.toString();
      return s == null || s.isEmpty ? null : s;
    }

    return BackgroundSubtask(
      id: id,
      agent: raw['agent']?.toString() ?? '',
      status: raw['status']?.toString() ?? '',
      subtask: raw['subtask']?.toString() ?? '',
      createdAt: _epoch(raw['created_at']),
      finishedAt: _epoch(raw['finished_at']),
      cancelRequested: raw['cancel_requested'] == true,
      result: text(raw['result']),
      error: text(raw['error']),
    );
  }

  final String id;

  /// The agent the work was handed to (`researcher`, `engineer`, ...), as the server names it.
  final String agent;

  /// `queued`, `running`, `succeeded`, `failed`, `cancelled` or `interrupted` (the server restarted
  /// or the worker was lost). An unknown status is kept as sent.
  final String status;

  /// What the model asked the agent to do, as it worded it (at most 500 characters).
  final String subtask;
  final DateTime? createdAt;
  final DateTime? finishedAt;

  /// A cancel was asked for and the worker running the task has not acted on it yet.
  final bool cancelRequested;

  /// The child's answer once it succeeded (at most 8,000 characters).
  final String? result;

  /// Why it failed (`deadline exceeded`, `cancelled`, `interrupted: ...`), as the server words it.
  final String? error;

  /// Still moving: worth polling, and the only state [BackgroundSubtasksRepository.cancel] acts on.
  bool get isActive => status == 'queued' || status == 'running';

  /// Ended without an answer, and not because the person stopped it.
  bool get isFailed => status == 'failed' || status == 'interrupted';

  /// `created_at` / `finished_at` are epoch seconds (`time.time()`); 0 or absent means unknown.
  static DateTime? _epoch(Object? value) => value is num && value > 0
      ? DateTime.fromMillisecondsSinceEpoch((value * 1000).round(), isUtc: true).toLocal()
      : null;
}

/// The person's background sub-tasks, newest first, and whether the server offers them at all.
class BackgroundSubtasks {
  const BackgroundSubtasks({required this.tasks, this.available = true});

  /// The server has no background delegation (404): show "not available", not an error.
  static const unavailable = BackgroundSubtasks(tasks: [], available: false);

  final List<BackgroundSubtask> tasks;
  final bool available;

  bool get hasActive => tasks.any((t) => t.isActive);
}

class BackgroundSubtasksRepository {
  BackgroundSubtasksRepository(this._api);

  final AuraApiClient _api;

  /// `GET /agents/subtasks?limit=`: newest first. A 404 (feature off) is [BackgroundSubtasks.unavailable];
  /// every other refusal throws [AuraApiError].
  Future<BackgroundSubtasks> list({int limit = 50}) async {
    try {
      final decoded = await _api.json(method: 'GET', path: '/api/v3/agents/subtasks?limit=$limit');
      final rows = decoded['tasks'];
      return BackgroundSubtasks(tasks: [
        if (rows is List)
          for (final row in rows) ?BackgroundSubtask.tryParse(row),
      ]);
    } on AuraApiError catch (e) {
      if (e.statusCode == 404) return BackgroundSubtasks.unavailable;
      rethrow;
    }
  }

  /// `GET /agents/subtasks/{id}`: one task as it is now, or null when it is gone (404: expired, after
  /// about an hour, or not the caller's, which the server does not tell apart).
  Future<BackgroundSubtask?> get(String id) async {
    try {
      final decoded = await _api.json(method: 'GET', path: '/api/v3/agents/subtasks/${Uri.encodeComponent(id)}');
      return BackgroundSubtask.tryParse(decoded);
    } on AuraApiError catch (e) {
      if (e.statusCode == 404) return null;
      rethrow;
    }
  }

  /// `POST /agents/subtasks/{id}/cancel`: stops a running one. A finished one comes back unchanged
  /// (the server does not refuse it). Throws [AuraApiError]: 404 when it expired (the record lives
  /// about an hour) or is not the caller's.
  ///
  /// A task running in another worker only gets a flag (`cancel_requested`) that its worker acts on
  /// within a poll interval, so the answer may still say `running`.
  Future<BackgroundSubtask> cancel(String id) async {
    final decoded = await _api.json(
      method: 'POST',
      path: '/api/v3/agents/subtasks/${Uri.encodeComponent(id)}/cancel',
      body: const {},
    );
    final task = BackgroundSubtask.tryParse(decoded);
    if (task == null) throw const AuraApiError(error: 'bad_response', message: 'bad_response', retryable: false);
    return task;
  }
}

final backgroundSubtasksRepositoryProvider = Provider<BackgroundSubtasksRepository>(
  (ref) => BackgroundSubtasksRepository(ref.read(auraApiClientProvider)),
);

/// The list. `autoDispose`, so it is read fresh whenever the screen opens; the page re-reads it
/// while something is running and the page is on screen.
final backgroundSubtasksProvider = FutureProvider.autoDispose<BackgroundSubtasks>(
  (ref) => ref.read(backgroundSubtasksRepositoryProvider).list(),
  retry: (_, _) => null,
);

/// One task by id, for its detail sheet.
final backgroundSubtaskProvider = FutureProvider.autoDispose.family<BackgroundSubtask?, String>(
  (ref, id) => ref.read(backgroundSubtasksRepositoryProvider).get(id),
  retry: (_, _) => null,
);
