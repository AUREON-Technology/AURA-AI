// What the server keeps of one conversation (its session), beyond the live chat itself:
//
// * `GET|POST /api/v3/sessions/{id}/checkpoint` -- a short record of decisions, completed work,
//   blockers and next steps (`aura_core/memory/checkpoint.py`). GET answers 404 until one was
//   saved. POST writes one now (model-written when a model answers, else extractive) and answers
//   404 `empty_session` for a conversation the server holds nothing of; it counts against the chat
//   rate limit because it may be a model call.
// * `GET /api/v3/sessions/{id}/export?format=json|markdown` -- the server's working transcript
//   (`aura_core/api/export.py`): a summary of older turns plus the recent ones, kept 30 days. Not
//   the full chat, which lives on the devices. 404 when the server holds none; 429 when exporting
//   too often.
//
// A conversation's id is its `session_id` (`ChatRepository.sendChatMessage`).

import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';

class SessionCheckpoint {
  const SessionCheckpoint({
    this.decisions = const [],
    this.completed = const [],
    this.blockers = const [],
    this.nextSteps = const [],
    this.source = 'extractive',
    this.coversMessages = 0,
    this.createdAt,
  });

  final List<String> decisions;
  final List<String> completed;
  final List<String> blockers;
  final List<String> nextSteps;

  /// `model` or `extractive`: how the lists were produced.
  final String source;
  final int coversMessages;

  /// Null when the server sent no usable time.
  final DateTime? createdAt;

  bool get isEmpty => decisions.isEmpty && completed.isEmpty && blockers.isEmpty && nextSteps.isEmpty;

  factory SessionCheckpoint.fromJson(Map<String, dynamic> json) {
    List<String> items(Object? raw) => raw is List ? [for (final v in raw) if (v is String && v.trim().isNotEmpty) v] : const [];
    final created = json['created_at'];
    return SessionCheckpoint(
      decisions: items(json['decisions']),
      completed: items(json['completed']),
      blockers: items(json['blockers']),
      nextSteps: items(json['next_steps']),
      source: json['source']?.toString() ?? 'extractive',
      coversMessages: (json['covers_messages'] as num?)?.toInt() ?? 0,
      // Epoch seconds (`time.time()` on the server); 0 means "not recorded".
      createdAt: created is num && created > 0
          ? DateTime.fromMillisecondsSinceEpoch((created * 1000).round(), isUtc: true).toLocal()
          : null,
    );
  }
}

/// The two export formats `GET /sessions/{id}/export` offers.
enum ConversationExportFormat { markdown, json }

class SessionClient {
  SessionClient(this._api);

  final AuraApiClient _api;

  static String _path(String sessionId) => '/api/v3/sessions/${Uri.encodeComponent(sessionId)}';

  /// The last saved checkpoint, or null when there is none (404).
  Future<SessionCheckpoint?> checkpoint(String sessionId) async {
    try {
      final body = await _api.json(method: 'GET', path: '${_path(sessionId)}/checkpoint');
      final raw = body['checkpoint'];
      return raw is Map ? SessionCheckpoint.fromJson(Map<String, dynamic>.from(raw)) : null;
    } on AuraApiError catch (e) {
      if (e.statusCode == 404) return null;
      rethrow;
    }
  }

  /// Writes a checkpoint now and returns it. Throws [AuraApiError]: 404 for a conversation the
  /// server holds nothing of, 429 when over the chat rate limit.
  Future<SessionCheckpoint> writeCheckpoint(String sessionId) async {
    final body = await _api.json(
      method: 'POST',
      path: '${_path(sessionId)}/checkpoint',
      // Writing may be a model call: as long as a chat turn is allowed to take to start.
      timeout: const Duration(seconds: 90),
    );
    final raw = body['checkpoint'];
    if (raw is! Map) throw const AuraApiError(error: 'bad_response', message: 'bad_response', retryable: false);
    return SessionCheckpoint.fromJson(Map<String, dynamic>.from(raw));
  }

  /// The server's transcript of [sessionId] as a file: its bytes and a suggested file name.
  /// Throws [AuraApiError]: 404 when the server holds none, 429 when exporting too often.
  Future<({String fileName, Uint8List bytes})> exportConversation(
    String sessionId, {
    required ConversationExportFormat format,
  }) async {
    final markdown = format == ConversationExportFormat.markdown;
    final response = await _api.request(
      method: 'GET',
      path: '${_path(sessionId)}/export?format=${markdown ? 'markdown' : 'json'}',
      timeout: const Duration(seconds: 60),
    );
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw AuraApiError.fromResponse(
        statusCode: response.statusCode,
        body: response.body,
        retryAfterHeader: response.headers['retry-after'],
        correlationId: response.headers['x-correlation-id'],
      );
    }
    // Markdown comes with `Content-Disposition: attachment; filename="aura-chat-<id>.md"`; the JSON
    // answer is a plain response with no header, so its name is made here.
    final named = RegExp(r'filename="([^"/\\]+)"').firstMatch(response.headers['content-disposition'] ?? '');
    final fallback = 'aura-chat-${_safeName(sessionId)}.${markdown ? 'md' : 'json'}';
    return (fileName: named?.group(1) ?? fallback, bytes: response.bodyBytes);
  }

  static String _safeName(String id) {
    final cleaned = id.replaceAll(RegExp(r'[^A-Za-z0-9._-]'), '_');
    return cleaned.isEmpty ? 'conversation' : (cleaned.length > 60 ? cleaned.substring(0, 60) : cleaned);
  }
}

final sessionClientProvider = Provider<SessionClient>((ref) => SessionClient(ref.read(auraApiClientProvider)));
