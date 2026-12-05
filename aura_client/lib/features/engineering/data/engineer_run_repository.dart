import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/network/aura_api_client.dart';

/// One row from `GET /api/v3/engineering/runs` -- a durable record of what an engineer-agent
/// tool call did (PR opened, branch created, sandbox command run), outliving the chat turn that
/// produced it. Read-only from the client's perspective: there is no create/update method here,
/// matching the backend's `EngineerRunStore` port, which the client never writes to directly --
/// every row is server-authored from an actual tool execution.
class EngineerRun {
  final String id;
  final String turnId;
  final String correlationId;
  final String persona;
  final String tool;
  final String callId;
  final String status; // pending | succeeded | failed
  final String? prUrl;
  final String? branch;
  final String? commitSha;
  final String? sandboxTranscript;

  /// The file a file-change call touched and its line counts (server migration 0044). Null on a row
  /// from before it, or one that changed no file. [linesRemoved] null with a path means the server
  /// could not tell: unknown, not zero.
  final String? path;
  final int? linesAdded;
  final int? linesRemoved;
  final DateTime createdAt;
  final DateTime updatedAt;

  const EngineerRun({
    required this.id,
    required this.turnId,
    required this.correlationId,
    required this.persona,
    required this.tool,
    required this.callId,
    required this.status,
    this.prUrl,
    this.branch,
    this.commitSha,
    this.sandboxTranscript,
    this.path,
    this.linesAdded,
    this.linesRemoved,
    required this.createdAt,
    required this.updatedAt,
  });

  factory EngineerRun.fromJson(Map<String, dynamic> json) {
    return EngineerRun(
      id: json['id']?.toString() ?? '',
      turnId: json['turn_id']?.toString() ?? '',
      correlationId: json['correlation_id']?.toString() ?? '',
      persona: json['persona']?.toString() ?? '',
      tool: json['tool']?.toString() ?? '',
      callId: json['call_id']?.toString() ?? '',
      status: json['status']?.toString() ?? 'pending',
      prUrl: json['pr_url']?.toString(),
      branch: json['branch']?.toString(),
      commitSha: json['commit_sha']?.toString(),
      sandboxTranscript: json['sandbox_transcript']?.toString(),
      path: json['path'] is String && (json['path'] as String).isNotEmpty ? json['path'] as String : null,
      linesAdded: json['lines_added'] is int ? json['lines_added'] as int : null,
      linesRemoved: json['lines_removed'] is int ? json['lines_removed'] as int : null,
      createdAt: DateTime.tryParse(json['created_at']?.toString() ?? '') ?? DateTime.now(),
      updatedAt: DateTime.tryParse(json['updated_at']?.toString() ?? '') ?? DateTime.now(),
    );
  }
}

/// Engineer Task History: every engineer-agent tool outcome for the signed-in user, newest
/// first. `autoDispose` so opening the history screen always sees fresh data rather than a stale
/// cached list from a much earlier session.
///
/// Through [AuraApiClient] (INT-024): attestation headers, one retry on 401, a deadline, and a
/// typed [AuraApiError] on failure rather than a bare `Exception`.
final engineerRunsProvider = FutureProvider.autoDispose<List<EngineerRun>>((ref) async {
  final decoded = await ref.read(auraApiClientProvider).json(
        method: 'GET',
        path: '/api/v3/engineering/runs',
      );
  final rows = decoded['runs'];
  return (rows is List ? rows : const [])
      .whereType<Map>()
      .map((r) => EngineerRun.fromJson(r.map((k, v) => MapEntry(k.toString(), v))))
      .toList();
});


/// One recorded file change as a small unified diff (`GET /engineering/runs/{id}/diff`). It is built
/// from what the Engineer was asked to change, not read from the file on the computer, so it works
/// with the computer off ([basis] says so).
class RunDiff {
  const RunDiff({required this.path, required this.diff, required this.truncated});

  final String path;
  final String diff;
  final bool truncated;
}

/// Throws an [AuraApiError]; a 403 whose `reason` is `secret_file` means the file is never shown.
final engineerRunDiffProvider = FutureProvider.autoDispose.family<RunDiff, String>((ref, runId) async {
  final decoded = await ref.read(auraApiClientProvider).json(
        method: 'GET',
        path: '/api/v3/engineering/runs/${Uri.encodeComponent(runId)}/diff',
      );
  return RunDiff(
    path: decoded['path']?.toString() ?? '',
    diff: decoded['diff']?.toString() ?? '',
    truncated: decoded['truncated'] == true,
  );
});
