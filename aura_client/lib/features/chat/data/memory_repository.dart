import 'dart:convert';
import 'package:drift/drift.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:http/http.dart' as http;
import 'package:aura_client/core/network/idempotency.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/config/backend_url_provider.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/security/device_validation_service.dart';
import 'package:aura_client/core/sync/remote_deletes.dart';
import 'package:aura_client/core/sync/sync_payloads.dart';
import 'package:uuid/uuid.dart';

class MemoryItem {
  final String id;
  final String content;
  final String kind;
  final String? subject;
  final double? confidence;
  final String? source;

  MemoryItem({
    required this.id,
    required this.content,
    this.kind = 'semantic',
    this.subject,
    this.confidence,
    this.source,
  });
}

/// What became of a [MemoryRepository.saveMemory] (F22).
enum MemorySaveOutcome {
  /// The server's memory store has it: the assistant will recall it.
  saved,

  /// Kept on this device and queued: it is sent on the next memory sync, until the server
  /// takes or refuses it.
  queued,

  /// The server refused it (a 4xx it will always give): not kept, not retried.
  refused,
}

/// `SyncMetadata` key prefix of a memory save the server has not confirmed yet; the rest of the
/// key is the local memory id, the value its `kind` and `subject`. The fact itself is the local
/// `UserMemories` row. `wipeUserData` clears both, so a queued save never crosses accounts.
const kPendingMemorySavePrefix = 'pending_memory_save:';

/// Facts the server refused when a queued save was sent in the background, for the memory
/// screens to tell the user; [MemorySaveRefusals.take] empties it once shown.
class MemorySaveRefusals extends Notifier<List<String>> {
  @override
  List<String> build() => const [];

  void add(Iterable<String> facts) {
    if (facts.isEmpty) return;
    state = [...state, ...facts];
  }

  List<String> take() {
    final taken = state;
    state = const [];
    return taken;
  }
}

final memorySaveRefusalsProvider =
    NotifierProvider<MemorySaveRefusals, List<String>>(MemorySaveRefusals.new);

class MemoryRepository {
  final AppDatabase _db;
  final Ref _ref;
  final http.Client? _http;
  static const _uuid = Uuid();
  MemoryRepository(this._db, this._ref, {http.Client? httpClient}) : _http = httpClient;

  String get _backendUrl => '${_ref.read(backendUrlProvider)}/api/v3/memory';

  Future<Map<String, String>> _headers(String? token, {bool jsonBody = false}) async {
    final headers = <String, String>{};
    if (jsonBody) headers['Content-Type'] = 'application/json';
    if (token != null) headers['Authorization'] = 'Bearer $token';
    headers.addAll(
      await DeviceValidationService.getAttestationHeaders(
        backendUrl: _ref.read(backendUrlProvider),
      ),
    );
    return headers;
  }

  Future<http.Response> _send(
    Future<http.Response> Function(Map<String, String> headers) send, {
    bool write = false,
    String? idempotencyKey,
  }) async {
    final tokens = _ref.read(tokenManagerProvider);
    // One key per logical write, shared by the 401 re-send below (audit FSA-046); a queued write
    // brings its own stable one.
    idempotencyKey ??= write ? newIdempotencyKey() : null;
    Future<http.Response> once() async {
      final token = await tokens.getValidAccessToken();
      final headers = await _headers(token, jsonBody: true);
      if (idempotencyKey != null) headers[idempotencyKeyHeader] = idempotencyKey;
      return send(headers);
    }

    var response = await once();
    if (response.statusCode == 401) {
      debugPrint("[MemoryRepository] 401 — invalidating access token and retrying once");
      tokens.invalidateAccessToken();
      response = await once();
    }
    return response;
  }

  /// Watch local cache of memories with pagination
  Stream<List<UserMemory>> watchLocalMemories({int limit = 100, int offset = 0}) {
    return (_db.select(_db.userMemories)
          ..orderBy([(m) => OrderingTerm(expression: m.createdAt, mode: OrderingMode.desc)])
          ..limit(limit, offset: offset))
        .watch();
  }

  /// Load local memories with pagination
  Future<List<MemoryItem>> loadLocalMemories({int limit = 100, int offset = 0}) async {
    final cached = await (_db.select(_db.userMemories)
          ..orderBy([(m) => OrderingTerm(expression: m.createdAt, mode: OrderingMode.desc)])
          ..limit(limit, offset: offset))
        .get();
    return cached.map((c) => MemoryItem(id: c.id, content: c.fact)).toList();
  }

  List<MemoryItem> _parseMemories(String body) {
    final decoded = jsonDecode(body);
    final list = decoded is Map<String, dynamic> ? decoded['memories'] : decoded;
    if (list is! List) return [];
    return list.map((item) {
      final map = item is Map<String, dynamic> ? item : <String, dynamic>{};
      return MemoryItem(
        id: map['id']?.toString() ?? '',
        content: map['content']?.toString() ?? '',
        kind: map['kind']?.toString() ?? 'semantic',
        subject: map['subject']?.toString(),
        confidence: map['confidence'] is num ? (map['confidence'] as num).toDouble() : null,
        source: map['source']?.toString(),
      );
    }).where((item) => item.id.isNotEmpty).toList();
  }

  RemoteDeletes get _remoteDeletes => RemoteDeletes(_db, _ref, httpClient: _http);

  /// Fetches the server's memories and merges them into the local cache.
  ///
  /// A memory with an unconfirmed delete is neither shown nor re-cached, so a
  /// "forget" that has not reached the server yet does not bring the memory
  /// back (F-07); pending deletes are retried first. When the server's answer
  /// is the complete list (fewer than [limit]), synced local rows it no
  /// longer has were deleted elsewhere and are dropped here too.
  ///
  /// A failed fetch falls back to the local cache. With [throwOnFailure] it
  /// throws instead, for a caller that has to *say* the list may be stale
  /// (the Memory page, audit F-33) rather than quietly show the cache.
  Future<List<MemoryItem>> syncMemories({
    int limit = 100,
    int offset = 0,
    bool throwOnFailure = false,
  }) async {
    try {
      await _remoteDeletes.flush();
      // Saves made offline, before the list is fetched: the server's answer then includes them.
      await flushPendingSaves();
      final forgotten = await _remoteDeletes.pendingIds(RemoteDeleteKind.memory);
      final uri = Uri.parse(_backendUrl).replace(queryParameters: {
        "limit": limit.toString(),
        "offset": offset.toString(),
      });
      final response = await _send((headers) {
        final client = _http;
        return client != null
            ? client.get(uri, headers: headers)
            : http.get(uri, headers: headers);
      });
      if (response.statusCode == 200) {
        final items = _parseMemories(response.body).where((item) => !forgotten.contains(item.id)).toList();

        await _db.transaction(() async {
          for (final item in items) {
            await _db.into(_db.userMemories).insertOnConflictUpdate(
              UserMemoriesCompanion.insert(
                id: item.id,
                fact: item.content,
                createdAt: DateTime.now(),
                isSynced: const Value(true),
                updatedAt: Value(DateTime.now()),
              ),
            );
          }
          if (offset == 0 && items.length < limit) {
            final serverIds = items.map((i) => i.id).toList();
            await (_db.delete(_db.userMemories)
                  ..where((m) => m.isSynced.equals(true) & m.id.isNotIn(serverIds)))
                .go();
          }
        });

        return items;
      } else {
        throw AuraApiError.fromResponse(
          statusCode: response.statusCode,
          body: response.body,
          retryAfterHeader: response.headers['retry-after'],
          correlationId: response.headers['x-correlation-id'],
        );
      }
    } catch (e) {
      if (throwOnFailure) rethrow;
      debugPrint("Memory sync failed: $e. Falling back to local cache.");
      final cached = await _db.select(_db.userMemories).get();
      return cached.map((c) => MemoryItem(id: c.id, content: c.fact)).toList();
    }
  }

  /// Forgets a memory locally and on the server.
  ///
  /// Two server-side copies have to go: the memory the assistant recalls
  /// from (`DELETE /api/v3/memory/{id}`, retried until confirmed by
  /// [RemoteDeletes]) and its encrypted sync row (a tombstone through the
  /// outbox, which the server stores without the ciphertext). Both use the
  /// server's own id, which [saveMemory] adopts -- the client used to delete
  /// by a local hash the server had never heard of, got 404, and the memory
  /// kept being recalled in every turn (F-07).
  ///
  /// Returns whether the server confirmed the delete. False means it is
  /// gone here and queued for the server, which the caller should say rather
  /// than imply it is done everywhere (audit F-33).
  Future<bool> deleteMemory(String memoryId) async {
    // A save the server never confirmed has no server id: nothing was uploaded to either path, so
    // there is nothing to retract on either (KAN-82).
    final neverSent = (await pendingSaveIds()).contains(memoryId);
    await (_db.delete(_db.userMemories)..where((m) => m.id.equals(memoryId))).go();
    // A save still queued for it must not bring it back (F22).
    await _dropPendingSave(memoryId);
    if (neverSent) return true;
    await _db.enqueueOutbox(table: 'memories', recordId: memoryId, operation: 'delete');
    return _remoteDeletes.request(RemoteDeleteKind.memory, memoryId);
  }

  /// Saves a memory to the server's memory store and the local cache.
  ///
  /// The local row starts under a client UUID and is re-keyed to the id the
  /// server returns, so a later delete names the record the server actually
  /// holds. That id can be an existing memory's: the server folds a restated
  /// fact into the one it already has. The encrypted sync copy is queued
  /// under the final id.
  ///
  /// A save the server could not be reached for is kept in a durable queue
  /// and sent again by [flushPendingSaves] on every memory sync, under one
  /// stable idempotency key, so the server stores it once however often it
  /// is repeated (F22 / INT-109). It used to be only logged: the memory
  /// stayed on this device and the assistant never learned it.
  Future<MemorySaveOutcome> saveMemory(
    String fact, {
    String kind = 'semantic',
    String? subject,
  }) async {
    // A UUID: the sync table's primary key is one, and the decimal
    // `getDeterministicId` hash this used to be was rejected by every push
    // ("id must be a UUID"), leaving the row in the outbox forever (F-13).
    // Random rather than derived from the text: two users saving the same
    // sentence must not collide on one global primary key.
    final localId = _uuid.v4();
    await _db.transaction(() async {
      await _db.into(_db.userMemories).insertOnConflictUpdate(
        UserMemoriesCompanion.insert(
          id: localId,
          fact: fact,
          createdAt: DateTime.now(),
          isSynced: const Value(false),
          updatedAt: Value(DateTime.now()),
        ),
      );
      await _db.into(_db.syncMetadata).insertOnConflictUpdate(
        SyncMetadataCompanion.insert(
          key: '$kPendingMemorySavePrefix$localId',
          value: jsonEncode({'kind': kind, 'subject': ?subject}),
        ),
      );
    });

    final result = await _attemptSave(localId, fact, kind: kind, subject: subject);
    // The encrypted sync copy is keyed by the id the server holds the memory under. While the save
    // is only queued that id is not known, and the local one is never going to exist there:
    // queueing under it meant a delete and a second upsert once the real id arrived, and an
    // orphan row on the server in between (KAN-82). [flushPendingSaves] queues it, once, on success.
    if (result.outcome == MemorySaveOutcome.saved) {
      await _queueSyncCopy(result.id, fact);
    }
    return result.outcome;
  }

  /// Queues the encrypted sync copy of a memory the server holds under [serverId].
  Future<void> _queueSyncCopy(String serverId, String fact) => _db.enqueueOutbox(
        table: 'memories',
        recordId: serverId,
        operation: 'upsert',
        payload: SyncPayloads.userMemory(fact),
      );

  /// Local ids of memory saves the server has not confirmed yet.
  Future<Set<String>> pendingSaveIds() async {
    final rows = await (_db.select(_db.syncMetadata)
          ..where((t) => t.key.like('$kPendingMemorySavePrefix%')))
        .get();
    return rows.map((r) => r.key.substring(kPendingMemorySavePrefix.length)).toSet();
  }

  /// Sends every queued memory save again (F22). Returns the facts the
  /// server refused, which are dropped rather than retried and also added
  /// to [memorySaveRefusalsProvider] for the memory screens to report.
  Future<List<String>> flushPendingSaves() async {
    final refused = <String>[];
    final rows = await (_db.select(_db.syncMetadata)
          ..where((t) => t.key.like('$kPendingMemorySavePrefix%')))
        .get();
    for (final row in rows) {
      final localId = row.key.substring(kPendingMemorySavePrefix.length);
      if (_savesInFlight.contains(localId)) continue;
      final local = await (_db.select(_db.userMemories)..where((m) => m.id.equals(localId)))
          .getSingleOrNull();
      if (local == null) {
        // Forgotten before it ever reached the server, or lost with an unreadable cache.
        await _dropPendingSave(localId);
        continue;
      }
      String kind = 'semantic';
      String? subject;
      try {
        final options = jsonDecode(row.value);
        if (options is Map) {
          kind = options['kind']?.toString() ?? kind;
          subject = options['subject']?.toString();
        }
      } catch (_) {}
      final result = await _attemptSave(localId, local.fact, kind: kind, subject: subject);
      switch (result.outcome) {
        case MemorySaveOutcome.saved:
          await _queueSyncCopy(result.id, local.fact);
        case MemorySaveOutcome.refused:
          // Nothing was queued for it on the sync path, so there is nothing to retract.
          refused.add(local.fact);
        case MemorySaveOutcome.queued:
          break; // still unreachable: the next sync tries again
      }
    }
    _ref.read(memorySaveRefusalsProvider.notifier).add(refused);
    return refused;
  }

  /// Saves being sent right now, across repository instances: a flush started while
  /// [saveMemory]'s own attempt is out does not send the same save a second time.
  static final Set<String> _savesInFlight = {};

  /// One attempt to store the queued save [localId] on the server. On success the local row is
  /// re-keyed to the server's id and the save leaves the queue; a refusal removes it and the
  /// local row; anything else leaves it queued. Returns the memory's id afterwards.
  Future<({MemorySaveOutcome outcome, String id})> _attemptSave(
    String localId,
    String fact, {
    required String kind,
    String? subject,
  }) async {
    _savesInFlight.add(localId);
    try {
      final uri = Uri.parse(_backendUrl);
      final response = await _send((headers) {
        final client = _http;
        final body = jsonEncode({
          "content": fact,
          "kind": kind,
          if (subject != null && subject.isNotEmpty) "subject": subject,
        });
        final sent = client != null
            ? client.post(uri, headers: headers, body: body)
            : http.post(uri, headers: headers, body: body);
        return sent.timeout(const Duration(seconds: 20));
      }, write: true, idempotencyKey: stableIdempotencyKey('save-memory', localId));
      final ok = response.statusCode == 200 || response.statusCode == 201;
      final serverId = ok ? _serverId(response.body) : null;
      if (serverId != null) {
        await _db.transaction(() async {
          if (serverId != localId) {
            await (_db.delete(_db.userMemories)..where((m) => m.id.equals(localId))).go();
          }
          await _db.into(_db.userMemories).insertOnConflictUpdate(
            UserMemoriesCompanion.insert(
              id: serverId,
              fact: fact,
              createdAt: DateTime.now(),
              isSynced: const Value(true),
              updatedAt: Value(DateTime.now()),
            ),
          );
          await _dropPendingSave(localId);
        });
        return (outcome: MemorySaveOutcome.saved, id: serverId);
      }
      if (_isFinalRefusal(response.statusCode)) {
        // Status only: the body can echo the memory text, and debugPrint runs in release builds.
        debugPrint("[MemoryRepository] memory save refused: ${response.statusCode}");
        await _db.transaction(() async {
          await (_db.delete(_db.userMemories)..where((m) => m.id.equals(localId))).go();
          await _dropPendingSave(localId);
        });
        return (outcome: MemorySaveOutcome.refused, id: localId);
      }
      debugPrint("[MemoryRepository] memory save queued: ${response.statusCode}");
    } catch (e) {
      debugPrint("[MemoryRepository] memory save queued: $e");
    } finally {
      _savesInFlight.remove(localId);
    }
    return (outcome: MemorySaveOutcome.queued, id: localId);
  }

  /// A 4xx that sending the same request again cannot change. Not 401 (signed out: retried once
  /// signed in), 408 / 425 / 429 (timing), or 409 (the server is still handling this key).
  static bool _isFinalRefusal(int status) =>
      status >= 400 && status < 500 && !const {401, 408, 409, 425, 429}.contains(status);

  Future<void> _dropPendingSave(String localId) =>
      (_db.delete(_db.syncMetadata)..where((t) => t.key.equals('$kPendingMemorySavePrefix$localId'))).go();

  String? _serverId(String body) {
    try {
      final decoded = jsonDecode(body);
      final id = decoded is Map<String, dynamic> ? decoded['id'] : null;
      return id is String && id.isNotEmpty ? id : null;
    } catch (_) {
      return null;
    }
  }
}

final memoryRepositoryProvider = Provider<MemoryRepository>((ref) {
  final db = ref.watch(databaseProvider);
  return MemoryRepository(db, ref);
});

// Watch local database memories stream with pagination
final localMemoriesStreamProvider = StreamProvider.autoDispose.family<List<UserMemory>, ({int limit, int offset})>((ref, params) {
  final repo = ref.watch(memoryRepositoryProvider);
  return repo.watchLocalMemories(limit: params.limit, offset: params.offset);
});