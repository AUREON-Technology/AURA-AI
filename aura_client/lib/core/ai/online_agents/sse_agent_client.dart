import 'package:aura_client/core/workspaces/active_workspace.dart';
import 'dart:async';
import 'dart:convert';
import 'dart:math';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:http/http.dart' as http;
import 'package:uuid/uuid.dart';
import '../../auth/token_manager.dart';
import '../../config/backend_url_provider.dart';
import '../../hostd/hostd_providers.dart';
import '../../platform/aura_platform.dart';
import '../../network/aura_api_error.dart';
import '../../security/device_validation_service.dart';
import '../chat_model_choice.dart';
import '../chat_permission_mode.dart';
import '../chat_plan_choice.dart';
import '../chat_previous_agent.dart';
import '../chat_remote_relay.dart';
import '../chat_repo_choice.dart';
import '../chat_skill_choice.dart';
import '../vision/chat_images.dart';
import '../../../features/chat/data/turn_meta.dart';
import '../../../features/engineering/data/cloud_sessions_repository.dart' show CloudRunPage, CloudRunsClient, cloudRunsClientProvider;
import 'llm_timeouts.dart';

enum SseEventKind { token, toolCalls, step, toolOutput, actions, citations, revision, loop, backup, run, done, error, unknown }

/// The agent loop's own frames (ADR-039, `aura_core/execution/loop_events.py`): the run stopped
/// because it was going in circles (`stuck`), the budget moved (`budget`), the context is filling
/// (`context_pressure`), the critic found something (`critic`), a pause ran out (`pause_timeout`),
/// or the user redirected it (`redirected`). They arrive as [SseEventKind.loop].
const kLoopFrameTypes = {
  'critic',
  'stuck',
  'budget',
  'context_pressure',
  'pause_timeout',
  'redirected',
  'redirect_failed',
};

/// One decoded frame from the `/api/v3/chat/stream` SSE stream
/// (`aura_core/kernel/kernel.py`'s `AIKernel.stream()`).
class SseChatEvent {
  final SseEventKind kind;
  final String? text;
  final List<dynamic>? actions;
  final String? message;

  /// The backend's error slug on an `error` frame (`aura_core/domain/errors.py`'s `kind`,
  /// e.g. `capability_unavailable`), so a caller can branch on it rather than on prose.
  final String? errorKind;

  /// Set on an `error` frame the output guard sent *after* the answer's tokens had already
  /// streamed (`kernel.py`: `"post_hoc": true`): the text on screen is what was withheld.
  final bool postHoc;

  /// Whether the backend says repeating the request could work (`retryable` on an `error` frame).
  /// Null against a backend that does not send it; callers must treat null as "unknown".
  final bool? retryable;
  final Object? details;
  final List<dynamic>? citations;
  final String? unknownType;
  final TurnMeta? turnMeta;
  final TurnStep? step;

  /// Why a `revision` frame replaced the answer: `output_guard_redaction` (a safety guard
  /// changed it) or `unbacked_action_claim` (the kernel appended a correction because the
  /// answer claimed an action no tool performed). Null against an older backend.
  final String? reason;

  /// For a [SseEventKind.loop] frame: its `type` (one of [kLoopFrameTypes]) and the rest of it.
  final String? loopType;
  final Map<String, dynamic>? loopData;

  /// For a [SseEventKind.toolOutput] frame (ADR-085): the tool printing (`run_command`) and which of
  /// its streams this chunk came from (`stdout` or `stderr`). The chunk itself is [text].
  final String? tool;
  final String? outputStream;

  /// For a [SseEventKind.run] event, which this client makes itself: the server holds the turn
  /// (ADR-072) under this id, and a lost connection does not end it.
  final String? runId;

  const SseChatEvent._({
    required this.kind,
    this.text,
    this.actions,
    this.message,
    this.errorKind,
    this.postHoc = false,
    this.retryable,
    this.details,
    this.citations,
    this.unknownType,
    this.turnMeta,
    this.step,
    this.reason,
    this.loopType,
    this.loopData,
    this.tool,
    this.outputStream,
    this.runId,
  });

  const SseChatEvent.run(String runId) : this._(kind: SseEventKind.run, runId: runId);

  /// Whether the server sends nothing after this event.
  bool get endsTurn => kind == SseEventKind.done || kind == SseEventKind.error;

  factory SseChatEvent.fromWire(String eventType, Map<String, dynamic> data) {
    switch (eventType) {
      case 'token':
        return SseChatEvent._(kind: SseEventKind.token, text: data['text'] as String?);
      case 'tool_calls':
        return SseChatEvent._(kind: SseEventKind.toolCalls, actions: data['calls'] as List<dynamic>?);
      case 'step':
        return SseChatEvent._(kind: SseEventKind.step, step: TurnStep.fromJson(data));
      case 'tool_output':
        // ADR-085: a running command's output, a chunk at a time, between its step frames. Shown
        // live under that step; the step's own result still carries what is kept.
        final chunk = data['data'];
        return SseChatEvent._(
          kind: SseEventKind.toolOutput,
          text: chunk is String ? chunk : (chunk?.toString() ?? ''),
          tool: data['tool']?.toString(),
          outputStream: data['stream'] == 'stderr' ? 'stderr' : 'stdout',
        );
      case 'actions':
        return SseChatEvent._(kind: SseEventKind.actions, actions: data['actions'] as List<dynamic>?);
      case 'citations':
        return SseChatEvent._(kind: SseEventKind.citations, citations: data['citations'] as List<dynamic>?);
      case 'revision':
        return SseChatEvent._(
          kind: SseEventKind.revision,
          text: data['text'] as String?,
          reason: data['reason'] as String?,
        );
      case 'backup':
        // AURA's own small model is about to answer, because nothing faster can: a minute or two.
        return const SseChatEvent._(kind: SseEventKind.backup);
      case 'error':
        return SseChatEvent._(
          kind: SseEventKind.error,
          message: data['message'] as String?,
          errorKind: data['error'] as String?,
          postHoc: data['post_hoc'] == true,
          retryable: data['retryable'] is bool ? data['retryable'] as bool : null,
          details: data['details'],
        );
      case 'done':
        return SseChatEvent._(
          kind: SseEventKind.done,
          citations: data['citations'] as List<dynamic>?,
          turnMeta: TurnMeta.fromJson(data),
        );
      default:
        if (kLoopFrameTypes.contains(eventType)) {
          return SseChatEvent._(
            kind: SseEventKind.loop,
            loopType: eventType,
            loopData: Map<String, dynamic>.of(data)..remove('type'),
          );
        }
        return SseChatEvent._(kind: SseEventKind.unknown, unknownType: eventType);
    }
  }
}

/// Parses a `text/event-stream` body delivered as arbitrary chunks into
/// complete [SseChatEvent]s.
///
/// Follows the event-stream rules a proxy or another server may rely on, not only the shape this
/// backend writes today: lines may end in `\r\n`, `\r` or `\n`; a field's colon may or may not
/// be followed by one space; and a frame may carry several `data:` lines, which are joined with
/// `\n` (audit UX-05: only the last one used to be kept, and `\r\n` frames never ended).
class SseFrameParser {
  final StringBuffer _buffer = StringBuffer();

  /// The `id` of the last complete frame: a server-run turn numbers its frames, and asking for the
  /// ones after this misses none and repeats none. Null for a stream without ids.
  int? lastId;

  List<SseChatEvent> feed(String chunk) {
    _buffer.write(chunk);
    var text = _buffer.toString();
    // A `\r` at the very end may be the first half of a `\r\n` split across chunks: keep it
    // back until the next chunk says which it was.
    final heldCr = text.endsWith('\r');
    if (heldCr) text = text.substring(0, text.length - 1);
    text = text.replaceAll('\r\n', '\n').replaceAll('\r', '\n');
    final frames = text.split('\n\n');

    final complete = frames.sublist(0, frames.length - 1);
    _buffer
      ..clear()
      ..write(frames.last);
    if (heldCr) _buffer.write('\r');

    final events = <SseChatEvent>[];
    for (final frame in complete) {
      final event = _parseFrame(frame);
      if (event != null) events.add(event);
    }
    return events;
  }

  SseChatEvent? _parseFrame(String frame) {
    String? eventType;
    final data = <String>[];
    for (final line in frame.split('\n')) {
      // An SSE comment, e.g. the server's `: keepalive` heartbeat. It exists only to keep bytes
      // flowing (and so the client's idle timeout from firing); it carries no event.
      if (line.isEmpty || line.startsWith(':')) continue;
      final colon = line.indexOf(':');
      final field = colon < 0 ? line : line.substring(0, colon);
      var value = colon < 0 ? '' : line.substring(colon + 1);
      if (value.startsWith(' ')) value = value.substring(1);
      if (field == 'event') eventType = value.trim();
      if (field == 'id') lastId = int.tryParse(value.trim()) ?? lastId;
      if (field == 'data') data.add(value);
    }
    if (eventType == null || data.isEmpty) return null;

    Map<String, dynamic> decoded = const {};
    try {
      final value = jsonDecode(data.join('\n'));
      if (value is Map<String, dynamic>) decoded = value;
    } catch (_) {}
    return SseChatEvent.fromWire(eventType, decoded);
  }
}

/// The `/api/v3/chat/stream` request body. `images` is omitted when empty, so a text turn is
/// exactly the body it was before images existed. `workspaceRoot` is omitted when null for the
/// same reason: it is the Desktop IDE's active workspace root (audit FSA-006), forwarded by the
/// backend to the paired daemon as the `cwd` of every command, and a turn from a surface with no
/// open workspace must look exactly as it did before the field existed.
Map<String, dynamic> chatStreamBody({
  required String message,
  required String sessionId,
  required String agentId,
  bool useKnowledge = true,
  bool useMemory = true,
  bool useTools = true,
  List<String> approvalIds = const [],
  int maxOutputTokens = 1024,
  double temperature = 0.3,
  List<ChatImageAttachment> images = const [],
  String? workspaceRoot,
  bool desktopTaskIsolation = false,
  String? hostDeviceId,
  String? remoteLinkId,
  String? previousAgent,
  Map<String, dynamic> modelFields = const {},
  bool confirmModelOverride = false,
  Map<String, dynamic> planFields = const {},
  Map<String, dynamic> repoFields = const {},
  String? place,
  Map<String, dynamic> skillFields = const {},
  String? permissionMode,
  List<ApprovalRemember> remember = const [],
  List<ApprovalEdit> approvalEdits = const [],
}) {
  // ADR-085: what to remember applies only to the calls approved by this very request.
  final remembered = [
    for (final item in remember)
      if (approvalIds.contains(item.approvalId)) item.toWire(),
  ];
  return {
    // The skill the person picked for this chat (`skill_id`); empty when AURA picks, so such a
    // turn is exactly the body it was before Use this skill existed.
    ...skillFields,
    // The chat's own repository for engineering work (`repo`); empty when none is chosen, so such
    // a turn is exactly the body it was before the Repository button existed.
    ...repoFields,
    // Where an Engineer turn works (`place`); omitted where the app does not say.
    "place": ?place,
    // The chat's own plan choice (`plan_mode`, `success_criteria`); empty for Automatic, so such a
    // turn is exactly the body it was before the plan sheet existed.
    ...planFields,
    // The chat's own model choice (`model`, or `routing_policy` / `require_local`); empty for
    // Automatic, so such a turn is exactly the body it was before the picker existed.
    ...modelFields,
    // The person confirmed sending this chat's content to the model they named, past its data
    // ceiling. Only meaningful with `model`; the server ignores it otherwise.
    if (confirmModelOverride && modelFields.containsKey('model')) "confirm_model_override": true,
    "message": message,
    "session_id": sessionId,
    "agent": agentId,
    "use_knowledge": useKnowledge,
    "use_memory": useMemory,
    "use_tools": useTools,
    "approval_ids": approvalIds,
    // ADR-085: the chat's permission mode (`ask`, `plan`, `edits`, `auto`). Omitted while unknown,
    // so the server applies the person's default; an older server ignores it.
    "permission_mode": ?permissionMode,
    // ADR-085: the answers on the approval card that save a rule ("Allow for this chat", "Always
    // allow"). Only with approval ids; omitted otherwise.
    if (remembered.isNotEmpty) "remember": remembered,
    // ADR-092: what the person changed on the card, for the calls approved by this very request.
    if (approvalEdits.any((e) => approvalIds.contains(e.approvalId)))
      "approval_edits": [
        for (final edit in approvalEdits)
          if (approvalIds.contains(edit.approvalId)) edit.toWire(),
      ],
    "max_output_tokens": maxOutputTokens,
    "temperature": temperature,
    if (images.isNotEmpty) "images": [for (final image in images) image.toWire()],
    "workspace_root": ?workspaceRoot,
    // WP4 (D-09): an Engineer turn on the user's computer works in its own git worktree, keyed
    // by `session_id` (branch `aura/task-…`), never in the live checkout. Omitted when false.
    if (desktopTaskIsolation) "desktop_task_isolation": true,
    // Audit D1: the paired computer this desktop app runs on, so the Engineer acts here and on
    // no other computer the person paired. Omitted when unknown (phone, web, older daemons).
    "host_device_id": ?hostDeviceId,
    // Remote Control: this turn relays a message the phone sent over that link, so the server runs
    // it under the phone's rules (held side effects, the daemon's switches). Omitted otherwise.
    "remote_link_id": ?remoteLinkId,
    // ADR-079: the agent that answered this chat's last turn, so a short follow-up stays with it.
    // Only an automatic turn sends it; the server reads it only then. Omitted otherwise.
    if (agentId == 'auto') "previous_agent": ?previousAgent,
  };
}

/// The open chat stream went silent for longer than its idle timeout -- no frame and no
/// keepalive -- so the connection is treated as dead.
class ChatStreamIdleTimeoutException extends TimeoutException {
  ChatStreamIdleTimeoutException(Duration idle)
      : super('No data from the chat stream for ${idle.inMilliseconds}ms', idle);
}

/// A turn the server holds: which run it is, and how this device left it.
class _ServerRun {
  String? id;
  bool ended = false;
  bool stopped = false;
}

class SseAgentClient {
  final Ref _ref;
  final _uuid = const Uuid();
  // Injected in tests; null means a fresh client per stream, closed when the stream ends.
  final http.Client? _httpClient;
  final Duration _idleTimeout;

  /// Whether a turn in a folder on the person's computer is held by the server (ADR-072), so it goes
  /// on when this device loses its connection. On a phone or in a browser only: the desktop app and
  /// the computer it works on stop together.
  final bool _serverRunsComputerTurns;

  /// How long to wait before the [attempt]th try (from 1) to reach a run again.
  final Duration Function(int attempt) _retryDelay;

  SseAgentClient(
    this._ref, {
    http.Client? httpClient,
    Duration idleTimeout = kChatStreamIdleTimeout,
    bool? serverRunsComputerTurns,
    Duration Function(int attempt) retryDelay = _backoff,
  })  : _httpClient = httpClient,
        _idleTimeout = idleTimeout,
        _serverRunsComputerTurns = serverRunsComputerTurns ?? !isDesktopApp,
        _retryDelay = retryDelay;

  static Duration _backoff(int attempt) => Duration(seconds: min(15, 1 << min(attempt - 1, 4)));

  /// How many times an approval is sent before the send counts as failed. Only an approval: the
  /// server spends it once, so a second copy of the same request can never run a command twice.
  static const _approvalSends = 3;

  /// How long an unreachable run is tried for. Longer than the server lets one run (30 minutes).
  static const _giveUpAfter = Duration(minutes: 40);

  CloudRunsClient get _runs => _ref.read(cloudRunsClientProvider);

  String get _url => '${_ref.read(backendUrlProvider)}/api/v3/chat/stream';
  String get _backendUrl => _ref.read(backendUrlProvider);

  Stream<SseChatEvent> streamAgentEvents({
    required String message,
    required String sessionId,
    required String agentId,
    bool useKnowledge = true,
    bool useMemory = true,
    bool useTools = true,
    // Server-issued approval ids (`PendingToolCall.approvalId`) of the held calls the user
    // approved. The backend then resumes that stored turn and runs only those exact calls (F-04).
    List<String> approvalIds = const [],
    String? correlationId,
    int maxOutputTokens = 1024,
    double temperature = 0.3,
    // ADR-031: images for this turn only. Sent as base64 and never persisted on either side.
    List<ChatImageAttachment> images = const [],
    // FSA-006: the Desktop IDE's active workspace root, so the daemon runs commands there and
    // not in whichever root was granted first. Null from every surface without one.
    String? workspaceRoot,
    // WP4: ask the daemon to isolate this turn's work in its own git worktree.
    bool desktopTaskIsolation = false,
  }) {
    final ownsClient = _httpClient == null;
    final client = _httpClient ?? http.Client();
    final run = _serverRunsComputerTurns && workspaceRoot != null ? _ServerRun() : null;
    return _cancellable(
      // A request already on its way may start a run the server would then hold: let it say which,
      // so [_events] can stop it.
      onCancel: () {
        if (ownsClient && (run == null || run.id != null)) client.close();
      },
      run: run,
      events: () => _events(
          run: run,
          client: client,
          ownsClient: ownsClient,
          message: message,
          sessionId: sessionId,
          agentId: agentId,
          useKnowledge: useKnowledge,
          useMemory: useMemory,
          useTools: useTools,
          approvalIds: approvalIds,
          correlationId: correlationId,
          maxOutputTokens: maxOutputTokens,
          temperature: temperature,
          images: images,
          workspaceRoot: workspaceRoot,
          desktopTaskIsolation: desktopTaskIsolation,
        ),
    );
  }

  /// The frames of a run the server already holds, from its first one: what a restarted app reads to
  /// finish a reply it was following. Cancelling stops the run, as for a turn sent here.
  Stream<SseChatEvent> followRun(String runId) {
    final run = _ServerRun()..id = runId;
    return _cancellable(run: run, events: () => _follow(run, after: 0));
  }

  Stream<SseChatEvent> _cancellable({
    required Stream<SseChatEvent> Function() events,
    required _ServerRun? run,
    void Function()? onCancel,
  }) {
    StreamSubscription<SseChatEvent>? inner;
    late final StreamController<SseChatEvent> controller;
    controller = StreamController<SseChatEvent>(
      onListen: () {
        inner = events().listen(controller.add, onError: controller.addError, onDone: controller.close);
      },
      onPause: () => inner?.pause(),
      onResume: () => inner?.resume(),
      onCancel: () {
        // A cancelled stream (the user pressed Stop) must drop the connection now. The generator
        // below would otherwise only notice at its next `yield`, i.e. whenever the server next
        // sends something -- possibly never, on exactly the stalled stream Stop exists for.
        onCancel?.call();
        // The server holds this turn, so leaving does not end it: Stop has to say so.
        if (run != null && !run.ended) {
          run.stopped = true;
          if (run.id != null) unawaited(_stop(run.id!));
        }
        final sub = inner;
        inner = null;
        unawaited(sub?.cancel().catchError((_) {}));
      },
    );
    return controller.stream;
  }

  /// Stops [runId], trying again while the server cannot be reached.
  Future<void> _stop(String runId) async {
    for (var attempt = 1; attempt <= 6; attempt++) {
      try {
        await _runs.stop(runId);
        return;
      } on AuraApiError catch (e) {
        if (!_worthRetrying(e)) return; // gone, or not this person's any more
      } catch (_) {}
      await Future<void>.delayed(_retryDelay(attempt));
    }
  }

  static bool _worthRetrying(AuraApiError e) {
    final status = e.statusCode;
    return status == null || status >= 500 || const {401, 408, 425, 429}.contains(status);
  }

  /// [run]'s frames after number [after], until it ends. A lost connection is only waited out: the
  /// turn goes on without it.
  Stream<SseChatEvent> _follow(_ServerRun run, {required int after}) async* {
    var attempt = 0;
    final unreachable = Stopwatch();
    while (!run.stopped) {
      final CloudRunPage page;
      try {
        page = await _runs.events(run.id!, after: after);
        attempt = 0;
        unreachable
          ..stop()
          ..reset();
      } catch (e) {
        if (e is AuraApiError && !_worthRetrying(e)) rethrow;
        unreachable.start();
        if (unreachable.elapsed > _giveUpAfter) rethrow;
        await Future<void>.delayed(_retryDelay(++attempt));
        continue;
      }
      for (final frame in page.frames) {
        final event = SseChatEvent.fromWire(frame.type, frame.data);
        if (event.endsTurn) run.ended = true;
        yield event;
        if (run.ended) return;
      }
      after = page.lastSeq;
      if (page.done || (page.status != 'running' && page.frames.isEmpty)) {
        run.ended = true;
        return;
      }
    }
  }

  Stream<SseChatEvent> _events({
    required _ServerRun? run,
    required http.Client client,
    required bool ownsClient,
    required String message,
    required String sessionId,
    required String agentId,
    required bool useKnowledge,
    required bool useMemory,
    required bool useTools,
    required List<String> approvalIds,
    required String? correlationId,
    required int maxOutputTokens,
    required double temperature,
    required List<ChatImageAttachment> images,
    required String? workspaceRoot,
    required bool desktopTaskIsolation,
  }) async* {
    final cid = correlationId ?? _uuid.v4();
    try {
      // The model this conversation was told to use, from this device's store (a conversation is
      // its session id). Read here rather than passed in, so the method keeps the signature every
      // caller and test double has. A one-shot confirmation (answer to `model_override_required`)
      // is consumed by exactly this send.
      final choice = await _ref.read(chatModelChoiceStoreProvider).load(sessionId);
      final confirmModelOverride = _ref.read(chatModelConfirmationsProvider.notifier).consume(sessionId);
      final planChoice = await _ref.read(chatPlanChoiceStoreProvider).load(sessionId);
      final repoChoice = await _ref.read(chatRepoChoiceStoreProvider).load(sessionId);
      final skillChoice = await _ref.read(chatSkillChoiceStoreProvider).load(sessionId);
      // A phone message the IDE relays (Remote Control): consumed by exactly this send.
      final remoteLinkId = _ref.read(chatRemoteRelaysProvider.notifier).consume(sessionId);
      // The agent that answered this chat's last turn (ADR-079): consumed by exactly this send.
      final previousAgent = _ref.read(chatPreviousAgentsProvider.notifier).consume(sessionId);
      // ADR-085: the chat's mode, and what an approval asked to remember (consumed by this send).
      final permissionMode = await permissionModeForRequest(_ref, sessionId);
      final remember = _ref.read(chatApprovalRemembersProvider.notifier).consume(sessionId);
      final approvalEdits = _ref.read(chatApprovalEditsProvider.notifier).consume(sessionId);
      Future<void> applyAuth(http.Request req) async {
        req.headers['Content-Type'] = 'application/json';
        req.headers['X-Correlation-Id'] = cid;
        final token = await _ref.read(tokenManagerProvider).getValidAccessToken();
        if (token != null) req.headers['Authorization'] = 'Bearer $token';
        req.headers.addAll(
          await DeviceValidationService.requestHeaders(),
        );
        // A team turn retrieves the team's corpus and is metered to the team (ADR-034).
        req.headers.addAll(await workspaceHeaders(_ref));
      }

      final body = chatStreamBody(
        message: message,
        sessionId: sessionId,
        agentId: agentId,
        useKnowledge: useKnowledge,
        useMemory: useMemory,
        useTools: useTools,
        approvalIds: approvalIds,
        maxOutputTokens: maxOutputTokens,
        temperature: temperature,
        images: images,
        workspaceRoot: workspaceRoot,
        desktopTaskIsolation: desktopTaskIsolation,
        hostDeviceId: isDesktopApp ? localHostDeviceId(_ref, appBackendUrl: _backendUrl) : null,
        remoteLinkId: remoteLinkId,
        previousAgent: previousAgent,
        modelFields: choice.toRequestFields(),
        confirmModelOverride: confirmModelOverride,
        planFields: planChoice.toRequestFields(),
        repoFields: repoRequestFields(repoChoice),
        place: turnPlace(agentId: agentId, workspaceRoot: workspaceRoot, repo: repoChoice, desktopApp: isDesktopApp),
        skillFields: skillRequestFields(skillChoice),
        permissionMode: permissionMode,
        remember: remember,
        approvalEdits: approvalEdits,
      );

      Future<http.StreamedResponse> post({required bool detach}) async {
        Future<http.StreamedResponse> once() async {
          final request = http.Request('POST', Uri.parse(_url));
          await applyAuth(request);
          request.body = jsonEncode(detach ? {...body, 'detach': true} : body);
          return client.send(request).timeout(kLlmConnectTimeout);
        }

        final response = await once();
        if (response.statusCode != 401) return response;
        _ref.read(tokenManagerProvider).invalidateAccessToken();
        await response.stream.drain<void>(); // free the refused answer before re-sending (audit C8)
        return once();
      }

      var detached = run != null;
      http.StreamedResponse? response;
      for (var attempt = 1; response == null; attempt++) {
        try {
          response = await post(detach: detached);
        } catch (_) {
          // Whether the server got it is unknown. An approval is asked again: a run it already
          // started answers `turn_in_progress` with its id.
          if (!detached || approvalIds.isEmpty || attempt >= _approvalSends || run.stopped) rethrow;
          await Future<void>.delayed(_retryDelay(attempt));
        }
      }
      if (response.statusCode != 200) {
        var text = await response.stream.bytesToString();
        AuraApiError refusal() => AuraApiError.fromResponse(
              statusCode: response!.statusCode,
              body: text,
              retryAfterHeader: response.headers['retry-after'],
              correlationId: response.headers['x-correlation-id'] ?? cid,
            );
        var error = refusal();
        if (detached && const {'server_run_disabled', 'server_run_unsupported'}.contains(error.error)) {
          // A server that does not hold turns: refused before anything was counted or spent.
          detached = false;
          response = await post(detach: false);
          if (response.statusCode != 200) {
            text = await response.stream.bytesToString();
            error = refusal();
          }
        } else if (detached && approvalIds.isNotEmpty) {
          final busy = CloudRunsClient.withBusyRunId(error, text);
          final runId = busy.error == 'turn_in_progress' ? busy.details['run_id']?.toString() : null;
          if (runId != null) {
            run.id = runId;
            yield SseChatEvent.run(runId);
            yield* _follow(run, after: 0);
            return;
          }
        }
        if (response.statusCode != 200) {
          // The turn carried the active team; a team we were removed from is dropped, so the next
          // turn goes out in the personal scope instead of failing the same way (F5).
          healActiveWorkspace(_ref, statusCode: response.statusCode, body: text);
          throw error;
        }
      }

      final parser = SseFrameParser();
      final runId = detached ? response.headers['x-run-id'] : null;
      if (runId != null && runId.isNotEmpty) {
        run!.id = runId;
        if (run.stopped) {
          // Stop was pressed before the server had said which run this is.
          unawaited(_stop(runId));
          return;
        }
        yield SseChatEvent.run(runId);
      }
      // The connect timeout above only covers the headers. This one covers the body: a gap
      // between chunks longer than [_idleTimeout] ends the stream with an error instead of
      // leaving the chat locked on a connection that will never deliver again. Keepalive
      // comments count as chunks, so a slow-but-alive turn never trips it.
      final chunks = response.stream.timeout(_idleTimeout, onTimeout: (sink) {
        sink
          ..addError(ChatStreamIdleTimeoutException(_idleTimeout))
          ..close();
      });
      try {
        await for (final chunk in chunks.transform(utf8.decoder)) {
          for (final event in parser.feed(chunk)) {
            if (event.endsTurn) run?.ended = true;
            yield event;
          }
        }
      } catch (_) {
        if (run?.id == null) rethrow;
        // The connection is gone; the turn is not, and one that has ended needs none.
      }
      if (run?.id != null && !run!.ended) yield* _follow(run, after: parser.lastId ?? 0);
    } finally {
      if (ownsClient) client.close();
    }
  }
}

final sseAgentClientProvider = Provider<SseAgentClient>((ref) => SseAgentClient(ref));
