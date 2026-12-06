# WP-08 file view and Undo against the production sandbox image (2026-12-06)

**Result: 94 passed, 0 failed.** `tests/unit/test_cloud_session_files.py` (file list, content/diff, secret and traversal refusals,
symlinks, size caps, cross-tenant 404, Undo of modified/added/deleted files, refusal after a push, quarantined context, audit and
run-history rows) run with `AURA_FILEVIEW_DOCKER_IMAGE=aura-sandbox-prod`, i.e. the real `DockerSandboxRunner` and real containers
over bind-mounted checkouts, with the image built from `deploy/sandbox/Dockerfile`.

## How
- Docker 29.9.3, daemon started directly in a cloud session container (`dockerd`), no socket proxy.
- Image: `deploy/sandbox/Dockerfile` built as is, with two environment-forced changes to its **base only**: `FROM` pulled by the
  **same pinned digest** (`sha256:78387bc3...`) from `mirror.gcr.io` (Docker Hub answered 429), and that base given the session
  proxy's CA (a derived base `aura-base-ca`, `--network host`, proxy build args) because pip/curl/git inside the build otherwise fail
  TLS verification. The Dockerfile's own layers (apt packages, pinned pytest/coverage/semgrep/bandit, checksummed gitleaks,
  semgrep-rules checkout, uid 10001) are unchanged. Result: git 2.47.3, Semgrep 1.187.0, Gitleaks 8.28.0, Bandit 1.9.4, user 10001.

## What the earlier runs found (fixed in #435)
The runner keeps only the last 200,000 bytes **and** last 5,000 lines of a command's stdout, so large or many-line file reads and long
change lists were cut at the wrong end. File reads are now one base64 line with a 128 KiB content cap; listings are capped at 30 KB each.

## Not proven
- Not run through the production `docker-socket-proxy` (`EXEC=0`); the runner never execs, but this run did not exercise the proxy.
- Not run on the Railway runner or broker (the cloud sandbox); `verify-engineer-workspaces.sh` was not run.
- Not CI. The image carries a proxy CA env in its base that production does not.
