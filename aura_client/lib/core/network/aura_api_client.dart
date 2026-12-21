import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:http/http.dart' as http;
import 'package:aura_client/core/network/idempotency.dart';
import 'package:uuid/uuid.dart';

import '../auth/token_manager.dart';
import '../update/update_required.dart';
import '../config/backend_url_provider.dart';
import '../security/device_validation_service.dart';
import '../workspaces/active_workspace.dart';
import '../../features/chat/data/chat_connection_error.dart' show isUnreachableBackendError;
import 'aura_api_error.dart';
import 'backend_reachability.dart';

/// Shared authenticated HTTP client for `/api/v3` JSON routes.
///
/// Attaches JWT, attestation, and `X-Correlation-Id`. Retries once on 401
/// after dropping the cached access token. Does not handle SSE — that stays
/// in [SseAgentClient].
///
/// Every send has a deadline (INT-028): without one, a request to a server that accepted the
/// connection and then went silent left the caller's spinner up for as long as the OS kept the
/// socket. A timeout surfaces as [AuraApiError.unreachable], the same as a refused connection.
class AuraApiClient {
  final Ref _ref;
  final http.Client? _http;
  final _uuid = const Uuid();

  /// Default deadline for one send of a JSON route. Callers whose route legitimately runs
  /// longer (a model-backed analysis, say) pass their own to [request] / [json].
  final Duration timeout;

  /// Deadline for `/health/ready`: a readiness probe that takes longer than this is a failed
  /// probe, whatever it eventually answers.
  final Duration healthTimeout;

  /// How long past the deadline we wait for a client to honour the abort before giving up on it.
  static const _abortGrace = Duration(milliseconds: 200);

  static const defaultTimeout = Duration(seconds: 30);
  static const defaultHealthTimeout = Duration(seconds: 5);

  AuraApiClient(
    this._ref, {
    http.Client? httpClient,
    this.timeout = defaultTimeout,
    this.healthTimeout = defaultHealthTimeout,
  }) : _http = httpClient;

  String get _backendUrl => _ref.read(backendUrlProvider);

  Future<Map<String, String>> _headers({
    required bool jsonBody,
    String? correlationId,
    bool workspaceScoped = true,
  }) async {
    final headers = <String, String>{
      'X-Correlation-Id': correlationId ?? _uuid.v4(),
    };
    if (jsonBody) headers['Content-Type'] = 'application/json';
    // Which build this is, so the server can ask an outdated app to update (426).
    headers.addAll(clientBuildHeaders());
    final token = await _ref.read(tokenManagerProvider).getValidAccessToken();
    if (token != null) headers['Authorization'] = 'Bearer $token';
    headers.addAll(
      await DeviceValidationService.getAttestationHeaders(backendUrl: _backendUrl),
    );
    if (workspaceScoped) headers.addAll(await workspaceHeaders(_ref));
    return headers;
  }

  Future<http.Response> request({
    required String method,
    required String path,
    Map<String, dynamic>? body,
    String? correlationId,
    Duration? timeout,
    String? idempotencyKey,
  }) async {
    final deadline = timeout ?? this.timeout;
    final uri = path.startsWith('http')
        ? Uri.parse(path)
        : Uri.parse('$_backendUrl$path');
    final tokens = _ref.read(tokenManagerProvider);
    String? correlation = correlationId;
    // One key per logical write, shared by the 401 re-send below (audit FSA-046).
    //
    // A caller that replays a write from a durable queue passes its own [idempotencyKey]
    // (ADR-043: the key is also the body's `client_request_id`, and the two must agree).
    //
    // A write that failed as unreachable may still have landed, so the error carries its key
    // ([AuraApiError.idempotencyKey]): a caller that retries passes it back, and the server
    // replays the first answer instead of writing twice (W-26).
    final writeKey = idempotencyKey ?? (isSideEffecting(method) ? newIdempotencyKey() : null);

    Future<http.Response> send() async {
      final headers = await _headers(
        jsonBody: body != null,
        correlationId: correlationId,
        // The workspace routes name the workspace in the path; a stale header there would only
        // fail them (F2 review #10).
        workspaceScoped: !uri.path.startsWith('/api/v3/workspaces'),
      );
      if (writeKey != null) headers[idempotencyKeyHeader] = writeKey;
      correlation = headers['X-Correlation-Id'];
      final upper = method.toUpperCase();
      if (!const {'GET', 'DELETE', 'POST', 'PATCH', 'PUT'}.contains(upper)) {
        throw ArgumentError('Unsupported method $method');
      }
      // Abortable (http 1.x): when the deadline passes the request is cancelled, not just
      // abandoned. A `Future.timeout` alone left the fetch running, so a write could still land
      // server-side after the UI had reported "unreachable" (W-26).
      final abort = Completer<void>();
      final request = http.AbortableRequest(upper, uri, abortTrigger: abort.future)
        ..headers.addAll(headers);
      if (body != null) request.body = jsonEncode(body);
      final ownClient = _http == null;
      final client = _http ?? http.Client();
      final timer = Timer(deadline, () {
        if (!abort.isCompleted) abort.complete();
      });
      try {
        // The deadline is enforced twice: the abort above cancels a client that honours it, and
        // `timeout` still ends the wait for one that does not (a test double, a custom client).
        return await (() async {
          final streamed = await client.send(request);
          return http.Response.fromStream(streamed);
        })().timeout(deadline + _abortGrace);
      } on TimeoutException {
        if (!abort.isCompleted) abort.complete();
        rethrow;
      } on http.RequestAbortedException {
        throw TimeoutException('request aborted after the deadline', deadline);
      } finally {
        timer.cancel();
        if (ownClient) client.close();
      }
    }

    try {
      var response = await send();
      if (response.statusCode == 401) {
        debugPrint('[AuraApiClient] 401 — invalidating access token and retrying once');
        tokens.invalidateAccessToken();
        response = await send();
      }
      _reportUpdateRequired(response);
      if (!uri.path.startsWith('/api/v3/workspaces')) {
        healActiveWorkspace(_ref, statusCode: response.statusCode, body: response.body);
      }
      _report(reachable: true);
      return response;
    } on TimeoutException {
      _report(reachable: false);
      throw AuraApiError.unreachable(
        'no answer within ${deadline.inSeconds > 0 ? '${deadline.inSeconds} s' : '${deadline.inMilliseconds} ms'}',
        correlation,
        writeKey,
      );
    } on ArgumentError {
      rethrow;
    } catch (e) {
      // Only a failure of the network is "unreachable" (W-12). Anything else -- a token,
      // attestation or encoding error -- is this device's own and is reported as such.
      if (isUnreachableBackendError(e)) {
        _report(reachable: false);
        throw AuraApiError.unreachable(e, correlation, writeKey);
      }
      throw AuraApiError.client(e, correlation);
    }
  }

  /// A 426 `client_update_required`: this build is older than the server's minimum, so the app
  /// switches to the Update required screen. Never lets that bookkeeping fail a request.
  void _reportUpdateRequired(http.Response response) {
    if (response.statusCode != 426) return;
    try {
      final min = minBuildFromUpdateRequired(response.statusCode, response.body);
      if (min != null) _ref.read(updateRequiredProvider.notifier).report(min);
    } catch (_) {}
  }

  /// Feeds the app-wide reachability signal (UX-16). Never lets that bookkeeping fail a request.
  void _report({required bool reachable}) {
    try {
      final notifier = _ref.read(backendReachabilityProvider.notifier);
      reachable ? notifier.reportReachable() : notifier.reportUnreachable();
    } catch (_) {}
  }

  Future<Map<String, dynamic>> json({
    required String method,
    required String path,
    Map<String, dynamic>? body,
    String? correlationId,
    Duration? timeout,
    String? idempotencyKey,
  }) async {
    final response = await request(
      method: method,
      path: path,
      body: body,
      correlationId: correlationId,
      timeout: timeout,
      idempotencyKey: idempotencyKey,
    );
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw AuraApiError.fromResponse(
        statusCode: response.statusCode,
        body: response.body,
        retryAfterHeader: response.headers['retry-after'],
        correlationId: response.headers['x-correlation-id'],
      );
    }
    if (response.body.isEmpty) return const {};
    final decoded = jsonDecode(response.body);
    if (decoded is Map<String, dynamic>) return decoded;
    if (decoded is Map) {
      return decoded.map((k, v) => MapEntry(k.toString(), v));
    }
    return {'data': decoded};
  }

  Future<http.Response> get(String path) => request(method: 'GET', path: path);

  /// `GET /health/ready`, bounded by [healthTimeout]; throws [TimeoutException] past it.
  Future<http.Response> probeHealth() {
    final uri = Uri.parse('$_backendUrl/health/ready');
    final client = _http;
    return (client != null ? client.get(uri) : http.get(uri)).timeout(healthTimeout);
  }
}

final auraApiClientProvider = Provider<AuraApiClient>((ref) {
  return AuraApiClient(ref);
});
