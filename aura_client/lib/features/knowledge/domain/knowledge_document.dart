import 'package:aura_client/core/files/file_details.dart';

class KnowledgeDocument {
  final String id;
  final String title;
  final int version;
  final String status;
  final bool cagPinned;
  final DateTime? createdAt;

  /// The file it came from and how much of it was read (`read`, `partly_read`, `unreadable`).
  /// [FileDetails.none] and empty for pasted text and for documents from before this was kept.
  final FileDetails file;
  final String readStatus;

  const KnowledgeDocument({
    required this.id,
    required this.title,
    required this.version,
    required this.status,
    this.cagPinned = false,
    this.createdAt,
    this.file = FileDetails.none,
    this.readStatus = '',
    this.readState = 'ready',
  });

  /// A file the server is still reading, or could not finish (`reading` in the same answer). It is
  /// not a document yet, so nothing can be done with it but wait.
  factory KnowledgeDocument.pending(Map<String, dynamic> json) => KnowledgeDocument(
        id: json['id']?.toString() ?? '',
        title: json['name']?.toString() ?? '',
        version: 1,
        status: 'active',
        createdAt: DateTime.tryParse(json['created_at']?.toString() ?? ''),
        file: FileDetails.fromJson(json['details']),
        readState: json['state']?.toString() ?? 'reading',
      );

  /// `ready` for a document; `reading` or `failed` for a [KnowledgeDocument.pending] one.
  final String readState;

  bool get isPending => readState != 'ready';
  bool get isReading => readState == 'reading';

  bool get isQuarantined => status.toLowerCase().contains('quarantine');

  factory KnowledgeDocument.fromJson(Map<String, dynamic> json) {
    return KnowledgeDocument(
      id: (json['document_id'] ?? json['id'] ?? '').toString(),
      title: (json['title'] ?? 'Untitled').toString(),
      version: json['version'] is num ? (json['version'] as num).toInt() : 1,
      status: (json['status'] ?? 'active').toString(),
      cagPinned: json['cag_pinned'] == true,
      createdAt: DateTime.tryParse(json['created_at']?.toString() ?? ''),
      file: FileDetails.fromJson(json['file']),
      readStatus: json['file'] is Map ? (json['file'] as Map)['status']?.toString() ?? '' : '',
    );
  }
}

class KnowledgeSearchResult {
  final List<Map<String, dynamic>> results;
  final bool searchedButEmpty;

  /// Why the search did not run, when it did not (offline, a refusal, a server error). Without it
  /// a failure read as "nothing relevant turned up" (audit C6).
  final String? failure;

  const KnowledgeSearchResult({
    required this.results,
    required this.searchedButEmpty,
    this.failure,
  });
}

/// Why an ingest or upload did not reach a 2xx answer (INT-021).
enum KnowledgeIngestFailure {
  /// Over the server's per-document byte limit (422 `details.limit_bytes`, or the client's
  /// own pre-check against it).
  tooLarge,

  /// 429 from the per-user or per-IP rate limiter.
  rateLimited,

  /// 503: a dependency (embedder, vector store) is down or the feature is off.
  unavailable,

  /// 409: the same Idempotency-Key is still being processed by an earlier attempt.
  inProgress,

  /// 401 after the one token refresh.
  unauthorized,

  /// 403: no knowledge-write capability.
  forbidden,

  /// Any other 4xx: the server read the request and refused it.
  rejected,

  /// No answer in time; the server may still have saved it.
  timeout,

  /// The request did not complete (no connection, reset).
  network,

  /// Any other 5xx.
  server,
}

class KnowledgeIngestResult {
  final bool ok;
  final int quarantinedChunks;
  final String? skippedReason;
  final String? documentId;

  /// Whether search can find the document yet. `false` while the server's index is being rebuilt:
  /// the document is stored, but stays invisible to every query until then. `null` when the server
  /// did not say (an older server, or one that could not check).
  final bool? searchable;

  /// The file arrived and the server is still reading it (202): it becomes a document when that is
  /// done, and shows in the list until then.
  final bool beingRead;

  /// Set when [ok] is false.
  final KnowledgeIngestFailure? failure;

  /// The server's own message, when it sent one.
  final String? failureMessage;

  /// The byte limit the server (or the client's pre-check) applied, for [KnowledgeIngestFailure.tooLarge].
  final int? limitBytes;

  const KnowledgeIngestResult({
    required this.ok,
    this.quarantinedChunks = 0,
    this.skippedReason,
    this.documentId,
    this.searchable,
    this.beingRead = false,
    this.failure,
    this.failureMessage,
    this.limitBytes,
  });

  const KnowledgeIngestResult.failed(
    KnowledgeIngestFailure this.failure, {
    this.failureMessage,
    this.limitBytes,
  })  : ok = false,
        quarantinedChunks = 0,
        skippedReason = null,
        documentId = null,
        beingRead = false,
        searchable = null;

  /// A retry of this same write should carry the same Idempotency-Key (INT-017): the server
  /// may already have stored it (timeout, network, 5xx), is still storing it (409), or refused
  /// it without storing anything (429, 503) -- in each case the server either replays the
  /// first answer or runs the write once. A definite refusal (422, 403) starts afresh.
  bool get retryWithSameKey => switch (failure) {
        KnowledgeIngestFailure.timeout ||
        KnowledgeIngestFailure.network ||
        KnowledgeIngestFailure.server ||
        KnowledgeIngestFailure.unavailable ||
        KnowledgeIngestFailure.rateLimited ||
        KnowledgeIngestFailure.inProgress =>
          true,
        _ => false,
      };
}

/// Snapshot of the caller's CAG prefix budget (ADR-010).
class CagPreview {
  final bool enabled;
  final int tokens;
  final int budget;
  final List<Map<String, dynamic>> documents;
  final String? identity;
  final String text;

  const CagPreview({
    required this.enabled,
    required this.tokens,
    required this.budget,
    this.documents = const [],
    this.identity,
    this.text = '',
  });

  factory CagPreview.fromJson(Map<String, dynamic> json) {
    final docs = json['documents'];
    return CagPreview(
      enabled: json['enabled'] != false,
      tokens: json['tokens'] is num ? (json['tokens'] as num).toInt() : 0,
      budget: json['budget'] is num ? (json['budget'] as num).toInt() : 0,
      documents: docs is List
          ? docs.whereType<Map>().map((e) => Map<String, dynamic>.from(e)).toList()
          : const [],
      identity: json['identity']?.toString(),
      text: (json['text'] ?? '').toString(),
    );
  }
}
