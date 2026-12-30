/// Stable machine codes for every refusal and error this daemon can show a person.
///
/// Each one travels as a `code` field next to the English `reason`/`error`/`message` text that was
/// already there (control-server JSON bodies, terminal/debug `error` frames, the pairing status,
/// command-policy verdicts, RPC `error` frames). The English text is unchanged, so an app built
/// before codes existed keeps working; a newer app translates by `code` instead of showing the
/// English (`aura_client/lib/core/hostd/hostd_error_codes.dart`, Arabic plan stage 3, decision
/// 12). A terminal/debug `error` frame whose message wraps an underlying error also carries that
/// error alone as `detail`, so a translated message can quote it without the English prefix.
/// Terminal output of the CLI itself stays English and carries no codes.
///
/// A code is a contract with shipped apps: never rename or reuse one. Add a new code instead,
/// and an app that does not know it falls back to the English text.
library;

abstract final class HostdErrorCode {
  // --- command_policy.dart: verdicts -------------------------------------------------------
  /// Allowed: the workspace is marked trusted.
  static const workspaceTrusted = 'workspace_trusted';

  /// Allowed: a read-only command on the untrusted-workspace allowlist.
  static const readOnlyAllowlisted = 'read_only_allowlisted';

  /// Refused in every workspace: the command matches the hard denylist.
  static const commandHardDenied = 'command_hard_denied';

  /// Refused even in a trusted workspace: a destructive command names a path outside it.
  static const destructivePathOutsideWorkspace = 'destructive_path_outside_workspace';

  /// Refused even in a trusted workspace: `cd` out of the workspace, then a destructive command.
  static const destructiveAfterLeavingWorkspace = 'destructive_after_leaving_workspace';

  /// Refused: chaining, redirection or substitution in an untrusted workspace.
  static const untrustedShellSyntax = 'untrusted_shell_syntax';

  /// Queued: an untrusted workspace and a command that is not allowlisted.
  static const commandNeedsApproval = 'command_needs_approval';

  /// Refused: as [commandNeedsApproval], but with no approval queue to send it to.
  static const commandNotAllowlisted = 'command_not_allowlisted';

  /// Queued: a file write in an untrusted workspace.
  static const writeNeedsApproval = 'write_needs_approval';

  /// Refused in every workspace: a write under `.git/hooks`.
  static const protectedGitHooks = 'protected_git_hooks';

  /// Refused in every workspace: a write to `.git/config` -- or, since G-17 (SEC-10), to any
  /// `config` or `config.worktree` under `.git` (a submodule's `.git/modules/**/config` included).
  static const protectedGitConfig = 'protected_git_config';

  /// Refused in every workspace (G-17, SEC-10): a write whose final component is a `.git` file --
  /// in a linked worktree or submodule it names the git directory git uses, config and hooks
  /// included. (Hooks under `.git/modules/**/hooks` use [protectedGitHooks].)
  static const protectedGitDirFile = 'protected_git_dir_file';

  /// Refused in every workspace: a write anywhere else under `.git` -- `HEAD`, `index`, `refs/`,
  /// `objects/`, `packed-refs`, `info/`. Not code execution (hooks and config have their own codes),
  /// but a file write is not how a repository is changed: a bad `HEAD` or a clobbered `index` or
  /// object leaves it corrupt, and git commands are the way to move it.
  static const protectedGitInternals = 'protected_git_internals';

  /// Queued in every workspace (G-07, D-07): the command runs `git push`, by any spelling the
  /// daemon can see. A refusal with the same code when there is no approval queue.
  static const gitPushNeedsApproval = 'git_push_needs_approval';

  /// Queued (G-06, D-06): a trusted folder's command has an argument that resolves outside it.
  /// A refusal with the same code when there is no approval queue.
  static const pathOutsideTrustedFolder = 'path_outside_trusted_folder';

  /// OD-3: a trusted-folder command that runs code from a string (`sh -c`, `eval`, `python -c`,
  /// a pipe into a shell) waits for approval, since the outside-path check cannot see inside it.
  static const shellEscapeNeedsApproval = 'shell_escape_needs_approval';

  /// Needs confirmation (WP8, D-10c): a command from a remote task (phone or web) runs only once
  /// the person approved this exact call there.
  static const remoteCommandNeedsConfirmation = 'remote_command_needs_confirmation';

  // --- containment.dart --------------------------------------------------------------------
  /// `InvalidRootError`: the path does not exist, is not a directory, or does not resolve to one.
  static const rootNotADirectory = 'root_not_a_directory';

  /// `InvalidRootError`: the path resolves to a filesystem root.
  static const rootIsFilesystemRoot = 'root_is_filesystem_root';

  /// `InvalidRootError`: the path resolves to a denylisted folder (home, system folders, ...).
  static const rootDenylisted = 'root_denylisted';

  /// `ContainmentViolation`: the path resolves outside the granted workspace root.
  static const outsideWorkspace = 'outside_workspace';

  // --- control_server.dart and the session managers behind it -------------------------------
  static const unauthorized = 'unauthorized';

  /// 403 (OD-5): an approval, grant/trust, remote-control switch, pairing or push needs the
  /// per-launch secret only the app that started the daemon holds; the control token is not enough.
  static const operatorSecretRequired = 'operator_secret_required';
  /// DNS rebinding (INT-037): the request's Host is not the loopback interface.
  static const hostNotLoopback = 'host_not_loopback';
  static const noSuchEndpoint = 'no_such_endpoint';
  static const internalError = 'internal_error';
  static const missingParameter = 'missing_parameter';
  static const unknownAction = 'unknown_action';
  static const rootNotGranted = 'root_not_granted';
  static const pathNotFound = 'path_not_found';
  static const fileNotUtf8 = 'file_not_utf8';

  /// A read or write named a pipe, socket, device or directory, not a regular file. Reading a
  /// FIFO with no writer never returns, so it is refused before any read (audit D-P3).
  static const notARegularFile = 'not_a_regular_file';
  static const approvalNotFound = 'approval_not_found';
  static const notAGitRepository = 'not_a_git_repository';
  static const gitOutputNotUtf8 = 'git_output_not_utf8';
  static const gitCommandFailed = 'git_command_failed';
  static const unknownDiagnosticsTool = 'unknown_diagnostics_tool';
  static const taskNotFound = 'task_not_found';
  static const pairingFailed = 'pairing_failed';
  static const noPairingSession = 'no_pairing_session';
  static const pairingEnded = 'pairing_ended';
  static const workspaceNotTrusted = 'workspace_not_trusted';
  static const terminalStartFailed = 'terminal_start_failed';

  /// The Linux/macOS terminal needs `perl` to start the shell and could not run it (N-1).
  static const terminalHelperMissing = 'terminal_helper_missing';

  /// A root already has its maximum number of live terminals (FR-005); close one and try again.
  static const terminalLimitReached = 'terminal_limit_reached';
  static const debugStartFailed = 'debug_start_failed';
  static const debugUnreachable = 'debug_unreachable';

  /// 403 (G-17, SEC-10): diagnostics run a repository's linters, so only in a trusted folder.
  static const diagnosticsUntrusted = 'diagnostics_untrusted';

  /// 400: the request body is not the JSON the route expects (`POST /remote_control`).
  static const invalidRequestBody = 'invalid_request_body';

  // --- task_handler.dart: RPC errors ---------------------------------------------------------
  /// WP8 (D-10b): a remote task's call while remote control is switched off on this computer.
  static const remoteControlDisabled = 'remote_control_disabled';

  /// A remote task's terminal command while "Allow terminal commands from phone" is off here
  /// (decision D2, spec 12-04 O8). Refused on this computer whatever the phone approved.
  static const remoteTerminalDisabled = 'remote_terminal_disabled';

  /// WP8 (D-10c): a remote task's run or write arrived without `confirmed: true`.
  static const remoteConfirmationRequired = 'remote_confirmation_required';

  /// Audit D9: a phone or web task asked to read a file of secrets in an untrusted folder. Reads
  /// are never confirm-gated remotely, so nobody there could approve it; it is refused.
  static const secretReadRemote = 'secret_read_remote';

  /// G-04 (SEC-03): `task_key` is not one safe path segment.
  static const invalidTaskKey = 'invalid_task_key';

  /// G-04: isolation was requested but no worktree could be resolved for it.
  static const isolatedTaskUnresolved = 'isolated_task_unresolved';

  /// WP8: `create_task`'s `origin` is neither "desktop" nor "remote".
  static const invalidOrigin = 'invalid_origin';

  /// Audit D4 (2026-11-30): a task RPC named a `task_id` this daemon never created -- it restarted
  /// or was re-paired since `create_task`. Refused: guessing would drop a remote task's
  /// confirmation floor and its bound folder.
  static const unknownTask = 'unknown_task';

  /// ADR-092: the folder is no longer as the person was shown it, so their commit was not made.
  static const folderChanged = 'folder_changed';

  /// WP4 (D-13): isolation was requested in a folder that is not a git work tree with at least one
  /// commit. The Engineer refuses rather than working in the live folder; the person is offered
  /// "Initialize git here" (`POST /git/init`, or the `init_git` RPC from the phone or the web).
  static const isolationNeedsGit = 'isolation_needs_git';

  /// WP4 (D-13): "Initialize git here" on a folder that already is a git repository with a
  /// commit -- there is nothing to do (409 from `POST /git/init`).
  static const alreadyAGitRepo = 'already_a_git_repo';

  /// WP4 (D-13): `git init`, `git add` or the first commit failed; git's own message travels as
  /// `detail` (500 from `POST /git/init`).
  static const gitInitFailed = 'git_init_failed';

  // --- approval_queue.dart ------------------------------------------------------------------
  /// G-21 (WP9): too many approvals are already waiting for a human; the new one is refused
  /// instead of queued.
  static const approvalQueueFull = 'approval_queue_full';

  /// Every code above, for tests that check a code is one of ours.
  static const Set<String> all = {
    hostNotLoopback,
    workspaceTrusted,
    readOnlyAllowlisted,
    commandHardDenied,
    destructivePathOutsideWorkspace,
    destructiveAfterLeavingWorkspace,
    untrustedShellSyntax,
    commandNeedsApproval,
    commandNotAllowlisted,
    writeNeedsApproval,
    protectedGitHooks,
    protectedGitConfig,
    rootNotADirectory,
    rootIsFilesystemRoot,
    rootDenylisted,
    outsideWorkspace,
    unauthorized,
    operatorSecretRequired,
    noSuchEndpoint,
    internalError,
    missingParameter,
    unknownAction,
    rootNotGranted,
    pathNotFound,
    fileNotUtf8,
    notARegularFile,
    approvalNotFound,
    notAGitRepository,
    gitOutputNotUtf8,
    gitCommandFailed,
    unknownDiagnosticsTool,
    taskNotFound,
    pairingFailed,
    noPairingSession,
    pairingEnded,
    workspaceNotTrusted,
    terminalStartFailed,
    terminalHelperMissing,
    terminalLimitReached,
    debugStartFailed,
    debugUnreachable,
    protectedGitDirFile,
    protectedGitInternals,
    gitPushNeedsApproval,
    pathOutsideTrustedFolder,
    shellEscapeNeedsApproval,
    remoteCommandNeedsConfirmation,
    diagnosticsUntrusted,
    invalidRequestBody,
    remoteControlDisabled,
    remoteTerminalDisabled,
    remoteConfirmationRequired,
    secretReadRemote,
    invalidTaskKey,
    isolatedTaskUnresolved,
    invalidOrigin,
    unknownTask,
    folderChanged,
    isolationNeedsGit,
    alreadyAGitRepo,
    gitInitFailed,
    approvalQueueFull,
  };
}
