// The Engineer's background commands (ADR-085): what it started with `start_background_command`
// and left running, listed, read and stopped over REST for the desktop IDE's Jobs panel.
//
//   GET  /api/v3/engineering/jobs                 -> {"jobs": [...], "limit": 3}
//   GET  /api/v3/engineering/jobs/{id}/output     -> {"job_id", "running", "exit_code", "offset",
//                                                     "next_offset", "total_chars", "output"}
//   POST /api/v3/engineering/jobs/{id}/stop       -> {"job_id", "stopped", "exit_code"}
//
// Each takes the session, workspace root and paired computer the desktop Engineer's chat turns
// send. A 404 means the server (or this workspace) has no background commands: the panel then
// shows its empty state, never an error.
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';

int? _int(Object? v) => v is int ? v : (v is num ? v.toInt() : (v is String ? int.tryParse(v) : null));

/// One background command as the server lists it.
class BackgroundJob {
  const BackgroundJob({
    required this.id,
    required this.running,
    required this.command,
    this.exitCode,
    this.outputChars = 0,
  });

  factory BackgroundJob.fromJson(Map<String, dynamic> json) => BackgroundJob(
        id: (json['id'] ?? json['job_id'] ?? '').toString(),
        running: json['running'] == true,
        command: (json['command'] ?? '').toString(),
        exitCode: _int(json['exit_code']),
        outputChars: _int(json['output_chars']) ?? 0,
      );

  final String id;
  final bool running;
  final String command;

  /// The command's exit code once it has ended; null while it runs (or when it was never told).
  final int? exitCode;
  final int outputChars;
}

/// `GET /engineering/jobs`: the jobs, and how many may run at once.
class BackgroundJobList {
  const BackgroundJobList({this.jobs = const [], this.limit, this.supported = true});

  factory BackgroundJobList.fromJson(Map<String, dynamic> json) {
    final raw = json['jobs'];
    return BackgroundJobList(
      jobs: [
        if (raw is List)
          for (final j in raw)
            if (j is Map) BackgroundJob.fromJson(Map<String, dynamic>.from(j)),
      ],
      limit: _int(json['limit']),
    );
  }

  /// The answer to a server or workspace that has no background commands (404).
  static const unsupported = BackgroundJobList(supported: false);

  final List<BackgroundJob> jobs;
  final int? limit;
  final bool supported;

  Iterable<BackgroundJob> get running => jobs.where((j) => j.running);
}

/// A slice of a job's output, from [offset] to [nextOffset].
class BackgroundJobOutput {
  const BackgroundJobOutput({
    required this.jobId,
    required this.running,
    required this.offset,
    required this.nextOffset,
    required this.output,
    this.exitCode,
    this.totalChars,
  });

  factory BackgroundJobOutput.fromJson(Map<String, dynamic> json) {
    final offset = _int(json['offset']) ?? 0;
    final output = (json['output'] ?? '').toString();
    return BackgroundJobOutput(
      jobId: (json['job_id'] ?? '').toString(),
      running: json['running'] == true,
      exitCode: _int(json['exit_code']),
      offset: offset,
      nextOffset: _int(json['next_offset']) ?? offset + output.length,
      totalChars: _int(json['total_chars']),
      output: output,
    );
  }

  final String jobId;
  final bool running;
  final int? exitCode;
  final int offset;
  final int nextOffset;
  final int? totalChars;
  final String output;
}

/// `POST /engineering/jobs/{id}/stop`'s answer.
class BackgroundJobStop {
  const BackgroundJobStop({required this.jobId, required this.stopped, this.exitCode});

  factory BackgroundJobStop.fromJson(Map<String, dynamic> json) => BackgroundJobStop(
        jobId: (json['job_id'] ?? '').toString(),
        stopped: json['stopped'] == true,
        exitCode: _int(json['exit_code']),
      );

  final String jobId;
  final bool stopped;
  final int? exitCode;
}

/// Whose jobs: the Engineer chat (its session id), the folder it works in and the computer it runs
/// on, as the desktop chat turns send them.
class EngineerJobsScope {
  const EngineerJobsScope({required this.sessionId, this.workspaceRoot, this.hostDeviceId});

  final String sessionId;
  final String? workspaceRoot;
  final String? hostDeviceId;

  Map<String, String> get query => {
        'session_id': sessionId,
        'workspace_root': ?workspaceRoot,
        'host_device_id': ?hostDeviceId,
      };

  @override
  bool operator ==(Object other) =>
      other is EngineerJobsScope &&
      other.sessionId == sessionId &&
      other.workspaceRoot == workspaceRoot &&
      other.hostDeviceId == hostDeviceId;

  @override
  int get hashCode => Object.hash(sessionId, workspaceRoot, hostDeviceId);
}

class EngineerJobsRepository {
  EngineerJobsRepository(this._api);

  final AuraApiClient _api;

  static const _base = '/api/v3/engineering/jobs';

  static String path(String suffix, Map<String, String> query) {
    final q = Uri(queryParameters: query.isEmpty ? null : query).query;
    return q.isEmpty ? '$_base$suffix' : '$_base$suffix?$q';
  }

  static bool _missing(Object e) => e is AuraApiError && e.statusCode == 404;

  Future<BackgroundJobList> list(EngineerJobsScope scope) async {
    try {
      return BackgroundJobList.fromJson(await _api.json(method: 'GET', path: path('', scope.query)));
    } catch (e) {
      if (_missing(e)) return BackgroundJobList.unsupported;
      rethrow;
    }
  }

  /// The job's output from [offset] on; null when the server has no such job (404).
  Future<BackgroundJobOutput?> output(String jobId, EngineerJobsScope scope, {int offset = 0}) async {
    try {
      final json = await _api.json(
        method: 'GET',
        path: path('/${Uri.encodeComponent(jobId)}/output', {'offset': '$offset', ...scope.query}),
      );
      return BackgroundJobOutput.fromJson(json);
    } catch (e) {
      if (_missing(e)) return null;
      rethrow;
    }
  }

  /// Stops the job; null when the server has no such job (404). Sends an `Idempotency-Key`, so a
  /// retried stop is one stop.
  Future<BackgroundJobStop?> stop(String jobId, EngineerJobsScope scope) async {
    try {
      final json = await _api.json(
        method: 'POST',
        path: path('/${Uri.encodeComponent(jobId)}/stop', scope.query),
      );
      return BackgroundJobStop.fromJson(json);
    } catch (e) {
      if (_missing(e)) return null;
      rethrow;
    }
  }
}

final engineerJobsRepositoryProvider = Provider<EngineerJobsRepository>(
  (ref) => EngineerJobsRepository(ref.read(auraApiClientProvider)),
);
