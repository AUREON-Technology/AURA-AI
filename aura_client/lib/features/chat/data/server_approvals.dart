/// Held tool calls the server is waiting on, as `GET /api/v3/approvals?status=pending` lists them
/// (api/approvals.py). Audit E3 (2026-11-30): a held call used to live only in the database of the
/// device that received the turn, so on another device -- or after a reinstall -- the person was
/// told an approval was waiting and could neither see nor answer it. The server's ledger rows carry
/// no arguments (tool, time and session only), so they are offered as "waiting, from another
/// device", approved by resending their approval ids on `/chat` and refused through
/// `/approvals/{id}/reject`.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';

import 'chat_repository.dart';
import 'turn_meta.dart';

class ServerApproval {
  const ServerApproval({
    required this.approvalId,
    required this.tool,
    required this.sessionId,
    required this.turnId,
    required this.expiresAt,
  });

  final String approvalId;
  final String tool;
  final String? sessionId;
  final String? turnId;
  final DateTime? expiresAt;

  static ServerApproval? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['approval_id']?.toString();
    if (id == null || id.isEmpty || raw['status'] != 'pending') return null;
    return ServerApproval(
      approvalId: id,
      tool: raw['tool']?.toString() ?? '',
      sessionId: raw['session_id']?.toString(),
      turnId: raw['turn_id']?.toString(),
      expiresAt: DateTime.tryParse(raw['expires_at']?.toString() ?? ''),
    );
  }
}

/// One held call as `GET /approvals/{id}/preview` describes it: the tool and its one-line
/// headline and risk flags, never the arguments (AP-03).
class HeldCallPreview {
  const HeldCallPreview({
    required this.approvalId,
    required this.tool,
    required this.headline,
    this.riskFlags = const [],
  });

  final String approvalId;
  final String tool;
  final String headline;
  final List<RiskFlag> riskFlags;

  static HeldCallPreview? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['approval_id']?.toString();
    if (id == null || id.isEmpty) return null;
    final tool = raw['tool']?.toString() ?? '';
    final headline = raw['headline']?.toString().trim() ?? '';
    final flags = raw['risk_flags'];
    return HeldCallPreview(
      approvalId: id,
      tool: tool,
      headline: headline.isEmpty ? tool : headline,
      riskFlags: [
        for (final flag in (flags is List ? flags : const []))
          if (flag is Map) RiskFlag.fromJson(Map<String, dynamic>.from(flag)),
      ],
    );
  }
}

class ServerApprovalsClient {
  ServerApprovalsClient(this._api);

  final AuraApiClient _api;

  Future<List<ServerApproval>> pending() async {
    final body = await _api.json(method: 'GET', path: '/api/v3/approvals?status=pending&limit=100');
    final rows = body['approvals'];
    return (rows is List ? rows : const []).map(ServerApproval.fromJson).whereType<ServerApproval>().toList();
  }

}

final serverApprovalsClientProvider =
    Provider<ServerApprovalsClient>((ref) => ServerApprovalsClient(ref.read(auraApiClientProvider)));

/// The held calls of [conversationId] that the server is waiting on and this device does not
/// already show (its own held turns appear on their message). Empty when the server keeps no
/// approval ledger (404) or cannot be reached: the device's own cards still work.
final serverPendingApprovalsProvider =
    FutureProvider.autoDispose.family<List<ServerApproval>, String>((ref, conversationId) async {
  final local = ref.watch(pendingConfirmationProvider).map((c) => c.approvalId).toSet();
  try {
    final all = await ref.read(serverApprovalsClientProvider).pending();
    return all.where((a) => a.sessionId == conversationId && !local.contains(a.approvalId)).toList();
  } on AuraApiError {
    return const [];
  }
}, retry: (_, _) => null);

/// When the server says each held approval stops working, by approval id. Empty when the server
/// keeps no approval ledger or cannot be reached: the card then counts from when the call was raised.
final serverApprovalExpiriesProvider = FutureProvider.autoDispose<Map<String, DateTime>>((ref) async {
  try {
    final all = await ref.read(serverApprovalsClientProvider).pending();
    return {for (final a in all) if (a.expiresAt != null) a.approvalId: a.expiresAt!};
  } on AuraApiError {
    return const {};
  } catch (_) {
    return const {};
  }
}, retry: (_, _) => null);

/// What a server-held turn would do, by the id of any of its calls (AP-03). Errors surface to the
/// caller: a banner that cannot say what it is asking about must not offer Approve.
final serverApprovalPreviewProvider =
    FutureProvider.autoDispose.family<List<HeldCallPreview>, String>(
  (ref, approvalId) async {
    // Not on [ServerApprovalsClient]: several screens fake that interface and need no preview.
    final body = await ref.read(auraApiClientProvider).json(
          method: 'GET',
          path: '/api/v3/approvals/${Uri.encodeComponent(approvalId)}/preview',
        );
    final rows = body['calls'];
    return (rows is List ? rows : const []).map(HeldCallPreview.fromJson).whereType<HeldCallPreview>().toList();
  },
  retry: (_, _) => null,
);
