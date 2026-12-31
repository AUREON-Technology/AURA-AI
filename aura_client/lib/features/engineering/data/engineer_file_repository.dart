/// One changed file as the phone's file view reads it (phone spec 6.4), from whichever place knows
/// it:
///
/// * a recorded run of this account (`GET /engineering/runs/{id}/file`): a small diff built from
///   what the Engineer was asked to change; the full file is never kept, so [EngineerFile.content]
///   is null;
/// * a cloud session's workspace (`GET /cloud/sessions/{id}/files/content`): diff and full
///   content, and Undo (`POST /cloud/sessions/{id}/files/undo`);
/// * an IDE session (`GET /remote/sessions/{id}/files/content`): what the IDE reported.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';

enum EngineerFileSource { run, cloud, ide }

/// Which file to open. Value equality, so it can key a provider.
@immutable
class EngineerFileTarget {
  const EngineerFileTarget.run(String runId, {required this.path, this.added, this.removed})
      : source = EngineerFileSource.run,
        id = runId;

  const EngineerFileTarget.cloud(String sessionId, {required this.path, this.added, this.removed})
      : source = EngineerFileSource.cloud,
        id = sessionId;

  const EngineerFileTarget.ide(String sessionId, {required this.path, this.added, this.removed})
      : source = EngineerFileSource.ide,
        id = sessionId;

  final EngineerFileSource source;

  /// The run id, or the session id.
  final String id;
  final String path;

  /// Line counts already known where the file was listed; the file itself supplies them when it can.
  final int? added;
  final int? removed;

  /// The session this file belongs to, for Ask and Undo; null for a run, which names no session.
  String? get sessionId => source == EngineerFileSource.run ? null : id;

  @override
  bool operator ==(Object other) =>
      other is EngineerFileTarget && other.source == source && other.id == id && other.path == path;

  @override
  int get hashCode => Object.hash(source, id, path);
}

@immutable
class EngineerFile {
  const EngineerFile({
    required this.path,
    required this.diff,
    this.added,
    this.removed,
    this.content,
    this.truncated = false,
    this.withheld,
    this.undoable = false,
    this.state,
    this.workspaceState,
    this.saved = false,
  });

  /// Kept from the session's last message, not read just now: the change is there, the whole file is not.
  final bool saved;

  final String path;
  final String diff;
  final int? added;
  final int? removed;

  /// The whole file, or null where the source does not keep it.
  final String? content;
  final bool truncated;

  /// Why there is no [content] though the source keeps files: `binary`, `symlink`, `too_large`,
  /// `deleted`.
  final String? withheld;

  /// Whether Undo would be accepted (cloud only; the server decides).
  final bool undoable;

  /// How far the change has travelled: `uncommitted`, `committed` or `pushed` (cloud only).
  final String? state;

  /// A cloud workspace that is not awake (`asleep`, `no_workspace`) has no file to read.
  final String? workspaceState;
}

/// A changed file in a list (`GET /cloud/sessions/{id}/files`).
@immutable
class ChangedFile {
  const ChangedFile({required this.path, this.status, this.added, this.removed, this.state, this.undoable = false});

  final String path;
  final String? status;
  final int? added;
  final int? removed;
  final String? state;
  final bool undoable;

  static ChangedFile? tryParse(Object? raw) {
    if (raw is! Map || raw['path'] is! String || (raw['path'] as String).isEmpty) return null;
    return ChangedFile(
      path: raw['path'] as String,
      status: raw['status']?.toString(),
      added: raw['added'] is int ? raw['added'] as int : null,
      removed: raw['removed'] is int ? raw['removed'] as int : null,
      state: raw['state']?.toString(),
      undoable: raw['undoable'] == true,
    );
  }
}

class ChangedFiles {
  const ChangedFiles({
    required this.files,
    this.workspaceState = 'ready',
    this.workspaceId,
    this.truncated = false,
    this.savedAt,
    this.keptUntil,
  });

  final List<ChangedFile> files;

  /// `ready`, `asleep` or `no_workspace`. An asleep one lists what was kept from the last message, and
  /// nothing for a session from before that was kept.
  final String workspaceState;

  /// The workspace to wake, when there is one.
  final String? workspaceId;

  /// When the list was kept and until when, when it was not read just now.
  final DateTime? savedAt;
  final DateTime? keptUntil;
  final bool truncated;
}

/// Why Undo was refused, in the terms the page says in words.
enum UndoRefusal { alreadyPushed, notChanged, noWorkspace, needsConfirmation, other }

class UndoRefused implements Exception {
  const UndoRefused(this.reason);

  final UndoRefusal reason;
}

class EngineerFileRepository {
  EngineerFileRepository(this._api);

  final AuraApiClient _api;

  String _e(String s) => Uri.encodeComponent(s);
  static int? _int(Object? v) => v is int ? v : null;

  /// Throws [AuraApiError]; a 403 whose `reason` is `secret_file` means the file is never shown.
  Future<EngineerFile> load(EngineerFileTarget target) async {
    switch (target.source) {
      case EngineerFileSource.run:
        final json = await _api.json(method: 'GET', path: '/api/v3/engineering/runs/${_e(target.id)}/file');
        return EngineerFile(
          path: json['path']?.toString() ?? target.path,
          diff: json['diff']?.toString() ?? '',
          truncated: json['truncated'] == true,
          added: target.added,
          removed: target.removed,
        );
      case EngineerFileSource.cloud:
        final json = await _api.json(
          method: 'GET',
          path: '/api/v3/cloud/sessions/${_e(target.id)}/files/content?path=${_e(target.path)}',
        );
        final file = json['file'];
        final workspace = json['workspace'];
        final workspaceState = workspace is Map ? workspace['state']?.toString() : null;
        if (file is! Map) {
          return EngineerFile(path: target.path, diff: '', workspaceState: workspaceState ?? 'asleep');
        }
        return EngineerFile(
          path: file['path']?.toString() ?? target.path,
          diff: file['diff']?.toString() ?? '',
          added: _int(file['added']) ?? target.added,
          removed: _int(file['removed']) ?? target.removed,
          content: file['content']?.toString(),
          truncated: file['truncated'] == true,
          withheld: file['withheld']?.toString(),
          undoable: file['undoable'] == true,
          state: file['state']?.toString(),
          workspaceState: workspaceState,
          saved: json['saved'] is Map,
        );
      case EngineerFileSource.ide:
        final json = await _api.json(
          method: 'GET',
          path: '/api/v3/remote/sessions/${_e(target.id)}/files/content?path=${_e(target.path)}',
        );
        return EngineerFile(
          path: json['path']?.toString() ?? target.path,
          diff: json['diff']?.toString() ?? '',
          added: _int(json['added']) ?? target.added,
          removed: _int(json['removed']) ?? target.removed,
          content: json['content']?.toString(),
          truncated: json['truncated'] == true,
        );
    }
  }

  /// The files a cloud session changed (`GET /cloud/sessions/{id}/files`).
  Future<ChangedFiles> cloudChangedFiles(String sessionId) async {
    final json = await _api.json(
      method: 'GET',
      path: '/api/v3/cloud/sessions/${_e(sessionId)}/files',
      // A workspace that was just woken takes about half a minute to answer.
      timeout: const Duration(seconds: 90),
    );
    final rows = json['files'];
    final workspace = json['workspace'];
    final saved = json['saved'];
    return ChangedFiles(
      files: [if (rows is List) for (final r in rows) ?ChangedFile.tryParse(r)],
      workspaceState: workspace is Map ? workspace['state']?.toString() ?? 'ready' : 'ready',
      workspaceId: workspace is Map ? workspace['id']?.toString() : null,
      truncated: json['truncated'] == true,
      savedAt: saved is Map ? DateTime.tryParse(saved['at']?.toString() ?? '') : null,
      keptUntil: saved is Map ? DateTime.tryParse(saved['kept_until']?.toString() ?? '') : null,
    );
  }

  /// The files an IDE session reported changing (`GET /remote/sessions/{id}/files`). The rows carry
  /// only `path`, `added`, `removed` and `changed_at`: there is no workspace state and no Undo here.
  Future<ChangedFiles> ideChangedFiles(String sessionId) async {
    final json = await _api.json(method: 'GET', path: '/api/v3/remote/sessions/${_e(sessionId)}/files');
    final rows = json['files'];
    return ChangedFiles(files: [if (rows is List) for (final r in rows) ?ChangedFile.tryParse(r)]);
  }

  /// Puts one changed file of a cloud session back (`POST /cloud/sessions/{id}/files/undo`).
  /// Throws [UndoRefused] for a refusal the page says in words; anything else is an [AuraApiError].
  Future<void> undoCloud(String sessionId, String path) async {
    try {
      await _api.json(
        method: 'POST',
        path: '/api/v3/cloud/sessions/${_e(sessionId)}/files/undo',
        body: {'path': path},
        timeout: const Duration(seconds: 130),
      );
    } on AuraApiError catch (e) {
      if (e.statusCode == 409) {
        final code = e.details['code']?.toString();
        throw UndoRefused(switch (code) {
          'already_pushed' => UndoRefusal.alreadyPushed,
          'not_changed' => UndoRefusal.notChanged,
          'no_checkout' || 'workspace_missing' => UndoRefusal.noWorkspace,
          'confirmation_required' => UndoRefusal.needsConfirmation,
          _ => UndoRefusal.other,
        });
      }
      rethrow;
    }
  }
}

final engineerFileRepositoryProvider =
    Provider<EngineerFileRepository>((ref) => EngineerFileRepository(ref.read(auraApiClientProvider)));

final engineerFileProvider = FutureProvider.autoDispose.family<EngineerFile, EngineerFileTarget>(
  (ref, target) => ref.read(engineerFileRepositoryProvider).load(target),
  retry: (_, _) => null,
);

final ideChangedFilesProvider = FutureProvider.autoDispose.family<ChangedFiles, String>(
  (ref, sessionId) => ref.read(engineerFileRepositoryProvider).ideChangedFiles(sessionId),
  retry: (_, _) => null,
);

final cloudChangedFilesProvider = FutureProvider.autoDispose.family<ChangedFiles, String>(
  (ref, sessionId) => ref.read(engineerFileRepositoryProvider).cloudChangedFiles(sessionId),
  retry: (_, _) => null,
);
