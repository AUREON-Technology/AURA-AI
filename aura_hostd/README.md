# aura_hostd

Local daemon for AURA's desktop Engineer agent. It pairs with the backend's
`/api/v3/host/agent` WebSocket (`aura_backend/aura_core/api/host_agent.py`) and lets the
Engineer persona's `write_file`/`edit_file`/`run_command`/`git_*` tools act on this machine's
real files and terminal instead of the server-side Docker sandbox. See
`docs/architecture/011-desktop-engineer-agent.md` for the full design and what is and is not
implemented yet.

## Status

Checked against the source on 2026-12-11 (UX-20). This is the daemon core: the WebSocket client,
workspace-root grants, path containment, a hard command denylist, a trust-based command policy and
streamed `run_command` output, plus the pieces an earlier version of this section listed as
missing:

- **Pairing.** `aura_hostd auth pair` and the control server's `/pair/start` and `/pair/status`
  trade a short code for a device token through `/api/v3/auth/desktop/pair/*`
  (`lib/src/pairing_client.dart`); approval happens on a signed-in device. `auth set-token`
  remains for supplying a token out of band.
- **Interactive consent.** Operations the command policy marks as needing approval wait in
  `lib/src/approval_queue.dart` until someone answers through the Desktop IDE (the control
  server's `GET /approvals` and `POST /approvals/<id>/respond`) or the request times out. Each
  answer is checked against the operation as it stands when it runs.
- **A real terminal.** The control server's `/terminal` WebSocket runs an interactive shell in a
  real pseudo-terminal: ConPTY on Windows (`pty_session.dart`), a POSIX PTY on Linux
  (`posix_pty_session.dart`, run in Host Daemon CI). The POSIX one has not run on macOS yet.

Still true:

- **`run_command` is not a PTY.** The backend's `run` RPC still wraps a command in
  `stdbuf -oL -eL` where that binary exists (Linux; usually absent on macOS, skipped on Windows)
  to get line-buffered output. That is an approximation: no raw mode, no resize, no job control,
  and no effect on a runtime that sets its own buffering, such as Python.
- **macOS is unverified** for the PTY and for the daemon as a whole; no CI job runs on it.

## Usage

```bash
dart pub get

# One-time setup
# The token is read from stdin, so it never shows in the process list or shell history.
dart run bin/aura_hostd.dart auth set-token - --backend-url https://your-aura-backend < token.txt
dart run bin/aura_hostd.dart grant /path/to/a/project        # untrusted: read-only commands only
dart run bin/aura_hostd.dart trust /path/to/a/project         # allow commands beyond the allowlist

dart run bin/aura_hostd.dart roots                            # list granted workspace roots
dart run bin/aura_hostd.dart run                               # connect and serve until killed
dart run bin/aura_hostd.dart auth unpair                       # forget this computer's token here
dart run bin/aura_hostd.dart version                           # or --version: "aura_hostd 3.0.1 (build 1234)"
                                                               # ("aura_hostd source build" for a build from source)
```

### Version and self-update

A released binary knows which release it is: CI compiles it with
`--define=AURA_HOSTD_VERSION=<x.y.z> --define=AURA_HOSTD_BUILD=<n>` and
`--define=AURA_UPDATE_PUBLIC_KEY=<base64 raw 32-byte Ed25519 key>` (`lib/src/version.dart`). It
reports them in `aura_hostd version`, in the WebSocket `hello` frame (`version`, `build`, next to
`protocol` and `capabilities`) and in the control server's `GET /status` (`version`, `build`, also in
the answer without the token). A source build reports `""` and `0`.

A daemon installed **on its own** updates itself from the signed GitHub Releases feed:

```bash
aura_hostd update                       # check the saved channel (default stable) and install a newer build
aura_hostd update --check               # say what it would do; exit 10 if an update is available, 0 if not
aura_hostd update --channel preview     # switch channel (saved in config.json as update_channel) and update
aura_hostd update --rollback            # swap back to the binary the last update replaced (<exe>.old)
```

- Feed: `<AURA_UPDATE_FEED_BASE>/channel-<channel>/hostd-update.json` (default base
  `https://github.com/AUREON-Technology/AURA-AI/releases/download`) and its signature at the same URL
  + `.sig`: base64 of an Ed25519 signature over the manifest's exact bytes, checked against the key
  compiled in before the manifest is read. No key in the build: updates fail closed.
- Manifest (schema 2): `{"schema":2,"kind":"hostd","version":"3.0.1","build":1234,"channel":"stable",
  "commit":"<sha>","rollback":false,"platforms":{"linux-x64":{"url":"https://...","sha256":"<hex>","size":123},
  ...}}`. Platform keys: `windows-x64`, `linux-x64`, `macos-arm64`, `macos-x64`. Builds are compared: a
  newer build is installed; an older one only when the manifest says `"rollback": true`.
- The binary streams to `<exe>.download` and is hashed as it arrives (size and SHA-256 must match).
  The running exe is then renamed to `<exe>.old` and the download renamed into its place.
  **Restart the daemon** to use the new build; nothing is stopped for you.
- Refused (exit 2) for a daemon bundled with the desktop app (an `aura_client`/`aura_client.exe`
  next to it -- the desktop app updates it), under `dart run`, and for a source build.
- Exit codes: 0 up to date or applied, 10 update available (`--check`), 1 failed, 2 refused,
  64 bad arguments.
- While `aura_hostd run` serves, a standalone released build looks at its channel once a day and
  only logs `update available: build N`; it never installs anything by itself.

Config and granted roots persist under the platform's usual per-user config directory (see
`lib/src/config.dart::resolveConfigDir`).

## RPC methods and remote control

The backend calls `create_task`, `run`, `write_file`, `write_files`, `delete_file`, `rename_file`,
`read_file`, `search`, `folder_changes`, `commit_changes`, `list_roots` and `init_git` over the WebSocket (`lib/src/task_handler.dart` has the details).
`search` lists a folder's files, or the lines holding a text, itself: no program runs, so nothing asks. `list_roots` needs
no task and returns `{"roots": [{"path", "trusted", "is_git"}], "remote_control": <bool>}`.

**The person's own changes (ADR-092).** `folder_changes` and `commit_changes` work on the folder itself, never on a
chat's copy. The first says what git says and asks nothing. The second commits, and with `push` pushes, exactly the
files, branch and repository it is sent, after one consent: `confirmed: true` for a remote task, and a question on this
computer for a push or a folder that is not trusted. If the folder is not as sent, before the question or after it, the
answer is `folder_changed` and nothing is done. The folder's git hooks run only where it is trusted and, for a remote
task, where `remote_terminal` is on; `skipped_checks` names those that did not.

**Isolation needs git (WP4, D-13).** An isolated task (`isolate: true` with a `task_key`) works on
its own git worktree of the folder. In a folder that is not a git repository with at least one
commit it is refused with code `isolation_needs_git`, never run in the live folder instead.
`is_git` says where isolation works. "Initialize git here" runs `git init`, `git add -A` and a
first commit with the person's own git identity (`AURA <aura@localhost>` only if git has none):
from the desktop through the control server's `POST /git/init` `{"root": <granted folder>}`, from
the phone or web through `init_git` `{path, confirmed: true}`, which also needs remote control on.
Either returns `{"ok": true, "commit": <sha>}`; a folder that already has a commit is refused with
`already_a_git_repo`.

A worktree no turn has used for a day is removed, with its branch, when it holds no change, no new or
ignored file and no commit of its own. Anything else stays until the person merges or discards it.

**For the desktop app only (control server).** `POST /roots` `{"action": "open", "path"}` opens a folder
inside a granted one as a root of its own, with that root's trust, and answers `{"covered": false}` for
any other. `GET /search?root=&text=&match_case=` answers the lines of a granted folder that hold a text.

At most 100 approvals wait on this computer at once (G-21); beyond that a request is refused with
`approval_queue_full`. A decided approval is no longer kept in memory.

**Remote control (WP8)** lets the Engineer drive this computer from the phone or the web. It is
**off** until turned on here: `remote_control` in `config.json`, changed only through the local
control server's `POST /remote_control` `{"enabled": <bool>}` (bearer token, loopback only). `GET
/status` reports it to a caller holding the token. With it off, a `create_task` with
`origin: "remote"` fails with `remote_control_disabled: ...`, and so does the next call of a remote
task already running. A remote task never uses the trusted tier, the read-only allowlist or this
computer's approval queue. Everything refused in every folder (hard denylist, destructive commands
outside the folder, `.git` hooks and config, containment) stays refused. Every other `run` or write
needs `confirmed: true`, meaning the person approved that call on the phone or web; without it the
call fails with `confirmation_required: ...`. A desktop task ignores `confirmed`.

## Rebuilding after a change

There is no CI/CD that redeploys this daemon onto your own machine — every change under
`aura_hostd/lib` or `aura_hostd/bin` requires a manual rebuild before it takes effect locally:

```bash
cd aura_hostd
dart pub get
dart compile exe bin/aura_hostd.dart -o build/aura_hostd.exe   # or the platform-appropriate output name
```

Then confirm the Desktop IDE's Full Settings → "aura_hostd executable" path points at that exact
output file, and **restart** the daemon (Stop, then Start, from the Host panel or Full Settings) —
an already-running process keeps executing the code it started with; it does not hot-reload.
`build/` is gitignored, so a `git pull` never overwrites your local build with someone else's —
you always need to rebuild yourself after pulling a change here.

## Testing

```bash
dart test
```

Tests exercise path containment (including symlink-escape and `..`-traversal attempts), command
policy (denylist, allowlist, trust, and the streaming-specific `find`/`env`/chaining bypasses
found and closed during review), the filesystem RPC handlers, the daemon-side output cap
(exercised with real ~600KB output, not a lowered test-only threshold), and the WebSocket wire
protocol end-to-end against a local in-process server, including a `run` call's `stream` frames
arriving before its terminal `result` — no mocking of `dart:io`. This environment did not have a
Dart toolchain available to run `dart pub get`/`dart test` itself; Host Daemon CI
(`.github/workflows/hostd-ci.yml`) is the actual verification, per this repo's own conventions for
Dart/Flutter changes written without a local toolchain.
