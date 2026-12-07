/// The person's tool-approval ledger as `GET /api/v3/approvals` lists it (api/approvals.py):
/// pending and past, newest first, cursor-paged. Read-only here. A held call is approved from the
/// chat that holds it and refused through `/approvals/{id}/reject` (see `server_approvals.dart`);
/// this is the place to look back at what was asked and what was decided.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';

/// The statuses the ledger reports (`domain/approvals.py::ApprovalStatus`).
enum ApprovalState { pending, approved, rejected, superseded, expired, unknown }

ApprovalState approvalStateFromWire(Object? raw) => switch (raw) {
      'pending' => ApprovalState.pending,
      'approved' => ApprovalState.approved,
      'rejected' => ApprovalState.rejected,
      'superseded' => ApprovalState.superseded,
      'expired' => ApprovalState.expired,
      _ => ApprovalState.unknown,
    };

class ApprovalRecord {
  const ApprovalRecord({
    required this.approvalId,
    required this.state,
    required this.tool,
    required this.createdAt,
    this.decidedAt,
    this.decidedVia,
    this.sessionId,
  });

  final String approvalId;
  final ApprovalState state;
  final String tool;
  final DateTime? createdAt;
  final DateTime? decidedAt;
  final String? decidedVia;
  final String? sessionId;

  static ApprovalRecord? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['approval_id']?.toString();
    if (id == null || id.isEmpty) return null;
    return ApprovalRecord(
      approvalId: id,
      state: approvalStateFromWire(raw['status']),
      tool: raw['tool']?.toString() ?? '',
      createdAt: DateTime.tryParse(raw['created_at']?.toString() ?? ''),
      decidedAt: DateTime.tryParse(raw['decided_at']?.toString() ?? ''),
      decidedVia: raw['decided_via']?.toString(),
      sessionId: raw['session_id']?.toString(),
    );
  }
}

class ApprovalsPageResult {
  const ApprovalsPageResult({required this.records, required this.nextCursor});

  final List<ApprovalRecord> records;
  final String? nextCursor;
}

class ApprovalsHistoryClient {
  ApprovalsHistoryClient(this._api);

  final AuraApiClient _api;

  /// One page, newest first. [status] is a wire status, or null for every status.
  Future<ApprovalsPageResult> page({String? status, String? cursor, int limit = 30}) async {
    final query = <String, String>{
      'limit': '$limit',
      'status': ?status,
      'cursor': ?cursor,
    };
    final body = await _api.json(
      method: 'GET',
      path: '/api/v3/approvals?${Uri(queryParameters: query).query}',
    );
    final rows = body['approvals'];
    final next = body['next_cursor'];
    return ApprovalsPageResult(
      records: (rows is List ? rows : const []).map(ApprovalRecord.fromJson).whereType<ApprovalRecord>().toList(),
      nextCursor: next is String && next.isNotEmpty ? next : null,
    );
  }
}

final approvalsHistoryClientProvider =
    Provider<ApprovalsHistoryClient>((ref) => ApprovalsHistoryClient(ref.read(auraApiClientProvider)));
