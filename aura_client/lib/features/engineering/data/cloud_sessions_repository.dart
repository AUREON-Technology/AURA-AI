/// Client side of cloud sessions (ADR-072, WP-09): the `execution` availability block of
/// `GET /api/v3/agents`, the session record (`/api/v3/cloud/sessions`), the cloud consent notice
/// (`/api/v3/engineering/cloud-consent`) and the server-run turn (`detach` on `/chat/stream`,
/// `/chat/runs/{id}`, `/events`, `/stop`).
///
/// Every server feature behind this is OFF by default, so "the server says no" is a normal state
/// here, never an error: an older server sends no `execution` block at all ([CloudExecution.unknown]).
library;

import 'dart:async';
import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:http/http.dart' as http;

import 'package:aura_client/core/ai/chat_model_choice.dart';
import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart' show chatStreamBody;
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/config/backend_url_provider.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/security/device_validation_service.dart';
import 'package:aura_client/core/workspaces/active_workspace.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'cloud_execution.dart';

/// The latest `execution` block; [CloudExecution.unknown] while loading, on an error and on an
/// older server.
final cloudExecutionProvider = Provider<CloudExecution>((ref) {
  final agents = ref.watch(agentsProvider).value;
  return agents is AgentList ? agents.execution : CloudExecution.unknown;
});

/// Where the copy of a session's repository into its workspace stands (`clone` of a session, and of
/// `GET|POST /cloud/sessions/{id}/clone`; aura_core/domain/cloud_clone.py `CloneStatus`). It is a
/// checkout of the repository, not a copy of the conversation (ADR-072).
class CloudClone {
  const CloudClone({
    required this.state,
    this.phase = '',
    this.percent,
    this.reasonCode,
    this.message,
    this.attempts = 1,
  });

  /// Null when the map is not a clone state the server defines (the four states), so a shape this app
  /// does not know reads as "no clone", never as a half-filled one.
  static CloudClone? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final state = raw['state']?.toString();
    if (state == null || !const {'queued', 'cloning', 'ready', 'failed'}.contains(state)) return null;
    String? text(Object? v) {
      final s = v?.toString();
      return s == null || s.isEmpty ? null : s;
    }

    final percent = raw['percent'];
    return CloudClone(
      state: state,
      phase: raw['phase']?.toString() ?? state,
      percent: percent is num ? percent.toInt().clamp(0, 100) : null,
      reasonCode: text(raw['reason_code']),
      message: text(raw['message']),
      attempts: raw['attempts'] is num ? (raw['attempts'] as num).toInt() : 1,
    );
  }

  /// `queued`, `cloning`, `ready` or `failed`.
  final String state;

  /// What git is doing (`counting`, `receiving`, ...). Free-form on the server and not to switch on.
  final String phase;

  /// 0 to 100 where git reports one for the current step.
  final int? percent;

  /// Why it failed: `clone_repo_too_large`, `clone_too_many_files`, `clone_timeout`, `clone_failed`,
  /// `clone_interrupted`; any other is kept as sent.
  final String? reasonCode;

  /// The server's own wording of the failure (English).
  final String? message;
  final int attempts;

  bool get isActive => state == 'queued' || state == 'cloning';
  bool get isReady => state == 'ready';
  bool get isFailed => state == 'failed';
}

/// The turn that is running in a session now (`run` of the single-session read): what a page opened
/// halfway through it follows.
class CloudSessionRun {
  const CloudSessionRun({required this.runId, required this.status});

  static CloudSessionRun? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['run_id']?.toString() ?? '';
    return id.isEmpty ? null : CloudSessionRun(runId: id, status: raw['status']?.toString() ?? 'running');
  }

  final String runId;
  final String status;

  bool get isRunning => status == 'running';
}

/// One cloud session as `/cloud/sessions` shows it. [text], [output], [events] and [run] come only
/// from the single-session read.
class CloudSession {
  const CloudSession({
    required this.sessionId,
    required this.repo,
    required this.status,
    this.title = '',
    this.text = '',
    this.output = '',
    this.events = const [],
    this.created = false,
    this.updatedAt,
    this.archived = false,
    this.stoppedEarly,
    this.clone,
    this.run,
  });

  factory CloudSession.fromJson(Map<String, dynamic> json) => CloudSession(
        sessionId: json['session_id']?.toString() ?? '',
        repo: json['repo']?.toString() ?? '',
        status: json['status']?.toString() ?? 'running',
        title: json['title']?.toString() ?? '',
        text: json['text']?.toString() ?? '',
        output: json['output']?.toString() ?? '',
        events: [
          for (final e in (json['events'] is List ? json['events'] as List : const []))
            if (e is Map) e.map((k, v) => MapEntry(k.toString(), v)),
        ],
        created: json['created'] == true,
        updatedAt: DateTime.tryParse(json['updated_at']?.toString() ?? '')?.toLocal(),
        archived: json['archived_at'] != null,
        stoppedEarly: json['stopped_early']?.toString(),
        clone: CloudClone.tryParse(json['clone']),
        run: CloudSessionRun.tryParse(json['run']),
      );

  final String sessionId;
  final String repo;

  /// `running`, `waiting_approval`, `done`, `failed`, `stopped` or `expired`.
  final String status;
  final String title;
  final String text;
  final String output;

  /// The conversation the server kept, oldest first: what the person sent and what came back, one entry
  /// each (aura_core/domain/cloud_transcript.py). Empty from a server that keeps none.
  final List<Map<String, dynamic>> events;

  /// On a create: false when the person already had an open session for the repository and that one
  /// came back (200), not a new one.
  final bool created;

  /// The record's last change (`updated_at`), or null from a server that sends none.
  final DateTime? updatedAt;

  /// The person archived it: it no longer holds its repository's slot.
  final bool archived;

  /// Why the last turn left work undone once it ended: `allowance` (its
  /// [status] is then `failed`), `withheld`,
  /// `limit`, `unfinished` or `cut`; null when it did not (and from an older server).
  final String? stoppedEarly;

  /// The repository checkout's state; null until a clone was started (and from an older server).
  final CloudClone? clone;

  /// The running turn, or null when none is (and from an older server).
  final CloudSessionRun? run;
}

/// A cloud session's name from its first message: the first line with words in it, cut between words
/// at [max] characters. Empty for a blank message, which the server reads as untitled.
String cloudSessionTitleFrom(String message, {int max = 60}) {
  final line = message.split('\n').map((l) => l.replaceAll(RegExp(r'\s+'), ' ').trim()).firstWhere(
        (l) => l.isNotEmpty,
        orElse: () => '',
      );
  // By runes, so an emoji is not cut in half.
  final runes = line.runes.toList();
  if (runes.length <= max) return line;
  final cut = String.fromCharCodes(runes.take(max));
  final space = cut.lastIndexOf(' ');
  return '${(space > max ~/ 2 ? cut.substring(0, space) : cut).trimRight()}…';
}

/// `/api/v3/cloud/sessions`, through [AuraApiClient] (JWT, attestation, one retry on 401, a
/// deadline, an idempotency key on writes).
class CloudSessionsClient {
  CloudSessionsClient(this._api);

  final AuraApiClient _api;

  static const base = '/api/v3/cloud/sessions';

  Future<CloudSession> create(String repo, {String title = ''}) async => CloudSession.fromJson(
      await _api.json(method: 'POST', path: base, body: {'repo': repo, 'title': title}));

  Future<List<CloudSession>> list() async {
    final decoded = await _api.json(method: 'GET', path: base);
    final rows = decoded['sessions'];
    return [
      for (final r in rows is List ? rows : const [])
        if (r is Map) CloudSession.fromJson(r.map((k, v) => MapEntry(k.toString(), v))),
    ];
  }

  Future<CloudSession> get(String id) async =>
      CloudSession.fromJson(await _api.json(method: 'GET', path: '$base/${Uri.encodeComponent(id)}'));

  Future<CloudSession> archive(String id) async => CloudSession.fromJson(
      await _api.json(method: 'POST', path: '$base/${Uri.encodeComponent(id)}/archive'));

  Future<void> delete(String id) async {
    await _api.json(method: 'DELETE', path: '$base/${Uri.encodeComponent(id)}');
  }

  /// `POST /cloud/sessions/{id}/clone`: starts copying the session's repository into its workspace
  /// (or retries a failed copy). Answers at once: 202 when one was started, 200 when one is already
  /// running or done; either way the state comes back. Throws [AuraApiError]: one of
  /// [kCloudRefusalCodes] (the same per-request gate as opening a workspace), or 404 when this
  /// deployment has no cloning or the session is not the caller's.
  Future<CloudClone> startClone(String id) async {
    final decoded = await _api.json(method: 'POST', path: '/api/v3/cloud/sessions/${Uri.encodeComponent(id)}/clone');
    return _cloneOf(decoded);
  }

  /// `GET /cloud/sessions/{id}/clone`: the state now, or null when no clone was ever started. Throws
  /// [AuraApiError] (404: this deployment has no cloning).
  Future<CloudClone?> cloneStatus(String id) async {
    final decoded = await _api.json(method: 'GET', path: '/api/v3/cloud/sessions/${Uri.encodeComponent(id)}/clone');
    return CloudClone.tryParse(decoded['clone']);
  }

  static CloudClone _cloneOf(Map<String, dynamic> decoded) =>
      CloudClone.tryParse(decoded['clone']) ??
      (throw const AuraApiError(error: 'bad_response', message: 'bad_response', retryable: false));
}

final cloudSessionsClientProvider = Provider<CloudSessionsClient>(
  (ref) => CloudSessionsClient(ref.read(auraApiClientProvider)),
);

/// The person's cloud sessions, for the Engineer home. A server with cloud sessions off answers an
/// error: callers treat that as "none", never as a failure of the page.
final cloudSessionsListProvider = FutureProvider.autoDispose<List<CloudSession>>(
  (ref) => ref.read(cloudSessionsClientProvider).list(),
  retry: (_, _) => null,
);

/// What `GET|POST|DELETE /engineering/cloud-consent` answers.
class CloudConsent {
  const CloudConsent({
    required this.accepted,
    required this.currentVersion,
    required this.noticeKey,
    required this.noticeIsPlaceholder,
  });

  factory CloudConsent.fromJson(Map<String, dynamic> json) => CloudConsent(
        accepted: json['accepted'] == true,
        currentVersion: json['current_version']?.toString() ?? '',
        noticeKey: json['notice_key']?.toString() ?? '',
        // Missing means we cannot tell, which must read as "do not present it".
        noticeIsPlaceholder: json['notice_is_placeholder'] != false,
      );

  final bool accepted;
  final String currentVersion;
  final String noticeKey;

  /// The owner has not supplied the wording yet (ADR-072 "Owner steps"). The app then refuses to
  /// record agreement to it.
  final bool noticeIsPlaceholder;
}

/// Agreement to the cloud notice went to a server that requires a different version (409).
class CloudConsentVersionMismatch implements Exception {
  const CloudConsentVersionMismatch([this.currentVersion]);

  final String? currentVersion;
}

class CloudConsentClient {
  CloudConsentClient(this._api);

  final AuraApiClient _api;

  static const path = '/api/v3/engineering/cloud-consent';

  Future<CloudConsent> fetch() async => CloudConsent.fromJson(await _api.json(method: 'GET', path: path));

  /// Records agreement to [noticeVersion], which must be the version the person was shown.
  Future<CloudConsent> accept(String noticeVersion) async {
    try {
      return CloudConsent.fromJson(
          await _api.json(method: 'POST', path: path, body: {'notice_version': noticeVersion}));
    } on AuraApiError catch (e) {
      if (e.statusCode == 409 || e.error == 'consent_version_mismatch') {
        final current = e.details['current_version'];
        throw CloudConsentVersionMismatch(current is String ? current : null);
      }
      rethrow;
    }
  }

  Future<CloudConsent> withdraw() async =>
      CloudConsent.fromJson(await _api.json(method: 'DELETE', path: path));
}

final cloudConsentClientProvider = Provider<CloudConsentClient>(
  (ref) => CloudConsentClient(ref.read(auraApiClientProvider)),
);

/// The person's answer to the cloud notice, for the row in Settings that withdraws it.
final cloudConsentProvider = FutureProvider.autoDispose<CloudConsent>(
  (ref) => ref.read(cloudConsentClientProvider).fetch(),
  retry: (_, _) => null,
);

/// One held call of a cloud session, as `GET /cloud/sessions/{id}/approvals` lists it: which tool, and
/// what became of it. Never the arguments ([serverApprovalPreviewProvider] says what it would do).
class CloudApproval {
  const CloudApproval({
    required this.approvalId,
    required this.tool,
    required this.state,
    this.turnId,
    this.expiresAt,
  });

  static CloudApproval? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['approval_id']?.toString() ?? '';
    final state = raw['state']?.toString() ?? '';
    if (id.isEmpty || state.isEmpty) return null;
    return CloudApproval(
      approvalId: id,
      tool: raw['tool']?.toString() ?? '',
      state: state,
      turnId: raw['turn_id']?.toString(),
      expiresAt: DateTime.tryParse(raw['expires_at']?.toString() ?? ''),
    );
  }

  final String approvalId;
  final String tool;

  /// `pending`, `approved`, `rejected`, `expired` or `superseded`.
  final String state;
  final String? turnId;
  final DateTime? expiresAt;

  bool get isPending => state == 'pending';
}

/// A cloud session's held calls (KAN-336). Approving is not here: it is a new server-run turn
/// ([CloudRunsClient.start] with `approvalIds`), because the approval is released by resuming the turn
/// that held it.
class CloudApprovalsClient {
  CloudApprovalsClient(this._api);

  final AuraApiClient _api;

  static String _path(String sessionId) =>
      '${CloudSessionsClient.base}/${Uri.encodeComponent(sessionId)}/approvals';

  /// Newest first.
  Future<List<CloudApproval>> list(String sessionId) async {
    final body = await _api.json(method: 'GET', path: _path(sessionId));
    final rows = body['approvals'];
    return (rows is List ? rows : const []).map(CloudApproval.tryParse).whereType<CloudApproval>().toList();
  }

  /// Refuses one held call, which discards its whole turn. Throws [AuraApiError] 409 when it was already
  /// decided or has expired.
  Future<void> reject(String sessionId, String approvalId) async {
    await _api.json(method: 'POST', path: '${_path(sessionId)}/${Uri.encodeComponent(approvalId)}/reject');
  }
}

final cloudApprovalsClientProvider = Provider<CloudApprovalsClient>(
  (ref) => CloudApprovalsClient(ref.read(auraApiClientProvider)),
);

final cloudSessionApprovalsProvider = FutureProvider.autoDispose.family<List<CloudApproval>, String>(
  (ref, sessionId) => ref.read(cloudApprovalsClientProvider).list(sessionId),
  retry: (_, _) => null,
);

/// A started server-run turn.
class CloudRun {
  const CloudRun(this.runId);

  final String runId;
}

/// One page of a run's frames after a sequence number (`GET /chat/runs/{id}/events`).
class CloudRunPage {
  const CloudRunPage({
    required this.status,
    required this.frames,
    required this.lastSeq,
    required this.gap,
    required this.done,
  });

  factory CloudRunPage.fromJson(Map<String, dynamic> json) => CloudRunPage(
        status: json['status']?.toString() ?? 'running',
        frames: [
          for (final f in (json['frames'] is List ? json['frames'] as List : const []))
            if (f is Map) CloudRunFrame.fromJson(f.map((k, v) => MapEntry(k.toString(), v))),
        ],
        lastSeq: (json['last_seq'] as num?)?.toInt() ?? 0,
        gap: json['gap'] == true,
        done: json['done'] == true,
      );

  /// `running`, or an end state (`done`, `failed`, `stopped`, `waiting_approval`, `interrupted`, ...).
  final String status;
  final List<CloudRunFrame> frames;
  final int lastSeq;

  /// The requested sequence number is older than the retained window: earlier frames are gone.
  final bool gap;

  /// The run has ended and every frame has been read.
  final bool done;
}

class CloudRunFrame {
  const CloudRunFrame({required this.seq, required this.type, required this.data});

  factory CloudRunFrame.fromJson(Map<String, dynamic> json) => CloudRunFrame(
        seq: (json['seq'] as num?)?.toInt() ?? 0,
        type: json['type']?.toString() ?? '',
        data: json['data'] is Map ? (json['data'] as Map).map((k, v) => MapEntry(k.toString(), v)) : const {},
      );

  final int seq;
  final String type;
  final Map<String, dynamic> data;
}

/// Server-run turns of a cloud session (ADR-072 decision 1): the server holds the turn, this
/// device only follows it by sequence number, and Stop is an explicit request.
class CloudRunsClient {
  CloudRunsClient(this._ref, {http.Client? httpClient, AuraApiClient? api})
      : _http = httpClient,
        _apiOverride = api;

  final Ref _ref;
  final http.Client? _http;
  final AuraApiClient? _apiOverride;

  AuraApiClient get _api => _apiOverride ?? _ref.read(auraApiClientProvider);

  /// Longest one events request waits on the server for a new frame.
  static const pollWait = Duration(seconds: 20);

  /// Starts a turn on [sessionId] with `detach=true` and returns as soon as the server has created
  /// the run (the response headers carry `X-Run-Id`); the follower connection is dropped, which by
  /// design never stops the turn.
  ///
  /// With [approvalIds] the turn is the held one resumed: the server runs the calls it stored, with the
  /// held turn's own message in place of [message].
  ///
  /// Throws [AuraApiError]: 409 `turn_in_progress` (its `details`/body carry the running `run_id`),
  /// 400 `server_run_disabled`, or one of [kCloudRefusalCodes].
  Future<CloudRun> start({
    required String sessionId,
    required String message,
    List<String> approvalIds = const [],
  }) async {
    final backend = _ref.read(backendUrlProvider);
    // The session's own model and permission mode, chosen under its message box, as an ordinary chat
    // sends them.
    final choice = await _ref.read(chatModelChoiceStoreProvider).load(sessionId);
    final confirmed = _ref.read(chatModelConfirmationsProvider.notifier).consume(sessionId);
    final mode = await permissionModeForRequest(_ref, sessionId);
    final body = {
      ...chatStreamBody(
        message: message,
        sessionId: sessionId,
        agentId: 'engineer',
        approvalIds: approvalIds,
        modelFields: choice.toRequestFields(),
        confirmModelOverride: confirmed,
        permissionMode: mode == null ? null : cloudPermissionMode(mode),
      ),
      'detach': true,
    };
    final ownsClient = _http == null;
    final client = _http ?? http.Client();
    try {
      Future<http.StreamedResponse> send() async {
        final request = http.Request('POST', Uri.parse('$backend/api/v3/chat/stream'));
        request.headers['Content-Type'] = 'application/json';
        final token = await _ref.read(tokenManagerProvider).getValidAccessToken();
        if (token != null) request.headers['Authorization'] = 'Bearer $token';
        request.headers.addAll(await DeviceValidationService.requestHeaders());
        request.headers.addAll(await workspaceHeaders(_ref));
        request.body = jsonEncode(body);
        return client.send(request).timeout(const Duration(seconds: 30));
      }

      var response = await send();
      if (response.statusCode == 401) {
        _ref.read(tokenManagerProvider).invalidateAccessToken();
        await response.stream.drain<void>();
        response = await send();
      }
      if (response.statusCode != 200) {
        final text = await response.stream.bytesToString();
        final error = AuraApiError.fromResponse(
          statusCode: response.statusCode,
          body: text,
          retryAfterHeader: response.headers['retry-after'],
          correlationId: response.headers['x-correlation-id'],
        );
        throw _withBusyRunId(error, text);
      }
      final runId = response.headers['x-run-id'];
      if (runId == null || runId.isEmpty) {
        // A server that ignored `detach` would stream the turn attached to this connection and
        // stop it when we leave: never present that as a server-run turn.
        throw const AuraApiError(
          error: 'server_run_disabled',
          message: 'The server did not start a server-run turn.',
          retryable: false,
        );
      }
      unawaited(response.stream.listen((_) {}, onError: (_) {}).cancel());
      return CloudRun(runId);
    } finally {
      if (ownsClient) client.close();
    }
  }

  /// The gateway answers 409 `turn_in_progress` with `run_id` at the top level of the body, where
  /// [AuraApiError] keeps nothing; a caller needs it in `details` to follow the run that is busy.
  static AuraApiError _withBusyRunId(AuraApiError error, String body) {
    if (error.error != 'turn_in_progress' || error.details['run_id'] != null) return error;
    try {
      final decoded = jsonDecode(body);
      final runId = decoded is Map ? decoded['run_id']?.toString() : null;
      if (runId == null || runId.isEmpty) return error;
      return AuraApiError(
        error: error.error,
        message: error.message,
        retryable: error.retryable,
        statusCode: error.statusCode,
        retryAfter: error.retryAfter,
        correlationId: error.correlationId,
        details: {...error.details, 'run_id': runId},
      );
    } catch (_) {
      return error;
    }
  }

  /// Frames after [after]; long-polls up to [wait] on the server.
  Future<CloudRunPage> events(String runId, {int after = 0, Duration wait = pollWait}) async {
    final decoded = await _api.json(
      method: 'GET',
      path: '/api/v3/chat/runs/${Uri.encodeComponent(runId)}/events?after=$after&wait_s=${wait.inSeconds}',
      timeout: wait + const Duration(seconds: 15),
    );
    return CloudRunPage.fromJson(decoded);
  }

  /// Asks the run to stop; idempotent. Returns the run's status afterwards.
  Future<String> stop(String runId) async {
    final decoded = await _api.json(method: 'POST', path: '/api/v3/chat/runs/${Uri.encodeComponent(runId)}/stop');
    return decoded['status']?.toString() ?? 'stopped';
  }
}

final cloudRunsClientProvider = Provider<CloudRunsClient>((ref) => CloudRunsClient(ref));
