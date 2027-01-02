import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/config/backend_url_provider.dart';
import 'package:aura_client/core/files/file_details.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/security/device_validation_service.dart';
import 'package:aura_client/core/workspaces/active_workspace.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:http/http.dart' as http;
import 'package:aura_client/features/chat/data/turn_meta.dart' show PendingToolCall;
import 'package:aura_client/features/account/presentation/account_sections.dart' show saveDownloadProvider;
import 'package:url_launcher/url_launcher.dart';

/// Where a running task is in its plan (ADR-066): descriptions only, never a tool's arguments.
class TaskProgress {
  const TaskProgress({required this.done, required this.total, this.current});

  factory TaskProgress.fromJson(Map<String, dynamic> json) {
    final done = json['done'];
    final total = json['total'];
    final current = json['current']?.toString().trim();
    return TaskProgress(
      done: done is int ? done : 0,
      total: total is int ? total : 0,
      current: current == null || current.isEmpty ? null : current,
    );
  }

  final int done;
  final int total;
  final String? current;

  /// The 1-based number of the step running now (never past [total]).
  int get step => done + 1 > total ? total : done + 1;
}

/// Whether the person's computer (`aura_hostd`) is connected now: `GET /api/v3/runtime/status`.
/// Null when that cannot be told (no Engineer grant, offline): the composer then does not block.
final runtimeConnectedProvider = FutureProvider.autoDispose<bool?>((ref) async {
  try {
    final decoded = await ref.read(auraApiClientProvider).json(method: 'GET', path: '/api/v3/runtime/status');
    final connected = decoded['connected'];
    return connected is bool ? connected : null;
  } catch (_) {
    return null;
  }
});

/// One task as `GET /api/v3/agents/tasks` and `POST /api/v3/agents/tasks` return it (ADR-043).
class AgentTask {
  const AgentTask({
    required this.id,
    required this.goal,
    required this.persona,
    required this.status,
    required this.createdAt,
    this.attempts = 0,
    this.queuePosition,
    this.errorMessage,
    this.errorKind,
    this.errorDetails = const {},
    this.errorRetryable = false,
    this.startedAt,
    this.runId,
    this.resultMessage,
    this.resultTruncated = false,
    this.delivery,
    this.handoff,
    this.complexity,
    this.pendingCalls = const [],
    this.toolsUsed = const [],
    this.delivered,
    this.progress,
  });

  final String id;
  final String goal;
  final String persona;

  /// How many times the server has run this task. A person's retry makes it one more, so it is
  /// what keeps one tap on Retry from running the task twice (`retry-<id>-<attempts>`).
  final int attempts;

  /// The idempotency key of a person's retry of this failure. It changes with every attempt, so
  /// a second tap on the same failure is the same retry and the next failure is a new one.
  String get retryKey => 'retry-$id-$attempts';

  /// queued | running | awaiting_approval | succeeded | failed | cancelled, and for an analyst's
  /// project plan plan_ready | plan_approved | plan_revised | plan_rejected (ADR-061); an unknown
  /// status is kept as the server sent it.
  final String status;
  final DateTime createdAt;
  final int? queuePosition;
  final String? errorMessage;

  /// `error.kind` (e.g. `capability_unavailable`), so the page can say why in the person's words
  /// rather than the server's generic "The turn did not complete."
  final String? errorKind;
  final Map<String, dynamic> errorDetails;

  /// The failure is worth retrying (a restart's `interrupted`, a busy provider): Try again.
  final bool errorRetryable;
  final DateTime? startedAt;
  final String? runId;

  /// `result.message`: the answer, or for `plan_ready` the analyst's plan. Only `GET` of one task
  /// carries it; the list carries a summary instead.
  final String? resultMessage;

  /// The answer was cut short by the server (a truncated plan cannot be approved).
  final bool resultTruncated;

  /// `{repo, base, target, mode, agent_branch?}` for a project task; null otherwise.
  final Map<String, dynamic>? delivery;

  /// `{to_task_id, kind}` on a decided plan, `{from_task_id, kind}` on the task it led to. A
  /// follow-up message is `{from_task_id, kind: follow_up}`, and the task it continues gains
  /// `to_task_id` and `to_kind: follow_up` beside any link it had.
  final Map<String, dynamic>? handoff;

  /// This task is the person's follow-up message in a build.
  bool get isFollowUp => handoff?['kind'] == 'follow_up' && handoff?['from_task_id'] != null;

  /// The task a later message (or a decided plan) led to; null when nothing follows it.
  String? get nextTaskId => handoff?['to_task_id']?.toString();

  /// The person can send this build a follow-up from this task: an Engineer turn that has ended
  /// and that nothing has continued yet (the server's own rule, `POST .../follow-up`).
  bool get acceptsFollowUp =>
      persona != 'analyst' && const {'succeeded', 'failed', 'cancelled'}.contains(status) && nextTaskId == null;

  /// `low` / `medium` / `high` from the approved plan (ADR-062); null otherwise.
  final String? complexity;

  /// The calls the Engineer stopped on (`result.pending_tool_calls`): each is confirmed on its
  /// own (owner decision D-7) through `POST /agents/tasks/{id}/approve`.
  final List<PendingToolCall> pendingCalls;

  /// `result.tools_used`: what the task's turn ran.
  final List<String> toolsUsed;

  /// `{pr_url, artifact}`: what a project task has delivered so far (ADR-063).
  final Map<String, dynamic>? delivered;

  /// `{done, total, current}`: the steps the running turn has reported (ADR-066, UX-05). Null
  /// until the first step starts, and on a server that does not send it.
  final TaskProgress? progress;

  String? get deliveryMode => delivery?['mode']?.toString();
  String? get prUrl => delivered?['pr_url']?.toString();
  Map<String, dynamic>? get artifact {
    final value = delivered?['artifact'];
    return value is Map ? value.map((k, v) => MapEntry(k.toString(), v)) : null;
  }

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
    final progress = json['progress'];
    return AgentTask(
      progress: progress is Map ? TaskProgress.fromJson(_asMap(progress)) : null,
      id: json['id']?.toString() ?? '',
      goal: json['goal']?.toString() ?? '',
      persona: json['persona']?.toString() ?? '',
      attempts: (json['attempts'] as num?)?.toInt() ?? 0,
      status: json['status']?.toString() ?? 'queued',
      createdAt: DateTime.tryParse(json['created_at']?.toString() ?? '') ?? DateTime.now(),
      queuePosition: position is int ? position : null,
      errorMessage: error is Map ? error['message']?.toString() : null,
      errorKind: error is Map ? error['kind']?.toString() : null,
      errorDetails: error is Map && error['details'] is Map ? _asMap(error['details']) : const {},
      errorRetryable: error is Map && error['retryable'] == true,
      startedAt: DateTime.tryParse(json['started_at']?.toString() ?? ''),
      runId: json['run_id']?.toString(),
      resultMessage: result is Map ? result['message']?.toString() : null,
      resultTruncated: result is Map && result['truncated'] == true,
      delivery: delivery is Map ? _asMap(delivery) : null,
      handoff: handoff is Map ? _asMap(handoff) : null,
      complexity: const {'low', 'medium', 'high'}.contains(json['complexity']) ? json['complexity'] as String : null,
      pendingCalls: result is Map && result['pending_tool_calls'] is List
          ? (result['pending_tool_calls'] as List)
              .whereType<Map>()
              .map((c) => PendingToolCall.fromJson(_asMap(c)))
              .toList()
          : const [],
      toolsUsed: result is Map && result['tools_used'] is List
          ? (result['tools_used'] as List).map((t) => t.toString()).toList()
          : const [],
      delivered: json['delivered'] is Map ? _asMap(json['delivered']) : null,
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

/// One file attached to a project (`POST /agents/tasks/attachments`, ADR-064).
class TaskAttachment {
  const TaskAttachment({
    required this.id,
    required this.name,
    required this.bytes,
    required this.kind,
    required this.status,
    this.chars = 0,
    this.notes = const [],
    this.state = 'ready',
    this.details = FileDetails.none,
  });

  final String id;
  final String name;
  final int bytes;
  final String kind;

  /// `ready`, `reading` (the server is still at it; ask again with [taskAttachmentReaderProvider])
  /// or `failed`.
  final String state;

  /// The file's real type and how much of it was read; [FileDetails.none] from an older server.
  final FileDetails details;

  /// read | partly_read | unreadable: an image or audio file is attached and named, but its
  /// contents are not text the analyst can read.
  final String status;
  final int chars;
  final List<String> notes;

  factory TaskAttachment.fromJson(Map<String, dynamic> json) => TaskAttachment(
        id: json['id']?.toString() ?? '',
        name: json['name']?.toString() ?? '',
        bytes: (json['bytes'] as num?)?.toInt() ?? 0,
        kind: json['kind']?.toString() ?? '',
        status: json['status']?.toString() ?? 'unreadable',
        chars: (json['chars'] as num?)?.toInt() ?? 0,
        notes: (json['notes'] is List) ? [for (final n in json['notes'] as List) n.toString()] : const [],
        state: json['state']?.toString() ?? 'ready',
        // The archive's own list comes beside the details here, not inside them.
        details: FileDetails.fromJson(
            json['details'] is Map ? {...json['details'] as Map, 'members': json['members']} : null),
      );
}

/// Looks again at an attachment the server was still reading when it was uploaded.
final taskAttachmentReaderProvider = Provider<Future<TaskAttachment> Function(String id)>(
  (ref) => (id) async {
    final decoded = await ref.read(auraApiClientProvider).json(
          method: 'GET',
          path: '/api/v3/agents/tasks/attachments/${Uri.encodeComponent(id)}',
        );
    return TaskAttachment.fromJson(_asMap(decoded['attachment']));
  },
);

/// Uploads one file and answers what the server could read of it. A provider so tests can stand in
/// for the multipart request, which [AuraApiClient] does not carry (the knowledge upload builds its
/// own the same way).
final taskAttachmentUploaderProvider = Provider<Future<TaskAttachment> Function(String name, Uint8List bytes)>(
  (ref) => (name, bytes) => _uploadAttachment(ref, name, bytes),
);

/// The largest file a project attachment may be, from `GET /api/v3/capabilities`
/// (`agent_tasks.max_attachment_bytes`, INT-001). Null when the server does not say (an older
/// gateway) or cannot be asked: the server enforces its limit either way, this only lets the app
/// say so before it sends a file that cannot be accepted.
final taskAttachmentLimitProvider =
    FutureProvider.autoDispose<int?>((ref) async => (await ref.watch(taskAttachmentRulesProvider.future)).limit);

/// The limit above, and whether the server takes any type and says what it read of it (ADR-095).
final taskAttachmentRulesProvider = FutureProvider.autoDispose<({int? limit, bool anyType})>((ref) async {
  try {
    final decoded = await ref.read(auraApiClientProvider).json(method: 'GET', path: '/api/v3/capabilities');
    final tasks = decoded['agent_tasks'];
    final limit = tasks is Map ? tasks['max_attachment_bytes'] : null;
    return (
      limit: limit is num && limit > 0 ? limit.toInt() : null,
      anyType: tasks is Map && tasks['any_type'] == true,
    );
  } catch (_) {
    return (limit: null, anyType: false);
  }
});

Future<TaskAttachment> _uploadAttachment(Ref ref, String name, Uint8List bytes) async {
  final tokens = ref.read(tokenManagerProvider);
  final backend = ref.read(backendUrlProvider);
  // One client for the upload and its 401 re-send, closed when it is done (INT-004: each attempt used
  // to open a client and never close one -- the knowledge upload was fixed the same way, audit C8).
  final client = http.Client();
  Future<http.StreamedResponse> send() async {
    final token = await tokens.getValidAccessToken();
    final request = http.MultipartRequest('POST', Uri.parse('$backend/api/v3/agents/tasks/attachments?any_type=true'))
      ..files.add(http.MultipartFile.fromBytes('file', bytes, filename: name));
    if (token != null) request.headers['Authorization'] = 'Bearer $token';
    request.headers.addAll(await workspaceHeaders(ref));
    request.headers.addAll(await DeviceValidationService.requestHeaders());
    return client.send(request);
  }

  // The deadline covers reading the answer too, not just the first byte of it.
  Future<http.Response> exchange() async {
    var streamed = await send();
    if (streamed.statusCode == 401) {
      tokens.invalidateAccessToken();
      await streamed.stream.drain<void>(); // free the refused answer before re-sending
      streamed = await send();
    }
    return http.Response.fromStream(streamed);
  }

  try {
    final response = await exchange().timeout(const Duration(minutes: 5));
    if (response.statusCode != 201) {
      throw AuraApiError.fromResponse(statusCode: response.statusCode, body: response.body);
    }
    return TaskAttachment.fromJson(_asMap(_asMap(jsonDecode(response.body))['attachment']));
  } finally {
    client.close();
  }
}

/// The task's download is gone: never packaged, or past its keep time.
class ArtifactExpired implements Exception {
  const ArtifactExpired();
}

/// Opens a link outside the app (a pull request). A provider so tests can see what would open.
final taskLinkOpenerProvider = Provider<Future<bool> Function(Uri)>(
  (ref) => (uri) => launchUrl(uri, mode: LaunchMode.externalApplication),
);

/// Saves bytes as a file the person keeps; returns the file name, or null when they cancelled. Goes
/// through `saveDownload`, which is a Blob/anchor browser download on the web and a save dialog
/// elsewhere (`FilePicker.saveFile` is not implemented on the web and writes nothing on desktop).
/// A provider so tests can see what would be saved.
final taskFileSaverProvider = Provider<Future<String?> Function(String name, Uint8List bytes)>((ref) {
  final save = ref.watch(saveDownloadProvider);
  return (name, bytes) async => await save(fileName: name, bytes: bytes) ? name : null;
});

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
    List<String> attachments = const [],
    Map<String, dynamic>? delivery,
    String? workspaceRoot,
    bool desktopTaskIsolation = false,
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
        if (attachments.isNotEmpty) 'attachments': attachments,
        'delivery': ?delivery,
        // The folder on the person's computer the work goes to, in a worktree of its own.
        'workspace_root': ?workspaceRoot,
        if (desktopTaskIsolation) 'desktop_task_isolation': true,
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

  /// `POST /agents/tasks/{id}/follow-up`: the person's next message in a finished build. The
  /// server starts a new Engineer task on the same branch and pull request, carrying the build's
  /// conversation so far, and links it after [id]. The same [clientRequestId] on a retry returns
  /// the same task instead of a second one. Each task takes one follow-up: the next message goes
  /// from the newest task.
  Future<PlanActionResult> followUp(String id, String message, {String? clientRequestId}) =>
      _planAction(
        '/api/v3/agents/tasks/${Uri.encodeComponent(id)}/follow-up',
        {'message': message, 'client_request_id': ?clientRequestId},
        clientRequestId,
      );

  /// `GET /agents/tasks/{id}/thread`: every task of the build [id] belongs to (the plan, the
  /// Engineer's turns and each follow-up), oldest first.
  Future<List<AgentTask>> thread(String id) async {
    final decoded = await _api.json(method: 'GET', path: '/api/v3/agents/tasks/${Uri.encodeComponent(id)}/thread');
    final tasks = decoded['tasks'];
    return tasks is List ? tasks.whereType<Map>().map((t) => AgentTask.fromJson(_asMap(t))).toList() : const [];
  }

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

  /// `POST /agents/tasks/{id}/approve` with exactly [approvalIds]: the task resumes and runs only
  /// those calls, once (ADR-006). [clientRequestId] makes a retried approval return the same task.
  Future<AgentTask> approveCalls(String id, List<String> approvalIds, {String? clientRequestId}) async {
    final decoded = await _api.json(
      method: 'POST',
      path: '/api/v3/agents/tasks/${Uri.encodeComponent(id)}/approve',
      body: {'approval_ids': approvalIds, 'client_request_id': ?clientRequestId},
      idempotencyKey: clientRequestId,
    );
    return AgentTask.fromJson(_asMap(decoded['task']), queue: _asMap(decoded['queue']));
  }

  /// `POST /agents/tasks/{id}/retry`: a retryable failure runs again as the same task (ADR-065).
  /// [clientRequestId] makes a repeated tap, or a request the network dropped, the same retry: the
  /// server answers the second with the first's task instead of queueing the task again (FR-AG-02).
  Future<AgentTask> retry(String id, {String? clientRequestId}) async {
    final decoded = await _api.json(
      method: 'POST',
      path: '/api/v3/agents/tasks/${Uri.encodeComponent(id)}/retry',
      body: {'client_request_id': ?clientRequestId},
      idempotencyKey: clientRequestId,
    );
    return AgentTask.fromJson(_asMap(decoded['task']), queue: _asMap(decoded['queue']));
  }

  /// `POST /approvals/{id}/reject`: refuses the held turn (all of its calls) and, on the next read,
  /// the task it belongs to reads as declined (AP-06). A 404 or 409 means the server no longer
  /// holds it, which is the state wanted.
  Future<void> rejectHeldCall(String approvalId) async {
    try {
      await _api.json(
        method: 'POST',
        path: '/api/v3/approvals/${Uri.encodeComponent(approvalId)}/reject',
        body: const {},
      );
    } on AuraApiError catch (e) {
      if (e.statusCode == 404 || e.statusCode == 409) return;
      rethrow;
    }
  }

  /// `POST /agents/tasks/{id}/cancel`: stops the task; nothing held runs.
  Future<AgentTask> cancel(String id) async => (await cancelTask(id)).task;

  /// [cancel], with what the server said about it (UX-001): it stopped now, it will stop shortly
  /// (a task running on another server is flagged and stops within seconds), or the task had
  /// already finished and nothing changed.
  Future<TaskCancelResult> cancelTask(String id) async {
    final decoded = await _api.json(
      method: 'POST',
      path: '/api/v3/agents/tasks/${Uri.encodeComponent(id)}/cancel',
      body: const {},
    );
    final task = AgentTask.fromJson(_asMap(decoded['task']));
    final cancel = decoded['cancel'];
    // An older server sends no `cancel` block: it only ever answered after stopping the task.
    final accepted = cancel is Map ? cancel['accepted'] != false : true;
    return TaskCancelResult(task: task, accepted: accepted, stopped: task.status == 'cancelled');
  }

  /// `GET /agents/tasks/{id}/artifact`: the project's ZIP (ADR-063). Throws [ArtifactExpired] when
  /// the server no longer has it, [AuraApiError] for any other refusal.
  Future<Uint8List> downloadArtifact(String id) async {
    final response = await _api.request(
      method: 'GET',
      path: '/api/v3/agents/tasks/${Uri.encodeComponent(id)}/artifact',
      timeout: const Duration(seconds: 120),
    );
    if (response.statusCode == 404) throw const ArtifactExpired();
    if (response.statusCode != 200) {
      throw AuraApiError.fromResponse(
        statusCode: response.statusCode,
        body: response.body,
        correlationId: response.headers['x-correlation-id'],
      );
    }
    return response.bodyBytes;
  }

  /// `GET /agents/tasks`: the caller's own tasks, newest first.
  Future<List<AgentTask>> list({int limit = kAgentTaskListLimit}) async {
    final decoded = await _api.json(method: 'GET', path: '/api/v3/agents/tasks?limit=$limit');
    final rows = decoded['tasks'];
    return (rows is List ? rows : const []).whereType<Map>().map((r) => AgentTask.fromJson(_asMap(r))).toList();
  }
}

/// How many tasks the list asks for. The server has no cursor, so a list this long may be cut off,
/// and the page says so rather than hiding the older ones (UX-002).
const kAgentTaskListLimit = 20;

/// What a cancel did. [accepted] is false when the task had already finished (nothing changed);
/// [stopped] is false while a running task on another server is still being told to stop.
class TaskCancelResult {
  const TaskCancelResult({required this.task, required this.accepted, required this.stopped});

  final AgentTask task;
  final bool accepted;
  final bool stopped;
}

final agentTaskRepositoryProvider = Provider<AgentTaskRepository>(
  (ref) => AgentTaskRepository(ref.read(auraApiClientProvider)),
);

/// One project as the person thinks of it (UX-03): the analyst's plan, any revisions, and the
/// Engineer task the approved plan became, joined by their `handoff` links. A task with no links
/// (a chat-started task, an ordinary agent task) is a project of one.
class AgentProject {
  const AgentProject(this.tasks);

  /// Oldest first: the task the person submitted, then each one it led to.
  final List<AgentTask> tasks;

  AgentTask get first => tasks.first;
  AgentTask get latest => tasks.last;
  String get goal => first.goal;
  bool get built => tasks.any((t) => t.persona == 'engineer');
  int get revisions => tasks.where((t) => t.status == 'plan_revised').length;

  /// Not finished: worth a place on the Engineer page.
  bool get inProgress => const {'queued', 'running', 'awaiting_approval', 'plan_ready'}.contains(latest.status);
}

/// [tasks] (newest first, as the server lists them) as projects, newest activity first. A task
/// whose link points outside the list (an older page) starts its own chain; a cycle cannot loop.
List<AgentProject> groupProjects(List<AgentTask> tasks) {
  final byId = {for (final t in tasks) t.id: t};
  String? link(AgentTask t, String key) {
    final value = t.handoff?[key]?.toString();
    return value != null && byId.containsKey(value) ? value : null;
  }

  final projects = <AgentProject>[];
  final seen = <String>{};
  for (final start in tasks.reversed) {
    if (seen.contains(start.id) || link(start, 'from_task_id') != null) continue;
    final chain = <AgentTask>[];
    for (AgentTask? t = start; t != null && seen.add(t.id); t = byId[link(t, 'to_task_id')]) {
      chain.add(t);
    }
    projects.add(AgentProject(chain));
  }
  // Anything left (a chain whose start was not in the list) is shown on its own, never dropped.
  for (final t in tasks.reversed) {
    if (seen.add(t.id)) projects.add(AgentProject([t]));
  }
  projects.sort((a, b) => b.latest.createdAt.compareTo(a.latest.createdAt));
  return projects;
}

/// Why [task] failed, in the person's words: a known `error.kind` gets a real reason (a task the
/// server refused because no model may read its private content says so), anything else the
/// server's own message. Null when it did not fail.
String? agentTaskErrorText(AppLocalizations l10n, AgentTask task) {
  final kind = task.errorKind;
  if (kind == 'capability_unavailable' && task.errorDetails['data_classification'] == 'sensitive') {
    return l10n.agentTaskPrivateContentUnavailable;
  }
  if (kind == 'user_quota_exhausted') return l10n.agentTaskAllowanceSpent;
  if (kind == 'approval_rejected') return l10n.agentTaskDeclinedByYou;
  if (kind == 'all_providers_failed' || kind == 'capability_unavailable') return l10n.agentTaskModelUnavailable;
  return task.errorMessage;
}

/// The words for a refused task action, in the app's language. The server names the reason with a
/// stable code; the ones a person can actually meet get a sentence that says what to do (UX-001).
/// Anything else is the generic failure text.
String agentActionErrorText(AppLocalizations l10n, Object? error) {
  if (error is AuraApiError) {
    switch (error.error) {
      case 'plan_action_taken':
        return l10n.agentTaskErrPlanActionTaken;
      case 'task_not_retryable':
        return l10n.agentTaskErrNotRetryable;
      case 'approval_expired':
        return l10n.agentTaskErrApprovalExpired;
      case 'idempotency_in_progress':
        return l10n.agentTaskErrInProgress;
      case 'follow_up_taken':
        return l10n.agentTaskErrFollowUpTaken;
      case 'task_not_followable':
        return l10n.agentTaskErrNotFollowable;
    }
  }
  return AuraFailure.from(error).message;
}

/// Recent tasks the server holds for this person; `autoDispose` so the screen always reads fresh.
///
/// No automatic retry, like every provider here that feeds a screen: Riverpod's default re-runs a
/// failed load up to ten times over ~38 s and shows loading throughout, so an error (or a 404 for a
/// deleted task) would only surface after that long. The screens have their own Retry.
final agentTasksProvider = FutureProvider.autoDispose<List<AgentTask>>(
  (ref) => ref.read(agentTaskRepositoryProvider).list(),
  retry: (_, _) => null,
);

/// Every task of the build a task belongs to, oldest first (`GET .../thread`).
final agentTaskThreadProvider = FutureProvider.autoDispose.family<List<AgentTask>, String>(
  (ref, id) => ref.read(agentTaskRepositoryProvider).thread(id),
  retry: (_, _) => null,
);

/// One task by id, with its full result (the plan, for an analyst task).
final agentTaskProvider = FutureProvider.autoDispose.family<AgentTask, String>(
  (ref, id) => ref.read(agentTaskRepositoryProvider).get(id),
  retry: (_, _) => null,
);
