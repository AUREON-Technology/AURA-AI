# GAP-025 and GAP-026: what was attempted on 2026-11-30, and what is still needed

**Result: both stay `built_not_proven`.** Nothing below counts as the evidence their exit
conditions name, and no register entry was changed. This records what was tried, what blocked it,
and exactly what is needed, so the next attempt starts from facts.

## GAP-025: `verify-engineer-workspaces` (persistent Engineer workspaces, ADR-013/014)

Exit condition: `deploy/scripts/verify-engineer-workspaces.sh`'s report, with all checks passing,
committed under `docs/reports/`.

**Why it cannot be produced here.** The script drives `deploy/scripts/verify_engineer_workspaces.py`
*inside the production gateway container*, against the stack the compose file builds: a real Docker
daemon reached through `docker-socket-proxy` (with `EXEC=0`), the internal sandbox networks, and the
egress allowlist. Its checks are about that wiring (bind-mount path identity, an unprivileged
read-only workspace, allowlisted egress, the reaper). The same checks run outside that stack would
fail or skip for reasons unrelated to the VPS, and would say nothing about it.

**Tried, with the evidence:**

| Step | Outcome |
|---|---|
| Docker daemon in the agent sandbox | `docker` client present, no daemon. `dockerd --storage-driver vfs --iptables=false --bridge=none` **starts** (root, `API listen on /var/run/docker.sock`). |
| Pull the sandbox base image `python:3.12-slim@sha256:78387bc3...` from Docker Hub | **Refused**: `toomanyrequests: You have reached your unauthenticated pull rate limit` (the agent sandbox shares an egress address). |
| Same digest via `mirror.gcr.io/library/python@sha256:78387bc3...` | **Pulled**, digest identical to the one `deploy/sandbox/Dockerfile` pins. |
| Build the sandbox image, bring up the socket proxy and sandbox networks, run the script | **Not done**: needs the compose stack, which the agent sandbox does not have. Stopped, daemon removed. |

**What is needed to close it:** on the VPS (or any host with the production compose stack and the
`sandbox` profile), with `AURA_SANDBOX_ENABLED=true` and `COMPOSE_PROFILES=sandbox`:

```bash
deploy/scripts/verify-engineer-workspaces.sh     # writes the report under docs/reports/
```

Target is 10/10 checks (`metric: live checks passed`). Commit the report. A `SKIP` or `MANUAL` result
does not count as a pass; the register's exit condition is "all checks passing".

## GAP-026: `aura_hostd` end to end (desktop Engineer against a real daemon)

Exit condition: an end-to-end report in `docs/reports/` for the desktop Engineer proven against a
real daemon on Windows, macOS and Linux; test: Host Daemon CI plus a recorded end-to-end session.

**Why it cannot be produced here.**

- The agent sandbox has no Dart SDK (`dart`/`flutter` are absent), and the unit tests under
  `aura_hostd/test/` are not the end-to-end evidence anyway.
- It needs the *desktop* path: a paired `aura_hostd` on a user machine opened to
  `/api/v3/host/agent`, a signed-in desktop app, and a real turn that reads files and runs a command
  on that machine, once per operating system.
- **Host Daemon CI cannot run**: GitHub Actions refuses to start jobs on this account (billing:
  "recent account payments have failed or your spending limit needs to be increased"), so its
  last executed run is still `dc87beb`.
- GAP-026 lists GAP-010 as a dependency.

**What is needed to close it:**

1. Fix the GitHub billing block so `hostd-ci.yml` runs (`dart pub get && dart analyze --fatal-infos
   && dart test` on Linux, macOS and Windows) and shows green.
2. On each of Windows, macOS and Linux: install the daemon, pair it to a real backend, and record one
   session in which the desktop Engineer reads a file, edits it, runs a command, and has a call held
   for approval on the device and then approved. Capture the daemon log and the turn's `agent_run`
   (`GET /api/v3/agents/runs/{id}`).
3. Write the three reports under `docs/reports/` and link them from the register entry.
