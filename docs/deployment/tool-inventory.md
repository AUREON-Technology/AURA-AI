# Which tools a deployment actually registers

Most tools register only when the service they need is configured (`default_tools()` in
`aura_backend/aura_core/tools/builtin.py`, `Container._build_tools()`); a missing dependency removes the
tool without an error. `aura_backend/scripts/tool_inventory.py` boots the container from the
environment it runs in and prints, read-only:

1. every registered tool (sensitivity, required capability);
2. every persona grant that names a tool this configuration does not register;
3. registered tools no restricted persona can use.

It starts no server and makes no network call.

## Run it against Railway (needs the owner's Railway login)

```bash
railway ssh -- sh -c 'cd /app && python scripts/tool_inventory.py'
```

For a file to commit under `docs/status/`, add `--json` and redirect the output on your machine. The
script reads the same `AURA_*` variables as the gateway, so the result is the live tool set.

## Default profile (no `AURA_*` set), 2026-12-03, branch `ziad`

96 tools registered. The `engineer` persona names 37 tools this profile does not register
(`read_file`, `open_workspace`, `clone_repository`, the GitHub tools, ...), and `research_agent` names 9
(`web_search`, `fetch_url`, `parse_document`, ...). That profile is **not** Railway's: the live values
have not been captured (`CB-` item: run the command above and commit the `--json` output).

## Not captured

- The live Railway tool set. On 2026-12-03 `https://aureon-ai.tech/health/live` and `/health/version`
  answered `404 {"message":"Application not found"}` with `x-railway-fallback: true` from this
  environment. One probe, from one network: it does not prove an outage, but it contradicts the
  "served by Railway" status in `CLAUDE.md` (checked 2026-10-28) and needs the owner's check.

## Shared state to know before switching tools on

- **`AURA_TOOLS_FILES_ROOT` is one directory for every user.** `list_files`, `read_file` and the
  workspace-reading tools resolve inside it and never by caller, so one user's turn can read what
  another's files sit there. Set `AURA_TOOLS_FILES_PER_USER=true` to give each signed-in user their
  own subdirectory of it (a turn with no user id is refused); otherwise use it only for a directory
  meant to be shared, or on an install with a single user.
- **The GitHub tools share one credential unless GitHub OAuth is set.** With only `AURA_GITHUB_TOKEN`,
  every user who may call them acts as that account; the gateway logs a warning at boot. Set the
  `AURA_GITHUB_OAUTH_*` variables so each user acts as their own identity.
