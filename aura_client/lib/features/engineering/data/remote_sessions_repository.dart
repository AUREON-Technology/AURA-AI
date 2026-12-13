// The IDE's projects and agent sessions as the phone sees them (`/api/v3/remote/*`, IDE backend
// contract sections 3 and 4). The IDE publishes; the phone reads, sends a message or a stop, and
// approves through the ordinary approvals path, never through a command.
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/engineering/data/engineer_run_repository.dart';

DateTime? _time(Object? v) => v is String ? DateTime.tryParse(v)?.toLocal() : null;
int? _int(Object? v) => v is int ? v : null;

@immutable
class RemoteProject {
  const RemoteProject({
    required this.projectId,
    required this.linkId,
    required this.name,
    required this.desktopName,
    required this.online,
    this.fileCount,
    this.branch,
    this.sessionCount = 0,
    this.lastActivity,
  });

  final String projectId;
  final String linkId;
  final String name;
  final String? desktopName;
  final bool online;
  final int? fileCount;
  final String? branch;
  final int sessionCount;
  final DateTime? lastActivity;

  static RemoteProject? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['project_id'];
    final link = raw['link_id'];
    if (id is! String || id.isEmpty || link is! String || link.isEmpty) return null;
    return RemoteProject(
      projectId: id,
      linkId: link,
      name: raw['name']?.toString() ?? id,
      desktopName: raw['desktop_name'] as String?,
      online: raw['online'] == true,
      fileCount: _int(raw['file_count']),
      branch: raw['branch'] as String?,
      sessionCount: _int(raw['session_count']) ?? 0,
      lastActivity: _time(raw['last_activity_at']),
    );
  }
}

enum RemoteSessionStatus { running, waitingApproval, done, failed }

@immutable
class RemoteSession {
  const RemoteSession({
    required this.sessionId,
    required this.linkId,
    required this.projectId,
    required this.title,
    required this.status,
    this.updatedAt,
    this.lastSeq = 0,
    this.filesChanged = 0,
    this.added = 0,
    this.removed = 0,
  });

  final String sessionId;
  final String linkId;
  final String? projectId;
  final String title;
  final RemoteSessionStatus status;
  final DateTime? updatedAt;
  final int lastSeq;
  final int filesChanged;
  final int added;
  final int removed;

  static RemoteSession? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['session_id'];
    if (id is! String || id.isEmpty) return null;
    return RemoteSession(
      sessionId: id,
      linkId: raw['link_id']?.toString() ?? '',
      projectId: raw['project_id'] as String?,
      title: raw['title']?.toString() ?? '',
      status: switch (raw['status']) {
        'waiting_approval' => RemoteSessionStatus.waitingApproval,
        'done' => RemoteSessionStatus.done,
        'failed' => RemoteSessionStatus.failed,
        _ => RemoteSessionStatus.running,
      },
      updatedAt: _time(raw['updated_at']),
      lastSeq: _int(raw['last_seq']) ?? 0,
      filesChanged: _int(raw['files_changed']) ?? 0,
      added: _int(raw['added']) ?? 0,
      removed: _int(raw['removed']) ?? 0,
    );
  }
}

enum RemoteEventKind { message, step, output, fileChange, status }

@immutable
class RemoteEvent {
  const RemoteEvent({
    required this.seq,
    required this.kind,
    this.role,
    this.text = '',
    this.blocks = const [],
    this.filePath,
    this.added,
    this.removed,
    this.stepId,
    this.status,
  });

  final int seq;
  final RemoteEventKind kind;
  final String? role;
  final String text;
  final List<OutputBlock> blocks;
  final String? filePath;
  final int? added;
  final int? removed;

  /// A `step` event's id and status (`running`, `succeeded`, `failed`, `skipped`, `blocked`). A
  /// later event with the same id is that step's new status. Null from an IDE that sends neither.
  final String? stepId;
  final String? status;

  /// Null for an event kind this app does not know, so a newer IDE cannot break the page.
  static RemoteEvent? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final seq = _int(raw['seq']);
    final kind = switch (raw['kind']) {
      'message' => RemoteEventKind.message,
      'step' => RemoteEventKind.step,
      'output' => RemoteEventKind.output,
      'file_change' => RemoteEventKind.fileChange,
      'status' => RemoteEventKind.status,
      _ => null,
    };
    if (seq == null || kind == null) return null;
    final file = raw['file'];
    return RemoteEvent(
      seq: seq,
      kind: kind,
      role: raw['role'] as String?,
      text: raw['text']?.toString() ?? '',
      blocks: OutputBlock.parseAll(raw['blocks']),
      filePath: file is Map ? file['path']?.toString() : null,
      added: file is Map ? _int(file['added']) : null,
      removed: file is Map ? _int(file['removed']) : null,
      stepId: kind == RemoteEventKind.step ? raw['step_id']?.toString() : null,
      status: kind == RemoteEventKind.step ? raw['status']?.toString() : null,
    );
  }
}

class RemoteEvents {
  const RemoteEvents({required this.events, required this.lastSeq});

  final List<RemoteEvent> events;
  final int lastSeq;
}

/// Why a command was refused, in the terms the page says in words.
enum RemoteCommandRefusal { linkIdle, desktopOffline, remoteControlOff, notFound }

class RemoteCommandRefused implements Exception {
  const RemoteCommandRefused(this.reason);

  final RemoteCommandRefusal reason;
}

class RemoteSessionsRepository {
  RemoteSessionsRepository(this._api);

  final AuraApiClient _api;

  String _e(String s) => Uri.encodeComponent(s);

  /// Null on a gateway without the routes (404), so a page can say so instead of "no projects".
  Future<List<RemoteProject>?> projects() async {
    try {
      final json = await _api.json(method: 'GET', path: '/api/v3/remote/projects');
      final rows = json['projects'];
      return [if (rows is List) for (final r in rows) ?RemoteProject.tryParse(r)];
    } on AuraApiError catch (e) {
      if (e.statusCode == 404) return null;
      rethrow;
    }
  }

  /// Every session the IDE published for this person (`GET /remote/sessions`, newest first, up to
  /// 100); null on a gateway without the routes.
  Future<List<RemoteSession>?> sessions() async {
    try {
      final json = await _api.json(method: 'GET', path: '/api/v3/remote/sessions');
      final rows = json['sessions'];
      return [if (rows is List) for (final r in rows) ?RemoteSession.tryParse(r)];
    } on AuraApiError catch (e) {
      if (e.statusCode == 404) return null;
      rethrow;
    }
  }

  Future<List<RemoteSession>> projectSessions(String linkId, String projectId) async {
    final json = await _api.json(method: 'GET', path: '/api/v3/remote/projects/${_e(linkId)}/${_e(projectId)}/sessions');
    final rows = json['sessions'];
    return [if (rows is List) for (final r in rows) ?RemoteSession.tryParse(r)];
  }

  Future<RemoteSession?> session(String sessionId) async {
    final json = await _api.json(method: 'GET', path: '/api/v3/remote/sessions/${_e(sessionId)}');
    return RemoteSession.tryParse(json);
  }

  /// Events after [after]; with [waitSeconds] the server holds the request until there is one.
  Future<RemoteEvents> events(String sessionId, {int after = 0, int waitSeconds = 0}) async {
    final json = await _api.json(
      method: 'GET',
      path: '/api/v3/remote/sessions/${_e(sessionId)}/events?after=$after&limit=100&wait_s=$waitSeconds',
      timeout: Duration(seconds: waitSeconds + 15),
    );
    final rows = json['events'];
    return RemoteEvents(
      events: [if (rows is List) for (final r in rows) ?RemoteEvent.tryParse(r)],
      lastSeq: _int(json['last_seq']) ?? after,
    );
  }

  Future<void> sendMessage(String sessionId, String text) => _command(sessionId, {'kind': 'message', 'text': text});

  Future<void> stop(String sessionId) => _command(sessionId, {'kind': 'stop'});

  Future<void> _command(String sessionId, Map<String, dynamic> body) async {
    try {
      await _api.json(method: 'POST', path: '/api/v3/remote/sessions/${_e(sessionId)}/commands', body: body);
    } on AuraApiError catch (e) {
      if (e.statusCode == 409 && (e.error == 'link_idle' || e.details['error'] == 'link_idle')) {
        throw const RemoteCommandRefused(RemoteCommandRefusal.linkIdle);
      }
      if (e.statusCode == 409 && (e.error == 'desktop_offline' || e.details['error'] == 'desktop_offline')) {
        throw const RemoteCommandRefused(RemoteCommandRefusal.desktopOffline);
      }
      // That computer's own "allow control from my phone and the web" switch is off (or unknown).
      if (e.statusCode == 409 &&
          (e.error == 'remote_control_disabled' || e.details['error'] == 'remote_control_disabled')) {
        throw const RemoteCommandRefused(RemoteCommandRefusal.remoteControlOff);
      }
      if (e.statusCode == 404) throw const RemoteCommandRefused(RemoteCommandRefusal.notFound);
      rethrow;
    }
  }

  Future<void> reconnect(String linkId) =>
      _api.json(method: 'POST', path: '/api/v3/remote/desktops/${_e(linkId)}/reconnect', body: const {});
}

final remoteSessionsRepositoryProvider =
    Provider<RemoteSessionsRepository>((ref) => RemoteSessionsRepository(ref.read(auraApiClientProvider)));

/// `null` data means the gateway has no `/remote/*` routes.
final remoteProjectsProvider =
    FutureProvider.autoDispose<List<RemoteProject>?>(
      (ref) => ref.read(remoteSessionsRepositoryProvider).projects(),
      retry: (_, _) => null,
    );

/// `null` data means the gateway has no `/remote/*` routes.
final remoteSessionsProvider = FutureProvider.autoDispose<List<RemoteSession>?>(
  (ref) => ref.read(remoteSessionsRepositoryProvider).sessions(),
  retry: (_, _) => null,
);

final remoteProjectSessionsProvider = FutureProvider.autoDispose.family<List<RemoteSession>, (String, String)>(
  (ref, key) => ref.read(remoteSessionsRepositoryProvider).projectSessions(key.$1, key.$2),
  retry: (_, _) => null,
);
