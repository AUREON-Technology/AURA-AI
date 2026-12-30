/// D8/D9: shared bookkeeping for per-task isolated git worktrees (D8 plan Part B).
///
/// Owned by exactly one instance per daemon run (constructed in `bin/aura_hostd.dart`) and handed
/// to both [TaskHandler] (agent-facing: resolves an isolated task's writes/runs against its own
/// worktree) and `ControlServer` (D9's human-facing "Agent Review" panel: lists/reviews/merges/
/// discards them) -- without a shared instance, `ControlServer` would have no way to see what
/// `TaskHandler` has isolated on the agent's behalf. Extracted out of `task_handler.dart` (D8)
/// specifically so Part C could be added without `ControlServer` reaching into `TaskHandler`'s
/// private state, or the two daemon surfaces needing a reference to each other.
library;

import 'dart:io';

import 'package:path/path.dart' as p;

import 'containment.dart';
import 'error_codes.dart';
import 'git_init.dart';
import 'git_service.dart';

/// Recorded once per task_id at `TaskHandler.createTask` time, so a task's later write/run calls
/// (which only ever carry `task_id`, not the original `isolate`/`task_key` params) can still find
/// their way to the right worktree.
class TaskIsolationConfig {
  const TaskIsolationConfig({required this.taskKey, this.baseBranch});
  final String taskKey;
  final String? baseBranch;
}

/// One isolated task's worktree, keyed by task_key. Carries [parentRootPath]/[branch] alongside
/// [root] so [IsolatedTaskRegistry.discard] (D9) can tear both down without re-deriving them, and
/// [taskKey] itself so a listing (D9's "Agent Review" panel) doesn't need the map key separately.
class IsolatedTask {
  const IsolatedTask({
    required this.taskKey,
    required this.root,
    required this.parentRootPath,
    required this.branch,
  });

  final String taskKey;
  final WorkspaceRoot root;
  final String parentRootPath;
  final String branch;

  Map<String, Object?> toJson() => {
        'task_key': taskKey,
        'worktree_path': root.canonicalPath,
        'parent_root': parentRootPath,
        'branch': branch,
      };
}

/// G-04 (SEC-03): a task_key names a directory under `<root>/.aura-workspaces/` and a branch
/// `aura/task-<key>`, and it arrives from the backend as the chat's free-form `session_id` -- a
/// value this daemon must not trust (ADR-011). Joined unchecked, an absolute key replaced the whole
/// path and `..` climbed out of the folder, binding a task to any existing directory with the
/// parent's trust. So a key is one plain path segment: no separator, no `.`/`..`, bounded length.
final RegExp _safeTaskKey = RegExp(r'^[A-Za-z0-9._-]{1,128}$');

bool isSafeTaskKey(String key) => key != '.' && key != '..' && _safeTaskKey.hasMatch(key);

/// WP4 (D-13): isolation was requested in a folder that is not a git work tree with a commit.
/// Refused before `git worktree add` -- never a silent fallback to the live folder; the person
/// is offered "Initialize git here" instead.
class IsolationNeedsGitError implements Exception {
  IsolationNeedsGitError(this.folder);

  /// The granted folder the worktree would have been carved from.
  final String folder;
  final String message = isolationNeedsGitMessage;
  final String code = HostdErrorCode.isolationNeedsGit;
  @override
  String toString() => message;
}

class TaskNotFoundError implements Exception {
  TaskNotFoundError(this.taskKey);
  final String taskKey;
  @override
  String toString() => 'no isolated workspace is known for task_key "$taskKey"';
}

class IsolatedTaskRegistry {
  IsolatedTaskRegistry(
    this._roots, [
    GitService? gitService,
    DateTime Function()? clock,
    this._unfinishedWait = const Duration(seconds: 20),
  ])  : _git = gitService ?? GitService(),
        _clock = clock ?? DateTime.now;

  /// How long a chat's copy may lie unused before [removeUnused] looks at it (owner's decision,
  /// 2026-12-30; docs/plans/desktop-app-fixes_plan.md).
  static const unusedAfter = Duration(days: 1);

  final WorkspaceRoots _roots;

  /// A dedicated `GitService` instance, never shared with `ControlServer`'s own (the deliberate
  /// human-only bypass, `git_service.dart`'s own doc comment) or `TaskHandler`'s -- this one only
  /// ever runs `worktree add`/`remove`/`branch -D` on the agent's behalf, still reached only
  /// through this registry's own containment-respecting resolution logic below.
  final GitService _git;

  final DateTime Function() _clock;

  /// When each copy was last used in this run. Across runs, the copy's own `.git` file says it: its
  /// modification time is set at every turn ([_touch]).
  final Map<String, DateTime> _lastUsed = {};

  /// Copies being looked at and removed right now, by task_key. A turn that needs one waits.
  final Map<String, Future<void>> _removals = {};

  /// Copies being made right now, by task_key. A big project takes minutes, and the folder is there from
  /// the first second: a second turn that took it for finished was given a copy in which every file that
  /// had not arrived yet looked deleted (Dec 30). It waits for the first one's instead.
  final Map<String, Future<String>> _making = {};

  /// How often a copy that some other process is still making is looked at, and for how long.
  static const _unfinishedPoll = Duration(milliseconds: 500);
  final Duration _unfinishedWait;

  final Map<String, TaskIsolationConfig> _taskConfigs = {};
  final Map<String, WorkspaceRoot> _taskRoots = {};
  final Map<String, IsolatedTask> _taskKeyWorktrees = {};

  /// Records that [taskId] wants isolation under [taskKey], and binds it immediately if
  /// [taskKey] already has a worktree (a later turn in the same chat session).
  void registerConfig(String taskId, {required String taskKey, String? baseBranch}) {
    // `TaskHandler.createTask` refuses an unsafe key with a clear RPC error first; this is the
    // floor for any other caller (G-04).
    if (!isSafeTaskKey(taskKey)) {
      throw ArgumentError.value(taskKey, 'taskKey', 'not a single safe path segment');
    }
    _taskConfigs[taskId] = TaskIsolationConfig(taskKey: taskKey, baseBranch: baseBranch);
    final existing = _taskKeyWorktrees[taskKey];
    if (existing != null && !_removals.containsKey(taskKey)) {
      _taskRoots[taskId] = existing.root;
      _touch(taskKey, existing.root.canonicalPath);
    }
  }

  /// Synchronous fast path -- see [needsResolution]'s doc comment for why callers must check
  /// this (and that) before ever awaiting [resolve], not call it unconditionally.
  ///
  /// The returned root is re-derived from the *current* grants (audit INT-002): if the parent
  /// root the worktree was carved out of has since been revoked this throws [RootRevokedError],
  /// and the worktree's trust always follows the parent's trust as it is now, not as it was when
  /// the worktree was created -- so untrusting a project immediately restores the approval gate
  /// for its isolated tasks too.
  WorkspaceRoot? boundRoot(String? taskId) {
    if (taskId == null) return null;
    final bound = _taskRoots[taskId];
    if (bound == null) return null;
    final taskKey = _taskConfigs[taskId]?.taskKey;
    if (taskKey != null) _lastUsed[taskKey] = _clock();
    return _live(bound, taskKey);
  }

  WorkspaceRoot _live(WorkspaceRoot bound, String? taskKey) {
    final info = taskKey == null ? null : _taskKeyWorktrees[taskKey];
    // Discarded (or never recorded): nothing to re-derive the parent from. The worktree itself
    // is gone with it, so any filesystem call against it fails on its own.
    if (info == null) return bound;
    final parent = _roots.byCanonicalPath(info.parentRootPath);
    if (parent == null) {
      throw RootRevokedError(
        'workspace root ${info.parentRootPath} was revoked -- its isolated task workspace can no '
        'longer be used; grant the folder again to continue',
      );
    }
    return parent.trusted == bound.trusted ? bound : bound.copyWith(trusted: parent.trusted);
  }

  /// The isolated task whose worktree is exactly [canonicalPath], or null. Lets a caller holding
  /// only a [WorkspaceRoot] -- `TaskHandler`'s post-approval revalidation -- re-derive it from the
  /// folder it was carved from, rather than from whichever granted folder happens to contain its
  /// path (G-05, SEC-08).
  IsolatedTask? parentOf(String canonicalPath) {
    for (final task in _taskKeyWorktrees.values) {
      if (task.root.canonicalPath == canonicalPath) return task;
    }
    return null;
  }

  /// `true` only when [taskId] is genuinely configured for isolation and not yet bound to a
  /// root -- i.e. the only case where [resolve] might need to do real async work (checking a
  /// directory, possibly running `git worktree add`). Even a no-op `await` on an `async` method
  /// costs one microtask hop in Dart, which is enough to break call sites elsewhere in this
  /// codebase that check state synchronously right after firing off a call without awaiting it
  /// (`task_handler.dart`'s write-gating tests) -- callers must gate on this before awaiting
  /// [resolve], never await it unconditionally.
  bool needsResolution(String? taskId) =>
      taskId != null && _taskConfigs.containsKey(taskId) && _taskRoots[taskId] == null;

  /// Resolves the effective [WorkspaceRoot] a [taskId]'s call should use: an already-bound
  /// ephemeral root, a newly-discovered one (this task's first isolated call), or `null` to fall
  /// back to the caller's own ordinary cross-all-roots search. [pathForRootLookup] is whatever
  /// path/cwd the actual RPC named -- used only to find *which* granted root the worktree should
  /// be carved out of; once found, every subsequent call for this task_id (any path) resolves
  /// against the worktree instead, never the search result again (D8 plan Part B.2.3).
  Future<WorkspaceRoot?> resolve(String? taskId, String? pathForRootLookup) async {
    if (taskId == null) return null;
    final bound = _taskRoots[taskId];
    if (bound != null) return _live(bound, _taskConfigs[taskId]?.taskKey);

    final config = _taskConfigs[taskId];
    if (config == null) return null;
    final taskKey = config.taskKey;
    // Being tidied away: wait for the answer. It is then bound again, or made anew below.
    await _removals[taskKey];

    final existing = _taskKeyWorktrees[taskKey];
    if (existing != null) {
      _taskRoots[taskId] = existing.root;
      _touch(taskKey, existing.root.canonicalPath);
      return _live(existing.root, taskKey);
    }

    final parentRoot = pathForRootLookup != null
        ? _roots.findContainingRoot(pathForRootLookup)
        : (_roots.all.isNotEmpty ? _roots.all.first : null);
    if (parentRoot == null) return null;

    final workspacesDir = p.join(parentRoot.canonicalPath, '.aura-workspaces');
    // G-04: a `.aura-workspaces` that is a link would carry `git worktree add` (and the existing-
    // directory recovery below) out of the folder before any check could see the result.
    if (FileSystemEntity.isLinkSync(workspacesDir)) {
      throw ContainmentViolation(
        '$workspacesDir is a symbolic link -- refusing to place an isolated worktree through it',
      );
    }
    final worktreePath = p.join(workspacesDir, taskKey);
    final branch = 'aura/task-$taskKey';
    final making = _making[taskKey] ??= _copyAt(parentRoot.canonicalPath, worktreePath, taskKey, config.baseBranch);
    final String canonicalWorktreePath;
    try {
      canonicalWorktreePath = await making;
    } finally {
      if (identical(_making[taskKey], making)) _making.remove(taskKey);
    }
    // G-04: fail closed unless the resolved worktree is still inside this folder's
    // `.aura-workspaces/`. A recovered directory is whatever is on disk -- a symlink planted there
    // used to become a bound root, with the parent's trust, anywhere on the machine.
    if (!p.isWithin(workspacesDir, canonicalWorktreePath)) {
      throw ContainmentViolation(
        'the isolated worktree for task_key "$taskKey" resolves to $canonicalWorktreePath, '
        'outside $workspacesDir -- refusing to bind it',
      );
    }

    // Inherits the parent root's trust exactly -- no widening, no narrowing (D8 plan, locked
    // decision: an isolated task must never be more permissive than the project it's isolated
    // from, and an already-trusted project should see no new friction).
    final ephemeralRoot = WorkspaceRoot(canonicalPath: canonicalWorktreePath, trusted: parentRoot.trusted);
    _taskKeyWorktrees[taskKey] = IsolatedTask(
      taskKey: taskKey,
      root: ephemeralRoot,
      parentRootPath: parentRoot.canonicalPath,
      branch: branch,
    );
    _taskRoots[taskId] = ephemeralRoot;
    _touch(taskKey, canonicalWorktreePath);
    return ephemeralRoot;
  }

  /// The finished copy at [worktreePath]: the one on disk, or a new one. Answers its canonical path.
  Future<String> _copyAt(String parentRoot, String worktreePath, String taskKey, String? baseBranch) async {
    if (Directory(worktreePath).existsSync()) {
      if (!await _finishedInTime(worktreePath)) {
        // Stopped halfway: AURA closed, or the computer went off, while git was making it.
        await _git.removeUnfinishedWorktree(parentRoot, worktreePath, branch: 'aura/task-$taskKey');
      } else {
        // Recovered across a daemon restart: the worktree/branch already exist on disk from an
        // earlier run (the in-memory maps above don't survive a restart, but the worktree itself
        // does) -- re-register rather than trying, and failing, to recreate it. This is what makes
        // this daemon's own restart-durability story work without a separate `reopen_task` RPC or
        // backend-side store: the filesystem is the durable source of truth, these maps are just a
        // warm cache of it.
        return Directory(worktreePath).resolveSymbolicLinksSync();
      }
    }
    // WP4 (D-13): checked cheaply, before anything is created -- `worktree add` in a folder
    // that is not a repository, or has nothing to branch from, would only fail later and
    // messier. A timed-out probe throws rather than guessing.
    final state = await _git.isolationState(parentRoot);
    if (state != GitIsolationState.ready) throw IsolationNeedsGitError(parentRoot);
    final created = await _git.createWorktree(parentRoot, taskId: taskKey, baseBranch: baseBranch);
    return File(created['worktree_path'] as String).resolveSymbolicLinksSync();
  }

  /// Whether the copy is finished, giving a git that an earlier run started, and that may still be at it,
  /// some time.
  Future<bool> _finishedInTime(String worktreePath) async {
    final waited = Stopwatch()..start();
    while (!_git.worktreeIsFinished(worktreePath)) {
      if (waited.elapsed >= _unfinishedWait) return false;
      await Future<void>.delayed(_unfinishedPoll);
    }
    return true;
  }

  /// D9's "Agent Review" panel data source -- every isolated task this daemon currently knows
  /// about, whether from this run or recovered from disk on first touch after a restart.
  List<IsolatedTask> list() => _taskKeyWorktrees.values.toList(growable: false);

  IsolatedTask? infoFor(String taskKey) => _taskKeyWorktrees[taskKey];

  /// Removes the copies no turn has used for [unusedAfter] and that hold nothing: no changed, new or
  /// ignored file and no commit of their own (`GitService.worktreeIsUntouched`). A chat that only asked
  /// questions left its whole copy of the project behind for good (desktop test, 2026-12-30). One that
  /// holds anything stays until the person merges or discards it. A chat that comes back gets a new
  /// copy, of the project as it then is.
  ///
  /// Looks at the folders on disk, so copies of earlier runs are found too. Answers how many went.
  Future<int> removeUnused() async {
    var removed = 0;
    for (final parent in List.of(_roots.all)) {
      final workspacesDir = p.join(parent.canonicalPath, '.aura-workspaces');
      if (FileSystemEntity.typeSync(workspacesDir, followLinks: false) != FileSystemEntityType.directory) continue;
      final List<FileSystemEntity> entries;
      try {
        entries = Directory(workspacesDir).listSync(followLinks: false);
      } on FileSystemException {
        continue;
      }
      for (final entry in entries) {
        final taskKey = p.basename(entry.path);
        if (entry is! Directory || !isSafeTaskKey(taskKey) || !_isUnused(taskKey, entry.path)) continue;
        final done = _removeIfUntouched(parent.canonicalPath, entry.path, taskKey);
        _removals[taskKey] = done;
        try {
          if (await done) removed++;
        } finally {
          _removals.remove(taskKey);
        }
      }
    }
    return removed;
  }

  bool _isUnused(String taskKey, String worktreePath) {
    final DateTime onDisk;
    try {
      final marker = File(p.join(worktreePath, '.git'));
      // A copy git made has a `.git` *file*. Anything else here is not one, and not ours to judge.
      if (FileSystemEntity.typeSync(marker.path, followLinks: false) != FileSystemEntityType.file) return false;
      onDisk = marker.lastModifiedSync();
    } on FileSystemException {
      return false;
    }
    final before = _clock().subtract(unusedAfter);
    final inThisRun = _lastUsed[taskKey];
    return onDisk.isBefore(before) && (inThisRun == null || inThisRun.isBefore(before));
  }

  Future<bool> _removeIfUntouched(String parentRoot, String worktreePath, String taskKey) async {
    final branch = 'aura/task-$taskKey';
    // Unbound first, without a gap: a turn that comes now goes through [resolve], which waits.
    _taskRoots.removeWhere((taskId, _) => _taskConfigs[taskId]?.taskKey == taskKey);
    if (!await _git.worktreeIsUntouched(parentRoot, worktreePath, branch: branch)) return false;
    if (!await _git.removeUntouchedWorktree(parentRoot, worktreePath, branch: branch)) return false;
    _taskKeyWorktrees.remove(taskKey);
    _lastUsed.remove(taskKey);
    return true;
  }

  void _touch(String taskKey, String worktreePath) {
    final now = _clock();
    _lastUsed[taskKey] = now;
    try {
      File(p.join(worktreePath, '.git')).setLastModifiedSync(now);
    } on FileSystemException {
      // The next run then goes by an older time; what the copy holds still decides.
    }
  }

  /// Tears down the isolated worktree/branch for [taskKey] entirely. Only ever invoked by a
  /// human's explicit "Discard" action (D9, `ControlServer`'s `/git/discard-task` route), never
  /// by the agent itself; [removeUnused] is the one other way a copy goes, and only an empty one. Throws [TaskNotFoundError] for an unknown task_key.
  Future<Map<String, Object?>> discard(String taskKey) async {
    final info = _taskKeyWorktrees.remove(taskKey);
    if (info == null) {
      throw TaskNotFoundError(taskKey);
    }
    return _git.removeWorktree(info.parentRootPath, info.root.canonicalPath, branch: info.branch);
  }
}
